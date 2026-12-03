#!/usr/bin/env python3
"""Tests for target action-level economics attribution."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_action_economics.py'
STAGE_T = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_t_signal_date_outcome_union_2026-10-27_11-03')


def _load_module():
    spec = importlib.util.spec_from_file_location(
        'target_action_economics_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _order(**overrides):
    row = {
        'order_hash': '0xorder',
        'condition': '0xcond',
        'role': 'taker',
        'side': 'buy',
        '_leg': 'yes',
        'total_shares': 10.0,
        'total_cost': 2.0,
        'vwap': 0.2,
        'first_ts': 1_793_750_000,
        '_event': 'event-a',
        '_signal_date': '2026-11-04',
        '_event_date': '2026-11-05',
    }
    row.update(overrides)
    return row


def test_order_economics_handles_yes_no_and_unresolved():
    module = _load_module()
    yes_win = module.order_economics(_order(), {'0xcond': True}, 0.01)
    assert yes_win['resolved'] is True
    assert yes_win['side'] == 'buy'
    assert yes_win['payout_unit'] == pytest.approx(1.0)
    assert yes_win['net_worst'] == pytest.approx(7.99)
    assert yes_win['net_best'] == pytest.approx(7.99)

    yes_loss = module.order_economics(_order(), {'0xcond': False}, 0.01)
    assert yes_loss['payout_unit'] == pytest.approx(0.0)
    assert yes_loss['net_worst'] == pytest.approx(-2.01)

    no_win = module.order_economics(
        _order(_leg='no'), {'0xcond': False}, 0.01)
    assert no_win['payout_unit'] == pytest.approx(1.0)
    assert no_win['net_worst'] == pytest.approx(7.99)

    unresolved = module.order_economics(_order(), {}, 0.01)
    assert unresolved['resolved'] is False
    assert unresolved['net_worst'] == pytest.approx(-2.01)
    assert unresolved['net_best'] == pytest.approx(7.99)


def test_aggregate_order_economics_keeps_event_clustering():
    module = _load_module()
    rows = [
        module.order_economics(_order(order_hash='a'), {'0xcond': True}, 0.0),
        module.order_economics(_order(order_hash='b', total_shares=5.0,
                                      total_cost=1.0), {'0xcond': True}, 0.0),
        module.order_economics(_order(order_hash='c', total_shares=4.0,
                                      total_cost=2.0), {'0xcond': False}, 0.0),
    ]
    result = module.aggregate_order_economics(rows)
    assert result['orders'] == 3
    assert result['shares'] == pytest.approx(19.0)
    assert result['net_worst'] == pytest.approx(10.0)
    assert result['events'] == 1
    assert result['positive_events'] == 1
    assert result['negative_events'] == 0


def test_price_bin_aggregation_uses_fixed_edges():
    module = _load_module()
    rows = [
        module.order_economics(_order(order_hash='a', vwap=0.04,
                                      total_cost=0.4), {'0xcond': True}, 0.0),
        module.order_economics(_order(order_hash='b', vwap=0.2,
                                      total_cost=2.0), {'0xcond': False}, 0.0),
    ]
    result = module.aggregate_price_bins(rows, edges=(0.0, 0.05, 0.3))
    assert result['bins'][0]['label'] == '[0.0, 0.05)'
    assert result['bins'][0]['orders'] == 1
    assert result['bins'][1]['orders'] == 1


def test_run_reproduces_historical_action_totals(tmp_path):
    if not (STAGE_T / 'result.json').is_file():
        pytest.skip('purged Stage T action-economics artifact is unavailable')
    module = _load_module()
    result_path = STAGE_T / 'result.json'
    outcomes_path = STAGE_T / 'outcomes_union.json'
    result = module.run(
        out_dir=tmp_path, result_path=result_path, outcomes_path=outcomes_path)
    assert result['status'] == 'DIAGNOSTIC_ONLY'
    assert result['production'] == 'NO-GO'
    assert result['audit']['raw_order_rows'] == 44560
    assert result['audit']['admitted_order_rows'] == 44559
    assert result['audit']['no_asset_leg'] == 1
    assert result['by_role']['maker']['net_worst'] == pytest.approx(
        -4836.11, abs=0.01)
    assert result['by_role']['taker']['net_worst'] == pytest.approx(
        -1733.23, abs=0.01)
    assert result['by_role_leg']['taker/yes']['net_worst'] == pytest.approx(
        -131.36, abs=0.01)
    assert result['by_role_leg']['taker/no']['net_worst'] == pytest.approx(
        -1601.87, abs=0.01)
    assert result['checks']['all_checks_pass'] is True
    for name in (
        'RESULT.json', 'ROLE_LEG.json', 'PRICE_BINS.json',
        'ORDERS_WITH_ECONOMICS.jsonl', 'SOURCE_AUDIT.json', 'README.md',
    ):
        assert (tmp_path / name).is_file()
