#!/usr/bin/env python3
"""Tests for target maker quote-topology audit."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_maker_quote_audit as audit


def _book(bid, ask, *, tick=0.001, bid_size=10, ask_size=10):
    return {
        'yes_bid': bid,
        'yes_ask': ask,
        'yes_bid_sz': bid_size,
        'yes_ask_sz': ask_size,
        'no_bid': round(1 - ask, 6),
        'no_ask': round(1 - bid, 6),
        'no_bid_sz': ask_size,
        'no_ask_sz': bid_size,
        'tick': tick,
    }


def test_classify_quote_distinguishes_maker_and_taker_positions():
    assert audit.classify_quote(.38, _book(.40, .42), 'yes')['classification'] == 'below_bid'
    assert audit.classify_quote(.40, _book(.40, .42), 'yes')['classification'] == 'at_bid'
    assert audit.classify_quote(.41, _book(.40, .42), 'yes')['classification'] == 'inside_spread'
    assert audit.classify_quote(.42, _book(.40, .42), 'yes')['classification'] == 'at_ask'
    assert audit.classify_quote(.43, _book(.40, .42), 'yes')['classification'] == 'above_ask'


def test_classify_quote_uses_the_requested_side():
    book = _book(.40, .42)
    no = audit.classify_quote(.60, book, 'no')
    assert no['classification'] == 'at_ask'
    assert no['bid'] == pytest.approx(.58)
    assert no['ask'] == pytest.approx(.60)


def test_classify_quote_fails_closed_for_missing_and_crossed_books():
    assert audit.classify_quote(.4, None, 'yes')['classification'] == 'missing_book'
    assert audit.classify_quote(
        .4, _book(.5, .4), 'yes')['classification'] == 'invalid_book'
    assert audit.classify_quote(
        .4, {'yes_bid': .4}, 'yes')['classification'] == 'missing_quote'


def test_attach_books_uses_only_causal_pre_and_post_snapshots(tmp_path):
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps(row) for row in [
        {'ts': 90, 'cond': 'c', **_book(.39, .41)},
        {'ts': 130, 'cond': 'c', **_book(.38, .40)},
    ]) + '\n')
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    requests = [{
        'event': 'e', 'cond': 'c', 'tx': '0xabc', 'side': 'yes',
        'signal_ts': 100, 'signal_price': .39, 'target_size': 5,
    }]
    out = audit.attach_books(
        requests, books, empty, pre_max_age=30, post_max_wait=45)
    assert len(out) == 1
    row = out[0]
    assert row['pre_book_ts'] == 90
    assert row['pre_book_age'] == pytest.approx(10)
    assert row['post_book_ts'] == 130
    assert row['post_book_wait'] == pytest.approx(30)
    assert row['pre_quote']['classification'] == 'at_bid'
    assert row['post_quote']['classification'] == 'inside_spread'


def test_join_roles_matches_transaction_case_insensitively():
    rows = [
        {'tx': '0xABC', 'pre_quote': {'classification': 'at_bid'}},
        {'tx': '0xdef', 'pre_quote': {'classification': 'inside_spread'}},
    ]
    joined = audit.join_roles(rows, {'0xabc': 'maker', '0xdef': 'both'})
    assert [row['role'] for row in joined] == ['maker', 'both']


def test_summarize_counts_classifications_roles_and_coverage():
    rows = [
        {'side': 'yes', 'signal_price': .4, 'role': 'maker',
         'pre_quote': {'classification': 'at_bid', 'present': True},
         'post_quote': {'classification': 'at_ask', 'present': True},
         'pre_book_age': 10, 'post_book_wait': 5},
        {'side': 'no', 'signal_price': .6, 'role': 'both',
         'pre_quote': {'classification': 'inside_spread', 'present': True},
         'post_quote': {'classification': 'missing_book', 'present': False},
         'pre_book_age': 20, 'post_book_wait': None},
    ]
    summary = audit.summarize(rows)
    assert summary['signals'] == 2
    assert summary['pre']['coverage'] == pytest.approx(1)
    assert summary['pre']['classifications']['at_bid']['count'] == 1
    assert summary['pre']['classifications']['at_bid']['share'] == pytest.approx(.5)
    assert summary['post']['coverage'] == pytest.approx(.5)
    assert summary['by_role']['maker']['pre']['at_or_below_bid_share'] == pytest.approx(1)
    assert summary['by_side']['no']['pre']['inside_spread_share'] == pytest.approx(1)


def test_run_writes_jsonl_summary_and_markdown(tmp_path):
    event = 'highest-temperature-in-test-on-october-26-2026'
    cond = '0xabc'
    activity = tmp_path / 'activity.jsonl'
    activity.write_text(json.dumps({
        'proxyWallet': audit.fb.TARGET_WALLET,
        'eventSlug': event,
        'conditionId': cond,
        'asset': 'asset-yes',
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': 'Yes',
        'timestamp': 100,
        'price': .40,
        'size': 5,
        'transactionHash': '0xfill',
    }) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': event, 'bucket': '10°C', 'conditionId': cond,
        'slug': event + '-10c', 'yes': 'asset-yes', 'no': 'asset-no',
    }]}))
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps(row) for row in [
        {'ts': 90, 'cond': cond, **_book(.40, .42)},
        {'ts': 130, 'cond': cond, **_book(.40, .42)},
    ]) + '\n')
    empty = tmp_path / 'empty.jsonl'
    empty.write_text('')
    role = tmp_path / 'role.json'
    role.write_text(json.dumps({
        'kind': 'target_order_role_audit_v1',
        'per_transaction_roles': {'0xfill': 'maker'},
    }))
    out = tmp_path / 'out'
    result = audit.run(
        activity_paths=[activity], books_path=books,
        empty_books_path=empty, universe_paths=[universe],
        universe_hist=None, role_audit_path=role,
        start_date='2026-10-26', end_date='2026-10-26',
        output_dir=out, pre_max_age=30, post_max_wait=45)
    assert result['kind'] == 'target_maker_quote_topology_audit_v1'
    assert result['sample']['mapped_first_buys'] == 1
    assert result['summary']['signals'] == 1
    assert result['summary']['pre']['classifications']['at_bid']['count'] == 1
    assert json.loads((out / 'result.json').read_text())['kind'] == result['kind']
    assert (out / 'signals.jsonl').is_file()
    assert (out / 'README.md').is_file()


def test_summarize_stratifies_by_pre_age_and_post_wait():
    rows = [
        {'side': 'yes', 'signal_price': .4, 'role': 'maker',
         'pre_quote': {'classification': 'at_bid', 'present': True},
         'post_quote': {'classification': 'at_bid', 'present': True},
         'pre_book_age': 10, 'post_book_wait': 5},
        {'side': 'yes', 'signal_price': .6, 'role': 'maker',
         'pre_quote': {'classification': 'inside_spread', 'present': True},
         'post_quote': {'classification': 'at_ask', 'present': True},
         'pre_book_age': 200, 'post_book_wait': 150},
    ]
    summary = audit.summarize(rows)
    assert summary['by_pre_age']['00_30']['signals'] == 1
    assert summary['by_pre_age']['120_300']['pre']['at_or_below_bid_share'] == 0
    assert summary['by_post_wait']['00_30']['signals'] == 1
    assert summary['by_post_wait']['120_300']['post']['at_or_above_ask_share'] == 1


def test_summarize_timing_uses_only_valid_snapshot_rows():
    rows = [
        {'side': 'yes', 'signal_price': .4, 'role': 'maker',
         'pre_quote': {'classification': 'at_bid', 'present': True},
         'post_quote': {'classification': 'at_bid', 'present': True},
         'pre_book_age': 10, 'post_book_wait': 5},
        {'side': 'yes', 'signal_price': .4, 'role': 'maker',
         'pre_quote': {'classification': 'missing_book', 'present': False},
         'post_quote': {'classification': 'missing_book', 'present': False},
         'pre_book_age': 1000, 'post_book_wait': None},
    ]
    summary = audit.summarize(rows)
    assert summary['pre']['timing_seconds']['count'] == 1
    assert summary['pre']['timing_seconds']['max'] == pytest.approx(10)
    assert summary['post']['timing_seconds']['count'] == 1
    assert summary['post']['timing_seconds']['max'] == pytest.approx(5)


def test_summarize_crosses_role_with_pre_book_age():
    rows = [
        {'side': 'yes', 'signal_price': .4, 'role': 'maker',
         'pre_quote': {'classification': 'at_bid', 'present': True},
         'post_quote': {'classification': 'at_bid', 'present': True},
         'pre_book_age': 10, 'post_book_wait': 5},
        {'side': 'yes', 'signal_price': .6, 'role': 'both',
         'pre_quote': {'classification': 'above_ask', 'present': True},
         'post_quote': {'classification': 'inside_spread', 'present': True},
         'pre_book_age': 200, 'post_book_wait': 100},
    ]
    summary = audit.summarize(rows)
    assert summary['by_role_pre_age']['maker']['00_30']['signals'] == 1
    assert summary['by_role_pre_age']['both']['120_300']['pre']['at_or_above_ask_share'] == 1
