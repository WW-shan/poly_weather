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
    # the complement that fills our NO bid near 0.881, giving pair cost < 1.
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


def test_simulate_event_fee_reduces_completed_pair_net_by_fee_times_shares():
    event = {'event': 'e', 'city': 'c', 'end': '2026-10-01T12:00:00Z', 'end_ts': 1000.0}
    selected = {
        'decision_ts': 100.0,
        'coverage': 1.0,
        'range_start': 0,
        'range_score': 0.1,
        'selected': [{'cond': 'a', 'bucket': '1°C'}],
    }
    series = {'a': [(0.0, book(0.10, 0.15))]}
    times = {'a': [0.0]}
    prints = [
        {'ts': 110.0, 'asset': 'A', 'price': 0.10, 'size': 5, 'side': 'SELL'},
        {'ts': 120.0, 'asset': 'A', 'price': 0.90, 'size': 5, 'side': 'BUY'},
    ]
    # Keep the pair-cap gate out of this accounting test so the 1c fee
    # itself is measured rather than causing the second leg to be rejected.
    kwargs = dict(
        size_shares=5, pair_cap=1.0, min_pair_edge=0.0, event_cap=20.0,
        max_book_age=300.0,
    )
    base = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')}, **kwargs,
    )
    with_fee = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')}, fee_per_share=0.01, **kwargs,
    )
    assert with_fee['fees'] == pytest.approx(0.10)
    assert with_fee['net_pnl'] == pytest.approx(base['net_pnl'] - 0.10)


def test_simulate_event_fill_fraction_scales_accepted_quantities():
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
    kwargs = dict(
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=300.0,
    )
    base = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')}, **kwargs,
    )
    stressed = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')}, fill_fraction=0.5, **kwargs,
    )
    assert stressed['buy_shares'] == pytest.approx(base['buy_shares'] * 0.5)
    assert stressed['merge_shares'] == pytest.approx(base['merge_shares'] * 0.5)


def test_aggregate_peak_open_cost_includes_fill_fees():
    row = {
        'fills': 1,
        'net_pnl': -0.05,
        'buy_cost': 2.5,
        'buy_shares': 5.0,
        'merge_shares': 0.0,
        'merge_lock': 0.0,
        'residual_pnl': -0.05,
        'unresolved_cost': 0.0,
        'completed_conditions': 0,
        'traded_conditions': 1,
        'merges': [],
        'fills_detail': [{'ts': 10.0, 'price': 0.5, 'size': 5.0, 'fee': 0.05}],
        'residual_cost': 2.55,
        'end': '2026-10-01T12:00:00Z',
        'coverage': 1.0,
        'winner_in_range': False,
        'rejected_pair_cost': 0,
        'rejected_cap': 0,
        'peak_open_cost': 2.55,
    }
    out = pilot.aggregate([row])
    assert out['peak_aggregate_open_cost'] == pytest.approx(2.55)


def test_simulate_event_enforces_entry_window_before_end():
    end_ts = 200000.0
    event = {'event': 'e', 'city': 'c', 'end': '2026-10-01T12:00:00Z', 'end_ts': end_ts}
    selected = {
        'decision_ts': end_ts - 30 * 3600,
        'coverage': 1.0,
        'range_start': 0,
        'range_score': 0.1,
        'selected': [{'cond': 'a', 'bucket': '1°C'}],
    }
    series = {'a': [(90000.0, book(0.10, 0.15))]}
    times = {'a': [90000.0]}
    prints = [
        # 25h before end: inside [24h, 48h].
        {'ts': end_ts - 25 * 3600, 'asset': 'A', 'price': 0.10, 'size': 5, 'side': 'SELL'},
        # 23h before end: outside the frozen entry window.
        {'ts': end_ts - 23 * 3600, 'asset': 'A', 'price': 0.90, 'size': 5, 'side': 'BUY'},
    ]
    out = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')},
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=100000.0,
        entry_min_hours_before_end=24.0,
        entry_max_hours_before_end=48.0,
    )
    assert out['fills'] == 1
    assert out['merge_shares'] == 0.0


def test_prereg_simulation_kwargs_uses_frozen_values():
    prereg = {
        'decision_rule': {'max_book_age_seconds': 3600},
        'quote_rule': {
            'size_shares': 5,
            'pair_cap': 1.0,
            'min_pair_edge': 0.01,
            'entry_window_hours': [24, 48],
        },
        'caps': {'event_exposure_usd': 20},
    }
    kwargs = pilot.prereg_simulation_kwargs(prereg)
    assert kwargs['max_book_age'] == 3600.0
    assert kwargs['entry_min_hours_before_end'] == 24.0
    assert kwargs['entry_max_hours_before_end'] == 48.0
    assert kwargs['event_cap'] == 20.0


def test_simulate_event_restricts_first_fill_to_allowed_side_then_allows_opposite():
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
        # This SELL YES would fill a YES bid, but the policy requires NO first.
        {'ts': 110.0, 'asset': 'A', 'price': 0.10, 'size': 5, 'side': 'SELL'},
        # BUY YES fills the NO bid, which is the allowed first side.
        {'ts': 120.0, 'asset': 'A', 'price': 0.90, 'size': 5, 'side': 'BUY'},
        # Now the opposite YES side may complete the pair.
        {'ts': 130.0, 'asset': 'A', 'price': 0.10, 'size': 5, 'side': 'SELL'},
    ]
    out = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')},
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=300.0, allowed_first_sides={'a': 'no'},
    )
    assert [row['leg'] for row in out['fills_detail']] == ['no', 'yes']
    assert out['merge_shares'] == pytest.approx(5.0)
    assert out['net_pnl'] > 0


def test_simulate_event_reports_unresolved_shares_and_cost():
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
    prints = [{'ts': 110.0, 'asset': 'A', 'price': 0.10, 'size': 5, 'side': 'SELL'}]
    out = pilot.simulate_event(
        event, selected, series, times, prints, {},
        {'A': ('a', 'yes'), 'B': ('a', 'no')},
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=300.0,
    )
    assert out['unresolved_shares'] == pytest.approx(5.0)
    assert out['unresolved_yes_shares'] == pytest.approx(5.0)
    assert out['unresolved_no_shares'] == pytest.approx(0.0)
    assert out['unresolved_cost'] == pytest.approx(0.505)
    assert out['condition_results'][0]['unresolved_yes_shares'] == pytest.approx(5.0)
    assert out['net_pnl'] == pytest.approx(0.0)


def test_simulate_event_cycle_reset_requires_new_first_leg_after_merge():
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
        # After the merge, a new NO fill must not be accepted without a new YES first leg.
        {'ts': 130.0, 'asset': 'A', 'price': 0.90, 'size': 5, 'side': 'BUY'},
    ]
    out = pilot.simulate_event(
        event, selected, series, times, prints, {'a': {'yes': True, 'no': False}},
        {'A': ('a', 'yes'), 'B': ('a', 'no')},
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01, event_cap=20.0,
        max_book_age=300.0, allowed_first_sides={'a': 'yes'},
        cycle_reset=True, max_cycles=1,
    )
    assert out['fills'] == 2
    assert out['merge_shares'] == pytest.approx(5.0)
    assert out['unresolved_shares'] == pytest.approx(0.0)
    assert out['completed_cycles'] == 1
