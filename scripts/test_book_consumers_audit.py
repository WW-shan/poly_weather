#!/usr/bin/env python3
"""Tombstone regressions for audit, coverage and scan book consumers."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import audit_replay as ar
import event_arb_scan as eas
import highmid_baseline as hm
import tape_coverage as tc
import target_depth_edge as tde
import target_execution as te

EVENT = 'highest-temperature-in-test-on-october-14-2026'
CONDS = [f'0x{i}' for i in range(5)]


def _book(ts, cond='c1', **kw):
    row = dict(
        ts=ts, cond=cond, slug=f'{EVENT}-{cond[-1]}c',
        yes_bid=0.40, yes_ask=0.42, no_bid=0.58, no_ask=0.60,
        yes_bid_sz=100.0, yes_ask_sz=100.0,
        no_bid_sz=100.0, no_ask_sz=100.0,
    )
    row.update(kw)
    return row


def _tombstone(ts, cond='c1', **kw):
    row = dict(ts=ts, cond=cond, slug=f'{EVENT}-{cond[-1]}c', empty=True)
    row.update(kw)
    return row


def _write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))


def _sidecar(tmp_path, rows):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    _write_jsonl(main, rows[0])
    _write_jsonl(side, rows[1])
    return str(main)


def test_audit_load_mark_books_clears_a_tombstoned_condition(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(100), _book(300, yes_bid=0.50, yes_ask=0.52,
                          no_bid=0.48, no_ask=0.50)],
        [_tombstone(200)],
    ))

    marks = ar.load_mark_books(main, {'c1': {150, 250, 350}})

    assert marks[('c1', 150.0)]['ts'] == 100
    assert ('c1', 250.0) not in marks
    assert marks[('c1', 350.0)]['ts'] == 300


def test_audit_book_evidence_series_and_quotes_stop_at_tombstone(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(100), _book(300, yes_bid=0.50, yes_ask=0.52,
                          no_bid=0.48, no_ask=0.50)],
        [_tombstone(200)],
    ))

    marks, series, quotes, conflicts = ar.load_book_evidence(
        main, {'c1': {250}}, quote_requests={('c1', 200.0), ('c1', 300.0)},
        series_conds={'c1'})

    assert ('c1', 250.0) not in marks
    assert series['c1'] == [
        (100.0, 0.40, 0.42, 0.58, 0.60),
        (200.0, None, None, None, None),
        (300.0, 0.50, 0.52, 0.48, 0.50),
    ]
    assert ('c1', 200.0) not in quotes
    assert quotes[('c1', 300.0)][1] == 0.50
    assert conflicts == set()


def test_audit_latest_book_tombstone_is_nobook_not_stale(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(100), _book(300, yes_bid=0.50, yes_ask=0.52,
                          no_bid=0.48, no_ask=0.50)],
        [_tombstone(200)],
    ))
    _marks, series, _quotes, _conflicts = ar.load_book_evidence(
        main, {}, series_conds={'c1'})

    assert ar.latest_book_from_series(
        series, 'c1', 250, max_age=10000) is None
    assert ar.latest_book_from_series(series, 'c1', 350)[0] == 300

    fill = dict(cond='c1', leg='yes', price=0.40, size=10.0, ts=1)
    rebuilt = ar.rebuild_intraday_equity(
        0, 300, 100, 10000, 10.0, [fill], [], series)
    assert rebuilt['stale_book_cost_max'] == 0.0
    assert rebuilt['nobook_book_cost_max'] == 4.0


def test_tape_coverage_counts_clear_interval_as_silence():
    rows = [
        _book(0, 'c1'), _book(100, 'c1'), _tombstone(200, 'c1'),
        _book(400, 'c1'), _book(500, 'c1'),
        _book(0, 'other'), _book(500, 'other'),
    ]

    out = tc.compute(rows, {'c1'}, max_gap=1800)

    assert out['silence_minutes'] == 3.3
    assert out['silence_pct'] == 40.0
    assert out['max_gap_minutes'] == 3.3


def test_tape_coverage_does_not_count_tombstone_as_a_book():
    rows = [_book(0, 'c1'), _book(600, 'c1'), _tombstone(300, 'cleared')]

    out = tc.compute(rows, {'c1', 'cleared'}, max_gap=300)

    assert out['conditions_with_books'] == 1
    assert out['conditions_missing'] == 1


def test_event_arb_same_bucket_tombstone_breaks_completeness(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(10 + i, cond) for i, cond in enumerate(CONDS)],
        [_tombstone(20, CONDS[0])],
    ))

    summary, _top = eas.scan(main, {EVENT: set(CONDS)}, 0, 10000)

    assert summary['complete'] == 0


def test_highmid_same_bucket_tombstone_breaks_completeness(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(3600 + i, cond, yes_bid=0.20 + i * 0.04,
               yes_ask=0.22 + i * 0.04,
               no_bid=0.78 - i * 0.04, no_ask=0.80 - i * 0.04)
         for i, cond in enumerate(CONDS)],
        [_tombstone(3660, CONDS[0])],
    ))
    members = {EVENT: dict(
        endDate='1970-01-01T02:00:00Z',
        markets=[dict(conditionId=cond) for cond in CONDS],
    )}
    outcomes = {cond: {'yes': cond == CONDS[0]} for cond in CONDS}

    rows = hm.scan(main, members, outcomes, 0, 7200, [1.0])

    assert rows == []


def test_target_execution_match_does_not_cross_tombstone(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(100, 'c1', yes_bid=0.40, yes_ask=0.42),
         _book(300, 'c1', yes_bid=0.50, yes_ask=0.52)],
        [_tombstone(200, 'c1')],
    ))
    window = dict(name='w', buys=[
        dict(conditionId='c1', outcome='yes', timestamp=150, price=0.40),
        dict(conditionId='c1', outcome='yes', timestamp=250, price=0.40),
        dict(conditionId='c1', outcome='yes', timestamp=350, price=0.50),
    ])

    books = te.load_books({'c1'}, 0, 400, main)
    matched, missing = te.match(window, books, max_age=300)

    assert len(matched) == 2
    assert missing == 1


def test_target_depth_last_book_does_not_cross_tombstone(tmp_path):
    main = _sidecar(tmp_path, (
        [_book(100, 'c1', no_bid=0.80, no_ask=0.82),
         _book(300, 'c1', no_bid=0.84, no_ask=0.86)],
        [_tombstone(200, 'c1')],
    ))

    series = tde.load_book_series(main, {'c1'})

    assert tde.last_book(series, 'c1', 150, max_age=300)[1] == 0.80
    assert tde.last_book(series, 'c1', 250, max_age=300) is None
    assert tde.last_book(series, 'c1', 350, max_age=300)[1] == 0.84


def test_intraday_equity_applies_off_cycle_settlement_to_cash():
    fill = dict(cond='c1', leg='yes', price=0.40, size=10.0, ts=1)
    settle = dict(cond='c1', ts=150, winner={'yes': True, 'no': False},
                  yes=10.0, no=0.0, cost=4.0, payout=10.0, pnl=6.0)
    rebuilt = ar.rebuild_intraday_equity(
        0, 300, 100, 10000, 10.0, [fill], [settle], {}, None,
        settled={'c1': {'yes': True, 'no': False}}, ends={'c1': 100},
        settle_grace=0)
    assert abs(rebuilt['cash'] - 16.0) < 1e-9
