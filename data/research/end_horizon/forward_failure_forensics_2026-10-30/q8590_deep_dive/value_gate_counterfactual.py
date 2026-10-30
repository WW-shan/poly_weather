#!/usr/bin/env python3
exec(open('/tmp/analyze_fairvalue_bins.py').read().split("def bname")[0])
def eval_gate(rows,outs,is_hist,thr):
 d=dict(sh=0,cost=0,pnl=0,no=0,win=0,fills=0,conds=set())
 for f in rows:
  if f.get('leg')!='no' or f['cond'] not in outs or f.get('q_pyes') is None:continue
  w=outs[f['cond']];won=(w.get('no') if isinstance(w,dict) else w=='no');p=float(f['q_pyes']);sz=float(f['size']);px=float(f['price']);me=(1-p)-px
  if me < thr:continue
  d['sh']+=sz;d['cost']+=sz*px;d['pnl']+=sz*((1-px) if won else -px);d['no']+=sz;d['win']+=sz if won else 0;d['fills']+=1;d['conds'].add(f['cond'])
 return d
for name,rows,outs,h in [('HIST',hr,ho,True),('FWD',fr,fo,False)]:
 print(name)
 for thr in (-.05,0,.02,.05):
  d=eval_gate(rows,outs,h,thr)
  print(thr,json.dumps(dict(fills=d['fills'],conds=len(d['conds']),shares=round(d['sh'],1),pnl=round(d['pnl'],2),c=round(100*d['pnl']/d['sh'],2),winrate=round(d['win']/d['no'],4)),sort_keys=True))
