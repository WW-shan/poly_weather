#!/usr/bin/env python3
"""Focused tests for the independent live cheap-YES copy audit."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_target_live_cheap_yes_copy as audit


def _activity_row(*, ts, price=.12, size=8.0, side='YES', tx='0x1', cond='c1'):
    return {
        'proxyWallet': audit.TARGET_WALLET,
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': side,
        'price': price,
        'size': size,
        'timestamp': ts,
        'transactionHash': tx,
        'conditionId': cond,
        'asset': 'asset-' + cond,
        'eventSlug': 'highest-temperature-in-test-on-november-1-2026',
    }


def test_source_signals_applies_strict_live_filters_and_dedupes(tmp_path):
    start = dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc).timestamp()
    end = start + 3600
    rows = [
        _activity_row(ts=start + 10, tx='0xkeep'),
        _activity_row(ts=start + 10, tx='0xkeep'),
        _activity_row(ts=start + 20, price=.30, tx='0xprice'),
        _activity_row(ts=start + 30, size=5.0, tx='0xsize'),
        _activity_row(ts=start + 40, side='NO', tx='0xside'),
        _activity_row(ts=start - 1, tx='0xbefore'),
        _activity_row(ts=end + 1, tx='0xafter'),
    ]
    path = tmp_path / 'activity.jsonl'
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    got = audit._source_signals([path], start_ts=start, end_ts=end)
    assert len(got) == 1
    assert got[0]['tx'] == '0xkeep'
    assert got[0]['target_size'] == 8.0


def test_event_economics_charges_fills_and_zero_marks_unresolved():
    event = {
        'fills_detail': [
            {'cond': 'winner', 'side': 'yes', 'size': 10.0, 'price': .20},
            {'cond': 'unknown', 'side': 'yes', 'size': 5.0, 'price': .10},
        ],
    }
    got = audit._event_economics(event, {'winner': True})
    assert got['buy_shares'] == 15.0
    assert got['buy_cost'] == 2.5
    assert got['payout'] == 10.0
    assert got['net_worst'] == 7.5
    assert got['settlement_conditions'] == 2
    assert got['resolved_conditions'] == 1


def test_expected_verdict_reuses_data_and_economic_gates():
    base = {
        'coverage': .96,
        'request_coverage': .60,
        'fills': 100,
        'net_worst': 1.0,
        'bootstrap_95_net': [.1, .2],
    }
    assert audit._expected_verdict(base) == 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    assert audit._expected_verdict({**base, 'coverage': .949}) == 'DATA_BLOCKED'
    assert audit._expected_verdict({**base, 'fills': 99}) == 'DATA_BLOCKED'
    assert audit._expected_verdict({**base, 'net_worst': 0}) == 'REJECTED'
    assert audit._expected_verdict(
        {**base, 'bootstrap_95_net': [-.1, .2]}
    ) == 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'


def test_effective_outcomes_hash_ignores_untraded_conditions():
    events = [{'fills_detail': [{'cond': 'c1', 'side': 'yes', 'size': 1.0}]}]
    outcomes = {'c1': True, 'not_traded': False}
    got = audit._effective_outcomes_sha256(outcomes, events)
    assert got == audit.pmlib.canonical_json_sha256({'c1': True})


def test_audit_end_to_end_reconciles_request_count(tmp_path):
    import target_live_cheap_yes_copy as live

    signal_ts = dt.datetime(2026, 11, 1, 12, tzinfo=dt.timezone.utc).timestamp()
    activity = tmp_path / 'activity.jsonl'
    activity.write_text(json.dumps(_activity_row(ts=signal_ts)) + '\n')
    universe = tmp_path / 'universe.json'
    universe.write_text(json.dumps({'rows': [{
        'event': 'highest-temperature-in-test-on-november-1-2026',
        'bucket': '60-61F',
        'conditionId': 'c1',
        'slug': 'highest-temperature-in-test-on-november-1-2026-60-61f',
        'yes': 'asset-c1',
        'no': 'no-asset-c1',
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
    outcomes.write_text(json.dumps({'c1': True}))
    out = tmp_path / 'out'
    live.run(
        activity_paths=[activity], universe_paths=[universe],
        universe_hist=None, books_path=books, empty_books_path=empty,
        outcomes_path=outcomes, start_ts=signal_ts - 1,
        end_ts=signal_ts + 1, output_dir=out)
    doc = audit.audit_scenario(out)
    assert doc['ok'] is True, doc['checks']
    assert doc['checks']['recomputed_requests'] is True


def test_market_metadata_audit_distinguishes_missing_condition_from_mismatch():
    rows = [
        {'event': 'e1', 'cond': 'missing', 'asset': 'a1'},
        {'event': 'e1', 'cond': 'ok', 'asset': 'a2'},
        {'event': 'e1', 'cond': 'wrong', 'asset': 'a3'},
    ]
    markets = {'e1': [
        {'conditionId': 'ok', 'yes': 'a2'},
        {'conditionId': 'wrong', 'yes': 'different'},
    ]}
    got = audit._market_metadata_audit(rows, markets)
    assert got == {
        'mismatched_assets': 1,
        'unmapped_conditions': 1,
        'unmapped_condition_keys': [('e1', 'missing')],
    }
