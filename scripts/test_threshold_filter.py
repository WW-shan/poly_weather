#!/usr/bin/env python3
"""Threshold temperature buckets are a different settlement product.

Target clean NO 0.80-0.90 realized edge is +4.39c for exact buckets and
+5.27c for ranges, but only +1.84c for ``or higher``/``or below`` buckets
(event CI crosses zero).  The filter must be opt-in so the main desk can
measure it before adopting it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow as sh


def test_is_threshold_slug():
    assert sh.is_threshold_slug('highest-temperature-in-tokyo-on-october-21-2026-23corhigher')
    assert sh.is_threshold_slug('highest-temperature-in-tokyo-on-october-21-2026-23corbelow')
    assert sh.is_threshold_slug('highest-temperature-in-nyc-on-october-21-2026-70forhigher')
    assert sh.is_threshold_slug('highest-temperature-in-nyc-on-october-21-2026-70forbelow')
    assert not sh.is_threshold_slug('highest-temperature-in-tokyo-on-october-21-2026-23c')
    assert not sh.is_threshold_slug('highest-temperature-in-la-on-october-21-2026-70-71f')
    print('threshold slug classification              : OK')


def test_make_quotes_excludes_threshold_when_enabled():
    books = {
        'exact': dict(slug='highest-temperature-in-tokyo-on-october-21-2026-23c',
                      tick=0.001, yes_bid=0.14, yes_ask=0.16,
                      no_bid=0.84, no_ask=0.86, yes_bid_sz=100, no_bid_sz=100),
        'range': dict(slug='highest-temperature-in-la-on-october-21-2026-70-71f',
                      tick=0.001, yes_bid=0.14, yes_ask=0.16,
                      no_bid=0.84, no_ask=0.86, yes_bid_sz=100, no_bid_sz=100),
        'threshold': dict(slug='highest-temperature-in-nyc-on-october-21-2026-70forhigher',
                          tick=0.001, yes_bid=0.14, yes_ask=0.16,
                          no_bid=0.84, no_ask=0.86, yes_bid_sz=100, no_bid_sz=100),
    }
    tok = {c: (c + '-y', c + '-n') for c in books}
    vol = {c: 1000 for c in books}
    st = dict(positions={})
    saved = dict(sh.CFG)
    try:
        sh.CFG.update(size=300, min_size=5, min_edge=0.01, tick=0.001,
                      improve=1, min_vol24=0, max_spread=0.15, mid_tol=0.02,
                      min_p_side=0.02, max_quotes=250, max_exposure=6500,
                      min_leg_price=0.80, max_leg_price=0.95,
                      min_yes_mid=1.0, max_mid=0.7,
                      fav_size=300, fav_size_min=0.80,
                      premium_size=100, premium_size_min=0.90,
                      exclude_threshold=False)
        all_conds = {c for _s, c, _y, _n in sh.make_quotes(books, tok, vol, {}, st, gate=False)}
        assert all_conds == set(books), all_conds
        sh.CFG['exclude_threshold'] = True
        kept = {c for _s, c, _y, _n in sh.make_quotes(books, tok, vol, {}, st, gate=False)}
        assert kept == {'exact', 'range'}, kept
    finally:
        sh.CFG.clear(); sh.CFG.update(saved)
    print('threshold filter is opt-in and exact/range stay : OK')


if __name__ == '__main__':
    test_is_threshold_slug()
    test_make_quotes_excludes_threshold_when_enabled()
    print('\nALL THRESHOLD-FILTER TESTS PASSED')
