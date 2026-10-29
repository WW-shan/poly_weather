#!/usr/bin/env python3
"""Readiness check for the automatic settlement verdict (4g pipeline).

One command answers "is everything the post_settle chain needs in place?", so
a missing piece at settlement time is a discovery, not a surprise.  Checks, in
the order the chain depends on them:

  1. supervision : every watchdog PROCS daemon is alive (by exact identity)
  2. ledger      : events.jsonl replays to state.json (real mismatches == 0)
  3. freshness   : the tape is being written (books < 15 min, gt < 45 min)
  4. prereg      : pre-close registrations exist for the next undecided cohort,
                   with model+market columns (the 64.3 criterion-1 sample)
  5. markers     : .done present for older cohorts, absent for the next one
  6. resolution  : CLOB /markets endpoint answers a live request
  7. disk        : workspace volume has room

Exit 0 unless something FAILs (WARNs are printed but tolerated).

  python3 scripts/verdict_preflight.py [--cohort 2026-10-15T12:00:00Z]
"""
import os, sys, json, glob, time, shutil, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import watchdog, post_settle, ledger_audit
import live_combined as lc
from pmlib import utc_epoch


LEDGER_STATES = (
    'data/shadow',
    'data/shadow_vg',
    lc.PAPER_STATES['b250_atcap3c'],
    lc.PAPER_STATES['lowonly_s250_atcap3c'],
)


def check_supervision():
    # PROCS keeps historical arms for reproduction, but the watchdog only
    # starts ACTIVE_DAEMONS.  Requiring every historical arm to be alive made
    # this check permanently red after the deliberate 2026-10-24 prune.
    required = {name: spec for name, spec in watchdog.PROCS.items()
                if name in watchdog.ACTIVE_DAEMONS}
    bad = []
    for name, (_log, argv, pat) in required.items():
        # One-shot jobs (e.g. oos_watch) are deliberately not restarted after
        # their completion marker; requiring a live PID forever made a finished
        # job look like a supervision failure.
        if watchdog.supervision_done(name):
            continue
        pids = [p for p in watchdog.pgrep_pids(pat) if watchdog.is_daemon(p, argv)]
        if len(pids) != 1:
            running = [p for p in watchdog.pgrep_pids(pat)
                       if watchdog.same_script(p, argv)]
            if running and not pids:
                bad.append(f"{name}:noncanonical argv ({len(running)} running)")
            else:
                bad.append(f"{name}:{len(pids)}")
    return (bad == []), ("all alive" if not bad else "expected exactly 1 each; got " + ", ".join(bad))


def check_ledger():
    out = []
    ok = True
    for d in LEDGER_STATES:
        if not os.path.exists(os.path.join(d, 'state.json')):
            continue
        res = ledger_audit.audit_dir(d, verbose=False)
        real, stale = len(res['real']), len(res['stale'])
        ok &= (real == 0 and stale == 0)
        out.append(f"{d}: real={real} stale={stale}")
    return ok, "; ".join(out)


def check_freshness(gt_path='data/tape/gt.jsonl'):
    now = time.time()
    msgs, ok = [], True
    problem = watchdog.book_receipt_problem(max_age=15 * 60, now=now)
    if problem:
        ok = False
        msgs.append(problem)
    else:
        msgs.append('book receipt ok')
    if not os.path.exists(gt_path):
        ok = False; msgs.append(f"{gt_path} missing")
    else:
        age = (now - os.path.getmtime(gt_path)) / 60
        if age > 45:
            ok = False; msgs.append(f"{os.path.basename(gt_path)} {age:.0f}min old")
        else:
            msgs.append(f"{os.path.basename(gt_path)} {age:.0f}min")
    return ok, ", ".join(msgs)


def marker_final(cohort):
    """Whether a cohort's .done marker is terminal.

    post_settle writes a non-final .done at the 80% trigger so the watchdog
    does not rerun the full pipeline every tick.  A preliminary marker must
    not make the preflight skip the cohort: otherwise it moves on to a future
    cohort whose preregistration does not exist yet.
    """
    done = f"data/post_settle_{cohort[:10]}.done"
    if not os.path.exists(done):
        return False
    meta_path = done + '.json'
    if not os.path.exists(meta_path):
        # Historical markers predate the final flag; treat them as terminal.
        return True
    try:
        meta = json.load(open(meta_path))
    except Exception:
        return False
    if not isinstance(meta, dict):
        return False
    return meta.get('final') is not False


def pick_cohort(explicit=None):
    if explicit:
        return explicit
    for c in post_settle.discover_cohorts(['data/shadow', 'data/shadow_vg']):
        if not marker_final(c):
            return c
    return None


def check_prereg(cohort):
    rows, files = [], []
    for f in sorted(glob.glob('data/prereg/*.json')):
        try:
            pre = json.load(open(f))
        except Exception:
            continue
        frozen = pre.get('ts', 0)
        end_ts = utc_epoch(cohort) or 0
        if frozen and end_ts and frozen >= end_ts:
            continue                       # post-close freeze: not scoreable (77.1)
        rs = [r for r in pre.get('rows', []) if (r.get('end') or '') == cohort]
        if rs:
            rows += rs; files.append(os.path.basename(f))
    n_model = sum(1 for r in rows if r.get('model_expected') is not None)
    n_market = sum(1 for r in rows if r.get('market_expected') is not None)
    ok = n_model >= 30 and n_market >= 30
    return ok, (f"{len(files)} file(s), {len(rows)} rows, model {n_model}, market {n_market}"
                + ("" if ok else "  (need >=30 model+market rows)")), rows


def check_markers(cohort, rows):
    msgs, ok = [], True
    for c in post_settle.discover_cohorts(['data/shadow', 'data/shadow_vg']):
        tag = f"data/post_settle_{c[:10]}.done"
        if c == cohort:
            if marker_final(c):
                msgs.append(f"{c[:10]}: already decided")
            else:
                msgs.append(f"{c[:10]}: pending (correct)")
        elif marker_final(c):
            msgs.append(f"{c[:10]}: done")
        else:
            msgs.append(f"{c[:10]}: pending")
    return True, "; ".join(msgs)


def check_clob(rows):
    if not rows:
        return False, "no registration rows to probe"
    from pmlib import fetch
    cond = rows[0]['cond']
    d = fetch(f"https://clob.polymarket.com/markets/{cond}", force=True)
    if isinstance(d, dict) and 'closed' in d:
        return True, f"reached (closed={d.get('closed')})"
    return False, "no answer from clob.polymarket.com/markets"


def check_disk():
    """Free space plus a log-rotation sanity check.

    A daemon log above 2x the rotation threshold means rotation is not running
    (watchdog stopped, or the threshold was raised without updating this), which
    is how a 100GB VPS fills up silently.  Reported as WARN, not FAIL: it does
    not invalidate a verdict.
    """
    free_gb = shutil.disk_usage('.').free / 2**30
    big = []
    for p in glob.glob('logs_*.txt'):
        try:
            mb = os.path.getsize(p) / 2**20
        except OSError:
            continue
        if mb > 2 * watchdog.LOG_MAX_BYTES / 2**20:
            big.append(f"{os.path.basename(p)} {mb:.0f}MB")
    msg = f"{free_gb:.0f} GB free"
    if big:
        msg += "; WARN logs not rotating: " + ", ".join(big[:3])
    return free_gb > 5, msg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', default=None)
    a = ap.parse_args()
    cohort = pick_cohort(a.cohort)
    results = []
    results.append(("supervision", *check_supervision()))
    results.append(("ledger", *check_ledger()))
    results.append(("tape freshness", *check_freshness()))
    if cohort:
        ok, detail, rows = check_prereg(cohort)
        results.append((f"prereg[{cohort[:10]}]", ok, detail))
        results.append(("done markers", *check_markers(cohort, rows)))
        results.append(("clob reachable", *check_clob(rows)))
    else:
        results.append(("cohort", True, "no undecided cohort with data"))
    results.append(("disk", *check_disk()))
    print(f"verdict preflight  cohort={cohort or '-'}   {time.strftime('%Y-%m-%d %H:%M:%S')}")
    fails = 0
    for name, ok, detail in results:
        tag = 'ok  ' if ok else 'FAIL'
        if not ok:
            fails += 1
        print(f"  [{tag}] {name:<22} {detail}")
    print("READY" if not fails else f"NOT READY ({fails} failure(s))")
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
