#!/usr/bin/env python3
"""Focused regressions for the active-data scanner."""
import glob
import json
import time
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_active_data as aad


def test_raw_cache_rejects_error_and_duplicate_key(tmp_path):
    (tmp_path / 'ok.json').write_text('{"ok": 1}')
    (tmp_path / 'error.json').write_text('{"error": "No orderbook exists"}')
    (tmp_path / 'dupe.json').write_text('{"x": 1, "x": 2}')
    out = aad.scan_raw_cache(str(tmp_path))
    assert out['files'] == 3
    assert out['bad_count'] == 1
    assert out['api_error_payloads'] == 1


def test_raw_cache_rejects_invalid_json_escape(tmp_path):
    (tmp_path / 'bad-escape.json').write_text(r'{"path": "C:\Users"}')
    out = aad.scan_raw_cache(str(tmp_path))
    assert out['files'] == 1
    assert out['bad_count'] == 1
    assert out['types'] == {}


def test_trade_tape_counts_duplicate_mismatch_and_ingest_lag(tmp_path):
    path = tmp_path / 'gt.jsonl'
    rows = [
        dict(ts=10, cond='c1', asset='a1', price=0.5, size=2, side='BUY',
             wallet='w1', ingest_ts=10),
        dict(ts=10, cond='c1', asset='a1', price=0.5, size=2, side='BUY',
             wallet='w1', ingest_ts=10),
        dict(ts=11, cond='c2', asset='a1', price=0.5, size=2, side='BUY',
             wallet='w2', ingest_ts=9),
        dict(ts=12, cond='c3', asset='a3', price=1.2, size=2, side='BUY'),
    ]
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    out = aad.scan_trade_tape(str(path), {'a1': 'c1'}, 'gt')
    assert out['rows'] == 4
    assert out['duplicate_full_key'] == 1
    assert out['asset_condition_mismatch'] == 1
    assert out['negative_ingest_lag'] == 1
    assert out['invalid_fields'] == 1


def test_jsonl_tolerates_only_a_torn_final_line(tmp_path):
    path = tmp_path / 'x.jsonl'
    path.write_bytes(b'{"a": 1}\n{"torn"')
    assert [value for _, value in aad._iter_jsonl(str(path))] == [{'a': 1}]
    path.write_bytes(b'{"a": 1}\nnot-json\n')
    with pytest.raises(ValueError):
        list(aad._iter_jsonl(str(path)))


def test_jsonl_rejects_invalid_json_escape(tmp_path):
    path = tmp_path / 'bad-escape.jsonl'
    path.write_bytes(b'{"path": "C:\\Users"}\n')
    with pytest.raises(ValueError):
        list(aad._iter_jsonl(str(path)))


def test_pyes_counts_duplicate_last_write_wins(tmp_path):
    path = tmp_path / 'pyes.jsonl'
    path.write_text('\n'.join([
        '{"cond":"c","ts":1,"p":0.4}',
        '{"cond":"c","ts":1,"p":0.6}',
        '{"cond":"c","ts":2,"p":1.2}',
        '{"ts":3,"p":0.5}',
    ]) + '\n')
    out = aad.scan_pyes(str(path))
    assert out['rows'] == 4
    assert out['unique_keys'] == 2
    assert out['duplicate_keys'] == 1
    assert out['p_invalid'] == 1
    assert out['missing_cond'] == 1


def test_books_reject_crossed_and_duplicate_rows(tmp_path):
    path = tmp_path / 'books.jsonl'
    path.write_text('\n'.join([
        '{"ts":1,"cond":"c","yes_bid":0.4,"yes_ask":0.6,"no_bid":0.4,"no_ask":0.6}',
        '{"ts":1,"cond":"c","yes_bid":0.7,"yes_ask":0.6,"no_bid":0.4,"no_ask":0.6}',
    ]) + '\n')
    out = aad.scan_books(str(path))
    assert out['rows'] == 2
    assert out['duplicate_condition_ts'] == 1
    assert out['crossed_book'] == 1


def test_main_book_tape_rejects_tombstone_schema(tmp_path):
    path = tmp_path / 'books.jsonl'
    path.write_text(json.dumps(dict(
        ts=1, cond='c', slug='s', tick=0.01, empty=True,
        empty_tokens=['y'])) + '\n')
    out = aad.scan_books(str(path))
    assert out['empty_rows'] == 1
    assert out['invalid_prices'] == 1


def test_empty_book_sidecar_validates_and_deduplicates(tmp_path):
    path = tmp_path / 'books_empty.jsonl'
    row = dict(ts=1, cond='c', slug='s', tick=0.01, empty=True,
               empty_tokens=['y'])
    path.write_text('\n'.join([
        json.dumps(row),
        json.dumps(row),
        json.dumps(dict(row, ts=2, empty=False)),
        json.dumps(dict(row, ts=3, empty_tokens=[])),
        '[]',
    ]) + '\n')
    out = aad.scan_empty_books(str(path))
    assert out['rows'] == 5
    assert out['duplicate_condition_ts'] == 1
    assert out['bad_fields'] == 2
    assert out['bad_json'] == 1


def test_state_ledger_separates_decision_research_and_quarantine(tmp_path):
    decision = tmp_path / 'decision'
    research = tmp_path / 'research'
    quarantine = tmp_path / 'data/research/_quarantine_test/state'
    for path in (decision, research, quarantine):
        path.mkdir(parents=True)

    (decision / 'state.json').write_text(
        json.dumps({'started': 100, 'positions': {}}))
    (decision / 'events.jsonl').write_text('')

    (research / 'state.json').write_text(json.dumps({
        'started': 100,
        'positions': {'c1': {'yes': 2, 'no': 0}},
    }))
    fill = dict(ev='fill', ts=101, print_ts=10, cond='c1', leg='yes',
                price=0.5, size=1, cause='mint', wallet='w1', asset='a1')
    (research / 'events.jsonl').write_text(
        json.dumps(fill) + '\n' + json.dumps(fill) + '\n')

    (quarantine / 'state.json').write_text(
        json.dumps({'started': 100, 'positions': {}}))

    out = aad.scan_state_ledgers(str(decision), root=str(tmp_path))
    assert out['decision_present'] is True
    assert out['decision_clean'] is True
    assert out['by_scope']['decision']['duplicate_groups'] == 0
    assert out['by_scope']['research']['duplicate_groups'] == 1
    assert out['by_scope']['quarantine']['state_dirs_without_events'] == 1
    assert out['duplicate_groups'] == 1
    assert out['state_dirs_without_events'] == 1
    assert any(row['scope'] == 'quarantine' and row['missing_events']
               for row in out['non_clean_dirs'])


def test_missing_decision_ledger_fails_closed(tmp_path):
    out = aad.scan_state_ledgers(str(tmp_path / 'missing'), root=str(tmp_path))
    assert out['decision_present'] is False
    assert out['decision_clean'] is False


def test_paper_parity_corruption_fails_closed(tmp_path):
    path = tmp_path / 'parity.json'
    path.write_text('{"paper_state_dir": "x", "paper_state_dir": "y"}')
    with pytest.raises(ValueError):
        aad.scan_paper_parity(str(path))


def test_extra_asset_map_corruption_fails_closed(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text('{"rows": [], "rows": []}')
    with pytest.raises(ValueError):
        aad.load_extra_asset_map((str(path),))


@pytest.mark.skipif(not glob.glob('data/research/end_horizon/paper_live_parity_current_*.json'), reason='current parity snapshot absent')
def test_default_parity_is_current_when_available():
    assert os.path.basename(aad.DEFAULT_PARITY).startswith(
        'paper_live_parity_current_')


def test_non_object_jsonl_rows_are_counted_without_stopping_scan(tmp_path):
    trade = tmp_path / 'trades.jsonl'
    trade.write_text('\n'.join([
        '{"ts":1,"cond":"c","asset":"a","price":0.5,"size":1,"side":"BUY"}',
        '[]',
        '{"ts":2,"cond":"c","asset":"a","price":0.5,"size":1,"side":"BUY"}',
    ]) + '\n')
    out = aad.scan_trade_tape(str(trade), {}, 'trades')
    assert out['rows'] == 3 and out['invalid_fields'] == 1, out

    hist = tmp_path / 'hist.jsonl'
    hist.write_text('\n'.join([
        '{"ts":1,"rows":[]}',
        '[]',
        '{"ts":2,"rows":[]}',
    ]) + '\n')
    out, _ = aad.scan_universe_hist(str(hist))
    assert out['snapshots'] == 3 and out['bad_ts'] == 1, out

    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join([
        '{"ts":1,"cond":"c","yes_bid":0.4,"yes_ask":0.5,"no_bid":0.4,"no_ask":0.5}',
        '[]',
        '{"ts":2,"cond":"c","yes_bid":0.4,"yes_ask":0.5,"no_bid":0.4,"no_ask":0.5}',
    ]) + '\n')
    out = aad.scan_books(str(books))
    assert out['rows'] == 3 and out['invalid_prices'] == 1, out


def test_jsonl_rejects_old_torn_final_line(tmp_path):
    path = tmp_path / 'old.jsonl'
    path.write_bytes(b'{"a": 1}\n{"torn"')
    old = time.time() - 120
    os.utime(path, (old, old))
    with pytest.raises(ValueError):
        list(aad._iter_jsonl(str(path)))
