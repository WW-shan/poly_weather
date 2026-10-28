#!/usr/bin/env python3
"""Tests for target_residual_robustness attribution helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_residual_robustness as trr


def test_pair_lock_and_residual_split():
    legs = {
        'c1': {
            'yes': [dict(shares=100.0, avg=0.20, pnl=80.0,
                         cur=1.0, end='2026-10-01', event='e1')],
            'no': [dict(shares=100.0, avg=0.70, pnl=-70.0,
                        cur=0.0, end='2026-10-01', event='e1')],
        },
    }
    row = trr.paired_conditions(legs)[0]
    assert abs(row['pair_lock'] - 10.0) < 1e-12
    assert abs(row['residual']) < 1e-12
    assert abs(row['total'] - 10.0) < 1e-12


def test_unmatched_inventory_is_residual():
    legs = {
        'c1': {
            'yes': [dict(shares=100.0, avg=0.20, pnl=80.0,
                         cur=1.0, end='2026-10-01', event='e1')],
            'no': [dict(shares=50.0, avg=0.70, pnl=-35.0,
                        cur=0.0, end='2026-10-01', event='e1')],
        },
    }
    row = trr.paired_conditions(legs)[0]
    assert abs(row['pair_lock'] - 5.0) < 1e-12
    assert abs(row['residual'] - 40.0) < 1e-12


def test_nonfinal_price_is_not_resolved():
    legs = {
        'c1': {
            'yes': [dict(shares=10.0, avg=0.20, pnl=0.0,
                         cur=0.95, end='2026-10-01', event='e1')],
            'no': [dict(shares=10.0, avg=0.70, pnl=0.0,
                        cur=0.05, end='2026-10-01', event='e1')],
        },
    }
    row = trr.paired_conditions(legs)[0]
    assert row['resolved'] is False
    assert row['winner'] == '?'


def test_bands_and_concentration():
    assert trr.yes_band(0.30) == '0.30-0.50'
    assert trr.pair_cost_band(0.99) == '0.95-1.00'
    rows = [
        dict(total=10.0, pair_lock=4.0, residual=6.0, event='e1'),
        dict(total=-2.0, pair_lock=-1.0, residual=-1.0, event='e2'),
    ]
    concentration = trr.concentration(rows, 'residual')
    assert concentration['total'] == 5.0
    assert concentration['condition_top1'] == 6.0


if __name__ == '__main__':
    raise SystemExit('run with pytest')
