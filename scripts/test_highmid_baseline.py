#!/usr/bin/env python3
"""Unit tests for the high-mid event baseline."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import highmid_baseline as hm


def row(bid, ask):
    return dict(yes_bid=bid, yes_ask=ask)


def test_choose_favorite_by_mid():
    seen = {'a': row(0.20, 0.22), 'b': row(0.30, 0.34),
            'c': row(0.50, 0.54), 'd': row(0.70, 0.72)}
    got = hm.choose_favorite(seen, set(seen))
    assert got[0] == 'c' and abs(got[1] - 0.52) < 1e-9, got
    print('high-mid favorite selected            : OK')


def test_incomplete_event_rejected():
    seen = {'a': row(0.2, 0.22)}
    assert hm.choose_favorite(seen, {'a', 'b'}) is None
    assert hm.choose_favorite(seen, {'a', 'b'}, require_all=False) is None
    print('high-mid incomplete event rejected    : OK')


if __name__ == '__main__':
    test_choose_favorite_by_mid()
    test_incomplete_event_rejected()
