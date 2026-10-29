#!/usr/bin/env python3
"""Point-in-time book consumers must respect empty-book sidecars."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import adverse_selection as adverse
import band_features as bf
import edge_ledger as edge
import ensemble_forecast as ef
import ensemble_maker as em
import fav_band_carry as fbc
import fav_carry_taker as fct
import model_vs_market as mvm
import target_pair_selection as tps


def _write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        for row in rows:
            fh.write(json.dumps(row) + '\n')


def _book(ts, cond='c', yes_mid=0.30):
    return dict(
        ts=ts, cond=cond,
        yes_bid=yes_mid - 0.01, yes_ask=yes_mid + 0.01,
        no_bid=0.69, no_ask=0.71,
        yes_bid_sz=10, yes_ask_sz=11,
        no_bid_sz=12, no_ask_sz=13,
    )


def _tape(tmp_path, main_rows, empty_rows):
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, main_rows)
    _write_jsonl(empty, empty_rows)
    return str(books), str(empty)


def _empty(ts, cond='c'):
    return dict(ts=ts, cond=cond, empty=True)


def test_edge_ledger_mid_lookup_does_not_cross_clear(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1200, yes_mid=0.60)], [_empty(1100)])

    mids = edge.load_book_mids(books, empty)

    assert edge.mid_at(mids['c'], 1050, 100) == pytest.approx(0.30)
    assert edge.mid_at(mids['c'], 1150, 100) is None
    assert edge.mid_at(mids['c'], 1210, 20) == pytest.approx(0.60)


def test_adverse_mid_lookup_invalidates_before_clear_and_restores(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1200, yes_mid=0.60)], [_empty(1100)])

    idx = adverse.load_mid_index({'c'}, books, empty)

    assert adverse.mid_before(idx, 'c', 'yes', 1150) is None
    assert adverse.mid_at(idx, 'c', 'yes', 1050, 100, slack=100) is None
    assert adverse.mid_before(idx, 'c', 'yes', 1250)[1] == pytest.approx(0.60)


def test_edge_ledger_same_timestamp_clear_wins(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1200, yes_mid=0.60)], [_empty(1000)])

    mids = edge.load_book_mids(books, empty)

    assert edge.mid_at(mids['c'], 1000, 10) is None
    assert edge.mid_at(mids['c'], 1210, 20) == pytest.approx(0.60)


def test_adverse_same_timestamp_clear_wins(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1200, yes_mid=0.60)], [_empty(1000)])

    idx = adverse.load_mid_index({'c'}, books, empty)

    assert adverse.mid_before(idx, 'c', 'yes', 1000) is None
    assert adverse.mid_before(idx, 'c', 'yes', 1250)[1] == pytest.approx(0.60)


def test_fav_band_horizon_does_not_jump_over_clear(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1500, yes_mid=0.60)], [_empty(1300)])
    end = {'c': 1400 + 3600}

    gap = fbc.load_horizon_books(
        end, horizons=(1,), tol=0.75, path=books, empty_path=empty)
    assert ('c', 1) not in gap

    books2, empty2 = _tape(
        tmp_path / 'restore',
        [_book(1000), _book(1350, yes_mid=0.60)],
        [_empty(1300)],
    )
    restored = fbc.load_horizon_books(
        end, horizons=(1,), tol=0.75, path=books2, empty_path=empty2)
    assert restored[('c', 1)][1]['ts'] == 1350


def test_fav_taker_horizon_does_not_jump_over_clear(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1500, yes_mid=0.60)], [_empty(1300)])
    end = {'c': 1400 + 3600}

    assert fct.load_horizon_books(
        end, horizons=(1,), tol=0.75, path=books, empty_path=empty) == {}

    books2, empty2 = _tape(
        tmp_path / 'restore',
        [_book(1000), _book(1350, yes_mid=0.60)],
        [_empty(1300)],
    )
    hit = fct.load_horizon_books(
        end, horizons=(1,), tol=0.75, path=books2, empty_path=empty2)
    assert hit[('c', 1)][2]['ts'] == 1350


def test_model_vs_market_nearest_target_requires_live_epoch(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1500, yes_mid=0.60)], [_empty(1300)])

    assert mvm.load_nearest_books(
        {'c': 1400}, path=books, empty_path=empty, tol=300) == {}

    books2, empty2 = _tape(
        tmp_path / 'restore', [_book(1000), _book(1350)], [_empty(1300)])
    hit = mvm.load_nearest_books(
        {'c': 1400}, path=books2, empty_path=empty2, tol=300)
    assert hit['c'][1]['ts'] == 1350


def test_nearest_loaders_treat_same_timestamp_clear_as_gap(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1200, yes_mid=0.60)], [_empty(1200)])
    end = {'c': 1000 + 3600}

    assert fbc.load_horizon_books(
        end, horizons=(1,), tol=0.75, path=books, empty_path=empty) == {}
    assert fct.load_horizon_books(
        end, horizons=(1,), tol=0.75, path=books, empty_path=empty) == {}
    assert mvm.load_nearest_books(
        {'c': 1000}, path=books, empty_path=empty, tol=300) == {}
    assert ef.load_books(
        {'c'}, {'c': 1000}, {'c': 1300}, path=books,
        empty_path=empty, tol=300) == {}


def test_ensemble_forecast_target_does_not_cross_clear(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1500, yes_mid=0.60)], [_empty(1300)])

    assert ef.load_books(
        {'c'}, {'c': 1400}, {'c': 1700}, path=books,
        empty_path=empty, tol=300) == {}

    books2, empty2 = _tape(
        tmp_path / 'restore', [_book(1000), _book(1350, yes_mid=0.60)],
        [_empty(1300)])
    assert ef.load_books(
        {'c'}, {'c': 1400}, {'c': 1400}, path=books2,
        empty_path=empty2, tol=300)['c'][1] == pytest.approx(0.60)


def test_ensemble_maker_signal_does_not_cross_clear(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(1000), _book(1500, yes_mid=0.60)], [_empty(1300)])

    assert em.load_signal_books(
        [dict(cond='c', ts=1400)], max_age=300,
        path=books, empty_path=empty) == {}

    books2, empty2 = _tape(
        tmp_path / 'restore', [_book(1000), _book(1350)], [_empty(1300)])
    assert em.load_signal_books(
        [dict(cond='c', ts=1400)], max_age=300,
        path=books2, empty_path=empty2)['c'][1]['ts'] == 1350


def test_ensemble_maker_does_not_backfill_a_future_book(tmp_path):
    books = tmp_path / 'books.jsonl'
    _write_jsonl(books, [_book(1050)])

    assert em.load_signal_books(
        [dict(cond='c', ts=1000)], max_age=300, path=str(books)) == {}


def test_ensemble_maker_keeps_first_duplicate_at_signal_time(tmp_path):
    books = tmp_path / 'books.jsonl'
    _write_jsonl(books, [_book(1200), _book(1200, yes_mid=0.60)])

    hit = em.load_signal_books(
        [dict(cond='c', ts=1200)], max_age=300, path=str(books))

    assert hit['c'][1]['yes_bid'] == pytest.approx(0.29)


def test_band_helpers_preserve_clear_boundaries():
    books = [_book(1000), _empty(1300), _book(1450, yes_mid=0.60)]

    series = bf.book_mid_series(books, {'c'})

    assert bf.book_at(series, 'c', 1050)[0] == 1000
    assert bf.book_at(series, 'c', 1400) is None
    assert bf.book_at(series, 'c', 1500)[0] == 1450

    history = bf.book_mid_history(books, {'c'}, step=600)
    assert [row[0] for row in bf.history_at(history, 'c', 1050)] == [1000]
    assert bf.history_at(history, 'c', 1400) == []
    assert [row[0] for row in bf.history_at(history, 'c', 1500)] == [1450]
    live = {}
    assert bf.update_live_book(live, books[0]) is True
    assert live['c']['ts'] == 1000
    assert bf.update_live_book(live, books[1]) is False
    assert 'c' not in live
    assert bf.update_live_book(live, books[2]) is True
    assert live['c']['ts'] == 1450


def test_target_pair_attachment_clears_then_restores(tmp_path):
    books, empty = _tape(
        tmp_path, [_book(100), _book(300, yes_mid=0.60)], [_empty(200)])
    rows = [
        dict(cond='c', first_side='yes', first_price=0.31, first_ts=250,
             second_side=None, second_price=None, second_ts=None),
        dict(cond='c', first_side='yes', first_price=0.59, first_ts=350,
             second_side=None, second_price=None, second_ts=None),
    ]

    stats = tps.attach_books(rows, books, max_age=300, empty_path=empty)

    assert stats['attached'] == 1
    assert rows[0].get('first_book') is None
    assert rows[1]['first_book']['book_ts'] == 300


def test_pre_sidecar_numeric_series_is_unchanged():
    series = [(1000, 0.30, 0.02), (1200, 0.31, 0.02)]
    assert bf.book_at({'c': series}, 'c', 1210)[0] == 1200
