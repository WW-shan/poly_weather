#!/usr/bin/env python3
"""Offline regression for capital_need (inventory-cost replay + weighted stats).

Run: python3 scripts/test_capital_need.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import capital_need as cn


def main():
    ev = [
        dict(ev='fill', ts=0, cond='a', leg='yes', size=100, price=0.5),   # cost 50
        dict(ev='fill', ts=10, cond='a', leg='no', size=100, price=0.4),   # cost 90
        dict(ev='merge', ts=20, cond='a', size=40, yes_avg=0.5, no_avg=0.4),  # -36 -> 54
        dict(ev='settle', ts=30, cond='a', yes=60, no=60, pnl=0.0),        # -> 0
    ]
    s = cn.replay_inventory(ev)
    assert [r[1] for r in s] == [50.0, 90.0, 54.0, 0.0], s
    assert s[-1][2] == 0
    ev2 = [
        dict(ev='fill', ts=0, cond='b', leg='yes', size=10, price=0.4),
        dict(ev='complete', ts=10, cond='b', leg='no', size=10, price=0.5),
        dict(ev='merge', ts=20, cond='b', size=10, yes_avg=0.4, no_avg=0.5),
        dict(ev='fill', ts=30, cond='c', leg='no', size=4, price=0.6),
        dict(ev='flatten', ts=40, cond='c', leg='no', size=4, price=0.55,
             avg=0.6, pnl=-0.2),
    ]
    s2 = cn.replay_inventory(ev2)
    assert [r[1] for r in s2] == [4.0, 9.0, 0.0, 2.4, 0.0], s2
    assert s2[-1][2] == 0
    series = [(0, 100.0, 1), (100, 1900.0, 1), (200, 100.0, 1)]   # 100s at 1900, 100s at 100
    st_ = cn.weighted_stats(series, cap=2000)
    assert st_['max'] == 1900.0
    assert abs(st_['blocked_frac'] - 0.5) < 1e-9, st_   # >= cap-100 for half the time
    assert st_['p95'] == 1900.0 and st_['p50'] == 100.0
    assert abs(st_['build_per_day']) < 1e-9             # ends where it started
    print("replay + weighted stats                    : OK")
    print("ALL CAPITAL_NEED TESTS PASSED")


if __name__ == '__main__':
    main()
