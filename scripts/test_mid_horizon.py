#!/usr/bin/env python3
"""Regression for the post-gate 9-12h mid-horizon size boost."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket


CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=0,
           min_p_side=0.02, min_vol24=25, max_spread=0.15, mid_tol=0.02,
           min_mid=0.03, max_mid=0.97)


def bucket(yb, ya, nb, na, hours):
    return dict(conditionId='c', yes_bid=yb, yes_ask=ya, no_bid=nb,
                no_ask=na, yes_bid_sz=200, no_bid_sz=200, tick=0.001,
                vol24=1000, yes_token='Y', no_token='N',
                hours_to_end=hours)


def run(b, **kw):
    cfg = dict(CFG)
    cfg.update(kw)
    yo, no, _ = quote_bucket(b, cfg, None, p_yes=0.10, p_alt=0.11)
    return yo, no


def test_premium_max_hours_blocks_only_high_band_long_dated():
    high = bucket(0.04, 0.06, 0.94, 0.96, 13)
    low = bucket(0.10, 0.12, 0.88, 0.90, 13)
    common = dict(size=20, min_leg_price=0.80, max_leg_price=0.95,
                  late_size=200, late_hours=12,
                  premium_size=67, premium_size_min=0.90,
                  premium_max_hours=12)
    yo, no = run(high, **common)
    assert yo is None and no is None, (yo, no)
    yo, no = run(low, **common)
    assert yo is None, yo
    assert no and no['price'] == 0.88 and no['size'] == 20, no
    _, no = run(bucket(0.04, 0.06, 0.94, 0.96, 10), **common)
    assert no and no['price'] == 0.94 and no['size'] == 67, no
    _, no = run(bucket(0.10, 0.12, 0.88, 0.90, 10), **common)
    assert no and no['price'] == 0.88 and no['size'] == 200, no
    print('premium_max_hours: 13h low=20, 13h high=none, 10h low=200, 10h high=67: OK')


def main():
    b = bucket(0.10, 0.12, 0.88, 0.90, 10)
    yo, no = run(b)
    assert yo and no and yo['size'] == 20 and no['size'] == 20, (yo, no)
    yo, no = run(b, mid_size=50, mid_hours_lo=9, mid_hours_hi=12)
    assert yo and no and yo['size'] == 50 and no['size'] == 50, (yo, no)
    print('mid_size boosts 9-12h quotes to 50: OK')

    for hours in (8, 12):
        yo, no = run(bucket(0.10, 0.12, 0.88, 0.90, hours),
                     mid_size=50, mid_hours_lo=9, mid_hours_hi=12)
        assert yo and no and yo['size'] == 20 and no['size'] == 20, (hours, yo, no)
    print('mid_size leaves 8h and 12h boundary unchanged: OK')

    b_prem = bucket(0.05, 0.07, 0.93, 0.95, 10)
    yo, no = run(b_prem, mid_size=300, mid_hours_lo=9, mid_hours_hi=12,
                 premium_size=67, premium_size_min=0.90)
    assert no and no['size'] == 67, no
    assert yo and yo['size'] == 300, yo
    print('premium cap still limits 0.90-0.95 NO to 67: OK')

    # A small long-dated base with a larger near-expiry sleeve must not create
    # a naked cheap-YES quote when the favourite floor blocks YES initiation.
    for hours, want in ((13, 20), (10, 200)):
        yo, no = run(bucket(0.10, 0.12, 0.88, 0.90, hours), size=20,
                     late_size=200, late_hours=12, min_leg_price=0.80,
                     max_leg_price=0.95, premium_size=67,
                     premium_size_min=0.90)
        assert yo is None, (hours, yo)
        assert no and no['size'] == want, (hours, no)
    print('base20 / late200 keeps NO-only tier and 12h boundary: OK')


if __name__ == '__main__':
    main()
