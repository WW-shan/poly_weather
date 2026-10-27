#!/usr/bin/env python3
"""Regressions for the target clean-six activity benchmark."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_clean6 as tc
import target_first_leg as tfl


def activity_row(ts, cond, size, price, side='BUY', typ='TRADE',
                 outcome='Yes', tx='tx'):
    return dict(
        timestamp=ts, conditionId=cond, type=typ, size=size,
        usdcSize=(size * price if typ == 'TRADE' else size),
        price=price, side=side, outcome=outcome,
        title='Will the highest temperature in X be 20C?',
        transactionHash=tx)


def test_load_window_half_open_excludes_boundary():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'window.jsonl')
        rows = [
            activity_row(99, 'c1', 1, 0.2, tx='before'),
            activity_row(100, 'c1', 2, 0.2, tx='start'),
            activity_row(199, 'c1', 3, 0.2, tx='inside'),
            activity_row(200, 'c1', 4, 0.2, tx='end'),
        ]
        with open(path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        by_cond = tfl.load_window(path, start=100, end=200)
        assert sum(x['size'] for x in by_cond['c1']['buys']) == 5


def test_summarize_window_half_open_and_pair_accounting():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'window.jsonl')
        rows = [
            activity_row(100, 'c1', 10, 0.20, side='BUY', outcome='Yes',
                         tx='yes'),
            activity_row(101, 'c1', 10, 0.70, side='BUY', outcome='No',
                         tx='no'),
            activity_row(102, 'c1', 5, 0, typ='MERGE', tx='merge'),
            activity_row(200, 'c1', 99, 0.20, side='BUY', outcome='Yes',
                         tx='boundary'),
        ]
        with open(path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        out = tc.summarize_window(
            'b15', '1970-01-01T00:01:40Z', '1970-01-01T00:03:20Z',
            path, {'c1': 'yes'})
        assert out['conditions'] == 1
        assert out['shares'] == 20
        assert abs(out['total'] - 1.0) < 1e-12
        assert abs(out['pair_lock'] - 0.5) < 1e-12
        assert abs(out['residual'] - 0.5) < 1e-12
        assert abs(out['merged_shares'] - 5.0) < 1e-12
        assert abs(out['merge_share_ratio'] - 0.25) < 1e-12
        assert out['unresolved'] == 0


def test_aggregate_keeps_merge_decomposition():
    rows = [
        dict(conditions=1, shares=20.0, total=1.0, pair_lock=0.5,
             residual=0.5, merged_shares=5.0),
        dict(conditions=2, shares=10.0, total=2.0, pair_lock=1.5,
             residual=0.5, merged_shares=4.0),
    ]
    out = tc.aggregate(rows)
    assert out['windows'] == 2 and out['conditions'] == 3
    assert out['shares'] == 30.0 and out['total'] == 3.0
    assert out['pair_lock'] == 2.0 and out['residual'] == 1.0
    assert out['merged_shares'] == 9.0
    assert abs(out['merge_share_ratio'] - 0.3) < 1e-12


if __name__ == '__main__':
    raise SystemExit('run with pytest')
