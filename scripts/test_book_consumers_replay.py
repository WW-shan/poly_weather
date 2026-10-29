#!/usr/bin/env python3
"""Tombstone regressions for historical book-tape consumers."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import arm_net
import backtest_fillmix as bf
import basket_replay as br
import build_mid_hist as bm
import drawdown_attribution as dd
import low_band_queue_lower as lql
import pair_maker_backtest as pm
import queue_replay as qr


def _book(ts, cond='c1', yes_bid=0.4, yes_ask=0.6,
          no_bid=0.4, no_ask=0.6, **kw):
    row = dict(ts=ts, cond=cond, yes_bid=yes_bid, yes_ask=yes_ask,
               no_bid=no_bid, no_ask=no_ask,
               yes_bid_sz=10.0, no_bid_sz=10.0,
               yes_ask_sz=10.0, no_ask_sz=10.0)
    row.update(kw)
    return row


def _tombstone(ts, cond='c1', **kw):
    return dict(ts=ts, cond=cond, empty=True, **kw)


def _write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))


def test_basket_replay_book_update_never_keeps_tombstone():
    latest = {}
    br.apply_book_update(latest, _book(100))
    assert latest['c1']['ts'] == 100

    br.apply_book_update(latest, _tombstone(200))
    assert 'c1' not in latest

    br.apply_book_update(latest, _book(300))
    assert latest['c1']['ts'] == 300
    assert latest['c1'].get('empty') is not True


def test_pair_maker_mark_map_replaces_or_clears_on_tombstone():
    # Deliberately out of order: mark_map owns chronological semantics.
    books = [
        _book(300, 'restored', yes_bid=0.5, yes_ask=0.7,
              no_bid=0.3, no_ask=0.5),
        _book(100, 'cleared', yes_bid=0.2, yes_ask=0.4,
              no_bid=0.6, no_ask=0.8),
        _book(100, 'restored', yes_bid=0.2, yes_ask=0.4,
              no_bid=0.6, no_ask=0.8),
        _tombstone(200, 'cleared'),
        _tombstone(200, 'restored'),
    ]

    marks = pm.mark_map(books)

    assert 'cleared' not in marks
    assert marks['restored'] == (0.6, 0.4)


def test_backtest_fillmix_loads_sidecar_rows(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tape = tmp_path / 'data' / 'tape'
    tape.mkdir(parents=True)
    _write_jsonl(tape / 'gt.jsonl', [])
    _write_jsonl(tape / 'trades.jsonl', [])
    _write_jsonl(tape / 'books.jsonl', [_book(100)])
    _write_jsonl(tape / 'books_empty.jsonl', [_tombstone(200)])
    monkeypatch.setattr(bf.fm, 'asset_map', lambda *a, **k: {})

    _prints, books = bf.load_since(0)

    assert [(row['ts'], row.get('empty', False)) for row in books] == [
        (100, False), (200, True)]


def test_queue_replay_fallback_snapshot_stops_at_tombstone(tmp_path):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    _write_jsonl(main, [_book(100), _book(300, yes_bid=0.55, yes_ask=0.57)])
    _write_jsonl(side, [_tombstone(200)])
    after_clear = dict(cond='c1', leg='yes', t0=250, q_bid=None, q_ask=None)
    restored = dict(cond='c1', leg='yes', t0=350, q_bid=None, q_ask=None)

    levels = qr.load_levels(
        [after_clear, restored], 0, books_path=str(main), empty_path=str(side))

    assert levels[id(after_clear)] == (None, 0.0, None, 'unknown')
    assert levels[id(restored)] == (0.55, 10.0, 0.57, 'snapshot')


def test_arm_net_latest_books_merges_sidecar_tail(tmp_path):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    _write_jsonl(main, [
        _book(100, 'cleared'),
        _book(100, 'restored'),
        _book(300, 'restored', yes_bid=0.5, yes_ask=0.7,
              no_bid=0.3, no_ask=0.5),
    ])
    _write_jsonl(side, [_tombstone(200, 'cleared'),
                        _tombstone(200, 'restored')])

    books = arm_net.latest_books(path=str(main), empty_path=str(side))

    assert set(books) == {'restored'}
    assert books['restored']['ts'] == 300


def test_build_mid_hist_resets_segment_at_tombstone():
    rows = [
        _book(1000, no_bid=0.38, no_ask=0.42),
        _book(1200, no_bid=0.39, no_ask=0.43),
        _tombstone(1300),
        _book(1400, no_bid=0.48, no_ask=0.52),
        _book(1700, no_bid=0.50, no_ask=0.52),
    ]

    hist = bm.build_history(rows, cutoff=0, step=300)

    assert hist['c1'] == [[1400, 0.5], [1700, 0.51]]
    assert bm.build_history(
        [_book(1000), _tombstone(1100)], cutoff=0, step=600) == {}


def test_drawdown_marks_tombstone_as_no_book_until_restored(tmp_path):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    _write_jsonl(main, [
        _book(100, yes_bid=0.4, yes_ask=0.6),
        _book(300, yes_bid=0.6, yes_ask=0.8),
    ])
    _write_jsonl(side, [_tombstone(200)])

    series = dd.load_series(str(main), 0, 400, {'c1'})

    assert series['c1'][1] == (200.0, None, None, None, None)
    assert dd.latest(series, 'c1', 250) is None
    mark = dd.mark_for(series, 'c1', 250, book_age=300)
    assert mark == dict(mid=0.5, stale_mid=None, fresh=False,
                        book_ts=None, age=None)
    assert dd.latest(series, 'c1', 350)[1] == 0.6


def test_low_band_last_book_stops_at_tombstone(tmp_path):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    _write_jsonl(main, [
        _book(100, no_bid=0.80, no_ask=0.82),
        _book(300, no_bid=0.84, no_ask=0.86),
    ])
    _write_jsonl(side, [_tombstone(200)])

    series = lql.load_books(str(main), {'c1'})

    assert lql.last_book(series, 'c1', 150, max_age=300)[1] == 0.80
    assert lql.last_book(series, 'c1', 250, max_age=300) is None
    assert lql.last_book(series, 'c1', 350, max_age=300)[1] == 0.84
