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
 10. arms           every shadow arm passes integrity checks
 11. supervision    every watchdog-managed daemon is alive

Exit 0 only when every item PASSes.  Usage: python3 scripts/final_audit.py
"""
import os, sys, subprocess, hashlib, json, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import batch_summary as bs  # noqa: E402

RESULTS = []
LEGACY_ACCEPTANCE = {'2026-10-14T12:00:00Z'}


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
    add('prereg hashes', rc == 0, "all OK" if rc == 0 else out.strip()[-200:])

    # 8. ledger
    rc, out = run(['python3', 'scripts/ledger_audit.py'])
    add('ledger', rc == 0 and 'ledger audit: OK' in out,
        'OK' if 'ledger audit: OK' in out else out.strip()[-200:])

    # 9. fills
    rc, out = run(['python3', 'scripts/fill_audit.py', '--window', '7200'])
    flagged = 'flagged: none' in out
    add('fills', rc == 0 and flagged, 'no flags' if flagged else out.strip()[-200:])

    # 10. arms
    rc, out = run(['python3', 'scripts/arms_readout.py'])
    import arms_readout as ar
    expected_arms = {arm for arm, _note, _pol in ar.ARMS
                     if os.path.exists(os.path.join(arm, 'state.json'))}
    ok_arms, arms_detail = arms_verdict(rc, out, expected=expected_arms)
    add('arms', ok_arms, arms_detail)

    # 11. supervision
    rc, out = run(['python3', 'scripts/verdict_preflight.py'])
    ready = preflight_ready(rc, out)
    add('supervision', ready, 'preflight READY' if ready else out.strip()[-200:])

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
