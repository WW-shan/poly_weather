#!/usr/bin/env python3
"""Feature study for NO 0.90-0.95 band fills: prior momentum and spread.

For every conservative fill, measure the NO mid 1h/3h before the fill and the
book spread at the fill, then group settlement P&L.  Looks for an explainable
filter (e.g. avoid favorites that just jumped) rather than city overfitting.
Run: python3 scripts/band_features.py
"""
import os, sys, json, bisect, collections, statistics, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm

def main():
    settled = json.load(open('data/settled_cache.json'))
    prints = fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
    books = fm.load_books()
    amap = fm.asset_map()
    cfg = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.70, max_spread=0.15,
               min_leg_price=0.90, max_leg_price=0.95)
    r = fm.run(ticks=1, cfg=cfg, prints=prints, books=books, amap=amap, return_fills=True)
    fills = []
    for (c, leg), rows in (r or {}).get('fills_by_leg', {}).items():
        for ts, px, sz in rows:
            fills.append((c, ts, px, sz))
    print('fills', len(fills))
    conds = {c for c, _, _, _ in fills}
    series = collections.defaultdict(list)
    for b in books:
        c = b.get('cond')
        if c not in conds: continue
        try:
            series[c].append((b['ts'], (b['no_bid'] + b['no_ask']) / 2,
                              b['no_ask'] - b['no_bid']))
        except Exception:
            continue
    for c in series: series[c].sort()

    def at(c, ts):
        s = series.get(c)
        if not s: return None
        i = bisect.bisect_right(s, (ts, 2, 2)) - 1
        return s[i] if i >= 0 and ts - s[i][0] <= 900 else None

    agg = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0])
    for c, ts, px, sz in fills:
        if c not in settled: continue
        cur = at(c, ts)
        if not cur: continue
        m1 = at(c, ts - 3600)
        m3 = at(c, ts - 10800)
        mom1 = (cur[1] - m1[1]) if m1 else None
        mom3 = (cur[1] - m3[1]) if m3 else None
        spread = cur[2]
        win = 1.0 if settled[c].get('no') else 0.0
        def add(key):
            a = agg[key]; a[0] += sz; a[1] += sz * px; a[2] += sz * win; a[3] += 1
        add(('all', 'all'))
        if mom1 is not None:
            b = '<-2c' if mom1 < -0.02 else '-2..-0.5c' if mom1 < -0.005 else \
                'stable' if mom1 <= 0.005 else '0.5..2c' if mom1 <= 0.02 else '>2c'
            add(('mom1', b))
        if mom3 is not None:
            b = '<-5c' if mom3 < -0.05 else '-5..-1c' if mom3 < -0.01 else \
                'stable' if mom3 <= 0.01 else '1..5c' if mom3 <= 0.05 else '>5c'
            add(('mom3', b))
        b = '<2c' if spread < 0.02 else '2..5c' if spread < 0.05 else '5..10c' if spread < 0.10 else '>10c'
        add(('spread', b))
        stable1 = mom1 is not None and -0.005 <= mom1 <= 0.005
        stable3 = mom3 is not None and -0.01 <= mom3 <= 0.01
        toxic = ((mom1 is not None and mom1 > 0.02) or
                 (mom3 is not None and (mom3 > 0.05 or mom3 < -0.05)))
        if stable1: add(('combo', 'stable1'))
        if stable3: add(('combo', 'stable3'))
        if spread < 0.02: add(('combo', 'tight'))
        if stable1 and spread < 0.02: add(('combo', 'stable1+tight'))
        if stable3 and spread < 0.02: add(('combo', 'stable3+tight'))
        if not toxic and spread < 0.02: add(('combo', 'nontoxic+tight'))
        if not toxic: add(('combo', 'nontoxic'))
        day = datetime.datetime.utcfromtimestamp(ts).strftime('%m-%d')
        half = 'A' if day <= '10-17' else 'B'
        if not toxic and spread < 0.02: add(('half', half + ' nontoxic+tight'))
        if stable3 and spread < 0.02:
            add(('half', half + ' stable3+tight'))
            add(('day', day + ' stable3+tight'))
        if stable1 and spread < 0.02: add(('half', half + ' stable1+tight'))

    for feat, order in (('all', ['all']),
                        ('mom1', ['<-2c', '-2..-0.5c', 'stable', '0.5..2c', '>2c']),
                        ('mom3', ['<-5c', '-5..-1c', 'stable', '1..5c', '>5c']),
                        ('spread', ['<2c', '2..5c', '5..10c', '>10c']),
                        ('combo', ['nontoxic', 'tight', 'nontoxic+tight', 'stable1',
                                   'stable3', 'stable1+tight', 'stable3+tight']),
                        ('half', ['A nontoxic+tight', 'B nontoxic+tight',
                                  'A stable3+tight', 'B stable3+tight',
                                  'A stable1+tight', 'B stable1+tight']),
                        ('day', sorted(k[1] for k in agg if k[0] == 'day'))):
        print(f'\n== {feat} ==')
        for b in order:
            a = agg.get((feat, b))
            if not a: continue
            sh, cost, pay, n = a
            print(f' {b:10s} nfill={n:5d} sh={sh:9,.0f} edge={(pay-cost)/sh*100:+6.2f}c win={pay/sh:6.2%}')


if __name__ == '__main__':
    main()
