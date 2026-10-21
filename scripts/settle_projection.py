#!/usr/bin/env python3
"""Project a new arm's settlement P&L from the primary arm's historical
per-price-bucket settlement rate, applied to the new arm's residual inventory.

Why: a forward arm shows only merge P&L until its first settlement.  The
primary arm has 900+ settled conditions, so we can estimate "what does a share
bought at price p actually return at settlement" and apply that to the new
arm's open residual.  This is an estimate, not a substitute for the real settle.
"""
import os, sys, json
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def settle_rate_by_bucket(arm='data/shadow'):
    fills = defaultdict(lambda: dict(y=[0.0, 0.0], n=[0.0, 0.0]))
    settles = {}
    for l in open(os.path.join(arm, 'events.jsonl')):
        e = json.loads(l)
        if e.get('ev') == 'fill':
            d = fills[e['cond']]; k = 'y' if e['leg'] == 'yes' else 'n'
            d[k][0] += float(e['size']); d[k][1] += float(e['size']) * float(e['price'])
        elif e.get('ev') == 'settle':
            settles[e['cond']] = e
    buckets = defaultdict(lambda: [0.0, 0.0])  # bucket -> [shares, pnl]
    for c, e in settles.items():
        d = fills.get(c)
        if not d:
            continue
        ys, yc = d['y']; ns, nc = d['n']
        held = 'yes' if float(e.get('yes') or 0) > 0 else 'no'
        sh = float(e.get('yes') or 0) if held == 'yes' else float(e.get('no') or 0)
        px = (yc / ys if ys else 0) if held == 'yes' else (nc / ns if ns else 0)
        b = int(px * 10) / 10
        buckets[b][0] += sh; buckets[b][1] += float(e.get('pnl') or 0)
    return {b: (p / s if s else 0.0, s) for b, (s, p) in buckets.items()}


def residual_by_bucket(arm):
    st = json.load(open(os.path.join(arm, 'state.json')))
    buckets = defaultdict(lambda: [0.0, 0.0])
    for p in st.get('positions', {}).values():
        if p.get('settled'):
            continue
        for leg in ('yes', 'no'):
            sh = p.get(leg, 0.0); cost = p.get(leg + '_cost', 0.0)
            if sh > 1e-9:
                b = int((cost / sh) * 10) / 10
                buckets[b][0] += sh; buckets[b][1] += cost
    return buckets


def main():
    rate = settle_rate_by_bucket('data/shadow')
    print("primary settlement P&L per share, by buy-price bucket:")
    for b in sorted(rate):
        r, n = rate[b]
        print(f"  {b:.1f}-{b+0.1:.1f}: {r*100:+6.2f}c/sh  (n={n:,.0f} sh)")
    for arm in ('data/shadow_h8s5', 'data/shadow_c8k', 'data/shadow_h8c30',
                'data/shadow_h8fs', 'data/shadow_h8f20', 'data/shadow_h8dg',
                'data/shadow_h8y7', 'data/shadow_h8y3', 'data/shadow_h8best'):
        res = residual_by_bucket(arm)
        est = 0.0; tot_cost = 0.0
        print(f"\n{arm}:")
        for b in sorted(res):
            sh, cost = res[b]
            r = rate.get(b, (0.0, 0))[0]
            e = sh * r
            est += e; tot_cost += cost
            print(f"  {b:.1f}-{b+0.1:.1f}: {sh:6.0f} sh  ${cost:6.0f}  rate {r*100:+6.2f}c -> ${e:+7.1f}")
        print(f"  residual cost ${tot_cost:,.0f} -> projected settlement ${est:+,.1f} "
              f"({est/tot_cost*100 if tot_cost else 0:+.1f}% of residual)")


if __name__ == '__main__':
    main()
