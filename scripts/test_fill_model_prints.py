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
        out = fm.load_prints(gt, trades)
        got = [(x['ts'], x['wallet']) for x in out]
        assert got == [(100, '0xAA'), (100, '0xbb'), (200, '0xdd')], got


def test_supplement_rows_survive_when_authority_has_no_key():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xaa', ts=100)])
        write(trades, [row('0xbb', ts=200), row('0xcc', ts=200)])
        out = fm.load_prints(gt, trades)
        assert sorted(x['wallet'] for x in out) == ['0xaa', '0xbb', '0xcc']


if __name__ == '__main__':
    test_wallet_collisions_and_source_authority()
    test_supplement_rows_survive_when_authority_has_no_key()
    print('fill_model print de-dup                  : OK')
