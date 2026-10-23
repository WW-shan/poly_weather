#!/usr/bin/env python3
"""Tests for target_copy_signal helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_copy_signal as tcs


def test_price_band_boundaries():
    assert tcs.price_band('no', 0.799) == 'NO<0.80'
    assert tcs.price_band('no', 0.80) == 'NO0.80-0.90'
    assert tcs.price_band('no', 0.90) == 'NO0.90-0.95'
    assert tcs.price_band('yes', 0.10) == 'YES0.10-0.20'
    assert tcs.price_band('yes', 0.70) == 'YES>=0.70'


def test_first_copy_fill_skips_wrong_side_and_respects_horizon():
    rows = [(100, 'BUY', 0.90, 5), (110, 'SELL', 0.91, 5),
            (120, 'SELL', 0.90, 3), (200, 'SELL', 0.90, 10)]
    assert tcs.first_copy_fill(rows, 100, 150, 0.90, 5) == (120, 3.0)
    assert tcs.first_copy_fill(rows, 100, 119, 0.90, 5) is None
    assert tcs.first_copy_fill(rows, 100, 250, 0.90, 5) == (120, 3.0)


def test_aggregate_target_and_copy_pnl():
    signals = [dict(ts=100, asset='a', cond='c', side='no', price=0.89, size=5)]
    prints = {'a': [(120, 'SELL', 0.89, 10)]}
    settled = {'c': {'no': True, 'yes': False}}
    out = tcs.aggregate(signals, prints, settled, delay=10, horizon=60, max_size=5)
    row = out['NO0.80-0.90']
    assert row['signals'] == 1
    assert row['target_shares'] == 5.0
    assert abs(row['target_pnl'] - 0.55) < 1e-12
    assert row['copy_fills'] == 1
    assert row['copy_shares'] == 5.0
    assert abs(row['copy_pnl'] - 0.55) < 1e-12


if __name__ == '__main__':
    raise SystemExit('run with pytest')
