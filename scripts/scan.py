#!/usr/bin/env python3
"""Weather-market edge scanner.

Pulls every active Polymarket weather event and measures, per temperature bucket:
  * two-sided spread          -> the maker merge edge (post Yes bid + No bid, merge -> $1)
  * taker merge cost          -> always negative (5% taker fee + spread)
  * neg-risk whole-event arb  -> buy 1 Yes of every bucket @ask, merge -> $1

Saves a timestamped snapshot so the edge can be tracked over time.
"""
import sys, os, json, time, statistics as st
from collections import Counter, defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import fetch

GAMMA = "https://gamma-api.polymarket.com/events"
MAX_SPREAD = 0.20          # buckets wider than this have no real two-sided quote

def get_events(tag='weather', pages=6):
    out, seen = [], set()
    for off in range(0, pages*100, 100):
        url = f"{GAMMA}?tag_slug={tag}&closed=false&limit=100&offset={off}&order=volume24hr&ascending=false"
        d = fetch(url)
        if not d: break
        for e in d:
            if e['slug'] not in seen:
                seen.add(e['slug']); out.append(e)
        if len(d) < 100: break
    return out

def scan():
    evs = get_events()
    ts = int(time.time())
    buckets, events, skipped = [], [], 0
    for e in evs:
        ms = [m for m in e.get('markets', []) if m.get('active') and not m.get('closed')]
        if len(ms) < 2: continue
        good = []
        for m in ms:
            ba, bb = m.get('bestAsk'), m.get('bestBid')
            if not ba or not bb or ba <= bb or (ba - bb) > MAX_SPREAD: continue
            good.append((m, ba, bb))
        if len(good) < 2:
            skipped += 1; continue
        for m, ba, bb in good:
            buckets.append(dict(
                ts=ts, event=e['slug'], bucket=m.get('groupItemTitle') or m['slug'],
                slug=m['slug'], conditionId=m.get('conditionId'),
                yes_bid=bb, yes_ask=ba, spread=round(ba-bb, 6),
                maker_edge=round(ba-bb, 6),                 # post both bids, merge -> $1
                taker_edge=round(-(ba-bb), 6),              # hit both asks, merge -> $1 (negative)
                liq=round(m.get('liquidityNum') or 0, 2),
                vol24=round(m.get('volume24hr') or 0, 2),
                min_size=m.get('orderMinSize'), tick=m.get('orderPriceMinTickSize'),
                rwd_min=m.get('rewardsMinSize'), rwd_spread=m.get('rewardsMaxSpread'),
                end=m.get('endDate'),
            ))
        events.append(dict(ts=ts, slug=e['slug'], n_buckets=len(ms), n_quoted=len(good),
                           vol24=e.get('volume24hr') or 0,
                           sum_yes_ask=round(sum(x[1] for x in good), 6),
                           negrisk_yes_arb=round(1 - sum(x[1] for x in good), 6),
                           median_spread=round(st.median([x[1]-x[2] for x in good]), 6)))
    snap = dict(ts=ts, events=events, buckets=buckets)
    os.makedirs('data/snapshots', exist_ok=True)
    path = f"data/snapshots/snap_{ts}.json"
    json.dump(snap, open(path, 'w'))
    return snap, path, len(evs), skipped

def report(snap, path, n_ev, skipped):
    b = snap['buckets']; e = snap['events']
    sp = [x['spread'] for x in b]
    q = lambda a, f: sorted(a)[min(len(a)-1, int(len(a)*f))]
    print(f"events fetched      : {n_ev}")
    print(f"events with quotes  : {len(e)}   (skipped {skipped})")
    print(f"quoted buckets      : {len(b)}")
    print()
    print("== maker merge edge (= two-sided spread) ==")
    print(f"  median {st.median(sp)*100:5.2f}%   mean {st.mean(sp)*100:5.2f}%   "
          f"p25 {q(sp,.25)*100:5.2f}%   p75 {q(sp,.75)*100:5.2f}%   p90 {q(sp,.90)*100:5.2f}%")
    print(f"  buckets with edge >= 2%: {sum(1 for x in sp if x>=0.02)}"
          f"   >= 5%: {sum(1 for x in sp if x>=0.05)}   >=10%: {sum(1 for x in sp if x>=0.10)}")
    print()
    print("== top 15 buckets by maker edge ==")
    print(f"  {'edge':>6} {'yes_bid':>8} {'yes_ask':>8} {'liq$':>9} {'vol24$':>9}  bucket")
    for x in sorted(b, key=lambda z: -z['spread'])[:15]:
        print(f"  {x['spread']*100:5.2f}% {x['yes_bid']:8.3f} {x['yes_ask']:8.3f} "
              f"{x['liq']:9,.0f} {x['vol24']:9,.0f}  {x['bucket'][:28]:<30} {x['event'][:34]}")
    print()
    print("== top 8 events by 24h volume ==")
    for x in sorted(e, key=lambda z: -z['vol24'])[:8]:
        print(f"  ${x['vol24']:>9,.0f}  buckets {x['n_quoted']:>2}/{x['n_buckets']:<2} "
              f"medspread {x['median_spread']*100:5.2f}%  sumYesAsk {x['sum_yes_ask']:.3f}  {x['slug'][:46]}")
    print()
    print("== neg-risk whole-event arb (buy 1 Yes of every bucket @ask -> merge $1) ==")
    ya = [x['negrisk_yes_arb'] for x in e]
    print(f"  median {st.median(ya)*100:+.2f}%   share>0: {100*sum(1 for x in ya if x>0)/len(ya):.1f}%   best {max(ya)*100:+.2f}%")
    print(f"\nsnapshot -> {path}")

if __name__ == '__main__':
    snap, path, n_ev, skipped = scan()
    report(snap, path, n_ev, skipped)
