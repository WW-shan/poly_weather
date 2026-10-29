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

    assert fa.LIVE_PROFILE == 'b250_atcap3c'
    assert fa.B_STATE_DIR == fa.lc.PAPER_STATES[fa.LIVE_PROFILE]
    assert 's250_atcap3c' in fa.B_STATE_DIR
    print("final_audit: fill/ledger checks target the live profile : OK")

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
    ok, why = fa.arms_verdict(0, 'data/shadow NOT OK\n')
    assert not ok and 'not OK' in why, (ok, why)
    ok, why = fa.arms_verdict(0, 'data/shadow OK\n',
                              expected={'data/shadow', 'data/shadow_vg'})
    assert not ok and 'missing' in why, (ok, why)
    ok, why = fa.arms_verdict(
        0, 'data/shadow     symmetric  OK\n'
           'data/shadow_c8s5cap $8000 + 5 shares  OK\n',
        expected={'data/shadow', 'data/shadow_c8s5'})
    assert ok, (ok, why)
    print("final_audit: empty arm output cannot pass : OK")

    c1_rows = [
        dict(cohort='2026-10-14T12:00:00Z'),
        dict(cohort='2026-10-15T12:00:00Z', c1_verdict='MARKET BETTER',
             c1_t=1.0),
    ]
    ok, why = fa.criterion1_verdict(c1_rows)
    assert ok, why
    missing = c1_rows + [dict(cohort='2026-10-16T12:00:00Z')]
    ok, why = fa.criterion1_verdict(missing)
    assert not ok and 'missing' in why, (ok, why)
    flip = c1_rows + [dict(cohort='2026-10-16T12:00:00Z',
                           c1_verdict='MODEL BETTER', c1_t=2.5)]
    ok, why = fa.criterion1_verdict(flip)
    assert not ok and 'recheck' in why, (ok, why)
    print("final_audit: modern criterion1 must exist : OK")

    assert fa.preflight_ready(0, 'ok\nREADY\n')
    assert not fa.preflight_ready(1, 'NOT READY (1 failure(s))\n')
    assert not fa.preflight_ready(0, 'NOT READY (1 failure(s))\n')
    assert not fa.preflight_ready(0, 'READY\nNOT READY (1 failure(s))\n')
    print("final_audit: preflight terminal READY only : OK")

    checks = fa.parse_preflight_checks(
        '  [FAIL] supervision            expected exactly 1 each; got oos_watch:0\n'
        '  [ok  ] ledger                 data/shadow: real=0 stale=0\n'
        '  [FAIL] prereg[2026-10-26]     0 file(s), 0 rows\n'
        '  [FAIL] clob reachable         no registration rows to probe\n')
    assert [c[0] for c in checks] == ['supervision', 'ledger',
                                      'prereg[2026-10-26]', 'clob reachable'], checks
    assert [c[1] for c in checks] == [False, True, False, False], checks
    assert 'expected exactly 1' in checks[0][2], checks
    print("final_audit: all preflight failures parse  : OK")

    payload = dict(frozen_profile_ok=True, frozen_profile_reason='',
                   forward_gates_ok=False,
                   forward_gates_reason='120h gate has not passed',
                   paper_config_ok=False,
                   paper_config_reason='no config fingerprint',
                   conclusion_ready=False,
                   conclusion_reason='CONCLUSION_READY is false')
    live = {name: (ok, detail)
            for name, ok, detail in fa.live_gate_checks(payload)}
    assert live['frozen profile'][0] is True
    assert live['forward gates'][0] is False
    assert live['paper config'][0] is False
    assert live['conclusion ready'][0] is False
    assert fa.parse_live_gates('noise\n' + __import__('json').dumps(payload) + '\n') == payload
    assert fa.parse_live_gates('{"x": 1, "x": 2}') is None
    print("final_audit: live gates remain independent : OK")

    ok, why = fa.audit_fills_verdict(
        0, 'checked 244 fills: 0 violations, 231 unverifiable\n'
           'merged sets: 100  pair-cap violations: 0\n'
           'fill-size violations: 0\n')
    assert ok and '244' in why, (ok, why)
    ok, why = fa.audit_fills_verdict(
        0, 'checked 244 fills: 1 violations\n'
           'merged sets: 100  pair-cap violations: 0\n'
           'fill-size violations: 0\n')
    assert not ok and 'violations=1' in why, (ok, why)
    print("final_audit: B fill replay parser          : OK")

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


def test_prereg_manifest_rejects_unregistered_json(tmp_path):
    prereg = tmp_path / 'prereg'
    prereg.mkdir()
    (prereg / 'registered.json').write_text('{}')
    (prereg / 'unregistered.json').write_text('{}')
    manifest = prereg / 'SHA256SUMS.txt'
    manifest.write_text(
        '0' * 64 + '  ' + str(prereg / 'registered.json') + '\n')
    assert fa.unregistered_prereg_files(
        str(prereg), str(manifest)) == ['unregistered.json']


def test_fill_audit_requires_live_arm_and_full_interval_coverage():
    live = fa.B_STATE_DIR
    good = (
        f'data/shadow 10 2 0 0.20 5s ok\n'
        f'{live} 10 2 0 0.20 5s ok\n'
        'window 2.0h; flagged: none\n')
    ok, why = fa.fill_audit_verdict(0, good, expected_arm=live)
    assert ok, why
    bad = good.replace(f'{live} 10 2 0 0.20 5s ok\n', '')
    ok, why = fa.fill_audit_verdict(0, bad, expected_arm=live)
    assert not ok and 'live arm missing' in why, (ok, why)
    bad = good.replace(f'{live} 10 2 0 0.20 5s ok',
                       f'{live} 10 2 3 0.20 5s ok')
    ok, why = fa.fill_audit_verdict(0, bad, expected_arm=live)
    assert not ok and 'uncovered=3' in why, (ok, why)
    bad = good.replace(f'{live} 10 2 0 0.20 5s ok',
                       f'{live} 0 0 0 - 5s no retained interval coverage')
    ok, why = fa.fill_audit_verdict(0, bad, expected_arm=live)
    assert not ok and 'coverage' in why, (ok, why)


def test_symmetric_only_still_rejects_duplicate_cohorts():
    rows = [dict(cohort='same', accept='6/6') for _ in range(2)]
    ok, why = fa.verdict_check(rows, symmetric_only=True)
    assert not ok and 'duplicate cohort' in why, (ok, why)


def test_fill_audit_ignores_archived_stale_arms_but_rejects_active_stale_arm():
    live = fa.B_STATE_DIR
    out = (
        'data/shadow_nc 0 0 0 - 337090s STALE_STATE: not a current fill verdict\n'
        f'{live} 10 2 0 0.20 5s ok\n'
        'window 2.0h; flagged: none\n')
    ok, why = fa.fill_audit_verdict(0, out, expected_arm=live)
    assert ok, why
    out = (
        'data/shadow 0 0 0 - 337090s STALE_STATE: not a current fill verdict\n'
        f'{live} 10 2 0 0.20 5s ok\n'
        'window 2.0h; flagged: none\n')
    ok, why = fa.fill_audit_verdict(0, out, expected_arm=live)
    assert not ok and 'incomplete fill coverage' in why, (ok, why)
