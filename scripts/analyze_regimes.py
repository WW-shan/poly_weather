#!/usr/bin/env python3
"""Where is the edge?  Break the current snapshot down by regime.

Slices the quoted buckets by
  * time to resolution
  * bucket price (yes_bid)
  * book liquidity
and reports median spread + 24h volume for each slice. Used to pick the
quoting universe: we want wide spread AND real flow, which are usually
in tension.
"""
import sys, os, datetime, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import load_json

def latest():
    fs = sorted(os.listdir('data/snapshots'))
    p = os.path.join('data/snapshots', fs[-1])
    return load_json(p), p

def ttl_hours(end_iso, now):
    try:
        d = datetime.datetime.strptime(end_iso, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        return (d.timestamp() - now) / 3600
    except Exception:
        return None

def show(name, sub):
    if not sub:
        print(f"  {name:<12} n=0"); return
    sp = [x['spread'] for x in sub]
    print(f"  {name:<12} n={len(sub):>4}  med_spread {st.median(sp)*100:5.2f}%  mean {st.mean(sp)*100:5.2f}%  "
          f">=2% {100*sum(1 for v in sp if v>=.02)/len(sp):3.0f}%  "
          f"med_liq ${st.median([x['liq'] for x in sub]):>8,.0f}  med_vol24 ${st.median([x['vol24'] for x in sub]):>7,.0f}")

if __name__ == '__main__':
    snap, path = latest()
    now = snap['ts']; b = snap['buckets']
    print(f"snapshot {path}  ({len(b)} buckets)\n")
    print("by time-to-resolution")
    for nm, lo, hi in [('<6h',-1e9,6),('6-24h',6,24),('24-48h',24,48),('>48h',48,1e9)]:
        show(nm, [x for x in b if (h:=ttl_hours(x['end'], now)) is not None and lo<=h<hi])
    print("\nby bucket price (yes_bid)")
    for nm, lo, hi in [('0-5c',0,.05),('5-20c',.05,.2),('20-50c',.2,.5),('50-80c',.5,.8),('80-100c',.8,1.01)]:
        show(nm, [x for x in b if lo<=x['yes_bid']<hi])
    print("\nby book liquidity")
    for nm, lo, hi in [('<$100',0,100),('$100-1k',100,1000),('$1k-10k',1000,10000),('>$10k',10000,1e9)]:
        show(nm, [x for x in b if lo<=x['liq']<hi])
