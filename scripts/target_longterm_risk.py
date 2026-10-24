#!/usr/bin/env python3
"""Reproduce the long-horizon tail risk of the target's clean NO carry.

The headline edge is useful only if it survives 30-day regimes.  This script
uses the complete target closed/open books, keeps clean single-leg NO
0.80-0.90 conditions, and reports:
  * daily / event edge and event concentration;
  * rolling 30-day edge;
  * a day-edge bootstrap at our observed daily share volume.

`--basis settlement` (the default for a hold-to-resolution carry) uses
currentValue - initialValue and accepts only final 0/1 outcomes.  A closed
position whose curPrice is still between 0 and 1 was closed by a sale or is
otherwise not resolved; treating that mark as settlement would mix a live
quote into a hold-to-resolution estimate.  Use --include-unresolved only for
an explicit sensitivity check.  `--basis realized` keeps the target's own
realizedPnl, which contains MERGE/CONVERSION cash and is not the carry edge.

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
        cur = float(r.get('curPrice') or 0) if not is_open else 0.0
        rec = dict(shares=shares,
                   avg=float(r.get('avgPrice') or 0),
                   realized=float(r.get('realizedPnl') or 0),
                   end=(r.get('endDate') or '')[:10],
                   event=r.get('eventSlug') or r.get('title') or '?',
                   settled=(not is_open and cur in (0.0, 1.0)))
        rec['cost'] = float((r.get('initialValue') if is_open
                             else shares * rec['avg']) or 0)
        rec['value'] = float((r.get('currentValue') if is_open
                              else shares * cur) or 0)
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


def basis_records(records, basis, include_unresolved=False):
    """Settlement estimates use final 0/1 outcomes unless explicitly relaxed.

    ``closed-positions`` can contain a position closed by an early sale while
    its market is still unresolved; ``curPrice`` is then a mark, not a payout.
    Realized cash is unaffected and keeps every record.
    """
    if basis == 'settlement' and not include_unresolved:
        return [x for x in records if x.get('settled')]
    return list(records)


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


def event_edges(records, basis='settlement'):
    field = 'settle' if basis == 'settlement' else 'realized'
    by_event = collections.defaultdict(lambda: [0.0, 0.0])
    for x in records:
        a = by_event[x['event']]
        a[0] += x['shares']
        a[1] += x[field]
    return [(k, v[0], v[1], v[1] / v[0] * 100.0 if v[0] else 0.0)
            for k, v in by_event.items()]


def rolling(daily, window=30, basis='settlement'):
    col = 3 if basis == 'settlement' else 2
    out = []
    for i in range(max(0, len(daily) - window + 1)):
        part = daily[i:i + window]
        sh = sum(x[1] for x in part)
        pnl = sum(x[col] for x in part)
        if sh:
            out.append((part[0][0], part[-1][0], sh, pnl, pnl / sh * 100.0))
    return out


def bootstrap(daily, daily_shares, capital, n_boot, seed,
              basis='settlement'):
    rng = random.Random(seed)
    edges = [x[5] if basis == 'settlement' else x[4] for x in daily]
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
    ap.add_argument('--basis', choices=('settlement', 'realized'),
                    default='settlement',
                    help='settlement = value-cost hold-to-resolution; realized = '
                         'target cash including MERGE/CONVERSION (not carry edge)')
    ap.add_argument('--include-unresolved', action='store_true',
                    help='settlement sensitivity only: include closed conditions '
                         'whose curPrice is not exactly 0/1')
    ap.add_argument('--sims', type=int, default=5000)
    ap.add_argument('--seed', type=int, default=20261023)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()

    closed = load_positions(a.closed, False)
    opened = load_positions(a.open, True)
    all_recs = clean_no(closed, opened, a.lo, a.hi)
    recs = basis_records(all_recs, a.basis, a.include_unresolved)
    excluded = [x for x in all_recs if not x.get('settled')]
    if not recs:
        raise SystemExit('no clean NO records in band after basis filter')
    daily = daily_edges(recs)
    events = event_edges(recs, a.basis)
    sh = sum(x['shares'] for x in recs)
    pnl = sum(x['realized'] for x in recs)
    settle = sum(x['settle'] for x in recs)
    basis_total = settle if a.basis == 'settlement' else pnl
    basis_c = basis_total / sh * 100 if sh else 0.0
    daily_basis_col = 3 if a.basis == 'settlement' else 2

    print(f'clean single-leg NO {a.lo:.2f}-{a.hi:.2f}: '
          f'{len(recs):,} conditions / {sh:,.0f} shares')
    if a.basis == 'settlement' and not a.include_unresolved:
        print(f'  strict settlement: excluded {len(excluded):,} non-0/1 '
              f'condition(s) / {sum(x["shares"] for x in excluded):,.0f} shares')
    print(f'  realized {pnl / sh * 100:+.2f}c/sh   settle {settle / sh * 100:+.2f}c/sh'
          f'   basis={a.basis} ({basis_c:+.2f}c)')
    print(f'  days {len(daily)}  events {len(events)}  '
          f'positive months {sum(1 for m in sorted({x[0][:7] for x in daily}) if sum(y[daily_basis_col] for y in daily if y[0].startswith(m)) > 0)}')

    ev_vals = [x[3] for x in events]
    top_n = max(1, math.ceil(len(ev_vals) * 0.01))
    top = sum(sorted((x[2] for x in events), reverse=True)[:top_n])
    print(f'\nevent {a.basis}:')
    print(f'  mean {statistics.mean(ev_vals):+.2f}c  median {statistics.median(ev_vals):+.2f}c  '
          f'p05 {quantile(ev_vals, .05):+.2f}c  p01 {quantile(ev_vals, .01):+.2f}c  '
          f'min {min(ev_vals):+.2f}c  max {max(ev_vals):+.2f}c')
    print(f'  negative {sum(v < 0 for v in ev_vals)}/{len(ev_vals)}  '
          f'top1% profit ${top:,.0f} '
          f'({top / basis_total * 100 if basis_total else 0:.1f}% of total)')

    rolls = rolling(daily, basis=a.basis)
    re = []
    if rolls:
        re = [x[4] for x in rolls]
        print(f'\nrolling 30-day {a.basis} edge:')
        print(f'  median {statistics.median(re):+.2f}c  p05 {quantile(re, .05):+.2f}c  '
              f'min {min(re):+.2f}c')
        print(f'  worst window {min(rolls, key=lambda x: x[4])[0]} .. '
              f'{min(rolls, key=lambda x: x[4])[1]}')

    totals, mdds = bootstrap(daily, a.daily_shares, a.capital, a.sims, a.seed,
                             basis=a.basis)
    totals.sort(); mdds.sort()
    print(f'\n30-day day-edge bootstrap ({a.sims:,}x, {a.daily_shares:,.0f} sh/day):')
    print(f'  profit median ${statistics.median(totals):,.0f}  p05 ${quantile(totals, .05):,.0f}  '
          f'p01 ${quantile(totals, .01):,.0f}  negative {sum(x < 0 for x in totals) / len(totals):.1%}')
    print(f'  maxDD median ${statistics.median(mdds):,.0f}  p05 ${quantile(mdds, .05):,.0f}  '
          f'worst ${min(mdds):,.0f}  (cash constraint caps actual loss near -${a.capital:,.0f})')

    if a.json:
        payload = dict(
            basis=a.basis, lo=a.lo, hi=a.hi, conditions=len(recs),
            include_unresolved=a.include_unresolved,
            excluded_nonfinal=len(excluded),
            excluded_nonfinal_shares=sum(x['shares'] for x in excluded),
            shares=sh, realized=pnl, settlement=settle,
            realized_c=(pnl / sh * 100 if sh else None),
            settlement_c=(settle / sh * 100 if sh else None),
            daily_shares=a.daily_shares, capital=a.capital, sims=a.sims,
            bootstrap=dict(
                profit_median=statistics.median(totals),
                profit_p05=quantile(totals, .05),
                profit_p01=quantile(totals, .01),
                negative_frac=sum(x < 0 for x in totals) / len(totals),
                maxdd_median=statistics.median(mdds),
                maxdd_p05=quantile(mdds, .05),
                maxdd_worst=min(mdds),
            ),
            rolling_30d=dict(
                median=statistics.median(re) if re else None,
                p05=quantile(re, .05) if re else None,
                worst=min(re) if re else None,
            ),
        )
        json.dump(payload, open(a.json, 'w'), indent=1, sort_keys=True)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
