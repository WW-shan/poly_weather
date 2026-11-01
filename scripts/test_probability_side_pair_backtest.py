import json

import pytest

import probability_side_pair_backtest as bt


def book(bid, ask):
    return {
        'yes_bid': bid,
        'yes_ask': ask,
        'no_bid': 1 - ask,
        'no_ask': 1 - bid,
    }


def test_side_for_mid_uses_yes_at_threshold_tie():
    assert bt.side_for_mid(0.499, 0.50) == 'yes'
    assert bt.side_for_mid(0.50, 0.50) == 'yes'
    assert bt.side_for_mid(0.501, 0.50) == 'no'


def test_build_causal_catalog_excludes_future_snapshot(tmp_path):
    end = '2026-10-01T12:00:00Z'
    end_ts = bt.parse_epoch(end)
    decision_ts = end_ts - 30 * 3600
    before = decision_ts - 60
    after = decision_ts + 60
    path = tmp_path / 'universe_hist.jsonl'

    def row(bucket, idx):
        return {
            'event': 'highest-temperature-in-test-on-october-1-2026',
            'bucket': bucket,
            'conditionId': f'0x{idx:064x}',
            'yes': f'y{idx}',
            'no': f'n{idx}',
            'end': end,
        }

    rows_before = [row(f'{idx}°C', idx) for idx in range(1, 6)]
    rows_after = [row(f'{idx}°C', idx) for idx in range(6, 11)]
    with path.open('w', encoding='utf-8') as handle:
        handle.write(json.dumps({'ts': before, 'rows': rows_before}) + '\n')
        handle.write(json.dumps({'ts': after, 'rows': rows_after}) + '\n')

    events = bt.build_causal_catalog(path, '2026-10-01', '2026-10-01', 30.0)
    assert len(events) == 1
    assert events[0]['markets'][0]['cond'] == events[0]['markets'][0]['conditionId']
    assert [m['bucket'] for m in events[0]['markets']] == [
        '1°C', '2°C', '3°C', '4°C', '5°C'
    ]


def test_select_policy_events_uses_market_implied_side():
    event = {
        'event': 'highest-temperature-in-test-on-october-1-2026',
        'city': 'test',
        'end': '2026-10-01T12:00:00Z',
        'end_ts': 1000.0,
        'decision_ts': 100.0,
        'markets': [
            {'cond': 'a', 'bucket': '1°C', 'idx': 0},
            {'cond': 'b', 'bucket': '2°C', 'idx': 1},
            {'cond': 'c', 'bucket': '3°C', 'idx': 2},
            {'cond': 'd', 'bucket': '4°C', 'idx': 3},
            {'cond': 'e', 'bucket': '5°C', 'idx': 4},
        ],
    }
    series = {
        'a': [(0.0, book(0.09, 0.11))],
        'b': [(0.0, book(0.19, 0.21))],
        'c': [(0.0, book(0.29, 0.31))],
        'd': [(0.0, book(0.39, 0.41))],
        'e': [(0.0, book(0.59, 0.61))],
    }
    times = {key: [0.0] for key in series}
    prereg = {
        'decision_rule': {
            'range_size': 5,
            'min_book_coverage': 0.7,
            'max_book_age_seconds': 3600.0,
        },
        'first_leg_rule': {'side_threshold_yes_mid': 0.50},
    }
    selected = bt.select_policy_events([event], series, times, prereg)
    assert len(selected) == 1
    assert selected[0]['allowed_first_sides'] == {
        'a': 'yes', 'b': 'yes', 'c': 'yes', 'd': 'yes', 'e': 'no'
    }


def test_summarize_events_reports_unresolved_bounds():
    row = {
        'fills': 1,
        'net_pnl': -0.5,
        'buy_cost': 0.5,
        'buy_shares': 5.0,
        'merge_shares': 0.0,
        'merge_lock': 0.0,
        'residual_pnl': -0.5,
        'unresolved_cost': 0.5,
        'unresolved_shares': 5.0,
        'completed_conditions': 0,
        'traded_conditions': 1,
        'merges': [],
        'fills_detail': [{'ts': 10.0, 'price': 0.1, 'size': 5.0, 'fee': 0.0}],
        'residual_cost': 0.5,
        'end': '2026-10-26T12:00:00Z',
        'coverage': 1.0,
        'winner_in_range': None,
        'rejected_pair_cost': 0,
        'rejected_cap': 0,
        'peak_open_cost': 0.5,
    }
    agg = bt._summarize_events([row])
    assert agg['all_unresolved_win_total'] == pytest.approx(4.0)
    assert agg['all_unresolved_loss_total'] == pytest.approx(-1.0)
    assert agg['unresolved_cost_fraction_of_buy_cost'] == pytest.approx(1.0)


def test_evaluate_gates_rejects_negative_primary():
    prereg = {
        'pass_rule': {
            'min_eligible_events': 30,
            'min_events_with_fills': 30,
            'min_fills': 100,
            'min_selected_settlement_coverage': 0.70,
            'min_base_net_pnl_usd_exclusive': 0.0,
            'min_all_unresolved_win_net_pnl_usd_exclusive': 0.0,
            'min_event_bootstrap_ci95_low_usd_exclusive': 0.0,
            'max_top5_event_share_exclusive': 0.50,
            'max_unresolved_cost_fraction_of_buy_cost': 0.25,
            'min_fee_0_5c_net_pnl_usd_exclusive': 0.0,
            'min_fill_fraction_0_5_net_pnl_usd_exclusive': 0.0,
            'min_positive_dates': 3,
            'max_single_positive_date_share_exclusive': 0.50,
        }
    }
    primary = {
        'eligible_events': 30,
        'aggregate': {
            'events_with_fills': 30,
            'fills': 100,
            'net_pnl': -1.0,
            'all_unresolved_win_total': -2.0,
            'net_pnl_event_ci95': [-5.0, 1.0],
            'top5_event_share': 2.0,
            'unresolved_cost_fraction_of_buy_cost': 0.1,
        },
        'coverage': {'selected_settlement_coverage': 0.8},
        'date_summary': {
            '2026-10-26': {'net_pnl': -1.0},
        },
    }
    stress = {
        'fee_0.005': {'aggregate': {'net_pnl': -2.0}},
        'fill_fraction_0.5': {'aggregate': {'net_pnl': -2.0}},
    }
    gates, verdict = bt.evaluate_gates(prereg, primary, stress)
    assert gates['min_base_net_pnl'] is False
    assert verdict == 'REJECTED'


def test_latest_fair_yes_uses_only_causal_snapshots_within_age():
    index = {
        'a': [(50.0, 0.10), (100.0, 0.20)],
        'b': [(50.0, 0.30)],
    }
    assert bt.latest_fair_yes(index, 'a', 110.0, 20.0) == pytest.approx(0.20)
    assert bt.latest_fair_yes(index, 'a', 90.0, 50.0) == pytest.approx(0.10)
    assert bt.latest_fair_yes(index, 'a', 140.0, 20.0) is None
    assert bt.latest_fair_yes(index, 'missing', 110.0, 20.0) is None


def test_fair_side_for_mid_requires_minimum_absolute_edge():
    side, edge = bt.fair_side_for_mid(0.10, 0.20, 0.05)
    assert side == 'yes' and edge == pytest.approx(0.10)
    side, edge = bt.fair_side_for_mid(0.30, 0.20, 0.05)
    assert side == 'no' and edge == pytest.approx(0.10)
    assert bt.fair_side_for_mid(0.22, 0.20, 0.05) == (None, pytest.approx(-0.02))


def test_select_policy_events_filters_by_fair_edge():
    event = {
        'event': 'highest-temperature-in-test-on-october-1-2026',
        'city': 'test',
        'end': '2026-10-01T12:00:00Z',
        'end_ts': 1000.0,
        'decision_ts': 100.0,
        'markets': [
            {'cond': 'a', 'bucket': '1°C', 'idx': 0},
            {'cond': 'b', 'bucket': '2°C', 'idx': 1},
            {'cond': 'c', 'bucket': '3°C', 'idx': 2},
            {'cond': 'd', 'bucket': '4°C', 'idx': 3},
            {'cond': 'e', 'bucket': '5°C', 'idx': 4},
        ],
    }
    series = {
        'a': [(0.0, book(0.09, 0.11))],
        'b': [(0.0, book(0.19, 0.21))],
        'c': [(0.0, book(0.29, 0.31))],
        'd': [(0.0, book(0.39, 0.41))],
        'e': [(0.0, book(0.59, 0.61))],
    }
    times = {key: [0.0] for key in series}
    prereg = {
        'decision_rule': {
            'range_size': 5,
            'min_book_coverage': 0.7,
            'max_book_age_seconds': 3600.0,
        },
        'first_leg_rule': {'side_threshold_yes_mid': 0.50},
        'fair_value_rule': {
            'enabled': True,
            'max_age_seconds': 3600.0,
            'min_abs_edge': 0.05,
        },
    }
    pyes = {
        'a': [(90.0, 0.20)],
        'b': [(90.0, 0.10)],
        'c': [(90.0, 0.30)],
        'd': [(90.0, 0.50)],
        'e': [(90.0, 0.60)],
    }
    selected = bt.select_policy_events([event], series, times, prereg, pyes_index=pyes)
    assert len(selected) == 1
    assert selected[0]['allowed_first_sides'] == {'a': 'yes', 'b': 'no', 'd': 'yes'}
    assert len(selected[0]['selected']['selected']) == 3
