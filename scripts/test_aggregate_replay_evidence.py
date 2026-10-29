#!/usr/bin/env python3
"""Regression for the reproducible replay evidence aggregator."""
import sys
import os

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aggregate_replay_evidence as a


def payload(*, realized=10.0, mark_override=None, shares=1000.0,
            price=0.8, size=None, due=0.0, future=0.0, unknown=0.0,
            coverage=1.0, maxdd=12.0, stale_mark=3.0,
            min_eq=-5.0, name='strict__b__14.json'):
    size = shares if size is None else size
    bounds = a.expected_window_bounds(name)
    buy_cost = shares * price
    mark = realized * -2.0 if mark_override is None else mark_override
    total = realized + mark
    total_stale = total + stale_mark
    return {
        'name': 'combined_true_replay',
        'start': bounds['start'],
        'end': bounds['end'],
        'config': {'settle_cutoff': bounds['cutoff'], 'family': 'highest'},
        'fills': [
            {'size': size, 'price': price,
             'sleeve_alloc': {'q': size}},
        ],
        'summary': {
            'fills': 1,
            'buy_sh': shares,
            'buy_cost': buy_cost,
            'merge_pnl': realized,
            'settle_pnl': 0.0,
            'realized_total': realized,
            'mark_pnl': mark,
            'stale_mark_pnl': stale_mark,
            'total': total,
            'total_with_stale_marks': total_stale,
            'unresolved_cost': due + future + unknown,
            'stale_mark_cost': abs(stale_mark),
            'unknown_cost': unknown,
            'due_open_cost': due,
            'future_open_cost': future,
            'mark_conditions': 1,
            'stale_mark_conditions': 1,
            'unknown_conditions': 0,
            'maxdd_mkt': maxdd,
            'min_eq_mkt': min_eq,
            'max_inv': buy_cost,
            'max_event_inv': buy_cost,
            'merge_cost': 0.0,
            'settled_cost': buy_cost if coverage == 1.0 else 0.0,
            'closed_cost': buy_cost if coverage == 1.0 else 0.0,
            'cash': 7500.0 - buy_cost + (buy_cost if coverage == 1.0 else 0.0),
            'min_cash': 7500.0 - buy_cost,
            'settlement_coverage': coverage,
            'mark_age_med': 20.0,
            'mark_age_max': 40.0,
            'stale_mark_age_med': 1000.0,
            'stale_mark_age_max': 2000.0,
        },
    }


def test_classifies_exact_expected_window_set():
    names = [name for group in a.SCOPES.values() for name in group]
    assert len(names) == 37
    assert len(set(names)) == 37
    for scope, group in a.SCOPES.items():
        for name in group:
            assert a.classify_window(name) == scope, (name, scope)
    assert a.classify_window('strict__b__24.json') is None
    assert a.classify_window('strict__b__14_oos.json') is None


def test_realized_and_total_edge_are_distinct():
    out = a.aggregate_scope([payload(realized=10.0, mark_override=-20.0)])
    assert out['realized_edge_c'] == pytest.approx(1.0)
    assert out['total_edge_c'] == pytest.approx(-1.0)
    assert out['edge_c'] == pytest.approx(out['realized_edge_c'])
    assert out['positive_windows'] == 1
    assert out['total_positive_windows'] == 0


def test_scope_aggregation_uses_explicit_sum_max_and_median_rules():
    one = payload(realized=10.0, mark_override=-20.0, maxdd=12.0)
    two = payload(realized=30.0, mark_override=10.0, maxdd=50.0)
    one['summary']['mark_age_med'] = 10.0
    two['summary']['mark_age_med'] = 30.0
    one['summary']['stale_mark_age_med'] = None
    two['summary']['stale_mark_age_med'] = 4000.0
    one['summary']['settlement_coverage'] = 0.9
    one['summary']['settled_cost'] = 900.0
    one['summary']['due_open_cost'] = 100.0
    one['summary']['unresolved_cost'] = 100.0
    one['summary']['future_open_cost'] = 0.0
    one['summary']['unknown_cost'] = 0.0
    out = a.aggregate_scope([one, two])
    assert out['windows'] == 2
    assert out['fills'] == 2
    assert out['buy_sh'] == pytest.approx(2000.0)
    assert out['shares'] == pytest.approx(out['buy_sh'])
    assert out['realized_total'] == pytest.approx(40.0)
    assert out['realized'] == pytest.approx(out['realized_total'])
    assert out['total'] == pytest.approx(30.0)
    assert out['mark'] == pytest.approx(out['mark_pnl'])
    assert out['stale_mark'] == pytest.approx(out['stale_mark_pnl'])
    assert out['total_with_stale'] == pytest.approx(out['total_with_stale_marks'])
    assert out['maxdd'] == pytest.approx(50.0)
    assert out['min_due_coverage'] == pytest.approx(0.9)
    assert out['mark_age_med'] == pytest.approx(20.0)
    assert out['stale_mark_age_med'] == pytest.approx(4000.0)
    assert out['realized_edge_c'] == pytest.approx(2.0)
    assert out['total_edge_c'] == pytest.approx(1.5)


def test_validation_rebuilds_fill_count_shares_and_cost():
    good = payload(shares=10.0, price=0.8)
    a.validate_payload(good, 'strict__b__14.json')
    bad = payload(shares=10.0, price=0.8)
    bad['summary']['buy_sh'] = 11.0
    with pytest.raises(ValueError, match='buy_sh'):
        a.validate_payload(bad, 'strict__b__14.json')


def test_validation_rejects_ambiguous_or_unclosed_accounting():
    bad = payload()
    bad['summary']['total'] += 1.0
    with pytest.raises(ValueError, match='total = realized'):
        a.validate_payload(bad, 'strict__b__14.json')

    bad = payload()
    bad['summary']['unresolved_cost'] += 1.0
    with pytest.raises(ValueError, match='unresolved'):
        a.validate_payload(bad, 'strict__b__14.json')

    bad = payload()
    bad['summary']['cash'] = -1.0
    with pytest.raises(ValueError, match='negative ending cash'):
        a.validate_payload(bad, 'strict__b__14.json')

    bad = payload()
    bad['summary'].pop('min_eq_mkt')
    with pytest.raises(ValueError, match='min_eq_mkt'):
        a.validate_payload(bad, 'strict__b__14.json')


def test_validation_rejects_bad_sleeve_allocation():
    bad = payload()
    bad['fills'][0]['sleeve_alloc'] = {'q': 0.5}
    with pytest.raises(ValueError, match='sleeve allocation'):
        a.validate_payload(bad, 'strict__b__14.json')


def test_validation_rejects_payload_from_the_wrong_window():
    bad = payload()
    bad['start'] = '2026-10-13T12:00:00Z'
    with pytest.raises(ValueError, match='filename-implied'):
        a.validate_payload(bad, 'strict__b__14.json')
    bad = payload()
    bad['config']['settle_cutoff'] = '2026-10-16T12:00:00Z'
    with pytest.raises(ValueError, match='filename-implied'):
        a.validate_payload(bad, 'strict__b__14.json')


def test_load_inputs_rejects_an_unassigned_replay(tmp_path):
    for name in [name for group in a.SCOPES.values() for name in group]:
        (tmp_path / name).write_text(
            __import__('json').dumps(payload(name=name)))
    found = a.load_inputs(str(tmp_path))
    assert len(found) == 37
    (tmp_path / 'strict__b__24.json').write_text(
        __import__('json').dumps(payload()))
    with pytest.raises(ValueError, match='unassigned'):
        a.load_inputs(str(tmp_path))


def test_window_loader_rejects_duplicate_keys(tmp_path):
    path = tmp_path / 'strict__b__14.json'
    path.write_text('{"summary": {}, "fills": [], "summary": {}}')
    with pytest.raises(ValueError, match='cannot load replay JSON'):
        a._load_window(str(path))


def test_atomic_writer_rejects_nonfinite_and_cleans_temp(tmp_path):
    path = tmp_path / 'summary.json'
    path.write_text('{"old": true}\n')
    with pytest.raises(ValueError):
        a._write_json(str(path), {'bad': float('nan')})
    assert path.read_text() == '{"old": true}\n'
    assert list(tmp_path.glob('*.tmp')) == []
