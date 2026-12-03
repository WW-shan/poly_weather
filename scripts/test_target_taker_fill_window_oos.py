#!/usr/bin/env python3
"""Tests for the causal multi-snapshot taker fill-window replay."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_taker_fill_window_oos as fw


def _signal(*, cond='c1', side='yes', exec_ts=100.0, signal_price=0.20,
            target_size=10.0):
    return {
        'event': 'event',
        'cond': cond,
        'side': side,
        'exec_ts': exec_ts,
        'signal_ts': exec_ts - 30.0,
        'signal_price': signal_price,
        'target_size': target_size,
        'markets': [{'conditionId': cond, 'idx': 0}],
        '_signal_date': '2026-11-04',
    }


def _book(*, ts, ask=0.20, depth=10.0, tick=0.01, empty=False, cond='c1'):
    row = {
        'ts': ts, 'cond': cond, 'tick': tick, 'empty': empty,
        'yes_ask': ask, 'yes_ask_sz': depth,
        'no_ask': 1.0 - ask, 'no_ask_sz': depth,
        'yes_bid': ask - tick, 'yes_bid_sz': depth,
        'no_bid': 1.0 - ask - tick, 'no_bid_sz': depth,
    }
    return row


def test_fill_window_uses_multiple_snapshots_and_vwap():
    signals = [_signal()]
    books = {'c1': [_book(ts=100, ask=0.19, depth=4),
                    _book(ts=110, ask=0.20, depth=10)]}
    reqs, audit = fw.simulate_fill_window(
        signals, books, max_wait=300, max_slippage=0.01)
    assert len(reqs) == 1
    req = reqs[0]
    assert req['fill_size'] == 10.0
    assert req['target_size'] == 10.0
    assert abs(req['fill_price'] - 0.206) < 1e-12
    assert [event['size'] for event in req['fill_events']] == [4.0, 6.0]
    assert audit['fills_by_request'] == 1
    assert audit['fill_events'] == 2


def test_fill_window_shares_depth_across_requests_at_same_snapshot():
    signals = [_signal(exec_ts=100, target_size=5),
               _signal(exec_ts=101, target_size=5)]
    books = {'c1': [_book(ts=110, ask=0.20, depth=4)]}
    reqs, audit = fw.simulate_fill_window(
        signals, books, max_wait=300, max_slippage=0.01)
    assert len(reqs) == 1
    assert reqs[0]['fill_size'] == 4.0
    assert audit['shared_depth_rejections'] == 1


def test_fill_window_counts_book_match_even_when_no_fill():
    signals = [_signal(signal_price=0.20)]
    books = {'c1': [_book(ts=110, ask=0.21, depth=10)]}
    reqs, audit = fw.simulate_fill_window(
        signals, books, max_wait=300, max_slippage=0.01)
    assert reqs == []
    assert audit['book_matched_requests'] == 1
    assert audit['fills_by_request'] == 0


def test_fill_window_rejects_ask_plus_tick_above_slippage_cap():
    signals = [_signal(signal_price=0.20)]
    books = {'c1': [_book(ts=110, ask=0.21, depth=10)]}
    reqs, audit = fw.simulate_fill_window(
        signals, books, max_wait=300, max_slippage=0.01)
    assert reqs == []
    assert audit['slippage_rejections'] == 1


def test_precomputed_summary_uses_original_request_denominator():
    signal = _signal()
    signal.update({
        'fill_price': 0.20,
        'fill_size': 5.0,
        'fill_events': [{'ts': 110, 'size': 5.0}],
    })
    summary, _ = fw.evaluate_precomputed(
        [signal], outcomes={}, fee_per_share=0.0, request_count=2,
        matched_request_count=1)
    assert summary['requests'] == 2
    assert summary['matched_requests'] == 1
    assert summary['request_coverage'] == 0.5
    assert summary['verdict'] == 'DATA_BLOCKED'


def test_fill_window_stops_after_empty_tombstone():
    signals = [_signal()]
    books = {'c1': [_book(ts=105, empty=True),
                    _book(ts=110, ask=0.20, depth=10)]}
    reqs, audit = fw.simulate_fill_window(
        signals, books, max_wait=300, max_slippage=0.01)
    assert reqs == []
    assert audit['expired_requests'] == 1
