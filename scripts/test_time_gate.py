#!/usr/bin/env python3
"""C31 regression test: --max/min-hours-to-end filters quotes by market close."""
import os, sys, time, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow


def iso_in(hours):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def book():
    return dict(slug='highest-temperature-in-test-on-x', yes_bid=0.10, yes_ask=0.12,
                no_bid=0.88, no_ask=0.90, yes_bid_sz=100, no_bid_sz=100,
                yes_ask_sz=100, no_ask_sz=100, tick=0.001)


def run(maxh=None, minh=None):
    saved = dict(shadow.CFG)
    try:
        shadow.CFG.update(dict(size=5, min_size=5, min_edge=0.01, tick=0.001,
                               improve=1, min_vol24=25, max_spread=0.15,
                               mid_tol=0.02, min_p_side=0.02, max_quotes=250,
                               max_exposure=8000.0, min_leg_price=0.60,
                               fav_size=10, fav_size_min=0.60,
                               max_hours_to_end=maxh, min_hours_to_end=minh))
        books = {'c3': book(), 'c12': book()}
        tok = {'c3': ('y3', 'n3'), 'c12': ('y12', 'n12')}
        vol = {'c3': 1000, 'c12': 1000}
        tick = {'c3': 0.001, 'c12': 0.001}
        st = {'positions': {}, '_end': {'c3': iso_in(3), 'c12': iso_in(12)}}
        out = shadow.make_quotes(books, tok, vol, {'c3': 0.1, 'c12': 0.1}, st,
                                 tick=tick, gate=False)
        return {c for _, c, _, _ in out}
    finally:
        shadow.CFG.clear(); shadow.CFG.update(saved)


def run_premium_gate():
    """premium_max_hours alone must reach quote_engine, without a max/min gate."""
    saved = dict(shadow.CFG)
    try:
        shadow.CFG.update(dict(
            size=5, min_size=5, min_edge=0.01, tick=0.001, improve=1,
            min_vol24=25, max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
            max_quotes=250, max_exposure=8000.0, min_leg_price=0.80,
            max_leg_price=0.95, premium_size=67, premium_size_min=0.90,
            premium_max_hours=6, max_hours_to_end=None,
            min_hours_to_end=None, late_size=None))
        high = dict(book(), yes_bid=0.04, yes_ask=0.06,
                    no_bid=0.94, no_ask=0.96)
        books = {'c3': high, 'c12': high}
        tok = {'c3': ('y3', 'n3'), 'c12': ('y12', 'n12')}
        vol = {'c3': 1000, 'c12': 1000}
        tick = {'c3': 0.001, 'c12': 0.001}
        st = {'positions': {}, '_end': {'c3': iso_in(3), 'c12': iso_in(12)}}
        out = shadow.make_quotes(books, tok, vol, {}, st, tick=tick, gate=False)
        return {c for _, c, _, _ in out}
    finally:
        shadow.CFG.clear(); shadow.CFG.update(saved)


def run_mid_gate():
    """mid_size alone must trigger hours_to_end calculation."""
    saved = dict(shadow.CFG)
    try:
        shadow.CFG.update(dict(
            size=5, min_size=5, min_edge=0.01, tick=0.001, improve=1,
            min_vol24=25, max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
            max_quotes=250, max_exposure=8000.0, min_leg_price=0.80,
            max_leg_price=0.95, mid_size=50, mid_hours_lo=9,
            mid_hours_hi=12, max_hours_to_end=None, min_hours_to_end=None,
            late_size=None, premium_max_hours=None))
        books = {'c10': book(), 'c13': book()}
        tok = {'c10': ('y10', 'n10'), 'c13': ('y13', 'n13')}
        vol = {'c10': 1000, 'c13': 1000}
        tick = {'c10': 0.001, 'c13': 0.001}
        st = {'positions': {},
              '_end': {'c10': iso_in(10), 'c13': iso_in(13)}}
        out = shadow.make_quotes(books, tok, vol, {}, st, tick=tick, gate=False)
        return {c: no['size'] for _, c, _yo, no in out}
    finally:
        shadow.CFG.clear(); shadow.CFG.update(saved)


def main():
    assert run(maxh=6) == {'c3'}, run(maxh=6)
    print('max_hours_to_end=6 keeps only the 3h market: OK')
    assert run(minh=6) == {'c12'}, run(minh=6)
    print('min_hours_to_end=6 keeps only the 12h market: OK')
    assert run() == {'c3', 'c12'}, run()
    print('no time gate keeps both: OK')
    assert run_premium_gate() == {'c3'}, run_premium_gate()
    print('premium_max_hours alone reaches quote engine: OK')
    assert run_mid_gate() == {'c10': 50, 'c13': 5}, run_mid_gate()
    print('mid_size alone reaches quote engine: OK')


if __name__ == '__main__':
    main()
