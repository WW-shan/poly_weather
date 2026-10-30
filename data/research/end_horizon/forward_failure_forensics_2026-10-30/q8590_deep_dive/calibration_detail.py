#!/usr/bin/env python3
import bisect, collections, glob, json, math, os
ROOT='/Users/ww/Project/poly_weather'
HIST=os.path.join(ROOT,'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/combined_q8590_low_s300_c1000_2026-10-25')
FWD=os.path.join(ROOT,'data/shadow_combined_q8590_low_s300_c1000_8095/events.jsonl')

def wilson(k,n,z=1.959963984540054):
    if not n:return (None,None)
    p=k/n; den=1+z*z/n; mid=(p+z*z/(2*n))/den
    half=z*math.sqrt((p*(1-p)+z*z/(4*n))/n)/den
    return mid-half,mid+half

def norm_cdf(x):return .5*(1+math.erf(x/math.sqrt(2)))
def binom_z(k,n,p0):
    if not n:return None
    z=(k/n-p0)/math.sqrt(p0*(1-p0)/n) if 0<p0<1 else None
    return z

# history
rows=[]; outcomes={}
for path in sorted(glob.glob(os.path.join(HIST,'true_q8590_low_s300_c1000_10-*.json'))):
    d=json.load(open(path))
    rows += d['fills']; outcomes.update(d.get('settled') or {})
# Join historical point-in-time model P(YES), latest snapshot <= fill within 1h.
py_by_cond=collections.defaultdict(list)
hconds={f['cond'] for f in rows}; hlo=min(f['ts'] for f in rows)-3600; hhi=max(f['ts'] for f in rows)+60
with open(os.path.join(ROOT,'data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl')) as fh:
    for line in fh:
        try:
            d=json.loads(line); c=d.get('cond'); ts=float(d['ts']); p=float(d['p'])
        except Exception:
            continue
        if c in hconds and hlo<=ts<=hhi: py_by_cond[c].append((ts,p))
for v in py_by_cond.values(): v.sort()
for f in rows:
    a=py_by_cond.get(f['cond'],[]); i=bisect.bisect_right(a,(float(f['ts'])+1e-9,2.0))-1
    f['q_pyes']=a[i][1] if i>=0 and float(f['ts'])-a[i][0]<=3600 else None

# forward
frows=[]; fout={}
for line in open(FWD):
    e=json.loads(line)
    if e.get('ev')=='fill':frows.append(e)
    elif e.get('ev')=='settle':
        y=float(e.get('yes') or 0); n=float(e.get('no') or 0); pay=float(e.get('payout') or 0)
        yw=abs(pay-y)<=max(1e-6,1e-4*max(y,1)); nw=abs(pay-n)<=max(1e-6,1e-4*max(n,1))
        fout[e['cond']]={'yes':bool(yw and not nw) or (y>0 and n<=1e-9 and pay>1e-9),
                         'no':bool(nw and not yw) or (n>0 and y<=1e-9 and pay>1e-9)}

def cond_stats(rows, outs):
    g=collections.defaultdict(lambda:dict(sh=0.,cost=0.,py=0.,pysh=0.,legs=collections.Counter(),sleeves=collections.Counter()))
    for f in rows:
        x=g[f['cond']]; sz=float(f['size']); px=float(f['price'])
        x['sh']+=sz;x['cost']+=sz*px;x['legs'][f.get('leg')]+=sz
        if f.get('q_pyes') is not None:
            x['py']+=sz*float(f['q_pyes']);x['pysh']+=sz
        for s in (f.get('sleeves') or (['q'] if px>=.85 else ['low'])):
            x['sleeves'][s]+=sz
    out=[]
    for c,x in g.items():
        w=outs.get(c)
        if not w or not(w.get('yes') or w.get('no')) or not x['pysh']:continue
        leg=max(x['legs'],key=x['legs'].get); sleeve=max(x['sleeves'],key=x['sleeves'].get)
        if leg=='no': win=bool(w.get('no')); pwin=1-x['py']/x['pysh']
        else: win=bool(w.get('yes')); pwin=x['py']/x['pysh']
        out.append(dict(cond=c,sleeve=sleeve,leg=leg,sh=x['sh'],avg_px=x['cost']/x['sh'],pwin=pwin,won=win))
    return out

def summarize(name,cs,groupfn):
    print('\n##',name)
    b=collections.defaultdict(list)
    for x in cs:b[groupfn(x)].append(x)
    for key,rs in sorted(b.items()):
        n=len(rs); k=sum(r['won'] for r in rs); p0=sum(r['pwin']*r['sh'] for r in rs)/sum(r['sh'] for r in rs)
        lo,hi=wilson(k,n); z=binom_z(k,n,p0)
        pnl=sum((1-r['avg_px'] if r['won'] else -r['avg_px'])*r['sh'] for r in rs)
        sh=sum(r['sh'] for r in rs)
        print(json.dumps(dict(group=key,conds=n,wins=k,actual=round(k/n,4),actual_share_weighted=round(sum(r['sh'] for r in rs if r['won'])/sum(r['sh'] for r in rs),4),model=round(p0,4),wilson=[None if lo is None else round(lo,4),None if hi is None else round(hi,4)],z=None if z is None else round(z,2),shares=round(sh,2),actual_c=round(100*pnl/sh,3),model_c=round(100*sum((r['pwin']-r['avg_px'])*r['sh'] for r in rs)/sh,3)),sort_keys=True))
h=cond_stats(rows,outcomes); f=cond_stats(frows,fout)
for name,cs in [('HIST',h),('FWD',f)]:
    summarize(name,cs,lambda x:(x['sleeve'],x['leg']))
    summarize(name,cs,lambda x:(x['leg'],'px<.85' if x['avg_px']<.85 else '.85-.90' if x['avg_px']<.90 else '.90+'))
