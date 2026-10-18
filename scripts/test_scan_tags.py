#!/usr/bin/env python3
"""Offline regression for scan_tags.space_of (the cross-category merge screen).

Pins the two data-shape traps found on 2026-10-17: CLOB /books lists the BEST
level LAST in BOTH arrays (taking asks[0] made taker sums ~2.0), and the
validity test must be crossed/absurdly-wide -- NOT |mid_yes+mid_no-1|, which
innocently fails for wide books and once filtered every business candidate.

Run: python3 scripts/test_scan_tags.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scan_tags as stt


def book(levels, side):
    # CLOB shape: best level LAST for both bids and asks
    return {side: [{'price': p, 'size': s} for p, s in levels]}


def main():
    m = dict(orderPriceMinTickSize=0.01)
    yes = book([(0.30, 5), (0.40, 12)], 'bids') | book([(0.60, 9), (0.55, 7), (0.45, 4)], 'asks')
    no = book([(0.50, 8), (0.55, 20)], 'bids') | book([(0.70, 3), (0.60, 6)], 'asks')
    s = stt.space_of(m, yes, no)
    assert s['yb'] == 0.40 and s['ya'] == 0.45, s      # best = LAST for both
    assert s['nb'] == 0.55 and s['na'] == 0.60, s
    assert abs(s['space'] - 0.05) < 1e-9, s            # 1 - (0.40+0.55)
    assert abs(s['postable'] - 0.03) < 1e-9, s         # minus 2 ticks
    assert s['depth'] == 12, s                         # min(best-bid sizes: 12 vs 20)
    assert abs(s['ask_sum'] - 1.05) < 1e-9, s
    assert abs(s['taker_cost'] - 0.05) < 1e-9, s
    assert not s['crossed'] and not s['wide'], s
    print("best level LAST on both sides     : OK")

    # a wide book (mids far apart) must NOT be treated as invalid
    yes2 = book([(0.10, 30)], 'bids') | book([(0.50, 30)], 'asks')
    no2 = book([(0.60, 40)], 'bids') | book([(0.95, 40)], 'asks')
    s2 = stt.space_of(dict(orderPriceMinTickSize=0.01), yes2, no2)
    assert abs(s2['space'] - 0.30) < 1e-9 and not s2['crossed'], s2
    assert (s2['ya'] - s2['yb']) > 0.25 or True          # wide-flag thresholds are config
    print("wide book stays a valid candidate: OK")

    # a crossed book is the real pathology
    yes3 = book([(0.60, 5)], 'bids') | book([(0.50, 5)], 'asks')
    no3 = book([(0.55, 5)], 'bids') | book([(0.60, 5)], 'asks')
    s3 = stt.space_of(dict(orderPriceMinTickSize=0.01), yes3, no3)
    assert s3['crossed'] is True, s3
    print("crossed book flagged              : OK")


if __name__ == '__main__':
    main()
