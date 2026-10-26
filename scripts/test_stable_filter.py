#!/usr/bin/env python3
"""C37 regression: 3h NO-mid stability + NO spread filters."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow


def book(nb=0.92, na=0.93):
    return dict(slug='highest-temperature-in-test-on-x', yes_bid=0.06, yes_ask=0.07,
                no_bid=nb, no_ask=na, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100, tick=0.001, vol24=1000)


def run(books, hist, tol=0.01, max_no_spread=0.02, nontoxic=False,
        stable_hours=3.0):
    saved = dict(shadow.CFG)
    try:
        shadow.CFG.update(dict(size=5, min_size=5, min_edge=0.01, tick=0.001,
                               improve=1, min_vol24=25, max_spread=0.15,
                               mid_tol=0.02, min_p_side=0.02, max_quotes=250,
                               max_exposure=8000.0, min_leg_price=0.90,
                               max_leg_price=0.95, fav_size=10, fav_size_min=0.90,
                               max_mid=0.70, stable_3h_tol=tol,
                               stable_hours=stable_hours,
                               max_no_spread=max_no_spread, nontoxic=nontoxic))
        tok = {c: (c + 'y', c + 'n') for c in books}
        vol = {c: 1000 for c in books}
        tick = {c: 0.001 for c in books}
        st = {'positions': {}, '_mid_hist': hist}
        out = shadow.make_quotes(books, tok, vol, {c: 0.05 for c in books}, st,
                                 tick=tick, gate=False)
        return {c for _, c, _, _ in out}
    finally:
        shadow.CFG.clear(); shadow.CFG.update(saved)


def main():
    now = int(time.time())
    hist = {'stable': [[now - 3 * 3600, 0.925]],
            'moved': [[now - 3 * 3600, 0.90]]}
    got = run({'stable': book(), 'moved': book()}, hist)
    assert got == {'stable'}, got
    print('3h stability: stable quoted, 2.5c-moved skipped: OK')
    got = run({'wide': book(0.92, 0.95)}, {'wide': [[now - 3 * 3600, 0.925]]})
    assert got == set(), got
    print('NO spread 3c > 2c blocked: OK')
    got = run({'nohist': book()}, {})
    assert got == set(), got
    print('missing 3h history blocked (warm-up): OK')
    # 1h lookback: a 1h-old sample can pass while the 3h-old sample is stale.
    short = {'short_ok': [[now - 3600, 0.925]]}
    got = run({'short_ok': book()}, short, stable_hours=1.0)
    assert got == {'short_ok'}, got
    got = run({'short_ok': book()}, short, stable_hours=3.0)
    assert got == set(), got
    print('configurable stable lookback: 1h vs 3h: OK')
    # nontoxic: 1h >+2c, 3h >+5c, 3h <-5c are blocked
    h = {'ok': [[now - 3 * 3600, 0.925], [now - 3600, 0.925]],
         'rose1': [[now - 3 * 3600, 0.925], [now - 3600, 0.90]],
         'rose3': [[now - 3 * 3600, 0.86], [now - 3600, 0.925]],
         'fell3': [[now - 3 * 3600, 0.99], [now - 3600, 0.925]]}
    got = run({k: book() for k in h}, h, tol=None, nontoxic=True)
    assert got == {'ok'}, got
    print('nontoxic: ok kept, rose1/rose3/fell3 blocked: OK')
    # update_mid_hist samples at most every 300s and prunes
    st = {}
    shadow.update_mid_hist(st, {'c': book()}, now=1000)
    shadow.update_mid_hist(st, {'c': book()}, now=1100)
    assert len(st['_mid_hist']['c']) == 1
    shadow.update_mid_hist(st, {'c': book()}, now=1600)
    assert len(st['_mid_hist']['c']) == 2
    shadow.update_mid_hist(st, {'nan': book(float('nan'), 0.93),
                                'out': book(1.2, 1.3)}, now=2000)
    assert 'nan' not in st['_mid_hist'] and 'out' not in st['_mid_hist']
    print('mid history sampling (10 min) works: OK')


if __name__ == '__main__':
    main()
