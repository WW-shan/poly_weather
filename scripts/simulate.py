#!/usr/bin/env python3
"""Weather-market maker: P&L model.

For each bucket we post a resting BID on both legs:
    Yes @ yes_bid          (cost yes_bid)
    No  @ 1 - yes_ask      (cost 1 - yes_ask)
Both fill -> we hold a complete set -> MERGE -> $1.  Locked profit = spread.
Only one fills -> directional leg bought at bid, fair value = mid,
                  expected loss = half the spread.
EV per first-fill of size s, pair-fill prob r:
    EV = s * spread * ( r - (1-r)/2 )        break-even at r = 1/3
Weather markets charge fees on TAKERS only -> maker pays 0.
"""
import sys, os, json, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import load_json

# calibration from the target wallet (19h window, 546 markets)
FILLS_PER_MARKET_HOUR = 0.51
MEDIAN_FILL_SHARES    = 5.0
ACTIVE_MARKET_FRACTION= 0.40      # only a slice of quoted buckets are quotable in practice

def load_snapshot(path=None):
    if path is None:
        fs = sorted(os.listdir('data/snapshots'))
        path = os.path.join('data/snapshots', fs[-1])
    return load_json(path), path

def ev_per_share(spread, r):
    return spread * (r - (1 - r) / 2)

def simulate(snap, capital, hours=24, pair_ratio=0.5, fill_mult=1.0,
             active_frac=None, min_edge=0.005, max_edge=0.15, per_bucket_cap_sh=200):
    af = ACTIVE_MARKET_FRACTION if active_frac is None else active_frac
    bk = [b for b in snap['buckets'] if min_edge <= b['spread'] <= max_edge]
    bk = bk[:max(1, int(len(bk) * af))]
    tot_sh = tot_ev = tot_notional = 0.0
    for b in bk:
        sh = min(FILLS_PER_MARKET_HOUR * hours * fill_mult * MEDIAN_FILL_SHARES, per_bucket_cap_sh)
        tot_sh += sh
        tot_ev += sh * ev_per_share(b['spread'], pair_ratio)
        tot_notional += sh * (b['yes_bid'] + (1 - b['yes_ask'])) / 2
    # capital: average notional held ~ half a day of flow (positions resolve daily)
    cap_need = tot_notional / 2
    scale = min(1.0, capital / cap_need) if cap_need > 0 else 0
    net = tot_ev * scale
    return dict(buckets=len(bk), shares=tot_sh*scale, notional=tot_notional*scale,
                net=net, cap_need=cap_need, scale=scale,
                ret=net/capital if capital else 0,
                median_spread=st.median([b['spread'] for b in bk]) if bk else 0)

if __name__ == '__main__':
    snap, path = load_snapshot()
    print(f"snapshot {path}  quoted buckets {len(snap['buckets'])}\n")
    for cap in (10_000, 30_000, 100_000):
        r = simulate(snap, cap)
        print(f"cap ${cap:>7,}: buckets {r['buckets']:>4}  notional/day ${r['notional']:>9,.0f}  "
              f"net/day ${r['net']:>8,.2f}  {r['ret']*100:5.2f}%/day  (cap need ${r['cap_need']:,.0f})")
    print("\nsensitivity: pair-fill probability r  (break-even r = 0.333)")
    print(f"  {'r':>6} {'EV/share':>10} {'net/day $30k':>14} {'%/day':>8}")
    for rr in (0.20,0.30,0.333,0.40,0.50,0.60,0.70):
        res = simulate(snap, 30_000, pair_ratio=rr)
        sp = res['median_spread']
        print(f"  {rr:>6.3f} {ev_per_share(sp,rr):>10.5f} {res['net']:>14,.2f} {res['ret']*100:>7.2f}%")
