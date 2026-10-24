#!/usr/bin/env python3
"""Tests for target first-leg/pair-sequence attribution."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_first_leg as tfl


def buy(ts, side, price, size):
    return dict(ts=ts, side=side, price=price, size=size)


def test_outcomes_prefer_settled_and_reject_near_final_marks():
    settled = {'c-settled': {'yes': False, 'no': True}}
    closed = {
        'c-settled': {'yes': 0.0, 'no': 1.0},
        'c-near': {'yes': 0.9995, 'no': 0.0005},
        'c-exact': {'no': 1.0},
        'c-conflict': {'yes': 0.0, 'no': 0.0},
    }
    got = tfl.build_outcomes(settled, closed)
    assert got == {'c-settled': 'no', 'c-exact': 'no'}, got


def test_condition_record_uses_first_buy_and_opposite_delay():
    rec = dict(title='Highest temperature test', merge_shares=40.0, buys=[
        buy(200, 'no', 0.90, 20.0),
        buy(100, 'no', 0.80, 10.0),
        buy(500, 'yes', 0.10, 40.0),
    ])
    row = tfl.condition_record('2026-10-20', 'c1', rec, 'no')
    assert row['first_side'] == 'no'
    assert row['first_price'] == 0.80
    assert row['second_side'] == 'yes'
    assert abs(row['delay_h'] - 400 / 3600) < 1e-12
    assert row['merged'] == 30.0
    assert row['both_sides'] is True


def test_pair_lock_and_residual_reconcile_to_cash_pnl():
    rec = dict(title='Highest temperature test', merge_shares=60.0, buys=[
        buy(1, 'yes', 0.20, 100.0),
        buy(2, 'no', 0.70, 100.0),
    ])
    yes_win = tfl.condition_record('2026-10-20', 'c1', rec, 'yes')
    no_win = tfl.condition_record('2026-10-20', 'c1', rec, 'no')
    assert abs(yes_win['pair_lock'] - 6.0) < 1e-12
    assert abs(yes_win['residual'] - 4.0) < 1e-12
    assert abs(yes_win['total'] - 10.0) < 1e-12
    assert abs(no_win['residual'] - 4.0) < 1e-12
    assert abs(no_win['total'] - 10.0) < 1e-12


def test_merge_is_capped_at_min_side_inventory():
    rec = dict(title='Highest temperature test', merge_shares=99.0, buys=[
        buy(1, 'yes', 0.20, 10.0),
        buy(2, 'no', 0.70, 4.0),
    ])
    row = tfl.condition_record('2026-10-20', 'c1', rec, 'yes')
    assert row['merged'] == 4.0
    assert row['yes_shares'] == 10.0
    assert row['no_shares'] == 4.0


def test_only_highest_temperature_is_in_scope():
    assert tfl.is_highest('Will the highest temperature in Seoul be 17C?')
    assert not tfl.is_highest('Will the lowest temperature in Seoul be 7C?')


def test_delay_and_price_buckets():
    assert tfl.delay_bucket(None) == 'no-second-leg'
    assert tfl.delay_bucket(0.1) == '0-15m'
    assert tfl.delay_bucket(2.5) == '1-3h'
    assert tfl.delay_bucket(24) == '12h+'
    assert tfl.price_band(0.85) == '0.80-0.90'


def test_summary_keeps_pair_lock_and_residual_separate():
    rows = [dict(yes_shares=100.0, no_shares=100.0, total=10.0,
                 pair_lock=6.0, residual=4.0, merged=60.0,
                 pair_cost=0.90)]
    out = tfl.summarize(rows)
    assert out['n'] == 1
    assert out['shares'] == 200.0
    assert out['total'] == 10.0
    assert out['pair_lock'] == 6.0
    assert out['residual'] == 4.0
    assert out['pair_cost_le_1'] == 1.0


if __name__ == '__main__':
    raise SystemExit('run with pytest')
