#!/usr/bin/env python3
"""Regression test: the shadow replay must never complete a pair above $1.

Prints arrive in late batches (sweeper lag), so a fill can be matched against a
quote placed in an earlier cycle, when the book was elsewhere.  Without the
running-inventory cap in shadow.process_prints, a stale Yes bid and a stale No
bid from different cycles can BOTH fill and lock a guaranteed loss
(e.g. Yes@0.40 + No@0.67 = 1.07 -> -0.07/set).  Run: python3 scripts/test_paircap.py
"""
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shadow import process_prints

C = '0xcond'
YES, NO = 'T_yes', 'T_no'

def mk_st(intervals):
    return dict(cash=0.0, positions={}, intervals=intervals, fills_count=0,
                recent_keys=[], _amap={YES: (C, 'yes'), NO: (C, 'no')})

def iv(leg, price, size, t0, t1):
    return dict(cond=C, leg=leg, price=price, size=size, remaining=size, t0=t0, t1=t1)

def run(ivs, prints):
    st = mk_st(ivs)
    fills = process_prints(prints, st, io.StringIO(), now=10**9)
    return [(f['leg'], f['price']) for f in fills], st

def main():
    # A) stale Yes@0.40 fills first; a stale No@0.67 must then be BLOCKED
    ivs = [iv('yes', 0.40, 5, 100, 200), iv('no', 0.67, 5, 400, 500)]
    prints = [dict(side='SELL', asset=YES, price=0.40, size=5, ts=150),
              dict(side='BUY',  asset=YES, price=0.41, size=5, ts=450)]
    legs, st = run(ivs, prints)
    assert legs == [('yes', 0.40)], f"A: expected only yes, got {legs}"
    assert st['positions'][C]['no'] == 0.0
    print("A) No@0.67 blocked  (0.40+0.67=1.07 > 0.99)   OK")

    # B) same but No bid 0.59 -> pair 0.99, must be ALLOWED
    ivs = [iv('yes', 0.40, 5, 100, 200), iv('no', 0.59, 5, 400, 500)]
    legs, st = run(ivs, prints)
    assert sorted(legs) == [('no', 0.59), ('yes', 0.40)], f"B: expected both legs, got {legs}"
    print("B) No@0.59 allowed  (0.40+0.59=0.99 <= 0.99)  OK")

    # C) reverse order: No@0.67 fills first, then Yes@0.40 must be BLOCKED
    ivs = [iv('no', 0.67, 5, 100, 200), iv('yes', 0.40, 5, 400, 500)]
    prints = [dict(side='SELL', asset=NO,  price=0.67, size=5, ts=150),
              dict(side='SELL', asset=YES, price=0.40, size=5, ts=450)]
    legs, st = run(ivs, prints)
    assert legs == [('no', 0.67)], f"C: expected only no, got {legs}"
    print("C) Yes@0.40 blocked (0.67+0.40=1.07 > 0.99)   OK")

    print("\nALL PAIR-CAP TESTS PASSED")

if __name__ == '__main__':
    main()
