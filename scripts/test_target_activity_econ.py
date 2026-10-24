#!/usr/bin/env python3
"""Tests for target_activity_econ accounting helpers."""
import os
import sys
import json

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


def test_event_bounds_allow_one_bucket_yes_and_others_no():
    activity = {
        'c1': dict(yes_sh=10.0, yes_cost=2.0,
                   no_sh=2.0, no_cost=1.4, merge_sh=0.0),
        'c2': dict(yes_sh=1.0, yes_cost=0.1,
                   no_sh=10.0, no_cost=8.0, merge_sh=0.0),
    }
    bounds = tae.unresolved_event_bounds(
        activity, {}, {'c1': 'e1', 'c2': 'e1'})
    assert bounds['known_total'] == 0.0
    assert abs(bounds['lower'] - (-8.5)) < 1e-12
    assert abs(bounds['upper'] - 8.5) < 1e-12


def test_event_bounds_without_metadata_are_per_condition():
    activity = {
        'c1': dict(yes_sh=5.0, yes_cost=0.5,
                   no_sh=0.0, no_cost=0.0, merge_sh=0.0),
        'c2': dict(yes_sh=0.0, yes_cost=0.0,
                   no_sh=5.0, no_cost=4.0, merge_sh=0.0),
    }
    bounds = tae.unresolved_event_bounds(activity, {}, {})
    assert abs(bounds['lower'] - (-4.5)) < 1e-12
    assert abs(bounds['upper'] - 5.5) < 1e-12


def test_outcome_fallback_requires_exact_zero_or_one(tmp_path):
    settled = tmp_path / 'settled.json'
    closed = tmp_path / 'closed.jsonl'
    settled.write_text('{}')
    rows = [
        dict(conditionId='near_yes', outcome='Yes', curPrice=0.95),
        dict(conditionId='near_no', outcome='No', curPrice=0.05),
        dict(conditionId='yes_won', outcome='Yes', curPrice=1.0),
        dict(conditionId='no_won', outcome='No', curPrice=1.0),
        dict(conditionId='yes_by_no_zero', outcome='No', curPrice=0.0),
    ]
    closed.write_text('\n'.join(json.dumps(x) for x in rows) + '\n')
    outcomes = tae.load_outcomes(str(settled), str(closed))
    assert 'near_yes' not in outcomes
    assert 'near_no' not in outcomes
    assert outcomes['yes_won'][0] is True
    assert outcomes['no_won'][0] is False
    assert outcomes['yes_by_no_zero'][0] is True


def test_group_summary_event_and_city():
    activity = {
        'c1': dict(yes_sh=10.0, yes_cost=2.0,
                   no_sh=10.0, no_cost=7.0, merge_sh=5.0),
        'c2': dict(yes_sh=0.0, yes_cost=0.0,
                   no_sh=10.0, no_cost=8.0, merge_sh=0.0),
    }
    events = {
        'c1': 'highest-temperature-in-new-york-city-on-october-24-2026',
        'c2': 'highest-temperature-in-new-york-city-on-october-24-2026',
    }
    outcomes = {'c1': (True, 'test'), 'c2': (False, 'test')}
    groups = tae.group_summary(activity, outcomes, events)
    assert groups['conditions'] == 2
    assert groups['events'] == 1
    assert groups['positive_events'] == 1
    assert groups['cities'] == 1
    assert groups['positive_cities'] == 1
    assert groups['event_pnl'][events['c1']] == groups['total']


def test_load_window_deduplicates_shared_boundary_rows(tmp_path):
    row = dict(transactionHash='0xtx', timestamp=1791806400, type='TRADE',
               asset='asset', size=5, price=0.17, conditionId='c1', side='BUY',
               outcome='No', usdcSize=0.85,
               eventSlug='highest-temperature-in-x-on-october-13-2026')
    p1 = tmp_path / 'w1.jsonl'
    p2 = tmp_path / 'w2.jsonl'
    p1.write_text(json.dumps(row) + '\n')
    p2.write_text(json.dumps(row) + '\n')
    seen = set()
    w1 = tae.load_window(str(p1), seen=seen)
    w2 = tae.load_window(str(p2), seen=seen)
    assert w1['n_rows'] == 1
    assert w2['n_rows'] == 0
    assert w1['by_cond']['c1']['no_sh'] == 5.0
    assert not w2['by_cond']


if __name__ == '__main__':
    raise SystemExit('run with pytest')
