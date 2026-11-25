#!/usr/bin/env python3
"""Tests for the first-buy copy OOS harness."""
import json
import pytest
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_first_buy_copy_oos as fb


def _activity(cond, ts, price=0.4, size=5.0):
    return {
        'proxyWallet': fb.TARGET_WALLET,
        'eventSlug': 'highest-temperature-in-test-on-october-26-2026',
        'event': 'highest-temperature-in-test-on-october-26-2026',
        'conditionId': cond,
        'asset': f'asset-{cond}',
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': 'Yes',
        'timestamp': ts,
        'price': price,
        'size': size,
        'transactionHash': f'0x{cond}{ts}',
        'slug': 'highest-temperature-in-test-on-october-26-2026-yes',
    }


def test_collect_first_buys_dedupes_and_keeps_earliest(tmp_path):
    event = 'highest-temperature-in-test-on-october-26-2026'
    markets = {event: [{'idx': 0, 'conditionId': 'a'}]}
    rows = [
        _activity('a', 200, price=0.5),
        _activity('a', 100, price=0.4),
        _activity('a', 100, price=0.4),
    ]
    first = tmp_path / 'first.jsonl'
    second = tmp_path / 'second.jsonl'
    first.write_text('\n'.join(json.dumps(r) for r in rows[:2]) + '\n')
    second.write_text(json.dumps(rows[2]) + '\n')
    requests = fb.collect_first_buy_requests(
        [first, second], markets, start_date='2026-10-26',
        end_date='2026-10-26', delay_seconds=30)
    assert len(requests) == 1
    assert requests[0]['cond'] == 'a'
    assert requests[0]['signal_ts'] == 100
    assert requests[0]['exec_ts'] == 130
    assert requests[0]['markets'] == markets[event]


def test_build_markets_orders_buckets_and_assigns_indices():
    event = 'highest-temperature-in-test-on-october-26-2026'
    markets = fb.build_markets([
        {'event': event, 'bucket': '12°C', 'conditionId': 'b'},
        {'event': event, 'bucket': '10°C or below', 'conditionId': 'a'},
        {'event': event, 'bucket': '13°C or higher', 'conditionId': 'c'},
    ])
    assert [m['conditionId'] for m in markets[event]] == ['a', 'b', 'c']
    assert [m['idx'] for m in markets[event]] == [0, 1, 2]


def test_request_side_price_and_size_are_preserved(tmp_path):
    event = 'highest-temperature-in-test-on-october-26-2026'
    markets = {event: [{'idx': 0, 'conditionId': 'a'}]}
    path = tmp_path / 'activity.jsonl'
    path.write_text(json.dumps(_activity('a', 100, price=0.45, size=7)) + '\n')
    request = fb.collect_first_buy_requests(
        [path], markets, start_date='2026-10-26',
        end_date='2026-10-26', delay_seconds=60)[0]
    assert request['side'] == 'yes'
    assert request['signal_price'] == 0.45
    assert request['target_size'] == 7.0
    assert request['asset'] == 'asset-a'
    assert request['exec_ts'] == 160



def test_load_role_map_and_filter_requests_by_transaction_role(tmp_path):
    path = tmp_path / 'roles.json'
    path.write_text(json.dumps({
        'per_transaction_roles': {
            '0xa': 'maker', '0xb': 'taker', '0xc': 'both',
        }
    }))
    roles = fb.load_role_map(path)
    requests = [
        {'tx': '0xa'}, {'tx': '0xb'}, {'tx': '0xc'}, {'tx': '0xd'},
    ]
    assert roles == {'0xa': 'maker', '0xb': 'taker', '0xc': 'both'}
    assert fb.filter_requests_by_role(requests, roles, 'maker') == [{'tx': '0xa'}]
    assert fb.filter_requests_by_role(requests, roles, 'taker') == [{'tx': '0xb'}]
    assert fb.filter_requests_by_role(requests, roles, 'all') == requests
    assert fb.filter_requests_by_role(requests, roles, 'missing') == [{'tx': '0xd'}]


def test_run_propagates_first_after_book_selection(tmp_path):
    event = 'highest-temperature-in-test-on-october-26-2026'
    cond = 'a'
    activity = tmp_path / 'activity.jsonl'
    activity.write_text(json.dumps(_activity(cond, 100, price=0.4, size=5)) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': event, 'bucket': '10°C', 'conditionId': cond,
        'slug': event + '-10c', 'yes': 'yes-token', 'no': 'no-token',
    }]}))
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'ts': 160, 'cond': cond, 'tick': 0.01,
        'yes_bid': .39, 'yes_ask': .40, 'yes_bid_sz': 10,
        'yes_ask_sz': 10, 'no_bid': .59, 'no_ask': .60,
        'no_bid_sz': 10, 'no_ask_sz': 10,
    }) + '\n')
    empty = tmp_path / 'books_empty.jsonl'
    empty.write_text('')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: {'yes': True, 'no': False}}))
    out = tmp_path / 'out'
    result = fb.run(
        activity_paths=[activity], books_path=books,
        empty_books_path=empty, settled_path=settled,
        universe_paths=[universe], universe_hist=None,
        start_date='2026-10-26', end_date='2026-10-26', output_dir=out,
        book_selection='first_after', max_book_wait=60,
        status='POST_HOC_AUDIT',
    )
    assert result['status'] == 'POST_HOC_AUDIT'
    assert result['protocol']['book_selection'] == 'first_after'
    assert result['protocol']['first_buy_conditions'] == 1
    assert result['protocol']['market_scope'] == 'all target events with ladder metadata'
    assert result['protocol']['max_book_wait_seconds'] == 60.0
    assert result['select_only']['summary']['fills'] == 1
    assert result['select_only']['events'][0]['fills_detail'][0]['ts'] == 160.0


def test_load_markets_includes_lowest_temperature_for_wanted_target_event(tmp_path):
    event = 'lowest-temperature-in-test-on-october-26-2026'
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': event, 'bucket': '10°C', 'conditionId': 'a',
        'slug': event + '-10c', 'yes': 'yes-token', 'no': 'no-token',
    }]}))
    markets = fb.load_markets(
        [universe], None, wanted_events={event})
    assert [m['conditionId'] for m in markets[event]] == ['a']


def test_load_markets_dedupes_repeated_history_rows_before_build(monkeypatch, tmp_path):
    event = 'highest-temperature-in-wanted-on-october-26-2026'
    row = {'event': event, 'bucket': '10°C', 'conditionId': 'wanted',
           'slug': event + '-10c', 'yes': 'wanted-yes', 'no': 'wanted-no'}
    hist = tmp_path / 'universe_hist.jsonl'
    hist.write_text('\n'.join([
        json.dumps({'ts': 1, 'rows': [row]}),
        json.dumps({'ts': 2, 'rows': [row]}),
    ]) + '\n')
    captured = []
    def fake_build(rows):
        captured.extend(rows)
        return {event: [{'conditionId': 'wanted'}]}
    monkeypatch.setattr(fb, 'build_markets', fake_build)
    markets = fb.load_markets([], hist, wanted_events={event})
    assert list(markets) == [event]
    assert len(captured) == 1, captured


def test_build_markets_rejects_conflicting_condition_for_same_bucket():
    event = 'highest-temperature-in-test-on-october-26-2026'
    rows = [
        {'event': event, 'bucket': '10°C', 'conditionId': 'a'},
        {'event': event, 'bucket': '10°C', 'conditionId': 'b'},
    ]
    try:
        fb.build_markets(rows)
    except ValueError as exc:
        assert 'bucket' in str(exc)
    else:
        raise AssertionError('conflicting bucket mapping must fail closed')


def test_build_markets_rejects_reused_condition_across_buckets():
    event = 'highest-temperature-in-test-on-october-26-2026'
    rows = [
        {'event': event, 'bucket': '10°C', 'conditionId': 'a'},
        {'event': event, 'bucket': '11°C', 'conditionId': 'a'},
    ]
    try:
        fb.build_markets(rows)
    except ValueError as exc:
        assert 'condition' in str(exc)
    else:
        raise AssertionError('duplicate condition mapping must fail closed')


def test_collect_target_buys_keeps_each_buy_and_dedupes(tmp_path):
    event = 'highest-temperature-in-test-on-october-26-2026'
    rows = [
        _activity('a', 100, price=0.40, size=5),
        _activity('a', 200, price=0.45, size=5),
        _activity('a', 200, price=0.45, size=5),
        {**_activity('a', 250), 'type': 'MERGE'},
        {**_activity('a', 250), 'proxyWallet': '0xother'},
    ]
    path = tmp_path / 'activity.jsonl'
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    buys = fb.collect_target_buys(
        [path], start_date='2026-10-26', end_date='2026-10-26')
    assert [(row['signal_ts'], row['signal_price']) for row in buys] == [
        (100, 0.40), (200, 0.45)]
    first = fb.collect_target_first_buys(
        [path], start_date='2026-10-26', end_date='2026-10-26')
    assert [(row['signal_ts'], row['signal_price']) for row in first] == [
        (100, 0.40)]


def test_run_all_buys_copies_every_target_fill(tmp_path):
    event = 'highest-temperature-in-test-on-october-26-2026'
    cond = 'a'
    activity = tmp_path / 'activity.jsonl'
    rows = [_activity(cond, 100, price=0.40, size=5),
            _activity(cond, 200, price=0.40, size=5)]
    activity.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': event, 'bucket': '10°C', 'conditionId': cond,
        'slug': event + '-10c', 'yes': 'yes-token', 'no': 'no-token',
    }]}))
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps({
        'ts': ts, 'cond': cond, 'tick': 0.01,
        'yes_bid': .39, 'yes_ask': .40, 'yes_bid_sz': 10,
        'yes_ask_sz': 10, 'no_bid': .59, 'no_ask': .60,
        'no_bid_sz': 10, 'no_ask_sz': 10,
    }) for ts in (160, 260)) + '\n')
    empty = tmp_path / 'books_empty.jsonl'
    empty.write_text('')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: {'yes': True, 'no': False}}))
    result = fb.run(
        activity_paths=[activity], books_path=books,
        empty_books_path=empty, settled_path=settled,
        universe_paths=[universe], universe_hist=None,
        start_date='2026-10-26', end_date='2026-10-26',
        output_dir=tmp_path / 'out', book_selection='first_after',
        max_book_wait=60, request_mode='all_buys', status='POST_HOC_AUDIT',
    )
    assert result['protocol']['request_mode'] == 'all_buys'
    assert result['select_only']['summary']['requests'] == 2
    assert result['select_only']['summary']['fills'] == 2
    assert result['select_only']['summary']['buy_shares'] == pytest.approx(10.0)


def test_run_can_remove_left_truncated_first_buys_with_full_history(tmp_path):
    import datetime

    def ts(text):
        return int(datetime.datetime.fromisoformat(text).timestamp())

    event = 'highest-temperature-in-test-on-october-26-2026'
    cond_a, cond_b = 'a', 'b'
    rows = [
        _activity(cond_a, ts('2026-10-25T12:00:00+00:00'), price=.40),
        _activity(cond_a, ts('2026-10-26T12:00:00+00:00'), price=.41),
        _activity(cond_b, ts('2026-10-26T13:00:00+00:00'), price=.42),
    ]
    outside = _activity('july', ts('2026-07-01T12:00:00+00:00'), price=.5)
    outside['eventSlug'] = 'highest-temperature-in-test-on-july-01-2026'
    outside['event'] = outside['eventSlug']
    rows.append(outside)
    activity = tmp_path / 'activity.jsonl'
    activity.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [
        {'event': event, 'bucket': '10°C', 'conditionId': cond_a,
         'slug': event + '-10c', 'yes': 'yes-a', 'no': 'no-a'},
        {'event': event, 'bucket': '11°C', 'conditionId': cond_b,
         'slug': event + '-11c', 'yes': 'yes-b', 'no': 'no-b'},
    ]}))
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps(row) for row in [
        {'ts': ts('2026-10-26T12:00:30+00:00'), 'cond': cond_a,
         'tick': .01, 'yes_bid': .40, 'yes_ask': .42,
         'yes_bid_sz': 5, 'yes_ask_sz': 5, 'no_bid': .58, 'no_ask': .60,
         'no_bid_sz': 5, 'no_ask_sz': 5},
        {'ts': ts('2026-10-26T13:00:30+00:00'), 'cond': cond_b,
         'tick': .01, 'yes_bid': .41, 'yes_ask': .43,
         'yes_bid_sz': 5, 'yes_ask_sz': 5, 'no_bid': .57, 'no_ask': .59,
         'no_bid_sz': 5, 'no_ask_sz': 5},
    ]) + '\n')
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({
        cond_a: {'yes': True, 'no': False},
        cond_b: {'yes': False, 'no': True},
    }))
    result = fb.run(
        activity_paths=[activity], books_path=books,
        empty_books_path=empty, settled_path=settled,
        universe_paths=[universe], universe_hist=None,
        start_date='2026-10-26', end_date='2026-10-26',
        output_dir=tmp_path / 'out', history_start_date='2026-01-01',
        require_signal_in_window=True, book_selection='first_after',
        max_book_wait=60)
    assert result['history_audit']['history_first_buys'] == 2
    assert result['history_audit']['window_first_buys'] == 2
    assert result['history_audit']['window_first_buys_with_prior_history'] == 1
    assert result['history_audit']['true_first_signals_in_window'] == 1
    assert result['protocol']['first_buy_conditions'] == 1
    assert result['select_only']['summary']['requests'] == 1
    markdown = (tmp_path / 'out' / 'README.md').read_text()
    assert markdown.index('## First-buy history audit') < markdown.index('| scenario |')
    assert markdown.index('| scenario |') < markdown.index('| with inventory rules |')
