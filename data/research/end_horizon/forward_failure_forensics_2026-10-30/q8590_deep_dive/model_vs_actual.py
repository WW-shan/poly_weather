#!/usr/bin/env python3
import bisect,collections,glob,json,os
ROOT='/Users/ww/Project/poly_weather';H=os.path.join(ROOT,'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/combined_q8590_low_s300_c1000_2026-10-25');F=os.path.join(ROOT,'data/shadow_combined_q8590_low_s300_c1000_8095/events.jsonl')
hr=[];ho={}
for p in sorted(glob.glob(os.path.join(H,'true_q8590_low_s300_c1000_10-*.json'))):
 d=json.load(open(p));hr+=d['fills'];ho.update(d.get('settled') or {})
pc=collections.defaultdict(list);cs={f['cond'] for f in hr};lo=min(f['ts'] for f in hr)-3600;hi=max(f['ts'] for f in hr)+60
for l in open(os.path.join(ROOT,'data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl')):
 try:d=json.loads(l);c=d.get('cond');t=float(d['ts']);p=float(d['p'])
 except:continue
 if c in cs and lo<=t<=hi:pc[c].append((t,p))
for v in pc.values():v.sort()
for f in hr:
 a=pc.get(f['cond'],[]);i=bisect.bisect_right(a,(float(f['ts'])+1e-9,2.0))-1;f['q_pyes']=a[i][1] if i>=0 and float(f['ts'])-a[i][0]<=3600 else None
fr=[];fo={}
for l in open(F):
 e=json.loads(l)
 if e.get('ev')=='fill':fr.append(e)
 elif e.get('ev')=='settle':
  y=float(e.get('yes') or 0);n=float(e.get('no') or 0);pay=float(e.get('payout') or 0);yw=abs(pay-y)<=max(1e-6,1e-4*max(y,1));nw=abs(pay-n)<=max(1e-6,1e-4*max(n,1));
  if yw and not nw:w='yes'
  elif nw and not yw:w='no'
  elif y>0 and n<=1e-9:w='yes' if pay>0 else 'no'
  elif n>0 and y<=1e-9:w='no' if pay>0 else 'yes'
  else:continue
  fo[e['cond']]=w

def calc(rows,outs):
 d=collections.defaultdict(float)
 for f in rows:
  sz=float(f['size']);px=float(f['price']);leg=f.get('leg');p=f.get('q_pyes');w=outs.get(f['cond'])
  d['sh']+=sz;d['cost']+=sz*px
  if p is not None:
   d['pysh']+=sz
   d['model_pnl']+=sz*((1-p if leg=='no' else p)-px)
   d['model_cost']+=sz*px
  if not w or (isinstance(w,dict) and not (w.get('yes') or w.get('no'))):
   d['unresolved_sh']+=sz;d['unresolved_cost']+=sz*px;continue
  won=(w.get('no') if isinstance(w,dict) else w=='no') if leg=='no' else ((w.get('yes') if isinstance(w,dict) else w=='yes'))
  d['resolved_sh']+=sz;d['resolved_cost']+=sz*px;d['actual_pnl']+=sz*((1-px) if won else -px)
 return d
for name,rows,outs in [('HIST',hr,ho),('FWD',fr,fo)]:
 d=calc(rows,outs);sh=d['resolved_sh']
 print(name,json.dumps(dict(total_shares=round(d['sh'],3),resolved_shares=round(sh,3),unresolved_share_frac=round(d['unresolved_sh']/d['sh'],4),model_pnl=round(d['model_pnl'],2),model_c=round(100*d['model_pnl']/d['pysh'],3),actual_pnl=round(d['actual_pnl'],2),actual_c=round(100*d['actual_pnl']/sh,3),outcome_minus_model=round(d['actual_pnl']-d['model_pnl'],2)),sort_keys=True))
