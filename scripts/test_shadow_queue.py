#!/usr/bin/env python3
"""Regression: FIFO queue depth must gate fills, and sticky state carries it."""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow

C = '0xc'
YES, NO = 'T_yes', 'T_no'


def st_with(ahead, remaining=200.0):
    return dict(cash=1000.0, positions={}, fills_count=0, recent_keys=[],
                _amap={YES: (C, 'yes'), NO: (C, 'no')},
                intervals=[dict(cond=C, leg='no', price=0.90,
                                size=remaining, remaining=remaining,
                                t0=100, t1=None, ahead=ahead,
                                q_bid=0.90, q_bid_sz=ahead)])


def run(st, size):
    p = dict(side='BUY', asset=YES, price=0.10, size=size, ts=150)
    return shadow.process_prints([p], st, io.StringIO(), now=150)


def test_queue_consumes_before_fill():
    old = dict(shadow.CFG)
    try:
        shadow.CFG['queue'] = True
        st = st_with(ahead=50)
        fills = run(st, 60)
        assert abs(sum(f['size'] for f in fills) - 10.0) < 1e-9, fills
        assert abs(st['intervals'][0]['ahead']) < 1e-9
        assert abs(st['intervals'][0]['remaining'] - 190.0) < 1e-9
    finally:
        shadow.CFG.clear(); shadow.CFG.update(old)


def test_queue_can_block_a_print_entirely():
    old = dict(shadow.CFG)
    try:
        shadow.CFG['queue'] = True
        st = st_with(ahead=100)
        fills = run(st, 60)
        assert not fills, fills
        assert abs(st['intervals'][0]['ahead'] - 40.0) < 1e-9
        assert abs(st['intervals'][0]['remaining'] - 200.0) < 1e-9
    finally:
        shadow.CFG.clear(); shadow.CFG.update(old)


def test_no_queue_keeps_original_fill_assumption():
    old = dict(shadow.CFG)
    try:
        shadow.CFG['queue'] = False
        st = st_with(ahead=100)
        fills = run(st, 60)
        assert abs(sum(f['size'] for f in fills) - 60.0) < 1e-9, fills
    finally:
        shadow.CFG.clear(); shadow.CFG.update(old)


if __name__ == '__main__':
    test_queue_consumes_before_fill()
    test_queue_can_block_a_print_entirely()
    test_no_queue_keeps_original_fill_assumption()
    print('shadow FIFO queue                         : OK')
