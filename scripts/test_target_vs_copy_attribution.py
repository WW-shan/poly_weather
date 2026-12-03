#!/usr/bin/env python3
"""Tests for Stage AC target-vs-copy attribution."""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_vs_copy_attribution.py'


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'target_vs_copy_attribution_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(index, cond, event, shares, cost, fee, payout, resolved, net,
         net_best=None):
    return {
        'signal_index': index,
        'cond': cond,
        'event': event,
        'target_shares': shares,
        'target_cost': cost,
        'target_fee': fee,
        'payout': payout,
        'net_worst': net,
        'net_best': net if net_best is None else net_best,
        'resolved': resolved,
        'pnl': net if resolved else 0.0,
    }


def test_target_aggregate_keeps_unresolved_worst_at_zero_payout():
    module = _load_module()
    rows = [
        _row(0, '0xwin', 'event-a', 10.0, 0.8, 0.01, 10.0, True, 9.19),
        _row(1, '0xopen', 'event-b', 5.0, 0.2, 0.0, 0.0, False, -0.2,
             net_best=4.8),
    ]
    summary = module.target_aggregate(rows)
    assert summary['orders'] == 2
    assert summary['shares'] == pytest.approx(15.0)
    assert summary['cost'] == pytest.approx(1.0)
    assert summary['fee'] == pytest.approx(0.01)
    assert summary['payout'] == pytest.approx(10.0)
    assert summary['net_worst'] == pytest.approx(8.99)
    assert summary['net_best'] == pytest.approx(13.99)
    assert summary['unit_edge_worst'] == pytest.approx(8.99 / 15.0)
    assert summary['coverage'] == pytest.approx(0.5)
    assert summary['resolved_pnl'] == pytest.approx(9.19)
    assert summary['top1_event_share'] == pytest.approx(1.0)
    assert summary['leave_top1_net'] == pytest.approx(-0.2)


def test_target_aggregate_labels_event_mean_and_total_bootstrap_scale():
    module = _load_module()
    rows = [
        _row(0, '0xa', 'event-a', 1.0, 0.0, 0.0, 1.0, True, 1.0),
        _row(1, '0xb', 'event-b', 1.0, 0.0, 0.0, 3.0, True, 3.0),
    ]
    summary = module.target_aggregate(rows)
    assert 'bootstrap_95_net' not in summary
    mean_ci = summary['bootstrap_95_event_mean_net']
    total_ci = summary['bootstrap_95_total_net_worst']
    assert total_ci[0] == pytest.approx(mean_ci[0] * 2.0)
    assert total_ci[1] == pytest.approx(mean_ci[1] * 2.0)


def test_classify_target_rows_partitions_all_target_shares_once():
    module = _load_module()
    rows = [
        _row(0, '0xc0', 'e0', 1.0, 0.1, 0.0, 1.0, True, 0.9),
        _row(1, '0xc1', 'e1', 2.0, 0.2, 0.0, 0.0, True, -0.2),
        _row(2, '0xc2', 'e2', 3.0, 0.3, 0.0, 0.0, True, -0.3),
        _row(3, '0xc3', 'e3', 4.0, 0.4, 0.0, 0.0, True, -0.4),
        _row(4, '0xc0', 'e0', 5.0, 0.5, 0.0, 5.0, True, 4.5),
    ]
    signals = [
        {'book': {'ts': 10}},
        {'book': {'ts': 11}},
        {'book': {'ts': 12}},
        {'book': None},
        {'book': None},
    ]
    copy_fills = [
        {'signal_index': 0, 'cond': '0xc0'},
    ]
    out = module.classify_target_rows(rows, copy_fills, signals)
    strata = out['strata']
    assert strata['FULL']['orders'] == 5
    assert strata['COPY_FILLED_REQUESTS']['orders'] == 1
    assert strata['BOOK_MATCHED_UNFILLED']['orders'] == 2
    assert strata['NO_BOOK']['orders'] == 2
    assert strata['UNFILLED']['orders'] == 4
    assert strata['COPY_FILLED_CONDITIONS']['orders'] == 2
    assert out['copy_filled_request_indices'] == [0]
    assert out['copy_filled_conditions'] == ['0xc0']
    assert out['partition_reconciles'] is True
    assert sum(strata[key]['shares'] for key in (
        'COPY_FILLED_REQUESTS', 'BOOK_MATCHED_UNFILLED', 'NO_BOOK'
    )) == pytest.approx(strata['FULL']['shares'])


def test_classify_target_rows_rejects_unknown_copy_fill_signal():
    module = _load_module()
    rows = [_row(0, '0xc0', 'e0', 1.0, 0.1, 0.0, 1.0, True, 0.9)]
    with pytest.raises(ValueError, match='signal_index'):
        module.classify_target_rows(
            rows, [{'signal_index': 9, 'cond': '0xc0'}], [{'book': None}])


def test_build_copy_fills_maps_event_local_indices_to_global_signals():
    module = _load_module()
    signals = [
        {'event': 'e1', 'cond': '0xc0', 'side': 'yes', 'target_size': 5.0,
         'signal_price': 0.1, 'signal_ts': 10.0, 'exec_ts': 15.0,
         'book_ts': 16.0, 'book': {'ts': 16.0}, '_signal_date': '2026-10-14',
         '_event_date': '2026-10-15'},
        {'event': 'e1', 'cond': '0xc1', 'side': 'yes', 'target_size': 5.0,
         'signal_price': 0.2, 'signal_ts': 11.0, 'exec_ts': 16.0,
         'book_ts': 17.0, 'book': {'ts': 17.0}, '_signal_date': '2026-10-14',
         '_event_date': '2026-10-15'},
        {'event': 'e2', 'cond': '0xc2', 'side': 'yes', 'target_size': 5.0,
         'signal_price': 0.3, 'signal_ts': 12.0, 'exec_ts': 17.0,
         'book_ts': 18.0, 'book': {'ts': 18.0}, '_signal_date': '2026-10-14',
         '_event_date': '2026-10-16'},
    ]
    results = [
        {'event': 'e1', 'fills_detail': [{
            'cond': '0xc1', 'side': 'yes', 'request_index': 1,
            'size': 2.0, 'price': 0.23, 'ts': 17.0,
            'outcome_yes': False, 'payout_unit': 0.0,
        }]},
        {'event': 'e2', 'fills_detail': [{
            'cond': '0xc2', 'side': 'yes', 'request_index': 0,
            'size': 3.0, 'price': 0.31, 'ts': 18.0,
            'outcome_yes': True, 'payout_unit': 1.0,
        }]},
    ]
    rows = module.build_copy_fills(signals, results)
    assert [row['signal_index'] for row in rows] == [1, 2]
    assert rows[0]['copy_price'] == pytest.approx(0.23)
    assert rows[0]['copy_cost'] == pytest.approx(0.46)
    assert rows[0]['resolved'] is True
    assert rows[0]['payout_unit'] == pytest.approx(0.0)
    assert rows[1]['payout_unit'] == pytest.approx(1.0)


def test_build_copy_fills_rejects_condition_mismatch():
    module = _load_module()
    signals = [{
        'event': 'e1', 'cond': '0xc0', 'side': 'yes', 'target_size': 5.0,
        'signal_ts': 10.0, 'exec_ts': 15.0, 'book_ts': 16.0,
    }]
    results = [{'event': 'e1', 'fills_detail': [{
        'cond': '0xwrong', 'side': 'yes', 'request_index': 0,
        'size': 2.0, 'price': 0.23, 'ts': 17.0,
        'outcome_yes': False, 'payout_unit': 0.0,
    }]}]
    with pytest.raises(ValueError, match='condition'):
        module.build_copy_fills(signals, results)


def test_project_target_row_omits_unavailable_inventory_placeholders():
    module = _load_module()
    row = {
        'signal_index': 0, 'event': 'event-a', 'cond': '0xabc',
        'side': 'yes', 'signal_price': 0.1, 'target_shares': 5.0,
        'target_cost': 0.5, 'target_fee': 0.0, 'target_vwap': 0.1,
        'payout': 0.0, 'net_worst': -0.5, 'net_best': -0.5,
        'resolved': True, 'outcome_yes': False, 'pnl': -0.5,
        'source_role': 'taker', 'book_available': True,
        'prior_yes': 0.0, 'prior_no': 0.0, 'prior_total': 0.0,
        'inventory_context': '',
    }
    projected = module.project_target_row(row)
    assert projected['signal_index'] == 0
    assert projected['target_shares'] == pytest.approx(5.0)
    assert 'prior_yes' not in projected
    assert 'inventory_context' not in projected


def test_decompose_target_copy_gap_reconciles_three_components():
    module = _load_module()
    out = module.decompose_target_copy_gap(
        target_full={'net_worst': 10.0},
        target_copy_filled={'net_worst': 4.0},
        counterfactual={'target_price_net_worst': 3.0,
                        'copy_net_worst': 1.0},
        copy_summary={'net_worst': 1.0},
    )
    assert out['selection_gap'] == pytest.approx(-6.0)
    assert out['share_composition_gap'] == pytest.approx(-1.0)
    assert out['execution_gap'] == pytest.approx(-2.0)
    assert out['copy_minus_target_full'] == pytest.approx(-9.0)
    assert out['reconciliation_residual'] == pytest.approx(0.0)


def test_copy_fill_counterfactual_reconciles_price_gap_and_fee_credit():
    module = _load_module()
    signals = [{'signal_price': 0.20}]
    economics = [{
        'target_shares': 10.0,
        'target_cost': 2.0,
        'target_fee': 0.01,
        'target_vwap': 0.20,
    }]
    fills = [{
        'signal_index': 0,
        'size': 4.0,
        'copy_price': 0.23,
        'payout_unit': 1.0,
        'resolved': True,
        'event': 'event-a',
    }]
    out = module.copy_fill_counterfactual(fills, signals, economics)
    assert out['fills'] == 1
    assert out['shares'] == pytest.approx(4.0)
    assert out['copy_net_worst'] == pytest.approx(3.08)
    assert out['target_price_net_worst'] == pytest.approx(3.196)
    assert out['price_gap_cost'] == pytest.approx(0.12)
    assert out['fee_credit'] == pytest.approx(0.004)
    assert out['execution_gap'] == pytest.approx(-0.116)
    assert out['execution_gap_unit'] == pytest.approx(-0.029)
    assert out['reconciliation_error'] == pytest.approx(0.0, abs=1e-12)


def test_copy_fill_counterfactual_treats_unresolved_as_zero_payout():
    module = _load_module()
    signals = [{'signal_price': 0.10}]
    economics = [{
        'target_shares': 5.0,
        'target_cost': 0.5,
        'target_fee': 0.0,
        'target_vwap': 0.10,
    }]
    fills = [{
        'signal_index': 0,
        'size': 2.0,
        'copy_price': 0.12,
        'payout_unit': None,
        'resolved': False,
        'event': 'event-a',
    }]
    out = module.copy_fill_counterfactual(fills, signals, economics)
    assert out['copy_net_worst'] == pytest.approx(-0.24)
    assert out['target_price_net_worst'] == pytest.approx(-0.20)
    assert out['execution_gap'] == pytest.approx(-0.04)


def test_copy_fill_counterfactual_rejects_invalid_signal_mapping():
    module = _load_module()
    with pytest.raises(ValueError, match='signal_index'):
        module.copy_fill_counterfactual(
            [{'signal_index': 2, 'size': 1.0, 'copy_price': 0.2,
              'payout_unit': 0.0, 'resolved': True}],
            [{'signal_price': 0.1}],
            [{'target_shares': 1.0, 'target_fee': 0.0}])
