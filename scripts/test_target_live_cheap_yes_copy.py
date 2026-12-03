#!/usr/bin/env python3
"""Tests for the live-observable cheap-YES target-buy copy."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_live_cheap_yes_copy as live


def _row(*, ts, side='YES', price=.12, size=8.0, tx='0x1', cond='c1'):
    return {
        'proxyWallet': live.TARGET_WALLET,
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': side,
        'price': price,
        'size': size,
        'timestamp': ts,
        'transactionHash': tx,
        'conditionId': cond,
        'asset': 'yes-token-' + cond,
        'eventSlug': 'highest-temperature-in-test-on-november-1-2026',
    }


def test_collects_only_cheap_yes_above_maker_core_and_dedupes(tmp_path):
    start = dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc).timestamp()
    end = start + 3600
    rows = [
        _row(ts=start + 10, price=.12, size=8, tx='0xkeep1'),
        _row(ts=start + 10, price=.12, size=8, tx='0xkeep1'),
        _row(ts=start + 20, price=.29, size=6, tx='0xkeep2', cond='c2'),
        _row(ts=start + 30, price=.30, size=8, tx='0xmax'),
        _row(ts=start + 40, price=.12, size=5, tx='0xcore'),
        _row(ts=start + 50, side='NO', price=.12, size=8, tx='0xno'),
        _row(ts=start - 1, price=.12, size=8, tx='0xbefore'),
        _row(ts=end + 1, price=.12, size=8, tx='0xafter'),
    ]
    path = tmp_path / 'activity.jsonl'
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    got = live.collect_live_cheap_yes_buys(
        [path], start_ts=start, end_ts=end)
    assert [row['tx'] for row in got] == ['0xkeep1', '0xkeep2']
    assert [row['target_size'] for row in got] == [8.0, 6.0]
    assert all(row['side'] == 'yes' for row in got)


def test_verdict_uses_existing_data_quality_gates():
    base = {
        'coverage': .96,
        'request_coverage': .60,
        'fills': 100,
        'net_worst': 1.0,
        'bootstrap_95_net': [.1, .2],
    }
    assert live.verdict(base) == 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    assert live.verdict({**base, 'coverage': .949}) == 'DATA_BLOCKED'
    assert live.verdict({**base, 'fills': 99}) == 'DATA_BLOCKED'
    assert live.verdict({**base, 'net_worst': 0}) == 'REJECTED'
    assert live.verdict({**base, 'bootstrap_95_net': [-.1, .2]}) == (
        'EXPLORATORY_POSITIVE_NOT_PROMOTABLE')


def test_run_copies_target_size_without_role_or_freshness_metadata(tmp_path):
    signal_ts = dt.datetime(2026, 11, 1, 12, tzinfo=dt.timezone.utc).timestamp()
    activity = tmp_path / 'activity.jsonl'
    activity.write_text(json.dumps(_row(ts=signal_ts, price=.12, size=8)) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': 'highest-temperature-in-test-on-november-1-2026',
        'bucket': '60-61F',
        'conditionId': 'c1',
        'slug': 'highest-temperature-in-test-on-november-1-2026-60-61f',
        'yes': 'yes-token-c1',
        'no': 'no-token-c1',
    }]}))
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'ts': signal_ts + 40, 'cond': 'c1', 'tick': .01,
        'yes_bid': .10, 'yes_ask': .12, 'yes_bid_sz': 20, 'yes_ask_sz': 20,
        'no_bid': .88, 'no_ask': .90, 'no_bid_sz': 20, 'no_ask_sz': 20,
    }) + '\n')
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    outcomes = tmp_path / 'outcomes.json'
    outcomes.write_text(json.dumps({'c1': {'yes': True, 'no': False}}))
    out = tmp_path / 'out'
    result = live.run(
        activity_paths=[activity],
        universe_paths=[universe],
        universe_hist=None,
        books_path=books,
        empty_books_path=empty,
        outcomes_path=outcomes,
        start_ts=signal_ts - 1,
        end_ts=signal_ts + 1,
        output_dir=out,
    )
    summary = result['summary']
    assert summary['requests'] == 1
    assert summary['fills'] == 1
    assert summary['buy_shares'] == 8.0
    assert summary['net_worst'] == 8.0 * (1.0 - .13)
    assert result['protocol']['target_size'] == 'observed target signal size'
    assert result['protocol']['role_filter'] is None
    assert result['protocol']['freshness_filter'] is None
    assert (out / 'selected_signals.jsonl').is_file()
    assert json.loads((out / 'result.json').read_text())['kind'] == live.KIND
