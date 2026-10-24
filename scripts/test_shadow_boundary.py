#!/usr/bin/env python3
"""Regression: adjacent quote intervals must not both fill one print."""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shadow import process_prints

C = '0xcond'
YES, NO = 'T_yes', 'T_no'


def iv(price, t0, t1):
    return dict(cond=C, leg='no', price=price, size=25.0, remaining=25.0,
                t0=t0, t1=t1)


def state(intervals):
    return dict(cash=0.0, positions={}, intervals=intervals, fills_count=0,
                recent_keys=[], _amap={YES: (C, 'yes'), NO: (C, 'no')})


def test_boundary_print_fills_only_new_interval():
    st = state([iv(0.929, 100, 200), iv(0.929, 200, None)])
    p = dict(side='BUY', asset=YES, price=0.071, size=100.0, ts=200)
    fills = process_prints([p], st, io.StringIO(), now=200)
    assert sum(f['size'] for f in fills) == 25.0, fills
    assert st['positions'][C]['no'] == 25.0, st['positions'][C]
    assert st['intervals'][0]['remaining'] == 25.0
    assert st['intervals'][1]['remaining'] == 0.0


def test_pre_boundary_print_fills_old_interval():
    st = state([iv(0.929, 100, 200), iv(0.929, 200, None)])
    p = dict(side='BUY', asset=YES, price=0.071, size=100.0, ts=199)
    fills = process_prints([p], st, io.StringIO(), now=200)
    assert sum(f['size'] for f in fills) == 25.0, fills
    assert st['intervals'][0]['remaining'] == 0.0
    assert st['intervals'][1]['remaining'] == 25.0


if __name__ == '__main__':
    test_boundary_print_fills_only_new_interval()
    test_pre_boundary_print_fills_old_interval()
    print('shadow interval-boundary fills            : OK')
