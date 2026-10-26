#!/usr/bin/env python3
"""Regression test for the live city-date event exposure cap."""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow as sh


def main():
    c1, c2, c3 = '0xc1', '0xc2', '0xc3'
    y1, y2, y3 = 'y1', 'y2', 'y3'
    slug1 = 'highest-temperature-in-x-on-october-13-2026-20c'
    slug2 = 'highest-temperature-in-x-on-october-13-2026-21c'
    slug3 = 'highest-temperature-in-y-on-october-13-2026-20c'
    st = dict(cash=0.0, positions={}, fills_count=0, recent_keys=[], processed_prints=[],
              intervals=[
                  dict(cond=c1, leg='yes', price=0.5, size=200.0, remaining=200.0, t0=0, t1=None),
                  dict(cond=c2, leg='yes', price=0.5, size=200.0, remaining=200.0, t0=0, t1=None),
                  dict(cond=c3, leg='yes', price=0.5, size=200.0, remaining=200.0, t0=0, t1=None),
              ],
              _amap={y1: (c1, 'yes'), y2: (c2, 'yes'), y3: (c3, 'yes')},
              _books_last={c1: {'slug': slug1}, c2: {'slug': slug2}, c3: {'slug': slug3}})
    prints = [
        dict(ts=1, side='SELL', asset=y1, price=0.5, size=200.0),
        dict(ts=2, side='SELL', asset=y2, price=0.5, size=200.0),
        dict(ts=3, side='SELL', asset=y3, price=0.5, size=200.0),
    ]
    saved = dict(sh.CFG)
    try:
        sh.CFG['max_exposure'] = 1e9
        sh.CFG['max_event_exposure'] = 150.0
        fills = sh.process_prints(prints, st, io.StringIO(), now=4)
    finally:
        sh.CFG.clear(); sh.CFG.update(saved)
    sizes = {f['cond']: f['size'] for f in fills}
    assert sizes.get(c1) == 200.0, sizes       # $100, first event
    assert sizes.get(c2) == 100.0, sizes       # only $50 room left in same event
    assert sizes.get(c3) == 200.0, sizes       # different event is unaffected
    assert abs(st['positions'][c1]['yes_cost'] + st['positions'][c2]['yes_cost'] - 150.0) < 1e-9
    print('event cap: same event capped, other event open  : OK')

    # A malformed/undersized planner row must not reach the exchange.
    kept, trimmed = sh.cap_rows_by_event(
        [dict(cond=c1, leg='yes', price=0.5, size=1.0)],
        {}, {}, 500.0, min_size=5.0)
    assert kept == [], kept
    assert trimmed and trimmed[0]['reason'] == 'below_min_size', trimmed
    print('event cap: sub-min row dropped                  : OK')


if __name__ == '__main__':
    main()
