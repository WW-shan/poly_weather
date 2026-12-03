#!/usr/bin/env python3
"""Tests for the read-only target activity latency probe."""
from __future__ import annotations

import os
import sys
from urllib.parse import parse_qs, urlparse

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_live_signal_latency as probe


def test_activity_url_uses_v2_sort_and_cursor_safe_query():
    url = probe.activity_url(25)
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == 'https'
    assert parsed.netloc == 'data-api.polymarket.com'
    assert parsed.path == '/v2/activity'
    assert query['user'] == [probe.TARGET_WALLET]
    assert query['limit'] == ['25']
    assert query['sort_by'] == ['TIMESTAMP']
    assert query['sort_direction'] == ['DESC']
    assert 'offset' not in query


def test_normalise_activity_keeps_only_target_buys_and_dedupes():
    payload = {'data': [
        {
            'proxy_wallet': probe.TARGET_WALLET, 'type': 'TRADE', 'side': 'BUY',
            'timestamp': 100, 'condition_id': 'c1',
            'token_id': 't1', 'outcome': 'Yes', 'price': .12,
            'size': 5, 'transaction_hash': '0x1', 'event_slug': 'e1',
        },
        {
            'proxy_wallet': probe.TARGET_WALLET, 'type': 'TRADE', 'side': 'BUY',
            'timestamp': 100, 'condition_id': 'c1',
            'token_id': 't1', 'outcome': 'Yes', 'price': .12,
            'size': 5, 'transaction_hash': '0x1', 'event_slug': 'e1',
        },
        {
            'proxy_wallet': probe.TARGET_WALLET, 'type': 'TRADE', 'side': 'SELL',
            'timestamp': 101, 'condition_id': 'c1',
            'token_id': 't1', 'outcome': 'Yes', 'price': .13,
            'size': 5, 'transaction_hash': '0x2', 'event_slug': 'e1',
        },
        {
            'proxy_wallet': '0xother', 'type': 'TRADE', 'side': 'BUY',
            'timestamp': 102, 'condition_id': 'c2',
            'token_id': 't2', 'outcome': 'No', 'price': .9,
            'size': 5, 'transaction_hash': '0x3', 'event_slug': 'e2',
        },
    ]}
    rows = probe.normalise_activity_rows(payload)
    assert len(rows) == 1
    assert rows[0]['cond'] == 'c1'
    assert rows[0]['side'] == 'yes'
    assert rows[0]['activity_ts'] == 100.0


def test_best_ask_selects_lowest_price_with_depth():
    book = {'tick_size': '0.01', 'asks': [
        {'price': '0.30', 'size': '5'},
        {'price': '0.20', 'size': '7.5'},
        {'price': '0.20', 'size': '2.5'},
        {'price': '0.99', 'size': '50'},
    ]}
    assert probe.best_ask(book) == pytest.approx((0.20, 10.0))


def test_classify_signal_measures_index_lag_slippage_and_copyability():
    row = {
        'cond': 'c1', 'side': 'yes', 'activity_ts': 1_700_000_000.0,
        'price': .12, 'size': 5.0, 'tx': '0x1', 'token': 't1',
    }
    book = {
        'timestamp': '1700000010000', 'tick_size': '0.01',
        'bids': [{'price': '0.19', 'size': '10'}],
        'asks': [{'price': '0.20', 'size': '8'}],
    }
    out = probe.classify_signal(row, book, detected_ts=1_700_000_012.5)
    assert out['detected_ts'] == pytest.approx(1_700_000_012.5)
    assert out['activity_age_seconds'] == pytest.approx(12.5)
    assert out['book_timestamp_age_seconds'] == pytest.approx(10.0)
    assert out['best_ask'] == pytest.approx(.20)
    assert out['ask_size'] == pytest.approx(8.0)
    assert out['executable_price'] == pytest.approx(.21)
    assert out['slippage_vs_target'] == pytest.approx(.09)
    assert out['copyable_5shares_1c'] is False


def test_classify_signal_accepts_copy_within_one_cent_and_depth():
    row = {
        'cond': 'c1', 'side': 'no', 'activity_ts': 1_700_000_000.0,
        'price': .80, 'size': 5.0, 'tx': '0x1', 'token': 't1',
    }
    book = {
        'timestamp': '1700000001000', 'tick_size': '0.001',
        'bids': [{'price': '0.79', 'size': '10'}],
        'asks': [{'price': '0.801', 'size': '5'}],
    }
    out = probe.classify_signal(row, book, detected_ts=1_700_000_001.5)
    assert out['executable_price'] == pytest.approx(.802)
    assert out['slippage_vs_target'] == pytest.approx(.002)
    assert out['copyable_5shares_1c'] is True
