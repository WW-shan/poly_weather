#!/usr/bin/env python3
"""Regression tests for the historical pair-maker backtest."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pair_maker_backtest as pm


def _book(ts, cond='c'):
    return dict(ts=ts, cond=cond, slug='highest-temperature-test')


def _print(ts, cond='c'):
    return dict(ts=ts, cond=cond, asset='a', side='SELL',
                price=0.4, size=10)


def test_load_window_excludes_books_and_prints_after_tape_end(
        monkeypatch):
    now = 100000.0
    since = now - 86400.0
    tape_end = since + 86400.0
    monkeypatch.setattr(pm.time, 'time', lambda: now)
    monkeypatch.setattr(pm.fm, 'load_books', lambda: [
        _book(tape_end - 1), _book(tape_end), _book(tape_end + 1)])
    monkeypatch.setattr(pm.fm, 'load_prints', lambda *a, **k: [
        _print(tape_end - 1), _print(tape_end), _print(tape_end + 1)])

    prints, books, _keep, got_since = pm.load_window(1)

    assert got_since == since
    assert [b['ts'] for b in books] == [tape_end - 1]
    assert [p['ts'] for p in prints] == [tape_end - 1]


def test_settled_map_keeps_only_definite_two_sided_winners():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'settled.json')
        with open(path, 'w') as fh:
            json.dump({
                'good': {'yes': True, 'no': False},
                'one': {'yes': True},
                'ambiguous': {'yes': False, 'no': False},
            }, fh)
        assert pm.settled_map(path) == {'good': True}


def test_end_map_parses_utc_and_date_only_values():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'universe.jsonl')
        with open(path, 'w') as fh:
            fh.write(json.dumps(dict(rows=[
                dict(conditionId='a', end='2026-10-23T12:00:00Z'),
                dict(conditionId='b', end='2026-10-24'),
            ])) + '\n')
        ends = pm.end_map(path)
        assert set(ends) == {'a', 'b'}, ends


def test_simulate_respects_settlement_grace_and_resolution_time():
    fills = {('c', 'yes'): [(1.0, 0.4, 10.0)]}
    ends = {'c': 10.0}
    settled = {'c': True}

    out = pm.simulate(fills, settled, ends, {}, 10.0, 1.0, 100.0,
                      0.0, 20.0, settle_grace=0.0)
    assert out['settle_pnl'] == 6.0 and out['residual_sh'] == 0.0, out

    out = pm.simulate(fills, settled, ends, {}, 10.0, 1.0, 100.0,
                      0.0, 20.0, settle_grace=20.0)
    assert out['settle_pnl'] == 0.0 and out['residual_sh'] == 10.0, out
    out = pm.simulate(fills, settled, ends, {}, 10.0, 1.0, 100.0,
                      0.0, 20.0, settle_grace=20.0,
                      resolution_times={'c': 15.0})
    assert out['settle_pnl'] == 6.0 and out['residual_sh'] == 0.0, out

    out = pm.simulate(fills, settled, ends, {}, 10.0, 1.0, 100.0,
                      0.0, 20.0, settle_grace=20.0,
                      resolution_times={'c': 25.0})
    assert out['settle_pnl'] == 0.0 and out['residual_sh'] == 10.0, out
    out = pm.simulate(fills, settled, ends, {}, 10.0, 1.0, 100.0,
                      0.0, 20.0, resolution_times={})
    assert out['settle_pnl'] == 0.0 and out['residual_sh'] == 10.0, out


def test_simulate_rejects_fills_after_market_end():
    fills = {('c', 'yes'): [(5.0, 0.4, 10.0), (15.0, 0.4, 10.0)]}
    out = pm.simulate(fills, {}, {'c': 10.0}, {}, 10.0, 1.0, 100.0,
                      0.0, 20.0)
    assert out['fills'] == 1 and out['buy_sh'] == 10.0, out
