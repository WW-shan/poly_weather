import json

import pytest

import holdout_pair_validation as h


def _event(slug, end, labels, conds=None, reverse=False):
    conds = conds or [f'0x{i:064x}' for i in range(len(labels))]
    markets = [
        {'idx': i, 'title': f'Will the highest temperature in Test be {label} on October 16?', 'conditionId': cond}
        for i, (label, cond) in enumerate(zip(labels, conds))
    ]
    if reverse:
        markets.reverse()
    return {'title': slug, 'endDate': end, 'markets': markets}


def _book(bid, ask):
    return {
        'yes_bid': bid,
        'yes_ask': ask,
        'no_bid': 1 - ask,
        'no_ask': 1 - bid,
        'yes_bid_sz': 10,
        'yes_ask_sz': 10,
        'no_bid_sz': 10,
        'no_ask_sz': 10,
    }


def test_load_holdout_events_filters_dates_and_event_family_and_sorts(tmp_path):
    path = tmp_path / 'members.json'
    labels = ['10°C or below', '11°C', '12°C', '13°C', '14°C or higher']
    events = {
        'highest-temperature-in-test-on-october-16-2026': _event(
            'highest-temperature-in-test-on-october-16-2026',
            '2026-10-16T12:00:00Z', labels, reverse=True),
        'highest-temperature-in-test-on-october-15-2026': _event(
            'highest-temperature-in-test-on-october-15-2026',
            '2026-10-15T12:00:00Z', labels),
        'highest-temperature-in-test-on-october-23-2026': _event(
            'highest-temperature-in-test-on-october-23-2026',
            '2026-10-23T12:00:00Z', labels),
        'lowest-temperature-in-test-on-october-16-2026': _event(
            'lowest-temperature-in-test-on-october-16-2026',
            '2026-10-16T12:00:00Z', labels),
    }
    path.write_text(json.dumps({'events': events}))
    out = h.load_holdout_events(path, '2026-10-16', '2026-10-22')
    assert [row['event'] for row in out] == ['highest-temperature-in-test-on-october-16-2026']
    assert [row['idx'] for row in out[0]['markets']] == [0, 1, 2, 3, 4]
    assert [row['bucket'] for row in out[0]['markets']] == labels


def test_select_holdout_variants_keeps_frozen_positions():
    selected = {
        'decision_ts': 100.0,
        'selected': [{'cond': f'c{i}'} for i in range(5)],
    }
    assert [r['cond'] for r in h.select_holdout_variants(selected, 'top_edge')['selected']] == ['c4']
    assert [r['cond'] for r in h.select_holdout_variants(selected, 'edges')['selected']] == ['c0', 'c4']
    assert [r['cond'] for r in h.select_holdout_variants(selected, 'middle3')['selected']] == ['c1', 'c2', 'c3']
    assert [r['cond'] for r in h.select_holdout_variants(selected, 'bottom_edge')['selected']] == ['c0']
    with pytest.raises(ValueError):
        h.select_holdout_variants(selected, 'unknown')


def test_simulate_no_carry_uses_ask_and_settlement():
    event = {'event': 'e', 'city': 'c', 'end': '2026-10-16T12:00:00Z', 'end_ts': 1000.0}
    selected = {
        'decision_ts': 100.0,
        'selected': [{'cond': 'a', 'bucket': '1°C'}],
    }
    series = {'a': [(0.0, _book(0.20, 0.30))]}
    times = {'a': [0.0]}
    out = h.simulate_no_carry(
        event, selected, series, times, {'a': {'yes': False, 'no': True}},
        size_shares=5, max_book_age=300.0, fee_per_share=0.01, fill_fraction=1.0,
    )
    assert out['buy_shares'] == pytest.approx(5.0)
    assert out['fees'] == pytest.approx(0.05)
    assert out['residual_pnl'] == pytest.approx(0.95)
    assert out['net_pnl'] == pytest.approx(0.95)


def test_run_variant_uses_only_top_edge():
    labels = ['10°C', '11°C', '12°C', '13°C', '14°C']
    conds = [f'0x{i:064x}' for i in range(5)]
    event = {
        'event': 'highest-temperature-in-test-on-october-16-2026',
        'city': 'test',
        'end': '2026-10-16T12:00:00Z',
        'end_ts': 108100.0,
        'markets': [
            {'cond': cond, 'bucket': label, 'idx': i, 'bucket_value': 10 + i}
            for i, (cond, label) in enumerate(zip(conds, labels))
        ],
    }
    series = {cond: [(0.0, _book(0.05 + i * 0.05, 0.10 + i * 0.05))] for i, cond in enumerate(conds)}
    times = {cond: [0.0] for cond in conds}
    prints = [
        {'ts': 110.0, 'asset': 'A', 'price': 0.20, 'size': 5, 'side': 'SELL'},
        {'ts': 120.0, 'asset': 'A', 'price': 0.80, 'size': 5, 'side': 'BUY'},
    ]
    settled = {cond: {'yes': cond == conds[-1], 'no': cond != conds[-1]} for cond in conds}
    out = h.run_variant(
        [event], series, times, prints, settled,
        {'A': (conds[-1], 'yes')},
        'top_edge', fee_per_share=0.0, fill_fraction=1.0,
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01,
        event_cap=20.0, max_book_age=300.0, decision_hours=30.0,
        range_size=5, min_coverage=0.7, total_cap=500.0,
    )
    assert out['eligible_events'] == 1
    assert out['events_with_fills'] == 1
    assert out['event_results'][0]['selected_conditions'] == 1
    assert out['event_results'][0]['selected_buckets'][0]['cond'] == conds[-1]


def test_run_variant_enforces_frozen_entry_window():
    labels = ['10°C', '11°C', '12°C', '13°C', '14°C']
    conds = [f'0x{i:064x}' for i in range(5)]
    end_ts = 200000.0
    event = {
        'event': 'highest-temperature-in-test-on-october-16-2026',
        'city': 'test',
        'end': '2026-10-16T12:00:00Z',
        'end_ts': end_ts,
        'markets': [
            {'cond': cond, 'bucket': label, 'idx': i, 'bucket_value': 10 + i}
            for i, (cond, label) in enumerate(zip(conds, labels))
        ],
    }
    series = {cond: [(90000.0, _book(0.05 + i * 0.05, 0.10 + i * 0.05))] for i, cond in enumerate(conds)}
    times = {cond: [90000.0] for cond in conds}
    prints = [
        {'ts': end_ts - 25 * 3600, 'asset': 'A', 'price': 0.20, 'size': 5, 'side': 'SELL'},
        {'ts': end_ts - 23 * 3600, 'asset': 'A', 'price': 0.80, 'size': 5, 'side': 'BUY'},
    ]
    settled = {cond: {'yes': cond == conds[-1], 'no': cond != conds[-1]} for cond in conds}
    out = h.run_variant(
        [event], series, times, prints, settled,
        {'A': (conds[-1], 'yes')},
        'top_edge', fee_per_share=0.0, fill_fraction=1.0,
        size_shares=5, pair_cap=1.0, min_pair_edge=0.01,
        event_cap=20.0, max_book_age=100000.0, decision_hours=30.0,
        range_size=5, min_coverage=0.7, total_cap=500.0,
        entry_min_hours_before_end=24.0, entry_max_hours_before_end=48.0,
    )
    assert out['aggregate']['fills'] == 1
    assert out['aggregate']['merge_shares'] == 0.0


def test_catalog_from_universe_hist_groups_and_sorts_markets(tmp_path):
    path = tmp_path / 'universe_hist.jsonl'
    rows = [
        {'event': 'highest-temperature-in-test-on-october-25-2026',
         'bucket': '12°C', 'conditionId': '0x2', 'end': '2026-10-25T12:00:00Z'},
        {'event': 'highest-temperature-in-test-on-october-25-2026',
         'bucket': '11°C or below', 'conditionId': '0x1', 'end': '2026-10-25T12:00:00Z'},
        {'event': 'highest-temperature-in-test-on-october-25-2026',
         'bucket': '13°C or higher', 'conditionId': '0x3', 'end': '2026-10-25T12:00:00Z'},
        {'event': 'lowest-temperature-in-test-on-october-25-2026',
         'bucket': '8°C', 'conditionId': '0x4', 'end': '2026-10-25T12:00:00Z'},
        {'event': 'highest-temperature-in-test-on-october-24-2026',
         'bucket': '10°C', 'conditionId': '0x5', 'end': '2026-10-24T12:00:00Z'},
    ]
    path.write_text(json.dumps({'ts': 1, 'rows': rows}) + '\n')
    doc = h.catalog_from_universe_hist(path, '2026-10-25', '2026-10-25')
    assert list(doc['events']) == ['highest-temperature-in-test-on-october-25-2026']
    event = doc['events']['highest-temperature-in-test-on-october-25-2026']
    assert [m['title'] for m in event['markets']] == ['11°C or below', '12°C', '13°C or higher']
    assert [m['idx'] for m in event['markets']] == [0, 1, 2]
    assert [m['conditionId'] for m in event['markets']] == ['0x1', '0x2', '0x3']


def test_resolve_catalog_path_prefers_explicit_then_protocol():
    assert h.resolve_catalog_path('explicit.json', {'catalog_path': 'protocol.json'}) == 'explicit.json'
    assert h.resolve_catalog_path(None, {'catalog_path': 'protocol.json'}) == 'protocol.json'
    with pytest.raises(ValueError):
        h.resolve_catalog_path(None, {})


def test_format_share_uses_percent_units():
    assert h.format_share(0.496) == '49.6%'
    assert h.format_share(13.611) == '1361.1%'
    assert h.format_share(None) == '—'


def test_evaluate_gates_marks_failed_bootstrap_ci():
    primary = {
        'eligible_events': 30,
        'aggregate': {
            'fills': 100,
            'unresolved_cost': 0.0,
            'net_pnl': 1.0,
            'net_pnl_event_ci95': [-1.0, 2.0],
            'top5_event_share': 0.2,
        },
        'capacity': {'adjusted_peak_open_cost': 100.0},
        'max_positive_date_share': 0.4,
        'positive_dates': 4,
    }
    stress = {
        'fee_0.005': {'aggregate': {'net_pnl': 0.5}},
        'fill_fraction_0.5': {'aggregate': {'net_pnl': 0.5}},
    }
    rule = {
        'min_eligible_events': 30,
        'min_fills': 100,
        'max_unresolved_cost_usd': 0.0,
        'min_base_net_pnl_usd_exclusive': 0.0,
        'min_bootstrap_ci95_low_usd_exclusive': 0.0,
        'max_top5_event_share_exclusive': 0.5,
        'max_single_positive_date_share_exclusive': 0.5,
        'min_positive_dates': 4,
        'fee_0_5c_net_pnl_usd_exclusive': 0.0,
        'fill_fraction_0_5_net_pnl_usd_exclusive': 0.0,
        'max_capacity_adjusted_peak_open_cost_usd': 500.0,
    }
    gates = h.evaluate_gates(primary, stress, rule)
    ci_gate = next(row for row in gates if row['name'] == 'bootstrap_ci_low')
    assert ci_gate['passed'] is False
    assert all(row['passed'] for row in gates if row['name'] != 'bootstrap_ci_low')
