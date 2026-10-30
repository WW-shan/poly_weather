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

def bname(x):
 if x<-.10:return '<=-10c'
 if x<-.05:return '-10..-5c'
 if x<0:return '-5..0c'
 if x<.05:return '0..+5c'
 return '>+5c'
def run(rows,outs,is_hist):
 b=collections.defaultdict(lambda:dict(sh=0,cost=0,pnl=0,win=0,no=0,fills=0,conds=set(),sleeves=collections.Counter()))
 for f in rows:
  if f.get('leg')!='no' or f['cond'] not in outs or f.get('q_pyes') is None:continue
  w=outs[f['cond']];won=(w.get('no') if isinstance(w,dict) else w=='no')
  p=float(f['q_pyes']);sz=float(f['size']);px=float(f['price']);me=(1-p)-px
  sl=('q' if px>=.85 else 'low') if is_hist else (f.get('sleeves') or ['?'])[0]
  for key in [(sl,bname(me)),('ALL',bname(me)),(sl,'ALL'),('ALL','ALL')]:
   x=b[key];x['sh']+=sz;x['cost']+=sz*px;x['pnl']+=sz*((1-px) if won else -px);x['no']+=sz;x['win']+=sz if won else 0;x['fills']+=1;x['conds'].add(f['cond']);x['sleeves'][sl]+=sz
 for k,x in sorted(b.items()):
  print(k,json.dumps(dict(fills=x['fills'],conds=len(x['conds']),shares=round(x['sh'],2),avgpx=round(x['cost']/x['sh'],4),winrate=round(x['win']/x['no'],4),actual_c=round(100*x['pnl']/x['sh'],2)),sort_keys=True))
print('HIST');run(hr,ho,True)
print('FWD');run(fr,fo,False)
