#!/usr/bin/env python3
"""Estimate the maker fill rate from the recorded tape.

Rule: a resting BID on token T at price p is filled by an incoming SELL
printing at price <= p.  The tape carries the taker's side and the token id,
so a fill is `side=='SELL' and price <= best_bid(T)` at that moment.

Measures
  * fills / bucket / hour        - how often a resting order at the touch trades
  * shares / bucket / hour       - capacity
  * pair-fill rate r             - P(2nd leg also fills | 1st leg filled)
                                   (break-even for the merge strategy is r=1/3)
"""
import json, sys, os, statistics as st
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def load(path):
    return [json.loads(l) for l in open(path) if l.strip()]

def build_asset_map(universe='data/tape/universe.json'):
    """asset id -> (conditionId, leg)"""
    u = json.load(open(universe))
    m = {}
    for r in u:
        m[r['yes']] = (r['conditionId'], 'yes')
        m[r['no']]  = (r['conditionId'], 'no')
    return m

def dedup(tr):
    seen = set(); out = []
    for t in tr:
        k = (t['ts'], t['cond'], t.get('asset'), t['price'], t['size'], t['side'])
        if k in seen: continue
        seen.add(k); out.append(t)
    return out


def run(pair_window=3600):
    tr = dedup(load('data/tape/trades.jsonl')); bk = load('data/tape/books.jsonl')
    if not tr or len(bk) < 2: return None
    amap = build_asset_map()

    hist = defaultdict(list)                      # (cond,leg) -> [(ts,bid,size)]
    for b in sorted(bk, key=lambda x: x['ts']):
        hist[(b['cond'], 'yes')].append((b['ts'], b['yes_bid'], b['yes_bid_sz']))
        hist[(b['cond'], 'no')].append((b['ts'], b['no_bid'], b['no_bid_sz']))

    fills = defaultdict(list)
    for t in sorted(tr, key=lambda x: x['ts']):
        if t['side'] != 'SELL': continue
        key = amap.get(t['asset'])
        if not key: continue
        h = hist.get(key)
        if not h: continue
        bid = None
        for ts, p, sz in h:
            if ts <= t['ts']: bid = (p, sz)
            else: break
        if bid is None: continue
        if t['price'] <= bid[0] + 1e-9:
            fills[key].append((t['ts'], t['price'], t['size']))

    ts_all = [b['ts'] for b in bk] + [t['ts'] for t in tr]
    span_h = max((max(ts_all) - min(ts_all)) / 3600.0, 1e-9)
    n_buckets = len(hist)
    n_fills = sum(len(v) for v in fills.values())
    shares = sum(s for v in fills.values() for _, _, s in v)

    both = one = 0
    for cond in {c for c, _ in hist}:
        y = fills.get((cond, 'yes'), []); n = fills.get((cond, 'no'), [])
        if not y and not n: continue
        if y and n and any(abs(a[0]-b[0]) <= pair_window for a in y for b in n): both += 1
        else: one += 1
    r = both/(both+one) if (both+one) else 0.0

    return dict(span_h=span_h, buckets=n_buckets, trades=len(tr), fills=n_fills, shares=shares,
                fills_per_bucket_h=n_fills/n_buckets/span_h,
                shares_per_bucket_h=shares/n_buckets/span_h,
                both=both, one=one, pair_rate=r,
                median_fill=st.median([s for v in fills.values() for _,_,s in v]) if fills else 0)

if __name__ == '__main__':
    res = run()
    if not res:
        print("not enough tape data yet"); sys.exit(0)
    print(f"tape span            : {res['span_h']*60:.1f} min")
    print(f"buckets tracked      : {res['buckets']}")
    print(f"trades seen          : {res['trades']}")
    print(f"hypothetical fills   : {res['fills']}  ({res['shares']:.0f} shares)")
    print(f"fills/bucket/hour    : {res['fills_per_bucket_h']:.3f}")
    print(f"shares/bucket/hour   : {res['shares_per_bucket_h']:.2f}")
    print(f"median fill size     : {res['median_fill']:.1f} shares")
    print(f"buckets both/one leg : {res['both']} / {res['one']}")
    print(f"PAIR-FILL RATE r     : {res['pair_rate']:.3f}   (break-even 0.333)")
