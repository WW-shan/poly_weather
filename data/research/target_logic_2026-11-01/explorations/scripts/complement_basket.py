import sys,json,collections,statistics,random,math
sys.path.insert(0,'scripts')
import event_range_pair_pilot as p
from pathlib import Path
ROOT=Path('.')
events=p.load_event_catalogs()
conditions={m['cond'] for e in events for m in e['markets']}
print('events',len(events),'conditions',len(conditions))
series,times=p.load_book_series(conditions)
settled=json.load(open('data/settled_cache.json'))
def winner(cond):
 r=settled.get(cond)
 if isinstance(r,dict) and isinstance(r.get('yes'),bool) and isinstance(r.get('no'),bool): return r['yes']
 return None
def ep(s): return p.parse_epoch(s)
rows=[]
for e in events:
 dt=e['end_ts']-30*3600
 sel=p.select_range(e,series,times,dt,5,0.70,3600)
 if sel is None: continue
 selected={x['cond'] for x in sel['selected']}
 comp=[m for m in e['markets'] if m['cond'] not in selected]
 if len(comp)<1: continue
 # require all complement books
 books=[]
 for m in comp:
  b=p.last_book(series,times,m['cond'],dt,3600)
  if b is None: break
  books.append((m,b))
 else:
  pass
 if len(books)!=len(comp): continue
 # winner among event
 wins=[c for c in selected if winner(c) is True]
 w_in_range=bool(wins)
 # also if no winner? skip
 if not any(winner(m['cond']) is not None for m in e['markets']): continue
 n=len(e['markets']); mcount=len(comp)
 try:
  cost=sum(float(b['no_ask']) for _,b in books)
  size=min([5.0]+[float(b.get('no_ask_sz') or 0) for _,b in books])
 except Exception: continue
 if size<=0: continue
 payout=(mcount-1)+(1 if w_in_range else 0)
 pnl=size*(payout-cost)
 rows.append(dict(event=e['event'],end=e['end'],n=n,m=mcount,cost=cost,size=size,payout=payout,pnl=pnl,guaranteed=(mcount-1)-cost,winner_in_range=w_in_range,coverage=sel['coverage']))
print('events with complete complement books',len(rows))
if rows:
 tot=sum(r['pnl'] for r in rows); buy=sum(r['cost']*r['size'] for r in rows); sh=sum(r['size']*r['m'] for r in rows)
 print('pnl',tot,'buy',buy,'shares',sh,'unit_c',100*tot/sh if sh else 0)
 print('cost mean/median',statistics.mean(r['cost'] for r in rows),statistics.median(r['cost'] for r in rows))
 print('guaranteed edge mean/median',statistics.mean(r['guaranteed'] for r in rows),statistics.median(r['guaranteed'] for r in rows))
 print('guaranteed positive',sum(r['guaranteed']>0 for r in rows),'winner in range',sum(r['winner_in_range'] for r in rows),'/',len(rows))
 print('top',sorted(rows,key=lambda r:r['pnl'],reverse=True)[:5])
 print('worst',sorted(rows,key=lambda r:r['pnl'])[:5])
 # bootstrap
 vals=[r['pnl'] for r in rows]; rng=random.Random(42); sums=[]
 for _ in range(10000): sums.append(sum(vals[rng.randrange(len(vals))] for _ in range(len(vals))))
 sums.sort(); print('ci',sums[250],sums[9749])
 # fee stress: 1c per share per leg? total per share basket
 for fee in [0.001,0.005,0.01]:
  pnl=sum(r['size']*(r['payout']-r['cost']-fee) for r in rows)
  print('fee',fee,'pnl',pnl)
