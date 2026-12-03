#!/usr/bin/env python3
"""Tests for maker-only target-price quote attribution."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_maker_role_quote_oos as audit

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
EVENT = 'highest-temperature-in-test-on-october-26-2026'


def _activity(cond, ts, tx, price=0.4, size=5.0):
    return {
        'proxyWallet': TARGET,
        'eventSlug': EVENT,
        'event': EVENT,
        'conditionId': cond,
        'asset': f'asset-{cond}',
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': 'Yes',
        'timestamp': ts,
        'price': price,
        'size': size,
        'transactionHash': tx,
    }


def test_true_first_signals_uses_history_but_requires_window_signal(tmp_path):
    base = int(dt.datetime(2026, 10, 26, tzinfo=dt.timezone.utc).timestamp())
    history = tmp_path / 'history.jsonl'
    history.write_text(json.dumps(_activity('a', base - 100, '0xold')) + '\n')
    window = tmp_path / 'window.jsonl'
    window.write_text('\n'.join([
        json.dumps(_activity('a', base + 100, '0xnew')),
        json.dumps(_activity('b', base + 200, '0xfirst-b')),
        json.dumps(_activity('b', base + 300, '0xlater-b')),
    ]) + '\n')
    rows = audit.true_first_buys(
        [history, window], start_date='2026-10-26', end_date='2026-10-26',
        history_start_date='2026-10-20')
    # Condition a's true first is outside the window; condition b is in it.
    assert [row['cond'] for row in rows] == ['b']
    assert rows[0]['tx'] == '0xfirst-b'


def test_role_groups_are_exact_and_keep_missing_separate():
    rows = [
        {'tx': '0xa', 'cond': 'a'},
        {'tx': '0xb', 'cond': 'b'},
        {'tx': '0xc', 'cond': 'c'},
        {'tx': '0xd', 'cond': 'd'},
    ]
    groups = audit.role_groups(
        rows, {'0xa': 'maker', '0xb': 'taker', '0xc': 'both'})
    assert groups['maker'] == [rows[0]]
    assert groups['taker'] == [rows[1]]
    assert groups['both'] == [rows[2]]
    assert groups['missing'] == [rows[3]]
    assert groups['all'] == rows
