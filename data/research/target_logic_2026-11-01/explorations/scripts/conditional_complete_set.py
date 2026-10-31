import sys,json,collections,statistics,random,math
sys.path.insert(0,'scripts')
import event_range_pair_pilot as p
import fill_model as fm
events=p.load_event_catalogs()
conditions={m['cond'] for e in events for m in e['markets']}
print('events',len(events),'conditions',len(conditions))
series,times=p.load_book_series(conditions)
# select events first
selected_events=[]
for e in events:
 dt=e['end_ts']-30*3600
 sel=p.select_range(e,series,times,dt,5,0.70,3600)
 if sel is not None:
  selected_events.append((e,sel))
print('eligible',len(selected_events))
conds={m['cond'] for e,s in selected_events for m in s['selected']}
since=min(e['end_ts']-72*3600 for e,s in selected_events); until=max(e['end_ts'] for e,s in selected_events)
prints=p.load_prints_for_conditions(conds,since,until)
print('prints',len(prints))
asset_map=fm.asset_map(); settled=json.load(open('data/settled_cache.json'))
def winner(c):
 r=settled.get(c)
 return r.get('yes') if isinstance(r,dict) and isinstance(r.get('yes'),bool) else None
def ep(s): return p.parse_epoch(s)
def run(fee=0.0,min_edge=0.01):
 rows=[]
 for e,sel in selected_events:
  selected={m['cond']:m for m in sel['selected']}
  used=collections.Counter(); pnls=[]; fills=0
  for pr in prints:
   try: ts=float(pr['ts'])
   except: continue
   if ts<sel['decision_ts'] or ts>e['end_ts']: continue
   key=asset_map.get(str(pr.get('asset') or ''))
   if not key: continue
   cond,leg=key; cond=cond.lower()
   if cond not in selected: continue
   b=p.last_book(series,times,cond,ts,300)
   if b is None: continue
   tick=p.tick_for_bucket(selected[cond]['bucket'])
   if str(pr.get('side')).upper()=='SELL':
    fill_leg=leg; q=p.quote_price(b,fill_leg,tick)
    if q is None or float(pr['price'])>q+1e-9: continue
   else:
    fill_leg='no' if leg=='yes' else 'yes'; q=p.quote_price(b,fill_leg,tick)
    if q is None or float(pr['price'])<1-q-1e-9: continue
   opp='no' if fill_leg=='yes' else 'yes'
   try:
    opp_ask=float(b[f'{opp}_ask']); opp_sz=float(b.get(f'{opp}_ask_sz') or 0)
   except: continue
   if q+opp_ask+fee>1-min_edge+1e-9: continue
   qty=min(float(pr['size']),5-used[cond],opp_sz)
   if qty<=1e-9: continue
   # require opposite ask size; touch size at our bid is also a cap
   bid_sz=float(b.get(f'{fill_leg}_bid_sz') or 0)
   if bid_sz>0: qty=min(qty,bid_sz)
   if qty<=1e-9: continue
   used[cond]+=qty; fills+=1; pnls.append(qty*(1-q-opp_ask-fee))
  rows.append(dict(event=e['event'],end=e['end'],fills=fills,pnl=sum(pnls),selected=len(selected)))
 total=sum(r['pnl'] for r in rows); n=sum(r['fills'] for r in rows)
 print('\nfee',fee,'min_edge',min_edge,'events_with_fills',sum(r['fills']>0 for r in rows),'pairs',n,'pnl',round(total,4))
 if n:
  vals=[r['pnl'] for r in rows]; rng=random.Random(42); sums=[]
  for _ in range(10000): sums.append(sum(vals[rng.randrange(len(vals))] for _ in range(len(vals))))
  sums.sort(); print('ci',round(sums[250],4),round(sums[9749],4))
  print('top5 share',sum(sorted(vals,reverse=True)[:5])/total if total else None)
  print('top events',sorted(rows,key=lambda r:r['pnl'],reverse=True)[:5])
for fee in [0.0,0.001,0.005,0.01]: run(fee=fee)
