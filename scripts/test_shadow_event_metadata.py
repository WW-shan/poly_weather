#!/usr/bin/env python3
"""Focused regressions for self-describing shadow ledger events."""
import io
import json
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow


SLUG = 'highest-temperature-in-x-on-october-13-2026-20c'
END = '2026-10-13T20:00:00Z'
COND = '0xmeta'


def event_rows(stream):
    return [json.loads(line) for line in stream.getvalue().splitlines() if line]


def state_with_position(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0):
    return {
        'cash': 100.0, 'realized': 0.0, 'merged_sets': 0.0,
        'positions': {COND: dict(
            yes=yes, no=no, yes_cost=yes_cost, no_cost=no_cost,
            slug=SLUG, end=END)},
        'intervals': [], 'recent_keys': [], 'processed_prints': [],
        'pending_prints': [], 'fills_count': 0, '_books_last': {},
        '_end': {COND: END}, '_amap': {},
    }


def test_fill_event_carries_slug_and_end(monkeypatch):
    old = dict(shadow.CFG)
    try:
        shadow.CFG.clear()
        shadow.CFG.update(dict(min_edge=0.01, max_exposure=1000.0,
                               max_event_exposure=None, max_city_exposure=None,
                               max_residual_exposure=None, queue=False))
        st = state_with_position()
        st['positions'] = {}
        st['_books_last'] = {COND: {'slug': SLUG}}
        st['_amap'] = {'yes-token': (COND, 'yes')}
        st['intervals'] = [dict(cond=COND, leg='no', price=0.90, size=10.0,
                                remaining=10.0, t0=100, t1=None)]
        stream = io.StringIO()
        fills = shadow.process_prints(
            [dict(ts=150, side='BUY', asset='yes-token', price=0.10,
                  size=6.0)], st, stream, now=150)
        assert len(fills) == 1
        row = event_rows(stream)[0]
        assert row['ev'] == 'fill'
        assert row['slug'] == SLUG
        assert row['end'] == END
    finally:
        shadow.CFG.clear()
        shadow.CFG.update(old)


def test_merge_complete_flatten_and_settle_events_carry_metadata():
    stream = io.StringIO()
    st = state_with_position(yes=5.0, no=5.0, yes_cost=2.0, no_cost=2.5)
    shadow.do_merges(st, stream)

    st = state_with_position(no=5.0, no_cost=2.5)
    shadow.complete_naked(
        st, stream, {COND: dict(yes_ask=0.40, yes_ask_sz=5.0)},
        dict(complete_naked=True, complete_min_edge=0.01, min_edge=0.01),
        now=200)

    st = state_with_position(no=5.0, no_cost=2.5)
    shadow.flatten_naked(
        st, stream, {COND: dict(no_bid=0.40)},
        dict(flatten_naked=True, flatten_min=0.0, flatten_grace=0.0),
        now=300)

    st = state_with_position(yes=5.0, yes_cost=2.0)
    shadow._book_settle(st, stream, COND, {'yes': True, 'no': False})

    rows = event_rows(stream)
    assert [row['ev'] for row in rows] == [
        'merge', 'complete', 'flatten', 'settle']
    for row in rows:
        assert row['slug'] == SLUG, row
        assert row['end'] == END, row


def test_settle_event_commits_raw_clob_market_response():
    stream = io.StringIO()
    st = state_with_position(yes=5.0, yes_cost=2.0)
    raw = dict(
        conditionId=COND, closed=True, endDate=END,
        tokens=[dict(outcome='Yes', winner=True),
                dict(outcome='No', winner=False)])
    shadow._book_settle(
        st, stream, COND, {'yes': True, 'no': False}, raw_market=raw)
    row = event_rows(stream)[0]
    assert row['resolution_provenance'] == 'clob_market_response'
    assert row['resolution_raw_market'] == raw
    assert row['resolution_raw_market_sha256'] == (
        shadow.pmlib.canonical_json_sha256(raw))
    assert row['resolution_sha256'] == shadow._resolution_sha256(
        COND, True, False, 'polymarket_clob_markets', end=END,
        raw_market_sha256=row['resolution_raw_market_sha256'])
    assert row['end'] == END


def test_complete_naked_uses_book_metadata_when_position_has_none():
    stream = io.StringIO()
    st = state_with_position(no=5.0, no_cost=2.5)
    del st['positions'][COND]['slug']
    del st['positions'][COND]['end']
    st['_end'] = {}
    shadow.complete_naked(
        st, stream, {COND: dict(yes_ask=0.40, yes_ask_sz=5.0,
                                slug=SLUG, end=END)},
        dict(complete_naked=True, complete_min_edge=0.01, min_edge=0.01),
        now=200)
    row = event_rows(stream)[0]
    assert row['slug'] == SLUG
    assert row['end'] == END


def test_flatten_uses_book_metadata_when_position_has_none():
    stream = io.StringIO()
    st = state_with_position(yes=5.0, yes_cost=2.5)
    del st['positions'][COND]['slug']
    del st['positions'][COND]['end']
    st['_end'] = {}
    shadow.flatten_naked(
        st, stream, {COND: dict(yes_bid=0.40, slug=SLUG, end=END)},
        dict(flatten_naked=True, flatten_min=0.0, flatten_grace=0.0),
        now=300)
    row = event_rows(stream)[0]
    assert row['slug'] == SLUG
    assert row['end'] == END


def test_save_state_records_quote_peak_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, 'SHADOW', str(tmp_path))
    st = state_with_position(no=5.0, no_cost=2.5)
    st['cycle'] = 7
    st['last_cycle_ts'] = 200
    st['intervals'] = [
        dict(cond=COND, leg='yes', price=0.4, size=5.0, remaining=5.0,
             t0=150, t1=None),
        dict(cond=COND, leg='no', price=0.6, size=5.0, remaining=5.0,
             t0=100, t1=150),
    ]
    shadow.save_state(st)
    saved = json.loads((tmp_path / 'state.json').read_text())
    audit = saved['quote_audit']
    assert audit['version'] == 1
    assert audit['cycles'] == 7
    assert audit['peak_quotes'] == 1
    assert audit['peak_quoted_cost'] == pytest.approx(2.0)
    assert audit['peak_open_exposure'] == pytest.approx(4.5)
    assert audit['peak_residual_exposure'] == pytest.approx(0.0)
    assert audit['peak_city_cost'] == pytest.approx(4.5)
    assert audit['peak_event_cost'] == pytest.approx(4.5)
    records = [json.loads(line) for line in (
        tmp_path / 'quote_audit.jsonl').read_text().splitlines()]
    assert len(records) == 1
    assert records[0]['prev_sha256'] == shadow.QUOTE_AUDIT_GENESIS_SHA256
    assert len(records[0]['record_sha256']) == 64
    assert audit['last_event_sha256'] == records[0]['record_sha256']


def test_quote_audit_counts_conditions_not_ladder_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, 'SHADOW', str(tmp_path))
    st = state_with_position()
    st['positions'] = {}
    st['cycle'] = 3
    st['last_cycle_ts'] = 200
    st['intervals'] = [
        dict(cond=COND, leg='yes', price=price, size=5.0,
             remaining=5.0, t0=150, t1=None)
        for price in (0.30, 0.35, 0.40)
    ]
    shadow.save_state(st)
    saved = json.loads((tmp_path / 'state.json').read_text())
    assert saved['quote_audit']['peak_quotes'] == 1


if __name__ == '__main__':
    raise SystemExit('run with pytest')
