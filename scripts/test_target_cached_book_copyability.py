from __future__ import annotations

from decimal import Decimal

import pytest
from eth_account import Account

import target_pending_order_observation as stage_ae
import target_cached_book_copyability as ag


TOKEN = '97534546747468156172545605218995264085414894086387584233033311291441223622940'
COND = '0x' + 'ab' * 32


def _snapshot(*, bid='.40', bid_size='5', ask='.45', ask_size='7',
              tick='.01'):
    return {
        'asset_id': TOKEN, 'condition_id': COND, 'ready': True,
        'version': 2, 'generation': 1, 'tick_size': tick,
        'best_bid': bid, 'best_bid_size': bid_size,
        'best_ask': ask, 'best_ask_size': ask_size,
        'bids': [{'price': bid, 'size': bid_size}],
        'asks': [{'price': ask, 'size': ask_size}],
        'book_timestamp_ms': 1_700_000_000_000,
        'last_update_ts_ms': 1_700_000_000_000,
        'last_received_ts': 10.0,
    }


def _event(*, side='buy', price=.45):
    return {
        'tx': '0x' + 'cc' * 32, 'order_hash': '0x' + 'aa' * 32,
        'role': 'maker', 'side': side, 'target_price': price,
        'token': TOKEN, 'cond': COND, 'leg': 'yes',
        'first_seen_ts': 100.0,
    }


def test_cached_copyability_matches_stage_ae_rule_at_boundaries():
    cases = [
        ('buy', .45, True),
        ('buy', .44, False),
        ('sell', .39, True),
        ('sell', .41, False),
    ]
    for side, target_price, expected in cases:
        snap = _snapshot()
        ours = ag.cached_execution(snap, side=side, target_price=target_price)
        stage = stage_ae.book_execution(
            snap, side=side, target_price=target_price, detected_ts=10.0)
        assert ours['copyable'] is expected
        assert ours['copyable'] == stage['copyable']


def test_cached_copyability_requires_five_share_best_level_depth():
    snap = _snapshot(ask_size='4.99')
    result = ag.cached_execution(snap, side='buy', target_price=.45)
    assert result['copyable'] is False
    assert result['depth_at_best'] == pytest.approx(4.99)
    assert result['reason'] == 'insufficient_best_level_depth'


def test_cached_copyability_fails_closed_for_unready_or_malformed_snapshot():
    assert ag.cached_execution({'ready': False}, side='buy',
                              target_price=.5)['copyable'] is False
    bad = _snapshot()
    bad['tick_size'] = 'not-a-number'
    with pytest.raises(ValueError, match='tick_size'):
        ag.cached_execution(bad, side='buy', target_price=.5)


def test_time_budget_reports_one_way_and_full_rtt_bounds():
    got = ag.compute_time_budget(
        detected_ts=100.0, local_ready_ts=100.05,
        receipt_ts=100.20, rtt_seconds=.04)
    assert got['detected_to_receipt_seconds'] == pytest.approx(.20)
    assert got['detected_to_local_ready_seconds'] == pytest.approx(.05)
    assert got['remaining_after_local_ready_seconds'] == pytest.approx(.15)
    assert got['one_way_arrival_budget_seconds'] == pytest.approx(.13)
    assert got['full_rtt_budget_seconds'] == pytest.approx(.11)
    assert got['local_ready_before_receipt'] is True
    assert got['one_way_fit'] is True
    assert got['full_rtt_fit'] is True


def test_measure_local_order_is_ephemeral_and_serializes_fok(monkeypatch):
    monkeypatch.setenv('PRIVATE_KEY', '0x' + '11' * 32)
    monkeypatch.setenv('POLYMARKET_PRIVATE_KEY', '0x' + '22' * 32)
    account = ag.load_benchmark_account()
    got = ag.measure_local_order(
        _event(), _snapshot(), account=account, size=5,
        max_slippage=.01)
    assert got['copyable'] is True
    assert got['signed'] is True
    assert got['orders_submitted'] == 0
    assert got['live_account_orders_signed'] == 0
    assert got['ephemeral_orders_signed'] == 1
    assert got['order_type'] == 'FOK'
    assert got['post_only'] is False
    assert got['payload_bytes'] > 100
    assert len(got['benchmark_order_hash']) == 66
    assert len(got['signature_sha256']) == 64
    assert '11' * 32 not in str(got)
    assert '22' * 32 not in str(got)


def test_measure_local_order_does_not_sign_noncopyable_event():
    account = Account.create()
    got = ag.measure_local_order(
        _event(price=.40), _snapshot(), account=account, size=5,
        max_slippage=.01)
    assert got['copyable'] is False
    assert got['signed'] is False
    assert got['ephemeral_orders_signed'] == 0


def _signal(*, cache_ready=True, copyable=True, reconciled=True,
            one_way_fit=True, full_fit=True):
    return {
        'cache_ready': cache_ready,
        'copyable': copyable,
        'receipt_ok': reconciled,
        'target_fill_reconciled': reconciled,
        'budget': {
            'remaining_after_local_ready_seconds': .10 if copyable else None,
            'one_way_arrival_budget_seconds': .08 if copyable else None,
            'full_rtt_budget_seconds': .06 if copyable else None,
            'one_way_fit': one_way_fit if copyable else None,
            'full_rtt_fit': full_fit if copyable else None,
        },
        'local_order': {'signed': bool(copyable), 'ephemeral_orders_signed': 1 if copyable else 0},
    }


def test_summary_keeps_cache_misses_in_denominator_and_counts_fit():
    rows = [
        _signal(cache_ready=False, copyable=False),
        _signal(cache_ready=True, copyable=True),
    ]
    validation = {'rows': [{'status': 'match'}]}
    summary = ag.summarize_signals(
        rows, stream_health={'gaps': 0, 'reconnects': 0, 'parse_errors': 0},
        validation_rows=validation['rows'], run_meta={'errors': []})
    assert summary['events'] == 2
    assert summary['cache_ready'] == 1
    assert summary['cache_coverage_rate'] == pytest.approx(.5)
    assert summary['receipt_reconciled'] == 2
    assert summary['copyable'] == 1
    assert summary['one_way_fit'] == 1
    assert summary['full_rtt_fit'] == 1
    assert summary['verdict'] == 'CACHE_PATH_FEASIBLE_DESCRIPTIVE'
    assert summary['orders_submitted'] == 0
    assert summary['live_account_orders_signed'] == 0


def test_summary_is_data_blocked_without_stable_cache_validation():
    summary = ag.summarize_signals(
        [_signal()], stream_health={}, validation_rows=[],
        run_meta={'errors': []})
    assert summary['verdict'] == 'DATA_BLOCKED'


def test_nearest_rtt_uses_latest_causal_sample_within_age_window():
    samples = [
        {'observed_ts': 80.0, 'rtt_seconds': .05},
        {'observed_ts': 99.0, 'rtt_seconds': .03},
        {'observed_ts': 101.0, 'rtt_seconds': .01},
    ]
    got = ag.nearest_rtt(samples, at_ts=100.0, max_age_seconds=30.0)
    assert got['observed_ts'] == 99.0
    assert got['rtt_seconds'] == .03
    assert ag.nearest_rtt(samples, at_ts=100.0, max_age_seconds=.5) is None

def test_latency_row_keeps_target_order_key_separate_from_benchmark_hash():
    account = Account.create()
    event = _event()
    local_order = ag.measure_local_order(
        event, _snapshot(), account=account, size=5, max_slippage=.01)
    row = ag.make_latency_row(event, local_order)
    assert row['order_hash'] == event['order_hash']
    assert row['benchmark_order_hash'] == local_order['benchmark_order_hash']
    assert row['order_hash'] != row['benchmark_order_hash']
    assert row['orders_submitted'] == 0
    assert row['live_account_orders_signed'] == 0
