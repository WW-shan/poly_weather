#!/usr/bin/env python3
"""Tests for the independent Stage AE pending-order audit."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUDIT_SCRIPT = ROOT / 'scripts/audit_target_pending_order_observation.py'
sys.path.insert(0, str(ROOT / 'scripts'))
import ctf_match_calldata as ctf_module
import target_order_lifecycle_audit as life
import target_pending_order_observation as probe

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SIGNER = '0x11d7f472d31556106089a140a1929f3ab0d526db'
OTHER = '0x' + '22' * 20
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
COND = '0x' + '33' * 32
TOKEN = '12345'
ORDER_HASH = '0x' + 'aa' * 32
TX_HASH = '0x' + 'cc' * 32


@pytest.fixture(autouse=True)
def stub_match_orders_decoder(monkeypatch):
    decoder = lambda _input: _decoded()
    monkeypatch.setattr(probe, 'decode_match_orders_calldata', decoder)
    monkeypatch.setattr(ctf_module, 'decode_match_orders_calldata', decoder)


def _load_audit():
    if not AUDIT_SCRIPT.exists():
        raise FileNotFoundError(AUDIT_SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'audit_target_pending_order_observation_test', AUDIT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _order():
    return {
        'salt': 1, 'maker': TARGET, 'signer': SIGNER, 'token_id': TOKEN,
        'maker_amount': 1_600_000, 'taker_amount': 5_000_000,
        'side': 0, 'signature_type': 1, 'timestamp': 1_700_000_000_000,
        'metadata': '0x' + '00' * 32, 'builder': '0x' + '00' * 32,
        'signature': '0x01', 'order_hash': ORDER_HASH,
    }


def _decoded():
    return {
        'condition_id': COND,
        'taker_order': {
            **_order(), 'maker': OTHER, 'signer': OTHER,
            'order_hash': '0x' + 'bb' * 32,
        },
        'maker_orders': [_order()],
        'taker_fill_amount': 1_600_000,
        'maker_fill_amounts': [1_600_000],
        'maker_fee_amounts': [0],
        'taker_fee_amount': 0,
    }


def _tx():
    return {
        'hash': TX_HASH, 'from': '0x' + '44' * 20, 'to': EXCHANGE,
        'input': '0x3c2b4399aa', 'blockNumber': '0x65',
        'transactionIndex': '0x1',
    }


def _book(price='.30'):
    return {
        'timestamp': '1700000000500', 'tick_size': '.01',
        'asks': [{'price': price, 'size': '5'}],
        'bids': [{'price': price, 'size': '5'}],
    }


def _fill_log():
    topic_address = lambda address: '0x' + '0' * 24 + address[2:]
    data = ''.join([
        f'{0:064x}', f'{int(TOKEN):064x}', f'{5000000:064x}',
        f'{5000000:064x}', f'{0:064x}',
    ])
    return {
        'address': EXCHANGE,
        'topics': [life.ORDER_FILLED_TOPIC, ORDER_HASH,
                   topic_address(TARGET), topic_address(OTHER)],
        'data': '0x' + data, 'blockNumber': '0x65', 'logIndex': '0x7',
        'transactionHash': TX_HASH,
    }


def _fixture(tmp_path):
    block = {
        'number': '0x65', 'timestamp': hex(1_700_000_012),
        'transactions': [_tx()],
    }
    receipt = {
        'status': '0x1', 'blockNumber': '0x65', 'transactionIndex': '0x1',
        'logs': [_fill_log()],
    }
    mined = {'number': '0x65', 'timestamp': hex(1_700_000_012)}
    clock_values = iter([1_700_000_010 + .25 * index for index in range(100)])

    def rpc(method, params, **_kwargs):
        if method == 'eth_blockNumber':
            return '0x64' if not getattr(rpc, 'ended', False) else '0x65'
        if method == 'eth_getBlockByNumber' and params[0] == 'pending':
            rpc.ended = True
            return block
        if method == 'eth_getTransactionReceipt':
            return receipt
        if method == 'eth_getBlockByNumber':
            return mined
        if method == 'eth_getLogs':
            return [_fill_log()]
        raise AssertionError((method, params))

    def fetch_book(_token):
        return _book()

    out = tmp_path / 'stage_ae'
    probe.run_probe(
        minutes=60, interval=0, output_dir=out, max_events=100,
        rpc_call_fn=rpc, fetch_book_fn=fetch_book,
        load_token_index_fn=lambda _path: {TOKEN: (COND, 'yes')},
        sleep_fn=lambda _seconds: None, clock_fn=lambda: next(clock_values),
        max_polls=1, min_polls=1, final_resolve=False,
        completeness_scan=True)
    return out


def _load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_audit_clean_stage_ae_fixture_passes(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    doc = audit.audit(out)
    assert doc['ok'] is True
    assert doc['kind'] == 'audit_target_pending_order_observation_v1'
    assert not [key for key, value in doc['checks'].items() if not value]


def test_audit_rejects_corrupted_target_price(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    path = out / 'signals.jsonl'
    rows = _load_jsonl(path)
    rows[0]['target_price'] += .05
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert any('target_price' in key and not value
               for key, value in doc['checks'].items())


def test_audit_rejects_missing_target_fill_in_receipt(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    path = out / 'receipts.jsonl'
    rows = _load_jsonl(path)
    rows[0]['receipt']['logs'] = []
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert any('target_fill' in key and not value
               for key, value in doc['checks'].items())


def test_audit_rejects_prebook_fetched_after_receipt(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    path = out / 'signals.jsonl'
    rows = _load_jsonl(path)
    rows[0]['pre_book_fetched_ts'] = rows[0]['post_book_detected_ts'] + 1
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert any('pre_book' in key and not value
               for key, value in doc['checks'].items())


def test_audit_rejects_duplicate_signal_keys(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    path = out / 'signals.jsonl'
    rows = _load_jsonl(path)
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows + rows))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert doc['checks']['event_keys_unique'] is False


def test_audit_rejects_token_mapping_mismatch(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    path = out / 'signals.jsonl'
    rows = _load_jsonl(path)
    rows[0]['leg'] = 'no' if rows[0]['leg'] != 'no' else 'yes'
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert any('token_mapping' in key and not value
               for key, value in doc['checks'].items())


def test_audit_rejects_signer_mismatch(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    path = out / 'signals.jsonl'
    rows = _load_jsonl(path)
    rows[0]['signer'] = OTHER
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert any('signer' in key and not value
               for key, value in doc['checks'].items())


def test_audit_rejects_corrupted_resolved_leg_enrichment(tmp_path):
    audit = _load_audit()
    out = _fixture(tmp_path)
    signals = _load_jsonl(out / 'signals.jsonl')
    enriched = []
    for row in signals:
        item = dict(row)
        item['resolved_leg'] = 'no' if row.get('leg') == 'yes' else 'yes'
        item['leg_source'] = 'asset_index'
        enriched.append(item)
    (out / 'signals_with_resolved_legs.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in enriched))
    doc = audit.audit(out)
    assert doc['ok'] is False
    assert any('enrichment' in key and not value
               for key, value in doc['checks'].items())
