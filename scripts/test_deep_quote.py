#!/usr/bin/env python3
"""Regression test for negative tick offsets (deeper resting bids)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket


def cfg(improve):
    return dict(size=5, min_size=5, min_edge=0.01, tick=0.001, min_mid=0.0,
                improve=improve, min_vol24=0, max_spread=0.15,
                min_p_side=0.02, min_yes_mid=0.0, max_yes_mid=0.97)


def book(yb=0.40, ya=0.44, nb=0.56, na=0.60):
    return dict(conditionId='c', yes_bid=yb, yes_ask=ya, no_bid=nb,
                no_ask=na, yes_bid_sz=50, no_bid_sz=50, vol24=1000,
                yes_token='Y', no_token='N', tick=0.001)


def test_deep_quote():
    b = book()
    yo, no, _ = quote_bucket(b, cfg(-1), p_yes=0.5, p_alt=0.5)
    assert yo and no and abs(yo['price'] - 0.399) < 1e-9, yo
    assert abs(no['price'] - 0.559) < 1e-9, no
    print('deep quote rests one tick below both touches       : OK')

    yo, no, _ = quote_bucket(b, cfg(1), p_yes=0.5, p_alt=0.5)
    assert yo and no and abs(yo['price'] - 0.401) < 1e-9, yo
    assert abs(no['price'] - 0.561) < 1e-9, no
    print('positive improve still pays one tick above touch     : OK')

    b = book(yb=0.001, ya=0.05, nb=0.95, na=0.999)
    yo, no, _ = quote_bucket(b, cfg(-2), p_yes=0.5, p_alt=0.5)
    assert yo and abs(yo['price'] - 0.001) < 1e-9, yo
    print('deep quote clamps at one tick                        : OK')
    print('ALL DEEP-QUOTE TESTS PASSED')


if __name__ == '__main__':
    test_deep_quote()
