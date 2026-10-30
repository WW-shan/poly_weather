#!/usr/bin/env python3
import bisect,collections,glob,json,os,re
ROOT='/Users/ww/Project/poly_weather';H=os.path.join(ROOT,'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/combined_q8590_low_s300_c1000_2026-10-25');F=os.path.join(ROOT,'data/shadow_combined_q8590_low_s300_c1000_8095/events.jsonl');U=os.path.join(ROOT,'data/research/_frozen/tape_20261025T1850Z/universe_hist.jsonl')
hr=[];ho={}
for p in sorted(glob.glob(os.path.join(H,'true_q8590_low_s300_c1000_10-*.json'))):
 d=json.load(open(p));hr+=d['fills'];ho.update(d.get('settled') or {})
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
conds={f['cond'] for f in hr+fr};slug={}
# state forward
st=json.load(open(os.path.join(ROOT,'data/shadow_combined_q8590_low_s300_c1000_8095/state.json')))
for section in ('positions','_books_last'):
 for c,v in (st.get(section) or {}).items():
  if c in conds and v.get('slug'):slug[c]=v['slug']
# historical universe
missing=conds-set(slug)
for l in open(U):
 try:d=json.loads(l)
 except:continue
 for r in d.get('rows') or []:
  c=r.get('conditionId')
  if c in missing and r.get('slug'):slug[c]=r['slug']
missing-=set(slug)
print('conds',len(conds),'mapped',len(slug),'missing',len(missing))
def city(c):
 s=slug.get(c,'')
 m=re.match(r'highest-temperature-in-(.+?)-on-[a-z]+-\d+-\d{4}',s)
 return (m.group(1).replace('-',' ') if m else 'other')
def summarize(name,rows,outs):
 g=collections.defaultdict(lambda:dict(sh=0,cost=0,pnl=0,win=0,no=0,conds=set()))
 for f in rows:
  if f.get('leg')!='no' or f['cond'] not in outs:continue
  w=outs[f['cond']];won=(w.get('no') if isinstance(w,dict) else w=='no');sz=float(f['size']);px=float(f['price']);x=g[city(f['cond'])];x['sh']+=sz;x['cost']+=sz*px;x['pnl']+=sz*((1-px) if won else -px);x['win']+=sz if won else 0;x['no']+=sz;x['conds'].add(f['cond'])
 total=sum(x['sh'] for x in g.values())
 print('\n',name,'total sh',total)
 for k,x in sorted(g.items(),key=lambda kv:-kv[1]['sh']):
  print(json.dumps(dict(city=k,share_frac=round(x['sh']/total,3),conds=len(x['conds']),shares=round(x['sh'],1),avgpx=round(x['cost']/x['sh'],4),winrate=round(x['win']/x['no'],4),pnl=round(x['pnl'],2),c=round(100*x['pnl']/x['sh'],2)),sort_keys=True))
summarize('HIST',hr,ho);summarize('FWD',fr,fo)
