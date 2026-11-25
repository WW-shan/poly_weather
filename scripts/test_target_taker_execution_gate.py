import pytest

import target_taker_execution_gate as gate


def _snapshot(asks):
    return {
        'session_id': 'session-a',
        'ready': True,
        'synthetic': False,
        'error_reason': None,
        'book_hash': 'book-a',
        'book_timestamp_ms': 100_000,
        'last_applied_received_ts': 100,
        'last_applied_server_ts_ms': 100_000,
        'tick_size': '0.01',
        'asks': asks,
        'fee_schedule': {
            'feesEnabled': True,
            'rate': 0.01,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        },
    }


def test_simulate_requests_shares_depth_per_exact_book_snapshot():
    snapshot = _snapshot([{'price': '0.10', 'size': '8'}])
    requests = [
        {'request_id': 'r1', 'snapshot': snapshot, 'target_price': 0.10,
         'target_shares': 5, 'max_slippage': 0.01},
        {'request_id': 'r2', 'snapshot': snapshot, 'target_price': 0.10,
         'target_shares': 5, 'max_slippage': 0.01},
    ]

    results = gate.simulate_requests(requests)

    assert results[0]['filled'] is True
    assert results[0]['filled_shares'] == pytest.approx(5)
    assert results[1]['filled'] is False
    assert results[1]['rejection_reason'] == 'insufficient_visible_depth'
    assert results[1]['visible_shares'] == pytest.approx(3)


def test_causal_snapshot_rejects_future_server_timestamp():
    snapshot = _snapshot([{'price': '0.10', 'size': '8'}])
    snapshot['last_applied_server_ts_ms'] = 101_000

    ok, reason = gate.causal_snapshot_ok(snapshot, 100.5, 'session-a')

    assert ok is False
    assert reason == 'future_server_clock'


def test_build_requests_applies_delay_without_mutating_signal():
    signals = [{
        'order_hash': '0x1', 'condition': 'c', 'token': 't',
        'signal_ts': 100, 'target_vwap': 0.2, 'target_shares': 5,
    }]

    requests = gate.build_requests(signals, [5, 30])

    assert [row['decision_ts'] for row in requests] == [105, 130]
    assert [row['request_id'] for row in requests] == ['0x1:5', '0x1:30']
    assert signals[0]['signal_ts'] == 100
