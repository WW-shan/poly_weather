#!/usr/bin/env python3
"""Measure exact target-address sleeves from recorded activity windows.

The target's long-run closed book gives a reliable price-band prior, but not
the time-to-close or intra-band split of its individual fills.  This tool joins
the recorded activity samples to strict 0/1 settlements and reports exact
band/horizon sleeves.  Events are clustered by city-date slug for bootstrap.

Run:
  python3 scripts/target_sleeve_prior.py \
    --json data/research/end_horizon/target_sleeve_prior_latest.json
"""
import argparse
import collections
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

import target_activity_econ as tae
import target_regime_analysis as tra


SLEEVES = (
    ('low_0.80-0.85_24-48h', 0.80, 0.85, 24.0, 48.0),
    ('low_0.80-0.85_12-24h', 0.80, 0.85, 12.0, 24.0),
    ('q_0.85-0.88_3-12h', 0.85, 0.88, 3.0, 12.0),
    ('q_0.88-0.90_3-12h', 0.88, 0.90, 3.0, 12.0),
    ('q_0.85-0.90_3-12h', 0.85, 0.90, 3.0, 12.0),
    ('q_0.90-0.92_3-12h', 0.90, 0.92, 3.0, 12.0),
    ('q_0.92-0.95_3-12h', 0.92, 0.95, 3.0, 12.0),
    ('q_0.85-0.90_0-12h', 0.85, 0.90, 0.0, 12.0),
    ('high_0.90-0.95_3-12h', 0.90, 0.95, 3.0, 12.0),
)
DEFAULT_GLOBS = (
    'data/activity_*.json',
    'data/activity_windows/*.jsonl',
    'data/activity_samples/*.jsonl',
)


def percentile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    pos = (len(ordered) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(ordered) - 1)
    frac = pos - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def load_fills(patterns):
    closed = tra.load_positions('data/target_closed.jsonl', False)
    opened = tra.load_positions('data/target_open.jsonl', True)
    meta = {x['cid']: x for x in tra.clean_single_leg_no(closed, opened)}
    outcomes = tae.load_outcomes('data/settled_cache.json',
                                 'data/target_closed.jsonl')
    paths = sorted({p for pattern in patterns for p in glob.glob(pattern)})
    rows, seen = [], set()
    for path in paths:
        for line in open(path):
            try:
                row = json.loads(line)
            except Exception:
                continue
            if (row.get('type') != 'TRADE' or row.get('side') != 'BUY' or
                    (row.get('outcome') or '').lower() != 'no'):
                continue
            cond = row.get('conditionId')
            rec = meta.get(cond)
            if not rec or not rec.get('end_date'):
                continue
            win = tra.settled_no_win(outcomes, cond)
            if win is None:
                continue
            key = (row.get('transactionHash'), row.get('timestamp'), cond,
                   row.get('asset'), row.get('size'), row.get('price'))
            if key in seen:
                continue
            seen.add(key)
            try:
                ts = int(row['timestamp'])
                end = dt.datetime.strptime(
                    rec['end_date'][:10] + 'T12:00:00Z',
                    '%Y-%m-%dT%H:%M:%SZ').replace(
                        tzinfo=dt.timezone.utc).timestamp()
                price = float(row.get('price') or 0)
                size = float(row.get('size') or 0)
            except (KeyError, TypeError, ValueError):
                continue
            lead = (end - ts) / 3600.0
            if not (0 < lead <= 120) or size <= 0:
                continue
            rows.append(dict(cond=cond, ts=ts, price=price, size=size,
                             win=win, lead=lead,
                             event=rec.get('event') or cond,
                             end_date=rec['end_date'][:10],
                             month=rec.get('end') or '?'))
    return rows, paths


def event_rows(rows):
    events = collections.defaultdict(lambda: [0.0, 0.0, 0])
    for row in rows:
        pnl = row['size'] * (row['win'] - row['price'])
        event = events[row['event']]
        event[0] += row['size']
        event[1] += pnl
        event[2] += 1
    return events


def bootstrap_events(events, sims, seed):
    values = [(shares, pnl) for shares, pnl, _ in events.values()]
    if not values:
        return None
    rng = random.Random(seed)
    edges = []
    for _ in range(sims):
        shares = pnl = 0.0
        for _ in range(len(values)):
            s, p = values[rng.randrange(len(values))]
            shares += s
            pnl += p
        edges.append(pnl / shares * 100.0 if shares else 0.0)
    return [percentile(edges, 0.025), percentile(edges, 0.975)]


def summarize(rows, files, sims, seed):
    events = event_rows(rows)
    shares = sum(x['size'] for x in rows)
    pnl = sum(x['size'] * (x['win'] - x['price']) for x in rows)
    ev_pnls = sorted((x[1] for x in events.values()), reverse=True)
    top1 = max(1, int(len(ev_pnls) * 0.01 + 0.999))
    top5 = max(1, int(len(ev_pnls) * 0.05 + 0.999))
    monthly = {}
    for month in sorted({x['month'] for x in rows}):
        month_rows = [x for x in rows if x['month'] == month]
        month_shares = sum(x['size'] for x in month_rows)
        month_pnl = sum(x['size'] * (x['win'] - x['price'])
                        for x in month_rows)
        month_events = event_rows(month_rows)
        monthly[month] = dict(
            fills=len(month_rows), shares=month_shares,
            events=len(month_events),
            edge_c=(month_pnl / month_shares * 100.0
                    if month_shares else 0.0),
            win_rate=(sum(x['size'] * x['win'] for x in month_rows) /
                      month_shares if month_shares else 0.0),
        )
    return dict(
        fills=len(rows), shares=shares,
        edge_c=(pnl / shares * 100.0 if shares else 0.0),
        win_rate=(sum(x['size'] * x['win'] for x in rows) / shares
                  if shares else 0.0),
        avg_price=(sum(x['size'] * x['price'] for x in rows) / shares
                   if shares else 0.0),
        events=len(events),
        positive_events=sum(x[1] > 0 for x in events.values()),
        negative_events=sum(x[1] < 0 for x in events.values()),
        worst_event=min((x[1] for x in events.values()), default=0.0),
        best_event=max((x[1] for x in events.values()), default=0.0),
        top1_pct=(sum(ev_pnls[:top1]) / pnl * 100.0 if pnl else 0.0),
        top5_pct=(sum(ev_pnls[:top5]) / pnl * 100.0 if pnl else 0.0),
        edge_ci95_c=bootstrap_events(events, sims, seed),
        fills_per_file=len(rows) / len(files) if files else 0.0,
        shares_per_file=shares / len(files) if files else 0.0,
        monthly=monthly,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', dest='patterns',
                    default=None, help='activity file glob; repeatable')
    ap.add_argument('--sims', type=int, default=20000)
    ap.add_argument('--seed', type=int, default=20261025)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    patterns = a.patterns or list(DEFAULT_GLOBS)
    rows, files = load_fills(patterns)
    print(f'files={len(files)} fills={len(rows)} '
          f'shares={sum(x["size"] for x in rows):,.0f}')
    payload = dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        sims=a.sims, seed=a.seed, files=len(files),
        sources=files, sleeves={},
    )
    for name, lo, hi, hlo, hhi in SLEEVES:
        selected = [x for x in rows
                    if lo <= x['price'] < hi and hlo < x['lead'] <= hhi]
        stats = summarize(selected, files, a.sims, a.seed)
        payload['sleeves'][name] = stats
        ci = stats['edge_ci95_c'] or [0.0, 0.0]
        print(f'{name:26s} fills={stats["fills"]:4d} '
              f'sh={stats["shares"]:8.1f} events={stats["events"]:3d} '
              f'edge={stats["edge_c"]:+6.2f}c '
              f'CI=[{ci[0]:+6.2f},{ci[1]:+6.2f}] '
              f'win={stats["win_rate"]:6.1%}')
    if a.json:
        json.dump(payload, open(a.json, 'w'), indent=1, sort_keys=True)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
