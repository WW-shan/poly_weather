import pytest

import target_cached_paper_copy as tcp


def _signal(*, reconciled=True, fill=False, reason='insufficient_visible_depth'):
    return {
        'tx': '0xtx',
        'order_hash': '0xorder',
        'role': 'taker',
        'leg': 'yes',
        'side': 'buy',
        'target_price': 0.30,
        'cache_ready': True,
        'receipt_ok': reconciled,
        'target_fill_reconciled': reconciled,
        'local_order': {
            'ephemeral_orders_signed': 1,
            'orders_submitted': 0,
            'live_account_orders_signed': 0,
        },
        'paper_attempt': {
            'paper_status': 'filled' if fill else reason,
            'filled': bool(fill),
            'arrival_ts': 100.2,
            'scheduler_lag_seconds': 0.01,
            'notional': 1.5 if fill else 0.0,
            'fee': 0.0525 if fill else 0.0,
            'level_allocations': [
                {'price': 0.30, 'size': 5.0}
            ] if fill else [],
            'rtt_seconds': 0.4,
            'size': 5.0,
        },
    }


def test_prepare_probe_output_dir_refuses_to_erase_prior_evidence(tmp_path):
    marker = tmp_path / 'keep.txt'
    marker.write_text('keep', encoding='utf-8')
    with pytest.raises(FileExistsError):
        tcp._prepare_probe_output_dir(tmp_path)
    assert marker.read_text(encoding='utf-8') == 'keep'


def test_summary_keeps_unreconciled_rows_out_of_fill_denominator():
    rows = [
        _signal(reconciled=True, fill=True),
        _signal(reconciled=True, fill=False),
        _signal(reconciled=False, fill=True),
    ]
    summary = tcp.summarize_signals(
        rows,
        stream_health={'gaps': 0, 'reconnects': 0, 'parse_errors': 0},
        run_meta={'errors': []},
    )
    assert summary['events'] == 3
    assert summary['receipt_reconciled'] == 2
    assert summary['paper_attempts'] == 2
    assert summary['paper_fills'] == 1
    assert summary['paper_shares'] == pytest.approx(5.0)
    assert summary['paper_notional'] == pytest.approx(1.5)
    assert summary['paper_fees'] == pytest.approx(0.0525)
    assert summary['verdict'] == 'PAPER_FILL_PATH_OBSERVED'
    assert summary['orders_submitted'] == 0
    assert summary['live_account_orders_signed'] == 0


def test_summary_distinguishes_no_fill_path_from_data_blocked():
    no_fill = tcp.summarize_signals(
        [_signal(reconciled=True, fill=False)], stream_health={},
        run_meta={'errors': []})
    assert no_fill['verdict'] == 'PAPER_FILL_PATH_NOT_OBSERVED'
    blocked = tcp.summarize_signals(
        [_signal(reconciled=False, fill=False)], stream_health={},
        run_meta={'errors': []})
    assert blocked['verdict'] == 'DATA_BLOCKED'


def test_summary_keeps_unsupported_sell_in_denominator():
    sell = _signal(reconciled=True, fill=False, reason='unsupported_sell_inventory')
    sell['side'] = 'sell'
    summary = tcp.summarize_signals(
        [sell], stream_health={}, run_meta={'errors': []})
    assert summary['events'] == 1
    assert summary['receipt_reconciled'] == 1
    assert summary['paper_attempts'] == 0
    assert summary['paper_fills'] == 0
    assert summary['unsupported_sells'] == 1


def test_summary_counts_failure_reasons_without_filtering_rows():
    rows = [
        _signal(reason='insufficient_visible_depth'),
        _signal(reason='cache_generation_changed'),
    ]
    summary = tcp.summarize_signals(
        rows, stream_health={}, run_meta={'errors': []})
    assert summary['reason_counts'] == {
        'cache_generation_changed': 1,
        'insufficient_visible_depth': 1,
    }


def test_fixed_rule_and_read_only_boundary_are_explicit():
    assert tcp.PAPER_SIZE == 5.0
    assert tcp.MAX_SLIPPAGE == 0.01
    assert tcp.PAPER_ORDER_TYPE == 'FOK'
    assert tcp.PROTOCOL_PATH.endswith(
        'STAGE_AI_ROBUST_LIVE_PARITY_PAPER_COPY_PROTOCOL.md')


def test_local_paper_order_signs_even_when_best_depth_is_insufficient():
    from eth_account import Account

    account = Account.create()
    local = tcp.measure_local_paper_order(
        {
            'tx': '0xtx',
            'order_hash': '0xorder',
            'token': '123456789',
            'side': 'buy',
        },
        account=account,
        limit_price=0.30,
        tick=0.01,
        size=5.0,
    )
    assert local['signed'] is True
    assert local['ephemeral_orders_signed'] == 1
    assert local['orders_submitted'] == 0
    assert local['live_account_orders_signed'] == 0
    assert local['payload_bytes'] > 0
    assert local['build_sign_serialize_ms'] >= 0
    assert local['benchmark_order_hash'].startswith('0x')


def test_detection_slippage_is_precheck_not_paper_attempt():
    row = _signal(reconciled=True, fill=False,
                  reason='slippage_exceeds_limit_at_detection')
    row['paper_attempt']['paper_attempted'] = False
    summary = tcp.summarize_signals(
        [row], stream_health={}, run_meta={'errors': []})
    assert summary['paper_attempts'] == 0
    assert summary['reason_counts'] == {}
    assert summary['precheck_reason_counts'] == {
        'slippage_exceeds_limit_at_detection': 1,
    }


def test_plan_is_not_scheduled_when_local_signing_failed():
    plan = {
        'paper_status': 'planned',
        'paper_attempted': True,
        'arrival_ts': 100.2,
    }
    out = tcp.apply_local_order_result(
        plan, {'signed': False, 'reason': 'signing_error'})
    assert out['paper_status'] == 'local_order_failed'
    assert out['paper_attempted'] is False
    assert out['arrival_ts'] is None


def test_resolved_event_replaces_pre_resolution_summary_object():
    key = ('0xtx', '0xorder', 'maker')
    events = {key: {'tx': '0xtx', 'order_hash': '0xorder',
                    'role': 'maker', 'receipt_ok': False}}
    resolved = {'tx': '0xtx', 'order_hash': '0xorder', 'role': 'maker',
                'receipt_ok': True, 'target_fill_reconciled': True}
    tcp.store_resolved_event(events, resolved)
    assert events[key]['receipt_ok'] is True
    assert events[key]['target_fill_reconciled'] is True


def test_source_integrity_accepts_identical_source_and_pids():
    result = tcp.source_integrity(
        {'a.py': 'aaa'}, {'a.py': 'aaa'},
        {'recorder': 1, 'sweeper': 2}, {'recorder': 1, 'sweeper': 2})
    assert result['ok'] is True
    assert result['source_hash_stable'] is True
    assert result['collector_pids_stable'] is True


def test_source_integrity_reports_source_and_pid_drift():
    result = tcp.source_integrity(
        {'a.py': 'aaa'}, {'a.py': 'bbb'},
        {'recorder': 1}, {'recorder': 2})
    assert result['ok'] is False
    assert result['source_hash_stable'] is False
    assert result['collector_pids_stable'] is False
    assert result['source_changed_paths'] == ['a.py']


def test_local_latency_row_is_explicit_and_read_only():
    row = tcp.local_order_latency_row(
        {
            'tx': '0xtx', 'order_hash': '0xorder', 'role': 'taker',
            'token': '111', 'side': 'buy', 'target_price': 0.30,
        },
        {
            'signed': True, 'orders_submitted': 0,
            'live_account_orders_signed': 0, 'ephemeral_orders_signed': 1,
            'build_sign_serialize_ms': 1.25, 'payload_bytes': 100,
            'benchmark_order_hash': '0xhash', 'limit': 0.31, 'tick': 0.01,
        })
    assert row['tx'] == '0xtx'
    assert row['build_sign_serialize_ms'] == pytest.approx(1.25)
    assert row['orders_submitted'] == 0
    assert row['live_account_orders_signed'] == 0


def test_task_error_messages_record_gather_exceptions():
    errors = tcp.task_error_messages([
        None,
        {'ok': True},
        ValueError('boom'),
    ])
    assert errors == ['ValueError: boom']


def test_process_alive_distinguishes_live_and_missing_pid():
    import os
    assert tcp.process_alive(os.getpid()) is True
    assert tcp.process_alive(99_999_999) is False


def test_source_integrity_requires_collectors_live_at_both_ends():
    start = {'a.py': 'aaa'}
    pids = {'recorder': 1, 'sweeper': 2}
    result = tcp.source_integrity(
        start, start, pids, pids,
        start_liveness={'recorder': {'pid': 1, 'alive': True},
                        'sweeper': {'pid': 2, 'alive': True}},
        end_liveness={'recorder': {'pid': 1, 'alive': True},
                      'sweeper': {'pid': 2, 'alive': False}})
    assert result['ok'] is False
    assert result['collector_pids_stable'] is True
    assert result['collector_liveness_stable'] is False


def test_pending_ws_connect_disables_client_keepalive():
    kwargs = tcp.pending_ws_connect_kwargs(
        proxy='http://proxy', max_queue=4096)
    assert kwargs['ping_interval'] is None
    assert kwargs['ping_timeout'] is None
    assert kwargs['max_queue'] == 4096


def test_pending_frame_kind_recognizes_full_hash_and_rpc_response():
    full_tx = {'hash': '0xabc', 'from': '0x1'}
    assert tcp.pending_frame_kind(
        {'method': 'eth_subscription', 'params': {'result': full_tx}}, set()) == (
            'full_tx', full_tx)
    assert tcp.pending_frame_kind(
        {'method': 'eth_subscription', 'params': {'result': '0xhash'}}, set()) == (
            'hash', '0xhash')
    response = {'jsonrpc': '2.0', 'id': 1001, 'result': full_tx}
    assert tcp.pending_frame_kind(response, {1001}) == (
        'rpc_response', response)


def test_pending_hash_request_uses_same_jsonrpc_shape():
    assert tcp.pending_hash_request(1001, '0xabc') == {
        'jsonrpc': '2.0', 'id': 1001,
        'method': 'eth_getTransactionByHash', 'params': ['0xabc']}


def test_pending_ws_connect_accepts_custom_keepalive():
    kwargs = tcp.pending_ws_connect_kwargs(
        proxy='http://proxy', ping_interval=20, ping_timeout=20)
    assert kwargs['ping_interval'] == 20
    assert kwargs['ping_timeout'] == 20


def test_pending_ws_idle_requires_the_full_idle_window():
    assert tcp.pending_ws_idle_expired(
        last_activity_ts=100.0, now=100.05, idle_timeout=30.0) is False
    assert tcp.pending_ws_idle_expired(
        last_activity_ts=100.0, now=130.0, idle_timeout=30.0) is True


def test_pending_ws_urls_are_normalized_in_stable_order():
    assert tcp.normalize_pending_ws_urls(
        ['wss://a', 'wss://b', 'wss://a']) == ['wss://a', 'wss://b']
    assert tcp.normalize_pending_ws_urls('wss://a') == ['wss://a']


def test_hash_stats_aggregate_across_pending_providers():
    stats = tcp.aggregate_hash_stats([
        {'messages': 3, 'unique': 3, 'duplicates': 0, 'resolved': 2,
         'failed': 1, 'unresolved': 0, 'accounted': 3,
         'fully_accounted': True},
        {'messages': 2, 'unique': 2, 'duplicates': 0, 'resolved': 1,
         'failed': 0, 'unresolved': 1, 'accounted': 1,
         'fully_accounted': False},
    ])
    assert stats['messages'] == 5
    assert stats['resolved'] == 3
    assert stats['failed'] == 1
    assert stats['unresolved'] == 1
    assert stats['fully_accounted'] is False


def test_pending_hash_and_full_tx_are_usable_before_subscription_ack():
    assert tcp.should_process_pending_kind('hash', None) is True
    assert tcp.should_process_pending_kind('full_tx', None) is True
    assert tcp.should_process_pending_kind('rpc_response', None) is True
    assert tcp.should_process_pending_kind('rpc_response', 'sub-1') is True


def test_run_probe_async_stops_stream_on_cancellation(monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self):
            self.stopped = 0

        async def stop(self):
            self.stopped += 1

    stream = FakeStream()

    async def fake_impl(**kwargs):
        tcp._register_probe_stream(stream)
        await asyncio.Event().wait()

    monkeypatch.setattr(tcp, '_run_probe_async_impl', fake_impl)
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(asyncio.wait_for(tcp.run_probe_async(), timeout=0.05))
    assert stream.stopped == 1


def test_run_probe_async_stops_stream_on_exception(monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self):
            self.stopped = 0

        async def stop(self):
            self.stopped += 1

    stream = FakeStream()

    async def fake_impl(**kwargs):
        tcp._register_probe_stream(stream)
        raise RuntimeError('boom')

    monkeypatch.setattr(tcp, '_run_probe_async_impl', fake_impl)
    with pytest.raises(RuntimeError, match='boom'):
        asyncio.run(tcp.run_probe_async())
    assert stream.stopped == 1


def test_run_probe_async_does_not_double_stop_a_clean_stream(monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self):
            self.stopped = 0

        async def stop(self):
            self.stopped += 1

    stream = FakeStream()

    async def fake_impl(**kwargs):
        tcp._register_probe_stream(stream)
        await stream.stop()
        tcp._unregister_probe_stream(stream)
        return {'ok': True}

    monkeypatch.setattr(tcp, '_run_probe_async_impl', fake_impl)
    assert asyncio.run(tcp.run_probe_async()) == {'ok': True}
    assert stream.stopped == 1
