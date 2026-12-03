#!/usr/bin/env python3
"""Focused tests for the unfiltered taker cheap-YES ablation audit."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_target_taker_cheap_yes_ablation as audit


def _ts(text):
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def test_independent_selection_uses_taker_yes_price_and_ignores_freshness():
    rows = [
        {'order_hash': 'taker-yes', 'condition': 'c1', 'token': 'y1',
         'role': 'taker', 'total_shares': 8, 'vwap': .12,
         'first_ts': _ts('2026-11-01T00:00:00Z'), 'txs': ['0x1'],
         'prior_maker': True},
        {'order_hash': 'maker-yes', 'condition': 'c1', 'token': 'y1',
         'role': 'maker', 'total_shares': 5, 'vwap': .10,
         'first_ts': _ts('2026-11-01T00:01:00Z'), 'txs': ['0x2']},
        {'order_hash': 'taker-no', 'condition': 'c2', 'token': 'n2',
         'role': 'taker', 'total_shares': 8, 'vwap': .12,
         'first_ts': _ts('2026-11-01T00:02:00Z'), 'txs': ['0x3']},
        {'order_hash': 'taker-price', 'condition': 'c3', 'token': 'y3',
         'role': 'taker', 'total_shares': 8, 'vwap': .30,
         'first_ts': _ts('2026-11-01T00:03:00Z'), 'txs': ['0x4']},
        {'order_hash': 'taker-mismatch', 'condition': 'c1', 'token': 'y3',
         'role': 'taker', 'total_shares': 8, 'vwap': .12,
         'first_ts': _ts('2026-11-01T00:04:00Z'), 'txs': ['0x5']},
    ]
    got = audit._independent_requests(
        rows,
        condition_events={'c1': 'highest-temperature-in-test-on-november-1-2026'},
        asset_map={'y1': ('c1', 'yes'), 'n2': ('c2', 'no'),
                   'y3': ('c3', 'yes')},
        start_date='2026-11-01', end_date='2026-11-01',
        max_price=.30,
    )
    assert len(got) == 1
    assert got[0]['source_order_hashes'] == ['taker-yes']
    assert got[0]['target_size'] == 8.0
    assert got[0]['_vwap'] == .12


def test_end_to_end_audit_recomputes_unfiltered_result(tmp_path):
    import target_taker_order_copy_oos as tco

    signal_ts = _ts('2026-11-01T12:00:00Z')
    event = 'highest-temperature-in-test-on-november-1-2026'
    activity = tmp_path / 'activity.jsonl'
    activity.write_text(json.dumps({
        'proxyWallet': tco.TARGET, 'type': 'TRADE', 'side': 'BUY',
        'conditionId': 'c1', 'asset': 'y1', 'eventSlug': event,
    }) + '\n')
    orders = tmp_path / 'orders.jsonl'
    orders.write_text(json.dumps({
        'order_hash': '0xorder', 'condition': 'c1', 'token': 'y1',
        'role': 'taker', 'side': 'buy', 'total_shares': 8.0, 'vwap': .12,
        'first_ts': signal_ts, 'last_ts': signal_ts, 'txs': ['0xtx'],
        'fill_count': 1,
    }) + '\n')
    fills = tmp_path / 'fills.jsonl'
    fills.write_text('')
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'ts': signal_ts + 6, 'cond': 'c1', 'tick': .01,
        'yes_bid': .11, 'yes_ask': .12, 'yes_bid_sz': 20, 'yes_ask_sz': 20,
        'no_bid': .88, 'no_ask': .89, 'no_bid_sz': 20, 'no_ask_sz': 20,
    }) + '\n')
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({'c1': True}))
    hist = tmp_path / 'hist.jsonl'
    hist.write_text('')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': event, 'bucket': '60-61F', 'conditionId': 'c1',
        'slug': event + '-60-61f', 'yes': 'y1', 'no': 'n1',
    }]}))
    out = tmp_path / 'out'
    tco.run(
        orders_path=orders, fills_path=fills, activity_paths=[activity],
        books_path=books, empty_books_path=empty, settled_path=settled,
        universe_paths=[universe], universe_hist=hist,
        start_date='2026-11-01', end_date='2026-11-01',
        output_dir=out, delay_seconds=5.0, fees=(0.0,), thresholds=(.30,))
    doc = audit.audit_scenario(out)
    assert doc['ok'] is True, doc['checks']
    assert doc['checks']['source_requests_match'] is True
    assert doc['checks']['all_source_orders_single_fill'] is True
    assert doc['checks']['unfiltered_not_tied_to_freshness'] is True
