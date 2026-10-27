#!/usr/bin/env python3
"""Tests for target pair-selection feature extraction."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_pair_selection as tps


def buy(ts, side, price, size):
    return dict(ts=ts, side=side, price=price, size=size)


def test_build_record_reconciles_pair_lock_and_residual():
    rec = dict(title='Will the highest temperature in X be 20C?',
               event_slug='highest-temperature-in-x-on-october-14-2026',
               merge_shares=60.0,
               buys=[buy(1, 'yes', 0.20, 100.0),
                     buy(2, 'no', 0.70, 100.0)])
    meta = {'c1': dict(event='e1', bucket='20C', slug='s',
                       end_ts=1000.0, end='x')}
    row = tps.build_record('c1', rec, meta, {'e1': 8}, 'yes', {'e1': 3})
    assert row['first_side'] == 'yes'
    assert row['second_side'] == 'no'
    assert abs(row['pair_cost'] - 0.90) < 1e-12
    assert abs(row['pair_lock'] - 6.0) < 1e-12
    assert abs(row['residual'] - 4.0) < 1e-12
    assert abs(row['total'] - 10.0) < 1e-12
    assert row['both_sides'] is True
    assert row['event_bucket_count'] == 8


def test_attach_books_uses_last_snapshot_and_rejects_stale():
    with tempfile.TemporaryDirectory() as td:
        books = os.path.join(td, 'books.jsonl')
        with open(books, 'w') as fh:
            for ts, bid, ask in ((90, 0.40, 0.42), (100, 0.41, 0.43),
                                 (200, 0.50, 0.52)):
                fh.write(json.dumps(dict(
                    ts=ts, cond='c1', yes_bid=bid, yes_ask=ask,
                    no_bid=1 - ask, no_ask=1 - bid,
                    yes_bid_sz=10, yes_ask_sz=11,
                    no_bid_sz=12, no_ask_sz=13)) + '\n')
        rows = [
            dict(cond='c1', first_side='yes', first_price=0.41,
                 first_ts=100, second_side='yes', second_price=0.51,
                 second_ts=250),
            dict(cond='c1', first_side='yes', first_price=0.41,
                 first_ts=1000, second_side=None, second_price=None,
                 second_ts=None),
        ]
        stats = tps.attach_books(rows, books, max_age=300)
        assert stats['attached'] == 2
        assert stats['stale'] == 1
        assert rows[0]['first_book']['book_ts'] == 100
        assert abs(rows[0]['first_book']['mid'] - 0.42) < 1e-12
        assert rows[0]['second_book']['book_ts'] == 200
        assert rows[1]['first_book'] is None


def test_load_universe_history_adds_historical_buckets():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'hist.jsonl')
        doc = dict(ts=1, rows=[
            dict(event='highest-temperature-in-x-on-october-14-2026',
                 bucket='20C',
                 slug='highest-temperature-in-x-on-october-14-2026-20c',
                 conditionId='0xabc', end='2026-10-14T12:00:00Z'),
            dict(event='other-event', bucket='1',
                 slug='not-a-temperature-market', conditionId='0xdef',
                 end='2026-10-14T12:00:00Z'),
        ])
        with open(path, 'w') as fh:
            fh.write(json.dumps(doc) + '\n')
        meta, buckets = {}, {}
        added = tps.load_universe_history(path, meta, buckets)
        assert added == 1
        assert '0xabc' in meta and '0xdef' not in meta
        assert meta['0xabc']['end_ts'] is not None


def test_load_activity_deduplicates_repeated_pages():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, '2026-10-14_24h.jsonl')
        row = dict(
            conditionId='0xabc', type='TRADE', timestamp=10,
            transactionHash='0xtx', asset='1', outcome='Yes', side='BUY',
            price=0.2, size=5, title='Will the highest temperature in X be 20C?',
            eventSlug='highest-temperature-in-x-on-october-14-2026')
        with open(path, 'w') as fh:
            fh.write(json.dumps(row) + '\n')
            fh.write(json.dumps(row) + '\n')
        files, by_cond = tps.load_activity([path])
        assert files == [path]
        assert len(by_cond['0xabc']['buys']) == 1


def test_bucket_helpers():
    assert tps.delay_bucket(0.1) == '0-15m'
    assert tps.delay_bucket(6.0) == '6-12h'
    assert tps.delay_bucket(12.0) == '12h+'
    assert tps.hours_band(6.0) == '6-12h'
    assert tps.hours_band(48.0) == '48-72h'
    assert tps.bucket_count_band(5) == '<=5'
    assert tps.bucket_count_band(11) == '11-15'
    assert tps.price_band(0.90) == '0.90-0.95'


if __name__ == '__main__':
    raise SystemExit('run with pytest')
