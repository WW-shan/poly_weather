#!/usr/bin/env python3
"""Unit tests for shared-inventory sleeve accounting."""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combined_sleeve_replay as csr


def _fill(sleeve, cond, leg, price, size, ts):
    return dict(sleeve=sleeve, cond=cond, leg=leg, price=price,
                size=size, ts=ts)


def test_opposite_sleeves_merge_in_one_portfolio():
    fills = [
        _fill('q', 'c1', 'no', 0.80, 10, 1),
        _fill('low', 'c1', 'yes', 0.15, 10, 2),
    ]
    result = csr.replay(fills, {}, {}, {'c1': 'e1'}, cutoff=100)
    assert result['merged_sets'] == 10
    assert round(result['realized_usd'], 6) == 0.5
    assert round(result['max_inv'], 6) == 8.0
    assert result['unresolved_cost'] == 0


def test_shared_event_cap_drops_breaching_fill():
    fills = [
        _fill('q', 'c1', 'no', 0.80, 100, 1),
        _fill('low', 'c1', 'no', 0.80, 100, 2),
    ]
    result = csr.replay(fills, {}, {}, {'c1': 'e1'}, cutoff=100,
                        event_cap=100)
    assert result['fills'] == 1
    assert result['dropped_fills'] == 1
    assert round(result['max_event'], 6) == 80
    assert round(result['unresolved_cost'], 6) == 80
    assert result['strict_bounds'] == [-80, 20]


def test_shared_exposure_cap_drops_breaching_fill():
    fills = [
        _fill('q', 'c1', 'no', 0.80, 100, 1),
        _fill('low', 'c2', 'no', 0.80, 100, 2),
    ]
    result = csr.replay(fills, {}, {}, {'c1': 'e1', 'c2': 'e2'}, cutoff=100,
                        exposure_cap=100)
    assert result['fills'] == 1
    assert result['dropped_fills'] == 1
    assert round(result['max_inv'], 6) == 80
    assert round(result['unresolved_cost'], 6) == 80
    assert result['strict_bounds'] == [-80, 20]


def test_shared_exposure_cap_allows_merge_to_free_budget():
    fills = [
        _fill('q', 'c1', 'no', 0.80, 100, 1),
        _fill('low', 'c1', 'yes', 0.15, 100, 2),
    ]
    result = csr.replay(fills, {}, {}, {'c1': 'e1'}, cutoff=100,
                        exposure_cap=100)
    assert result['fills'] == 2
    assert result['dropped_fills'] == 0
    assert result['merged_sets'] == 100
    assert round(result['max_inv'], 6) == 80
    assert round(result['realized_usd'], 6) == 5


def test_settlement_uses_only_true_outcome():
    fills = [_fill('q', 'c1', 'no', 0.80, 10, 1)]
    result = csr.replay(fills, {'c1': {'yes': False, 'no': True}},
                        {'c1': 10}, {'c1': 'e1'}, cutoff=20,
                        settle_grace=0)
    assert round(result['realized_usd'], 6) == 2
    assert result['unresolved_cost'] == 0
    assert result['strict_bounds'] == [2, 2]


def test_settlement_payout_is_added_to_cash():
    fills = [_fill('q', 'c1', 'no', 0.80, 10, 1)]
    result = csr.replay(fills, {'c1': {'yes': False, 'no': True}},
                        {'c1': 10}, {'c1': 'e1'}, cutoff=20,
                        initial_cash=100.0, settle_grace=0)
    assert result['realized_usd'] == 2
    assert result['cash'] == 102.0


def test_ambiguous_settlement_does_not_pay_or_remove_position():
    fills = [_fill('q', 'c1', 'no', 0.80, 10, 1)]
    result = csr.replay(fills, {'c1': {'yes': False, 'no': False}},
                        {'c1': 10}, {'c1': 'e1'}, cutoff=20)
    assert result['realized_usd'] == 0
    assert result['settle_pnl'] == 0
    assert result['unresolved_cost'] == 8
    assert result['open_conditions'][0]['settled'] is False


def test_one_sided_settlement_is_not_inferred():
    fills = [_fill('q', 'c1', 'no', 0.80, 10, 1)]
    result = csr.replay(fills, {'c1': {'yes': True}}, {'c1': 10},
                        {'c1': 'e1'}, cutoff=20)
    assert result['settle_pnl'] == 0
    assert result['unresolved_cost'] == 8


def test_conflicting_settlement_maps_are_rejected():
    dst = {'c1': {'yes': True, 'no': False}}
    try:
        csr._merge_settled(dst, {'c1': {'yes': False, 'no': True}}, 'test')
    except ValueError as exc:
        assert 'conflicting settlement' in str(exc)
    else:
        raise AssertionError('conflicting settlement was accepted')


def test_unresolved_position_is_not_settled_or_marked():
    fills = [_fill('q', 'c1', 'no', 0.80, 10, 1)]
    result = csr.replay(fills, {}, {'c1': 10}, {'c1': 'e1'}, cutoff=20)
    assert result['realized_usd'] == 0
    assert round(result['unresolved_cost'], 6) == 8
    assert result['strict_bounds'] == [-8, 2]
    assert result['open_conditions'][0]['settled'] is False


def test_settlement_grace_and_resolution_time_are_respected():
    fills = [_fill('q', 'c1', 'no', 0.80, 10, 1)]
    settled = {'c1': {'yes': False, 'no': True}}
    ends = {'c1': 10}
    result = csr.replay(fills, settled, ends, {'c1': 'e1'}, cutoff=20,
                        settle_grace=20)
    assert result['settle_pnl'] == 0, result
    assert result['unresolved_cost'] == 8, result
    result = csr.replay(
        fills, settled, ends, {'c1': 'e1'}, cutoff=20, settle_grace=20,
        resolution_times={'c1': 15})
    assert result['settle_pnl'] == 2, result
    assert result['unresolved_cost'] == 0, result
    result = csr.replay(
        fills, settled, ends, {'c1': 'e1'}, cutoff=20, settle_grace=0,
        resolution_times={})
    assert result['settle_pnl'] == 0 and result['unresolved_cost'] == 8, result


def test_replay_rejects_fills_after_market_end():
    fills = [
        _fill('q', 'c1', 'no', 0.80, 10, 5),
        _fill('q', 'c1', 'no', 0.80, 10, 15),
    ]
    result = csr.replay(fills, {}, {'c1': 10}, {'c1': 'e1'}, cutoff=20)
    assert result['fills'] == 1 and result['shares'] == 10, result


def test_event_concentration_uses_positive_event_pnl():
    result = csr._event_concentration({'a': 10, 'b': 5, 'c': 5, 'd': -1})
    assert result['events'] == 4
    assert result['positive_events'] == 3
    assert result['top1_share_pct'] == 50
    assert result['top5_share_pct'] == 100


def test_window_results_uses_union_of_sleeve_days():
    q_windows = {
        '10-01': dict(fills=[_fill('q', 'q1', 'no', 0.8, 10, 1)],
                      settled={}),
    }
    low_windows = {
        '10-02': dict(fills=[_fill('low', 'l1', 'no', 0.8, 10, 2)],
                      settled={}),
    }
    rows = csr._window_results(q_windows, low_windows, {}, {},
                               {'q1': 'e1', 'l1': 'e2'}, cutoff=100)
    assert [row['day'] for row in rows] == ['10-01', '10-02'], rows
    assert [row['fills'] for row in rows] == [1, 1], rows


def test_load_sleeve_merges_all_files_for_same_day():
    with tempfile.TemporaryDirectory() as td:
        for name, fill in (
                ('q_10-01.json', _fill('q', 'c1', 'no', 0.8, 10, 1)),
                ('q_dup_10-01.json', _fill('q', 'c2', 'no', 0.8, 10, 2))):
            with open(os.path.join(td, name), 'w') as fh:
                json.dump(dict(fills=[fill], settled={}), fh)
        fills, _settled, windows = csr.load_sleeve(
            os.path.join(td, 'q*_10-01.json'), 'q')
        assert len(fills) == 2, fills
        assert len(windows['10-01']['fills']) == 2, windows
