#!/usr/bin/env python3
"""Post-settlement watch: run the whole 4g verdict pipeline automatically.

The decisive verdict of the shadow experiment can only be computed AFTER the
cohort's markets resolve, which happens hours (sometimes past midnight) after
they stop trading -- exactly when nobody is watching.  This daemon polls the
CLOB through pmlib's permanent resolution cache and, the moment (almost) the
whole cohort is resolved, runs the frozen sequence from PLAN/§64.3:

    ledger_audit.py          -> events.jsonl must reconcile with state.json
    reconcile_settle.py      -> what the open inventory actually redeems for
    preregister_settle --verify -> ACTUAL vs the frozen model/market prediction
    cohort_mark.py           -> the pre-settlement mark vs what really happened
    adjudicate.py --equity-live -> final A/B verdict + capital + market marks
    equity_curve.py --clob --clob-history -> the day's book, all four marks

Everything is teed to data/post_settle_<cohort>.txt plus a small JSON summary,
and a .done marker prevents repeat runs (the watchdog only restarts DEAD
daemons, so afterwards this process idles instead of exiting).

  python3 scripts/post_settle.py --watch \
      --cohort 2026-10-14T12:00:00Z 2026-10-15T12:00:00Z
"""
import os, sys, json, time, argparse, subprocess, fcntl, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib
from pmlib import resolved_winner, market_due

DEFAULT_DIRS = ['data/shadow', 'data/shadow_vg']
PREREG_DIR = 'data/prereg'


def _load_arm_state(path):
    """Load an arm state without accepting ambiguous/corrupt JSON."""
    st = pmlib.load_json_strict(path)
    if not isinstance(st, dict):
        raise ValueError(f'{path}: state is not an object')
    positions = st.get('positions') or {}
    if not isinstance(positions, dict):
        raise ValueError(f'{path}: positions is not an object')
    for cond, pos in positions.items():
        if not isinstance(cond, str) or not isinstance(pos, dict):
            raise ValueError(f'{path}: invalid position entry')
    return st


def select_prereg_files(cohort, prereg=None, prereg_dir=PREREG_DIR):
    """Return (files, errors) for the cohort's frozen registrations.

    Default selection is by row content, not filename.  A corrupt registration
    is an error rather than a silent skip: otherwise the verdict can omit the
    frozen model-vs-market test while still looking complete.
    """
    errors = []
    files = []
    if prereg:
        matches = sorted(glob.glob(prereg)) if glob.has_magic(prereg) else [prereg]
        if not matches:
            errors.append(f'prereg pattern matched no files: {prereg}')
        for path in matches:
            if not os.path.isfile(path):
                errors.append(f'prereg file missing: {path}')
            else:
                files.append(os.path.abspath(path))
        return files, errors

    for path in sorted(glob.glob(os.path.join(prereg_dir, '*.json'))):
        try:
            pre = pmlib.load_json_strict(path)
            if not isinstance(pre, dict) or not isinstance(pre.get('rows'), list):
                raise ValueError('registration is not an object with a rows list')
        except Exception as exc:
            errors.append(f'prereg unreadable {path}: {type(exc).__name__}: {exc}')
            continue
        if any(isinstance(r, dict) and (r.get('end') or '') == cohort
               for r in pre['rows']):
            files.append(os.path.abspath(path))
    if not files and not errors:
        errors.append(f'no preregistration files cover cohort {cohort}')
    return files, errors


def cohort_status(arm_dirs, end, mem=None):
    """(n_total, n_resolved, rows) for the DISTINCT conditions of this cohort.

    Conditions are deduped across arms (the two desks hold the same markets);
    n_total counts every condition the desks HELD in this cohort: still-open
    positions plus ones already settled out (settle() zeroes the size but leaves
    a `settled` marker).  Counting only live positions would let the watcher
    starve: each resolution is settled within minutes and then silently leaves
    the cohort, so the fraction never climbs toward the threshold.
    `rows` keeps the per-arm detail for the report."""
    rows = []
    by_cond = {}
    for d in arm_dirs:
        sp = os.path.join(d, 'state.json')
        if not os.path.exists(sp):
            continue
        st = _load_arm_state(sp)
        for c, p in st.get('positions', {}).items():
            if (p.get('end') or '') != end:
                continue
            if not (p.get('yes', 0) > 0 or p.get('no', 0) > 0) and not p.get('settled'):
                continue
            rows.append((d, c, p))
            r = by_cond.setdefault(c, dict(open=False, settled=False,
                                           reopened=False))
            has_open = p.get('yes', 0) > 0 or p.get('no', 0) > 0
            if has_open:
                r['open'] = True
            if p.get('settled'):
                r['settled'] = True
                # A late print can reopen a condition AFTER settle() zeroed it.
                # The same arm then carries both a settled marker and live
                # shares.  Counting that as resolved would let the final
                # marker/report miss the late fill.  A different arm merely
                # lagging settlement is not a reopen (handled below).
                if has_open:
                    r['reopened'] = True
    n_open = len(by_cond)
    n_res = 0
    for c, r in by_cond.items():
        if r['settled'] and not r['reopened']:
            n_res += 1
        elif market_due(end) and resolved_winner(c, mem) is not None:
            # A market cannot resolve before its endDate (+grace).  Skipping
            # the CLOB fetch for future cohorts keeps one watch tick from
            # spending tens of minutes on markets that are not due yet.
            n_res += 1
    return n_open, n_res, rows


def discover_cohorts(arm_dirs):
    """Cohort end dates present in the arms' books: positions still open or
    already settled (marker).  Sorted.  Used when --cohort is omitted so the
    watcher picks up tomorrow's cohort without a config edit."""
    ends = set()
    for d in arm_dirs:
        sp = os.path.join(d, 'state.json')
        if not os.path.exists(sp):
            continue
        st = _load_arm_state(sp)
        for p in st.get('positions', {}).values():
            if p.get('yes', 0) > 0 or p.get('no', 0) > 0 or p.get('settled'):
                e = p.get('end')
                if e:
                    ends.add(e)
    return sorted(ends)


def run(cmd, sink):
    """Run one pipeline step; return its exit code (0 = ok)."""
    sink.write(f"\n$ {' '.join(cmd)}\n")
    sink.flush()          # a step that reads the report (the self-check) must
                          # see every section written before it
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        sink.write(r.stdout)
        if r.returncode != 0:
            sink.write(f"[exit {r.returncode}]\n{r.stderr[-2000:]}\n")
        return r.returncode
    except Exception as e:
        sink.write(f"[failed: {type(e).__name__}: {e}]\n")
        return -1


def run_soft(cmd, sink):
    """Run an evidence-only step: a non-zero exit is recorded, not fatal.

    Used for the in-report acceptance self-check: a bug in the checker must
    never keep a real verdict from being written (the post-hoc
    `verdict_check.py` run, which also checks the .done marker, is blocking)."""
    rc = run(cmd, sink)
    if rc:
        sink.write(f"[soft step: rc={rc}; recorded but does NOT block the verdict]\n")
    return rc


def run_pipeline(cohort, arm_dirs, out_path, prereg=None, python='python3'):
    """Serialize writers per report, then run the frozen pipeline.

    A manual --force can fire while the daemon is mid-chain for the same
    cohort.  Both writers use the same .tmp path, so one os.replace() could
    consume the other's file (FileNotFoundError) and the embedded self-check
    could read a half-written report.  Hold an advisory lock from before the
    first byte of the tmp report until the finished report is published; a
    second writer backs off immediately with ['busy'] and changes nothing."""
    lock_path = out_path + '.lock'
    lock_fh = open(lock_path, 'a')
    try:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return out_path, ['busy']
        return _run_pipeline_body(cohort, arm_dirs, out_path, prereg, python)
    finally:
        # Closing the descriptor releases the flock, but only after the body
        # has fully written and replaced the report (or left it untouched).
        lock_fh.close()


def _run_pipeline_body(cohort, arm_dirs, out_path, prereg=None, python='python3'):
    """Run the frozen sequence, tee to out_path.

    Returns (report path, n_failed): a non-zero step must NOT be treated as a
    finished verdict (the caller retries next tick instead of writing .done)."""
    fails = []
    # Write to a sibling temp file and only replace the previous report once
    # the whole chain succeeded.  A --force re-run (the FINAL 100% re-run is
    # one) must never destroy the last good report when a step fails midway.
    tmp_path = out_path + '.tmp'
    with open(tmp_path, 'w') as sink:
        sink.write(f"POST-SETTLEMENT VERDICT  cohort end {cohort}\n"
                   f"generated {time.strftime('%Y-%m-%d %H:%M:%S')}\n" + "=" * 64 + "\n")
        # node 1: the ledger must be self-consistent before any accounting runs
        if run([python, 'scripts/ledger_audit.py', '--json', 'data/ledger_audit.json'], sink):
            fails.append('ledger_audit')
        for d in arm_dirs:
            sp = os.path.join(d, 'state.json')
            if run([python, 'scripts/reconcile_settle.py', '--state', sp], sink):
                fails.append('reconcile_settle ' + d)
        # Select by CONTENT (rows covering this cohort), not by filename: a
        # registration frozen on 10-14 can also price the NEXT day's cohort.
        files, prereg_errors = select_prereg_files(cohort, prereg, PREREG_DIR)
        for err in prereg_errors:
            print(f'  -> PREREG ERROR: {err}', flush=True)
            fails.append('prereg selection')
        for f in files:
            if run([python, 'scripts/preregister_settle.py', '--verify', f], sink):
                fails.append('preregister ' + os.path.basename(f))
        # 64.3 criterion 1 in pooled batch form: per-instant + pooled paired
        # Brier (model vs market) over the pre-close registrations, deduped
        # across the arms (the per-file `--verify` lines above stay as audit).
        if run([python, 'scripts/criterion1.py', '--cohort', cohort], sink):
            fails.append('criterion1')
        for d in arm_dirs:
            if run([python, 'scripts/cohort_mark.py', '--end', cohort], sink):
                fails.append('cohort_mark ' + d)
        if run([python, 'scripts/adjudicate.py', '--equity-live'], sink):
            fails.append('adjudicate')
        # 64.3's fifth frozen command: the gate's tail-error scorecard on the
        # rolling 14-day window (dead-bucket-WON / locked-bucket-LOST rates +
        # calibration table).  It was missing from the automatic chain.
        if run([python, 'scripts/gate_scorecard.py', '--days', '14'], sink):
            fails.append('gate_scorecard')
        if run([python, 'scripts/equity_curve.py', '--grid', '300', '--clob',
                '--clob-history', '--csv', 'data/equity_curve.csv'], sink):
            fails.append('equity_curve')
        # 7th step (evidence, not a gate): the acceptance checklist's nodes 2-6
        # run against this very report and leave their verdict inside it, so a
        # reviewer sees per-node PASS/FAIL without re-deriving it by hand.
        # Node 1 (.done) is skipped in-chain -- the marker is written by main()
        # only after this report is complete.
        run_soft([python, 'scripts/verdict_check.py', '--in-chain',
                  '--cohort', cohort, '--report', tmp_path], sink)
        sink.write("\n" + "=" * 64 + "\n")
        if fails:
            sink.write("INCOMPLETE: failed steps -> " + ', '.join(fails) +
                       "\n(the .done marker was NOT written; the next tick retries)\n")
        else:
            sink.write("end of report\n")
    if fails:
        # keep the previous good report; leave the partial run for inspection
        print(f"  -> incomplete run kept at {tmp_path} (previous report untouched)",
              flush=True)
    else:
        os.replace(tmp_path, out_path)
    return out_path, fails


def needs_run(n_open, n_res, threshold, force=False, done=None):
    """Whether one watch tick should run the pipeline for this cohort.

    A .done written at the 80% trigger is NOT final: once every condition has
    settled, rerun exactly once to freeze the terminal numbers, then stop.
    `done` is the parsed .done.json (None when the marker is absent).
    """
    if force:
        return True, 'force'
    if n_open <= 0:
        return False, 'no positions'
    if done is not None:
        if done.get('corrupt'):
            if n_res / n_open >= threshold:
                return True, 'corrupt marker rerun'
            return False, 'corrupt marker; waiting'
        # A marker written at the 80% trigger has final=false.  It is useful
        # evidence, but it is not terminal: rerun once coverage reaches 100%.
        if n_res >= n_open and done.get('final') is False:
            return True, '100% final freeze'
        if done.get('final') is False:
            return False, 'awaiting final'
        # Missing/legacy `final` is also non-terminal.  At 100% coverage the
        # current code must rewrite it with an explicit final flag.
        if done.get('final') is not True:
            if n_res >= n_open:
                return True, 'legacy marker final freeze'
            return False, 'awaiting final'
        # A terminal marker is only valid for the cohort it froze.  If a late
        # fill reopens a position (or the book composition changes), rerun
        # instead of letting `final=true` mask a coverage regression.
        try:
            frozen_open = int(done.get('n_open'))
            frozen_res = int(done.get('n_resolved'))
        except (TypeError, ValueError):
            return True, 'final marker missing counts'
        if frozen_open <= 0 or frozen_res != frozen_open:
            return True, 'invalid final marker counts'
        if frozen_open != n_open or frozen_res != n_res:
            return True, 'final marker stale'
        return False, 'done'
    if n_res / n_open >= threshold:
        return True, f'{threshold:.0%} trigger'
    return False, 'waiting'


def acceptance_check(cohort, python='python3', in_chain=False, report=None):
    """Post-marker acceptance: the BLOCKING six-node check, run as soon as the
    .done lands so this daemon's log alone records whether the verdict passed.
    Returns (rc, last_line, all_lines)."""
    cmd = [python, 'scripts/verdict_check.py']
    if in_chain:
        cmd.append('--in-chain')
    cmd.extend(['--cohort', cohort])
    if report:
        cmd.extend(['--report', report])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as exc:
        line = f'acceptance check failed: {type(exc).__name__}'
        return 1, line, [line]
    lines = (r.stdout or '').strip().splitlines()
    return r.returncode, (lines[-1] if lines else '(no output)'), lines


def _atomic_write_text(path, text):
    """Publish a text marker/report atomically; never expose a partial file."""
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _record_final_acceptance(path, line):
    """Put the post-marker result before the report's terminal sentinel."""
    try:
        with open(path, encoding='utf-8') as fh:
            lines = fh.read().splitlines()
    except (OSError, UnicodeError):
        return False
    nonempty = [i for i, line in enumerate(lines) if line.strip()]
    if not nonempty or lines[nonempty[-1]].strip() != 'end of report':
        return False
    kept = [line for line in lines
            if not line.strip().startswith('FINAL ACCEPTANCE:')]
    end = max(i for i, line in enumerate(kept) if line.strip())
    kept.insert(end, 'FINAL ACCEPTANCE: ' + line.strip())
    try:
        _atomic_write_text(path, '\n'.join(kept) + '\n')
    except Exception:
        return False
    return True


def _remove_done_marker(done_path):
    # Remove the visible flag first so readers can never observe .done without
    # its metadata while a failed acceptance is being rolled back.
    for path in (done_path, done_path + '.json'):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', nargs='+', default=None,
                    help='cohort endDate(s), e.g. 2026-10-14T12:00:00Z '
                         '2026-10-15T12:00:00Z; default: auto-discover from the '
                         'arms\' books (open or settled conditions)')
    ap.add_argument('--dirs', nargs='+', default=DEFAULT_DIRS)
    ap.add_argument('--prereg', default=None, help='prereg file (or glob); default: by date')
    ap.add_argument('--watch', action='store_true')
    ap.add_argument('--interval', type=int, default=1800)
    ap.add_argument('--minutes', type=float, default=10080)
    ap.add_argument('--threshold', type=float, default=0.8,
                    help='fraction of resolved positions that triggers the verdict')
    ap.add_argument('--force', action='store_true', help='run the pipeline now')
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    t_end = time.time() + a.minutes * 60
    last_cohorts = None
    while True:
        try:
            cohorts = a.cohort or discover_cohorts(a.dirs)
        except Exception as exc:
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] ERROR: cannot read arm "
                  f"state ({type(exc).__name__}: {exc}); refusing to count a "
                  f"partial cohort", flush=True)
            if not a.watch:
                raise SystemExit(2)
            time.sleep(min(60, a.interval))
            continue
        if not cohorts:
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] WARNING: no cohorts "
                  f"discovered (state read race?); retry in 60s", flush=True)
            time.sleep(min(60, a.interval))
            continue
        if cohorts != last_cohorts:
            print(f"cohorts under watch: {', '.join(cohorts) or '(none)'}", flush=True)
            last_cohorts = cohorts
        for cohort in cohorts:
            tag = cohort[:10]
            out_path = f'data/post_settle_{tag}.txt'
            done_path = f'data/post_settle_{tag}.done'
            done = None
            if os.path.exists(done_path):
                meta_path = done_path + '.json'
                if not os.path.exists(meta_path):
                    # Legacy marker: the historical batch is already finalized.
                    done = {}
                else:
                    try:
                        done = pmlib.load_json_strict(meta_path)
                        if not isinstance(done, dict):
                            raise ValueError('marker is not an object')
                    except Exception as exc:
                        print(f"  WARN: unreadable {meta_path} "
                              f"({type(exc).__name__}); will not treat it as final",
                              flush=True)
                        done = {'corrupt': True}
            mem = {}
            try:
                n_open, n_res, _ = cohort_status(a.dirs, cohort, mem)
            except Exception as exc:
                print(f"  ERROR: cannot read cohort state for {cohort} "
                      f"({type(exc).__name__}: {exc}); retrying without a verdict",
                      flush=True)
                if not a.watch:
                    raise SystemExit(2)
                continue
            frac = (n_res / n_open) if n_open else 0.0
            run, why = needs_run(n_open, n_res, a.threshold, a.force, done)
            if why == 'done':
                continue
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] cohort {cohort}: "
                  f"{n_res}/{n_open} resolved ({100*frac:.0f}%)", flush=True)
            if run:
                if why == '100% final freeze':
                    print("  -> 100% coverage; freezing the terminal verdict",
                          flush=True)
                else:
                    print(f"  -> decided ({why}); running the verdict pipeline "
                          f"into {out_path}", flush=True)
                path, fails = run_pipeline(cohort, a.dirs, out_path, prereg=a.prereg)
                if fails:
                    print(f"  -> INCOMPLETE ({len(fails)} failed step(s): "
                          f"{', '.join(fails)}); NOT marking done, retrying in "
                          f"{a.interval}s", flush=True)
                    continue
                rc, line, full = acceptance_check(
                    cohort, in_chain=True, report=path)
                print("  -> pre-marker acceptance: " + line, flush=True)
                if rc or not line.startswith('ACCEPTED (6/6 acceptance nodes)'):
                    print("  -> PRE-MARKER ACCEPTANCE FAILED; .done NOT written; "
                          "verdict_check said:\n    " + "\n    ".join(full),
                          flush=True)
                    continue
                marker_meta = dict(
                    cohort=cohort, time=int(time.time()),
                    n_open=n_open, n_resolved=n_res,
                    # A terminal flag is published only after the blocking
                    # post-marker acceptance succeeds.  Until then a crash is
                    # recoverable: the next tick sees final=false and reruns.
                    final=False, report=out_path)
                pmlib.atomic_write_json(done_path + '.json', marker_meta)
                _atomic_write_text(
                    done_path, time.strftime('%Y-%m-%d %H:%M:%S') + '\n')
                print(f"  -> verdict report complete; running final acceptance: "
                      f"{out_path}", flush=True)
                rc, line, full = acceptance_check(cohort)
                print("  -> acceptance: " + line, flush=True)
                if rc or not line.startswith('ACCEPTED (6/6 acceptance nodes)'):
                    print("  -> ACCEPTANCE FAILED; verdict_check said:\n    " +
                          "\n    ".join(full), flush=True)
                    _remove_done_marker(done_path)
                    print("  -> .done rolled back; retrying in "
                          f"{a.interval}s", flush=True)
                    continue
                if not _record_final_acceptance(path, line):
                    print("  -> could not record FINAL ACCEPTANCE in the report; "
                          ".done rolled back", flush=True)
                    _remove_done_marker(done_path)
                    continue
                marker_meta['final'] = (n_res == n_open)
                try:
                    pmlib.atomic_write_json(done_path + '.json', marker_meta)
                except Exception:
                    _remove_done_marker(done_path)
                    print("  -> could not publish terminal marker; .done rolled "
                          "back", flush=True)
                    continue
                print("  -> terminal acceptance recorded", flush=True)
            elif why == 'awaiting final':
                print(f"  awaiting 100% final ({n_res}/{n_open}); "
                      f"re-check in {a.interval}s", flush=True)
            else:
                print(f"  waiting (threshold {100*a.threshold:.0f}%); "
                      f"re-check in {a.interval}s", flush=True)
            if not a.watch:
                break
        if a.force and not a.watch:
            break
        if not a.watch:
            break
        if time.time() >= t_end:
            print("post_settle: window ended", flush=True)
            break
        time.sleep(a.interval)


if __name__ == '__main__':
    main()
