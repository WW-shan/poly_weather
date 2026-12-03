#!/usr/bin/env python3
"""Tests for event-first target BUY replication."""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_event_first_buy_copy_oos as event_copy


def _activity(*, event: str, cond: str, ts: float, side: str = 'Yes',
              price: float = 0.2, size: float = 5.0, tx: str = '0x1'):
    return {
        'proxyWallet': event_copy.TARGET_WALLET,
        'eventSlug': event,
        'conditionId': cond,
        'asset': f'asset-{cond}-{side}',
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': side,
        'timestamp': ts,
        'price': price,
        'size': size,
        'transactionHash': tx,
    }


def test_collect_event_first_buys_uses_full_history_and_exact_timestamp_window(tmp_path):
    e1 = 'highest-temperature-in-alpha-on-october-27-2026'
    e2 = 'highest-temperature-in-beta-on-october-27-2026'
    e3 = 'highest-temperature-in-gamma-on-october-27-2026'
    rows = [
        _activity(event=e1, cond='c1-old', ts=100, tx='old'),
        _activity(event=e1, cond='c1-late', ts=200, tx='late'),
        _activity(event=e2, cond='c2', ts=50, tx='early'),
        _activity(event=e3, cond='c3', ts=160, size=7, tx='first'),
        _activity(event=e3, cond='c3', ts=160, size=7, tx='first'),
        _activity(event=e3, cond='c3b', ts=170, size=9, tx='later'),
    ]
    first = tmp_path / 'a.jsonl'
    second = tmp_path / 'b.jsonl'
    first.write_text(''.join(json.dumps(row) + '\n' for row in rows[:3]))
    second.write_text(''.join(json.dumps(row) + '\n' for row in rows[3:]))
    signals = event_copy.collect_event_first_buys(
        [first, second], history_start_ts=0, start_ts=150, end_ts=250)
    assert len(signals) == 1
    assert signals[0]['event'] == e3
    assert signals[0]['cond'] == 'c3'
    assert signals[0]['signal_ts'] == 160
    assert signals[0]['target_size'] == 7.0


def test_build_requests_uses_fixed_size_same_side_and_causal_delay():
    event = 'highest-temperature-in-alpha-on-october-27-2026'
    signal = {
        'event': event, 'cond': 'c1', 'side': 'no', 'signal_price': 0.73,
        'signal_ts': 1000.0, 'target_size': 23.0, 'tx': '0xabc',
        'role': 'maker',
    }
    markets = {event: [{'idx': 0, 'conditionId': 'c1'}]}
    requests = event_copy.build_requests(
        [signal], markets, delay_seconds=30.0, fixed_size=5.0)
    assert len(requests) == 1
    row = requests[0]
    assert row['cond'] == 'c1'
    assert row['side'] == 'no'
    assert row['target_size'] == 5.0
    assert row['source_target_size'] == 23.0
    assert row['exec_ts'] == 1030.0
    assert row['markets'] == markets[event]


def test_evaluate_shares_displayed_depth_and_applies_slippage_cap(tmp_path):
    books = tmp_path / 'books.jsonl'
    book_rows = [
        {'ts': 40, 'cond': 'c1', 'tick': 0.01,
         'yes_bid': .19, 'yes_ask': .20, 'yes_bid_sz': 10, 'yes_ask_sz': 3,
         'no_bid': .79, 'no_ask': .80, 'no_bid_sz': 3, 'no_ask_sz': 10},
        {'ts': 40, 'cond': 'c2', 'tick': 0.01,
         'yes_bid': .19, 'yes_ask': .20, 'yes_bid_sz': 10, 'yes_ask_sz': 10,
         'no_bid': .79, 'no_ask': .80, 'no_bid_sz': 10, 'no_ask_sz': 10},
    ]
    books.write_text(''.join(json.dumps(row) + '\n' for row in book_rows))
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    markets = [{'idx': 0, 'conditionId': 'c1'}]
    requests = [
        {'event': 'e1', 'cond': 'c1', 'side': 'yes', 'signal_price': .20,
         'signal_ts': 10, 'exec_ts': 40, 'target_size': 5, 'markets': markets,
         'source_order_hash': 'a'},
        {'event': 'e1', 'cond': 'c1', 'side': 'yes', 'signal_price': .20,
         'signal_ts': 11, 'exec_ts': 40, 'target_size': 5, 'markets': markets,
         'source_order_hash': 'b'},
        {'event': 'e2', 'cond': 'c2', 'side': 'yes', 'signal_price': .10,
         'signal_ts': 12, 'exec_ts': 40, 'target_size': 5,
         'markets': [{'idx': 0, 'conditionId': 'c2'}],
         'source_order_hash': 'c'},
    ]
    summary, events = event_copy.evaluate(
        requests, outcomes={'c1': True, 'c2': False},
        books_path=books, empty_books_path=empty,
        extra_ticks=1.0, max_slippage=0.01, max_book_wait=30.0,
        max_book_age=30.0, fee_per_share=0.0)
    assert summary['requests'] == 3
    assert summary['matched_requests'] == 3
    assert summary['request_coverage'] == 1.0
    assert summary['fills'] == 1
    assert summary['buy_shares'] == 3.0
    assert summary['buy_cost'] == pytest.approx(0.63)
    assert summary['merge_shares'] == 0.0
    assert summary['conversion_count'] == 0
    assert len(events) == 2


def test_verdict_uses_only_existing_data_and_economic_gates():
    base = {'coverage': .95, 'request_coverage': .5, 'fills': 100,
            'net_worst': 1.0, 'bootstrap_95_net': [.1, 2.0]}
    assert event_copy.verdict(base) == 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    assert event_copy.verdict({**base, 'coverage': .949}) == 'DATA_BLOCKED'
    assert event_copy.verdict({**base, 'request_coverage': .49}) == 'DATA_BLOCKED'
    assert event_copy.verdict({**base, 'fills': 99}) == 'DATA_BLOCKED'
    assert event_copy.verdict({**base, 'net_worst': 0}) == 'REJECTED'
    assert event_copy.verdict({**base, 'bootstrap_95_net': [-.1, 1]}) == (
        'EXPLORATORY_POSITIVE_NOT_PROMOTABLE')


def _scenario_fixture(tmp_path):
    import datetime as dt
    event = 'highest-temperature-in-alpha-on-october-27-2026'
    ts = dt.datetime(2026, 10, 27, 12, tzinfo=dt.timezone.utc).timestamp()
    activity = tmp_path / 'activity.jsonl'
    activity.write_text(json.dumps(_activity(
        event=event, cond='c1', ts=ts, side='Yes', price=.40, size=7,
        tx='0xsignal')) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': event, 'bucket': '20°C', 'conditionId': 'c1',
        'slug': event + '-20c', 'yes': 'yes-token', 'no': 'no-token',
    }]}))
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'ts': ts + 40, 'cond': 'c1', 'tick': .01,
        'yes_bid': .39, 'yes_ask': .39, 'yes_bid_sz': 10, 'yes_ask_sz': 10,
        'no_bid': .60, 'no_ask': .61, 'no_bid_sz': 10, 'no_ask_sz': 10,
    }) + '\n')
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({'c1': {'yes': True, 'no': False}}))
    orders = tmp_path / 'orders.jsonl'
    orders.write_text(json.dumps({
        'order_hash': '0xorder', 'condition': 'c1', 'role': 'maker',
        'side': 'buy', 'token': 'yes-token', 'total_shares': 5.0,
        'vwap': .40, 'first_ts': ts, 'last_ts': ts, 'txs': ['0xsignal'],
    }) + '\n')
    return {
        'activity': activity, 'universe': universe, 'books': books,
        'empty': empty, 'settled': settled, 'orders': orders,
        'event': event, 'ts': ts,
    }


def test_run_scenario_records_fixed_size_primary_control_and_fee_stress(tmp_path):
    f = _scenario_fixture(tmp_path)
    out = tmp_path / 'out'
    result = event_copy.run_scenario(
        activity_paths=[f['activity']],
        order_paths=[f['orders']],
        universe_paths=[f['universe']],
        universe_hist=None,
        books_path=f['books'], empty_books_path=f['empty'],
        settled_path=f['settled'],
        history_start_ts=f['ts'] - 3600,
        start_ts=f['ts'] - 1, end_ts=f['ts'] + 1,
        output_dir=out, fixed_size=5.0, delay_seconds=30.0,
        max_book_wait=60.0, max_book_age=60.0, extra_ticks=1.0,
        max_slippage=.01,
    )
    primary = result['primary']['summary_by_fee']['0.0000']
    assert primary['requests'] == 1
    assert primary['fills'] == 1
    assert primary['buy_shares'] == 5.0
    assert result['primary']['control_target_size']['buy_shares'] == 7.0
    assert result['signals']['roles'] == {'maker': 1}
    assert result['signals']['selected'] == 1
    selected = [json.loads(line) for line in (out / 'selected_signals.jsonl').read_text().splitlines()]
    assert selected[0]['target_size'] == 5.0
    assert selected[0]['source_target_size'] == 7.0
    assert selected[0]['role'] == 'maker'


def test_independent_audit_recomputes_and_detects_selected_signal_tampering(tmp_path):
    import audit_target_event_first_buy as audit
    f = _scenario_fixture(tmp_path)
    out = tmp_path / 'out'
    event_copy.run_scenario(
        activity_paths=[f['activity']], order_paths=[f['orders']],
        universe_paths=[f['universe']], universe_hist=None,
        books_path=f['books'], empty_books_path=f['empty'],
        settled_path=f['settled'], history_start_ts=f['ts'] - 3600,
        start_ts=f['ts'] - 1, end_ts=f['ts'] + 1, output_dir=out,
        fixed_size=5.0, delay_seconds=30.0, max_book_wait=60.0,
        max_book_age=60.0, extra_ticks=1.0, max_slippage=.01)
    ok = audit.audit_scenario(out)
    assert ok['ok'] is True
    signals = [json.loads(line) for line in (out / 'selected_signals.jsonl').read_text().splitlines()]
    signals[0]['target_size'] = 6.0
    (out / 'selected_signals.jsonl').write_text(json.dumps(signals[0]) + '\n')
    bad = audit.audit_scenario(out)
    assert bad['ok'] is False
    assert bad['checks']['fixed_size'] is False


def test_cli_runs_one_scenario(tmp_path):
    f = _scenario_fixture(tmp_path)
    out = tmp_path / 'cli-out'
    rc = event_copy.main([
        '--activity', str(f['activity']),
        '--orders', str(f['orders']),
        '--universe', str(f['universe']),
        '--books', str(f['books']),
        '--empty-books', str(f['empty']),
        '--settled', str(f['settled']),
        '--history-start', '2026-10-27T00:00:00Z',
        '--start', '2026-10-27T00:00:00Z',
        '--end', '2026-10-27T23:59:59Z',
        '--output-dir', str(out),
        '--fixed-size', '5',
        '--delay-seconds', '30',
        '--max-book-wait', '60',
        '--max-book-age', '60',
    ])
    assert rc == 0
    assert (out / 'result.json').is_file()
    assert (out / 'selected_signals.jsonl').is_file()
