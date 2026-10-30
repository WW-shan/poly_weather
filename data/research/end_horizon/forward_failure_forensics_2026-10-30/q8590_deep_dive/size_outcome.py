#!/usr/bin/env python3
import bisect, collections, glob, json, math, os
ROOT='/Users/ww/Project/poly_weather'; H=os.path.join(ROOT,'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/combined_q8590_low_s300_c1000_2026-10-25'); F=os.path.join(ROOT,'data/shadow_combined_q8590_low_s300_c1000_8095/events.jsonl')
rows=[]; ho={}
for p in sorted(glob.glob(os.path.join(H,'true_q8590_low_s300_c1000_10-*.json'))):
 d=json.load(open(p)); rows+=d['fills']; ho.update(d.get('settled') or {})
# add model p
pc=collections.defaultdict(list); cs={f['cond'] for f in rows}; lo=min(f['ts'] for f in rows)-3600; hi=max(f['ts'] for f in rows)+60
for line in open(os.path.join(ROOT,'data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl')):
 try:d=json.loads(line); c=d.get('cond'); t=float(d['ts']); p=float(d['p'])
 except:continue
 if c in cs and lo<=t<=hi:pc[c].append((t,p))
for v in pc.values():v.sort()
for f in rows:
 a=pc.get(f['cond'],[]);i=bisect.bisect_right(a,(float(f['ts'])+1e-9,2.0))-1;f['q_pyes']=a[i][1] if i>=0 and float(f['ts'])-a[i][0]<=3600 else None
fr=[];fo={}
for line in open(F):
 e=json.loads(line)
 if e.get('ev')=='fill':fr.append(e)
 elif e.get('ev')=='settle':
  y=float(e.get('yes') or 0);n=float(e.get('no') or 0);pay=float(e.get('payout') or 0);yw=abs(pay-y)<=max(1e-6,1e-4*max(y,1));nw=abs(pay-n)<=max(1e-6,1e-4*max(n,1));
  if yw and not nw:w='yes'
  elif nw and not yw:w='no'
  elif y>0 and n<=1e-9:w='yes' if pay>0 else 'no'
  elif n>0 and y<=1e-9:w='no' if pay>0 else 'yes'
  else:continue
  fo[e['cond']]=w

def group(rows,outs,slfn):
 b=collections.defaultdict(lambda:dict(conds=set(),shares=0,cost=0,condshares=collections.Counter(),loss_sh=0,win_sh=0,py=0,pysh=0))
 for f in rows:
  if f.get('leg')!='no' or f['cond'] not in outs:continue
  s=slfn(f);x=b[s];sz=float(f['size']);x['shares']+=sz;x['cost']+=sz*float(f['price']);x['conds'].add(f['cond']);x['condshares'][f['cond']]+=sz
  if (outs[f['cond']].get('no') if isinstance(outs[f['cond']],dict) else outs[f['cond']]=='no'):x['win_sh']+=sz
  else:x['loss_sh']+=sz
  if f.get('q_pyes') is not None:x['py']+=sz*float(f['q_pyes']);x['pysh']+=sz
 out=[]
 for s,x in b.items():
  n=len(x['conds']); win_conds=sum((outs[c].get('no') if isinstance(outs[c],dict) else outs[c]=='no') for c in x['conds']);loss_conds=n-win_conds
  win_cs=[x['condshares'][c] for c in x['conds'] if (outs[c].get('no') if isinstance(outs[c],dict) else outs[c]=='no')];loss_cs=[x['condshares'][c] for c in x['conds'] if not (outs[c].get('no') if isinstance(outs[c],dict) else outs[c]=='no')]
  out.append(dict(group=s,cond= n,win_conds=win_conds,loss_conds=loss_conds,shares=x['shares'],avg_px=x['cost']/x['shares'],avg_pyes=x['py']/x['pysh'] if x['pysh'] else None,win_share_frac=x['win_sh']/x['shares'],avg_sh_per_win_cond=sum(win_cs)/len(win_cs) if win_cs else None,avg_sh_per_loss_cond=sum(loss_cs)/len(loss_cs) if loss_cs else None,loss_to_win_size=(sum(loss_cs)/len(loss_cs))/(sum(win_cs)/len(win_cs)) if win_cs and loss_cs else None))
 return sorted(out,key=lambda x:x['group'])
print('HIST')
for x in group(rows,ho,lambda f:'q' if float(f['price'])>=.85 else 'low'):print(json.dumps(x,sort_keys=True))
print('FWD')
for x in group(fr,fo,lambda f:(f.get('sleeves') or ['?'])[0]):print(json.dumps(x,sort_keys=True))
