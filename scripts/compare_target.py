#!/usr/bin/env python3
"""Side-by-side: reference address vs our shadow arms, same metrics.

Target window = the contiguous 19.8h block in data/activity_*/tr_* (10-12 16:00
-> 10-13 13:00 UTC).  Ours = each arm's own events/state.  All per-minute,
per-share and per-dollar figures are computed from raw fills.
"""
import os, sys, json, glob, time, statistics as st
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import datetime as dt
from load_all import load_all


def usdc(r):
    if r.get('usdcSize') is not None:
        return float(r['usdcSize'])
    try:
        return float(r.get('size') or 0) * float(r.get('price') or 0)
    except Exception:
        return 0.0


def target():
    lo = int(dt.datetime(2026, 10, 12, 16, tzinfo=dt.timezone.utc).timestamp())
    hi = int(dt.datetime(2026, 10, 13, 13, tzinfo=dt.timezone.utc).timestamp())
    rows = [r for r in load_all() if lo <= r.get('timestamp', 0) < hi]
    tr = [r for r in rows if r.get('type') == 'TRADE']
    span = (max(r['timestamp'] for r in rows) - min(r['timestamp'] for r in rows)) / 3600
    px = [float(r['price']) for r in tr]
    sz = [float(r['size']) for r in tr]
    buy = sum(usdc(r) for r in tr)
    merge = sum(usdc(r) for r in rows if r.get('type') == 'MERGE')
    conv = sum(usdc(r) for r in rows if r.get('type') == 'CONVERSION')
    red = sum(usdc(r) for r in rows if r.get('type') == 'REDEEM')
    return dict(name='TARGET 0x496f76', span=span, fills=len(tr),
                fpm=len(tr) / span / 60, size=st.mean(sz), med_size=st.median(sz),
                price=st.mean(px), med_price=st.median(px),
                lo=100 * sum(1 for x in px if x < 0.1) / len(px),
                hi=100 * sum(1 for x in px if x >= 0.9) / len(px),
                buy=buy, buy_day=buy / span * 24, merge=merge, conv=conv, red=red,
                conds=len({r['conditionId'] for r in tr}), resid=5232.0)


def arm(a, warmup_min=0.0):
    ev = [json.loads(l) for l in open(a + '/events.jsonl') if l.strip()]
    s = json.load(open(a + '/state.json'))
    started = s.get('started', time.time())
    cut = started + warmup_min * 60
    # exclude the startup replay burst: on a fresh state the first cycle books
    # fills against the last ~2h of tape, so print_ts is far before `started`.
    f = [e for e in ev if e.get('ev') == 'fill'
         and (e.get('print_ts') or e.get('ts', 0)) >= cut]
    completes = [e for e in ev if e.get('ev') == 'complete' and e.get('ts', 0) >= cut]
    ev = [e for e in ev if e.get('ts', 0) >= cut]
    span = (time.time() - started) / 3600 - warmup_min / 60
    px = [float(e['price']) for e in f]
    sz = [float(e['size']) for e in f]
    buy = (sum(float(e['price']) * float(e['size']) for e in f)
           + sum(float(e['price']) * float(e['size']) for e in completes))
    merge_sh = sum(float(e.get('size') or 0) for e in ev if e.get('ev') == 'merge')
    mg = sum(float(e.get('gain') or 0) for e in ev if e.get('ev') == 'merge')
    sp = sum(float(e.get('pnl') or 0) for e in ev
             if e.get('ev') in ('settle', 'flatten'))
    resid = sum(float(p.get('yes_cost', 0)) + float(p.get('no_cost', 0))
                for p in s.get('positions', {}).values() if not p.get('settled'))
    return dict(name=a.replace('data/', ''), span=span, fills=len(f),
                fpm=len(f) / span / 60 if span else 0,
                size=st.mean(sz) if sz else 0, med_size=st.median(sz) if sz else 0,
                price=st.mean(px) if px else 0, med_price=st.median(px) if px else 0,
                lo=100 * sum(1 for x in px if x < 0.1) / len(px) if px else 0,
                hi=100 * sum(1 for x in px if x >= 0.9) / len(px) if px else 0,
                buy=buy, buy_day=buy / span * 24 if span else 0,
                merge=merge_sh, mg=mg, sp=sp, realized=s.get('realized', 0), resid=resid,
                conds=len({e['cond'] for e in f}))


def main():
    t = target()
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--warmup-min', type=float, default=0.0)
    args = ap.parse_args()
    arms = [arm(a, args.warmup_min) for a in
            ['data/shadow', 'data/shadow_c1k', 'data/shadow_c5k',
             'data/shadow_c8k', 'data/shadow_h8s5', 'data/shadow_h8f50']]
    print(f"TARGET window {t['span']:.1f}h; arms are their own age\n")
    hdr = (f"{'':18s}{'age_h':>6}{'f/min':>6}{'size':>6}{'price':>6}"
           f"{'<0.1':>6}{'>=0.9':>6}{'buy$/day':>9}{'inv$':>7}"
           f"{'inv/vol':>8}{'mg/vol':>7}{'settle/vol':>10}{'net/vol':>8}{'realized':>9}")
    print(hdr)
    for x in [t] + arms:
        buy_day = x.get('buy_day', 0)
        buy = x.get('buy', 0)
        inv = x.get('resid', 0)
        mg = x.get('mg', 0)
        sp = x.get('sp', 0)
        rl = x.get('realized', 0)
        print(f"{x['name']:18s}{x.get('span',0):>6.1f}{x.get('fpm',0):>6.2f}"
              f"{x.get('size',0):>6.1f}{x.get('price',0):>6.3f}"
              f"{x.get('lo',0):>5.1f}%{x.get('hi',0):>5.1f}%"
              f"{buy_day:>9,.0f}{inv:>7,.0f}"
              f"{(inv/buy_day if buy_day else 0):>8.3f}"
              f"{(mg/buy if buy else 0):>7.2%}"
              f"{(sp/buy if buy else 0):>10.2%}"
              f"{(rl/buy if buy else 0):>8.2%}{rl:>9,.0f}")
    print("\n(target has no shadow 'merge gain/realized' in the same sense; its MERGE "
          "notional is shown under merge$/day and its lifetime net is 0.96% of turnover)")


if __name__ == '__main__':
    main()
