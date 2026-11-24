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


def test_quote_never_crosses_ask():
    """A one-tick spread must not turn a maker quote into a taker order."""
    b = book(yb=0.30, ya=0.301, nb=0.66, na=0.70)
    cfg = dict(size=5, min_size=5, min_edge=0.02, tick=0.001, min_mid=0.0,
               improve=1, min_vol24=0, max_spread=0.15, mid_tol=0.02,
               min_p_side=0.02, min_yes_mid=0.0, max_yes_mid=0.97)
    yo, no, _ = quote_bucket(b, cfg, p_yes=0.30, p_alt=0.3005)
    assert yo and no, (yo, no)
    assert yo['price'] < b['yes_ask'] - 1e-12, yo
    assert no['price'] < b['no_ask'] - 1e-12, no
    print('ordinary quote stays strictly below the ask       : OK')


def test_max_mid_and_legacy_max_yes_mid_block_high_yes():
    b = book(yb=0.80, ya=0.84, nb=0.16, na=0.20)
    base = dict(size=5, min_size=5, min_edge=0.01, tick=0.001, min_mid=0.0,
                improve=0, min_vol24=0, max_spread=0.15, mid_tol=0.02,
                min_p_side=0.02, min_yes_mid=0.0, min_leg_price=0.80,
                max_leg_price=0.95)
    c = dict(base, max_mid=0.70)
    yo, no, _ = quote_bucket(b, c, p_yes=0.5, p_alt=0.82)
    assert yo is None and no is None, (yo, no)
    c = dict(base, max_yes_mid=0.70)
    yo, no, _ = quote_bucket(b, c, p_yes=0.5, p_alt=0.82)
    assert yo is None and no is None, (yo, no)
    print('max_mid / legacy max_yes_mid blocks high YES      : OK')


def test_pair_completion_never_emits_zero_price():
    """A one-tick ask leaves no legal maker price; do not re-enable at 0."""
    b = book(yb=0.0, ya=0.001, nb=0.999, na=1.0)
    c = cfg(0)
    c.update(min_mid=0.0, max_mid=1.0, min_yes_mid=0.0,
             pair_complete_min_edge=0.01)
    yo, no, _ = quote_bucket(b, c, inv=(0.0, 100.0, 0.0, 0.50),
                             p_yes=0.5, p_alt=0.5)
    assert yo is None, yo
    print('pair completion cannot emit a zero-price BUY    : OK')


def test_hedge_never_emits_zero_or_crosses_ask():
    b = book(yb=0.0, ya=0.001, nb=0.999, na=1.0)
    c = cfg(0)
    c.update(min_mid=0.0, max_mid=1.0, min_yes_mid=0.0,
             pair_complete_min_edge=0.01, hedge_yes=True)
    yo, no, _ = quote_bucket(b, c, inv=(0.0, 100.0, 0.0, 0.50),
                             p_yes=0.5, p_alt=0.5)
    assert yo is None, yo
    print('hedge completion cannot cross a one-tick ask   : OK')


def test_pair_completion_edge_uses_held_cost():
    """The completion edge is against held cost, not the unrelated touch pair.

    NO is already held at 0.80.  A YES completion at 0.029 locks 0.171, even
    though the two touch quotes (0.029 + 0.969) lock only 0.002.  Comparing
    the latter to pair_complete_min_edge rejected a valid risk-free hedge.
    """
    b = book(yb=0.029, ya=0.031, nb=0.969, na=0.971)
    c = cfg(0)
    c.update(min_mid=0.0, max_mid=1.0, min_yes_mid=1.0,
             min_leg_price=0.0, max_leg_price=1.0, min_edge=0.03,
             pair_complete_min_edge=0.01, pair_completion_only=True)
    yo, no, edge = quote_bucket(
        b, c, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.05, p_alt=0.05)
    assert yo is not None and no is None, (yo, no)
    assert abs(yo['price'] - 0.029) < 1e-9, yo
    assert abs(edge - (1 - 0.80 - 0.029)) < 1e-9, edge
    print('pair completion edge uses held cost          : OK')


def test_favourite_improvement_stays_on_tick_grid():
    b = book(yb=0.30, ya=0.36, nb=0.64, na=0.70)
    b['tick'] = 0.01
    c = cfg(0)
    c.update(tick=0.01, fav_improve_frac=0.5)
    yo, no, _ = quote_bucket(b, c, p_yes=0.5, p_alt=0.5)
    assert yo and no, (yo, no)
    for order in (yo, no):
        ticks = order['price'] / 0.01
        assert abs(ticks - round(ticks)) < 1e-6, order
        assert order['price'] < (b['yes_ask'] if order is yo else b['no_ask'])
    print('favourite improvement stays on the tick grid    : OK')


def test_nominal_three_cent_edge_is_not_float_rejected():
    """A tick-aligned nominal 3c edge must not fail from binary representation.

    Stage CG exposed 1-(0.17+0.80) = 0.029999999999999916.  That is the same
    economic threshold as 0.03, not an edge below the configured minimum.
    """
    b = dict(conditionId='edge-precision', yes_bid=0.17, yes_ask=0.19,
             no_bid=0.80, no_ask=0.82, yes_bid_sz=80, no_bid_sz=80,
             vol24=1000, yes_token='Y', no_token='N', tick=0.01)
    c = dict(size=150, min_size=5, min_edge=0.03, tick=0.01, min_mid=0.0,
             max_mid=0.70, improve=0, min_vol24=0, max_spread=0.15,
             mid_tol=0.02, min_p_side=0.02, min_yes_mid=0.0,
             min_leg_price=0.80, max_leg_price=0.85,
             max_no_spread=0.04, fav_size=150, fav_size_min=0.80)
    assert 1 - (b['yes_bid'] + b['no_bid']) < c['min_edge']
    yo, no, edge = quote_bucket(b, c, None, None, p_alt=0.18)
    assert yo is None, yo
    assert no is not None, (yo, no, edge)
    assert no['price'] == 0.80, no
    assert no['size'] == 150, no
    assert edge >= c['min_edge'] - 1e-12, edge


if __name__ == '__main__':
    test_deep_quote()
    test_quote_never_crosses_ask()
    test_max_mid_and_legacy_max_yes_mid_block_high_yes()
    test_pair_completion_never_emits_zero_price()
    test_hedge_never_emits_zero_or_crosses_ask()
    test_pair_completion_edge_uses_held_cost()
    test_favourite_improvement_stays_on_tick_grid()
    test_nominal_three_cent_edge_is_not_float_rejected()
