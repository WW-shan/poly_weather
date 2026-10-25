#!/usr/bin/env python3
"""Offline regression for final_audit's PASS/FAIL aggregation.

The full audit hits the network and is meant for the FINAL moment; this test
pins the decision logic: one failing item must make the whole audit fail.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import final_audit as fa


def main():
    assert fa.summarize([('a', True, ''), ('b', True, '')]) == 0
    assert fa.summarize([('a', True, ''), ('b', False, 'x')]) == 1
    assert fa.summarize([]) == 1
    print("final_audit: all-pass -> 0, any-fail -> 1 : OK")

    rows = [dict(cohort='2026-10-14T12:00:00Z', accept='no'),
            dict(cohort='2026-10-15T12:00:00Z', accept='6/6')]
    ok, detail = fa.acceptance_verdict(rows)
    assert ok and 'legacy' in detail and '10-14' in detail, detail
    rows.append(dict(cohort='2026-10-19T12:00:00Z', accept='no'))
    ok, detail = fa.acceptance_verdict(rows)
    assert not ok and '10-19' in detail, detail
    ok, detail = fa.acceptance_verdict([rows[0]])
    assert not ok and 'no modern' in detail, detail
    print("final_audit: legacy acceptance exempt, modern must be 6/6 : OK")

    assert fa.arms_verdict(0, 'data/shadow OK\n') == (True, 'all 1 OK')
    ok, why = fa.arms_verdict(0, '')
    assert not ok and 'no arm lines' in why, (ok, why)
    ok, why = fa.arms_verdict(0, 'data/shadow BAD\n')
    assert not ok and 'not OK' in why, (ok, why)
    print("final_audit: empty arm output cannot pass : OK")

    real_gate = fa.bs.final_gate
    fa.bs.final_gate = lambda rows: (False, 'A/B unresolved')
    try:
        assert fa.verdict_check(rows) == (False, 'A/B unresolved')
        ok, why = fa.verdict_check(rows, symmetric_only=True)
        assert ok and 'symmetric-only' in why, (ok, why)
    finally:
        fa.bs.final_gate = real_gate
    print("final_audit: symmetric-only skips only the A/B branch : OK")
    print("ALL FINAL_AUDIT TESTS PASSED")


if __name__ == '__main__':
    main()
