#!/usr/bin/env python3
"""Tests for the target matchOrders full-order audit."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_match_calldata_audit as audit

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SIGNER = '0x11d7f472d31556106089a140a1929f3ab0d526db'
TOKEN = '97534546747468156172545605218995264085414894086387584233033311291441223622940'
COND = '0x' + 'ab' * 32
HASH = '0x' + 'cd' * 32


def _order(**overrides):
    row = {
        'order_hash': HASH,
        'condition': COND,
        'token': TOKEN,
        'side': 'buy',
        'fill_count': 1,
        'tx_count': 1,
        'txs': ['0xtx1'],
        'first_ts': 1_100.0,
        'last_ts': 1_100.0,
        'duration_seconds': 0.0,
        'total_shares': 10.0,
        'total_cost': 5.0,
        'vwap': 0.5,
        'fill_prices': [0.5],
        'constant_price': True,
        'role': 'maker',
        'token_count': 1,
        'condition_count': 1,
    }
    row.update(overrides)
    return row


def _decoded(*, fill_amount=5_000_000, fee_amount=0, condition=COND,
             token=TOKEN, maker=TARGET, order_hash=HASH):
    target_order = {
        'salt': 22,
        'maker': maker,
        'signer': SIGNER,
        'token_id': token,
        'maker_amount': 10_000_000,
        'taker_amount': 20_000_000,
        'side': 0,
        'signature_type': 1,
        'timestamp': 1_000_000,
        'metadata': '0x' + '00' * 32,
        'builder': '0x' + '00' * 32,
        'signature': '0x0102',
        'order_hash': order_hash,
    }
    return {
        'condition_id': condition,
        'taker_order': {
            'order_hash': '0x' + 'ee' * 32,
            'maker': '0x' + '11' * 20,
            'signer': '0x' + '11' * 20,
            'token_id': '1',
            'maker_amount': 1,
            'taker_amount': 1,
            'side': 0,
            'signature_type': 3,
            'timestamp': 1_000_000,
            'metadata': '0x' + '00' * 32,
            'builder': '0x' + '00' * 32,
            'signature': '0x01',
        },
        'maker_orders': [target_order],
        'maker_fill_amounts': [fill_amount],
        'maker_fee_amounts': [fee_amount],
        'taker_fill_amount': 0,
        'taker_fee_amount': 0,
        'maker_order_count': 1,
    }


def _fill(**overrides):
    row = {
        'order_hash': HASH,
        'tx': '0xtx1',
        'maker': TARGET,
        'side': 'buy',
        'side_code': 0,
        'token': TOKEN,
        'condition': COND,
        'maker_amount': 5_000_000,
        'taker_amount': 10_000_000,
        'fill_cash': 5.0,
        'fill_shares': 10.0,
        'fee': 0,
        'activity_ts': 1_100.0,
    }
    row.update(overrides)
    return row


def test_select_order_sample_includes_all_multi_and_one_single_per_day():
    orders = [
        _order(order_hash='0x' + f'{i:064x}', fill_count=1,
               first_ts=float(1_000 if i < 2 else 100_000))
        for i in range(4)
    ] + [
        _order(order_hash='0x' + 'aa' * 32, fill_count=2, first_ts=1_000.0),
        _order(order_hash='0x' + 'bb' * 32, fill_count=3, first_ts=100_000.0),
    ]
    sample = audit.select_order_sample(orders, single_per_day=1, seed='test')
    hashes = {row['order_hash'] for row in sample}
    assert '0x' + 'aa' * 32 in hashes
    assert '0x' + 'bb' * 32 in hashes
    assert len(sample) == 4  # two multi + one single from each of two days
    assert len(sample) == len({row['order_hash'] for row in sample})
    assert audit.select_order_sample(orders, single_per_day=1, seed='test') == sample


def test_find_target_order_prefers_expected_hash_and_exposes_fill_amounts():
    decoded = _decoded(fill_amount=7_000_000, fee_amount=123)
    found = audit.find_target_order(decoded, TARGET, expected_hash=HASH)
    assert found['role'] == 'maker'
    assert found['index'] == 0
    assert found['fill_amount'] == 7_000_000
    assert found['fee_amount'] == 123
    assert found['order']['order_hash'] == HASH


def test_audit_order_reconciles_original_size_and_event_fill():
    row = audit.audit_order(
        _order(), [_fill()], {'0xtx1': _decoded()}, TARGET)
    assert row['order_hash'] == HASH
    assert row['role'] == 'maker'
    assert row['original_maker_amount'] == 10_000_000
    assert row['original_taker_amount'] == 20_000_000
    assert row['decoded_fill_amount'] == 5_000_000
    assert row['event_fill_amount'] == 5_000_000
    assert row['fill_fraction'] == pytest.approx(0.5)
    assert row['full_fill'] is False
    assert row['order_hash_match'] is True
    assert row['fill_amount_match'] is True
    assert row['condition_match'] is True
    assert row['token_match'] is True
    assert row['side_match'] is True
    assert row['signed_timestamp_age_seconds'] == pytest.approx(100.0)
    assert row['original_cash'] == pytest.approx(10.0)
    assert row['original_shares'] == pytest.approx(20.0)
    assert row['filled_cash'] == pytest.approx(5.0)
    assert row['filled_shares'] == pytest.approx(10.0)



def test_audit_order_reconciles_target_taker_using_maker_amount():
    taker_order = {
        'salt': 44,
        'maker': TARGET,
        'signer': SIGNER,
        'token_id': TOKEN,
        'maker_amount': 6_400_000,
        'taker_amount': 8_000_000,
        'side': 0,
        'signature_type': 1,
        'timestamp': 1_000_000,
        'metadata': '0x' + '00' * 32,
        'builder': '0x' + '00' * 32,
        'signature': '0x0102',
        'order_hash': HASH,
    }
    maker_order = dict(taker_order)
    maker_order.update({
        'salt': 45, 'maker': '0x' + '22' * 20,
        'signer': '0x' + '22' * 20,
        'maker_amount': 6_400_000, 'taker_amount': 8_000_000,
        'order_hash': '0x' + 'ef' * 32,
    })
    decoded = {
        'condition_id': COND,
        'taker_order': taker_order,
        'maker_orders': [maker_order],
        'taker_fill_amount': 6_400_000,
        'maker_fill_amounts': [6_400_000],
        'maker_fee_amounts': [0],
        'taker_fee_amount': 0,
        'maker_order_count': 1,
    }
    row = audit.audit_order(
        _order(role='taker'),
        [_fill(maker_amount=6_400_000, taker_amount=8_000_000,
               fill_cash=6.4, fill_shares=8.0)],
        {'0xtx1': decoded}, TARGET)
    assert row['role'] == 'taker'
    assert row['decoded_fill_amount'] == 6_400_000
    assert row['event_fill_amount'] == 6_400_000
    assert row['fill_fraction'] == pytest.approx(1.0)
    assert row['full_fill'] is True
    assert row['fill_amount_match'] is True
    assert row['role_match'] is True


def test_audit_order_fails_closed_when_target_hash_is_absent():
    with pytest.raises(ValueError, match='target order'):
        audit.audit_order(_order(order_hash='0x' + 'ff' * 32), [_fill()],
                          {'0xtx1': _decoded()}, TARGET)



def test_population_stats_separates_order_roles_and_fill_ownership():
    orders = [
        _order(role='maker', total_shares=5.0),
        _order(order_hash='0x' + '12' * 32, role='taker', total_shares=8.0),
    ]
    fills = [
        _fill(target_order=True, order_role='maker', event_role='maker'),
        _fill(order_hash='0x' + '12' * 32, target_order=True,
              order_role='taker', event_role='maker'),
        _fill(order_hash='0x' + '34' * 32, target_order=False,
              role='taker', order_role=None, event_role='taker'),
    ]
    stats = audit.population_stats(orders, fills)
    assert stats['orders'] == 2
    assert stats['order_role_counts'] == {'maker': 1, 'taker': 1}
    assert stats['total_shares_by_role'] == {'maker': 5.0, 'taker': 8.0}
    assert stats['target_order_fills'] == 2
    assert stats['maker_order_fills'] == 1
    assert stats['taker_order_fills'] == 1
    assert stats['counterparty_taker_fills'] == 1


def test_summarize_audit_counts_full_and_partial_orders():
    rows = [
        audit.audit_order(_order(), [_fill()], {'0xtx1': _decoded()}, TARGET),
        audit.audit_order(
            _order(order_hash='0x' + '12' * 32),
            [_fill(order_hash='0x' + '12' * 32, maker_amount=10_000_000,
                   taker_amount=20_000_000, fill_cash=10.0,
                   fill_shares=20.0)],
            {'0xtx1': _decoded(fill_amount=10_000_000,
                               order_hash='0x' + '12' * 32)}, TARGET),
    ]
    summary = audit.summarize_audit(rows, [], sample_orders=2,
                                    fetched_transactions=1, decoded_transactions=1)
    assert summary['orders_audited'] == 2
    assert summary['full_fill_orders'] == 1
    assert summary['partial_fill_orders'] == 1
    assert summary['overfill_orders'] == 0
    assert summary['fill_fraction']['p50'] == pytest.approx(0.75)
    assert summary['order_hash_match'] == 2
    assert summary['fill_amount_match'] == 2
    assert summary['role_match'] == 2
    assert summary['by_role']['maker']['orders'] == 2
    assert summary['fill_fraction_bands']['exact_full'] == 1
    assert summary['fill_fraction_bands']['ge_0.999'] == 1
