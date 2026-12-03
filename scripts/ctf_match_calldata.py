#!/usr/bin/env python3
"""Dependency-free decoder for CTF Exchange v2 ``matchOrders`` calldata.

The live exchange exposes the following function (verified from Sourcify ABI):

    matchOrders(
        bytes32 conditionId,
        Order takerOrder,
        Order[] makerOrders,
        uint256 takerFillAmount,
        uint256[] makerFillAmounts,
        uint256 takerFeeAmount,
        uint256[] makerFeeAmounts
    )

where Order is the 12-field v2 struct.  The selector is 0x3c2b4399.

This module only decodes bytes.  It does not submit orders or infer an
execution advantage from the decoded fields.
"""
from __future__ import annotations

from typing import Any

from eth_hash.auto import keccak

import exchange_v2 as e2

ORDER_TYPE = (
    '(uint256,address,address,uint256,uint256,uint256,uint8,uint8,'
    'uint256,bytes32,bytes32,bytes)'
)
MATCH_ORDERS_SIGNATURE = (
    'matchOrders(bytes32,'
    + ORDER_TYPE
    + ','
    + ORDER_TYPE
    + '[],uint256,uint256[],uint256,uint256[])'
)
MATCH_ORDERS_SELECTOR = '0x' + keccak(MATCH_ORDERS_SIGNATURE.encode()).hex()[:8]
WORD = 32
ORDER_STATIC_WORDS = 11
ORDER_HEAD_WORDS = 12


def _as_body(calldata: str | bytes | bytearray) -> bytes:
    if isinstance(calldata, str):
        text = calldata.strip()
        if not text.startswith(('0x', '0X')):
            raise ValueError('calldata must be 0x-prefixed hex')
        text = text[2:]
        if len(text) % 2:
            raise ValueError('calldata hex must have an even length')
        try:
            raw = bytes.fromhex(text)
        except ValueError as exc:
            raise ValueError('calldata is not valid hex') from exc
    elif isinstance(calldata, (bytes, bytearray)):
        raw = bytes(calldata)
    else:
        raise TypeError('calldata must be hex text or bytes')
    if len(raw) < 4:
        raise ValueError('calldata is shorter than a selector')
    if '0x' + raw[:4].hex() != MATCH_ORDERS_SELECTOR:
        raise ValueError(
            f'unsupported selector {raw[:4].hex()}; expected {MATCH_ORDERS_SELECTOR}'
        )
    return raw[4:]


def _word(body: bytes, offset: int) -> bytes:
    if offset < 0 or offset % WORD or offset + WORD > len(body):
        raise ValueError(f'word offset {offset} is outside calldata bounds')
    return body[offset:offset + WORD]


def _uint(body: bytes, offset: int) -> int:
    return int.from_bytes(_word(body, offset), 'big')


def _dynamic_offset(body: bytes, offset: int, *, label: str) -> int:
    value = _uint(body, offset)
    if value % WORD:
        raise ValueError(f'{label} offset {value} is not 32-byte aligned')
    if value < 0 or value + WORD > len(body):
        raise ValueError(f'{label} offset {value} is outside calldata bounds')
    return value


def _address(word: bytes, *, label: str) -> str:
    if len(word) != WORD:
        raise ValueError(f'{label} address word has wrong length')
    if any(word[:12]):
        raise ValueError(f'{label} address word has nonzero high bytes')
    return '0x' + word[12:].hex()


def _bytes_at(body: bytes, offset: int, *, label: str) -> bytes:
    length = _uint(body, offset)
    start = offset + WORD
    end = start + length
    if end > len(body):
        raise ValueError(f'{label} bytes run outside calldata bounds')
    return body[start:end]


def _decode_order(body: bytes, offset: int, *, label: str) -> dict[str, Any]:
    if offset % WORD:
        raise ValueError(f'{label} offset {offset} is not 32-byte aligned')
    if offset + ORDER_HEAD_WORDS * WORD > len(body):
        raise ValueError(f'{label} tuple head is outside calldata bounds')

    values = [_word(body, offset + index * WORD)
              for index in range(ORDER_STATIC_WORDS)]
    signature_offset = _uint(body, offset + ORDER_STATIC_WORDS * WORD)
    if signature_offset % WORD:
        raise ValueError(f'{label} signature offset is not 32-byte aligned')
    signature_start = offset + signature_offset
    if signature_start < offset + ORDER_HEAD_WORDS * WORD:
        raise ValueError(f'{label} signature offset overlaps tuple head')
    signature = _bytes_at(body, signature_start, label=f'{label} signature')

    order = {
        'salt': int.from_bytes(values[0], 'big'),
        'maker': _address(values[1], label=f'{label} maker'),
        'signer': _address(values[2], label=f'{label} signer'),
        'token_id': str(int.from_bytes(values[3], 'big')),
        'maker_amount': int.from_bytes(values[4], 'big'),
        'taker_amount': int.from_bytes(values[5], 'big'),
        'side': int.from_bytes(values[6], 'big'),
        'signature_type': int.from_bytes(values[7], 'big'),
        'timestamp': int.from_bytes(values[8], 'big'),
        'metadata': '0x' + values[9].hex(),
        'builder': '0x' + values[10].hex(),
        'signature': '0x' + signature.hex(),
    }
    order['order_hash'] = _order_hash(order)
    return order


def _order_hash(order: dict[str, Any]) -> str:
    e2_order = {
        'salt': order['salt'],
        'maker': order['maker'],
        'signer': order['signer'],
        'tokenId': order['token_id'],
        'makerAmount': order['maker_amount'],
        'takerAmount': order['taker_amount'],
        'side': order['side'],
        'signatureType': order['signature_type'],
        'timestamp': order['timestamp'],
        'metadata': bytes.fromhex(order['metadata'][2:]),
        'builder': bytes.fromhex(order['builder'][2:]),
        'signature': bytes.fromhex(order['signature'][2:]),
    }
    return '0x' + e2.order_hash(e2_order).hex()


def _decode_order_array(body: bytes, offset: int, *, label: str) -> list[dict[str, Any]]:
    count = _uint(body, offset)
    if count > (len(body) - offset - WORD) // WORD:
        raise ValueError(f'{label} count {count} exceeds calldata bounds')
    contents = offset + WORD
    orders = []
    for index in range(count):
        relative = _uint(body, contents + index * WORD)
        if relative % WORD:
            raise ValueError(f'{label}[{index}] offset is not 32-byte aligned')
        tuple_start = contents + relative
        if tuple_start >= len(body):
            raise ValueError(f'{label}[{index}] offset is outside calldata bounds')
        orders.append(_decode_order(body, tuple_start, label=f'{label}[{index}]'))
    return orders


def _decode_uint_array(body: bytes, offset: int, *, label: str) -> list[int]:
    count = _uint(body, offset)
    if count > (len(body) - offset - WORD) // WORD:
        raise ValueError(f'{label} count {count} exceeds calldata bounds')
    start = offset + WORD
    return [_uint(body, start + index * WORD) for index in range(count)]


def decode_match_orders_calldata(
    calldata: str | bytes | bytearray,
) -> dict[str, Any]:
    """Decode one successful/attempted CTF Exchange v2 matchOrders call.

    Returns the original order parameters, not only the filled amounts.  The
    order hash is recomputed with the verified v2 EIP-712 domain/type hash.
    """
    body = _as_body(calldata)
    if len(body) < 7 * WORD:
        raise ValueError('matchOrders head is truncated')

    condition_id = _word(body, 0).hex()
    taker_order_offset = _dynamic_offset(body, WORD, label='taker_order')
    maker_orders_offset = _dynamic_offset(body, 2 * WORD, label='maker_orders')
    taker_fill_amount = _uint(body, 3 * WORD)
    maker_fill_offset = _dynamic_offset(body, 4 * WORD, label='maker_fill_amounts')
    taker_fee_amount = _uint(body, 5 * WORD)
    maker_fee_offset = _dynamic_offset(body, 6 * WORD, label='maker_fee_amounts')

    taker_order = _decode_order(body, taker_order_offset, label='taker_order')
    maker_orders = _decode_order_array(body, maker_orders_offset, label='maker_orders')
    maker_fill_amounts = _decode_uint_array(
        body, maker_fill_offset, label='maker_fill_amounts')
    maker_fee_amounts = _decode_uint_array(
        body, maker_fee_offset, label='maker_fee_amounts')

    if len(maker_fill_amounts) != len(maker_orders):
        raise ValueError(
            'maker_fill_amounts length does not match maker_orders length')
    if len(maker_fee_amounts) != len(maker_orders):
        raise ValueError(
            'maker_fee_amounts length does not match maker_orders length')

    return {
        'selector': MATCH_ORDERS_SELECTOR,
        'condition_id': '0x' + condition_id,
        'taker_order': taker_order,
        'maker_orders': maker_orders,
        'taker_fill_amount': taker_fill_amount,
        'maker_fill_amounts': maker_fill_amounts,
        'taker_fee_amount': taker_fee_amount,
        'maker_fee_amounts': maker_fee_amounts,
        'maker_order_count': len(maker_orders),
        'input_bytes': len(body) + 4,
    }
