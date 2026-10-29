#!/usr/bin/env python3
"""Tombstone regressions for consumers of state._books_last."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import combined_live_preview as clp
import preregister_settle as ps
import reward_watch as rw
import rewards_yield as ry


def _book(ts, cond='c1', **kw):
    row = dict(
        cond=cond, ts=ts, slug=f'test-{cond}',
        yes_bid=0.50, yes_ask=0.52, no_bid=0.48, no_ask=0.50,
        yes_bid_sz=100.0, no_bid_sz=100.0,
    )
    row.update(kw)
    return row


def _write_state(path, **state):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state))


def test_combined_preview_filters_tombstone_from_planner_state():
    state = {'_books_last': {
        'cleared': {'ts': 100, 'empty': True},
        'live': _book(100, cond='live'),
    }}

    books = clp.books_as_of(state, snapshot_ts=100, keep=300)
    assert set(books) == {'live'}
    qstate = clp.prepare_state(state, {}, {}, books)
    assert set(qstate['_books_last']) == {'live'}


def test_rewards_books_from_states_skips_tombstones_and_uses_newest_valid(tmp_path):
    now = time.time()
    a = tmp_path / 'a'
    b = tmp_path / 'b'
    _write_state(a / 'state.json', _books_last={
        'cleared': {'ts': now - 1, 'empty': True},
        'restored': {'ts': now - 2, 'empty': True},
    })
    _write_state(b / 'state.json', _books_last={
        'restored': _book(now - 1, cond='restored', yes_bid=0.61,
                          yes_ask=0.63, no_bid=0.37, no_ask=0.39),
    })

    books = ry.books_from_states([str(a), str(b)], keep=300)

    assert set(books) == {'restored'}
    assert books['restored']['yes_bid'] == 0.61


def test_reward_watch_tombstone_is_no_book_then_restores(tmp_path):
    now = time.time()
    cond = '0x' + 'a' * 64
    arm = tmp_path / 'arm'
    intervals = [
        dict(cond=cond, leg='yes', price=0.50, size=25.0, remaining=25.0,
             t0=0, t1=None),
        dict(cond=cond, leg='no', price=0.50, size=25.0, remaining=25.0,
             t0=0, t1=None),
    ]
    meta = {cond: dict(active=True, daily=10.0, rew_spread=3.0,
                       rew_min=20.0, slug='reward-test')}
    _write_state(arm / 'state.json', intervals=intervals,
                 _books_last={cond: {'ts': now, 'empty': True}})

    assert rw.arm_rewards(str(arm), meta, now=now) == []

    _write_state(arm / 'state.json', intervals=intervals,
                 _books_last={cond: _book(now, cond=cond)})
    rows = rw.arm_rewards(str(arm), meta, now=now)
    assert rows and rows[0]['est'] > 0


def test_preregister_tombstone_is_unmarked(tmp_path, monkeypatch):
    cond = '0x' + 'b' * 64
    state_path = tmp_path / 'state.json'
    _write_state(state_path,
                 cycle=1, realized=0.0, cash=-0.4,
                 positions={cond: dict(yes=1.0, no=0.0, yes_cost=0.4,
                                       no_cost=0.0, end='2026-11-01T00:00:00Z')},
                 _books_last={cond: {'ts': time.time(), 'empty': True}})
    monkeypatch.setattr(ps, 'load_pyes', lambda conds=None: ({}, []))
    monkeypatch.setattr(ps, 'load_fill_pyes', lambda path: {})

    snap = ps.snapshot(str(state_path))
    row = next(r for r in snap['rows'] if r['cond'] == cond)

    assert row['mid'] is None
    assert row['market_expected'] is None
