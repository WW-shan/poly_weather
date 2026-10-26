#!/usr/bin/env python3
"""Compare two target-prior bootstrap assumptions for a fixed local sleeve mix.

The independent sleeve-event bootstrap resamples target city-date events
within each band/horizon separately.  The day-block bootstrap resamples whole
observed market-end dates, preserving cross-sleeve co-movement and assigning
zero edge to sleeves without a target fill that date.  They are deliberately
reported side by side because sparse activity samples cannot establish which
sampling assumption is a reliable forward forecast.
"""
import argparse
import datetime as dt
import glob
import json
import os
import random
import statistics
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import base5_event_risk as ber
import base5_sleeve_risk as sr
import target_sleeve_prior as tsp


DEFAULT_WEIGHTS = (
    'data/research/end_horizon/'
    'q200_tail5_s150_lowfirst_2026-10-25/weights_q2.json'
)


def summarize_edges(samples, benchmark_c):
    ordered = sorted(float(value) for value in samples)
    if not ordered:
        raise ValueError('bootstrap produced no samples')
    return dict(
        median_c=statistics.median(ordered),
        mean_c=statistics.mean(ordered),
        p05_c=ber.quantile(ordered, 0.05),
        p95_c=ber.quantile(ordered, 0.95),
        prob_gt_benchmark=sum(x > benchmark_c for x in ordered) / len(ordered),
        prob_lt_4c=sum(x < 4.0 for x in ordered) / len(ordered),
        prob_lt_3_83c=sum(x < 3.83 for x in ordered) / len(ordered),
    )


def stratified_event_bootstrap(event_values, weights, sims=20000,
                               seed=20261025, benchmark_c=7.63):
    """Resample city-date events independently within each sleeve."""
    active = {name: float(weight) for name, weight in weights.items()
              if float(weight) > 0.0}
    if not active:
        raise ValueError('at least one sleeve weight must be positive')
    for name in active:
        if not event_values.get(name):
            raise ValueError(f'positive-weight sleeve {name!r} has no events')

    rng = random.Random(seed)
    denominator = sum(active.values())
    samples = []
    for _ in range(int(sims)):
        composite = 0.0
        for name, weight in active.items():
            events = event_values[name]
            shares = pnl = 0.0
            for _ in range(len(events)):
                event_shares, event_pnl = events[rng.randrange(len(events))]
                shares += float(event_shares)
                pnl += float(event_pnl)
            sleeve_edge = pnl / shares * 100.0 if shares else 0.0
            composite += weight * sleeve_edge
        samples.append(composite / denominator)
    return summarize_edges(samples, benchmark_c)


def day_block_bootstrap(daily_pnls, shares_per_day, days=30, sims=20000,
                        seed=20261025, benchmark_c=7.63):
    """Resample observed dates jointly across sleeves, preserving co-movement."""
    if not daily_pnls:
        raise ValueError('day-block bootstrap needs at least one observed date')
    if shares_per_day <= 0:
        raise ValueError('shares_per_day must be positive')
    paths = ber.day_block_bootstrap(
        daily_pnls, days, sims, capital=7500.0, seed=seed)
    samples = [path['profit'] / (shares_per_day * days) * 100.0
               for path in paths]
    return summarize_edges(samples, benchmark_c)


def analyze(rows, files, weights, days=30, sims=20000, seed=20261025,
            benchmark_c=7.63):
    event_values = {}
    point_edges = {}
    event_counts = {}
    for name, (lo, hi, hlo, hhi) in sr.sleeve_specs().items():
        selected = sr.select_sleeve(rows, lo, hi, hlo, hhi)
        events = tsp.event_rows(selected)
        event_values[name] = [(shares, pnl)
                              for shares, pnl, _count in events.values()]
        shares = sum(item[0] for item in event_values[name])
        pnl = sum(item[1] for item in event_values[name])
        event_counts[name] = len(event_values[name])
        point_edges[name] = pnl / shares * 100.0 if shares else 0.0

    _, shares_by_day, daily = sr.build(rows, weights)
    total_shares_per_day = sum(shares_by_day.values())
    point_composite = sum(float(weights[name]) * point_edges[name]
                          for name in weights) / sum(float(x)
                                                     for x in weights.values())
    return dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        inputs=dict(files=len(files), fills=len(rows), weights=dict(weights)),
        benchmark_c=benchmark_c,
        point_prior=dict(edge_c=point_composite, sleeves=point_edges),
        event_counts=event_counts,
        daily_block=dict(observed_dates=len(daily),
                         total_shares_per_day=total_shares_per_day),
        assumptions=dict(
            stratified_event=('resample city-date events independently within '
                              'each sleeve; omits cross-sleeve correlation and '
                              'assumes each sleeve has an event sample'),
            day_block=('resample whole observed market-end dates; missing '
                       'sleeve-day edge is zero; dates without any sampled '
                       'target activity are not represented'),
            caveat=('Both are stress sensitivities on sparse target activity, '
                    'not forecasts or proof of target outperformance.'),
        ),
        stratified_event_bootstrap=stratified_event_bootstrap(
            event_values, weights, sims, seed, benchmark_c),
        correlated_day_block_bootstrap=day_block_bootstrap(
            [item['pnl'] for item in daily], total_shares_per_day,
            days, sims, seed, benchmark_c),
    )


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', default=DEFAULT_WEIGHTS)
    ap.add_argument('--glob', action='append', dest='patterns', default=None)
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--sims', type=int, default=20000)
    ap.add_argument('--seed', type=int, default=20261025)
    ap.add_argument('--benchmark-c', type=float, default=7.63)
    ap.add_argument('--json')
    args = ap.parse_args(argv)

    weights = json.load(open(args.weights, encoding='utf-8'))['weights']
    patterns = args.patterns or list(tsp.DEFAULT_GLOBS)
    rows, files = tsp.load_fills(patterns)
    output = analyze(rows, files, weights, args.days, args.sims,
                     args.seed, args.benchmark_c)
    print(json.dumps(output, indent=1, sort_keys=True))
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(output, fh, indent=1, sort_keys=True)
            fh.write('\n')
        print('wrote', args.json)


if __name__ == '__main__':
    main()
