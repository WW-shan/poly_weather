#!/usr/bin/env python3
"""Tests for correcting event-topic role labels in Stage O audits."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reclassify_target_order_role_audit as rebuild
import target_order_role_audit as role_audit

TARGET = '0x' + '11' * 20
OTHER = '0x' + '22' * 20
EXCHANGE = role_audit.CTF_EXCHANGE


def _event(tx, maker, taker, *, order_hash='0x' + 'aa' * 32):
    return {
        'tx': tx,
        'transaction_hash': tx,
        'order_hash': order_hash,
        'maker': maker,
        'taker': taker,
        'side_code': 0,
        'token': '1',
        'maker_amount': 1_000_000,
        'taker_amount': 2_000_000,
        'fee': 0,
    }


def test_reclassify_events_distinguishes_taker_order_and_counterparty_taker():
    rows, per_tx, counts = rebuild.reclassify_events([
        _event('0xa', TARGET, OTHER),
        _event('0xb', TARGET, EXCHANGE),
        _event('0xc', OTHER, TARGET),
    ], target=TARGET)
    assert [row['role'] for row in rows] == ['maker', 'taker', 'taker']
    assert rows[1]['target_order'] is True
    assert rows[1]['order_role'] == 'taker'
    assert rows[2]['target_order'] is False
    assert rows[2]['order_role'] is None
    assert per_tx == {'0xa': 'maker', '0xb': 'taker', '0xc': 'taker'}
    assert counts == {'maker': 1, 'taker': 2}


def test_reclassify_events_marks_mixed_transaction_as_both():
    rows, per_tx, counts = rebuild.reclassify_events([
        _event('0xa', TARGET, OTHER, order_hash='0x' + 'aa' * 32),
        _event('0xa', OTHER, TARGET, order_hash='0x' + 'bb' * 32),
    ], target=TARGET)
    assert per_tx == {'0xa': 'both'}
    assert counts == {'both': 1}
    assert len(rows) == 2
