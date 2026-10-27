#!/usr/bin/env python3
"""Offline tests for audit_share_conservation.py."""
import json
import os
import sys
import tempfile
import shutil
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_share_conservation as sc


def buy(cond, leg, size, ts=1, tx=None):
    return dict(type='TRADE', conditionId=cond, outcomeIndex=0 if leg == 'yes' else 1,
                outcome=leg, side='BUY', size=size, timestamp=ts,
                transactionHash=tx or f'{cond}-{leg}-{ts}-buy')


def sell(cond, leg, size, ts=1, tx=None):
    return dict(type='TRADE', conditionId=cond, outcomeIndex=0 if leg == 'yes' else 1,
                outcome=leg, side='SELL', size=size, timestamp=ts,
                transactionHash=tx or f'{cond}-{leg}-{ts}-sell')


def test_clean_pair_and_merge():
    rows = [buy('c', 'yes', 10), buy('c', 'no', 10),
            dict(type='MERGE', conditionId='c', size=10, timestamp=2)]
    state, violations, unresolved, unsupported, _ = sc.replay(rows)
    assert not violations and not unresolved and not unsupported
    assert state['c'] == {'yes': 0.0, 'no': 0.0}


def test_negative_merge_is_a_violation():
    rows = [buy('c', 'yes', 5),
            dict(type='MERGE', conditionId='c', size=6, timestamp=2)]
    _, violations, _, _, _ = sc.replay(rows)
    assert len(violations) == 2
    assert {v['leg'] for v in violations} == {'yes', 'no'}


def test_sell_and_redeem_conserve():
    rows = [buy('c', 'yes', 10), sell('c', 'yes', 4),
            dict(type='REDEEM', conditionId='c', outcomeIndex=0,
                 outcome='yes', size=6, timestamp=3)]
    state, violations, _, _, _ = sc.replay(rows)
    assert not violations
    assert state['c']['yes'] == 0.0


def test_conversion_is_unresolved():
    rows = [dict(type='CONVERSION', conditionId='c', size=5, timestamp=1)]
    _, _, unresolved, _, _ = sc.replay(rows)
    assert unresolved == {'c'}


def test_duplicate_activity_rows_are_deduped(tmp_path):
    row = buy('c', 'yes', 10, tx='same')
    path = tmp_path / 'a.jsonl'
    path.write_text(json.dumps(row) + '\n' + json.dumps(row) + '\n')
    rows, bad = sc.load_rows([str(path)])
    assert not bad and len(rows) == 1


def test_opening_position_is_consumed_by_merge():
    rows = [buy('c', 'no', 5),
            dict(type='MERGE', conditionId='c', size=5, timestamp=2)]
    state, violations, _, _, _ = sc.replay(
        rows, opening={'c': {'yes': 5, 'no': 0}})
    assert not violations
    assert state['c'] == {'yes': 0.0, 'no': 0.0}


def test_missing_leg_fails_closed():
    rows = [dict(type='TRADE', conditionId='c', side='BUY', size=5,
                 timestamp=1)]
    _, _, _, unsupported, _ = sc.replay(rows)
    assert unsupported['TRADE:missing_leg'] == 1


def test_position_comparison():
    computed = {'c': {'yes': 5.0, 'no': 0.0}}
    assert not sc.compare_positions(computed, {'c': {'yes': 5.0}})
    bad = sc.compare_positions(computed, {'c': {'yes': 4.0}})
    assert len(bad) == 1 and bad[0]['delta'] == 1.0


def test_load_positions_jsonl(tmp_path):
    path = tmp_path / 'positions.jsonl'
    path.write_text(json.dumps(dict(conditionId='c', outcome='Yes',
                                    size=7)) + '\n')
    assert sc.load_positions(str(path)) == {'c': {'yes': 7.0, 'no': 0.0}}


def main():
    d = Path(tempfile.mkdtemp(prefix='share-conservation-'))
    try:
        test_clean_pair_and_merge()
        test_negative_merge_is_a_violation()
        test_sell_and_redeem_conserve()
        test_conversion_is_unresolved()
        test_duplicate_activity_rows_are_deduped(d)
        test_opening_position_is_consumed_by_merge()
        test_missing_leg_fails_closed()
        test_position_comparison()
        test_load_positions_jsonl(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print('share conservation tests: OK')


if __name__ == '__main__':
    main()
