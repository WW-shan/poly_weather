#!/usr/bin/env python3
import bisect,collections,json,os
ROOT='/Users/ww/Project/poly_weather';PY=os.path.join(ROOT,'data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl')
for label,path in [('baseline','/tmp/q8590_continuous_8d_frozen.json'),('arrival_proof','/tmp/q8590_continuous_8d_arrivalproof.json')]:
 d=json.load(open(path)); rows=d['fills']; settled={str(k).lower():v for k,v in (d.get('settled') or {}).items()}
 conds={f['cond'] for f in rows}; lo=min(f['ts'] for f in rows)-3600;hi=max(f['ts'] for f in rows)+60
 pc=collections.defaultdict(list)
 for l in open(PY):
  try:x=json.loads(l);c=x.get('cond');t=float(x['ts']);p=float(x['p'])
  except:continue
  if c in conds and lo<=t<=hi:pc[c].append((t,p))
 for v in pc.values():v.sort()
 sh=cost=act=mod=0.;unres=0.;pysh=0.;win=no=0
 for f in rows:
  sz=float(f['size']);px=float(f['price']);leg=f['leg'];sh+=sz;cost+=sz*px
  a=pc.get(f['cond'],[]);i=bisect.bisect_right(a,(float(f['ts'])+1e-9,2.0))-1
  if i>=0 and float(f['ts'])-a[i][0]<=3600:
   p=a[i][1];pysh+=sz;mod+=sz*((1-p if leg=='no' else p)-px)
  w=settled.get(f['cond'])
  if not w or not(w.get('yes') or w.get('no')):unres+=sz;continue
  won=(w.get('no') if leg=='no' else w.get('yes'));act+=sz*((1-px) if won else -px)
  if leg=='no':no+=sz;win+=sz if won else 0
 print(label,json.dumps(dict(fills=len(rows),shares=round(sh,2),buy=round(cost,2),unresolved_share_frac=round(unres/sh,4),no_win_rate=round(win/no,4) if no else None,model_pnl=round(mod,2),model_c=round(100*mod/pysh,3),actual_pnl=round(act,2),actual_c=round(100*act/sh,3)),sort_keys=True))
