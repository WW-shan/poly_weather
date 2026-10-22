#!/usr/bin/env python3
"""Adverse selection of the NO 0.80-0.95 band fills.

Replays the conservative fill_model, then measures mid drift at +10m/+60m and
the eventual settlement P&L for exactly those fills.  A negative +10m drift
means the print that filled us was informed (pickoff).
Run: python3 scripts/band_adverse.py
"""
import os, sys, json, statistics, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm
import adverse_selection as adv


def main():
    prints = fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
    books = fm.load_books()
    amap = fm.asset_map()
    settled = json.load(open('data/settled_cache.json'))
    cfg = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.70, max_spread=0.15,
               min_leg_price=0.80, max_leg_price=0.95)
    r = fm.run(ticks=1, cfg=cfg, prints=prints, books=books, amap=amap, return_fills=True)
    fills = []
    for (cond, leg), rows in (r or {}).get('fills_by_leg', {}).items():
        for ts, px, sz in rows:
            fills.append(dict(cond=cond, leg=leg, price=px, size=sz, print_ts=ts))
    print(f'band fills={len(fills)} shares={sum(f["size"] for f in fills):,.0f}')
    if not fills: return
    idx = adv.load_mid_index({f['cond'] for f in fills})
    dr = adv.fill_drifts(fills, idx, horizons=(600, 3600))
    for H in (600, 3600):
        vals = [x[f'drift_{H}'] for x in dr if x.get(f'drift_{H}') is not None]
        if not vals: continue
        print(f'+{H//60}m n={len(vals)} mean={statistics.mean(vals)*100:+.3f}c '
              f'median={statistics.median(vals)*100:+.3f}c '
              f'pickoff(<−1c)={sum(1 for v in vals if v < -0.01)/len(vals):.1%}')
    print('\nby entry price:')
    for lo, hi in ((0.80, 0.85), (0.85, 0.90), (0.90, 0.95)):
        rs = [x for x in dr if lo <= x['price'] < hi]
        if not rs: continue
        vals10 = [x['drift_600'] for x in rs if x.get('drift_600') is not None]
        vals60 = [x['drift_3600'] for x in rs if x.get('drift_3600') is not None]
        if not vals10: continue
        print(f' {lo:.2f}-{hi:.2f} n={len(vals10):5d} +10m={statistics.mean(vals10)*100:+.2f}c '
              f'+60m={statistics.mean(vals60)*100 if vals60 else 0:+.2f}c '
              f'pickoff={sum(1 for v in vals10 if v < -0.01)/len(vals10):.1%}')
    # settlement P&L on the same fills
    sp = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for f in fills:
        c = f['cond']
        if c not in settled: continue
        w = 'yes' if settled[c].get('yes') else 'no'
        payout = 1.0 if w == 'no' else 0.0
        k = round(f['price'], 2)
        a = sp[k]; a[0] += f['size']; a[1] += f['size'] * f['price']; a[2] += f['size'] * payout
    n = sum(a[0] for a in sp.values())
    cost = sum(a[1] for a in sp.values())
    pay = sum(a[2] for a in sp.values())
    print(f'\nsettled fills: shares={n:,.0f} cost=${cost:,.0f} payout=${pay:,.0f} '
          f'pnl=${pay-cost:,.0f} edge={(pay-cost)/n*100 if n else 0:+.2f}c')
    print('settled by entry band:')
    for lo, hi in ((0.80, 0.85), (0.85, 0.90), (0.90, 0.95)):
        ss = [f for f in fills if lo <= f['price'] < hi and f['cond'] in settled]
        sh = sum(f['size'] for f in ss)
        if not sh: continue
        c = sum(f['size'] * f['price'] for f in ss)
        p = sum(f['size'] * (1.0 if (settled[f['cond']].get('no')) else 0.0) for f in ss)
        print(f' {lo:.2f}-{hi:.2f} shares={sh:,.0f} cost=${c:,.0f} pnl=${p-c:,.0f} '
              f'edge={(p-c)/sh*100:+.2f}c')


if __name__ == '__main__':
    main()
