#!/usr/bin/env python3
"""Reproduce the long-horizon tail risk of the target's clean NO carry.

The headline edge is useful only if it survives 30-day regimes.  This script
uses the complete target closed/open books, keeps clean single-leg NO
0.80-0.90 conditions, and reports:
  * daily / event realized edge and event concentration;
  * rolling 30-day realized edge;
  * a day-edge bootstrap at our observed daily share volume.

The bootstrap is a stress on the edge distribution, not a cash-feasible trading
simulation: a real account stops buying when cash is exhausted, so a raw
bootstrap loss larger than capital cannot actually occur without new deposits.

Run: python3 scripts/target_longterm_risk.py
"""
import argparse
import collections
import json
import math
import os
import random
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load_positions(path, is_open):
    out = collections.defaultdict(dict)
    for line in open(path):
        r = json.loads(line)
        side = (r.get('outcome') or '').lower()
        if side not in ('yes', 'no'):
            continue
        shares = float((r.get('size') if is_open else r.get('totalBought')) or 0)
        if shares <= 0:
            continue
        rec = dict(shares=shares,
                   avg=float(r.get('avgPrice') or 0),
                   realized=float(r.get('realizedPnl') or 0),
                   end=(r.get('endDate') or '')[:10],
                   event=r.get('eventSlug') or r.get('title') or '?')
        rec['cost'] = float((r.get('initialValue') if is_open
                             else shares * rec['avg']) or 0)
        rec['value'] = float((r.get('currentValue') if is_open
                              else shares * float(r.get('curPrice') or 0)) or 0)
        rec['settle'] = rec['value'] - rec['cost']
        out[r['conditionId']][side] = rec
    return out


def clean_no(closed, opened, lo, hi):
    """Single-leg NO conditions with no opposite leg in either book."""
    out = []
    for cid, legs in closed.items():
        if cid in opened or set(legs) != {'no'}:
            continue
        x = legs['no']
        if x['end'] < '2026-05-01' or not (lo <= x['avg'] < hi):
            continue
        rec = dict(x)
        rec['cid'] = cid
        out.append(rec)
    return out


def quantile(vals, q):
    vals = sorted(vals)
    if not vals:
        return 0.0
    return statistics.quantiles(vals, n=100)[max(0, min(99, int(q * 100) - 1))]


def daily_edges(records):
    by_day = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    for x in records:
        a = by_day[x['end']]
        a[0] += x['shares']
        a[1] += x['realized']
        a[2] += x['settle']
    return [(d, sh, r, s, (r / sh * 100.0 if sh else 0.0),
             (s / sh * 100.0 if sh else 0.0))
            for d, (sh, r, s) in sorted(by_day.items())]


def event_edges(records):
    by_event = collections.defaultdict(lambda: [0.0, 0.0])
    for x in records:
        a = by_event[x['event']]
        a[0] += x['shares']
        a[1] += x['realized']
    return [(k, v[0], v[1], v[1] / v[0] * 100.0 if v[0] else 0.0)
            for k, v in by_event.items()]


def rolling(daily, window=30):
    out = []
    for i in range(max(0, len(daily) - window + 1)):
        part = daily[i:i + window]
        sh = sum(x[1] for x in part)
        pnl = sum(x[2] for x in part)
        if sh:
            out.append((part[0][0], part[-1][0], sh, pnl, pnl / sh * 100.0))
    return out


def bootstrap(daily, daily_shares, capital, n_boot, seed):
    rng = random.Random(seed)
    edges = [x[4] for x in daily]
    totals, mdds = [], []
    for _ in range(n_boot):
        seq = [daily_shares * rng.choice(edges) / 100.0 for _ in range(30)]
        cum = peak = 0.0
        mdd = 0.0
        for pnl in seq:
            cum += pnl
            peak = max(peak, cum)
            mdd = min(mdd, cum - peak)
        totals.append(cum)
        mdds.append(mdd)
    return totals, mdds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
    ap.add_argument('--lo', type=float, default=0.80)
    ap.add_argument('--hi', type=float, default=0.90)
    ap.add_argument('--daily-shares', type=float, default=6500)
    ap.add_argument('--capital', type=float, default=7500)
    ap.add_argument('--sims', type=int, default=5000)
    ap.add_argument('--seed', type=int, default=20261023)
    a = ap.parse_args()

    closed = load_positions(a.closed, False)
    opened = load_positions(a.open, True)
    recs = clean_no(closed, opened, a.lo, a.hi)
    if not recs:
        raise SystemExit('no clean NO records in band')
    daily = daily_edges(recs)
    events = event_edges(recs)
    sh = sum(x['shares'] for x in recs)
    pnl = sum(x['realized'] for x in recs)
    settle = sum(x['settle'] for x in recs)

    print(f'clean single-leg NO {a.lo:.2f}-{a.hi:.2f}: '
          f'{len(recs):,} conditions / {sh:,.0f} shares')
    print(f'  realized {pnl / sh * 100:+.2f}c/sh   settle {settle / sh * 100:+.2f}c/sh')
    print(f'  days {len(daily)}  events {len(events)}  '
          f'positive months {sum(1 for m in sorted({x[0][:7] for x in daily}) if sum(y[2] for y in daily if y[0].startswith(m)) > 0)}')

    ev_vals = [x[3] for x in events]
    top_n = max(1, math.ceil(len(ev_vals) * 0.01))
    top = sum(sorted((x[2] for x in events), reverse=True)[:top_n])
    print('\nevent realized:')
    print(f'  mean {statistics.mean(ev_vals):+.2f}c  median {statistics.median(ev_vals):+.2f}c  '
          f'p05 {quantile(ev_vals, .05):+.2f}c  p01 {quantile(ev_vals, .01):+.2f}c  '
          f'min {min(ev_vals):+.2f}c  max {max(ev_vals):+.2f}c')
    print(f'  negative {sum(v < 0 for v in ev_vals)}/{len(ev_vals)}  '
          f'top1% profit ${top:,.0f} ({top / pnl * 100 if pnl else 0:.1f}% of total)')

    rolls = rolling(daily)
    if rolls:
        re = [x[4] for x in rolls]
        print('\nrolling 30-day realized edge:')
        print(f'  median {statistics.median(re):+.2f}c  p05 {quantile(re, .05):+.2f}c  '
              f'min {min(re):+.2f}c')
        print(f'  worst window {min(rolls, key=lambda x: x[4])[0]} .. '
              f'{min(rolls, key=lambda x: x[4])[1]}')

    totals, mdds = bootstrap(daily, a.daily_shares, a.capital, a.sims, a.seed)
    totals.sort(); mdds.sort()
    print(f'\n30-day day-edge bootstrap ({a.sims:,}x, {a.daily_shares:,.0f} sh/day):')
    print(f'  profit median ${statistics.median(totals):,.0f}  p05 ${quantile(totals, .05):,.0f}  '
          f'p01 ${quantile(totals, .01):,.0f}  negative {sum(x < 0 for x in totals) / len(totals):.1%}')
    print(f'  maxDD median ${statistics.median(mdds):,.0f}  p05 ${quantile(mdds, .05):,.0f}  '
          f'worst ${min(mdds):,.0f}  (cash constraint caps actual loss near -${a.capital:,.0f})')


if __name__ == '__main__':
    main()
