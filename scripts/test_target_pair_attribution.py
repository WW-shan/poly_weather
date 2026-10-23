#!/usr/bin/env python3
"""Tests for target_pair_attribution helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_pair_attribution as tpa


def test_aggregate_uses_share_weighted_vwap():
    rows = [
        dict(shares=100.0, avg=0.20, pnl=10.0, cur=1.0,
             end='2026-10-20', title='x'),
        dict(shares=300.0, avg=0.40, pnl=-6.0, cur=1.0,
             end='2026-10-20', title='x'),
    ]
    out = tpa.aggregate(rows)
    assert out['shares'] == 400.0
    assert abs(out['avg'] - 0.35) < 1e-12
    assert out['pnl'] == 4.0


def test_paired_conditions_separates_lock_and_residual():
    legs = {
        'c1': {
            'yes': [dict(shares=100.0, avg=0.20, pnl=10.0, cur=1.0,
                         end='2026-10-20', title='x')],
            'no': [dict(shares=50.0, avg=0.70, pnl=2.0, cur=0.0,
                        end='2026-10-20', title='x')],
        },
        'c2': {
            'yes': [dict(shares=10.0, avg=0.30, pnl=1.0, cur=0.5,
                         end='2026-10-21', title='y')],
        },
    }
    rows = tpa.paired_conditions(legs)
    assert len(rows) == 1
    row = rows[0]
    assert row['matched'] == 50.0
    assert abs(row['pair_cost'] - 0.90) < 1e-12
    assert abs(row['pair_lock'] - 5.0) < 1e-12
    assert abs(row['residual'] - 7.0) < 1e-12
    assert row['winner'] == 'YES'


def test_yes_band_boundaries():
    assert tpa.yes_band(0.049) == '0.00-0.05'
    assert tpa.yes_band(0.05) == '0.05-0.10'
    assert tpa.yes_band(0.20) == '0.20-0.30'
    assert tpa.yes_band(0.90) == '0.90-1.01'


if __name__ == '__main__':
    raise SystemExit('run with pytest')
