#!/usr/bin/env python3
"""Tests for Stage AF WebSocket pending transaction normalization."""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest
from eth_abi import encode

import target_order_lifecycle_audit as life

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_ws_pending_order_observation.py'
sys.path.insert(0, str(ROOT / 'scripts'))

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SIGNER = '0x11d7f472d31556106089a140a1929f3ab0d526db'
TAKER = '0x194320cfd8a2f19a6591c1e401ed27d370494440'
OTHER = '0x' + '22' * 20
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
COND = '0x' + 'ab' * 32
TOKEN = '97534546747468156172545605218995264085414894086387584233033311291441223622940'
OTHER_TOKEN = '68730047753570266343189751008083813346873631822998248036742012471849666355096'
ZERO32 = b'\x00' * 32
ORDER_TYPE = ('(uint256,address,address,uint256,uint256,uint256,uint8,uint8,'
              'uint256,bytes32,bytes32,bytes)')
MATCH_TYPES = [
    'bytes32', ORDER_TYPE, ORDER_TYPE + '[]',
    'uint256', 'uint256[]', 'uint256', 'uint256[]',
]


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'target_ws_pending_order_observation_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _order(*, salt, maker, signer, token, maker_amount, taker_amount,
           side=0, signature_type=1, timestamp=1_792_972_692_030):
    return (salt, maker, signer, int(token), maker_amount, taker_amount, side,
            signature_type, timestamp, ZERO32, ZERO32, b'\x01\x02\x03')


def _calldata(*, target_role='maker'):
    other_taker = _order(
        salt=11, maker=TAKER, signer=TAKER, token=OTHER_TOKEN,
        maker_amount=2_310_000, taker_amount=11_000_000,
        signature_type=3)
    target_maker = _order(
        salt=22, maker=TARGET, signer=SIGNER, token=TOKEN,
        maker_amount=4_000_000, taker_amount=5_000_000)
    other_maker = _order(
        salt=33, maker=OTHER, signer=OTHER, token=TOKEN,
        maker_amount=19_994_900, taker_amount=25_310_000)
    if target_role == 'taker':
        taker = _order(
            salt=44, maker=TARGET, signer=SIGNER, token=TOKEN,
            maker_amount=4_000_000, taker_amount=5_000_000)
        makers = [other_maker]
    else:
        taker = other_taker
        makers = [target_maker, other_maker]
    payload = encode(MATCH_TYPES, [
        bytes.fromhex(COND[2:]), taker, makers, 0,
        [4_000_000 for _ in makers], 0, [0 for _ in makers],
    ])
    return '0x3c2b4399' + payload.hex()


def _tx(*, to=EXCHANGE, calldata=None):
    return {
        'hash': '0x' + 'cc' * 32,
        'from': '0x' + '44' * 20,
        'to': to,
        'input': _calldata() if calldata is None else calldata,
        'blockNumber': None,
        'transactionIndex': None,
    }


def test_ws_subscribe_request_requests_full_pending_transactions():
    module = _load_module()
    assert module.ws_subscribe_request(7) == {
        'jsonrpc': '2.0', 'id': 7, 'method': 'eth_subscribe',
        'params': ['newPendingTransactions', True],
    }


def test_ws_subscription_result_accepts_id_and_rejects_error():
    module = _load_module()
    assert module.validate_ws_subscription_result(
        {'jsonrpc': '2.0', 'id': 1, 'result': '0xsub'}) == '0xsub'
    with pytest.raises(RuntimeError, match='subscription'):
        module.validate_ws_subscription_result({
            'jsonrpc': '2.0', 'id': 1,
            'error': {'code': -32601, 'message': 'method not found'},
        })
    with pytest.raises(ValueError, match='subscription id'):
        module.validate_ws_subscription_result({'jsonrpc': '2.0', 'id': 1})


def test_extract_ws_target_events_decodes_target_maker_and_sets_first_seen():
    module = _load_module()
    events = module.extract_ws_target_events(
        _tx(), token_map={TOKEN: (COND, 'yes')}, observed_ts=1_700_000_010.25)
    assert len(events) == 1
    event = events[0]
    assert event['role'] == 'maker'
    assert event['maker'] == TARGET
    assert event['signer'] == SIGNER
    assert event['token'] == TOKEN
    assert event['condition'] == COND
    assert event['leg'] == 'yes'
    assert event['first_seen_ts'] == pytest.approx(1_700_000_010.25)
    assert event['detected_via'] == 'websocket_full_tx'
    assert event['pending_block_number'] is None


def test_extract_ws_target_events_decodes_target_taker():
    module = _load_module()
    event = module.extract_ws_target_events(
        _tx(calldata=_calldata(target_role='taker')),
        token_map={TOKEN: (COND, 'yes')}, observed_ts=1_700_000_011.0)[0]
    assert event['role'] == 'taker'
    assert event['maker'] == TARGET
    assert event['token'] == TOKEN


def test_extract_ws_target_events_rejects_hash_only_message():
    module = _load_module()
    with pytest.raises(ValueError, match='full transaction object'):
        module.extract_ws_target_events(
            '0x' + 'aa' * 32, token_map={}, observed_ts=1_700_000_000.0)


def test_extract_ws_target_events_ignores_wrong_exchange_and_selector():
    module = _load_module()
    assert module.extract_ws_target_events(
        _tx(to='0x' + '11' * 20), token_map={}, observed_ts=1.0) == []
    assert module.extract_ws_target_events(
        _tx(calldata='0xdeadbeef' + '00' * 32), token_map={},
        observed_ts=1.0) == []


class _FakeWebSocket:
    def __init__(self, messages, *, delays):
        self.messages = list(messages)
        self.delays = list(delays)
        self.sent = []
        self.received_times = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def recv(self):
        index = len(self.received_times)
        await asyncio.sleep(self.delays[index])
        payload = self.messages[index]
        self.received_times.append(time.time())
        return json.dumps(payload)


def _fill_log(*, tx_hash, order_hash):
    def address_topic(address):
        return '0x' + '0' * 24 + address[2:]
    data = ''.join([
        f'{0:064x}', f'{int(TOKEN):064x}', f'{2_500_000:064x}',
        f'{5_000_000:064x}', f'{0:064x}',
    ])
    return {
        'address': EXCHANGE,
        'topics': [life.ORDER_FILLED_TOPIC, order_hash,
                   address_topic(TARGET), address_topic(TAKER)],
        'data': '0x' + data,
        'blockNumber': '0x65',
        'logIndex': '0x7',
        'transactionHash': tx_hash,
    }


def _audit_module():
    path = ROOT / 'scripts/audit_target_pending_order_observation.py'
    spec = importlib.util.spec_from_file_location(
        'audit_target_pending_order_observation_ws_test', path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ws_probe_writes_stage_ae_compatible_auditable_artifacts(tmp_path):
    module = _load_module()
    raw_tx = _tx()
    decoded_event = module.extract_ws_target_events(
        raw_tx, token_map={TOKEN: (COND, 'yes')}, observed_ts=1.0)[0]
    order_hash = decoded_event['order_hash']
    tx_hash = raw_tx['hash']
    subscription = {'jsonrpc': '2.0', 'id': 1, 'result': '0xsub'}
    first_tx = {'jsonrpc': '2.0', 'method': 'eth_subscription',
                'params': {'result': raw_tx, 'subscription': '0xsub'}}
    duplicate_tx = {'jsonrpc': '2.0', 'method': 'eth_subscription',
                    'params': {'result': raw_tx, 'subscription': '0xsub'}}
    fake_ws = _FakeWebSocket(
        [subscription, first_tx, duplicate_tx],
        delays=[0.0, 0.01, 0.08],
    )
    receipt_calls = {'count': 0}
    block_number_times = []

    def rpc(method, params, **_kwargs):
        if method == 'eth_blockNumber':
            block_number_times.append(time.time())
            return '0x64' if receipt_calls['count'] == 0 else '0x65'
        if method == 'eth_getTransactionReceipt':
            receipt_calls['count'] += 1
            if receipt_calls['count'] < 3:
                return None
            time.sleep(.02)
            return {
                'status': '0x1', 'blockNumber': '0x65',
                'transactionIndex': '0x1',
                'logs': [_fill_log(tx_hash=tx_hash, order_hash=order_hash)],
            }
        if method == 'eth_getBlockByNumber':
            return {
                'number': '0x65', 'timestamp': hex(1_700_000_012),
                'hash': '0x' + '77' * 32,
            }
        if method == 'eth_getLogs':
            return [_fill_log(tx_hash=tx_hash, order_hash=order_hash)]
        raise AssertionError((method, params))

    book_calls = {'count': 0}

    def fetch_book(_token):
        book_calls['count'] += 1
        ask = '0.80' if book_calls['count'] == 1 else '0.82'
        return {
            'timestamp': str(int(time.time() * 1000)), 'tick_size': '.01',
            'asks': [{'price': ask, 'size': '5'}],
            'bids': [{'price': '0.48', 'size': '5'}],
        }

    out = tmp_path / 'stage_af'
    summary = module.run_probe(
        minutes=.05, output_dir=out, max_events=10,
        websocket_connect_fn=lambda **_kwargs: fake_ws,
        rpc_call_fn=rpc, fetch_book_fn=fetch_book,
        load_token_index_fn=lambda _path: {TOKEN: (COND, 'yes')},
        max_ws_messages=3, receipt_poll_interval=.02,
        receipt_timeout=2.0,
    )

    assert fake_ws.sent == [module.ws_subscribe_request()]
    assert summary['events'] == 1
    assert summary['pending_transactions_seen'] == 1
    assert summary['match_orders_transactions_seen'] == 1
    assert summary['mined_target_orders'] == 1
    assert summary['pending_observed_target_orders'] == 1
    assert summary['pending_coverage_rate'] == 1.0
    assert summary['transport'] == 'websocket_full_tx'
    assert block_number_times[0] > fake_ws.received_times[0]
    assert any('WebSocket' in text for text in summary['limitations'])
    source = json.loads((out / 'SOURCE_AUDIT.json').read_text())
    assert source['probe_script_sha256'] == hashlib.sha256(
        SCRIPT.read_bytes()).hexdigest()
    detected = [json.loads(line) for line in
                (out / 'detected.jsonl').read_text().splitlines()]
    raw_rows = [json.loads(line) for line in
                (out / 'raw_transactions.jsonl').read_text().splitlines()]
    signals = [json.loads(line) for line in
               (out / 'signals.jsonl').read_text().splitlines()]
    assert len(detected) == 1
    assert len(raw_rows) == 1
    assert len(signals) == 1
    ws_matches = [json.loads(line) for line in
                  (out / 'ws_match_orders.jsonl').read_text().splitlines()]
    assert len(ws_matches) == 1
    assert ws_matches[0]['tx_hash'] == tx_hash
    assert ws_matches[0]['tx']['input'].startswith('0x3c2b4399')
    assert ws_matches[0]['received_ts'] == pytest.approx(
        fake_ws.received_times[1], abs=.01)
    assert signals[0]['receipt_found'] is True
    assert signals[0]['target_fill_reconciled'] is True
    assert signals[0]['pre_book_available'] is True
    assert signals[0]['post_book_available'] is True
    assert signals[0]['copyable_pre'] is True
    assert signals[0]['copyable_post'] is False
    assert signals[0]['first_seen_ts'] == pytest.approx(
        fake_ws.received_times[1], abs=.01)
    assert signals[0]['first_seen_ts'] < fake_ws.received_times[2]
    assert book_calls['count'] == 2
    audit = _audit_module()
    doc = audit.audit(out, output=out / 'AUDIT.json')
    assert doc['ok'] is True
    assert not [key for key, value in doc['checks'].items() if not value]


def test_ws_probe_fails_closed_on_hash_only_subscription(tmp_path):
    module = _load_module()
    fake_ws = _FakeWebSocket(
        [
            {'jsonrpc': '2.0', 'id': 1, 'result': '0xsub'},
            {'jsonrpc': '2.0', 'method': 'eth_subscription',
             'params': {'result': '0x' + 'aa' * 32,
                        'subscription': '0xsub'}},
        ],
        delays=[0.0, 0.0],
    )

    def rpc(method, params, **_kwargs):
        if method == 'eth_blockNumber':
            return '0x64'
        if method == 'eth_getLogs':
            return []
        raise AssertionError((method, params))

    summary = module.run_probe(
        minutes=.05, output_dir=tmp_path / 'hash_only', max_events=10,
        websocket_connect_fn=lambda **_kwargs: fake_ws,
        rpc_call_fn=rpc,
        fetch_book_fn=lambda _token: (_ for _ in ()).throw(
            AssertionError('book must not be fetched')),
        load_token_index_fn=lambda _path: {},
        max_ws_messages=2, receipt_poll_interval=.01,
        receipt_timeout=.1,
    )

    assert summary['pending_available'] is False
    assert summary['events'] == 0
    assert any('full transaction object' in error for error in summary['errors'])


def test_ws_receipt_is_timestamped_before_a_slow_prebook_finishes(tmp_path):
    module = _load_module()
    raw_tx = _tx()
    decoded_event = module.extract_ws_target_events(
        raw_tx, token_map={TOKEN: (COND, 'yes')}, observed_ts=1.0)[0]
    order_hash = decoded_event['order_hash']
    tx_hash = raw_tx['hash']
    fake_ws = _FakeWebSocket(
        [
            {'jsonrpc': '2.0', 'id': 1, 'result': '0xsub'},
            {'jsonrpc': '2.0', 'method': 'eth_subscription',
             'params': {'result': raw_tx, 'subscription': '0xsub'}},
        ],
        delays=[0.0, 0.0],
    )

    def rpc(method, params, **_kwargs):
        if method == 'eth_blockNumber':
            return '0x64' if params == [] and not hasattr(rpc, 'ended') else '0x65'
        if method == 'eth_getTransactionReceipt':
            rpc.ended = True
            return {
                'status': '0x1', 'blockNumber': '0x65',
                'transactionIndex': '0x1',
                'logs': [_fill_log(tx_hash=tx_hash, order_hash=order_hash)],
            }
        if method == 'eth_getBlockByNumber':
            return {'number': '0x65', 'timestamp': hex(1_700_000_012)}
        if method == 'eth_getLogs':
            return [_fill_log(tx_hash=tx_hash, order_hash=order_hash)]
        raise AssertionError((method, params))

    book_calls = {'count': 0}

    def fetch_book(_token):
        book_calls['count'] += 1
        if book_calls['count'] == 1:
            time.sleep(.15)
        return {
            'timestamp': str(int(time.time() * 1000)), 'tick_size': '.01',
            'asks': [{'price': '0.80', 'size': '5'}],
            'bids': [{'price': '0.48', 'size': '5'}],
        }

    out = tmp_path / 'slow_prebook'
    module.run_probe(
        minutes=.05, output_dir=out, max_events=10,
        websocket_connect_fn=lambda **_kwargs: fake_ws,
        rpc_call_fn=rpc, fetch_book_fn=fetch_book,
        load_token_index_fn=lambda _path: {TOKEN: (COND, 'yes')},
        max_ws_messages=2, receipt_poll_interval=.01,
        receipt_timeout=2.0,
    )
    signal = json.loads((out / 'signals.jsonl').read_text().strip())
    assert signal['receipt_found'] is True
    assert signal['pre_book_before_receipt'] is False
    assert signal['paired_transition'] == 'pre_book_after_inclusion'
    assert signal['receipt_observed_ts'] < signal['pre_book_fetched_ts']
