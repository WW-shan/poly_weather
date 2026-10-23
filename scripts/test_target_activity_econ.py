#!/usr/bin/env python3
"""Tests for target_activity_econ accounting helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_activity_econ as tae


def test_pair_lock_and_residuals_sum_to_cash_pnl():
    activity = {
        'c1': dict(yes_sh=100.0, yes_cost=20.0,
                   no_sh=100.0, no_cost=70.0, merge_sh=60.0),
    }
    agg, missing = tae.decompose(activity, {'c1': (True, 'test')})
    assert not missing
    assert agg['merge_sh'] == 60.0
    assert agg['resid_yes_sh'] == 40.0
    assert agg['resid_no_sh'] == 40.0
    assert abs(agg['pair_lock'] - 6.0) < 1e-12
    assert abs(agg['resid_yes'] - 32.0) < 1e-12
    assert abs(agg['resid_no'] + 28.0) < 1e-12
    assert abs(agg['total'] - 10.0) < 1e-12


def test_unbalanced_residual_yes_is_directional():
    activity = {
        'c1': dict(yes_sh=100.0, yes_cost=20.0,
                   no_sh=50.0, no_cost=35.0, merge_sh=50.0),
    }
    agg, _ = tae.decompose(activity, {'c1': (True, 'test')})
    assert abs(agg['pair_lock'] - 5.0) < 1e-12
    assert abs(agg['resid_yes'] - 40.0) < 1e-12
    assert abs(agg['resid_no']) < 1e-12
    assert abs(agg['total'] - 45.0) < 1e-12


def test_merge_is_capped_at_min_inventory():
    activity = {
        'c1': dict(yes_sh=10.0, yes_cost=3.0,
                   no_sh=4.0, no_cost=2.8, merge_sh=99.0),
    }
    agg, _ = tae.decompose(activity, {'c1': (True, 'test')})
    assert agg['merge_sh'] == 4.0
    assert agg['resid_yes_sh'] == 6.0
    assert agg['resid_no_sh'] == 0.0


def test_unresolved_condition_is_excluded_not_marked():
    activity = {
        'c1': dict(yes_sh=10.0, yes_cost=3.0,
                   no_sh=10.0, no_cost=7.0, merge_sh=5.0),
    }
    agg, missing = tae.decompose(activity, {})
    assert missing == ['c1']
    assert agg['conditions'] == 0
    assert agg['total'] == 0.0
    assert agg['missing_buy_cost'] == 10.0
    assert agg['missing_buy_sh'] == 20.0


if __name__ == '__main__':
    raise SystemExit('run with pytest')
