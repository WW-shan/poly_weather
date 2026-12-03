#!/usr/bin/env python3
"""Tests for CTF Exchange v2 matchOrders calldata decoding.

The encoder used here is the independent ``eth_abi`` package; the production
decoder is intentionally dependency-free.  The test covers the exact ABI shape
observed on-chain at selector 0x3c2b4399.
"""
from __future__ import annotations

import os
import sys

import pytest
from eth_abi import encode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ctf_match_calldata as calldata
import exchange_v2 as e2

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SIGNER = '0x11d7f472d31556106089a140a1929f3ab0d526db'
TAKER = '0x194320cfd8a2f19a6591c1e401ed27d370494440'
OTHER_MAKER = '0x85a0211d561c5de170624d537185c64eaedaf9fc'
CONDITION = '0x' + 'ab' * 32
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
                 side, signature_type, timestamp, signature=b'\x01\x02\x03'):
    return (salt, maker, signer, int(token), maker_amount, taker_amount, side,
            signature_type, timestamp, ZERO32, ZERO32, signature)


def _calldata(*, condition=CONDITION, taker_order=None, maker_orders=None,
              taker_fill=0, maker_fills=None, taker_fee=0, maker_fees=None):
    taker_order = taker_order or _order_tuple(
        salt=11, maker=TAKER, signer=TAKER, token=OTHER_TOKEN,
        maker_amount=2_310_000, taker_amount=11_000_000,
        side=0, signature_type=3, timestamp=1_792_972_836_256)
    maker_orders = maker_orders or [
        _order_tuple(
            salt=22, maker=TARGET, signer=SIGNER, token=TOKEN,
            maker_amount=4_000_000, taker_amount=5_000_000,
            side=0, signature_type=1, timestamp=1_792_972_692_030),
        _order_tuple(
            salt=33, maker=OTHER_MAKER, signer=OTHER_MAKER, token=TOKEN,
            maker_amount=19_994_900, taker_amount=25_310_000,
            side=0, signature_type=1, timestamp=1_792_970_363_097),
    ]
    maker_fills = [4_000_000, 4_928_096] if maker_fills is None else maker_fills
    maker_fees = [0, 0] if maker_fees is None else maker_fees
    payload = encode(MATCH_TYPES, [
        bytes.fromhex(condition[2:]), taker_order, maker_orders,
        taker_fill, maker_fills, taker_fee, maker_fees,
    ])
    return calldata.MATCH_ORDERS_SELECTOR + payload.hex()


def _order_dict(order):
    return dict(
        salt=order[0], maker=order[1], signer=order[2], tokenId=str(order[3]),
        makerAmount=str(order[4]), takerAmount=str(order[5]), side=order[6],
        signatureType=order[7], timestamp=order[8], metadata=order[9],
        builder=order[10], signature=order[11],
    )


def test_decodes_all_match_orders_fields_and_hashes():
    raw = _calldata()
    decoded = calldata.decode_match_orders_calldata(raw)

    assert decoded['selector'] == calldata.MATCH_ORDERS_SELECTOR
    assert decoded['condition_id'] == CONDITION
    assert decoded['taker_fill_amount'] == 0
    assert decoded['maker_fill_amounts'] == [4_000_000, 4_928_096]
    assert decoded['taker_fee_amount'] == 0
    assert decoded['maker_fee_amounts'] == [0, 0]

    taker = decoded['taker_order']
    assert taker['maker'] == TAKER
    assert taker['signer'] == TAKER
    assert taker['token_id'] == OTHER_TOKEN
    assert taker['maker_amount'] == 2_310_000
    assert taker['taker_amount'] == 11_000_000
    assert taker['signature_type'] == 3
    assert taker['signature'] == '0x010203'

    target = decoded['maker_orders'][0]
    assert target['maker'] == TARGET
    assert target['signer'] == SIGNER
    assert target['token_id'] == TOKEN
    assert target['maker_amount'] == 4_000_000
    assert target['taker_amount'] == 5_000_000
    assert target['side'] == 0
    assert target['signature_type'] == 1
    assert target['timestamp'] == 1_792_972_692_030
    assert target['metadata'] == '0x' + '00' * 32
    assert target['builder'] == '0x' + '00' * 32
    assert target['order_hash'] == '0x' + e2.order_hash(
        _order_dict(_calldata_order_target())).hex()


def _calldata_order_target():
    return _order_tuple(
        salt=22, maker=TARGET, signer=SIGNER, token=TOKEN,
        maker_amount=4_000_000, taker_amount=5_000_000,
        side=0, signature_type=1, timestamp=1_792_972_692_030)


def test_rejects_wrong_selector():
    with pytest.raises(ValueError, match='selector'):
        calldata.decode_match_orders_calldata('0xdeadbeef' + '00' * 32)


def test_rejects_truncated_dynamic_offset():
    raw = _calldata()
    # Corrupt the taker-order offset so it points beyond the payload.
    body = raw[10:]
    words = [body[i:i + 64] for i in range(0, len(body), 64)]
    words[1] = f'{len(body) + 32:064x}'
    with pytest.raises(ValueError, match='offset|bounds'):
        calldata.decode_match_orders_calldata(calldata.MATCH_ORDERS_SELECTOR + ''.join(words))


def test_rejects_mismatched_maker_fill_array_length():
    raw = _calldata(maker_fills=[4_000_000])
    with pytest.raises(ValueError, match='maker_fill'):
        calldata.decode_match_orders_calldata(raw)
