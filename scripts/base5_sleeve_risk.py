#!/usr/bin/env python3
"""30-day base5 risk using target exact-horizon sleeve history.

This refines ``base5_target_prior_risk.py`` from broad price bands to the
target's exact sleeves (24-48h low band and the q tiers).  It joins the 104
activity windows to strict 0/1 settlements, groups each sleeve's P&L by market
end date, scales it to base5's observed clean-NO shares/day, and bootstraps
30-day paths with missing sleeve-days set to zero.

The target activity sample is sparse, so this remains a stress test rather
than a return forecast.  It does not model mark-to-market drawdown and cannot
authorize real money.
"""
import argparse
import collections
import datetime as dt
import json
import os
import statistics
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import base5_event_risk as ber
import base5_target_prior_risk as bpr
import target_sleeve_prior as tsp


KEYS = (
    'low_0.80-0.85_24-48h',
    'q_0.85-0.88_3-12h',
    'q_0.88-0.90_3-12h',
    'q_0.90-0.92_3-12h',
    'q_0.92-0.95_3-12h',
)


def sleeve_specs():
    return {name: (lo, hi, hlo, hhi)
            for name, lo, hi, hlo, hhi in tsp.SLEEVES if name in KEYS}


def select_sleeve(rows, lo, hi, hlo, hhi):
    return [x for x in rows
            if lo <= x['price'] < hi and hlo < x['lead'] <= hhi]


def sleeve_daily(rows):
    """Return date -> (shares, pnl, edge_c) for one sleeve."""
    by_date = collections.defaultdict(lambda: [0.0, 0.0])
    for row in rows:
        pnl = row['size'] * (row['win'] - row['price'])
        acc = by_date[row['end_date']]
        acc[0] += row['size']
        acc[1] += pnl
    return {date: (shares, pnl, 100.0 * pnl / shares if shares else 0.0)
            for date, (shares, pnl) in by_date.items()}


def build(rows, weights):
    specs = sleeve_specs()
    mappings = {}
    shares_per_day = {}
    all_dates = set()
    for name, (lo, hi, hlo, hhi) in specs.items():
        selected = select_sleeve(rows, lo, hi, hlo, hhi)
        mappings[name] = sleeve_daily(selected)
        shares_per_day[name] = float(weights[name]) / 8.0
        all_dates |= set(mappings[name])
    dates = sorted(all_dates)
    daily = []
    for date in dates:
        pnl = 0.0
        detail = {}
        for name in specs:
            row = mappings[name].get(date)
            edge_c = row[2] if row else 0.0
            detail[name] = edge_c
            pnl += shares_per_day[name] * edge_c / 100.0
        daily.append(dict(date=date, pnl=pnl, edge_c=detail))
    return mappings, shares_per_day, daily


def per_sleeve_stats(mappings, selected_rows, shares_per_day):
    out = {}
    for name, mapping in mappings.items():
        shares = sum(x[0] for x in mapping.values())
        pnl = sum(x[1] for x in mapping.values())
        out[name] = dict(
            fills=len(selected_rows[name]), shares=shares, days=len(mapping),
            edge_c=(100.0 * pnl / shares if shares else 0.0),
            negative_days=sum(x[2] < 0 for x in mapping.values()),
            shares_per_day=shares_per_day[name])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights',
                    default='data/research/end_horizon/'
                            'q3tier_base5_expanded_prior_bootstrap_2026-10-25.json')
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--sims', type=int, default=20000)
    ap.add_argument('--capital', type=float, default=7500.0)
    ap.add_argument('--maxdd-cap', type=float, default=0.25)
    ap.add_argument('--seed', type=int, default=20261025)
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)

    weights = json.load(open(a.weights))['weights']
    rows, files = tsp.load_fills(list(tsp.DEFAULT_GLOBS))
    mappings, shares_per_day, daily = build(rows, weights)
    selected = {}
    for name, (lo, hi, hlo, hhi) in sleeve_specs().items():
        selected[name] = select_sleeve(rows, lo, hi, hlo, hhi)
    total_shares = sum(shares_per_day.values())
    paths = ber.day_block_bootstrap(
        [x['pnl'] for x in daily], a.days, a.sims, a.capital,
        unresolved_cost=0.0, maxdd_cap=a.maxdd_cap, seed=a.seed)
    rolls = bpr.rolling_30d(daily, total_shares, a.days)
    out = dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        method='104 target activity windows; exact sleeve band+horizon; strict '
               '0/1 settlement; P&L grouped by market end date; base5 clean-NO '
               'shares/day; missing sleeve-day edge = 0; day-block bootstrap',
        inputs=dict(weights=a.weights, files=len(files)),
        days=a.days, sims=a.sims, capital=a.capital,
        maxdd_cap=a.maxdd_cap, total_shares_per_day=total_shares,
        sleeves=per_sleeve_stats(mappings, selected, shares_per_day),
        daily_days=len(daily),
        observed_daily_pnl=dict(
            mean=statistics.mean(x['pnl'] for x in daily),
            median=statistics.median(x['pnl'] for x in daily),
            negative_days=sum(x['pnl'] < 0 for x in daily),
            total=sum(x['pnl'] for x in daily)),
        worst_days=sorted(
            (dict(date=x['date'], pnl_usd=x['pnl'], edge_c=x['edge_c'])
             for x in daily), key=lambda x: x['pnl_usd'])[:10],
        rolling_30d=dict(
            windows=len(rolls),
            pnl_median=statistics.median(x['pnl_usd'] for x in rolls),
            pnl_p05=ber.quantile([x['pnl_usd'] for x in rolls], 0.05),
            pnl_worst=min(x['pnl_usd'] for x in rolls),
            edge_median_c=statistics.median(x['edge_c'] for x in rolls),
            edge_p05_c=ber.quantile([x['edge_c'] for x in rolls], 0.05),
            edge_worst_c=min(x['edge_c'] for x in rolls)),
        bootstrap=bpr.summarize_paths(paths, total_shares, a.days),
        caveat='Sparse target activity windows, selection-biased sleeve edges, '
               'missing sleeve-days set to zero, constant shares/day, no '
               'mark-to-market path. Stress only; no real-money authorization.',
    )
    print(json.dumps(out, indent=1))
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(out, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
