#!/usr/bin/env python3
import os, re, json, math, glob, csv, datetime as dt, sys
from collections import defaultdict, Counter
ROOT='/Users/ww/Project/poly_weather'
os.chdir(ROOT)
sys.path.insert(0,'scripts')
import carry_gate as cg
import pmlib

CST=dt.timezone(dt.timedelta(hours=8))
UTC=dt.timezone.utc
CUTOFF_WALL=dt.datetime(2026,10,30,11,20,0,tzinfo=CST)

def epoch(s):
    return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def iso(ts):
    return dt.datetime.fromtimestamp(ts,UTC).isoformat().replace('+00:00','Z')
def load_json(p):
    return json.load(open(p,encoding='utf-8'))
def finite(x):
    try: return math.isfinite(float(x))
    except: return False

cache_raw=load_json('data/settled_cache.json')
cache={str(k).lower():v for k,v in cache_raw.items()}
start=load_json('data/forward_h12/start.json')['arms']

def definite(cond):
    w=cache.get(str(cond).lower())
    return w if isinstance(w,dict) and ((w.get('yes') is True and w.get('no') is False) or (w.get('no') is True and w.get('yes') is False)) else None

def inv_stats(inv):
    shares=cost=yes=no=0.0
    for c,p in (inv or {}).items():
        y=float(p.get('yes') or 0); n=float(p.get('no') or 0)
        shares+=y+n; cost+=float(p.get('yes_cost') or 0)+float(p.get('no_cost') or 0)
        yes+=y; no+=n
    return dict(conditions=len(inv or {}),shares=shares,cost=cost,yes=yes,no=no)

def finalize(inv):
    rows=[]; total=0.0; value=0.0; cost=0.0; unresolved_cost=0.0
    wins=losses=0.0; win_n=loss_n=0
    for c,p in sorted((inv or {}).items()):
        y=float(p.get('yes') or 0); n=float(p.get('no') or 0)
        pc=float(p.get('yes_cost') or 0)+float(p.get('no_cost') or 0)
        if y+n <= 1e-9: continue
        w=definite(c)
        if not w:
            unresolved_cost += pc
            rows.append(dict(cond=c,yes=y,no=n,cost=pc,winner=None,pnl=None))
            continue
        payout=y if w.get('yes') is True else n
        pnl=payout-pc
        total+=pnl; value+=payout; cost+=pc
        if pnl>=0: wins+=pnl; win_n+=1
        else: losses+=pnl; loss_n+=1
        rows.append(dict(cond=c,yes=y,no=n,cost=pc,winner='yes' if w.get('yes') is True else 'no',payout=payout,pnl=pnl))
    return dict(pnl=total,value=value,cost=cost,unresolved_cost=unresolved_cost,
                wins=wins,losses=losses,win_conditions=win_n,loss_conditions=loss_n,rows=rows)

def cash_components(events):
    out=dict(merge=0.0,settle=0.0,flatten=0.0,settle_win=0.0,settle_loss=0.0,settle_win_n=0,settle_loss_n=0,realized=0.0)
    for e in events:
        typ=e.get('ev')
        if typ=='merge':
            v=float(e.get('gain') or 0); out['merge']+=v
        elif typ=='settle':
            v=float(e.get('pnl') or 0); out['settle']+=v
            if v>=0: out['settle_win']+=v; out['settle_win_n']+=1
            else: out['settle_loss']+=v; out['settle_loss_n']+=1
        elif typ=='flatten':
            v=float(e.get('pnl') or 0); out['flatten']+=v
    out['realized']=out['merge']+out['settle']+out['flatten']
    return out

def parse_report(path):
    text=open(path,encoding='utf-8').read()
    header=next((x for x in text.splitlines() if x.startswith('CARRY GATE')), '')
    m=re.search(r'min_unit=([\d.]+)c',header); min_unit=float(m.group(1)) if m else 3.83
    m=re.search(r'since=(\S+)',header); since=m.group(1) if m else None
    row=None
    for line in text.splitlines():
        mm=re.match(r'^(shadow_\S+)\s+([\d.]+)\s+(\d+)\s+([\d,]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+([\d,]+)\s+(-?[\d.]+)\s+([\d,]+)\s+([\d.]+)%\s+(\S+)',line)
        if mm:
            g=mm.groups()
            row=dict(name=g[0],age_h=float(g[1]),fills=int(g[2]),buy=float(g[3].replace(',','')),
                     edge_pct=float(g[4]),unit_c=float(g[5]),realized=float(g[6]),eq_mkt=float(g[7]),
                     maxinv=float(g[8].replace(',','')),cash_dd=float(g[9]),open_cost=float(g[10].replace(',','')),
                     coverage=float(g[11])/100.0,verdict=g[12])
            break
    if not row: raise ValueError('no report row '+path)
    row['min_unit_c']=min_unit; row['since']=since
    row['report_utc']=path.rsplit('_',1)[-1][:-4]
    row['report_ts']=epoch(dt.datetime.strptime(row['report_utc'],'%Y%m%dT%H%M%SZ').replace(tzinfo=UTC).isoformat())
    return row,text

def parse_log_eq(arm, cutoff):
    tag=arm[7:] if arm.startswith('shadow_') else arm
    p=f'logs_shadow_{tag}.txt'
    if not os.path.exists(p): return None,None
    rows=[]
    for line in open(p,errors='ignore'):
        m=re.match(r'^\[(\d\d):(\d\d):(\d\d)\] cycle (\d+):.*\beq_mkt\s+(-?\d+(?:\.\d+)?)',line)
        if m: rows.append([int(m.group(1))*3600+int(m.group(2))*60+int(m.group(3)),int(m.group(4)),float(m.group(5)),line.strip()])
    if not rows: return None,None
    mdate=dt.datetime.fromtimestamp(os.path.getmtime(p),CST).date()
    dates=[None]*len(rows); dates[-1]=mdate
    for i in range(len(rows)-1,0,-1): dates[i-1]=dates[i]-(dt.timedelta(days=1) if rows[i-1][0]>rows[i][0] else dt.timedelta())
    best=None
    for r,d in zip(rows,dates):
        ts=dt.datetime.combine(d,dt.time(),CST).timestamp()+r[0]
        if ts<=cutoff and (best is None or ts>best[0]): best=(ts,r[2],r[3])
    return (best[1],best[2]) if best else (None,None)

reports={}
for marker in sorted(glob.glob('data/forward_h12/gate/*.fail')):
    arm=os.path.basename(marker)[:-len('_120h.fail')]
    lines=[x.strip() for x in open(marker) if x.strip()]
    report_path=lines[1]
    if not os.path.isabs(report_path): report_path=os.path.join(ROOT,report_path)
    if not os.path.exists(report_path): continue
    rep,text=parse_report(report_path)
    rep['marker']=marker; rep['report_path']=report_path
    reports[arm]=rep

rows=[]
for arm,rep in sorted(reports.items(), key=lambda kv: kv[1]['since']):
    st=load_json(f'data/{arm}/state.json')
    cap=float((st.get('config') or {}).get('exposure') or cg.configured_cap_from_log(open(f'logs_shadow_{arm[7:]}.txt',errors='ignore').readlines()) or 7500)
    since=epoch(rep['since']); cutoff=since+120*3600
    report_ts=rep['report_ts']; report_cut=since+rep['age_h']*3600
    ev_all=cg.load_events(f'data/{arm}')
    opening=cg.inventory_at(ev_all,since)
    open_cut=cg.inventory_at(ev_all,cutoff)
    opens=inv_stats(opening); opencs=inv_stats(open_cut)
    fills=[e for e in ev_all if e.get('ev')=='fill' and since-1e-9<=cg.event_epoch(e)<cutoff-1e-9]
    buy=sum(float(e.get('size') or 0)*float(e.get('price') or 0) for e in fills)
    buy_sh=sum(float(e.get('size') or 0) for e in fills)
    cash_ev=[e for e in ev_all if e.get('ev') in ('merge','settle','flatten') and since-1e-9<=cg.event_epoch(e)<cutoff-1e-9]
    cash=cash_components(cash_ev)
    fin=finalize(open_cut)
    final_real=cash['realized']+fin['pnl']
    denom=buy_sh+opens['shares']
    final_unit=final_real/denom*100 if denom>1e-9 else 0.0
    # final cash DD: actual cash events + synthetic final settlements at cutoff
    synth=[dict(e) for e in cash_ev]
    for r in fin['rows']:
        if r.get('pnl') is not None:
            synth.append(dict(ev='settle',ts=cutoff,pnl=r['pnl']))
    dd=cg.cash_drawdown_stats(synth)
    final_cov=(1.0 if fin['unresolved_cost']<=1e-9 else max(0.0,fin['cost']/(fin['cost']+fin['unresolved_cost'])))
    final_flags=[]
    if final_real<=0: final_flags.append('real')
    if final_real<=0: final_flags.append('eq')
    if dd['maxdd']>=cap*0.25: final_flags.append('dd')
    if final_cov<0.95: final_flags.append('cov')
    if final_unit<rep['min_unit_c']: final_flags.append('unit')
    if len(fills)<200: final_flags.append('fills')
    if buy<2000: final_flags.append('buy')
    # report-derived failures
    fail_flags=[]
    if rep['realized']<=0: fail_flags.append('real')
    if rep['eq_mkt']<=0: fail_flags.append('eq')
    if rep['cash_dd']>=cap*0.25: fail_flags.append('dd')
    if rep['coverage']<0.95: fail_flags.append('cov')
    if rep['unit_c']<rep['min_unit_c']: fail_flags.append('unit')
    if rep['fills']<200: fail_flags.append('fills')
    if rep['buy']<2000: fail_flags.append('buy')
    # independent report-time reconstruction and denominator check
    fills_rep=[e for e in ev_all if e.get('ev')=='fill' and since-1e-9<=cg.event_epoch(e)<report_cut-1e-9]
    buy_rep=sum(float(e.get('size') or 0)*float(e.get('price') or 0) for e in fills_rep)
    buy_sh_rep=sum(float(e.get('size') or 0) for e in fills_rep)
    cash_rep=cash_components([e for e in ev_all if e.get('ev') in ('merge','settle','flatten') and since-1e-9<=cg.event_epoch(e)<report_cut-1e-9])
    denom_rep=buy_sh_rep+opens['shares']
    unit_rep=cash_rep['realized']/denom_rep*100 if denom_rep>1e-9 else 0
    eq_exact,eq_line=parse_log_eq(arm,cutoff)
    # economic class based on final known outcome
    if final_real>0:
        econ='positive-but-below-unit' if final_unit<rep['min_unit_c'] else 'final-settlement-candidate'
    else:
        # compare already booked losing settlements vs finalizing cutoff-open inventory
        econ='cutoff-open-loss-dominant' if abs(fin['losses'])>abs(cash['settle_loss']) else 'booked-settle-loss-dominant'
    rows.append(dict(arm=arm,family=('combined' if arm.startswith('shadow_combined_') else ('h12' if arm.startswith('shadow_h12') else ('low24' if 'low24' in arm else 'other'))),
        since=rep['since'],cutoff=iso(cutoff),report_utc=rep['report_utc'],report_age_h=rep['age_h'],gate_lag_h=rep['age_h']-120.0,
        min_unit_c=rep['min_unit_c'],cap=cap,
        report=rep,fail_flags=fail_flags,fail_verdict=rep['verdict'],
        opening=opens,open_cutoff=opencs,cash=cash,open_final=fin,
        final_real=final_real,final_unit_c=final_unit,final_coverage=final_cov,final_cash_dd=dd['maxdd'],final_flags=final_flags,
        exact_eq=eq_exact,exact_eq_line=eq_line,
        exact_cutoff=dict(fills=len(fills),buy=buy,buy_sh=buy_sh,realized=cash['realized'],unit_c=(cash['realized']/denom*100 if denom>1e-9 else 0),denom=denom),
        report_recon=dict(fills=len(fills_rep),buy=buy_rep,buy_sh=buy_sh_rep,realized=cash_rep['realized'],unit_c=unit_rep,denom=denom_rep,
                          buy_delta_vs_report=buy_rep-rep['buy'],realized_delta_vs_report=cash_rep['realized']-rep['realized'],unit_delta_vs_report=unit_rep-rep['unit_c']),
        econ_class=econ,
        required_final_for_unit=rep['min_unit_c']/100*denom,
        final_unit_gap=rep['min_unit_c']-final_unit,
        unresolved_cost=fin['unresolved_cost']))

out=dict(generated_utc=iso(dt.datetime.now(UTC).timestamp()),cutoff_wall=CUTOFF_WALL.isoformat(),
         terminal_count=len(rows),excluded_q3tier_b5=dict(reason='due 2026-10-30T03:24:45Z / 11:24:45 CST, after 11:20 CST cutoff'),
         rows=rows)
json.dump(out,open('/tmp/poly_weather_terminal_cutoff_1120.json','w'),indent=1,default=list)
# CSV concise
cols=['arm','family','since','cutoff','report_utc','report_age_h','gate_lag_h','report_realized','report_eq','report_unit_c','report_coverage','report_cash_dd','fail_flags','open_conditions','open_cost','open_final_pnl','final_real','final_unit_c','final_coverage','final_cash_dd','final_flags','econ_class']
with open('/tmp/poly_weather_terminal_cutoff_1120.csv','w',newline='') as fh:
 w=csv.DictWriter(fh,fieldnames=cols); w.writeheader()
 for r in rows:
  q=r['report']; w.writerow(dict(arm=r['arm'],family=r['family'],since=r['since'],cutoff=r['cutoff'],report_utc=r['report_utc'],report_age_h=r['report_age_h'],gate_lag_h=r['gate_lag_h'],report_realized=q['realized'],report_eq=q['eq_mkt'],report_unit_c=q['unit_c'],report_coverage=q['coverage'],report_cash_dd=q['cash_dd'],fail_flags='+'.join(r['fail_flags']),open_conditions=r['open_cutoff']['conditions'],open_cost=r['open_cutoff']['cost'],open_final_pnl=r['open_final']['pnl'],final_real=r['final_real'],final_unit_c=r['final_unit_c'],final_coverage=r['final_coverage'],final_cash_dd=r['final_cash_dd'],final_flags='+'.join(r['final_flags']),econ_class=r['econ_class']))
print('wrote /tmp/poly_weather_terminal_cutoff_1120.json/.csv')
print('terminal',len(rows))
for r in rows:
 print(f"{r['arm']}\tlag={r['gate_lag_h']:.2f}h\topen=${r['open_cutoff']['cost']:.0f}\tfinalΔ=${r['open_final']['pnl']:+.0f}\tfinalR=${r['final_real']:+.0f}\tfinalU={r['final_unit_c']:+.2f}c\tfinalFlags={','.join(r['final_flags']) or 'PASS'}\tecon={r['econ_class']}")
