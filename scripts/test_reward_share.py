#!/usr/bin/env python3
"""Offline regression for reward_share (C3b share proxy).

Run: python3 scripts/test_reward_share.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reward_share as rs


def main():
    book = dict(yes_bid=0.50, no_bid=0.48, yes_bid_sz=100, no_bid_sz=50, tick=0.001)
    # mid 0.52, v=4.5: yes dist 2c -> S=(2.5/4.5)^2; no dist |0.48-0.48|=0 -> S=1
    comp = rs.comp_qmin_for(book, 0.52, 4.5, 20)
    s_yes = ((4.5 - 2.0) / 4.5) ** 2
    q1 = s_yes * 100
    q2 = 1.0 * 50
    assert abs(comp - max(min(q1, q2), max(q1, q2) / 3)) < 1e-9, comp
    # size below the cutoff scores nothing on that side
    book2 = dict(book, no_bid_sz=5)
    comp2 = rs.comp_qmin_for(book2, 0.52, 4.5, 20)
    assert abs(comp2 - q1 / 3) < 1e-9, comp2     # one-sided -> /3 in band
    assert rs.share(10, 10) == 0.5
    assert rs.share(10, 30) == 0.25
    assert rs.share(0, 0) == 0.0
    print("comp_qmin_for / share                    : OK")
    print("ALL REWARD_SHARE TESTS PASSED")


if __name__ == '__main__':
    main()
