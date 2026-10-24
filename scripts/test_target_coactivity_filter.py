#!/usr/bin/env python3
"""Tests for the causal target-coactivity filter."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_coactivity_filter as tcf


def test_target_buy_must_be_strictly_before_and_inside_lookback():
    target = {'c1': [(7_000, 0.82), (10_000, 0.83), (10_001, 0.84)]}
    assert tcf.target_bought_before(target, 'c1', 10_000, 1) is True
    assert tcf.target_bought_before(target, 'c1', 7_000, 1) is False
    assert tcf.target_bought_before(target, 'c1', 5_000, 1) is False


def test_target_buy_at_same_second_is_not_causal():
    target = {'c1': [(10_000, 0.82)]}
    assert tcf.target_bought_before(target, 'c1', 10_000, 12) is False
    assert tcf.target_bought_before(target, 'c1', 10_001, 12) is True


def test_load_target_side_keeps_requested_outcome(tmp_path):
    path = tmp_path / 'activity.jsonl'
    rows = [
        dict(type='TRADE', side='BUY', outcome='Yes', conditionId='c1',
             timestamp=100, price=0.20),
        dict(type='TRADE', side='BUY', outcome='No', conditionId='c1',
             timestamp=110, price=0.82),
        dict(type='TRADE', side='SELL', outcome='Yes', conditionId='c2',
             timestamp=120, price=0.25),
    ]
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    yes = tcf.load_target_side([str(path)], 'yes')
    no = tcf.load_target_side([str(path)], 'no')
    assert yes == {'c1': [(100, 0.2)]}
    assert no == {'c1': [(110, 0.82)]}


def test_target_price_band_is_enforced():
    target = {'c1': [(9_000, 0.95)]}
    assert tcf.target_bought_before(
        target, 'c1', 10_000, 1, 0.80, 0.90) is False
    assert tcf.target_bought_before(
        target, 'c1', 10_000, 1, 0.90, 0.96) is True


def test_load_our_no_aggregates_only_settled_in_band():
    data = dict(settled={
        'c1': {'no': True},
        'c2': {'no': False},
        'c3': {'no': True},
    }, fills=[
        dict(cond='c1', leg='no', price=0.82, size=5, ts=100),
        dict(cond='c1', leg='no', price=0.84, size=7, ts=90),
        dict(cond='c1', leg='yes', price=0.18, size=9, ts=80),
        dict(cond='c2', leg='no', price=0.90, size=10, ts=70),
        dict(cond='c3', leg='no', price=0.99, size=11, ts=60),
        dict(cond='missing', leg='no', price=0.85, size=13, ts=50),
    ])
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as fh:
        json.dump(data, fh)
        path = fh.name
    try:
        got = tcf.load_our_no(path)
    finally:
        os.unlink(path)
    assert set(got) == {'c1', 'c2'}
    assert got['c1']['shares'] == 12.0
    assert abs(got['c1']['cost'] - (5 * 0.82 + 7 * 0.84)) < 1e-12
    assert got['c1']['first_ts'] == 90
    assert got['c1']['win'] == 1.0
    assert got['c2']['win'] == 0.0


def test_summarize_and_split_are_condition_level():
    target = {'c1': [(100, 0.85)]}
    rows = {
        'c1': dict(shares=10.0, cost=8.5, first_ts=200, win=1.0),
        'c2': dict(shares=20.0, cost=18.0, first_ts=200, win=0.0),
    }
    yes, no = tcf.split(rows, target, 1, 0.80, 0.90)
    assert len(yes) == 1 and len(no) == 1
    summary = tcf.summarize(yes + no)
    assert summary['conditions'] == 2
    assert summary['shares'] == 30.0
    assert abs(summary['edge_c'] - ((10.0 - 26.5) / 30.0 * 100)) < 1e-12


def test_summarize_empty():
    assert tcf.summarize([])['conditions'] == 0
    assert tcf.summarize([])['edge_c'] is None


if __name__ == '__main__':
    raise SystemExit('run with pytest')
