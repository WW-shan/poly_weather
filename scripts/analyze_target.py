#!/usr/bin/env python3
"""Decompose the reference address's P&L into its actual cash-flow sources.

Answers: does 0x496f76... make money from locked pair spreads (MERGE),
from neg-risk CONVERSION, from settlement REDEEM (directional), or rewards?
Read-only over data/activity_*.json.
"""
import json, glob, sys, collections, datetime as dt
sys.path.insert(0, 'scripts')
from pmfetch import load_fixed


def load_rows():
    rows, seen = [], set()
    for f in sorted(glob.glob('data/activity_*.json')):
        try:
            d = load_fixed(f)
        except Exception:
            continue
        for r in d:
            k = (r.get('transactionHash'), r.get('type'), r.get('asset'),
                 r.get('size'), r.get('price'), r.get('timestamp'))
            if k in seen:
                continue
            seen.add(k)
            rows.append(r)
    return rows


def main():
    rows = load_rows()
    ts = [r['timestamp'] for r in rows]
    span_h = (max(ts) - min(ts)) / 3600
    print(f"records {len(rows)}  span {dt.datetime.utcfromtimestamp(min(ts))} "
          f"-> {dt.datetime.utcfromtimestamp(max(ts))}  ({span_h:.2f}h)")

    by_type = collections.defaultdict(lambda: dict(n=0, usdc=0.0, size=0.0))
    sides = collections.Counter()
    for r in rows:
        t = r['type']
        b = by_type[t]
        b['n'] += 1
        b['usdc'] += float(r.get('usdcSize') or 0)
        b['size'] += float(r.get('size') or 0)
        if t == 'TRADE':
            sides[r.get('side')] += 1
    print("\n== cash-flow by activity type ==")
    for t, b in sorted(by_type.items(), key=lambda kv: -kv[1]['usdc']):
        print(f"  {t:16s} n={b['n']:5d}  usdc=${b['usdc']:>12,.2f}  size={b['size']:>12,.1f}")
    print("  TRADE sides:", dict(sides))

    buys = [r for r in rows if r['type'] == 'TRADE']
    spent = sum(float(r['usdcSize']) for r in buys)
    merge = sum(float(r['usdcSize']) for r in rows if r['type'] == 'MERGE')
    conv = sum(float(r['usdcSize']) for r in rows if r['type'] == 'CONVERSION')
    redeem = sum(float(r['usdcSize']) for r in rows if r['type'] == 'REDEEM')
    rebate = sum(float(r['usdcSize']) for r in rows if 'REBATE' in r['type'])
    inflow = merge + conv + redeem + rebate
    print(f"\n  buy spend        ${spent:>12,.2f}")
    print(f"  merge proceeds   ${merge:>12,.2f}   ({100*merge/inflow:.1f}% of inflow)")
    print(f"  conversion       ${conv:>12,.2f}   ({100*conv/inflow:.1f}%)")
    print(f"  redeem           ${redeem:>12,.2f}   ({100*redeem/inflow:.1f}%)")
    print(f"  rebates          ${rebate:>12,.2f}   ({100*rebate/inflow:.1f}%)")
    print(f"  net cash (in-out)${inflow-spent:>12,.2f}   (before residual inventory)")

    # per-condition accounting
    cond = collections.defaultdict(lambda: dict(
        buy={0: [0.0, 0.0], 1: [0.0, 0.0]},  # idx -> [shares, cost]
        merge=0.0, conv=0.0, redeem=0.0, title=''))
    for r in rows:
        c = r.get('conditionId') or ''
        if not c:
            continue
        d = cond[c]
        if r['type'] == 'TRADE':
            i = int(r.get('outcomeIndex', 0))
            d['buy'][i][0] += float(r['size'])
            d['buy'][i][1] += float(r['usdcSize'])
        elif r['type'] == 'MERGE':
            d['merge'] += float(r['usdcSize'])
        elif r['type'] == 'CONVERSION':
            d['conv'] += float(r['usdcSize'])
        elif r['type'] == 'REDEEM':
            d['redeem'] += float(r['usdcSize'])
        if not d['title']:
            d['title'] = r.get('title', '')

    # matched pairs consumed by MERGE/CONVERSION: assume both legs bought,
    # average cost per leg; locked spread per pair = 1 - (avg_yes + avg_no)
    pair_stats = []
    for c, d in cond.items():
        my, mn = d['buy'][0][0], d['buy'][1][0]
        cy, cn = d['buy'][0][1], d['buy'][1][1]
        py = cy / my if my else 0.0
        pn = cn / mn if mn else 0.0
        pairs = min(my, mn)
        if pairs > 0 and (d['merge'] + d['conv']) > 0:
            pair_stats.append((pairs, py + pn, d['merge'] + d['conv'], d['title']))
    if pair_stats:
        tot_pairs = sum(p for p, _, _, _ in pair_stats)
        wsum = sum(p * s for p, s, _, _ in pair_stats)
        print(f"\n== matched-pair economics (conditions with both legs + merge/conv) ==")
        print(f"  conditions {len(pair_stats)}  paired shares {tot_pairs:,.1f}")
        print(f"  weighted avg pair cost (yes+no) = ${wsum/tot_pairs:.4f}")
        print(f"  => locked gross spread per pair   = ${1 - wsum/tot_pairs:.4f} "
              f"({100*(1-wsum/tot_pairs):.2f}¢)")
        ps = sorted(s for _, s, _, _ in pair_stats)
        q = lambda x: ps[min(len(ps)-1, int(x*len(ps)))]
        print(f"  pair cost quantiles: p10={q(.1):.3f} p50={q(.5):.3f} "
              f"p90={q(.9):.3f}  (pairs priced >1: "
              f"{sum(1 for s in ps if s>1.0)}/{len(ps)})")

    # residual inventory valued at average cost
    resid_cost = 0.0
    resid_sh = 0.0
    for c, d in cond.items():
        consumed = d['merge'] + d['conv'] + d['redeem']  # $1/share approx
        my, mn = d['buy'][0][0], d['buy'][1][0]
        cy, cn = d['buy'][0][1], d['buy'][1][1]
        # approximate remaining shares = bought - consumed (consumed in shares == usdc at $1)
        ry = max(0.0, my - consumed)
        rn = max(0.0, mn - consumed)
        py = cy / my if my else 0.0
        pn = cn / mn if mn else 0.0
        resid_sh += ry + rn
        resid_cost += ry * py + rn * pn
    print(f"\n  residual inventory (approx) {resid_sh:,.0f} sh, cost ${resid_cost:,.2f}")
    print(f"  => realized+locked over window = inflow - spent - residual_cost "
          f"= ${inflow - spent - resid_cost:,.2f}")

    # hourly net cash
    print("\n== hourly cash flow ==")
    buckets = collections.defaultdict(lambda: [0.0, 0.0])
    t0 = min(ts)
    for r in rows:
        h = int((r['timestamp'] - t0) // 3600)
        v = float(r.get('usdcSize') or 0)
        if r['type'] == 'TRADE':
            buckets[h][0] += v
        elif r['type'] in ('MERGE', 'CONVERSION', 'REDEEM') or 'REBATE' in r['type']:
            buckets[h][1] += v
    print(f"  {'hr':>3} {'buy$':>10} {'in$':>10} {'net$':>10}")
    for h in sorted(buckets):
        b, i = buckets[h]
        print(f"  {h:>3} {b:>10,.0f} {i:>10,.0f} {i-b:>10,.0f}")


if __name__ == '__main__':
    main()
