#!/usr/bin/env python3
"""Read-only FINAL audit: every hard requirement in one PASS/FAIL list.

Run this immediately before changing CONCLUSION.md's title to FINAL.  It does
not modify anything; it re-derives each requirement from the current state:

  1. batches        >= 8 reports with .done (6 main + 10-20/21 clean)
  2. coverage       100% settled for every batch
  3. acceptance     6/6 on every modern batch
  4. criterion 1    no MODEL BETTER with |t| >= 2 (would force a recheck)
  5. batch deltas   computed from the print-size-capped corrected ledger
  6. verdict        the §0-A2 mechanical rule produces a definite verdict
  7. prereg hashes  SHA256SUMS.txt verifies
  8. ledger         events replay to state with zero real mismatches
  9. fills          no arm flagged by the expected-vs-booked audit
 9b. B fill replay  independent print/interval/size/pair-cap replay for B
 10. arms           every shadow arm passes integrity checks
  11. live gates     frozen profile, 120h forward gate, paper config,
                     and CONCLUSION_READY for the B live profile
 12. supervision    every watchdog-managed daemon is alive; all operational
                     preflight failures are reported individually

Exit 0 only when every item PASSes.  Usage: python3 scripts/final_audit.py
"""
import os, sys, subprocess, hashlib, json, argparse, re, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import batch_summary as bs  # noqa: E402
import pmlib  # noqa: E402
import live_combined as lc  # noqa: E402
import watchdog as wd  # noqa: E402

RESULTS = []
LEGACY_ACCEPTANCE = {'2026-10-14T12:00:00Z'}
# The audit must follow the profile that is actually eligible for live money.
# Keeping a historical state path here made the fill/ledger checks pass on the
# old s150 arm while the at-cap arm had a different (much smaller) fill set.
LIVE_PROFILE = 'b250_atcap3c'
B_STATE_DIR = lc.PAPER_STATES[LIVE_PROFILE]


def acceptance_verdict(rows):
    """Return (ok, detail) for the modern-batch 6/6 gate.

    10-14 predates pre-close model snapshots and the scorecard section, so its
    report has no 6/6 acceptance block.  That ONE known cohort is exempt; every
    later cohort must carry a literal 6/6 or the final gate must fail.
    """
    modern = [r for r in rows if r.get('cohort') not in LEGACY_ACCEPTANCE]
    legacy = [r for r in rows if r.get('cohort') in LEGACY_ACCEPTANCE]
    if not modern:
        return False, 'no modern batches to accept'
    bad = [r['cohort'][:10] for r in modern if r.get('accept') != '6/6']
    legacy_txt = (f"; legacy exempt: {', '.join(r['cohort'][:10] for r in legacy)}"
                  if legacy else '')
    if bad:
        return False, f"modern acceptance not 6/6: {bad}{legacy_txt}"
    return True, f"all {len(modern)} modern 6/6{legacy_txt}"


def verdict_check(rows, symmetric_only=False):
    """A/B branch rule, or the explicit symmetric-only deployment decision.

    --symmetric-only does NOT relax coverage/acceptance/ledger/fill/arm gates;
    it only removes the gate-vs-symmetric selection rule because the operator
    has chosen the symmetric arm.  The historical A/B record stays intact.
    """
    if symmetric_only:
        duplicate = bs.duplicate_cohorts(rows)
        if duplicate:
            return False, f'duplicate cohort ({duplicate})'
        nonterminal = [r['cohort'] for r in rows
                       if r.get('marker_terminal') is False]
        if nonterminal:
            return False, f'non-terminal .done marker ({nonterminal})'
        return True, 'symmetric-only selected; A/B branch is not a live blocker'
    return bs.final_gate(rows)


def add(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:<16} {detail}", flush=True)


def arms_verdict(rc, out, expected=None):
    """Validate arms_readout output without treating an empty parse as success."""
    def integrity_tag(line):
        if '  ' in line:
            return line.rsplit('  ', 1)[-1].strip()
        parts = line.split()
        return ' '.join(parts[1:]) if len(parts) > 1 else ''

    arm_lines = [l for l in out.splitlines() if l.startswith('data/shadow')]
    if not arm_lines:
        return False, 'no arm lines parsed'
    if rc != 0:
        return False, f'arms_readout rc={rc}'
    # arms_readout puts the integrity tag after the final two-space separator;
    # "NOT OK" is two tokens and must not be mistaken for a clean "OK".
    bad_arms = [l for l in arm_lines if integrity_tag(l) != 'OK']
    if bad_arms:
        return False, f"{len(bad_arms)} arm(s) not OK"
    if expected is not None:
        # Long arm paths can run past the fixed-width column and touch the
        # policy text (e.g. ``data/shadow_c8s5cap $8000...``).  Match against
        # the known prefixes instead of splitting the line.
        got = set()
        for line in arm_lines:
            matches = [arm for arm in expected if line.startswith(arm)]
            if matches:
                got.add(max(matches, key=len))
        missing = sorted(set(expected) - got)
        if missing:
            return False, f"missing arm(s): {missing}"
    return True, f"all {len(arm_lines)} OK"


def criterion1_verdict(rows):
    """Modern batches must carry criterion-1; 10-14 is the documented legacy."""
    modern = [r for r in rows if r.get('cohort') not in LEGACY_ACCEPTANCE]
    missing = [r['cohort'][:10] for r in modern
               if 'c1_verdict' not in r]
    if missing:
        return False, f"missing criterion 1 in modern batches: {missing}"
    flips = [r['cohort'][:10] for r in rows
             if 'MODEL BETTER' in r.get('c1_verdict', '').upper()
             and abs(r.get('c1_t') or 0) >= 2]
    if flips:
        return False, f"recheck required: {flips}"
    return True, "no significant MODEL-better"


def preflight_ready(rc, out):
    """A non-zero exit or any line other than the terminal READY cannot pass."""
    lines = [line.strip() for line in (out or '').splitlines() if line.strip()]
    return rc == 0 and bool(lines) and lines[-1] == 'READY'


def parse_preflight_checks(out):
    """Parse verdict_preflight's fixed-width PASS/FAIL rows.

    final_audit used to collapse the entire preflight into one ``supervision``
    row.  That hid independent failures (preregistration, CLOB, disk) behind a
    misleading "1 failing: supervision" summary.  Return every parsed row so
    the caller can surface each real failure.
    """
    checks = []
    for line in (out or '').splitlines():
        m = re.match(r'^\s*\[(ok  |FAIL)\]\s+(.*)$', line)
        if not m:
            continue
        rest = m.group(2)
        parts = re.split(r'\s{2,}', rest, maxsplit=1)
        name = parts[0].strip()
        detail = parts[1].strip() if len(parts) > 1 else ''
        if name:
            checks.append((name, m.group(1) == 'ok  ', detail))
    return checks


def parse_live_gates(out):
    """Extract the JSON emitted by live_combined --check-live-gates."""
    text = (out or '').strip()
    if not text:
        return None
    try:
        payload = pmlib.loads_strict(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if start < 0 or end <= start:
            return None
        try:
            payload = pmlib.loads_strict(text[start:end + 1])
        except ValueError:
            return None
    return payload if isinstance(payload, dict) else None


def live_gate_checks(payload):
    """Turn the live-gate JSON into independent PASS/FAIL checks."""
    fields = (
        ('frozen profile', 'frozen_profile_ok', 'frozen_profile_reason'),
        ('forward gates', 'forward_gates_ok', 'forward_gates_reason'),
        ('paper config', 'paper_config_ok', 'paper_config_reason'),
        ('conclusion ready', 'conclusion_ready', 'conclusion_reason'),
    )
    out = []
    for label, ok_key, reason_key in fields:
        ok = bool(payload.get(ok_key))
        detail = payload.get(reason_key) or ('ok' if ok else f'{ok_key} is false')
        out.append((label, ok, str(detail)))
    return out


def audit_fills_verdict(rc, out):
    """Validate audit_fills.py's independent B replay, not just its exit code."""
    if rc != 0:
        return False, f'audit_fills rc={rc}: {(out or "").strip()[-200:]}'
    patterns = (
        r'checked (\d+) fills: (\d+) violations',
        r'pair-cap violations: (\d+)',
        r'fill-size violations: (\d+)',
    )
    vals = []
    for pat in patterns:
        m = re.search(pat, out or '')
        if not m:
            return False, f'cannot parse audit_fills output: {pat}'
        vals.append(tuple(int(x) for x in m.groups()))
    checked, bad = vals[0]
    pair_bad = vals[1][0]
    size_bad = vals[2][0]
    if checked <= 0:
        return False, 'audit_fills checked 0 fills'
    if bad or pair_bad or size_bad:
        return False, (f'checked {checked}: violations={bad}, '
                       f'pair-cap={pair_bad}, fill-size={size_bad}')
    return True, f'checked {checked} fills; 0 violations'


def fill_audit_verdict(rc, out, expected_arm=None):
    """Require successful expected-vs-booked coverage, not just no flags."""
    if rc != 0:
        return False, f'fill_audit rc={rc}: {(out or "").strip()[-200:]}'
    if not re.search(r'(?m)^window .*; flagged: none$', out or ''):
        return False, f'fill_audit did not report flagged: none: {(out or "").strip()[-200:]}'
    row_re = re.compile(
        r'^(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(\d+)s(?:\s+(.*))?$')
    arms = {}
    for line in (out or '').splitlines():
        m = row_re.match(line)
        if m:
            arms[m.group(1)] = dict(
                expected=int(m.group(2)), booked=int(m.group(3)),
                uncovered=int(m.group(4)), note=(m.group(7) or '').strip())
    if not arms:
        return False, 'fill_audit table had no arm rows'
    if expected_arm and expected_arm not in arms:
        return False, f'live arm missing from fill coverage: {expected_arm}'
    # fill_audit intentionally keeps historical arms for reproduction.  Their
    # state is allowed to be stale; only watchdog-active arms must produce a
    # current coverage verdict.  The live profile is checked explicitly above.
    active_arms = {f'data/{name}' for name in wd.ACTIVE_DAEMONS
                   if name.startswith('shadow')}
    bad = [(arm, d['uncovered']) for arm, d in arms.items()
           if arm in active_arms and d['uncovered']]
    if bad:
        return False, 'fills outside retained interval coverage: ' + ', '.join(
            f'{arm} uncovered={n}' for arm, n in bad)
    bad_note = [(arm, d['note']) for arm, d in arms.items()
                if arm in active_arms
                and ('no retained interval coverage' in d['note'].lower()
                     or 'stale_state' in d['note'].lower()
                     or 'flag' in d['note'].lower())]
    if bad_note:
        return False, f'incomplete fill coverage: {bad_note}'
    return True, (f'{len(arms)} arms covered; live arm={expected_arm or "-"}; '
                  'uncovered=0')


def unregistered_prereg_files(prereg_dir='data/prereg',
                              manifest='data/prereg/SHA256SUMS.txt'):
    """Registration JSON files that are absent from the append-only manifest."""
    registered = set()
    with open(manifest, encoding='utf-8') as fh:
        for line in fh:
            parts = line.strip().split(None, 1)
            if len(parts) != 2:
                continue
            registered.add(os.path.normpath(os.path.abspath(
                parts[1].strip().lstrip('*'))))
    out = []
    for path in sorted(glob.glob(os.path.join(prereg_dir, '*.json'))):
        if os.path.normpath(os.path.abspath(path)) not in registered:
            out.append(os.path.basename(path))
    return out


def coverage_label(row):
    res, tot = row.get('coverage_resolved'), row.get('coverage_total')
    if res is not None and tot is not None:
        return f'{res}/{tot}'
    return row.get('coverage_pct')


def run(cmd, timeout=600):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--symmetric-only', action='store_true',
                    help='operator chose symmetric market making; skip only the '
                         'A/B branch rule, keep all settlement/quality gates')
    a = ap.parse_args()
    print("FINAL AUDIT (read-only)")
    print("=" * 70)
    rows = bs.load_batches()
    bs.enrich_rows(rows)

    # 1. batches
    n = len(rows)
    add('batches', n >= 8, f"{n} reports with .done (need >=8)")

    # 2. coverage
    inc = [(r['cohort'][:10], coverage_label(r)) for r in rows
           if r.get('coverage_pct') is None or not bs.coverage_complete(r)]
    add('coverage', not inc, "all 100%" if not inc else f"incomplete: {inc}")

    # 3. acceptance (10-14 is the one documented legacy exception)
    ok_acc, acc_detail = acceptance_verdict(rows)
    add('acceptance', ok_acc, acc_detail)

    # 4. criterion 1
    ok_c1, c1_detail = criterion1_verdict(rows)
    add('criterion 1', ok_c1, c1_detail)

    # 5. batch deltas
    missing = [r['cohort'][:10] for r in rows if r.get('batch_delta') is None]
    add('batch deltas', not missing, "all computed" if not missing
        else f"missing: {missing}")

    # 6. mechanical verdict (or explicit symmetric-only decision)
    ok, why = verdict_check(rows, a.symmetric_only)
    add('verdict rule', ok, why)

    # 7. prereg hashes (shasum on macOS, sha256sum on Linux/VPS)
    rc, out = run(['shasum', '-a', '256', '-c', 'data/prereg/SHA256SUMS.txt'])
    if rc != 0 and 'No such file or directory' in out:
        rc, out = run(['sha256sum', '-c', 'data/prereg/SHA256SUMS.txt'])
    try:
        unregistered = unregistered_prereg_files()
    except Exception as exc:
        unregistered = [f'manifest error: {type(exc).__name__}: {exc}']
    prereg_ok = rc == 0 and not unregistered
    prereg_detail = ("all OK" if prereg_ok else
                     (f'unregistered: {unregistered}' if unregistered
                      else out.strip()[-200:]))
    add('prereg hashes', prereg_ok, prereg_detail)

    # 8. ledger
    rc, out = run(['python3', 'scripts/ledger_audit.py',
                   '--state-dir', 'data/shadow',
                   '--state-dir', 'data/shadow_vg',
                   '--state-dir', B_STATE_DIR])
    add('ledger', rc == 0 and 'ledger audit: OK' in out,
        'OK' if 'ledger audit: OK' in out else out.strip()[-200:])

    # 9. fills
    rc, out = run(['python3', 'scripts/fill_audit.py', '--window', '7200'])
    ok_fill, fill_detail = fill_audit_verdict(
        rc, out, expected_arm=B_STATE_DIR)
    add('fills', ok_fill, fill_detail)

    # 9b. Independent B replay: print -> interval -> booked size/pair cap.
    rc, out = run(['python3', 'scripts/audit_fills.py',
                   '--state', os.path.join(B_STATE_DIR, 'state.json'),
                   '--events', os.path.join(B_STATE_DIR, 'events.jsonl')])
    ok_b, b_detail = audit_fills_verdict(rc, out)
    add('B fill replay', ok_b, b_detail)

    # 10. arms
    rc, out = run(['python3', 'scripts/arms_readout.py'])
    import arms_readout as ar
    expected_arms = {arm for arm, _note, _pol in ar.ARMS
                     if os.path.exists(os.path.join(arm, 'state.json'))}
    ok_arms, arms_detail = arms_verdict(rc, out, expected=expected_arms)
    add('arms', ok_arms, arms_detail)

    # 11. live-money gates.  These are separate from the historical batch
    # verdict: a legacy FINAL-GATE READY must never authorize the B desk.
    rc, out = run(['python3', 'scripts/live_combined.py', '--profile',
                   LIVE_PROFILE, '--check-live-gates'])
    payload = parse_live_gates(out)
    if payload is None:
        add('live gates', False, f'cannot parse live gate output: {out.strip()[-200:]}')
    else:
        for label, ok_live, detail in live_gate_checks(payload):
            add(f'live {label}', ok_live, detail)

    # 12. supervision / operational preflight.  Surface each preflight FAIL
    # independently instead of hiding them inside one aggregate row.
    rc, out = run(['python3', 'scripts/verdict_preflight.py'])
    checks = parse_preflight_checks(out)
    if not checks:
        add('supervision', False,
            f'preflight produced no parseable checks: {out.strip()[-200:]}')
    else:
        by_name = {name: (ok, detail) for name, ok, detail in checks}
        sup = by_name.get('supervision')
        if sup is None:
            add('supervision', False, 'preflight did not report supervision')
        else:
            add('supervision', *sup)
        for name, ok_pre, detail in checks:
            if name == 'supervision':
                continue
            if not ok_pre:
                add(f'preflight {name}', False, detail)
        if rc != 0 and all(ok for _name, ok, _detail in checks):
            add('preflight', False, f'preflight rc={rc} without a parsed failure')

    print("=" * 70)
    return summarize(RESULTS, symmetric_only=a.symmetric_only)


def summarize(results, symmetric_only=False):
    """Exit code + final line from a list of (name, ok, detail)."""
    if not results:
        print("FINAL AUDIT: NOT READY (no checks ran)")
        return 1
    failed = [n for n, ok, _ in results if not ok]
    if failed:
        print(f"FINAL AUDIT: NOT READY ({len(failed)} failing: {', '.join(failed)})")
        return 1
    if symmetric_only:
        print("SYMMETRIC-LIVE AUDIT: ALL CHECKS PASSED — safe to deploy "
              "the symmetric arm (A/B branch not evaluated)")
    else:
        print("FINAL AUDIT: ALL CHECKS PASSED — safe to write FINAL")
    return 0


if __name__ == '__main__':
    sys.exit(main())
