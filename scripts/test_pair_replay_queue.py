#!/usr/bin/env python3
"""Unit test for the historical FIFO queue model."""
import os
import sys
import collections
import hashlib
import importlib
import json
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pair_shadow_replay as pr
import combined_historical_replay as chr


def test_event_key_strips_bucket_suffix():
    assert (pr.event_key('highest-temperature-in-hong-kong-on-october-13-2026-31c')
            == 'highest-temperature-in-hong-kong-on-october-13-2026')
    assert (pr.event_key('highest-temperature-in-chicago-on-september-20-2026-59forbelow')
            == 'highest-temperature-in-chicago-on-september-20-2026')


def test_load_allow_conditions_accepts_list_and_wrapper(tmp_path):
    p = tmp_path / 'allow.json'
    p.write_text(json.dumps({'conditions': ['0xABC', '0xdef']}))
    assert pr.load_allow_conditions(str(p)) == {'0xabc', '0xdef'}
    p.write_text(json.dumps(['0x123']))
    assert pr.load_allow_conditions(str(p)) == {'0x123'}


def test_resolution_times_filter_blocks_future_settlements(tmp_path):
    p = tmp_path / 'times.json'
    p.write_text(json.dumps({
        'times': {
            '0xearly': 100,
            '0xlate': 300,
            '0xwrapped': {'closed_ts': 200},
        },
        'meta': {'source': 'gamma closedTime'},
    }))
    times = pr.load_resolution_times(str(p))
    assert times == {'0xearly': 100.0, '0xlate': 300.0, '0xwrapped': 200.0}
    settled = {
        '0xearly': {'yes': True, 'no': False},
        '0xlate': {'yes': False, 'no': True},
        '0xwrapped': {'yes': True, 'no': False},
        '0xmissing': {'yes': True, 'no': False},
        '0xambiguous': {'yes': False, 'no': False},
    }
    assert set(pr.settled_at_cutoff(settled, times, 250)) == {
        '0xearly', '0xwrapped'}
    assert set(pr.settled_at_cutoff(settled, times, 300)) == {
        '0xearly', '0xwrapped', '0xlate'}
    # A winner without a resolution timestamp is conservative: unresolved.
    assert '0xmissing' not in pr.settled_at_cutoff(settled, times, 1000)
    ends = {
        '0xearly': 50, '0xlate': 250, '0xwrapped': 150,
        '0xmissing': 50, '0xambiguous': 50,
    }
    # Without a resolution-time sidecar, only endDate + grace can prove that
    # the winner was knowable.  A later end date must not leak into the window.
    assert pr.settled_at_cutoff(settled, None, 100, ends=ends) == {
        '0xearly': {'yes': True, 'no': False},
        '0xmissing': {'yes': True, 'no': False},
    }
    assert '0xlate' not in pr.settled_at_cutoff(settled, None, 100, ends=ends)
    assert '0xambiguous' not in pr.settled_at_cutoff(
        settled, None, 1000, ends=ends)
    with pytest.raises(ValueError, match='ends are required'):
        pr.settled_at_cutoff(settled, None, 100)
    assert not pr.definite_winner({'yes': True, 'no': True})
    assert not pr.definite_winner({'yes': 1, 'no': 0})
    assert not pr.definite_winner({'no': True})
    assert not pr.definite_winner({'yes': True})


def test_replay_universe_loader_rejects_complete_bad_row(tmp_path):
    path = tmp_path / 'universe_hist.jsonl'
    good = {
        'ts': 100,
        'rows': [dict(
            conditionId='c', yes='Y', no='N',
            slug='highest-temperature-in-x-on-october-13-2026-20c',
            vol24=100.0, tick=0.01, end='2026-10-14T12:00:00Z')],
    }
    path.write_text(json.dumps(good) + '\n{broken\n')
    with pytest.raises(ValueError, match='malformed JSONL'):
        pr.load_meta('all', str(path))
    # A torn final line is an in-flight append, not a malformed record.
    path.write_text(json.dumps(good) + '\n{"ts": 101, "rows": [')
    tok, vol, tick, ends, keep = pr.load_meta('all', str(path))
    assert keep == {'c'} and tok['c'] == ('Y', 'N') and ends['c'] > 0


def test_residual_settlement_lookup_is_case_insensitive():
    positions = {'0xABC': dict(yes=0.0, no=10.0,
                               yes_cost=0.0, no_cost=8.0)}
    out = pr.account_residuals(
        positions, {'0xABC': 3000},
        {'0xabc': {'yes': False, 'no': True}},
        {}, settle_cutoff=7000)
    assert out['settle_pnl'] == 2.0, out


def test_simulate_rejects_nonfinite_numeric_inputs():
    for kwargs in (dict(exposure=float('nan')),
                   dict(size=float('inf')),
                   dict(pair_cap=float('nan')),
                   dict(min_edge=float('inf'))):
        with pytest.raises(ValueError):
            pr.simulate({}, {}, {}, {}, [], [], {}, 1000, 2000, 0.0, **kwargs)
    with pytest.raises(ValueError, match='start/end'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 2000, 1000, 0.0)


def test_fresh_books_filters_stale_quotes():
    latest = {'fresh': dict(ts=900), 'stale': dict(ts=700)}
    assert set(pr.fresh_books(latest, 1000, 120)) == {'fresh'}
    assert set(pr.fresh_books(latest, 1000, 300)) == {'fresh', 'stale'}
    print('fresh_books age gate                          : OK')


def test_load_books_applies_tombstone_sidecar(tmp_path):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    main.write_text(
        json.dumps(dict(cond='c1', ts=100, yes_bid=0.4, yes_ask=0.42,
                        no_bid=0.58, no_ask=0.60)) + '\n' +
        json.dumps(dict(cond='c1', ts=300, yes_bid=0.5, yes_ask=0.52,
                        no_bid=0.48, no_ask=0.50)) + '\n')
    side.write_text(json.dumps(dict(cond='c1', ts=200, empty=True)) + '\n')
    books = pr.load_books(1, 400, {'c1'}, mark_cutoff=400,
                          path=str(main), empty_path=str(side))
    assert [b.get('empty', False) for b in books] == [False, True, False]
    assert 'c1' in pr.latest_books_at(books, 150)
    assert 'c1' not in pr.latest_books_at(books, 250)
    assert 'c1' in pr.latest_books_at(books, 350)


def test_mark_uses_cutoff_book_not_window_end(monkeypatch):
    """A post-end book may mark inventory, but must never create fills."""
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.40, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    b1 = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
              no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
              yes_ask_sz=100, no_ask_sz=100)
    # This book is after the fill window (end=1060) and before the mark
    # cutoff (1500).  It must move the mark, not the fills.
    b2 = dict(ts=1200, cond=cond, slug='x', yes_bid=0.80, yes_ask=0.82,
              no_bid=0.18, no_ask=0.20, yes_bid_sz=100, no_bid_sz=100,
              yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.40,
                   size=100)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [b1, b2], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, settle_cutoff=2000,
        mark_cutoff=1500, min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert out['buy_sh'] == 100.0, out
    assert out['mark_cutoff'] == 1500, out
    assert abs(out['mark_pnl'] - 41.0) < 1e-9, out
    assert abs(out['total'] - 41.0) < 1e-9, out
    print('mark cutoff uses post-end book, fills stay in window: OK')


def test_stale_mark_is_diagnostic_not_total(monkeypatch):
    """A book older than book_age must not enter the headline total."""
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.40, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    b1 = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
              no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
              yes_ask_sz=100, no_ask_sz=100)
    b2 = dict(ts=1200, cond=cond, slug='x', yes_bid=0.80, yes_ask=0.82,
              no_bid=0.18, no_ask=0.20, yes_bid_sz=100, no_bid_sz=100,
              yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.40,
                   size=100)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [b1, b2], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, settle_cutoff=2000,
        mark_cutoff=1500, book_age=120, mark_max_age=120,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert out['buy_sh'] == 100.0, out
    assert abs(out['mark_pnl']) < 1e-9, out
    assert abs(out['stale_mark_pnl'] - 41.0) < 1e-9, out
    assert abs(out['stale_mark_cost'] - 40.0) < 1e-9, out
    assert abs(out['total']) < 1e-9, out
    assert abs(out['total_with_stale_marks'] - 41.0) < 1e-9, out
    assert abs(out['unknown_cost']) < 1e-9, out
    print('stale mark is separated from headline total: OK')


def test_merge_pair_attributes_realized_pnl_to_event():
    st = dict(positions={'c': dict(yes=10.0, no=10.0,
                                   yes_cost=8.0, no_cost=9.0)},
              cash=0.0, realized=0.0, _event_of={'c': 'city-date'})
    bins = collections.defaultdict(lambda: [0, 0.0, 0.0])
    pr.merge_pairs(st, 'c', [], [], bins)
    assert st['_event_realized'] == {'city-date': -7.0}, st


def run(queue, monkeypatch, ladder=0, print_price=0.40, queue_mult=1.0):
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.40, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=print_price, size=150)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=queue, ladder=ladder,
        queue_mult=queue_mult,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    return out


def test_queue_consumes_touch_depth(monkeypatch):
    optimistic = run(False, monkeypatch)
    fifo = run(True, monkeypatch)
    assert optimistic['buy_sh'] == 150.0, optimistic
    assert fifo['buy_sh'] == 50.0, fifo
    print('FIFO consumes 100 touch shares before our fill        : OK')


def test_sub_one_queue_multiplier_is_not_clamped(monkeypatch):
    half = run(True, monkeypatch, queue_mult=0.5)
    full = run(True, monkeypatch, queue_mult=1.0)
    assert half['buy_sh'] == 100.0, half
    assert full['buy_sh'] == 50.0, full
    print('queue_mult below 1.0 is honored                     : OK')


def test_preexpanded_quote_fn_fills_without_shadow_engine(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = []

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        seen.append((remaining, max_quotes))
        assert max_quotes == 250
        return [dict(cond=cond, leg='yes', price=0.40, size=200.0, tick=0.01)]

    def fail_make_quotes(*args, **kwargs):
        raise AssertionError('quote_fn must replace shadow.make_quotes')

    monkeypatch.setattr(pr.shadow, 'make_quotes', fail_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=150)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97,
        quote_fn=quote_fn)
    assert seen[0] == (8000.0, 250), seen
    assert out['buy_sh'] == 150.0, out


def test_quote_fn_fill_is_not_capped_by_base_size():
    """A combined/tiered row may be larger than the engine's base size.

    The replay used to pass the base ``size`` into ``min(left, rem, size)``.
    That silently capped every low-s300 row at 200 shares and made all low-s300
    historical outputs invalid.  The resting order's own size is the cap.
    """
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=300.0,
                     tick=0.01, sleeve_sizes={'low': 300.0})]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=300.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, quote_fn=quote_fn)
    assert out['buy_sh'] == 300.0, out
    assert out['fill_log'][0]['size'] == 300.0, out['fill_log']
    assert out['fill_log'][0]['ts'] == 1001, out['fill_log']


def test_quote_fn_fill_records_sleeve_attribution():
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=200.0,
                     tick=0.01, sleeves=['q', 'low'],
                     sleeve_sizes={'q': 100.0, 'low': 100.0})]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=100.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn)
    fill = out['fill_log'][0]
    assert fill['sleeves'] == ['q', 'low'], fill
    assert fill['sleeve_alloc'] == {'q': 50.0, 'low': 50.0}, fill


def test_print_dedup_keeps_distinct_wallets_same_second():
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=20.0,
                     tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0, wallet='w1'),
              dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0, wallet='w2')]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=100.0, improve=0, queue=False,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        print_dedup=True)
    assert out['buy_sh'] == 20.0, out


def test_same_wallet_sweep_uses_levels_in_replay():
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.80, size=100.0,
                     tick=0.01),
                dict(cond=cond, leg='yes', price=0.90, size=100.0,
                     tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.80, size=10.0, wallet='w1'),
              dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.95, size=10.0, wallet='w1')]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=100.0, improve=0, queue=False,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        print_dedup=True)
    assert len(out['fill_log']) == 1, out
    assert out['fill_log'][0]['price'] == 0.90, out
    assert out['fill_log'][0]['size'] == 10.0, out


def test_sweep_ahead_is_not_reused_across_replay_levels():
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=20.0,
                     tick=0.01),
                dict(cond=cond, leg='yes', price=0.39, size=20.0,
                     tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=10, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.38, size=15.0, wallet='w1')]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=20.0, improve=0, queue=True,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        print_dedup=True)
    assert out['buy_sh'] == 5.0, out
    assert len(out['fill_log']) == 1, out['fill_log']
    assert out['fill_log'][0]['price'] == 0.40, out['fill_log']


def test_quote_fn_partially_fills_at_event_cap():
    """A print larger than the event room must fill the room, not vanish."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=100.0,
                     tick=0.01, sleeve_sizes={'q': 100.0})]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=150.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, max_event=30.0,
        quote_fn=quote_fn)
    assert out['buy_sh'] == 75.0, out
    assert out['fill_log'][0]['size'] == 75.0, out['fill_log']


def test_quote_fn_sticky_key_includes_sleeve_composition():
    """Same size but different sleeve ownership must reset the paper quote."""
    cond, yes, no = 'c', 'Y', 'N'
    calls = {'n': 0}

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        calls['n'] += 1
        sleeve = 'q' if calls['n'] == 1 else 'low'
        return [dict(cond=cond, leg='yes', price=0.40, size=100.0,
                     tick=0.01, sleeve_sizes={sleeve: 100.0})]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [
        dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.40, size=50.0),
        dict(ts=1061, cond=cond, asset=yes, side='SELL', price=0.40, size=100.0),
    ]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1120, 0.0, size=200.0, improve=0, queue=False, sticky=True,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, quote_fn=quote_fn)
    assert [f['size'] for f in out['fill_log']] == [50.0, 100.0], out['fill_log']


def test_completion_leg_is_not_capped_by_base_size():
    """A 300-share naked position must complete at 300, not at the base 200."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=300.0,
                     tick=0.01, sleeve_sizes={'low': 300.0})]

    books = [
        dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=300),
        dict(ts=1030, cond=cond, slug='x', yes_bid=0.46, yes_ask=0.50,
             no_bid=0.50, no_ask=0.54, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=300),
    ]
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=300.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, books, {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1120, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, complete_naked=True,
        complete_max_cost=0.99, quote_fn=quote_fn)
    no_fills = [f for f in out['fill_log'] if f['leg'] == 'no']
    assert no_fills and no_fills[0]['size'] == 300.0, out['fill_log']
    assert no_fills[0]['asset'] == no, out['fill_log']
    assert no_fills[0]['side'] == 'BUY', out['fill_log']
    assert no_fills[0]['wallet'] == 'completion', out['fill_log']


def test_completion_waits_for_next_cycle_inventory():
    """A taker completion cannot consume a fill from later in the same cycle."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    books = [
        dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1030, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, books, {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, complete_naked=True,
        complete_max_cost=0.99, quote_fn=quote_fn)
    assert [(f['cause'], f['ts']) for f in out['fill_log']] == [
        ('maker', 1001.0), ('completion', 1030.0)], out['fill_log']


def test_completion_updates_event_peak_before_merge():
    """The transient pair inventory must match the audit's event-cost peak."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    books = [
        dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1030, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, books, {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, complete_naked=True,
        complete_max_cost=0.99, max_event=500.0, quote_fn=quote_fn)
    assert out['max_event_inv'] == pytest.approx(9.5), out['max_event_inv']


def test_completion_uses_current_cycle_tick():
    """The completion fill must use the tick known at its own cycle."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    books = [
        dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1030, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, books, {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, complete_naked=True,
        complete_max_cost=0.99, tick_hist={cond: [(1000, 0.01), (1030, 0.001)]},
        quote_fn=quote_fn)
    completion = [f for f in out['fill_log'] if f['cause'] == 'completion']
    assert completion and completion[0]['tick'] == 0.001, out['fill_log']


def test_completion_skips_stale_book():
    """A taker completion cannot use a book older than ``book_age``."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    # The only book is 1000s old by the time the print arrives.  The maker
    # fill is still processed (it has its own print provenance), but the
    # completion leg must not assume the stale ask is still available.
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=2001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 3000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 2060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, complete_naked=True,
        complete_max_cost=0.99, book_age=300, quote_fn=quote_fn)
    assert [f['cause'] for f in out['fill_log']] == ['maker'], out['fill_log']


def test_completion_respects_zero_ask_depth():
    """A fresh quote with zero displayed ask size cannot fill a completion."""
    cond, yes, no = 'c', 'Y', 'N'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.54, no_ask=0.55, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=0)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=False,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, complete_naked=True,
        complete_max_cost=0.99, book_age=300, quote_fn=quote_fn)
    assert [f['cause'] for f in out['fill_log']] == ['maker'], out['fill_log']


def test_allow_file_hash_is_recorded(tmp_path):
    path = tmp_path / 'allow.json'
    path.write_text(json.dumps({'conditions': ['0xABC']}))
    assert chr.file_sha256(str(path)) == hashlib.sha256(path.read_bytes()).hexdigest()
    assert chr.file_sha256(None) is None


def test_load_pyes_last_write_wins(tmp_path):
    """Duplicate (cond, ts) rows must not select max(p)."""
    p = tmp_path / 'pyes.jsonl'
    p.write_text('\n'.join(json.dumps(r) for r in [
        dict(cond='c', ts=100, p=0.90),
        dict(cond='c', ts=100, p=0.10),
        dict(cond='c', ts=101, p=0.20),
        dict(cond='d', ts=100, p=0.30),
    ]) + '\n')
    out = pr.load_pyes(0, 200, {'c', 'd'}, path=str(p))
    assert out['c'] == [(100, 0.10), (101, 0.20)], out
    assert out['d'] == [(100, 0.30)], out


def test_print_sweep_preserves_same_wallet_total(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, dict(side='BUY', token=yes, price=0.40,
                                 size=200), None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [
        dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.40, size=10),
        dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.40, size=10),
    ]
    kw = dict(size=200.0, improve=0, queue=False,
              min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    raw = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, **kw)
    dedup = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, print_dedup=True, **kw)
    assert raw['buy_sh'] == 20.0, raw
    # Two rows from one wallet/asset/second are one 20-share sweep.  The
    # sweep total is preserved; only independent wallets are separate.
    assert dedup['buy_sh'] == 20.0, dedup
    print('print sweep preserves same-wallet total      : OK')


def test_ladder_fills_multiple_price_levels(monkeypatch):
    print_size = 450.0
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.40, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.385,
                   size=print_size)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, ladder=1,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert out['buy_sh'] == 400.0, out
    print('ladder fills touch then one deeper level              : OK')


def test_ladder_charges_queue_depth_below_the_touch(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.41, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.385,
                   size=500)]
    kw = dict(size=200.0, improve=1, ladder=1, queue=True,
              min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    normal = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, **kw)
    stressed = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, queue_mult=2.0, **kw)
    assert normal['buy_sh'] == 400.0, normal
    assert stressed['buy_sh'] == 300.0, stressed
    print('ladder charges touch depth below best bid             : OK')


def test_ladder_order_budget_base_first():
    quotes = [(2, 'a', None, dict(token='n1', price=0.90, size=10)),
              (1, 'b', None, dict(token='n2', price=0.80, size=10))]
    rows = pr.expand_ladder_quotes(quotes, {'a': 0.01, 'b': 0.01},
                                   ladder=1, budget=25.91)
    assert [(r['cond'], r['price']) for r in rows] == [
        ('a', 0.90), ('b', 0.80), ('a', 0.89)], rows
    assert sum(r['price'] * r['size'] for r in rows) <= 25.91
    print('ladder order budget is base-first             : OK')


def test_tiered_ladder_uses_small_touch_and_large_deep_rungs():
    quotes = [(1.0, 'a', None, dict(token='n1', price=0.90, size=100))]
    rows = pr.expand_ladder_quotes(quotes, {'a': 0.01}, ladder=2,
                                   budget=None, tier_base=20, tier_extra=100)
    assert [(r['price'], r['size']) for r in rows] == [
        (0.90, 20.0), (0.89, 100.0), (0.88, 100.0)], rows
    budgeted = pr.expand_ladder_quotes(quotes, {'a': 0.01}, ladder=2,
                                       budget=0.90 * 20 + 0.89 * 100,
                                       tier_base=20, tier_extra=100)
    assert len(budgeted) == 2, budgeted
    print('tiered ladder sizes and budget                : OK')


def test_event_exposure_cap_blocks_same_city_date(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, None, dict(side='BUY', token=no, price=0.40, size=100))]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond,
                slug='highest-temperature-in-x-on-october-13-2026-20c',
                yes_bid=0.60, yes_ask=0.64, no_bid=0.40, no_ask=0.44,
                yes_bid_sz=0, no_bid_sz=0, yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=no, side='SELL', price=0.40, size=100),
              dict(ts=1031, cond=cond, asset=no, side='SELL', price=0.40, size=100)]
    kw = dict(size=100.0, improve=0, min_leg=0.80, max_leg=0.95,
              max_yes_mid=0.97)
    uncapped = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, **kw)
    capped = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, max_event=40.0, **kw)
    assert uncapped['buy_sh'] == 200.0, uncapped
    assert capped['buy_sh'] == 100.0, capped
    print('event exposure cap blocks correlated bucket tail : OK')


def test_prints_before_window_start_are_ignored(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, None, dict(side='BUY', token=no, price=0.40, size=100))]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=900, cond=cond, slug='x', yes_bid=0.60, yes_ask=0.64,
                no_bid=0.40, no_ask=0.44, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=950, cond=cond, asset=no, side='SELL', price=0.40, size=100),
              dict(ts=1001, cond=cond, asset=no, side='SELL', price=0.40, size=100)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=100.0, improve=0,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert out['buy_sh'] == 100.0, out
    print('prints before replay start are ignored          : OK')


def test_max_end_excludes_later_unsettled_markets(monkeypatch):
    a, b = 'a', 'b'
    ya, na, yb, nb = 'YA', 'NA', 'YB', 'NB'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(2.0, a, None, dict(side='BUY', token=na, price=0.40, size=100)),
                (1.0, b, None, dict(side='BUY', token=nb, price=0.40, size=100))]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    books = [
        dict(ts=1000, cond=a, slug='highest-temperature-in-a-on-october-13-2026-20c',
             yes_bid=0.60, yes_ask=0.64, no_bid=0.40, no_ask=0.44,
             yes_bid_sz=0, no_bid_sz=0, yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1000, cond=b, slug='highest-temperature-in-b-on-october-14-2026-20c',
             yes_bid=0.60, yes_ask=0.64, no_bid=0.40, no_ask=0.44,
             yes_bid_sz=0, no_bid_sz=0, yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [dict(ts=1001, cond=a, asset=na, side='SELL', price=0.40, size=100),
              dict(ts=1001, cond=b, asset=nb, side='SELL', price=0.40, size=100)]
    out = pr.simulate(
        {a: (ya, na), b: (yb, nb)}, {a: 1500, b: 2500}, {a: 0.01, b: 0.01},
        {a: 1500, b: 2500}, prints, books,
        {ya: (a, 'yes'), na: (a, 'no'), yb: (b, 'yes'), nb: (b, 'no')},
        1000, 1060, 0.0, size=100.0, improve=0,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97, max_end=2000)
    assert out['buy_sh'] == 100.0, out
    print('max-end excludes later unsettled markets       : OK')


def test_max_end_prefilters_keep_before_quote_allocation():
    keep = {'a', 'b', 'c'}
    ends = {'a': 100, 'b': 200}
    assert chr.limit_keep(keep, ends, 150) == {'a'}
    assert chr.limit_keep(keep, ends, None) == keep


def test_future_settle_cutoff_requires_resolution_times():
    assert pr.settlement_lookahead_error(100, 100, None) is None
    err = pr.settlement_lookahead_error(100, 50, None)
    assert err and 'before --end' in err, err
    err = pr.settlement_lookahead_error(100, 200, None)
    assert err and 'future settlement lookahead' in err, err
    assert pr.settlement_lookahead_error(100, 200, {'c': 150}) is None
    assert pr.settlement_lookahead_error(
        100, 200, None, allow_noncausal=True) is None


def test_replay_pair_limits_default_and_merge_first():
    assert chr.replay_pair_limits(0.98, 0.02) == (0.98, 0.02)
    assert chr.replay_pair_limits(1.0, 0.0) == (1.0, 0.0)
    for cap, edge in ((1.01, 0.0), (-0.01, 0.0), (1.0, -0.01),
                      (float('nan'), 0.0)):
        with pytest.raises(SystemExit):
            chr.replay_pair_limits(cap, edge)


def test_make_quotes_prefers_universe_tick_over_stale_book_tick():
    """A tick migration must not produce off-grid maker prices."""
    saved = dict(pr.shadow.CFG)
    cond, yes, no = 'c', 'Y', 'N'
    book = dict(ts=1000, cond=cond, slug='highest-temperature-in-x-on-october-13-2026-20c',
                tick=0.001, yes_bid=0.024, yes_ask=0.037,
                no_bid=0.963, no_ask=0.976, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100, vol24=1000)
    try:
        pr.shadow.CFG.update(dict(
            size=5, min_size=5, min_edge=0.0, tick=0.001, improve=0,
            min_vol24=0, max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
            max_quotes=250, max_exposure=8000.0, min_leg_price=0.0,
            max_leg_price=1.0, max_mid=1.0, min_yes_mid=0.0,
            max_touch_depth=None, stable_3h_tol=None))
        quotes = pr.shadow.make_quotes(
            {cond: book}, {cond: (yes, no)}, {cond: 1000.0},
            {cond: 0.05}, {'positions': {}}, tick={cond: 0.01}, gate=False)
    finally:
        pr.shadow.CFG.clear()
        pr.shadow.CFG.update(saved)
    assert quotes, 'expected at least one quote'
    rows = pr.shadow.ladder_order_rows(quotes, {cond: 0.01}, 0)
    assert rows
    for order in rows:
        assert order['tick'] == 0.01, order
        assert abs(order['price'] / 0.01 - round(order['price'] / 0.01)) < 1e-8, order


def test_replay_effective_config_matches_audited_windows():
    """The historical evidence must reproduce the sleeve config it claims."""
    base = ('data/research/end_horizon/'
            'final_audit_2026-10-27_frozen_settlementfix')
    configs_path = os.path.join(base, 'window_configs.json')
    if not os.path.exists(configs_path):
        pytest.skip('local frozen replay evidence is not present')
    windows = json.load(open(configs_path, encoding='utf-8'))
    payload_paths = {name: os.path.join(base, name) for name in windows}
    missing = [name for name, path in payload_paths.items()
               if not os.path.exists(path)]
    if len(missing) == len(payload_paths):
        pytest.skip(
            f'local frozen replay payloads retired by cleanup: '
            f'{len(missing)}/{len(payload_paths)} missing')
    if missing:
        pytest.fail(
            f'partial local frozen replay evidence: {len(missing)}/'
            f'{len(payload_paths)} payloads missing: {sorted(missing)[:5]}')
    try:
        for name, meta in sorted(windows.items()):
            importlib.reload(chr.cs)
            payload = json.load(open(payload_paths[name], encoding='utf-8'))
            want = payload['effective_config']
            chr.configure_replay_from_args(types.SimpleNamespace(**meta['config']))
            got = dict(
                q=chr.cfg_view(chr.cs.Q_CFG),
                low=chr.cfg_view(chr.cs.LOW_CFG),
                combined=chr.cfg_view(chr.cs.COMBINED_CFG),
                priority=list(chr.cs.SLEEVE_ORDER))
            assert got['q'] == want['q'], (name, 'q', got['q'], want['q'])
            assert got['low'] == want['low'], (name, 'low', got['low'], want['low'])
            assert got['priority'] == want['priority'], (name, 'priority')
            assert got['combined'] == want['combined'], (
                name, 'combined', got['combined'], want['combined'])
    finally:
        importlib.reload(chr.cs)


def test_replay_yes_pair_completion_flags():
    importlib.reload(chr.cs)
    try:
        args = types.SimpleNamespace(
            q_size=None, q_max_leg=None, q_min_leg=None,
            q_min_hours=None, q_max_hours=None, q_base_size=None,
            q_fav_size=None, q_fav_size_min=None, q_tail_size=None,
            q_tail_size_min=None, q_premium_size=None,
            q_premium_size_min=None, q_improve=None,
            low_size=None, low_min_edge=None, low_min_hours=None,
            low_max_hours=None, low_min_leg=None, low_max_leg=None,
            low_improve=None, low_pair_at_cap=False,
            low_pair_min_edge=None, low_pair_min_hold_hours=None,
            low_pair_cap_fraction=None,
            low_hedge_max_no=None, low_allow_single_leg=False,
            low_pair_only=False, low_no_continuation=False,
            low_continuation_max_no=None, low_continuation_size=None,
            low_no_pair_completion=False,
            yes_sleeve=True, yes_size=5, yes_min_leg=0.10,
            yes_max_leg=0.20, yes_min_edge=0.01,
            yes_min_hours=24, yes_max_hours=48, yes_improve=0,
            yes_pair_at_cap=True, yes_pair_min_edge=0.02,
            sleeve_priority='low-q', queue_mult=2.0,
            exposure=7500.0, max_event=500.0, max_quotes=300)
        chr.configure_replay_from_args(args)
        assert chr.cs.YES_CFG['enabled']
        assert chr.cs.YES_CFG['pair_complete_at_cap']
        assert chr.cs.YES_CFG['pair_complete_min_edge'] == 0.02
        assert list(chr.cs.SLEEVE_ORDER) == ['low', 'q', 'yes']
        args.low_pair_cap_fraction = 0.5
        chr.configure_replay_from_args(args)
        assert chr.cs.LOW_CFG['pair_complete_cap_fraction'] == 0.5
        args.low_pair_cap_fraction = 1.01
        try:
            chr.configure_replay_from_args(args)
        except SystemExit as exc:
            assert 'low-pair-cap-fraction' in str(exc)
        else:
            raise AssertionError('out-of-range cap fraction was accepted')
    finally:
        importlib.reload(chr.cs)


def test_replay_q_pair_completion_flags():
    importlib.reload(chr.cs)
    try:
        args = types.SimpleNamespace(
            q_size=None, q_max_leg=None, q_min_leg=None,
            q_min_hours=None, q_max_hours=None, q_base_size=None,
            q_fav_size=None, q_fav_size_min=None, q_tail_size=None,
            q_tail_size_min=None, q_premium_size=None,
            q_premium_size_min=None, q_improve=None, q_min_edge=0.0,
            q_pair_at_cap=True, q_pair_min_edge=0.025,
            low_size=None, low_min_edge=None, low_min_hours=None,
            low_max_hours=None, low_min_leg=None, low_max_leg=None,
            low_improve=None, low_pair_at_cap=False,
            low_pair_min_edge=None, low_pair_min_hold_hours=None,
            low_pair_cap_fraction=None, low_hedge_max_no=None,
            low_allow_single_leg=False, low_pair_only=False,
            low_no_continuation=False, low_continuation_max_no=None,
            low_continuation_size=None, low_no_pair_completion=False,
            yes_sleeve=False, yes_size=None, yes_min_leg=None,
            yes_max_leg=None, yes_min_edge=None, yes_min_hours=None,
            yes_max_hours=None, yes_improve=None, yes_pair_at_cap=False,
            yes_pair_min_edge=None, sleeve_priority='low-q', queue_mult=2.0,
            exposure=7500.0, max_event=500.0, max_quotes=300)
        chr.configure_replay_from_args(args)
        assert chr.cs.Q_CFG['min_edge'] == 0.0
        assert chr.cs.Q_CFG['pair_complete_at_cap']
        assert chr.cs.Q_CFG['pair_complete_min_edge'] == 0.025
        assert not chr.cs.LOW_CFG.get('pair_complete_at_cap', False)
    finally:
        importlib.reload(chr.cs)


def test_replay_q_no_only_blocks_fresh_yes_initiation():
    importlib.reload(chr.cs)
    try:
        args = types.SimpleNamespace(
            q_size=None, q_max_leg=None, q_min_leg=None,
            q_min_hours=None, q_max_hours=None, q_base_size=None,
            q_fav_size=None, q_fav_size_min=None, q_tail_size=None,
            q_tail_size_min=None, q_premium_size=None,
            q_premium_size_min=None, q_improve=None, q_min_edge=None,
            q_pair_at_cap=False, q_pair_min_edge=None, q_no_only=True,
            low_size=None, low_min_edge=None, low_min_hours=None,
            low_max_hours=None, low_min_leg=None, low_max_leg=None,
            low_improve=None, low_pair_at_cap=False,
            low_pair_min_edge=None, low_pair_min_hold_hours=None,
            low_pair_cap_fraction=None, low_hedge_max_no=None,
            low_allow_single_leg=False, low_pair_only=False,
            low_no_continuation=False, low_continuation_max_no=None,
            low_continuation_size=None, low_no_pair_completion=False,
            yes_sleeve=False, yes_size=None, yes_min_leg=None,
            yes_max_leg=None, yes_min_edge=None, yes_min_hours=None,
            yes_max_hours=None, yes_improve=None, yes_pair_at_cap=False,
            yes_pair_min_edge=None, sleeve_priority='q-low', queue_mult=1.0,
            exposure=7500.0, max_event=500.0, max_quotes=300)
        chr.configure_replay_from_args(args)
        assert chr.cs.Q_CFG['min_yes_mid'] == 1.0
    finally:
        importlib.reload(chr.cs)


def test_replay_low_no_only_blocks_fresh_yes_initiation():
    importlib.reload(chr.cs)
    try:
        args = types.SimpleNamespace(
            q_size=None, q_max_leg=None, q_min_leg=None,
            q_min_hours=None, q_max_hours=None, q_base_size=None,
            q_fav_size=None, q_fav_size_min=None, q_tail_size=None,
            q_tail_size_min=None, q_premium_size=None,
            q_premium_size_min=None, q_improve=None, q_min_edge=None,
            q_pair_at_cap=False, q_pair_min_edge=None, q_no_only=False,
            low_size=None, low_min_edge=None, low_min_hours=None,
            low_max_hours=None, low_min_leg=None, low_max_leg=None,
            low_improve=None, low_pair_at_cap=False,
            low_pair_min_edge=None, low_pair_min_hold_hours=None,
            low_pair_cap_fraction=None, low_hedge_max_no=None,
            low_allow_single_leg=False, low_pair_only=False,
            low_no_continuation=False, low_continuation_max_no=None,
            low_continuation_size=None, low_no_pair_completion=False,
            low_no_only=True,
            yes_sleeve=False, yes_size=None, yes_min_leg=None,
            yes_max_leg=None, yes_min_edge=None, yes_min_hours=None,
            yes_max_hours=None, yes_improve=None, yes_pair_at_cap=False,
            yes_pair_min_edge=None, sleeve_priority='q-low', queue_mult=1.0,
            exposure=7500.0, max_event=500.0, max_quotes=300)
        chr.configure_replay_from_args(args)
        assert chr.cs.LOW_CFG['min_yes_mid'] == 1.0
    finally:
        importlib.reload(chr.cs)


def test_replay_gate_requires_explicit_pyes_file(monkeypatch):
    monkeypatch.setattr(sys, 'argv', [
        'combined_historical_replay.py',
        '--start', '2026-10-15T12:00:00Z',
        '--end', '2026-10-16T12:00:00Z',
        '--out', '/tmp/should-not-be-written.json',
        '--gate',
    ])
    with pytest.raises(SystemExit, match='--pyes-file'):
        chr.main()


def test_simulate_rejects_nonpositive_cycle():
    try:
        pr.simulate({}, {}, {}, {}, [], [], {}, 0, 1, 0.0, cycle=0)
    except ValueError as exc:
        assert 'cycle' in str(exc)
    else:
        raise AssertionError('non-positive cycle was accepted')


def test_condition_exposure_cap_blocks_repeated_fills(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, None, dict(side='BUY', token=no, price=0.40, size=100))]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='highest-temperature-in-x-on-october-13-2026-20c',
                yes_bid=0.60, yes_ask=0.64, no_bid=0.40, no_ask=0.44,
                yes_bid_sz=0, no_bid_sz=0, yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=no, side='SELL', price=0.40, size=100),
              dict(ts=1031, cond=cond, asset=no, side='SELL', price=0.40, size=100)]
    kw = dict(size=100.0, improve=0, min_leg=0.80, max_leg=0.95,
              max_yes_mid=0.97)
    uncapped = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, **kw)
    capped = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, max_condition=40.0, **kw)
    assert uncapped['buy_sh'] == 200.0, uncapped
    assert capped['buy_sh'] == 100.0, capped
    print('condition exposure cap blocks repeated fills   : OK')


def test_fav_size_min_override_reaches_quote_engine(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = {}

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        seen['fav_size_min'] = pr.shadow.CFG.get('fav_size_min')
        return []

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, fav_size=200.0, fav_size_min=0.80,
        improve=1, min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert seen['fav_size_min'] == 0.80, seen
    print('fav-size-min override reaches quote engine            : OK')


def test_max_quotes_override_reaches_quote_engine(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = {}

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        seen['max_quotes'] = pr.shadow.CFG.get('max_quotes')
        return []

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, max_quotes=500,
        improve=1, min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert seen['max_quotes'] == 500, seen
    print('max-quotes override reaches quote engine              : OK')


def test_premium_max_hours_reaches_quote_engine(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = {}

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        seen['premium_max_hours'] = pr.shadow.CFG.get('premium_max_hours')
        return []

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=20.0, premium_size=67.0,
        premium_size_min=0.90, premium_max_hours=12.0,
        improve=1, min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert seen['premium_max_hours'] == 12.0, seen
    print('premium-max-hours override reaches quote engine       : OK')


def test_settlement_after_replay_end_is_realized_not_marked():
    positions = {'c': dict(yes=10.0, no=0.0, yes_cost=8.0, no_cost=0.0)}
    out = pr.account_residuals(
        positions, {'c': 2000}, {'c': {'yes': True, 'no': False}},
        {'c': (0.90, 0.10)}, settle_cutoff=6000,
        event_of={'c': 'city-2026-10-20'})
    assert out['settled_cost'] == 8.0, out
    assert out['settle_pnl'] == 2.0, out
    assert out['mark_cost'] == 0.0, out
    assert out['unresolved_cost'] == 0.0, out
    assert out['settle_event'] == {'city-2026-10-20': 2.0}, out


def test_final_residual_settlement_waits_for_grace():
    positions = {'c': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0)}
    settled = {'c': {'yes': False, 'no': True}}
    # The market ends at the cutoff.  Paper/live would not settle it until
    # end + grace, so final residual accounting must not realize it early.
    out = pr.account_residuals(
        positions, {'c': 2000}, settled, {}, settle_cutoff=3000,
        settle_grace=3600)
    assert out['settled_cost'] == 0.0, out
    assert out['settle_pnl'] == 0.0, out
    assert out['unknown_cost'] == 8.0, out
    # Zero grace is the explicit accounting-only mode and still settles.
    out = pr.account_residuals(
        positions, {'c': 2000}, settled, {}, settle_cutoff=3000,
        settle_grace=0)
    assert out['settled_cost'] == 8.0, out
    assert out['settle_pnl'] == 2.0, out


def test_gate_coverage_waits_for_settlement_grace():
    positions = {'c': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0)}
    # End is before the gate, but the one-hour paper/live grace has not elapsed.
    out = pr.gate_settlement_coverage(
        positions, {'c': 2000}, {'c': {'yes': False, 'no': True}},
        now=3000, grace=3600)
    assert out['settled_cost'] == 0.0, out
    assert out['future_open_cost'] == 8.0, out
    assert out['coverage'] == 1.0, out
    out = pr.gate_settlement_coverage(
        positions, {'c': 2000}, {'c': {'yes': False, 'no': True}},
        now=6000, grace=3600)
    assert out['settled_cost'] == 8.0, out


def test_simulate_passes_settle_grace_to_gate_coverage(monkeypatch, tmp_path):
    seen = {}
    real = pr.gate_settlement_coverage

    def wrapped(positions, ends, settled, now, grace=3600):
        seen['grace'] = grace
        return real(positions, ends, settled, now, grace=grace)

    monkeypatch.setattr(pr, 'gate_settlement_coverage', wrapped)
    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    cond, yes, no = 'c', 'Y', 'N'
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.60, yes_ask=0.64,
                no_bid=0.40, no_ask=0.44, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, min_edge=0.0, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0, quote_fn=lambda *args: [],
        settled_path=str(settled), settle_grace=0)
    assert seen['grace'] == 0, seen


def test_simulate_marks_equity_from_fresh_books_only(monkeypatch, tmp_path):
    seen = []
    real = pr.marked_equity_pnl

    def wrapped(st, books, initial_cash):
        seen.append((int(pr.shadow.time.time()), dict(books)))
        return real(st, books, initial_cash)

    monkeypatch.setattr(pr, 'marked_equity_pnl', wrapped)
    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    cond, yes, no = 'c', 'Y', 'N'
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.60, yes_ask=0.64,
                no_bid=0.40, no_ask=0.44, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, min_edge=0.0, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0, quote_fn=lambda *args: [],
        settled_path=str(settled), book_age=5, cycle=10)
    assert seen[0][1].get(cond) is not None, seen
    assert all(cond not in books for ts, books in seen if ts > 1005), seen


def test_simulate_rejects_invalid_settle_grace():
    for bad in (-1, float('nan'), float('inf')):
        with pytest.raises(ValueError, match='settle_grace'):
            pr.simulate({}, {}, {}, {}, [], [], {}, 0, 1, 0.0,
                        settle_grace=bad)


def test_unsettled_position_is_not_counted_as_a_mark_loss():
    positions = {'c': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0)}
    out = pr.account_residuals(
        positions, {'c': 3000}, {}, {'c': (0.90, 0.10)},
        settle_cutoff=2000)
    assert out['settle_pnl'] == 0.0, out
    assert out['mark_pnl'] == -7.0, out
    assert out['unresolved_cost'] == 8.0, out
    assert out['settled_cost'] == 0.0, out

    # An ambiguous cache row must not be paid as NO.  It stays unresolved and
    # is marked only from the book (or left unknown when no book exists).
    out = pr.account_residuals(
        positions, {'c': 3000}, {'c': {'yes': False, 'no': False}},
        {'c': (0.90, 0.10)}, settle_cutoff=4000)
    assert out['settle_pnl'] == 0.0, out
    assert out['settled_cost'] == 0.0, out
    assert out['mark_pnl'] == -7.0, out


def test_merge_plus_residual_cost_reconciles_to_buys(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, dict(side='BUY', token=yes, price=0.40, size=100),
                 dict(side='BUY', token=no, price=0.50, size=100))]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.50, no_ask=0.54, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.40, size=100),
              dict(ts=1002, cond=cond, asset=no, side='SELL', price=0.50, size=100)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 3000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=100.0, improve=0,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, settle_cutoff=3000)
    assert out['buy_cost'] == 90.0, out
    assert out['merge_cost'] + out['residual_cost'] == out['buy_cost'], out
    assert out['realized_total'] == 10.0, out


def test_final_settlement_updates_cash_and_realized(monkeypatch, tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=no, price=0.80, size=10)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, None, quote)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.18, yes_ask=0.20,
                no_bid=0.80, no_ask=0.82, yes_bid_sz=0, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=no, side='SELL',
                   price=0.80, size=10)]
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: {'yes': False, 'no': True}}))
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 0.01}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=10.0, improve=0,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0,
        settle_cutoff=6000, settled_path=str(settled))
    assert out['settle_pnl'] == 2.0, out
    assert out['cash'] == 8002.0, out
    assert out['realized_total'] == 2.0, out


def test_simulate_gives_quote_engine_parseable_end_dates(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = {}

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        seen['end'] = st['_end'][cond]
        return []

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, min_leg=0.0, max_leg=1.0, max_yes_mid=1.0)
    assert pr.shadow.end_epoch(seen['end']) == 2000, seen


def test_exclude_conditions_skips_quotes_and_reports_quoted_set(monkeypatch):
    c1, c2 = 'c1', 'c2'
    y1, n1, y2, n2 = 'Y1', 'N1', 'Y2', 'N2'

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [
            (1.0, c1, dict(side='BUY', token=y1, price=0.80, size=100), None),
            (1.0, c2, dict(side='BUY', token=y2, price=0.80, size=100), None),
        ]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    books = [
        dict(ts=1000, cond=c1, slug='x', yes_bid=0.20, yes_ask=0.22,
             no_bid=0.78, no_ask=0.80, yes_bid_sz=0, no_bid_sz=0,
             yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1000, cond=c2, slug='x', yes_bid=0.20, yes_ask=0.22,
             no_bid=0.78, no_ask=0.80, yes_bid_sz=0, no_bid_sz=0,
             yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [
        dict(ts=1001, cond=c1, asset=y1, side='SELL', price=0.80, size=100),
        dict(ts=1002, cond=c2, asset=y2, side='SELL', price=0.80, size=100),
    ]
    out = pr.simulate(
        {c1: (y1, n1), c2: (y2, n2)}, {c1: 1000, c2: 1000},
        {c1: 0.01, c2: 0.01}, {c1: 3000, c2: 3000}, prints, books,
        {y1: (c1, 'yes'), n1: (c1, 'no'), y2: (c2, 'yes'), n2: (c2, 'no')},
        1000, 1060, 0.0, size=100.0, improve=0,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0,
        exclude={c1}, settle_cutoff=3000)
    assert out['buy_sh'] == 100.0, out
    assert out['quoted_conditions'] == [c2], out['quoted_conditions']


def test_min_edge_reaches_quote_engine(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = {}

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        seen['min_edge'] = pr.shadow.CFG.get('min_edge')
        return []

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, min_edge=0.03, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0)
    assert seen['min_edge'] == 0.03, seen
    print('min-edge reaches quote engine                 : OK')


def test_gated_quote_fn_receives_historical_pyes(monkeypatch):
    cond, yes, no = 'c', 'Y', 'N'
    seen = {}

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        seen['p_yes'] = pys.get(cond)
        return []

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        [], [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, min_edge=0.03, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0, pyes={cond: [(1000, 0.41)]}, gate=True,
        quote_fn=quote_fn)
    assert seen['p_yes'] == 0.41, seen
    print('gated quote_fn receives historical p_yes      : OK')


def test_marked_equity_matches_live_definition():
    st = dict(cash=7940.0,
              positions={'c': dict(yes=150.0, no=0.0,
                                   yes_cost=60.0, no_cost=0.0)})
    books = {'c': dict(yes_bid=0.41, yes_ask=0.43,
                       no_bid=0.57, no_ask=0.59)}
    # -$60 cash outflow + 150 * 0.42 mark = +$3 P&L.
    assert abs(pr.marked_equity_pnl(st, books, 8000.0) - 3.0) < 1e-9


def test_marked_equity_metrics_expose_flat_last_and_cost():
    st = dict(cash=7960.0,
              positions={'c': dict(yes=100.0, no=0.0,
                                   yes_cost=40.0, no_cost=0.0)})
    fresh = {'c': dict(ts=1000, yes_bid=0.29, yes_ask=0.31)}
    latest = {'c': dict(ts=900, yes_bid=0.49, yes_ask=0.51)}
    got = pr.marked_equity_metrics(st, fresh, latest, 8000.0, now=1000)
    assert abs(got['flat'] - (-10.0)) < 1e-9, got
    assert abs(got['last_mid'] - (-10.0)) < 1e-9, got
    assert abs(got['cost']) < 1e-9, got
    assert got['coverage'] == 1.0 and got['n_fresh'] == 1, got

    got = pr.marked_equity_metrics(st, {}, latest, 8000.0, now=1000)
    assert abs(got['flat'] - 10.0) < 1e-9, got
    assert abs(got['last_mid'] - 10.0) < 1e-9, got
    assert abs(got['cost']) < 1e-9, got
    assert got['coverage'] == 0.0 and got['n_stale'] == 1, got
    assert got['max_age'] == 100.0, got

    got = pr.marked_equity_metrics(st, {}, {}, 8000.0, now=1000)
    assert abs(got['flat'] - 10.0) < 1e-9, got
    assert abs(got['last_mid'] - 10.0) < 1e-9, got
    assert abs(got['cost']) < 1e-9, got
    assert got['n_nobook'] == 1 and got['nobook_cost'] == 40.0, got


def test_gate_settlement_coverage_excludes_future_markets():
    positions = {
        'settled': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'due': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'future': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
    }
    ends = {'settled': 90, 'due': 90, 'future': 500}
    coverage = pr.gate_settlement_coverage(
        positions, ends, {'settled': {'yes': False, 'no': True}},
        now=100, grace=0)
    assert coverage['settled_cost'] == 8.0
    assert coverage['due_open_cost'] == 8.0
    assert coverage['future_open_cost'] == 8.0
    assert coverage['coverage'] == 0.5


def test_coverage_lag_sensitivity_uses_end_times():
    positions = {
        'old': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'mid': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'new': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'future': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
    }
    ends = {'old': 400000, 'mid': 490000, 'new': 498000, 'future': 600000}
    cov = pr.coverage_lag_sensitivity(positions, ends, now=500000)
    assert cov['0'] == 1.0
    assert abs(cov['6'] - 8.0 / 24.0) < 1e-9
    assert abs(cov['24'] - 8.0 / 24.0) < 1e-9


def test_coverage_lag_sensitivity_includes_intra_settled_cost():
    positions = {
        'old': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'mid': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'new': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
    }
    ends = {'old': 400000, 'mid': 490000, 'new': 498000,
            'settled': 499000}
    cov = pr.coverage_lag_sensitivity(
        positions, ends, now=500000, extra_settled={'settled': 8.0})
    assert cov['0'] == 1.0
    assert abs(cov['6'] - 8.0 / 32.0) < 1e-9
    assert abs(cov['24'] - 8.0 / 32.0) < 1e-9


def _mid_book(ts):
    return dict(ts=ts, cond='c', slug='x', yes_bid=0.60, yes_ask=0.62,
                no_bid=0.38, no_ask=0.40, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)


def test_mid_hist_mode_defaults_to_book_timestamp(tmp_path):
    seen = []

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        seen.append((int(pr.shadow.time.time()),
                     list((st.get('_mid_hist') or {}).get('c', []))))
        return []

    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    pr.simulate(
        {'c': ('Y', 'N')}, {'c': 1000}, {'c': 0.01}, {'c': 2000},
        [], [_mid_book(1005)], {'Y': ('c', 'yes'), 'N': ('c', 'no')},
        1000, 1060, 0.0, min_edge=0.0, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0, quote_fn=quote_fn, settled_path=str(settled))
    assert seen[0][1] == [], seen
    assert seen[1][1] == [[1005, 0.39]], seen


def test_mid_hist_mode_cycle_samples_at_boundary_and_warms_up(tmp_path):
    seen = []

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        seen.append((int(pr.shadow.time.time()),
                     list((st.get('_mid_hist') or {}).get('c', []))))
        return []

    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    kw = dict(min_edge=0.0, min_leg=0.0, max_leg=1.0, max_yes_mid=1.0,
              quote_fn=quote_fn, settled_path=str(settled),
              mid_hist_mode='cycle')
    pr.simulate(
        {'c': ('Y', 'N')}, {'c': 1000}, {'c': 0.01}, {'c': 2000},
        [], [_mid_book(1005)], {'Y': ('c', 'yes'), 'N': ('c', 'no')},
        1000, 1060, 0.0, **kw)
    assert seen[0][1] == [], seen
    assert seen[1][1] == [[1030, 0.39]], seen

    seen.clear()
    pr.simulate(
        {'c': ('Y', 'N')}, {'c': 1000}, {'c': 0.01}, {'c': 2000},
        [], [_mid_book(900)], {'Y': ('c', 'yes'), 'N': ('c', 'no')},
        1000, 1060, 0.0, **kw)
    # The warm-up samples on a cycle boundary, not at the book's own 900s
    # timestamp, and it is present before the replay starts.
    assert seen[0][1] == [[910, 0.39]], seen


def test_mid_hist_mode_rejects_unknown_mode():
    with pytest.raises(ValueError, match='mid_hist_mode'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 0, 1, 0.0,
                    mid_hist_mode='bogus')


def test_settle_during_waits_for_grace_and_resolution(tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: {'yes': True, 'no': False}}))

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 1300},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 2000, 0.0, size=10.0, exposure=4.0, improve=0,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        settled_path=str(settled), resolution_times={cond: 1500},
        settle_grace=100, settle_during=True)
    assert out['intra_settle_events'] == 1, out
    event = out['settle_log'][0]
    assert event['ts'] == 1510, event
    assert event['ts'] > event['end'] + 100, event
    assert event['resolution_ts'] == 1500, event


def test_settle_during_without_resolution_times_does_not_use_future_winner(tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: {'yes': True, 'no': False}}))

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 1300},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 2000, 0.0, size=10.0, exposure=4.0, improve=0,
        min_leg=0.0, max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        settled_path=str(settled), resolution_times=None,
        settle_during=True)
    assert out['settle_log'] == [], out
    assert out['intra_settle_events'] == 0, out
    # end + grace (1300 + 3600) is after the cutoff, so the final residual
    # must remain unresolved even though the cache already contains a winner.
    assert out['settled'] == {}, out
    assert out['settle_pnl'] == 0.0, out


def test_simulate_rejects_cutoff_before_window_and_bad_settled_cache(tmp_path):
    with pytest.raises(ValueError, match='settle_cutoff'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 1000, 2000, 0.0,
                    settle_cutoff=1500)
    with pytest.raises(ValueError, match='mark_cutoff'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 1000, 2000, 0.0,
                    settle_cutoff=2000, mark_cutoff=1500)
    with pytest.raises(ValueError, match='settle_cutoff'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 1000, 2000, 0.0,
                    settle_cutoff=float('nan'))
    missing = tmp_path / 'missing.json'
    with pytest.raises(ValueError, match='settled cache unreadable'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 1000, 2000, 0.0,
                    settle_during=True, settled_path=str(missing))
    bad = tmp_path / 'bad.json'
    bad.write_text('[]')
    with pytest.raises(ValueError, match='not object'):
        pr.simulate({}, {}, {}, {}, [], [], {}, 1000, 2000, 0.0,
                    settle_during=True, settled_path=str(bad))


def test_settle_during_releases_exposure_for_later_fill(tmp_path):
    first, second = 'a', 'b'
    first_yes, first_no = 'AY', 'AN'
    second_yes, second_no = 'BY', 'BN'
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({first: {'yes': True, 'no': False}}))

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        pos = st['positions'].get(first, {})
        if pos.get('settled') or int(pr.shadow.time.time()) >= 1330:
            return [dict(cond=second, leg='yes', price=0.40, size=10.0,
                         tick=0.01)]
        return [dict(cond=first, leg='yes', price=0.40, size=10.0,
                     tick=0.01)]

    def book(cond):
        return dict(ts=1000, cond=cond, slug='x', yes_bid=0.40,
                    yes_ask=0.44, no_bid=0.56, no_ask=0.60,
                    yes_bid_sz=100, no_bid_sz=100, yes_ask_sz=100,
                    no_ask_sz=100)

    books = [book(first), book(second)]
    prints = [
        dict(ts=1001, cond=first, asset=first_yes, side='SELL',
             price=0.40, size=10.0),
        dict(ts=1331, cond=second, asset=second_yes, side='SELL',
             price=0.40, size=10.0),
    ]
    kw = dict(size=10.0, exposure=4.0, improve=0, min_leg=0.0,
              max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
              settled_path=str(settled), resolution_times={first: 1300},
              settle_grace=0)
    tok = {first: (first_yes, first_no), second: (second_yes, second_no)}
    amap = {first_yes: (first, 'yes'), first_no: (first, 'no'),
            second_yes: (second, 'yes'), second_no: (second, 'no')}
    without = pr.simulate(
        tok, {first: 1000, second: 1000}, {first: 0.01, second: 0.01},
        {first: 1300, second: 2000}, prints, books, amap,
        1000, 2000, 0.0, settle_during=False, **kw)
    with_settle = pr.simulate(
        tok, {first: 1000, second: 1000}, {first: 0.01, second: 0.01},
        {first: 1300, second: 2000}, prints, books, amap,
        1000, 2000, 0.0, settle_during=True, **kw)
    assert without['buy_sh'] == 10.0, without
    assert with_settle['buy_sh'] == 20.0, with_settle
    assert len(with_settle['settle_log']) == 1, with_settle
    assert with_settle['settle_log'][0]['ts'] == 1330, with_settle


def test_settle_runs_after_quotes_at_the_same_cycle_boundary(tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: {'yes': True, 'no': False}}))
    seen = []

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        pos = st['positions'].get(cond, {})
        seen.append((int(pr.shadow.time.time()), bool(pos.get('settled')),
                     float(remaining)))
        if int(pr.shadow.time.time()) == 1000:
            return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                         tick=0.01)]
        return []

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 1300},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 2000, 0.0, size=10.0, exposure=4.0, improve=0,
        settle_cutoff=2000, min_leg=0.0, max_leg=1.0, max_yes_mid=1.0,
        quote_fn=quote_fn, settled_path=str(settled),
        resolution_times={cond: 1300}, settle_grace=0, settle_during=True)

    # Paper/live mounts the next cycle's quotes before calling settle().  The
    # 1330 quote therefore cannot spend exposure that settlement releases at
    # 1330; the 1360 quote can.
    at_1330 = next(x for x in seen if x[0] == 1330)
    at_1360 = next(x for x in seen if x[0] == 1360)
    assert at_1330[1:] == (False, 0.0), seen
    assert at_1360[1:] == (True, 4.0), seen
    assert out['settle_log'][0]['ts'] == 1330, out


def test_merges_are_batched_after_all_prints_in_a_cycle(tmp_path):
    first, second = 'a', 'b'
    first_yes, first_no = 'AY', 'AN'
    second_yes, second_no = 'BY', 'BN'

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        rows = [
            dict(cond=first, leg='yes', price=0.40, size=10.0, tick=0.01),
            dict(cond=first, leg='no', price=0.50, size=10.0, tick=0.01),
            dict(cond=second, leg='yes', price=0.40, size=10.0, tick=0.01),
        ]
        return rows

    def book(cond):
        return dict(ts=1000, cond=cond, slug='x', yes_bid=0.40,
                    yes_ask=0.44, no_bid=0.50, no_ask=0.54,
                    yes_bid_sz=100, no_bid_sz=100,
                    yes_ask_sz=100, no_ask_sz=100)

    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    prints = [
        dict(ts=1001, cond=first, asset=first_yes, side='SELL',
             price=0.40, size=10.0),
        dict(ts=1002, cond=first, asset=first_no, side='SELL',
             price=0.50, size=10.0),
        dict(ts=1003, cond=second, asset=second_yes, side='SELL',
             price=0.40, size=10.0),
    ]
    tok = {first: (first_yes, first_no), second: (second_yes, second_no)}
    amap = {first_yes: (first, 'yes'), first_no: (first, 'no'),
            second_yes: (second, 'yes'), second_no: (second, 'no')}
    out = pr.simulate(
        tok, {first: 1000, second: 1000}, {first: 0.01, second: 0.01},
        {first: 2000, second: 2000}, prints,
        [book(first), book(second)], amap, 1000, 1060, 0.0,
        size=10.0, exposure=9.0, improve=0, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0, quote_fn=quote_fn, settled_path=str(settled))

    # Both first-condition legs fit, but the shared cap stays consumed until
    # the paper desk's one post-print merge.  The third print in the same
    # cycle must therefore find no remaining exposure.
    assert out['buy_sh'] == 20.0, out
    assert out['fills'] == 2, out
    assert abs(out['merged'] - 10.0) < 1e-9, out


def test_simulate_exposes_gate_equity_and_coverage(monkeypatch):
    out = run(False, monkeypatch)
    assert abs(out['eq_mkt_end'] - 3.0) < 1e-9, out
    assert out['maxdd_mkt'] == 0.0, out
    # The synthetic market ends after the replay, so it is future-open: the
    # gate excludes it from the due denominator and coverage is vacuously 1.
    assert out['settlement_coverage'] == 1.0, out
    assert out['due_open_cost'] == 0.0, out
    assert out['future_open_cost'] == 60.0, out


def test_vol_history_is_causal(tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    seen = []

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        seen.append(vol.get(cond, 0.0))
        if vol.get(cond, 0.0) < 25:
            return []
        return [dict(cond=cond, leg='no', price=0.40, size=10.0, tick=0.01)]

    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.60, yes_ask=0.64,
                no_bid=0.40, no_ask=0.44, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    book2 = dict(book, ts=1030)
    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 100}, {cond: 0.01}, {cond: 2000},
        [], [book, book2], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, min_edge=0.01, min_leg=0.0, max_leg=1.0,
        max_yes_mid=1.0, quote_fn=quote_fn,
        settled_path=str(settled),
        vol_hist={cond: [(1000, 0.0), (1030, 25.0)]})
    assert seen[0] == 0.0 and 25.0 in seen, seen
    assert out['quotes'] == 1, out
    assert pr.vol_at({cond: [(1000, 0.0)]}, cond, 2000) == 0.0
    assert pr.vol_at({}, 'unknown', 2000) == 0.0
    print('historical volume lookup is causal           : OK')


def test_tick_history_is_causal(tmp_path):
    p = tmp_path / 'universe_hist.jsonl'
    rows = [
        dict(ts=1000, rows=[dict(conditionId='c', tick=0.001)]),
        dict(ts=1030, rows=[dict(conditionId='c', tick=0.01)]),
        dict(ts=1060, rows=[dict(conditionId='c', tick=0.001)]),
    ]
    p.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
    hist = pr.load_tick_history(str(p))
    assert pr.tick_at(hist, 'c', 999) == 0.001
    assert pr.tick_at(hist, 'c', 1000) == 0.001
    assert pr.tick_at(hist, 'c', 1029) == 0.001
    assert pr.tick_at(hist, 'c', 1030) == 0.01
    assert pr.tick_at(hist, 'c', 1059) == 0.01
    assert pr.tick_at(hist, 'c', 1060) == 0.001
    assert pr.tick_at(hist, 'missing', 1060) == 0.001


def test_paper_arrival_filter_drops_only_late_gt_only_prints(tmp_path):
    """The paper tail drops a print only after >2h, not merely because a
    sweeper block's later rows make the block look old."""
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    def row(ts, cond, asset, wallet='w1', side='SELL', price=0.4, size=10):
        return dict(ts=ts, cond=cond, asset=asset, wallet=wallet, side=side,
                    price=price, size=size)

    gt_rows = [
        row(100, 'a', 'late'),
        row(10000, 'a', 'noise-a'),           # block fetched >2h after ts=100
        row(20000, 'b', 'fresh'),
        row(20010, 'b', 'noise-b'),
        row(30000, 'a', 'realtime'),
        row(38000, 'a', 'noise-a2'),
    ]
    trade_rows = [row(30000, 'a', 'realtime')]
    gt.write_text('\n'.join(json.dumps(r) for r in gt_rows) + '\n')
    trades.write_text('\n'.join(json.dumps(r) for r in trade_rows) + '\n')
    amap = {'late': ('a', 'yes'), 'fresh': ('b', 'yes'),
            'realtime': ('a', 'yes')}

    plain = pr.load_prints(0, 40000, {'a', 'b'}, amap,
                           paths=(str(gt), str(trades)))
    filtered = pr.load_prints(
        0, 40000, {'a', 'b'}, amap, paths=(str(gt), str(trades)),
        paper_arrival_filter=True, print_late_seconds=7200)

    assert {p['asset'] for p in plain} == {'late', 'fresh', 'realtime'}
    assert {p['asset'] for p in filtered} == {'fresh', 'realtime'}


def test_exact_ingest_filter_and_arrival_proof_are_conservative(tmp_path):
    """New tapes carry exact arrival; unknown historical arrival is not proof."""
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    def row(ts, cond, asset, ingest_ts=None, wallet='w1'):
        out = dict(ts=ts, cond=cond, asset=asset, wallet=wallet,
                   side='SELL', price=0.4, size=10)
        if ingest_ts is not None:
            out['ingest_ts'] = ingest_ts
        return out

    gt_rows = [
        row(100, 'a', 'exact-late', ingest_ts=7401),
        row(200, 'b', 'exact-fresh', ingest_ts=7300),
        row(300, 'c', 'unknown'),
        row(400, 'd', 'realtime-unknown'),
        row(500, 'e', 'trades-late', ingest_ts=7800),
        row(600, 'f', 'late-but-realtime', ingest_ts=7801),
    ]
    trade_rows = [
        row(400, 'd', 'realtime-unknown'),
        row(500, 'e', 'trades-late', ingest_ts=7800),
        # An older real-time row can lack ingest_ts.  Its presence in the
        # real-time feed is still stronger evidence than gt's late batch.
        row(600, 'f', 'late-but-realtime'),
    ]
    gt.write_text('\n'.join(json.dumps(r) for r in gt_rows) + '\n')
    trades.write_text('\n'.join(json.dumps(r) for r in trade_rows) + '\n')
    amap = {'exact-late': ('a', 'yes'), 'exact-fresh': ('b', 'yes'),
            'unknown': ('c', 'yes'), 'realtime-unknown': ('d', 'yes'),
            'trades-late': ('e', 'yes'),
            'late-but-realtime': ('f', 'yes')}

    plain = pr.load_prints(0, 10000, set('abcdef'), amap,
                           paths=(str(gt), str(trades)))
    exact = pr.load_prints(
        0, 10000, set('abcdef'), amap, paths=(str(gt), str(trades)),
        paper_arrival_filter=True, print_late_seconds=7200)
    proof = pr.load_prints(
        0, 10000, set('abcdef'), amap, paths=(str(gt), str(trades)),
        paper_arrival_filter=True, print_late_seconds=7200,
        require_arrival_proof=True)

    assert {p['asset'] for p in plain} == {
        'exact-late', 'exact-fresh', 'unknown', 'realtime-unknown',
        'trades-late', 'late-but-realtime'}
    assert {p['asset'] for p in exact} == {
        'exact-fresh', 'unknown', 'realtime-unknown', 'late-but-realtime'}
    assert {p['asset'] for p in proof} == {
        'exact-fresh', 'realtime-unknown', 'late-but-realtime'}
    late = pr.exact_late_print_keys((str(gt), str(trades)), 7200)
    assert late == {
        (100.0, 'exact-late', 'w1', 'SELL'),
        (500.0, 'trades-late', 'w1', 'SELL'),
    }


def test_simulate_uses_causal_tick_not_final_tick(tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    seen = []

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        seen.append((int(pr.shadow.time.time()), dict(tick)))
        return [dict(cond=cond, leg='yes', price=0.40, size=10.0,
                     tick=tick[cond])]

    books = [
        dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1030, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
             no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
             yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.001}, {cond: 2000},
        prints, books, {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=10.0, improve=0, min_leg=0.0,
        max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        settled_path=str(settled),
        tick_hist={cond: [(1000, 0.01), (1030, 0.001)]})

    assert seen[0] == (1000, {cond: 0.01}), seen
    assert seen[1] == (1030, {cond: 0.001}), seen
    assert out['fills'] == 1, out
    assert out['fill_log'][0]['tick'] == 0.01, out['fill_log'][0]


def test_fill_keeps_quote_tick_and_universe_tick_separate(tmp_path):
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(cond=cond, leg='yes', price=0.40, size=10.0, tick=0.01)

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [quote]

    book = dict(ts=1000, cond=cond, slug='x', tick=0.01,
                yes_bid=0.40, yes_ask=0.44, no_bid=0.56, no_ask=0.60,
                yes_bid_sz=100, no_bid_sz=100, yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL',
                   price=0.40, size=10.0)]
    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 0.001}, {cond: 0.001}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=10.0, improve=0, min_leg=0.0,
        max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        settled_path=str(settled),
        tick_hist={cond: [(1000, 0.001)]})
    fill = out['fill_log'][0]
    assert fill['tick'] == 0.01, fill
    assert fill['universe_tick'] == 0.001, fill


def test_fill_uses_the_matched_order_tick(tmp_path):
    """A later quote row in the same cycle must not label this fill."""
    cond_a, cond_b = 'a', 'b'
    yes_a, no_a = 'YA', 'NA'
    yes_b, no_b = 'YB', 'NB'
    quotes = [
        dict(cond=cond_a, leg='yes', price=0.40, size=10.0, tick=0.001),
        dict(cond=cond_b, leg='yes', price=0.40, size=10.0, tick=0.01),
    ]

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return quotes

    books = [
        dict(ts=1000, cond=cond_a, slug='a', tick=0.001,
             yes_bid=0.40, yes_ask=0.44, no_bid=0.56, no_ask=0.60,
             yes_bid_sz=100, no_bid_sz=100, yes_ask_sz=100, no_ask_sz=100),
        dict(ts=1000, cond=cond_b, slug='b', tick=0.01,
             yes_bid=0.40, yes_ask=0.44, no_bid=0.56, no_ask=0.60,
             yes_bid_sz=100, no_bid_sz=100, yes_ask_sz=100, no_ask_sz=100),
    ]
    prints = [dict(ts=1001, cond=cond_a, asset=yes_a, side='SELL',
                   price=0.40, size=10.0)]
    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    out = pr.simulate(
        {cond_a: (yes_a, no_a), cond_b: (yes_b, no_b)},
        {cond_a: 0.001, cond_b: 0.01},
        {cond_a: 0.001, cond_b: 0.01},
        {cond_a: 2000, cond_b: 2000},
        prints, books,
        {yes_a: (cond_a, 'yes'), no_a: (cond_a, 'no'),
         yes_b: (cond_b, 'yes'), no_b: (cond_b, 'no')},
        1000, 1060, 0.0, size=10.0, improve=0, min_leg=0.0,
        max_leg=1.0, max_yes_mid=1.0, quote_fn=quote_fn,
        settled_path=str(settled),
        tick_hist={cond_a: [(1000, 0.001)], cond_b: [(1000, 0.01)]})
    fill = out['fill_log'][0]
    assert fill['cond'] == cond_a, fill
    assert fill['tick'] == 0.001, fill
    assert fill['universe_tick'] == 0.001, fill


def test_quoted_conditions_are_sorted(tmp_path):
    conds = ('z', 'a', 'm')
    books = [dict(ts=1000, cond=c, slug='x', yes_bid=0.40, yes_ask=0.44,
                  no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                  yes_ask_sz=100, no_ask_sz=100) for c in conds]

    def quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes):
        return [dict(cond=c, leg='yes', price=0.40, size=5.0, tick=0.01)
                for c in conds]

    settled = tmp_path / 'settled.json'
    settled.write_text('{}')
    out = pr.simulate(
        {c: (c + 'Y', c + 'N') for c in conds},
        {c: 100 for c in conds}, {c: 0.01 for c in conds},
        {c: 2000 for c in conds}, [], books,
        {c + leg: (c, leg) for c in conds for leg in ('Y', 'N')},
        1000, 1060, 0.0, min_leg=0.0, max_leg=1.0, max_yes_mid=1.0,
        quote_fn=quote_fn, settled_path=str(settled))
    assert out['quoted_conditions'] == ['a', 'm', 'z'], out


if __name__ == '__main__':
    raise SystemExit('run with pytest')
