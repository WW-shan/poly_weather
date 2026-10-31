import sys,json,collections,statistics,random
sys.path.insert(0,'scripts')
import event_range_pair_pilot as p
events=p.load_event_catalogs(); conditions={m['cond'] for e in events for m in e['markets']}
print('loading books...',flush=True)
series,times=p.load_book_series(conditions)
settled=json.load(open('data/settled_cache.json'))
def winner(c):
 r=settled.get(c)
 return r.get('yes') if isinstance(r,dict) and isinstance(r.get('yes'),bool) else None
def ep(s): return p.parse_epoch(s)
rows=[]
for e in events:
 dt=e['end_ts']-30*3600
 sel=p.select_range(e,series,times,dt,5,0.70,3600)
 if sel is None: continue
 top=sel['selected'][-1]; b=p.last_book(series,times,top['cond'],dt,3600)
 if b is None: continue
 w=winner(top['cond'])
 if w is None: continue
 try:
  ask=float(b['no_ask']); sz=float(b.get('no_ask_sz') or 0)
 except: continue
 if sz<=0: continue
 qty=min(5.0,sz)
 payout=0.0 if w else qty
 cost=qty*ask
 pnl=payout-cost
 rows.append(dict(event=e['event'],end=e['end'],cond=top['cond'],bucket=top['bucket'],ask=ask,qty=qty,pnl=pnl,winner_yes=w,coverage=sel['coverage']))
print('events',len(rows))
tot=sum(r['pnl'] for r in rows); sh=sum(r['qty'] for r in rows); cost=sum(r['qty']*r['ask'] for r in rows)
print('pnl',round(tot,4),'cost',round(cost,4),'shares',round(sh,2),'unit_c',round(100*tot/sh,4) if sh else None)
print('win no',sum(not r['winner_yes'] for r in rows),'/',len(rows))
print('avg ask',statistics.mean(r['ask'] for r in rows),'median',statistics.median(r['ask'] for r in rows))
vals=[r['pnl'] for r in rows]; rng=random.Random(42); sums=[]
for _ in range(10000): sums.append(sum(vals[rng.randrange(len(vals))] for _ in range(len(vals))))
sums.sort(); print('ci',round(sums[250],4),round(sums[9749],4))
print('top5 share',sum(sorted(vals,reverse=True)[:5])/tot if tot else None)
for fee in [0.001,0.005,0.01]:
 pnl=sum(r['qty']*( (0 if r['winner_yes'] else 1) - r['ask'] - fee) for r in rows)
 print('fee',fee,'pnl',round(pnl,4))
print('by date')
by=collections.defaultdict(lambda:[0,0.,0.])
for r in rows:
 d=r['end'][:10]; by[d][0]+=1; by[d][1]+=r['pnl']; by[d][2]+=r['qty']
for d,v in sorted(by.items()): print(d,v[0],round(v[1],4),round(v[2],2))
