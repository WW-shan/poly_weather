#!/usr/bin/env python3
"""Analyze pair completion and locked spread in one contiguous target window.

The window must be a single JSONL file produced by fetch_activity_window.py.
Late-regime target activity is buy-only; sell rows are counted separately and
excluded from the pair reconstruction.
"""
import argparse
import collections
import json
import statistics


def q(vals, p):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(p * len(vals)))] if vals else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    a = ap.parse_args()
    rows = [json.loads(line) for line in open(a.path) if line.strip()]
    trades = [r for r in rows if r.get('type') == 'TRADE' and r.get('side')]
    buys = [r for r in trades if r['side'] == 'BUY']
    sells = [r for r in trades if r['side'] == 'SELL']
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in buys:
        by[r['conditionId']][(r.get('outcome') or '').lower()].append(r)
    both = []
    for cond, legs in by.items():
        if 'yes' not in legs or 'no' not in legs:
            continue
        ys = sum(float(x['size']) for x in legs['yes'])
        ns = sum(float(x['size']) for x in legs['no'])
        yc = sum(float(x.get('usdcSize') or 0) for x in legs['yes'])
        nc = sum(float(x.get('usdcSize') or 0) for x in legs['no'])
        yv, nv = yc / ys, nc / ns
        m = min(ys, ns)
        t0 = min(int(x['timestamp']) for x in legs['yes'])
        t1 = min(int(x['timestamp']) for x in legs['no'])
        both.append(dict(cond=cond, ys=ys, ns=ns, matched=m, pc=yv + nv,
                         lock=m * (1 - yv - nv), gap=abs(t0 - t1),
                         residual=abs(ys - ns)))
    merges = collections.defaultdict(float)
    for r in rows:
        if r.get('type') == 'MERGE':
            merges[r['conditionId']] += float(r.get('size') or 0)
    conv = sum(float(r.get('size') or 0) for r in rows
               if r.get('type') == 'CONVERSION')
    redeem = sum(float(r.get('usdcSize') or 0) for r in rows
                 if r.get('type') == 'REDEEM')
    trade_vol = sum(float(r.get('usdcSize') or 0) for r in trades)
    buy_vol = sum(float(r.get('usdcSize') or 0) for r in buys)
    sell_vol = sum(float(r.get('usdcSize') or 0) for r in sells)
    span = (max(int(r['timestamp']) for r in rows) -
            min(int(r['timestamp']) for r in rows)) / 3600.0
    matched = sum(x['matched'] for x in both)
    buyshares = sum(x['ys'] + x['ns'] for x in both)
    merge_same = sum(min(merges.get(x['cond'], 0.0), x['matched']) for x in both)
    print(f'window {a.path}: {span:.2f}h rows={len(rows):,} trades={len(trades):,}')
    print(f'BUY ${buy_vol:,.0f} SELL ${sell_vol:,.0f} total ${trade_vol:,.0f}; '
          f'MERGE {sum(merges.values()):,.0f}sh CONVERSION {conv:,.0f}sh REDEEM ${redeem:,.0f}')
    print(f'conditions={len(by):,} both-leg={len(both):,} '
          f'both={len(both)/max(len(by),1):.1%}; matched={matched:,.0f}sh '
          f'({matched/max(buyshares,1):.1%} of both-leg buys)')
    if both:
        print(f'pair cost median={statistics.median(x["pc"] for x in both):.4f} '
              f'p25={q([x["pc"] for x in both], .25):.4f} '
              f'p75={q([x["pc"] for x in both], .75):.4f}; '
              f'lock@vwap=${sum(x["lock"] for x in both):,.0f}')
        print(f'pair gap median={statistics.median(x["gap"] for x in both)/60:.1f}m '
              f'p75={q([x["gap"] for x in both], .75)/60:.1f}m '
              f'p90={q([x["gap"] for x in both], .9)/60:.1f}m; '
              f'same-window merge={merge_same:,.0f}sh '
              f'({merge_same/max(matched,1):.1%} of matched)')
        bins = collections.Counter()
        for x in both:
            pc = x['pc']
            b = '<.90' if pc < .90 else '.90-.95' if pc < .95 else '.95-.98' if pc < .98 else '.98-1' if pc < 1 else '>=1'
            bins[b] += 1
        print('pc bins', dict(bins))


if __name__ == '__main__':
    main()
