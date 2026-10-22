#!/usr/bin/env python3
"""Unit test for the historical FIFO queue model."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pair_shadow_replay as pr


def run(queue, monkeypatch, ladder=0, print_price=0.40):
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.40, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=print_price, size=150)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, queue=queue, ladder=ladder,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    return out


def test_queue_consumes_touch_depth(monkeypatch):
    optimistic = run(False, monkeypatch)
    fifo = run(True, monkeypatch)
    assert optimistic['buy_sh'] == 150.0, optimistic
    assert fifo['buy_sh'] == 50.0, fifo
    print('FIFO consumes 100 touch shares before our fill        : OK')


def test_ladder_fills_multiple_price_levels(monkeypatch):
    print_size = 450.0
    cond, yes, no = 'c', 'Y', 'N'
    quote = dict(side='BUY', token=yes, price=0.40, size=200)

    def fake_make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
        return [(1.0, cond, quote, None)]

    monkeypatch.setattr(pr.shadow, 'make_quotes', fake_make_quotes)
    book = dict(ts=1000, cond=cond, slug='x', yes_bid=0.40, yes_ask=0.44,
                no_bid=0.56, no_ask=0.60, yes_bid_sz=0, no_bid_sz=0,
                yes_ask_sz=100, no_ask_sz=100)
    prints = [dict(ts=1001, cond=cond, asset=yes, side='SELL', price=0.385,
                   size=print_size)]
    out = pr.simulate(
        {cond: (yes, no)}, {cond: 1000}, {cond: 0.01}, {cond: 2000},
        prints, [book], {yes: (cond, 'yes'), no: (cond, 'no')},
        1000, 1060, 0.0, size=200.0, improve=0, ladder=1,
        min_leg=0.80, max_leg=0.95, max_yes_mid=0.97)
    assert out['buy_sh'] == 400.0, out
    print('ladder fills touch then one deeper level              : OK')


if __name__ == '__main__':
    raise SystemExit('run with pytest')
