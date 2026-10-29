#!/usr/bin/env python3
"""Regression for print-source dedupe: wallet collisions are real trades."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_model as fm


def write(path, rows):
    with open(path, 'w') as fh:
        for row in rows:
            fh.write(json.dumps(row) + '\n')


def row(wallet, ts=100, size=50):
    return dict(ts=ts, cond='c1', asset='a1', price=0.9, size=size,
                side='BUY', wallet=wallet)


def test_wallet_collisions_and_source_authority():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xAA'), row('0xAA'), row('0xbb')])
        write(trades, [row('0xaa'), row('0xcc'), row('0xdd', ts=200)])
        out = fm.load_prints(gt, trades, amap={})
        got = [(x['ts'], x['wallet']) for x in out]
        assert got == [(100, '0xAA'), (100, '0xbb'), (200, '0xdd')], got


def test_supplement_rows_survive_when_authority_has_no_key():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xaa', ts=100)])
        write(trades, [row('0xbb', ts=200), row('0xcc', ts=200)])
        out = fm.load_prints(gt, trades, amap={})
        assert sorted(x['wallet'] for x in out) == ['0xaa', '0xbb', '0xcc']


def test_same_asset_under_two_conditions_is_one_trade():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        trades = os.path.join(td, 'trades.jsonl')
        write(gt, [row('0xaa'), dict(row('0xaa'), cond='c2')])
        write(trades, [])
        out = fm.load_prints(gt, trades, amap={'a1': ('c1', 'yes')})
        assert len(out) == 1, out
        assert out[0]['cond'] == 'c1', out


def test_asset_map_refuses_conflicting_token_ownership():
    with tempfile.TemporaryDirectory() as td:
        uni = os.path.join(td, 'universe.json')
        with open(uni, 'w') as fh:
            json.dump([
                dict(conditionId='c1', yes='y1', no='n1'),
                dict(conditionId='c2', yes='y1', no='n2'),
            ], fh)
        try:
            fm.asset_map(paths=(uni,))
        except ValueError as exc:
            assert 'maps to both' in str(exc)
        else:
            raise AssertionError('conflicting token ownership was accepted')


def test_strict_print_loader_rejects_complete_bad_row():
    with tempfile.TemporaryDirectory() as td:
        gt = os.path.join(td, 'gt.jsonl')
        write(gt, [row('0xaa')])
        with open(gt, 'a') as fh:
            fh.write('{broken\n')
        try:
            fm.load_prints(gt, amap={}, strict=True)
        except ValueError as exc:
            assert 'malformed JSONL' in str(exc), exc
        else:
            raise AssertionError('complete malformed print row was accepted')
        # A torn final append is tolerated.
        write(gt, [row('0xaa')])
        with open(gt, 'a') as fh:
            fh.write('{"ts": 101, "asset":')
        assert len(fm.load_prints(gt, amap={}, strict=True)) == 1


def test_tick_history_is_causal():
    hist = {'c': [(100, 0.001), (200, 0.01)]}
    assert fm.tick_at(hist, 'c', 99) == fm.TICK
    assert fm.tick_at(hist, 'c', 100) == 0.001
    assert fm.tick_at(hist, 'c', 199) == 0.001
    assert fm.tick_at(hist, 'c', 200) == 0.01


def test_book_loader_merges_empty_sidecar():
    with tempfile.TemporaryDirectory() as td:
        books = os.path.join(td, 'books.jsonl')
        empty = os.path.join(td, 'books_empty.jsonl')
        normal = dict(cond='c1', ts=100, yes_bid=0.1, yes_ask=0.12,
                      no_bid=0.88, no_ask=0.90)
        write(books, [normal, dict(normal, ts=300)])
        write(empty, [dict(cond='c1', ts=200, empty=True)])
        got = fm.load_books(path=books)
        assert [(b['ts'], b.get('empty', False)) for b in got] == [
            (100, False), (200, True), (300, False)]


def test_tombstone_blocks_fills_and_live_coverage():
    books = [
        dict(cond='c1', ts=100, yes_bid=0.1, yes_ask=0.12,
             no_bid=0.88, no_ask=0.90),
        dict(cond='c1', ts=150, empty=True),
        dict(cond='c1', ts=250, yes_bid=0.1, yes_ask=0.12,
             no_bid=0.88, no_ask=0.90),
        dict(cond='c1', ts=400, yes_bid=0.1, yes_ask=0.12,
             no_bid=0.88, no_ask=0.90),
    ]
    prints = [
        dict(ts=120, cond='c1', asset='yes-token', price=0.09, size=1,
             side='SELL', wallet='a'),
        dict(ts=200, cond='c1', asset='yes-token', price=0.09, size=1,
             side='SELL', wallet='b'),
        dict(ts=300, cond='c1', asset='yes-token', price=0.09, size=1,
             side='SELL', wallet='c'),
    ]
    result = fm.run(books=books, prints=prints,
                    amap={'yes-token': ('c1', 'yes')}, tick_hist={},
                    return_fills=True)
    fills = result['fills_by_leg'][('c1', 'yes')]
    assert [fill[0] for fill in fills] == [120, 300], fills
    assert abs(result['span_h'] - 200.0 / 3600.0) < 1e-12, result['span_h']


if __name__ == '__main__':
    test_wallet_collisions_and_source_authority()
    test_supplement_rows_survive_when_authority_has_no_key()
    test_same_asset_under_two_conditions_is_one_trade()
    test_asset_map_refuses_conflicting_token_ownership()
    test_strict_print_loader_rejects_complete_bad_row()
    test_tick_history_is_causal()
    test_book_loader_merges_empty_sidecar()
    test_tombstone_blocks_fills_and_live_coverage()
    print('fill_model print de-dup                  : OK')
