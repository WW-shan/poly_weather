#!/usr/bin/env python3
"""Tests for causal target-selection shift diagnostics."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_selection_shift_diagnostics.py'


def _load_module():
    spec = importlib.util.spec_from_file_location(
        'target_selection_shift_diagnostics_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frozen_configs():
    base = ROOT / 'data/research/target_behavior_replication_2026-11-04'
    historical = {
        'signals': base / 'stage_u_inventory_ledger_2026-10-27_11-03/SIGNALS_WITH_INVENTORY.jsonl',
        'outcomes': base / 'stage_t_signal_date_outcome_union_2026-10-27_11-03/outcomes_union.json',
        'result': base / 'stage_t_signal_date_outcome_union_2026-10-27_11-03/result.json',
        'audit': base / 'stage_t_signal_date_outcome_union_2026-10-27_11-03/AUDIT.json',
    }
    forward = {
        'signals': base / 'stage_u_forward_inventory_context_2026-11-04/SIGNALS_WITH_INVENTORY.jsonl',
        'outcomes': base / 'stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/VERIFIED_OUTCOMES.json',
        'result': base / 'stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/result.json',
        'audit': base / 'stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/AUDIT.json',
    }
    return historical, forward


def _frozen_artifacts_available() -> bool:
    historical, forward = _frozen_configs()
    return all(path.is_file()
               for config in (historical, forward)
               for path in config.values())


def _signal():
    return {
        'event': 'highest-temperature-in-jeddah-on-november-5-2026',
        'cond': '0xabc',
        'side': 'yes',
        'signal_price': 0.08,
        'target_size': 20.0,
        'signal_ts': 1_793_750_000,
        'book_ts': 1_793_750_030,
        'book_wait': 30.0,
        '_signal_date': '2026-11-04',
        '_event_date': '2026-11-05',
        'prior_yes': 50.0,
        'prior_no': 10.0,
        'prior_yes_buy_count': 3,
        'prior_no_buy_count': 1,
        'prior_conversion_count': 2,
        'prior_merge_count': 4,
        'inventory_context': 'BOTH_SIDES',
        'prior_buy_context': 'BOTH_PRIOR_BUYS',
        'prior_conversion_context': 'PRIOR_CONVERSION',
        'prior_merge_context': 'PRIOR_MERGE',
        'book': {
            'yes_bid': 0.06,
            'yes_ask': 0.09,
            'yes_bid_sz': 10.0,
            'yes_ask_sz': 30.0,
        },
        'markets': [
            {'conditionId': '0xa', 'idx': 0, 'bucket': '30C'},
            {'conditionId': '0xabc', 'idx': 1, 'bucket': '31C'},
            {'conditionId': '0xc', 'idx': 2, 'bucket': '32C'},
        ],
        # These are deliberately present but must not enter decision-time features.
        'outcome_yes': True,
        'payout_unit': 1.0,
    }


def test_extract_signal_features_uses_only_causal_signal_fields():
    module = _load_module()
    features = module.extract_signal_features(_signal())
    assert features['signal_price'] == pytest.approx(0.08)
    assert features['target_size'] == pytest.approx(20.0)
    assert features['yes_mid'] == pytest.approx(0.075)
    assert features['spread'] == pytest.approx(0.03)
    assert features['ask_depth_ratio'] == pytest.approx(1.5)
    assert features['bid_depth_ratio'] == pytest.approx(0.5)
    assert features['prior_total'] == pytest.approx(60.0)
    assert features['prior_yes_share'] == pytest.approx(50.0 / 60.0)
    assert features['ladder_idx'] == 1
    assert features['ladder_size'] == 3
    assert features['ladder_position'] == pytest.approx(0.5)
    assert features['distance_from_center'] == pytest.approx(0.0)
    assert features['days_to_event'] == 1
    assert features['city'] == 'jeddah'
    assert 'outcome_yes' not in features
    assert 'payout_unit' not in features


def test_extract_signal_features_handles_missing_book_and_ladder():
    module = _load_module()
    signal = _signal()
    signal['book'] = None
    signal['markets'] = []
    features = module.extract_signal_features(signal)
    assert features['book_available'] is False
    assert features['yes_mid'] is None
    assert features['spread'] is None
    assert features['ask_depth_ratio'] is None
    assert features['ladder_idx'] is None
    assert features['ladder_size'] is None
    assert features['ladder_position'] is None


def test_compare_feature_distributions_reports_shift_and_missingness():
    module = _load_module()
    hist = [
        {'x': 0.1, 'y': None},
        {'x': 0.2, 'y': 1.0},
        {'x': 0.3, 'y': 2.0},
    ]
    fwd = [
        {'x': 0.4, 'y': None},
        {'x': 0.5, 'y': 3.0},
        {'x': 0.6, 'y': 4.0},
    ]
    result = module.compare_feature_distributions(hist, fwd, ('x', 'y'))
    assert result['x']['historical']['count'] == 3
    assert result['x']['forward']['count'] == 3
    assert result['x']['standardized_mean_difference'] > 0
    assert result['x']['missing_rate_historical'] == 0.0
    assert result['x']['missing_rate_forward'] == 0.0
    assert result['y']['missing_rate_historical'] == pytest.approx(1 / 3)
    assert result['y']['missing_rate_forward'] == pytest.approx(1 / 3)


def test_event_level_bin_stats_do_not_double_count_events():
    module = _load_module()
    rows = [
        {'event': 'e1', 'feature': 0.1, 'size': 2.0, 'resolved': True,
         'pnl': 1.0, 'net_worst': 1.0},
        {'event': 'e1', 'feature': 0.2, 'size': 3.0, 'resolved': False,
         'pnl': 0.0, 'net_worst': -2.0},
        {'event': 'e2', 'feature': 0.3, 'size': 1.0, 'resolved': True,
         'pnl': -0.5, 'net_worst': -0.5},
    ]
    result = module.event_level_bin_stats(
        rows, feature='feature', edges=(0.0, 0.25, 0.5))
    low = result['bins'][0]
    high = result['bins'][1]
    assert low['label'] == '[0.0, 0.25)'
    assert low['fills'] == 2
    assert low['events'] == 1
    assert low['event_net_worst_sum'] == pytest.approx(-1.0)
    assert low['resolved_buy_shares'] == pytest.approx(2.0)
    assert high['fills'] == 1
    assert high['events'] == 1
    assert high['event_net_worst_sum'] == pytest.approx(-0.5)


def test_attach_features_to_fills_preserves_signal_identity_and_features():
    module = _load_module()
    signals = [_signal()]
    fills = [{
        'event': signals[0]['event'], 'cond': signals[0]['cond'],
        'request_index': 0, 'size': 5.0, 'price': 0.10,
        'signal_price': 0.08, 'target_size': 20.0,
        'resolved': True, 'pnl': 1.0, 'net_worst': 1.0,
    }]
    rows = module.attach_features_to_fills(signals, fills)
    assert rows[0]['features']['city'] == 'jeddah'
    assert rows[0]['city'] == 'jeddah'
    assert rows[0]['size'] == pytest.approx(5.0)


def test_attach_features_to_fills_fails_closed_on_signal_mismatch():
    module = _load_module()
    signals = [_signal()]
    fills = [{
        'event': signals[0]['event'], 'cond': signals[0]['cond'],
        'request_index': 0, 'size': 5.0, 'price': 0.10,
        'signal_price': 0.09, 'target_size': 20.0,
        'resolved': True, 'pnl': 1.0, 'net_worst': 1.0,
    }]
    with pytest.raises(ValueError, match='signal_price'):
        module.attach_features_to_fills(signals, fills)


def test_historical_quantile_edges_are_deterministic_and_skip_constant_features():
    module = _load_module()
    assert module.historical_quantile_edges([0, 1, 2, 3, 4], n_bins=4) == pytest.approx(
        [0.0, 1.0, 2.0, 3.0, 4.0])
    assert module.historical_quantile_edges([1, 1, 1, 1], n_bins=4) is None
    assert module.historical_quantile_edges([], n_bins=4) is None


def test_bootstrap_ci_is_reproducible_and_brackets_the_sample_mean():
    module = _load_module()
    values = [0.0, 1.0, 2.0, 3.0, 4.0]
    first = module._bootstrap_ci(values, n=200, seed=7)
    second = module._bootstrap_ci(values, n=200, seed=7)
    assert first == second
    assert first[0] <= 2.0 <= first[1]
    assert module._bootstrap_ci([], n=200, seed=7) is None


def test_categorical_shift_reports_counts_and_share_differences():
    module = _load_module()
    hist = [{'x': 'a'}, {'x': 'a'}, {'x': 'b'}]
    fwd = [{'x': 'b'}, {'x': 'b'}, {'x': 'c'}]
    result = module.categorical_shift(hist, fwd, 'x')
    assert result['historical']['a'] == pytest.approx(2 / 3)
    assert result['forward']['a'] == pytest.approx(0.0)
    assert result['difference_forward_minus_historical']['a'] == pytest.approx(-2 / 3)
    assert result['historical']['b'] == pytest.approx(1 / 3)
    assert result['forward']['b'] == pytest.approx(2 / 3)
    assert result['forward']['c'] == pytest.approx(1 / 3)


def test_load_target_order_economics_reconciles_signal_and_source_orders(tmp_path):
    module = _load_module()
    signal = _signal()
    signal['target_size'] = 10.0
    signal['source_order_hashes'] = ['0xorder']
    orders = tmp_path / 'orders.jsonl'
    orders.write_text(
        '{"order_hash":"0xorder","total_shares":10.0,"total_cost":0.8,'
        '"vwap":0.08,"condition":"0xabc","side":"buy","role":"taker"}\n',
        encoding='utf-8')
    fills = tmp_path / 'fills.jsonl'
    fills.write_text(
        '{"order_hash":"0xorder","target_order":true,"fee":10000}\n',
        encoding='utf-8')
    result = module.load_target_order_economics([signal], orders, fills)
    assert result[0]['target_shares'] == pytest.approx(10.0)
    assert result[0]['target_cost'] == pytest.approx(0.8)
    assert result[0]['target_fee'] == pytest.approx(0.01)
    assert result[0]['target_vwap'] == pytest.approx(0.08)


def test_load_target_order_economics_fails_closed_on_duplicate_order(tmp_path):
    module = _load_module()
    signal = _signal()
    signal['target_size'] = 10.0
    signal['source_order_hashes'] = ['0xorder']
    duplicate = dict(signal)
    duplicate['cond'] = '0xdef'
    orders = tmp_path / 'orders.jsonl'
    orders.write_text(
        '{"order_hash":"0xorder","total_shares":10.0,"total_cost":0.8,'
        '"vwap":0.08,"condition":"0xabc","side":"buy","role":"taker"}\n',
        encoding='utf-8')
    fills = tmp_path / 'fills.jsonl'
    fills.write_text(
        '{"order_hash":"0xorder","target_order":true,"fee":10000}\n',
        encoding='utf-8')
    with pytest.raises(ValueError, match='duplicate target order'):
        module.load_target_order_economics([signal, duplicate], orders, fills)


def test_build_target_signal_rows_marks_unresolved_worst_and_best():
    module = _load_module()
    signal = _signal()
    signal['target_size'] = 10.0
    economics = [{
        'target_shares': 10.0,
        'target_cost': 0.8,
        'target_fee': 0.01,
        'target_vwap': 0.08,
    }]
    features = [module.extract_signal_features(signal)]
    resolved = module.build_target_signal_rows(
        [signal], economics, {'0xabc': True}, features)
    assert resolved[0]['resolved'] is True
    assert resolved[0]['payout'] == pytest.approx(10.0)
    assert resolved[0]['net_worst'] == pytest.approx(9.19)
    assert resolved[0]['net_best'] == pytest.approx(9.19)
    assert resolved[0]['pnl'] == pytest.approx(9.19)

    unresolved = module.build_target_signal_rows(
        [signal], economics, {}, features)
    assert unresolved[0]['resolved'] is False
    assert unresolved[0]['payout'] == pytest.approx(0.0)
    assert unresolved[0]['net_worst'] == pytest.approx(-0.81)
    assert unresolved[0]['net_best'] == pytest.approx(9.19)
    assert unresolved[0]['pnl'] == pytest.approx(0.0)


def test_build_target_signal_rows_requires_aligned_inputs():
    module = _load_module()
    with pytest.raises(ValueError, match='length'):
        module.build_target_signal_rows([_signal()], [], {}, [])


def test_run_reproduces_frozen_target_and_copy_economics(tmp_path):
    if not _frozen_artifacts_available():
        pytest.skip('purged selection-shift artifacts are unavailable')
    module = _load_module()
    historical, forward = _frozen_configs()
    result = module.run(
        out_dir=tmp_path, historical=historical, forward=forward)
    assert result['status'] == 'DIAGNOSTIC_ONLY'
    assert result['production'] == 'NO-GO'
    assert result['samples']['historical']['target_net_worst'] == pytest.approx(
        715.633018, abs=1e-6)
    assert result['samples']['forward']['target_net_worst'] == pytest.approx(
        -166.90202, abs=1e-6)
    assert result['samples']['historical']['copy_net_worst'] == pytest.approx(
        305.349346299, abs=1e-6)
    assert result['samples']['forward']['copy_net_worst'] == pytest.approx(
        -39.433826564, abs=1e-6)
    assert all(result['checks'].values())
    for name in (
        'RESULT.json', 'FEATURE_SUMMARY.json', 'BINNED_OUTCOMES.json',
        'DATE_STABILITY.json', 'MATURITY_AUDIT.json',
        'TARGET_SIGNALS_WITH_FEATURES.jsonl',
        'COPY_FILLS_WITH_FEATURES.jsonl', 'SOURCE_AUDIT.json', 'README.md',
    ):
        assert (tmp_path / name).is_file()


def test_load_target_order_economics_requires_taker_source_order(tmp_path):
    module = _load_module()
    signal = _signal()
    signal['target_size'] = 10.0
    signal['source_order_hashes'] = ['0xorder']
    orders = tmp_path / 'orders.jsonl'
    orders.write_text(
        '{"order_hash":"0xorder","total_shares":10.0,"total_cost":0.8,'
        '"vwap":0.08,"condition":"0xabc","side":"buy","role":"maker"}\n',
        encoding='utf-8')
    fills = tmp_path / 'fills.jsonl'
    fills.write_text('', encoding='utf-8')
    with pytest.raises(ValueError, match='not a taker'):
        module.load_target_order_economics([signal], orders, fills)


def test_summarize_by_signal_date_keeps_target_and_copy_separate():
    module = _load_module()
    target = [
        {'signal_date': '2026-01-01', 'size': 10.0, 'net_worst': 2.0,
         'resolved': True, 'pnl': 2.0, 'cond': 'a'},
        {'signal_date': '2026-01-02', 'size': 5.0, 'net_worst': -1.0,
         'resolved': False, 'pnl': 0.0, 'cond': 'b'},
    ]
    copy = [
        {'signal_date': '2026-01-01', 'size': 4.0, 'net_worst': 1.0,
         'resolved': True, 'pnl': 1.0, 'cond': 'a'},
    ]
    result = module.summarize_by_signal_date(target, copy)
    assert result['2026-01-01']['target']['net_worst'] == pytest.approx(2.0)
    assert result['2026-01-01']['copy']['net_worst'] == pytest.approx(1.0)
    assert result['2026-01-02']['target']['net_worst'] == pytest.approx(-1.0)
    assert result['2026-01-02']['copy']['fills'] == 0


def test_summarize_by_maturity_separates_resolved_and_unresolved():
    module = _load_module()
    target = [
        {'days_to_event': 0, 'size': 10.0, 'net_worst': 2.0,
         'net_best': 2.0, 'resolved': True, 'pnl': 2.0, 'cond': 'a'},
        {'days_to_event': 1, 'size': 5.0, 'net_worst': -1.0,
         'net_best': 4.0, 'resolved': False, 'pnl': 0.0, 'cond': 'b'},
    ]
    copy = [
        {'days_to_event': 0, 'size': 4.0, 'net_worst': 1.0,
         'net_best': 1.0, 'resolved': True, 'pnl': 1.0, 'cond': 'a'},
        {'days_to_event': 1, 'size': 2.0, 'net_worst': -0.5,
         'net_best': 1.5, 'resolved': False, 'pnl': 0.0, 'cond': 'b'},
    ]
    result = module.summarize_by_maturity(target, copy)
    assert result['0']['target']['resolved_orders'] == 1
    assert result['0']['copy']['resolved_fills'] == 1
    assert result['1']['target']['resolved_orders'] == 0
    assert result['1']['target']['unresolved_orders'] == 1
    assert result['1']['copy']['unresolved_fills'] == 1


def test_cli_runs_end_to_end(tmp_path):
    if not _frozen_artifacts_available():
        pytest.skip('purged selection-shift artifacts are unavailable')
    historical, forward = _frozen_configs()
    command = [
        sys.executable, str(SCRIPT), '--out', str(tmp_path),
        '--historical-signals', str(historical['signals']),
        '--historical-outcomes', str(historical['outcomes']),
        '--historical-result', str(historical['result']),
        '--historical-audit', str(historical['audit']),
        '--forward-signals', str(forward['signals']),
        '--forward-outcomes', str(forward['outcomes']),
        '--forward-result', str(forward['result']),
        '--forward-audit', str(forward['audit']),
    ]
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    completed = subprocess.run(
        command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
    assert completed.returncode == 0, completed.stderr
    result = json.loads((tmp_path / 'RESULT.json').read_text(encoding='utf-8'))
    assert result['checks']['all_checks_pass'] is True
