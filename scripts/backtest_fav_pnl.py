#!/usr/bin/env python3
"""Settlement-aware historical backtest: fill_model fills + settled_cache outcomes.

Answers "was favourite-only +EV on ALREADY-RESOLVED cohorts?" without waiting for
new settlements.  fill_model is optimistic on queue (assume fill), so treat the
result as an upper bound on fills but a real settlement P&L on those fills.

Run: python3 scripts/backtest_fav_pnl.py
"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm

prints = fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
books = fm.load_books()
amap = fm.asset_map()
settled = json.load(open('data/settled_cache.json'))


def backtest(cfg, ticks, label):
    r = fm.run(ticks=ticks, cfg=cfg, prints=prints, books=books, amap=amap, return_fills=True)
    if not r:
        print(label, "no data"); return
    fills = r['fills_by_leg']
    conds = {c for c, _ in fills}
    merge_gain = settle_pnl = pairs = filled_sh = naked_sh = res_naked = unr_naked = 0.0
    for cond in conds:
        yf = fills.get((cond, 'yes'), []); nf = fills.get((cond, 'no'), [])
        ys = sum(s for _, _, s in yf); yc = sum(p * s for _, p, s in yf)
        ns = sum(s for _, _, s in nf); nc = sum(p * s for _, p, s in nf)
        filled_sh += ys + ns
        yavg = yc / ys if ys else 0.0; navg = nc / ns if ns else 0.0
        m = min(ys, ns)
        if m > 0:
            merge_gain += m * (1 - yavg - navg); pairs += m
        if ys > m:
            q = ys - m; naked_sh += q
            if cond in settled:
                settle_pnl += q * ((1.0 if settled[cond].get('yes') else 0.0) - yavg); res_naked += q
            else: unr_naked += q
        if ns > m:
            q = ns - m; naked_sh += q
            if cond in settled:
                settle_pnl += q * ((1.0 if settled[cond].get('no') else 0.0) - navg); res_naked += q
            else: unr_naked += q
    total = merge_gain + settle_pnl
    denom = filled_sh if filled_sh else 1
    print(f"{label}\n  fills={r['fills']} shares={filled_sh:.0f} pairs={pairs:.0f} "
          f"merge=${merge_gain:.0f} settle(resolved)=${settle_pnl:.0f} "
          f"naked={naked_sh:.0f} (resolved {res_naked:.0f}, unresolved {unr_naked:.0f})\n"
          f"  TOTAL=${total:.0f}  edge={100*total/denom:.2f}c/sh  "
          f"buckets={r['buckets']} r={r['r']:.3f}")


if __name__ == '__main__':
    base = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.70, max_spread=0.15)
    fav = dict(base, min_leg_price=0.60)
    fav7 = dict(base, min_leg_price=0.70)
    b8095 = dict(base, min_leg_price=0.80, max_leg_price=0.95)
    b8595 = dict(base, min_leg_price=0.85, max_leg_price=0.95)
    b95 = dict(base, min_leg_price=0.95)
    sym = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15)
    print(f"tape: {len(prints)} prints, {len(books)} books, {len(settled)} settled conds")
    backtest(fav, 1, 'favorite-only (leg>=0.60, yes_mid<=0.70, improve1)')
    backtest(fav7, 1, 'favorite-only (leg>=0.70, improve1)')
    backtest(b8095, 1, 'band NO 0.80-0.95 (naked carry, improve1)')
    backtest(b8595, 1, 'band NO 0.85-0.95 (naked carry, improve1)')
    backtest(b95, 1, 'band NO 0.95-1.00 (naked carry, improve1)')
    backtest(sym, 1, 'symmetric (all, improve1)')
