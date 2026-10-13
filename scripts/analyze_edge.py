import sys, json, statistics as st
sys.path.insert(0,'scripts')
from pmlib import load_json
from collections import Counter

evs = load_json('data/raw/events_weather.json')
MAXSPREAD = 0.20   # ignore buckets with no real two-sided quote

rows=[]; buckets=[]; skipped=[]
for e in evs:
    ms=[m for m in e['markets'] if m.get('active') and not m.get('closed')]
    if len(ms)<2: continue
    ys=[]; sp=[]; good=[]
    for m in ms:
        ba=m.get('bestAsk'); bb=m.get('bestBid')
        if not ba or not bb or ba<=0 or bb<=0 or (ba-bb)>MAXSPREAD or ba<=bb:
            continue
        good.append(m); ys.append(ba); sp.append(ba-bb)
        buckets.append({'slug':m['slug'],'yes_ask':ba,'yes_bid':bb,'spread':ba-bb,
            'taker_pair':ba+(1-bb),'maker_pair':bb+(1-ba),'liq':m.get('liquidityNum',0),
            'vol24':m.get('volume24hr',0),'tick':m.get('orderPriceMinTickSize'),
            'minSize':m.get('orderMinSize'),'rewardMaxSpread':m.get('rewardsMaxSpread'),
            'rewardMinSize':m.get('rewardsMinSize'),'endDate':m.get('endDate')})
    if len(good)<2: skipped.append(e['slug']); continue
    n=len(good)
    rows.append({'slug':e['slug'],'n_total':len(ms),'n_quoted':n,'vol24':e.get('volume24hr',0),
        'sum_yes_ask':sum(ys),'median_spread':st.median(sp),
        'negrisk_yes_arb':1-sum(ys),                       # buy 1 Yes each @ask -> merge $1
        'negrisk_no_arb':(n-1)-sum((1-b['yes_bid']) for b in buckets[-n:]),
    })

sp=[b['spread'] for b in buckets]
mk=[b['spread'] for b in buckets]            # maker pair edge == spread
tk=[-b['spread'] for b in buckets]           # taker pair edge == -spread
print(f"events w/ >=2 quoted buckets: {len(rows)}   quoted buckets: {len(buckets)}   skipped events: {len(skipped)}")
print(f"\n== per-bucket two-sided spread (Yes ask - Yes bid) ==")
q=lambda a,f: sorted(a)[int(len(a)*f)]
print(f"  median {st.median(sp)*100:.2f}%   mean {st.mean(sp)*100:.2f}%   p10 {q(sp,.10)*100:.2f}%  p25 {q(sp,.25)*100:.2f}%  p75 {q(sp,.75)*100:.2f}%  p90 {q(sp,.90)*100:.2f}%")
print(f"  spread histogram (cents): {[(k, v) for k,v in sorted(Counter(round(x*100) for x in sp).items()) if k<=12]}")
print(f"\n== MAKER: post bid on Yes + bid on No, both fill, MERGE -> $1 ==")
print(f"  edge = spread.  median {st.median(mk)*100:.2f}%   share>0: {100*sum(1 for x in mk if x>0)/len(mk):.1f}%")
print(f"\n== TAKER: hit ask on both sides, MERGE -> $1 ==")
print(f"  edge = -spread. median {st.median(tk)*100:.2f}%  (always negative = never free money)")
ya=[r['negrisk_yes_arb'] for r in rows]
print(f"\n== neg-risk whole-event, buy 1 Yes of every bucket @ask -> merge $1 (taker) ==")
print(f"  median {st.median(ya)*100:+.2f}%  share>0: {100*sum(1 for x in ya if x>0)/len(ya):.1f}%  best {max(ya)*100:+.2f}%")
vol=[r['vol24'] for r in rows]
print(f"\n== scale ==")
print(f"  events {len(rows)}  vol24h median ${st.median(vol):,.0f}  sum ${sum(vol):,.0f}")
print(f"  bucket liquidity median ${st.median([b['liq'] for b in buckets]):,.0f}  total ${sum(b['liq'] for b in buckets):,.0f}")
print(f"  rewardMinSize values: {Counter(b['rewardMinSize'] for b in buckets).most_common(4)}")
print(f"  rewardMaxSpread values: {Counter(b['rewardMaxSpread'] for b in buckets).most_common(4)}")
json.dump({'events':rows,'buckets':buckets}, open('data/edge_snapshot.json','w'))
print("\nsaved data/edge_snapshot.json")
