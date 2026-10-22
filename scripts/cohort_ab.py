#!/usr/bin/env python3
"""Per-cohort P&L comparison across shadow arms.

Attributes each arm's merge/flatten/settle events to a cohort by the market's
endDate (built from universe.json + universe_hist.jsonl), then reports net per
arm for each cohort.  The fair way to compare arms that started at different
times (all-time totals are polluted by each arm's accumulated naked book).

net = merge_gain + flatten_pnl + settle_pnl  (the 'complete' taker buy shows up
inside the subsequent merge, so it is not counted separately).

Usage: python3 scripts/cohort_ab.py [arm ...]
"""
import json, os, sys, glob, collections

def f(x):
    try: return float(x or 0)
    except Exception: return 0.0

def cond_end_map():
    m = {}
    p = 'data/tape/universe.json'
    if os.path.exists(p):
        for r in json.load(open(p)):
            if r.get('conditionId') and r.get('end'):
                m[r['conditionId']] = r['end']
    p = 'data/tape/universe_hist.jsonl'
    if os.path.exists(p):
        for line in open(p):
            try: o = json.loads(line)
            except Exception: continue
            for r in o.get('rows', []):
                if r.get('conditionId') and r.get('end'):
                    m.setdefault(r['conditionId'], r['end'])
    return m

def arm_cohorts(d, cmap):
    ev_p = os.path.join(d, 'events.jsonl')
    if not os.path.exists(ev_p): return None
    coh = collections.defaultdict(lambda: dict(merge=0.0, flat=0.0, settle=0.0, n=0, sh=0.0))
    for line in open(ev_p):
        try: e = json.loads(line)
        except Exception: continue
        ev = e.get('ev')
        if ev not in ('merge', 'flatten', 'settle'): continue
        end = cmap.get(e.get('cond'))
        if not end: continue
        c = end[:10]
        x = coh[c]; x['n'] += 1
        if ev == 'merge': x['merge'] += f(e.get('gain')); x['sh'] += f(e.get('size'))
        elif ev == 'flatten': x['flat'] += f(e.get('pnl')); x['sh'] += f(e.get('size'))
        else: x['settle'] += f(e.get('pnl', e.get('gain'))); x['sh'] += f(e.get('yes')) + f(e.get('no'))
    return coh

def main():
    arms = sys.argv[1:] or ['data/shadow_h8fs7', 'data/shadow_h8parb',
                            'data/shadow_h8parb_c', 'data/shadow_h8comp',
                            'data/shadow_h8fav6f', 'data/shadow_h8fav6h6',
                            'data/shadow_h8fav85', 'data/shadow_h8fav8595',
                            'data/shadow_h8fav8095', 'data/shadow_h8fav9095',
                            'data/shadow_h8fav9095h6', 'data/shadow_h8fav9095s3t',
                            'data/shadow_h8fav8595s3t30', 'data/shadow_h8fav8595nt15',
                            'data/shadow_h8fav8595m3t15', 'data/shadow_h8fav8595m3t30']
    cmap = cond_end_map()
    data = {a: arm_cohorts(a, cmap) for a in arms}
    cohorts = sorted({c for a in arms if data[a] for c in data[a]})
    for c in cohorts:
        print(f"\n=== cohort {c} ===")
        print(f"  {'arm':18}{'merge$':>8}{'flat$':>8}{'settle$':>9}{'NET$':>9}{'sh':>8}{'c/sh':>7}")
        for a in arms:
            x = (data[a] or {}).get(c)
            if not x: continue
            net = x['merge'] + x['flat'] + x['settle']
            cps = 100 * net / x['sh'] if x['sh'] else 0
            print(f"  {a.replace('data/',''):18}{x['merge']:8.1f}{x['flat']:8.1f}{x['settle']:9.1f}{net:9.1f}{x['sh']:8.0f}{cps:7.2f}")

if __name__ == '__main__':
    main()
