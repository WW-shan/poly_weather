#!/usr/bin/env python3
"""Tests for the target-behavior authoritative denominator audit."""
from __future__ import annotations

import os
import json
import sys

from eth_abi import encode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_behavior_denominator as audit


TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SIGNER = '0x11d7f472d31556106089a140a1929f3ab0d526db'
TAKER = '0x194320cfd8a2f19a6591c1e401ed27d370494440'
OTHER_MAKER = '0x85a0211d561c5de170624d537185c64eaedaf9fc'
COND = '0x' + 'ab' * 32
OTHER_COND = '0x' + 'cd' * 32
TOKEN = '97534546747468156172545605218995264085414894086387584233033311291441223622940'
OTHER_TOKEN = '68730047753570266343189751008083813346873631822998248036742012471849666355096'
ZERO32 = b'\x00' * 32
ORDER_TYPE = ('(uint256,address,address,uint256,uint256,uint256,uint8,uint8,'
              'uint256,bytes32,bytes32,bytes)')
MATCH_TYPES = [
    'bytes32', ORDER_TYPE, ORDER_TYPE + '[]',
    'uint256', 'uint256[]', 'uint256', 'uint256[]',
]


def _order_tuple(*, salt, maker, signer, token, maker_amount, taker_amount,
                 side=0, signature_type=1, timestamp=1_995_000):
    return (salt, maker, signer, int(token), maker_amount, taker_amount, side,
            signature_type, timestamp, ZERO32, ZERO32, b'\x01\x02\x03')


def _calldata(*, condition=COND, taker_order=None, maker_orders=None,
              taker_fill=0, maker_fills=None, taker_fee=0, maker_fees=None):
    taker_order = taker_order or _order_tuple(
        salt=11, maker=TAKER, signer=TAKER, token=OTHER_TOKEN,
        maker_amount=2_000_000, taker_amount=10_000_000,
        signature_type=3, timestamp=1_995_000)
    maker_orders = maker_orders or [
        _order_tuple(
            salt=22, maker=TARGET, signer=SIGNER, token=TOKEN,
            maker_amount=10_000_000, taker_amount=20_000_000),
        _order_tuple(
            salt=33, maker=OTHER_MAKER, signer=OTHER_MAKER, token=OTHER_TOKEN,
            maker_amount=5_000_000, taker_amount=10_000_000),
    ]
    maker_fills = [4_000_000, 7_000_000] if maker_fills is None else maker_fills
    maker_fees = [0, 0] if maker_fees is None else maker_fees
    payload = encode(MATCH_TYPES, [
        bytes.fromhex(condition[2:]), taker_order, maker_orders,
        taker_fill, maker_fills, taker_fee, maker_fees,
    ])
    return audit.MATCH_ORDERS_SELECTOR + payload.hex()


def _tx(*, tx_hash='0x' + '11' * 32, block=16, tx_index=2,
        calldata=None):
    return {
        'hash': tx_hash,
        'to': audit.CTF_EXCHANGE,
        'blockNumber': hex(block),
        'transactionIndex': hex(tx_index),
        'input': calldata or _calldata(),
    }


def _fill(*, tx_hash='0x' + '11' * 32, order_hash, role='maker',
          cash_units=4_000_000, share_units=8_000_000,
          block=16, log_index=3, fee=0):
    return {
        'tx': tx_hash,
        'order_hash': order_hash,
        'role': role,
        'side': 'buy',
        'token': TOKEN,
        'maker_amount': cash_units,
        'taker_amount': share_units,
        'block_number': block,
        'log_index': log_index,
        'fee': fee,
    }


def _event(*, condition, leg, role='maker', shares=5.0, price=0.5,
           observed=True, block=10, tx_index=0, log_index=0):
    return {
        'condition': condition,
        'leg': leg,
        'role': role,
        'side': 'buy',
        'fill_shares': shares,
        'fill_cash': shares * price,
        'fill_price': price,
        'fee': 0.0,
        'observed': observed,
        'block_number': block,
        'tx_index': tx_index,
        'log_index': log_index,
        'block_timestamp': 1_000 + block,
        'order_hash': f'0x{condition[-4:]}{leg}{block:04x}{log_index:04x}',
    }


def test_decode_transactions_extracts_only_target_orders():
    orders, errors, stats = audit.decode_transactions([_tx()])
    assert errors == []
    assert stats['transactions'] == 1
    assert stats['decoded_transactions'] == 1
    assert len(orders) == 1
    order = next(iter(orders.values()))
    assert order['role'] == 'maker'
    assert order['side'] == 'buy'
    assert order['token'] == TOKEN
    assert order['original_cash'] == 10.0
    assert order['original_shares'] == 20.0
    assert order['fill_amount'] == 4_000_000
    assert order['block_number'] == 16
    assert order['tx_index'] == 2


def test_build_fill_events_reconciles_partial_fill_and_age():
    orders, errors, _ = audit.decode_transactions([_tx()])
    assert errors == []
    order = next(iter(orders.values()))
    fill = _fill(order_hash=order['order_hash'])
    events, fill_errors = audit.build_fill_events(
        [fill], orders,
        universe_by_token={TOKEN: {
            'condition_id': COND, 'leg': 'yes', 'event': 'event-a',
            'tick_size': '.01', 'bucket': '20C'}},
        block_timestamps={16: 2_000},
        observed_keys={audit.fill_key(fill)},
        signals_by_key={},
    )
    assert fill_errors == []
    assert len(events) == 1
    event = events[0]
    assert event['fill_cash'] == 4.0
    assert event['fill_shares'] == 8.0
    assert event['fill_price'] == 0.5
    assert event['fill_fraction'] == 0.4
    assert event['order_age_seconds'] == 5.0
    assert event['observed'] is True
    assert event['leg'] == 'yes'


def test_build_fill_events_fails_closed_on_amount_mismatch():
    orders, _, _ = audit.decode_transactions([_tx()])
    order = next(iter(orders.values()))
    fill = _fill(order_hash=order['order_hash'], cash_units=3_999_999)
    events, errors = audit.build_fill_events(
        [fill], orders, universe_by_token={TOKEN: {'leg': 'yes'}},
        block_timestamps={16: 2_000}, observed_keys=set(),
        signals_by_key={})
    assert events == []
    assert errors[0]['reason'] == 'fill_amount_mismatch'


def test_aggregate_order_fills_marks_mixed_observation():
    order_hash = '0x' + '44' * 32
    rows = [
        {**_event(condition=COND, leg='yes', observed=True, block=10),
         'order_hash': order_hash, 'fill_fraction': 0.5,
         'original_shares': 10.0, 'original_cash': 5.0},
        {**_event(condition=COND, leg='yes', observed=False, block=11),
         'order_hash': order_hash, 'fill_fraction': 0.3,
         'original_shares': 10.0, 'original_cash': 5.0},
    ]
    aggregated = audit.aggregate_order_fills(rows)
    assert len(aggregated) == 1
    row = aggregated[0]
    assert row['observed_any'] is True
    assert row['observed_all'] is False
    assert row['observed_fill_events'] == 1
    assert row['fill_events'] == 2
    assert row['fill_fraction'] == 0.8


def test_condition_ledger_reveals_pair_completion_hidden_by_observation():
    rows = [
        _event(condition=COND, leg='yes', price=.20, observed=True,
               block=10),
        _event(condition=COND, leg='no', price=.79, observed=False,
               block=20),
        _event(condition=OTHER_COND, leg='yes', price=.30, observed=True,
               block=30),
        _event(condition='0x' + 'ef' * 32, leg='no', price=.60,
               observed=False, block=40),
    ]
    full = audit.build_condition_ledger(rows)
    observed = audit.build_condition_ledger(
        [row for row in rows if row['observed']])
    comparison = audit.compare_condition_coverage(full, observed)
    assert full[COND]['paired_shares'] == 5.0
    assert full[COND]['pair_cost'] == 0.99
    assert full[COND]['pair_lock'] == 0.05
    assert observed[COND]['paired_shares'] == 0.0
    assert comparison['full_conditions'] == 3
    assert comparison['observed_conditions'] == 2
    assert comparison['fully_unobserved_conditions'] == 1
    assert comparison['full_both_legs'] == 1
    assert comparison['full_both_observed_one'] == 1
    assert comparison['pair_completion_coverage'] == 0.0


def test_categorical_coverage_reports_role_leg_undercoverage():
    rows = [
        _event(condition=COND, leg='no', role='maker', observed=True),
        _event(condition=COND, leg='no', role='maker', observed=False),
        _event(condition=OTHER_COND, leg='yes', role='taker', observed=True),
        _event(condition=OTHER_COND, leg='yes', role='taker', observed=False),
        _event(condition=OTHER_COND, leg='yes', role='taker', observed=False),
    ]
    table = audit.categorical_coverage(rows, 'role_leg')
    assert table['maker/no']['all'] == 2
    assert table['maker/no']['observed'] == 1
    assert table['maker/no']['observed_share'] == 0.5
    assert table['taker/yes']['all'] == 3
    assert table['taker/yes']['observed'] == 1
    assert table['taker/yes']['observed_share'] == 1 / 3


def test_fetch_block_timestamps_uses_batch_results_and_cache(tmp_path):
    requests = []

    def fake_batch(payload):
        requests.append(payload)
        return [
            {'jsonrpc': '2.0', 'id': row['id'],
             'result': {'number': row['params'][0],
                        'timestamp': hex(2_000 + int(row['params'][0], 0))}}
            for row in payload
        ]

    cache = tmp_path / 'blocks.json'
    timestamps, missing = audit.fetch_block_timestamps(
        [10, 11, 12], cache_path=cache, rpc_batch=fake_batch,
        chunk_size=2, retries=1, timeout=1)
    assert timestamps == {10: 2_010, 11: 2_011, 12: 2_012}
    assert missing == []
    assert len(requests) == 2
    assert json.loads(cache.read_text()) == {
        '10': 2_010, '11': 2_011, '12': 2_012}


def test_run_audit_writes_consistency_and_selection_bias_artifacts(tmp_path):
    tx = _tx()
    orders, errors, _ = audit.decode_transactions([tx])
    assert errors == []
    order = next(iter(orders.values()))
    fill = _fill(order_hash=order['order_hash'])
    key = audit.fill_key(fill)
    artifact = tmp_path / 'artifact'
    artifact.mkdir()
    signals = [{
        'tx': fill['tx'], 'order_hash': fill['order_hash'],
        'role': fill['role'], 'receipt_ok': True,
        'target_fill_reconciled': True, 'first_seen_ts': 1_995.0,
        'paper_plan': {'paper_status': 'filled'},
    }]
    universe = [{
        'token': TOKEN, 'condition_id': COND, 'leg': 'yes',
        'event': 'event-a', 'tick_size': '.01', 'bucket': '20C'}]
    summary = {'mined_target_orders': 1, 'receipt_reconciled': 1}
    for name, rows in (
        ('SIGNALS.jsonl', signals),
        ('UNIVERSE.jsonl', universe),
        ('mined_target_fills.jsonl', [fill]),
    ):
        (artifact / name).write_text(
            ''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    (artifact / 'SUMMARY.json').write_text(
        json.dumps(summary) + '\n', encoding='utf-8')
    out = tmp_path / 'out'
    result = audit.run_audit(
        artifact, out, transactions=[tx], block_timestamps={16: 2_000},
        input_paths=[artifact / 'SIGNALS.jsonl',
                     artifact / 'UNIVERSE.jsonl',
                     artifact / 'mined_target_fills.jsonl',
                     artifact / 'SUMMARY.json'])
    assert result['audit']['all_checks_pass'] is True
    assert result['coverage']['events']['observed'] == 1
    assert result['coverage']['events']['missed'] == 0
    assert result['coverage']['conditions']['full_conditions'] == 1
    assert (out / 'TARGET_ORDERS.jsonl').is_file()
    assert (out / 'TARGET_ACTIONS.jsonl').is_file()
    assert (out / 'OBSERVATION_BIAS.json').is_file()
    assert (out / 'SUMMARY.json').is_file()
    assert (out / 'README.md').is_file()


def test_run_offline_uses_existing_transaction_and_block_caches(
    tmp_path, monkeypatch,
):
    tx = _tx()
    orders, _, _ = audit.decode_transactions([tx])
    order = next(iter(orders.values()))
    fill = _fill(order_hash=order['order_hash'])
    artifact = tmp_path / 'artifact'
    artifact.mkdir()
    rows = {
        'SIGNALS.jsonl': [{
            'tx': fill['tx'], 'order_hash': fill['order_hash'],
            'role': fill['role'], 'receipt_ok': True,
            'target_fill_reconciled': True, 'first_seen_ts': 1_995.0,
            'paper_plan': {'paper_status': 'filled'}}],
        'UNIVERSE.jsonl': [{
            'token': TOKEN, 'condition_id': COND, 'leg': 'yes',
            'event': 'event-a', 'tick_size': '.01'}],
        'mined_target_fills.jsonl': [fill],
        'TARGET_TRANSACTIONS.jsonl': [tx],
    }
    for name, values in rows.items():
        (artifact / name).write_text(
            ''.join(json.dumps(row) + '\n' for row in values),
            encoding='utf-8')
    (artifact / 'SUMMARY.json').write_text(json.dumps({
        'mined_target_orders': 1, 'receipt_reconciled': 1,
        'orders_submitted': 0, 'live_account_orders_signed': 0}) + '\n',
        encoding='utf-8')
    tx_cache = tmp_path / 'transactions.jsonl'
    tx_cache.write_text(json.dumps(tx) + '\n', encoding='utf-8')
    block_cache = tmp_path / 'blocks.json'
    block_cache.write_text(json.dumps({'16': 2_000}) + '\n', encoding='utf-8')

    def no_network(*args, **kwargs):
        raise AssertionError('offline run attempted network access')

    monkeypatch.setattr(audit, 'fetch_block_timestamps', no_network)
    monkeypatch.setattr(audit.conversions, 'capture_tx_inputs', no_network)
    result = audit.run(
        artifact, tmp_path / 'out', offline=True,
        transaction_cache=tx_cache, block_cache=block_cache)
    assert result['audit']['all_checks_pass'] is True
