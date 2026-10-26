#!/usr/bin/env python3
"""Regression for print-source dedupe: wallet collisions are real trades."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_model as fm


def write(path, rows):
    with open(path, 'w') as fh:
        for row in rows:
            fh.write(json.dumps(row) + '\n')


def row(wallet, ts=100, size=50):
    return dict(ts=ts, cond='c1', asset='a1', price=0.9, size=size,
                side='BUY', wallet=wallet)


def test_wallet_collisions_and_source_authority():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xAA'), row('0xAA'), row('0xbb')])
        write(trades, [row('0xaa'), row('0xcc'), row('0xdd', ts=200)])
        out = fm.load_prints(gt, trades, amap={})
        got = [(x['ts'], x['wallet']) for x in out]
        assert got == [(100, '0xAA'), (100, '0xbb'), (200, '0xdd')], got


def test_supplement_rows_survive_when_authority_has_no_key():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xaa', ts=100)])
        write(trades, [row('0xbb', ts=200), row('0xcc', ts=200)])
        out = fm.load_prints(gt, trades, amap={})
        assert sorted(x['wallet'] for x in out) == ['0xaa', '0xbb', '0xcc']


def test_same_asset_under_two_conditions_is_one_trade():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xaa'), dict(row('0xaa'), cond='c2')])
        write(trades, [])
        out = fm.load_prints(gt, trades, amap={'a1': ('c1', 'yes')})
        assert len(out) == 1, out
        assert out[0]['cond'] == 'c1', out


def test_asset_map_refuses_conflicting_token_ownership():
    with tempfile.TemporaryDirectory() as td:
        uni = os.path.join(td, 'universe.json')
        with open(uni, 'w') as fh:
            json.dump([
                dict(conditionId='c1', yes='y1', no='n1'),
                dict(conditionId='c2', yes='y1', no='n2'),
            ], fh)
        try:
            fm.asset_map(paths=(uni,))
        except ValueError as exc:
            assert 'maps to both' in str(exc)
        else:
            raise AssertionError('conflicting token ownership was accepted')


if __name__ == '__main__':
    test_wallet_collisions_and_source_authority()
    test_supplement_rows_survive_when_authority_has_no_key()
    test_same_asset_under_two_conditions_is_one_trade()
    test_asset_map_refuses_conflicting_token_ownership()
    print('fill_model print de-dup                  : OK')
