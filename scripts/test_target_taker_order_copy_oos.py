#!/usr/bin/env python3
"""Tests for the causal fresh-cheap taker-order copy audit."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import target_taker_order_copy_oos as audit


def _utc_ts(text):
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def _order(*, ts, role, cond='c1', token='y1', size=5.0, price=0.2, tx='0x1',
           block=None, log=None):
    row = {
        'order_hash': f'0x{role}{ts}{tx}',
        'condition': cond,
        'token': token,
        'role': role,
        'side': 'buy',
        'total_shares': size,
        'vwap': price,
        'first_ts': ts,
        'last_ts': ts,
        'txs': [tx],
    }
    if block is not None:
        row['_block_number'] = block
    if log is not None:
        row['_log_index'] = log
    return row



def test_unfiltered_cheap_yes_requires_target_taker_yes_and_strict_price():
    base = {'role': 'taker', '_leg': 'yes', '_vwap': .29, '_fresh_any': False}
    assert audit.is_unfiltered_cheap_yes(base, max_price=.30) is True
    assert audit.is_unfiltered_cheap_yes(
        {**base, 'role': 'maker'}, max_price=.30) is False
    assert audit.is_unfiltered_cheap_yes(
        {**base, '_leg': 'no'}, max_price=.30) is False
    assert audit.is_unfiltered_cheap_yes(
        {**base, '_vwap': .30}, max_price=.30) is False


def test_effective_outcomes_hash_uses_only_resolved_traded_conditions():
    events = [{
        'fills_detail': [
            {'cond': 'C1'},
            {'cond': 'c2'},
            {'cond': 'c3'},
        ],
    }]
    outcomes = {'c1': True, 'c2': False, 'c4': True}
    expected = {'c1': True, 'c2': False}
    assert audit.effective_outcomes(outcomes, events) == expected
    assert audit.effective_outcomes_sha256(outcomes, events) == (
        pmlib.canonical_json_sha256(expected))


def test_load_target_orders_maps_event_and_leg(tmp_path):
    orders = tmp_path / 'orders.jsonl'
    orders.write_text(json.dumps(_order(
        ts=_utc_ts('2026-10-27T12:00:00Z'), role='taker')) + '\n')
    got = audit.load_target_orders(
        orders,
        condition_events={'c1': 'highest-temperature-in-test-on-october-27-2026'},
        asset_map={'y1': ('c1', 'yes')},
        start_date='2026-10-27',
        end_date='2026-11-03',
    )
    assert len(got) == 1
    assert got[0]['_event'] == 'highest-temperature-in-test-on-october-27-2026'
    assert got[0]['_date'] == '2026-10-27'
    assert got[0]['_signal_date'] == '2026-10-27'
    assert got[0]['_event_date'] == '2026-10-27'
    assert got[0]['_leg'] == 'yes'


def test_load_target_orders_filters_by_signal_date_not_event_date(tmp_path):
    orders = tmp_path / 'orders.jsonl'
    rows = [
        _order(ts=_utc_ts('2026-10-31T12:00:00Z'), role='taker',
               cond='c1', token='y1', tx='a'),
        _order(ts=_utc_ts('2026-11-04T12:00:00Z'), role='taker',
               cond='c2', token='y2', tx='b'),
    ]
    orders.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    got = audit.load_target_orders(
        orders,
        condition_events={
            'c1': 'highest-temperature-in-test-on-november-4-2026',
            'c2': 'highest-temperature-in-test-on-october-31-2026',
        },
        asset_map={'y1': ('c1', 'yes'), 'y2': ('c2', 'yes')},
        start_date='2026-10-31', end_date='2026-10-31',
    )
    assert [row['order_hash'] for row in got] == [rows[0]['order_hash']]
    assert got[0]['_signal_date'] == '2026-10-31'
    assert got[0]['_event_date'] == '2026-11-04'


def test_load_target_orders_reports_filter_counts(tmp_path):
    orders = tmp_path / 'orders.jsonl'
    rows = [
        _order(ts=_utc_ts('2026-10-27T12:00:00Z'), role='taker',
               cond='c1', token='y1', tx='valid'),
        _order(ts=_utc_ts('2026-10-27T12:00:00Z'), role='taker',
               cond='missing', token='y1', tx='no-event'),
        _order(ts=None, role='taker', cond='c1', token='y1', tx='no-ts'),
        _order(ts=_utc_ts('2026-10-27T12:00:00Z'), role='taker',
               cond='c1', token='unknown', tx='no-leg'),
        _order(ts=_utc_ts('2026-10-27T12:00:00Z'), role='taker',
               cond='c1', token='other-leg', tx='mismatch'),
        _order(ts=_utc_ts('2026-10-27T12:00:00Z'), role='taker',
               cond='c1', token='y1', tx='sell'),
        _order(ts=_utc_ts('2026-11-04T12:00:00Z'), role='taker',
               cond='c1', token='y1', tx='outside'),
    ]
    next(row for row in rows if row['txs'] == ['sell'])['side'] = 'sell'
    payload = ''.join(json.dumps(row) + '\n' for row in rows)
    payload += '{not-json}\n'
    orders.write_text(payload, encoding='utf-8')
    stats = {}
    got = audit.load_target_orders(
        orders,
        condition_events={'c1': 'highest-temperature-in-test-on-october-27-2026'},
        asset_map={'y1': ('c1', 'yes'), 'other-leg': ('c2', 'yes')},
        start_date='2026-10-27', end_date='2026-11-03', stats=stats)
    assert len(got) == 1
    assert stats == {
        'raw_rows': 8,
        'invalid_json': 1,
        'non_object': 0,
        'no_event': 1,
        'no_signal_date': 1,
        'no_asset_leg': 1,
        'asset_condition_mismatch': 1,
        'non_buy_side': 1,
        'outside_signal_window': 1,
        'admitted': 1,
        'raw_taker_rows': 7,
        'admitted_taker_rows': 1,
    }


def test_fresh_taker_requires_no_prior_maker_in_condition_window():
    rows = [
        _order(ts=100, role='maker', token='y1'),
        _order(ts=200, role='taker', token='y1'),
        _order(ts=300, role='maker', cond='c2', token='y2'),
        _order(ts=400, role='taker', cond='c2', token='y2'),
        _order(ts=500, role='maker', cond='c3', token='y3'),
        _order(ts=4200, role='taker', cond='c3', token='y3'),
        _order(ts=5000, role='taker', cond='c4', token='y4'),
    ]
    for row in rows:
        row['_leg'] = 'yes'
        row['_event'] = 'event'
        row['_date'] = '2026-10-27'
    fresh = audit.fresh_taker_orders(rows, window_seconds=3600)
    # c1 and c2 have a prior maker in-window; c3 is outside 1h; c4 has none.
    assert [row['condition'] for row in fresh] == ['c3', 'c4']


def test_same_timestamp_without_chain_position_is_ambiguous_and_excluded():
    rows = [
        _order(ts=100, role='taker', token='y1'),
        _order(ts=100, role='maker', token='y1'),
    ]
    for row in rows:
        row['_leg'] = 'yes'
        row['_event'] = 'event'
        row['_date'] = '2026-10-27'
    annotated = audit.annotate_taker_context(rows, window_seconds=3600)
    assert annotated[0]['_ambiguous_same_maker']
    assert not annotated[0]['_fresh_any']


def test_same_timestamp_uses_block_and_log_order_not_order_hash():
    rows = [
        # Maker is before taker in the same block despite a hash that sorts later.
        _order(ts=100, role='maker', cond='c1', token='y1', tx='a',
               block=100, log=1),
        _order(ts=100, role='taker', cond='c1', token='y1', tx='b',
               block=100, log=2),
        # Maker is after taker in the same block; hash sorting must not matter.
        _order(ts=200, role='maker', cond='c2', token='y2', tx='c',
               block=101, log=9),
        _order(ts=200, role='taker', cond='c2', token='y2', tx='d',
               block=101, log=8),
        # Different block: maker after the taker is not prior.
        _order(ts=300, role='maker', cond='c3', token='y3', tx='e',
               block=103, log=1),
        _order(ts=300, role='taker', cond='c3', token='y3', tx='f',
               block=102, log=9),
    ]
    for row in rows:
        row['_leg'] = 'yes'
        row['_event'] = 'event'
        row['_date'] = '2026-10-27'
    fresh = audit.fresh_taker_orders(rows, window_seconds=3600)
    assert [row['condition'] for row in fresh] == ['c2', 'c3']


def test_fresh_window_boundary_is_inclusive():
    rows = [
        _order(ts=100, role='maker', cond='c1', token='y1'),
        _order(ts=3700, role='taker', cond='c1', token='y1'),
        _order(ts=5000, role='maker', cond='c2', token='y2'),
        _order(ts=8601, role='taker', cond='c2', token='y2'),
    ]
    for row in rows:
        row['_leg'] = 'yes'
        row['_event'] = 'event'
        row['_date'] = '2026-10-27'
    fresh = audit.fresh_taker_orders(rows, window_seconds=3600)
    assert [row['condition'] for row in fresh] == ['c2']


def test_prior_maker_different_leg_is_not_fresh():
    rows = [
        _order(ts=100, role='maker', cond='c1', token='y1'),
        _order(ts=200, role='taker', cond='c1', token='n1'),
    ]
    rows[0]['_leg'] = 'yes'
    rows[1]['_leg'] = 'no'
    for row in rows:
        row['_event'] = 'event'
        row['_date'] = '2026-10-27'
    annotated = audit.annotate_taker_context(rows, window_seconds=3600)
    assert annotated[0]['_prior_opp_maker']
    assert not annotated[0]['_fresh_any']


def test_load_order_positions_uses_earliest_target_fill(tmp_path):
    fills = tmp_path / 'fills.jsonl'
    payloads = [
        {'order_hash': '0xabc', 'block_number': 20, 'log_index': 5,
         'target_order': True},
        {'order_hash': '0xabc', 'block_number': 10, 'log_index': 9,
         'target_order': True},
        {'order_hash': '0xdef', 'block_number': 1, 'log_index': 1,
         'target_order': False},
        {'order_hash': '0xabc', 'block_number': None, 'log_index': 7,
         'target_order': True},
    ]
    fills.write_text('\n'.join(json.dumps(row) for row in payloads) + '\n')
    assert audit.load_order_positions(fills) == {'0xabc': (10, 9)}


def test_run_keeps_takers_without_settlement_outcomes(monkeypatch, tmp_path):
    orders = tmp_path / 'orders.jsonl'
    fills = tmp_path / 'fills.jsonl'
    settled = tmp_path / 'settled.json'
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'empty.jsonl'
    activity = tmp_path / 'activity.jsonl'
    universe = tmp_path / 'universe.json'
    hist = tmp_path / 'universe_hist.jsonl'
    for path in (orders, fills, books, empty, activity, hist):
        path.write_text('', encoding='utf-8')
    settled.write_text('{}', encoding='utf-8')
    universe.write_text('[]', encoding='utf-8')
    row = _order(ts=100, role='taker', size=5.0, price=0.2)
    row.update(_event='event', _leg='yes', _date='2026-11-04',
               _signal_date='2026-11-04', _event_date='2026-11-04',
               _fresh_any=True, _prior_same_maker=False,
               _prior_opp_maker=False, _ambiguous_same_maker=False,
               _ambiguous_opp_maker=False)
    monkeypatch.setattr(audit, 'load_condition_events', lambda *_: {'c1': 'event'})
    monkeypatch.setattr(audit.fm, 'asset_map', lambda *_, **__: {'y1': ('c1', 'yes')})
    monkeypatch.setattr(audit.tfc, 'load_outcomes', lambda *_: {})
    monkeypatch.setattr(audit, 'load_target_orders', lambda *_, **__: [row])
    monkeypatch.setattr(audit, 'annotate_taker_context', lambda rows, **_: list(rows))
    monkeypatch.setattr(audit.fb, 'load_markets', lambda *_, **__: {
        'event': [{'conditionId': 'c1', 'idx': 0}]})
    def attach_books(rows, *_, **__):
        return [dict(r, book={
            'cond': 'c1', 'ts': 130, 'tick': .01,
            'yes_bid': .19, 'yes_ask': .20,
            'yes_bid_sz': 10, 'yes_ask_sz': 10,
            'no_bid': .79, 'no_ask': .80,
            'no_bid_sz': 10, 'no_ask_sz': 10,
        }, book_ts=130, book_wait=0, book_selection='first_after')
                for r in rows]
    monkeypatch.setattr(audit.tfc, 'load_book_at_requests', attach_books)
    result = audit.run(
        orders_path=orders, fills_path=fills, activity_paths=[activity],
        books_path=books, empty_books_path=empty, settled_path=settled,
        universe_paths=[universe], universe_hist=hist,
        start_date='2026-11-04', end_date='2026-11-04',
        output_dir=tmp_path / 'out', fees=(0.0,), thresholds=(0.30,))
    assert result['context_counts']['all_taker'] == 1
    assert result['sample']['taker_orders_with_outcomes'] == 0
    assert result['sample']['effective_outcomes_sha256'] == (
        pmlib.canonical_json_sha256({}))
    assert result['controls']['all_taker']['summary']['requests'] == 1
    assert result['controls']['all_taker']['summary']['verdict'] == 'DATA_BLOCKED'
    assert result['controls']['cheap_yes_no_freshness']['summary']['requests'] == 1
    assert result['controls']['cheap_yes_no_freshness']['summary']['fills'] == 1
    assert result['unfiltered']['summary']['requests'] == 1
    assert result['unfiltered']['summary']['fills'] == 1
    assert (tmp_path / 'out' / 'selected_signals_unfiltered.jsonl').is_file()
    assert '2026-11-04' in result['primary']['date_summaries']


def test_build_requests_skips_non_buy_orders():
    row = _order(ts=1000, role='taker', size=8.0, price=0.2)
    row.update(_event='event', _leg='yes', side='sell')
    assert audit.build_requests(
        [row], {'event': [{'conditionId': 'c1'}]}, delay_seconds=5) == []


def test_build_requests_preserves_side_size_price_and_delay():
    row = _order(ts=1000, role='taker', size=8.0, price=0.2)
    row.update(_event='event', _leg='no', _signal_date='2026-10-27',
               _event_date='2026-10-27')
    markets = {'event': [{'conditionId': 'c1', 'idx': 0}]}
    req = audit.build_requests([row], markets, delay_seconds=30.0)
    assert len(req) == 1
    assert req[0]['side'] == 'no'
    assert req[0]['target_size'] == 8.0
    assert req[0]['signal_price'] == 0.2
    assert req[0]['signal_ts'] == 1000
    assert req[0]['exec_ts'] == 1030
    assert req[0]['markets'] == markets['event']
    assert req[0]['source_role'] == 'taker'
    assert req[0]['_signal_date'] == '2026-10-27'
    assert req[0]['_event_date'] == '2026-10-27'


def test_dedupe_requests_aggregates_same_tx_condition_side():
    rows = [
        _order(ts=100, role='taker', size=5.0, price=0.2, tx='0xabc'),
        _order(ts=120, role='taker', size=7.0, price=0.4, tx='0xabc'),
        _order(ts=130, role='taker', size=3.0, price=0.3, tx='0xdef'),
    ]
    for row in rows:
        row.update(_event='event', _leg='yes')
    req = audit.build_requests(rows, {'event': [{'conditionId': 'c1'}]}, delay_seconds=30)
    got = audit.dedupe_requests(req)
    assert len(got) == 2
    first = [x for x in got if x['tx'] == '0xabc'][0]
    assert first['target_size'] == 12.0
    assert first['exec_ts'] == 130
    assert abs(first['signal_price'] - (5*.2 + 7*.4)/12) < 1e-12


def test_temporal_split_is_derived_from_sample_window():
    assert audit.temporal_split('2026-10-27', '2026-11-03') == (
        ('development', '2026-10-27', '2026-10-30'),
        ('post_hoc_oos', '2026-10-31', '2026-11-03'),
    )
    assert audit.temporal_split('2026-10-14', '2026-10-26') == (
        ('development', '2026-10-14', '2026-10-20'),
        ('post_hoc_oos', '2026-10-21', '2026-10-26'),
    )
