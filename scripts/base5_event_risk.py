#!/usr/bin/env python3
"""Bootstrap 30-day realized event P&L and drawdown for base5.

This is a risk diagnostic, not a cash-feasible equity simulation.  It uses the
realized city-date event P&L from the fixed eight-window true-shared replay,
resamples events/days, and reports path drawdowns.  Unrealized marks and
intraday open-position drawdown are not included, so the result is a lower
bound on the full mark-to-market risk.

Run:
  python3 scripts/base5_event_risk.py \
    --glob 'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/q3tier_base5_2026-10-25/q1/*.json' \
    --json data/research/end_horizon/base5_30d_event_risk_2026-10-25.json

The old default glob pointed at pre-clean-tape replay output.  It is now
quarantined, so callers must pass an explicit glob.  The quarantine path above
is for historical reproduction only; its numbers are not current B evidence.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import random
import statistics


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(
        microsecond=0).isoformat().replace('+00:00', 'Z')


def load_events(paths):
    by_event = collections.defaultdict(float)
    day_counts = []
    day_pnls = []
    unresolved = 0.0
    for path in paths:
        payload = json.load(open(path))
        summary = payload.get('summary') or {}
        events = summary.get('event_pnl') or {}
        day_counts.append(len(events))
        day_pnls.append(float(summary.get('total') or 0.0))
        unresolved += float(summary.get('unresolved_cost') or 0.0)
        for event, pnl in events.items():
            by_event[event] += float(pnl)
    return list(by_event.values()), day_counts, day_pnls, unresolved


def quantile(values, q):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    idx = max(0, min(len(ordered) - 1,
                     int(q * (len(ordered) - 1))))
    return ordered[idx]


def path_stats(day_pnls, capital, maxdd_cap=0.25):
    cumulative = 0.0
    peak = 0.0
    maxdd = 0.0
    for pnl in day_pnls:
        cumulative += pnl
        peak = max(peak, cumulative)
        maxdd = min(maxdd, cumulative - peak)
    return dict(profit=cumulative, max_drawdown=maxdd,
                drawdown_frac_of_capital=(-maxdd / capital
                                          if capital else 0.0),
                drawdown_breaches_cap=maxdd < -float(maxdd_cap) * capital)


def event_bootstrap(event_pnls, day_counts, days, sims, capital,
                    unresolved_cost=0.0, maxdd_cap=0.25, seed=20261025):
    rng = random.Random(seed)
    paths = []
    for _ in range(sims):
        daily = []
        for _ in range(days):
            n = day_counts[rng.randrange(len(day_counts))]
            daily.append(sum(event_pnls[rng.randrange(len(event_pnls))]
                             for _ in range(n)))
        daily[0] -= unresolved_cost
        paths.append(path_stats(daily, capital, maxdd_cap))
    return paths


def day_block_bootstrap(day_pnls, days, sims, capital,
                        unresolved_cost=0.0, maxdd_cap=0.25, seed=20261025):
    rng = random.Random(seed)
    paths = []
    for _ in range(sims):
        daily = [day_pnls[rng.randrange(len(day_pnls))]
                 for _ in range(days)]
        daily[0] -= unresolved_cost
        paths.append(path_stats(daily, capital, maxdd_cap))
    return paths


def summarize(paths):
    profits = [x['profit'] for x in paths]
    mdds = [x['max_drawdown'] for x in paths]
    return dict(
        profit_median=statistics.median(profits),
        profit_p05=quantile(profits, 0.05),
        profit_p01=quantile(profits, 0.01),
        profit_worst=min(profits),
        negative_frac=sum(x < 0 for x in profits) / len(profits),
        maxdd_median=statistics.median(mdds),
        maxdd_p05=quantile(mdds, 0.05),
        maxdd_p01=quantile(mdds, 0.01),
        maxdd_worst=min(mdds),
        maxdd_breach_frac=sum(x['drawdown_breaches_cap'] for x in paths)
        / len(paths),
    )


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None)
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--sims', type=int, default=20000)
    ap.add_argument('--capital', type=float, default=7500.0)
    ap.add_argument('--maxdd-cap', type=float, default=0.25)
    ap.add_argument('--seed', type=int, default=20261025)
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)
    globs = a.glob
    if not globs:
        raise SystemExit('--glob is required; the old pre-clean default was quarantined')
    paths = sorted({p for pattern in globs for p in glob.glob(pattern)})
    if not paths:
        raise SystemExit('no replay files matched')
    event_pnls, day_counts, day_pnls, unresolved = load_events(paths)
    if not event_pnls:
        raise SystemExit('no event P&L in replay files')
    l1 = event_bootstrap(event_pnls, day_counts, a.days, a.sims, a.capital,
                         unresolved, a.maxdd_cap, a.seed)
    l2 = day_block_bootstrap(day_pnls, a.days, a.sims, a.capital,
                             unresolved, a.maxdd_cap, a.seed + 1)
    out = dict(
        generated_utc=utc_now(),
        method='realized city-date event P&L from fixed eight-window replay; '
               'event bootstrap and day-block bootstrap; unresolved cost subtracted '
               'on day one; no mark-to-market or intraday open-position path',
        inputs=paths, days=a.days, sims=a.sims, capital=a.capital,
        maxdd_cap=a.maxdd_cap,
        observations=dict(windows=len(paths), events=len(event_pnls),
                          event_pnl_mean=statistics.mean(event_pnls),
                          event_pnl_median=statistics.median(event_pnls),
                          event_pnl_p05=quantile(event_pnls, 0.05),
                          event_pnl_p01=quantile(event_pnls, 0.01),
                          event_pnl_worst=min(event_pnls),
                          event_pnl_best=max(event_pnls),
                          day_counts=day_counts,
                          day_pnl=day_pnls,
                          unresolved_cost=unresolved),
        event_bootstrap=summarize(l1),
        day_block_bootstrap=summarize(l2),
        caveat='This is a lower bound on full equity risk. It cannot authorize '
               'real money and does not replace the 120h/30d forward gate.',
    )
    print(json.dumps(out, indent=1))
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(out, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
