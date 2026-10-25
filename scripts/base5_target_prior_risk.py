#!/usr/bin/env python3
"""30-day portfolio risk of base5 using target band-level settlement history.

The base5 eight-window replay has only eight observations and all eight are
positive, so bootstrapping it understates regime risk.  This script instead
uses the target's long-horizon clean single-leg NO settlement distribution,
keeps all three bands on the same calendar day to preserve cross-band
correlation, and scales each band to base5's observed clean-NO shares/day.

It is a stress test, not a return forecast and not a mark-to-market equity
simulation.  A day with no target record in a band gets zero edge for that
band; base5's daily share assumption is held constant.  The result cannot
authorize real money or replace the 120h/30d forward gate.

Run:
  python3 scripts/base5_target_prior_risk.py \
    --json data/research/end_horizon/base5_30d_target_prior_risk_2026-10-25.json
"""
import argparse
import datetime as dt
import json
import os
import statistics
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import base5_event_risk as ber
import target_longterm_risk as tlr


BANDS = (
    ('low_0.80-0.85', 0.80, 0.85,
     ('low_0.80-0.85_24-48h',)),
    ('q_0.85-0.90', 0.85, 0.90,
     ('q_0.85-0.88_3-12h', 'q_0.88-0.90_3-12h')),
    ('q_0.90-0.95', 0.90, 0.95,
     ('q_0.90-0.92_3-12h', 'q_0.92-0.95_3-12h')),
)


def load_weights(path):
    return json.load(open(path))['weights']


def build_band_daily(closed, opened, weights):
    """Return per-band date->edge and base5 shares/day, plus all dates."""
    band_daily = {}
    shares_per_day = {}
    record_counts = {}
    all_dates = set()
    for label, lo, hi, keys in BANDS:
        recs = tlr.basis_records(tlr.clean_no(closed, opened, lo, hi),
                                 'settlement', False)
        daily = tlr.daily_edges(recs)
        mapping = {x[0]: x for x in daily}
        band_daily[label] = mapping
        record_counts[label] = len(recs)
        shares_per_day[label] = sum(float(weights[k]) for k in keys) / 8.0
        all_dates |= set(mapping)
    return band_daily, shares_per_day, record_counts, sorted(all_dates)


def portfolio_daily(band_daily, shares_per_day, dates):
    out = []
    for date in dates:
        pnl = 0.0
        detail = {}
        for label in band_daily:
            row = band_daily[label].get(date)
            edge_c = float(row[5]) if row else 0.0
            detail[label] = edge_c
            pnl += shares_per_day[label] * edge_c / 100.0
        out.append(dict(date=date, pnl=pnl, edge_c=detail))
    return out


def rolling_30d(daily, total_shares_per_day, days=30):
    out = []
    for i in range(max(0, len(daily) - days + 1)):
        part = daily[i:i + days]
        pnl = sum(x['pnl'] for x in part)
        shares = total_shares_per_day * days
        out.append(dict(start=part[0]['date'], end=part[-1]['date'],
                        pnl_usd=pnl,
                        edge_c=(100.0 * pnl / shares if shares else 0.0)))
    return out


def bootstrap(daily_pnls, days, sims, capital, maxdd_cap, seed):
    paths = ber.day_block_bootstrap(
        daily_pnls, days, sims, capital, unresolved_cost=0.0,
        maxdd_cap=maxdd_cap, seed=seed)
    return paths


def summarize_paths(paths, total_shares_per_day, days):
    base = ber.summarize(paths)
    edges = [100.0 * x['profit'] / (total_shares_per_day * days)
             for x in paths]
    base.update(
        edge_median_c=statistics.median(edges),
        edge_p05_c=ber.quantile(edges, 0.05),
        edge_p01_c=ber.quantile(edges, 0.01),
        edge_worst_c=min(edges),
        edge_lt_4c_frac=sum(x < 4.0 for x in edges) / len(edges),
        edge_lt_gate_frac=sum(x < 3.83 for x in edges) / len(edges),
    )
    return base


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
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

    closed = tlr.load_positions(a.closed, False)
    opened = tlr.load_positions(a.open, True)
    weights = load_weights(a.weights)
    band_daily, shares_per_day, record_counts, dates = build_band_daily(
        closed, opened, weights)
    daily = portfolio_daily(band_daily, shares_per_day, dates)
    total_shares = sum(shares_per_day.values())
    paths = bootstrap([x['pnl'] for x in daily], a.days, a.sims,
                      a.capital, a.maxdd_cap, a.seed)
    rolls = rolling_30d(daily, total_shares, a.days)
    band_stats = {}
    for label, mapping in band_daily.items():
        band_rows = list(mapping.values())
        shares = sum(float(x[1]) for x in band_rows)
        pnl = sum(float(x[3]) for x in band_rows)
        band_stats[label] = dict(
            conditions=record_counts[label], days=len(band_rows), shares=shares,
            edge_c=(100.0 * pnl / shares if shares else 0.0),
            negative_days=sum(float(x[5]) < 0 for x in band_rows),
            shares_per_day=shares_per_day[label])
    out = dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        method='target clean single-leg NO strict 0/1 settlement by band; '
               'base5 observed clean-NO shares/day; same-date cross-band '
               'correlation preserved; missing target band day = 0 edge',
        inputs=dict(closed=a.closed, open=a.open, weights=a.weights),
        days=a.days, sims=a.sims, capital=a.capital,
        maxdd_cap=a.maxdd_cap,
        bands=band_stats,
        total_shares_per_day=total_shares,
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
        bootstrap=summarize_paths(paths, total_shares, a.days),
        caveat='Stress only: target band edge is not horizon-specific, missing '
               'band-days get zero, shares/day are held constant, and open-position '
               'mark-to-market drawdown is not modeled. No real-money authorization.',
    )
    print(json.dumps(out, indent=1))
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(out, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
