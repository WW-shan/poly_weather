import math

import pytest

import event_range_pair_pilot as pilot


def book(bid, ask):
    return {
        'yes_bid': bid,
        'yes_ask': ask,
        'no_bid': 1 - ask,
        'no_ask': 1 - bid,
    }


def test_select_range_prefers_highest_yes_mid_window():
    event = {
        'event': 'highest-temperature-in-test-on-october-1-2026',
        'city': 'test',
        'end': '2026-10-01T12:00:00Z',
        'end_ts': 1000.0,
        'markets': [
            {'cond': 'a', 'bucket': '1°C', 'idx': 0},
            {'cond': 'b', 'bucket': '2°C', 'idx': 1},
            {'cond': 'c', 'bucket': '3°C', 'idx': 2},
            {'cond': 'd', 'bucket': '4°C', 'idx': 3},
            {'cond': 'e', 'bucket': '5°C', 'idx': 4},
        ],
    }
    series = {
        'a': [(0.0, book(0.05, 0.07))],
        'b': [(0.0, book(0.10, 0.12))],
        'c': [(0.0, book(0.20, 0.22))],
        'd': [(0.0, book(0.30, 0.32))],
        'e': [(0.0, book(0.40, 0.42))],
    }
    times = {key: [0.0] for key in series}
    selected = pilot.select_range(event, series, times, 100.0, 3, 0.8, 300.0)
    assert selected is not None
    assert [row['cond'] for row in selected['selected']] == ['c', 'd', 'e']


def test_select_range_rejects_low_coverage():
    event = {
        'event': 'e', 'city': 'c', 'end': '2026-10-01T12:00:00Z', 'end_ts': 1000.0,
        'markets': [
            {'cond': 'a', 'bucket': '1°C', 'idx': 0},
            {'cond': 'b', 'bucket': '2°C', 'idx': 1},
            {'cond': 'c', 'bucket': '3°C', 'idx': 2},
            {'cond': 'd', 'bucket': '4°C', 'idx': 3},
            {'cond': 'e', 'bucket': '5°C', 'idx': 4},
        ],
    }
    series = {'a': [(0.0, book(0.05, 0.07))]}
    times = {'a': [0.0]}
    assert pilot.select_range(event, series, times, 100.0, 3, 0.8, 300.0) is None


def test_simulate_event_accepts_pair_and_merges():
    event = {'event': 'e', 'city': 'c', 'end': '2026-10-01T12:00:00Z', 'end_ts': 1000.0}
    selected = {
        'decision_ts': 100.0,
        'coverage': 1.0,
        'range_start': 0,
        'range_score': 0.1,
        'selected': [{'cond': 'a', 'bucket': '1°C'}],
    }
    series = {'a': [(0.0, book(0.10, 0.12))]}
    times = {'a': [0.0]}
    prints = [
        {'ts': 110.0, 'asset': 'A', 'price': 0.10, 'size': 5, 'side': 'SELL'},
        {'ts': 120.0, 'asset': 'A', 'price': 0.90, 'size': 5, 'side': 'BUY'},
    ]
    # asset A=YES; SELL YES at 0.10 fills our YES bid; BUY YES at 0.90 is
    # the complement that fills our NO bid at 0.10, giving pair cost 0.20.
    out = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')},
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=300.0,
    )
    assert out['fills'] == 2
    assert out['merge_shares'] == pytest.approx(5.0)
    assert out['residual_pnl'] == pytest.approx(0.0)
    assert out['net_pnl'] > 0


def test_simulate_event_rejects_pair_above_cap():
    event = {'event': 'e', 'city': 'c', 'end': '2026-10-01T12:00:00Z', 'end_ts': 1000.0}
    selected = {
        'decision_ts': 100.0,
        'coverage': 1.0,
        'range_start': 0,
        'range_score': 0.1,
        'selected': [{'cond': 'a', 'bucket': '1°C'}],
    }
    series = {'a': [(0.0, book(0.80, 0.82))]}
    times = {'a': [0.0]}
    prints = [
        {'ts': 110.0, 'asset': 'A', 'price': 0.80, 'size': 5, 'side': 'SELL'},
        {'ts': 120.0, 'asset': 'B', 'price': 0.50, 'size': 5, 'side': 'BUY'},
    ]
    out = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': False, 'no': True}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')},
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=300.0,
    )
    assert out['fills'] == 1
    assert out['merge_shares'] == 0.0


def test_bootstrap_ci_is_bounded():
    low, high = pilot.bootstrap_ci([1.0, 2.0, 3.0], draws=1000)
    assert low <= high
