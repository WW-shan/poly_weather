#!/usr/bin/env python3
"""Tests for the 24-48h low-band conservative queue lower bound."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import low_band_queue_lower as lql


def test_queue_fill_size_consumes_depth_and_caps_twenty():
    assert lql.queue_fill_size(100, 20) == 20.0
    assert lql.queue_fill_size(25, 20) == 5.0
    assert lql.queue_fill_size(20, 20) == 0.0
    assert lql.queue_fill_size(10, 20) == 0.0


def test_size_bucket_boundaries():
    assert lql.size_bucket(4.9) == '<5'
    assert lql.size_bucket(5) == '5-10'
    assert lql.size_bucket(10) == '10-20'
    assert lql.size_bucket(20) == '20-50'
    assert lql.size_bucket(50) == '50+'


def test_load_event_info_filters_family_and_maps_markets():
    raw = dict(events={
        'highest-temperature-in-x-on-october-20-2026': dict(
            endDate='2026-10-21T12:00:00Z',
            markets=[dict(conditionId='c1')]),
        'lowest-temperature-in-x-on-october-20-2026': dict(
            endDate='2026-10-21T12:00:00Z',
            markets=[dict(conditionId='c2')]),
    })
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as fh:
        json.dump(raw, fh)
        path = fh.name
    try:
        got = lql.load_event_info(path)
    finally:
        os.unlink(path)
    assert set(got) == {'c1'}
    assert got['c1'][0].startswith('highest-temperature')


def test_evaluate_charges_depth_and_tracks_open_capital():
    prints = [dict(ts=100, cond='c1', event='e1', px=0.82, size=30,
                   win=1.0, channel='direct', end=1000)]
    books = {'c1': [(100, 0.80, 10.0, 0.82, 20.0)]}
    got = lql.evaluate(prints, books, start=0, days=1)
    assert got['total']['n'] == 1
    assert got['total']['shares'] == 20.0
    assert abs(got['total']['pnl'] - 3.6) < 1e-12
    assert abs(got['max_open_cost'] - 16.4) < 1e-12
    assert abs(got['max_event_cost'] - 16.4) < 1e-12
    assert got['windows'][0][0] == 1


def test_evaluate_rejects_stale_spread_and_depth():
    prints = [dict(ts=500, cond='c1', event='e1', px=0.82, size=100,
                   win=1.0, channel='direct', end=1000)]
    stale = {'c1': [(0, 0.80, 10.0, 0.82, 20.0)]}
    wide = {'c1': [(500, 0.80, 10.0, 0.90, 20.0)]}
    deep = {'c1': [(500, 0.80, 100.0, 0.82, 20.0)]}
    assert lql.evaluate(prints, stale, 0, 1)['total']['n'] == 0
    assert lql.evaluate(prints, wide, 0, 1)['total']['n'] == 0
    assert lql.evaluate(prints, deep, 0, 1)['total']['n'] == 0


def test_evaluate_reports_unsettled_print_coverage():
    prints = [
        dict(ts=100, cond='c1', event='e1', px=0.82, size=30,
             win=1.0, settled=True, channel='direct', end=1000),
        dict(ts=100, cond='c2', event='e1', px=0.83, size=30,
             win=None, settled=False, channel='direct', end=1000),
    ]
    books = {
        'c1': [(100, 0.80, 10.0, 0.82, 20.0)],
        'c2': [(100, 0.80, 10.0, 0.83, 20.0)],
    }
    got = lql.evaluate(prints, books, 0, 1)
    assert got['total']['n'] == 1
    assert got['coverage']['all_shares'] == 40.0
    assert got['coverage']['settled_shares'] == 20.0
    assert got['coverage']['share_coverage'] == 0.5
    assert got['coverage']['condition_coverage'] == 0.5


def test_evaluate_reports_allow_list_share_coverage():
    prints = [
        dict(ts=100, cond='c1', event='e1', px=0.82, size=30,
             win=1.0, settled=True, channel='direct', end=1000),
        dict(ts=100, cond='c2', event='e2', px=0.83, size=30,
             win=0.0, settled=True, channel='direct', end=1000),
    ]
    books = {
        'c1': [(100, 0.80, 10.0, 0.82, 20.0)],
        'c2': [(100, 0.80, 10.0, 0.83, 20.0)],
    }
    got = lql.evaluate(prints, books, 0, 1, allow={'c1'})
    af = got['allow_filter']
    assert af['in_allow']['fills'] == 1
    assert af['in_allow']['shares'] == 20.0
    assert af['out_allow']['fills'] == 1
    assert af['share_coverage'] == 0.5


if __name__ == '__main__':
    raise SystemExit('run with pytest')
