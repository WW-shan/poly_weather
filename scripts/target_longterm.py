#!/usr/bin/env python3
"""Long-horizon P&L of the reference address using COMPLETE position data.

Inputs (built by fetch_target_full.py / fetch_target_open.py):
  data/target_closed.jsonl   57,681 closed positions (stable TIMESTAMP sort)
  data/target_open.jsonl     20,804 open positions (TOKENS ASC ∪ DESC)

P&L = sum(closed.realizedPnl) + sum(open.realizedPnl) + sum(open.cashPnl).
Decomposition by condition type shows the edge is PAIRED merge arb, not naked
directional YES/NO. See TARGET_LONGTERM_ANALYSIS.md / FINDINGS §139.
"""
import json, collections, argparse

def load(p):
    return [json.loads(l) for l in open(p) if l.strip()]

def f(r, k):
    try: return float(r.get(k) or 0)
    except Exception: return 0.0

def ym(r):
    ed = (r.get('endDate') or '')[:7]
    return ed if ed and not ed.startswith('1970') else '?'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
    a = ap.parse_args()
    c = load(a.closed); o = load(a.open)

    creal = sum(f(r, 'realizedPnl') for r in c)
    oreal = sum(f(r, 'realizedPnl') for r in o)
    ocash = sum(f(r, 'cashPnl') for r in o)
    total = creal + oreal + ocash
    print(f'closed positions {len(c):,}  realized ${creal:,.0f}')
    print(f'open positions   {len(o):,}  realized ${oreal:,.0f}  cash ${ocash:,.0f}  net ${oreal+ocash:,.0f}')
    print(f'TOTAL 7-mo P&L   ${total:,.0f}')

    # monthly
    m = collections.defaultdict(lambda: dict(cr=0.0, orr=0.0, oc=0.0, nc=0, no=0))
    for r in c:
        x = m[ym(r)]; x['cr'] += f(r, 'realizedPnl'); x['nc'] += 1
    for r in o:
        x = m[ym(r)]; x['orr'] += f(r, 'realizedPnl'); x['oc'] += f(r, 'cashPnl'); x['no'] += 1
    print('\nmonth     closed$   open_net$     NET$')
    for k in sorted(m):
        x = m[k]; print(f'{k:8} {x["cr"]:9.0f} {x["orr"]+x["oc"]:10.0f} {x["cr"]+x["orr"]+x["oc"]:9.0f}')

    # condition-type decomposition (closed)
    g = collections.defaultdict(lambda: {'Yes': [0, 0.0], 'No': [0, 0.0]})
    for r in c:
        x = g[r['conditionId']][r.get('outcome', '?')]; x[0] += 1; x[1] += f(r, 'realizedPnl')
    typ = collections.defaultdict(lambda: [0, 0.0]); pcs = []
    for cid, v in g.items():
        t = 'paired' if (v['Yes'][0] > 0 and v['No'][0] > 0) else ('yesonly' if v['Yes'][0] > 0 else 'noonly')
        typ[t][0] += 1; typ[t][1] += v['Yes'][1] + v['No'][1]
        if t == 'paired':
            pass
    print('\ncondition type        n     net$')
    for t in ['paired', 'yesonly', 'noonly']:
        print(f'  {t:10} {typ[t][0]:7,} {typ[t][1]:10,.0f}')
    print(f'  open residual           {len(o):7,} {oreal+ocash:10,.0f}')
    print(f'  => TOTAL                          {total:10,.0f}')

    gc = sum(f(r, 'totalBought') * f(r, 'avgPrice') for r in c) + sum(f(r, 'initialValue') for r in o)
    print(f'\ngross cost ${gc:,.0f}  net/cost {100*total/gc:.2f}%')

if __name__ == '__main__':
    main()
