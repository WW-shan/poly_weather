#!/usr/bin/env python3
"""Tests for rebuilding Stage-Q lifecycle data after the role fix."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reclassify_target_order_lifecycle as rebuild
import target_order_lifecycle_audit as audit

TARGET = audit.TARGET_WALLET
OTHER = '0x' + '11' * 20
EXCHANGE = audit.CTF_EXCHANGE
TOKEN = '123456789'


def _legacy(maker, taker, *, side_code=0, maker_amount=6_400_000,
            taker_amount=8_000_000, tx='0xtx1'):
    return {
        'order_hash': '0x' + 'aa' * 32,
        'maker': maker,
        'taker': taker,
        'side_code': side_code,
        'token': TOKEN,
        'maker_amount': maker_amount,
        'taker_amount': taker_amount,
        'fee': 0,
        'block_number': 100,
        'tx': tx,
        'log_index': 1,
        'contract': EXCHANGE,
    }


def _activity(side='buy', tx='0xtx1'):
    return {
        'event': 'e', 'cond': '0x' + 'ab' * 32, 'asset': TOKEN,
        'side': side, 'signal_price': .8, 'signal_ts': 100,
        'target_size': 8.0, 'tx': tx,
    }



def test_resolve_activity_paths_expands_globs(tmp_path):
    path = tmp_path / 'a.jsonl'
    path.write_text('{}\n', encoding='utf-8')
    assert rebuild.resolve_activity_paths([str(tmp_path / '*.jsonl')]) == [path]


def test_rebuild_target_taker_order_uses_maker_amount_as_cash():
    fills = rebuild.rebuild_fills(
        [_legacy(TARGET, EXCHANGE)], [_activity('buy')])
    assert len(fills) == 1
    row = fills[0]
    assert row['role'] == 'taker'
    assert row['order_role'] == 'taker'
    assert row['target_order'] is True
    assert row['side'] == 'buy'
    assert row['fill_cash'] == pytest.approx(6.4)
    assert row['fill_shares'] == pytest.approx(8.0)


def test_rebuild_counterparty_taker_uses_opposite_side():
    fills = rebuild.rebuild_fills(
        [_legacy(OTHER, TARGET, side_code=0)], [_activity('sell')])
    assert len(fills) == 1
    row = fills[0]
    assert row['role'] == 'taker'
    assert row['order_role'] is None
    assert row['target_order'] is False
    assert row['side'] == 'sell'
    assert row['fill_cash'] == pytest.approx(6.4)
    assert row['fill_shares'] == pytest.approx(8.0)
