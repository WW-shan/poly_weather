#!/usr/bin/env python3
"""Tests for resolved-vs-unresolved fill attribution."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_inventory_resolution_attribution.py'
BASE = ROOT / 'data/research/target_behavior_replication_2026-11-04'
HISTORICAL = BASE / 'stage_u_inventory_ledger_2026-10-27_11-03'
HISTORICAL_OUTCOMES = BASE / 'stage_t_signal_date_outcome_union_2026-10-27_11-03/outcomes_union.json'
HISTORICAL_SUMMARY = BASE / 'stage_t_signal_date_outcome_union_2026-10-27_11-03/result.json'
FORWARD = BASE / 'stage_u_forward_inventory_context_2026-11-04'
FORWARD_OUTCOMES = (
    BASE / 'stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/'
    'VERIFIED_OUTCOMES.json')
FORWARD_SUMMARY = (
    BASE / 'stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/'
    'result.json')


def _load_module():
    spec = importlib.util.spec_from_file_location(
        'target_inventory_resolution_attribution_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _synthetic_signals():
    return [
        {'event': 'e1', 'cond': 'c1', 'side': 'yes', 'book': {},
         'inventory_context': 'PRIOR_YES_ONLY',
         'prior_buy_context': 'PRIOR_YES_BUY'},
        {'event': 'e1', 'cond': 'c2', 'side': 'yes', 'book': {},
         'inventory_context': 'PRIOR_YES_ONLY',
         'prior_buy_context': 'PRIOR_YES_BUY'},
        {'event': 'e2', 'cond': 'c3', 'side': 'yes', 'book': None,
         'inventory_context': 'BOTH_SIDES',
         'prior_buy_context': 'BOTH_PRIOR_BUYS'},
    ]


def _synthetic_results():
    return [
        {'event': 'e1', 'fills_detail': [
            {'request_index': 0, 'cond': 'c1', 'side': 'yes', 'size': 10.0,
             'price': 0.2, 'outcome_yes': True, 'payout_unit': 1.0},
            {'request_index': 1, 'cond': 'c2', 'side': 'yes', 'size': 5.0,
             'price': 0.4, 'outcome_yes': None, 'payout_unit': None},
        ]},
        {'event': 'e2', 'fills_detail': [
            {'request_index': 0, 'cond': 'c3', 'side': 'yes', 'size': 4.0,
             'price': 0.3, 'outcome_yes': False, 'payout_unit': 0.0},
        ]},
    ]


def test_attribute_fills_separates_resolved_and_unresolved():
    module = _load_module()
    result = module.attribute_fills(
        _synthetic_signals(), _synthetic_results())
    overall = result['overall']
    assert overall['requests'] == 3
    assert overall['matched_requests'] == 2
    assert overall['fills'] == 3
    assert overall['buy_shares'] == pytest.approx(19.0)
    assert overall['buy_cost'] == pytest.approx(5.2)
    assert overall['resolved_fills'] == 2
    assert overall['resolved_shares'] == pytest.approx(14.0)
    assert overall['resolved_pnl'] == pytest.approx(6.8)
    assert overall['unresolved_fills'] == 1
    assert overall['unresolved_shares'] == pytest.approx(5.0)
    assert overall['unresolved_cost'] == pytest.approx(2.0)
    assert overall['unresolved_max_payout'] == pytest.approx(5.0)
    assert overall['net_worst'] == pytest.approx(4.8)
    assert overall['net_best'] == pytest.approx(9.8)
    assert overall['coverage'] == pytest.approx(2 / 3)

    yes_only = result['by_inventory_context']['PRIOR_YES_ONLY']
    assert yes_only['fills'] == 2
    assert yes_only['resolved_pnl'] == pytest.approx(8.0)
    assert yes_only['unresolved_cost'] == pytest.approx(2.0)
    assert yes_only['net_worst'] == pytest.approx(6.0)
    both = result['by_inventory_context']['BOTH_SIDES']
    assert both['fills'] == 1
    assert both['resolved_pnl'] == pytest.approx(-1.2)
    assert both['net_worst'] == pytest.approx(-1.2)


def test_build_fill_rows_rejects_unmapped_request_index():
    module = _load_module()
    results = _synthetic_results()
    results[0]['fills_detail'][0]['request_index'] = 9
    with pytest.raises(ValueError, match='request_index'):
        module.build_fill_rows(_synthetic_signals(), results)


def test_build_fill_rows_rejects_inconsistent_resolution_fields():
    module = _load_module()
    results = _synthetic_results()
    results[0]['fills_detail'][0]['payout_unit'] = None
    with pytest.raises(ValueError, match='resolution fields'):
        module.build_fill_rows(_synthetic_signals(), results)


def test_forward_resolution_attribution_reproduces_frozen_totals(tmp_path):
    if not (FORWARD / 'SIGNALS_WITH_INVENTORY.jsonl').is_file():
        pytest.skip('purged forward inventory-attribution artifact is unavailable')
    module = _load_module()
    result = module.run(
        signals_path=FORWARD / 'SIGNALS_WITH_INVENTORY.jsonl',
        outcomes_path=FORWARD_OUTCOMES,
        expected_summary_path=FORWARD_SUMMARY,
        out_dir=tmp_path,
        label='forward_2026-11-04',
    )
    overall = result['overall']
    assert result['status'] == 'DATA_BLOCKED'
    assert result['checks']['full_reproduction']['matches'] is True
    assert overall['fills'] == 82
    assert overall['resolved_fills'] == 22
    assert overall['unresolved_fills'] == 60
    assert overall['resolved_shares'] == pytest.approx(305.689494, abs=1e-9)
    assert overall['resolved_pnl'] == pytest.approx(3.311588216, abs=1e-9)
    assert overall['unresolved_cost'] == pytest.approx(42.74541478, abs=1e-9)
    assert overall['net_worst'] == pytest.approx(-39.433826564, abs=1e-9)
    assert overall['net_best'] == pytest.approx(698.580887436, abs=1e-9)
    assert overall['coverage'] == pytest.approx(10 / 39)
    assert overall['target_shares'] == pytest.approx(1400.002903, abs=1e-9)
    assert overall['copy_shares'] == pytest.approx(1043.704208, abs=1e-9)
    assert overall['mean_price_delta'] == pytest.approx(
        0.005951219883207298, abs=1e-12)
    assert overall['mean_fill_ratio'] == pytest.approx(
        0.8202890624175652, abs=1e-12)
    assert overall['extra_cost'] == pytest.approx(5.88271212401563, abs=1e-9)
    assert overall['resolved_extra_cost'] == pytest.approx(
        1.4383817946322706, abs=1e-9)
    assert overall['unresolved_extra_cost'] == pytest.approx(
        4.444330329383361, abs=1e-9)
    assert overall['mean_copy_delay_seconds'] == pytest.approx(30.0)
    assert overall['mean_book_wait_seconds'] == pytest.approx(
        75.40243902439025, abs=1e-9)
    assert result['by_inventory_context']['PRIOR_YES_ONLY']['resolved_pnl'] == pytest.approx(
        -9.117411784, abs=1e-9)
    assert result['by_inventory_context']['PRIOR_YES_ONLY']['resolved_fills'] == 18
    assert result['by_inventory_context']['BOTH_SIDES']['resolved_pnl'] == pytest.approx(
        -0.451, abs=1e-9)
    assert result['by_inventory_context']['PRIOR_NO_ONLY']['resolved_pnl'] == pytest.approx(
        13.6, abs=1e-9)
    assert (tmp_path / 'RESULT.json').is_file()
    assert (tmp_path / 'FILLS.jsonl').is_file()


def test_historical_resolution_attribution_reproduces_frozen_totals(tmp_path):
    if not (HISTORICAL / 'SIGNALS_WITH_INVENTORY.jsonl').is_file():
        pytest.skip('purged historical inventory-attribution artifact is unavailable')
    module = _load_module()
    result = module.run(
        signals_path=HISTORICAL / 'SIGNALS_WITH_INVENTORY.jsonl',
        outcomes_path=HISTORICAL_OUTCOMES,
        expected_summary_path=HISTORICAL_SUMMARY,
        out_dir=tmp_path,
        label='historical_2026-10-27_11-03',
    )
    overall = result['overall']
    assert result['status'] == 'EXPLORATORY'
    assert result['checks']['full_reproduction']['matches'] is True
    assert overall['fills'] == 398
    assert overall['resolved_fills'] == 379
    assert overall['unresolved_fills'] == 19
    assert overall['resolved_shares'] == pytest.approx(5142.075429, abs=1e-9)
    assert overall['resolved_pnl'] == pytest.approx(318.833566299, abs=1e-9)
    assert overall['unresolved_cost'] == pytest.approx(13.48422, abs=1e-9)
    assert overall['net_worst'] == pytest.approx(305.349346299, abs=1e-9)
    assert overall['net_best'] == pytest.approx(440.569346299, abs=1e-9)
    assert overall['coverage'] == pytest.approx(0.95)
    assert overall['target_shares'] == pytest.approx(7352.541737, abs=1e-9)
    assert overall['copy_shares'] == pytest.approx(5277.295429, abs=1e-9)
    assert overall['mean_price_delta'] == pytest.approx(
        0.00420859215648636, abs=1e-12)
    assert overall['mean_fill_ratio'] == pytest.approx(
        0.8061631085372691, abs=1e-12)
    assert overall['extra_cost'] == pytest.approx(18.195030979017474, abs=1e-9)
    assert result['by_inventory_context']['PRIOR_YES_ONLY']['resolved_pnl'] == pytest.approx(
        197.97404721, abs=1e-9)
    assert result['by_inventory_context']['BOTH_SIDES']['resolved_pnl'] == pytest.approx(
        98.669854696, abs=1e-9)


def test_cost_formatter_is_not_signed():
    module = _load_module()
    assert module._fmt_cost(42.75) == '$42.75'
    assert module._fmt_cost(None) == 'n/a'


def test_unit_formatter_handles_missing_and_signed_values():
    module = _load_module()
    assert module._fmt_unit(None) == 'n/a'
    assert module._fmt_unit(0.05416090636015961) == '+5.42c'
    assert module._fmt_unit(-0.034576317947654006) == '-3.46c'


def test_execution_gap_metrics_compare_copy_to_target():
    module = _load_module()
    signals = [
        {'event': 'e1', 'cond': 'c1', 'side': 'yes', 'book': {},
         'inventory_context': 'PRIOR_YES_ONLY',
         'prior_buy_context': 'PRIOR_YES_BUY', 'signal_price': 0.20,
         'target_size': 10.0, 'signal_ts': 100, 'exec_ts': 130,
         'book_ts': 140},
        {'event': 'e1', 'cond': 'c2', 'side': 'yes', 'book': {},
         'inventory_context': 'PRIOR_YES_ONLY',
         'prior_buy_context': 'PRIOR_YES_BUY', 'signal_price': 0.40,
         'target_size': 5.0, 'signal_ts': 100, 'exec_ts': 130,
         'book_ts': 140},
    ]
    results = [{'event': 'e1', 'fills_detail': [
        {'request_index': 0, 'cond': 'c1', 'side': 'yes', 'size': 10.0,
         'price': 0.21, 'outcome_yes': True, 'payout_unit': 1.0},
        {'request_index': 1, 'cond': 'c2', 'side': 'yes', 'size': 5.0,
         'price': 0.42, 'outcome_yes': None, 'payout_unit': None},
    ]}]
    result = module.attribute_fills(signals, results)
    overall = result['overall']
    assert overall['target_shares'] == pytest.approx(15.0)
    assert overall['copy_shares'] == pytest.approx(15.0)
    assert overall['mean_price_delta'] == pytest.approx(0.015)
    assert overall['mean_fill_ratio'] == pytest.approx(1.0)
    assert overall['extra_cost'] == pytest.approx(0.20)
    assert overall['resolved_extra_cost'] == pytest.approx(0.10)
    assert overall['unresolved_extra_cost'] == pytest.approx(0.10)
    assert overall['mean_copy_delay_seconds'] == pytest.approx(30.0)
    assert overall['mean_book_wait_seconds'] == pytest.approx(10.0)
