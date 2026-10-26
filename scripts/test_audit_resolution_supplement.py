#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_resolution_supplement as ars


def _market(cond='0xabc'):
    return {
        'condition_id': cond,
        'closed': True,
        'closed_time': '2026-10-26 06:12:51.825762+00',
        'end_date': '2026-10-25T12:00:00Z',
        'outcomes': ['Yes', 'No'],
        'outcome_prices': ['0', '1'],
        'uma_resolution_status': 'resolved',
    }


def test_gamma_winner_requires_definite_prices():
    assert ars.gamma_winner(_market()) == {'yes': False, 'no': True}
    row = dict(_market(), outcome_prices=['0.5', '0.5'])
    assert ars.gamma_winner(row) is None
    row = dict(_market(), outcomes=['Up', 'Down'])
    assert ars.gamma_winner(row) is None


def test_audit_accepts_aligned_evidence():
    gamma = {'0xabc': _market()}
    cache = {'0xabc': {'yes': False, 'no': True}}
    times = {'0xabc': 1792995171}
    ends = {'0xabc': 1792929600}
    errors, counts = ars.audit_conditions(
        {'0xabc'}, gamma, cache, times, ends,
        replay_settled={'0xabc': {'yes': False, 'no': True}})
    assert errors == [], errors
    assert counts['gamma_cache_agree'] == 1
    assert counts['gamma_time_agree'] == 1
    assert counts['replay_settlements_checked'] == 1


def test_audit_rejects_missing_cache_and_wrong_time():
    gamma = {'0xabc': _market()}
    errors, _counts = ars.audit_conditions(
        {'0xabc', '0xdef'}, gamma, {}, {'0xabc': 1}, {})
    assert any('missing Gamma market: 0xdef' in e for e in errors), errors
    assert any('settlement cache winner is not definite: 0xabc' in e
               for e in errors), errors
    assert any('closedTime/Gamma mismatch: 0xabc' in e for e in errors), errors


def test_audit_rejects_non_resolved_uma_status():
    market = dict(_market(), uma_resolution_status='disputed')
    errors, _counts = ars.audit_conditions(
        {'0xabc'}, {'0xabc': market},
        {'0xabc': {'yes': False, 'no': True}},
        {'0xabc': 1792995171}, {'0xabc': 1792929600})
    assert any('UMA status is not resolved' in e for e in errors), errors


def test_audit_requires_end_when_requested():
    errors, _counts = ars.audit_conditions(
        {'0xabc'}, {'0xabc': _market()},
        {'0xabc': {'yes': False, 'no': True}},
        {'0xabc': 1792995171}, {}, require_end=True)
    assert any('universe endDate missing' in e for e in errors), errors


def test_load_gamma_markets_rejects_duplicates(tmp_path):
    p = tmp_path / 'gamma.json'
    p.write_text(json.dumps({'markets': [
        _market(), _market(),
    ]}))
    rows, duplicates = ars.load_gamma_markets(str(p))
    assert set(rows) == {'0xabc'}
    assert duplicates == ['0xabc']


def test_load_replay_conditions_can_include_settled(tmp_path):
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps({
        'fills': [{'cond': '0xabc'}],
        'settled': {'0xabc': {'yes': False, 'no': True},
                    '0xdef': {'yes': True, 'no': False}},
        'summary': {},
    }))
    fills, settled = ars.load_replay_conditions([str(p)])
    assert fills == {'0xabc'} and settled == set()
    fills, settled = ars.load_replay_conditions([str(p)], include_settled=True)
    assert fills == {'0xabc'} and settled == {'0xabc', '0xdef'}


def main():
    test_gamma_winner_requires_definite_prices()
    test_audit_accepts_aligned_evidence()
    test_audit_rejects_missing_cache_and_wrong_time()
    test_audit_rejects_non_resolved_uma_status()
    test_audit_requires_end_when_requested()
    test_load_replay_conditions_can_include_settled()
    print('resolution supplement audit tests: OK')


if __name__ == '__main__':
    main()
