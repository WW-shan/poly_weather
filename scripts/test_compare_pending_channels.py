#!/usr/bin/env python3
"""Tests for the Stage AF same-denominator channel comparison."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/compare_pending_channels.py'
sys.path.insert(0, str(ROOT / 'scripts'))

import target_order_lifecycle_audit as life

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'compare_pending_channels_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fill(tx, order_hash, role, block):
    return {
        'tx': tx, 'order_hash': order_hash, 'order_role': role,
        'block_number': block, 'log_index': 1, 'target_order': True,
    }


def _event(tx, order_hash, role, first_seen, *, pre=False, post=False,
           pre_verified=True):
    return {
        'tx': tx, 'order_hash': order_hash, 'role': role,
        'first_seen_ts': first_seen,
        'pre_book_before_receipt': pre_verified,
        'copyable_pre': pre, 'copyable_post': post,
        'target_fill_reconciled': True,
    }


def _result(start, end, mined, events):
    return {
        'summary': {'start_block': start, 'end_block': end},
        'mined': mined, 'events': events,
    }


def test_common_denominator_aligns_blocks_coverage_timing_and_pre_copyable():
    module = _load_module()
    a = ('0x' + 'aa' * 32, '0x' + 'a1' * 32, 'maker')
    b = ('0x' + 'bb' * 32, '0x' + 'b1' * 32, 'taker')
    c = ('0x' + 'cc' * 32, '0x' + 'c1' * 32, 'maker')
    onchain = [
        _fill(a[0], a[1], a[2], 102),
        _fill(b[0], b[1], b[2], 103),
        _fill(c[0], c[1], c[2], 104),
    ]
    http_mined = [_fill('0xoutside', '0x' + '00' * 32, 'maker', 101), *onchain]
    ws_mined = [*onchain, _fill('0xlate', '0x' + '99' * 32, 'maker', 105)]
    http_events = [
        _event(a[0], a[1], a[2], 110.0, pre=False),
        _event(b[0], b[1], b[2], 120.0, pre=False),
    ]
    ws_events = [
        _event(a[0], a[1], a[2], 108.0, pre=True),
        _event(c[0], c[1], c[2], 121.0, pre=True),
    ]

    out = module.common_denominator(
        _result(100, 105, http_mined, http_events),
        _result(101, 104, ws_mined, ws_events),
        onchain_mined=onchain,
    )

    assert out['ok'] is True
    assert out['start_block'] == 102
    assert out['end_block'] == 104
    assert out['mined_target_orders'] == 3
    assert out['role_counts'] == {'maker': 2, 'taker': 1}
    assert out['http_coverage']['observed'] == 2
    assert out['http_coverage']['missed'] == 1
    assert out['http_coverage']['rate'] == pytest.approx(2 / 3)
    assert out['http_coverage']['by_role'] == {
        'maker': {'mined': 2, 'observed': 1, 'missed': 1},
        'taker': {'mined': 1, 'observed': 1, 'missed': 0},
    }
    assert out['ws_coverage']['observed'] == 2
    assert out['ws_coverage']['missed'] == 1
    assert out['ws_coverage']['rate'] == pytest.approx(2 / 3)
    assert out['both'] == [a[0] + ':' + a[1] + ':' + a[2]]
    assert out['http_only'] == [b[0] + ':' + b[1] + ':' + b[2]]
    assert out['ws_only'] == [c[0] + ':' + c[1] + ':' + c[2]]
    assert out['missed'] == []
    assert out['first_seen_http_minus_ws_seconds'] == pytest.approx(2.0)
    assert out['http_pre_copyable'] == 0
    assert out['ws_pre_copyable'] == 2
    assert out['ws_pre_only_advantage'] == 1


def test_common_denominator_fails_on_channel_mismatch():
    module = _load_module()
    a = ('0x' + 'aa' * 32, '0x' + 'a1' * 32, 'maker')
    b = ('0x' + 'bb' * 32, '0x' + 'b1' * 32, 'taker')
    onchain = [_fill(a[0], a[1], a[2], 102), _fill(b[0], b[1], b[2], 103)]
    http = _result(100, 104, onchain, [])
    ws = _result(100, 104, onchain[:1], [])

    out = module.common_denominator(http, ws, onchain_mined=onchain)

    assert out['ok'] is False
    assert out['reason'] == 'DATA_BLOCKED_DENOMINATOR_MISMATCH'
    assert len(out['missing_in_ws']) == 1


def _fill_log(*, tx_hash, order_hash, role, block='0x65'):
    address_topic = lambda address: '0x' + '0' * 24 + address[2:]
    data = ''.join([
        f'{0:064x}', f'{12345:064x}', f'{5000000:064x}',
        f'{5000000:064x}', f'{0:064x}',
    ])
    maker = TARGET if role == 'maker' else '0x' + '22' * 20
    taker = '0x' + '22' * 20 if role == 'maker' else TARGET
    return {
        'address': EXCHANGE,
        'topics': [life.ORDER_FILLED_TOPIC, order_hash,
                   address_topic(maker), address_topic(taker)],
        'data': '0x' + data, 'blockNumber': block, 'logIndex': '0x1',
        'transactionHash': tx_hash,
    }


def _write_result(path, *, event=None, transport='http_pending_block'):
    path.mkdir()
    order_hash = '0x' + 'a1' * 32
    tx = '0x' + 'aa' * 32
    mined = [_fill(tx, order_hash, 'maker', 101)]
    summary = {
        'kind': 'target_pending_order_observation_v1',
        'transport': transport,
        'start_block': 100, 'end_block': 101,
    }
    (path / 'SUMMARY.json').write_text(json.dumps(summary) + '\n')
    (path / 'signals.jsonl').write_text(
        '' if event is None else json.dumps(event) + '\n')
    (path / 'mined_target_fills.jsonl').write_text(
        json.dumps(mined[0]) + '\n')
    (path / 'AUDIT.json').write_text('{"ok": true}\n')


def test_compare_results_recomputes_onchain_and_writes_report(tmp_path):
    module = _load_module()
    order_hash = '0x' + 'a1' * 32
    tx = '0x' + 'aa' * 32
    http_dir = tmp_path / 'http'
    ws_dir = tmp_path / 'ws'
    _write_result(http_dir)
    _write_result(
        ws_dir, event=_event(
            tx, order_hash, 'maker', 101.0, pre=True, post=True),
        transport='websocket_full_tx')

    def rpc(method, params, **_kwargs):
        assert method == 'eth_getLogs'
        return [_fill_log(tx_hash=tx, order_hash=order_hash, role='maker')]

    output = tmp_path / 'comparison.json'
    doc = module.compare_results(
        http_dir, ws_dir, output=output, rpc_call_fn=rpc)

    assert doc['ok'] is True
    assert doc['onchain_reverified'] is True
    assert doc['mined_target_orders'] == 1
    assert doc['http_coverage']['observed'] == 0
    assert doc['ws_coverage']['observed'] == 1
    assert doc['verdict'] == 'DATA_BLOCKED_SAMPLE'
    assert output.is_file()
    assert (tmp_path / 'onchain_denominator.jsonl').is_file()


def test_compare_results_rejects_non_websocket_experiment(tmp_path):
    module = _load_module()
    http_dir = tmp_path / 'http'
    ws_dir = tmp_path / 'not_ws'
    _write_result(http_dir)
    _write_result(ws_dir, transport='http_pending_block')

    def rpc(method, params, **_kwargs):
        assert method == 'eth_getLogs'
        return []

    doc = module.compare_results(
        http_dir, ws_dir, rpc_call_fn=rpc)

    assert doc['ok'] is False
    assert doc['reason'] == 'DATA_BLOCKED_TRANSPORT_MISMATCH'
