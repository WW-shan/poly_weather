#!/usr/bin/env python3
"""Offline regression for nonweather_universe (C1 step 2 builder).

Run: python3 scripts/test_nonweather_universe.py
"""
import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nonweather_universe as nu

FUTURE = '2026-11-01T00:00:00Z'
NOW = time.time()


def row(cond, tags, vol=5000, postable=0.03, depth=100, end=FUTURE, crossed=False):
    return dict(cond=cond, slug='s-' + cond, tags=tags, vol24=vol, postable=postable,
                depth=depth, end=end, crossed=crossed, rate=0.05, taker_only=True,
                yes_token='y' + cond, no_token='n' + cond, tick=0.001)


def main():
    snap = [row('a', ['crypto']), row('b', ['weather']), row('c', ['tech'], postable=0.001),
            row('d', ['business'], end='2020-01-01T00:00:00Z')]
    rows = nu.build_rows(snap, now=NOW)
    conds = [r['conditionId'] for r in rows]
    assert conds == ['a'], conds                     # weather/c/low-postable/past all out
    assert rows[0]['yes'] == 'ya' and rows[0]['no'] == 'na'
    assert rows[0]['end'] == FUTURE and 'score' in rows[0]
    print("build_rows: screen + weather exclusion     : OK")

    old = [dict(event='e', bucket='', slug='s-old', conditionId='old', yes='yo', no='no',
                tick=0.001, vol24=1, end=FUTURE)]
    rows2 = nu.build_rows(snap, now=NOW, old=old)
    conds2 = [r['conditionId'] for r in rows2]
    assert 'old' in conds2 and 'a' in conds2, conds2
    old_expired = [dict(old[0], conditionId='gone', end='2020-01-01T00:00:00Z')]
    rows3 = nu.build_rows([], now=NOW, old=old_expired)
    assert rows3 == [], rows3                        # expired old rows drop out
    print("build_rows: old-union + expiry            : OK")

    many = [row(f'c{i}', ['crypto'], vol=1000 + i) for i in range(10)]
    rows4 = nu.build_rows(many, now=NOW, cap=4)
    assert len(rows4) == 4, len(rows4)
    print("build_rows: cap                           : OK")
    print("ALL NONWEATHER_UNIVERSE TESTS PASSED")


if __name__ == '__main__':
    main()
