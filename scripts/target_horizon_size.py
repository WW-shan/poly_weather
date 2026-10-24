#!/usr/bin/env python3
"""Summarize target clean-NO fills by time-to-close and clip size.

The target's 24-48h edge is only actionable if our own quote size can
participate in the same clip distribution.  This tool measures the target's
settled clean-NO fills without using marks or near-0/1 prices:

  * horizon x band x size bucket
  * win rate, average entry, and realized edge
  * clip percentiles and approximate fills/shares per activity file

Each activity file is a 24h window or a short sample, so "per file" is a
sampling rate, not a complete daily capacity estimate.

Run:
  python3 scripts/target_horizon_size.py \
    --json data/research/end_horizon/target_horizon_size_2026-10-24.json
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import target_activity_econ as tae
import target_regime_analysis as tra


BANDS = ((0.80, 0.95, '0.80-0.95'),
         (0.80, 0.90, '0.80-0.90'),
         (0.90, 0.95, '0.90-0.95'))
HORIZONS = ((12, 24, '12-24h'),
            (24, 48, '24-48h'),
            (48, 73, '48h+'))


def load_rows(globs, closed_path='data/target_closed.jsonl',
              open_path='data/target_open.jsonl',
              settled_path='data/settled_cache.json'):
    closed = tra.load_positions(closed_path, False)
    opened = tra.load_positions(open_path, True)
    meta = {x['cid']: x for x in tra.clean_single_leg_no(closed, opened)}
    outcomes = tae.load_outcomes(settled_path, closed_path)
    paths = sorted({path for pattern in globs for path in glob.glob(pattern)})
    rows, seen = [], set()
    for path in paths:
        window = os.path.basename(path)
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
                    rec['end_date'] + 'T12:00:00Z',
                    '%Y-%m-%dT%H:%M:%SZ').replace(
                        tzinfo=dt.timezone.utc).timestamp()
                price = float(row.get('price') or 0)
                size = float(row.get('size') or 0)
            except (KeyError, TypeError, ValueError):
                continue
            lead = (end - ts) / 3600.0
            if not (0 < lead <= 120) or not (0.70 <= price < 1.0):
                continue
            rows.append(dict(cond=cond, ts=ts, price=price, size=size,
                             win=win, lead=lead, window=window))
    return rows, paths


def size_percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(pct * len(ordered)))
    return ordered[idx]


def stats(rows, files):
    shares = sum(x['size'] for x in rows)
    cost = sum(x['size'] * x['price'] for x in rows)
    payout = sum(x['size'] * x['win'] for x in rows)
    sizes = [x['size'] for x in rows]
    return dict(
        fills=len(rows), shares=shares,
        edge_c=((payout - cost) / shares * 100.0 if shares else 0.0),
        win_rate=(payout / shares if shares else 0.0),
        avg_price=(cost / shares if shares else 0.0),
        p50=size_percentile(sizes, 0.50),
        p90=size_percentile(sizes, 0.90),
        p99=size_percentile(sizes, 0.99),
        max_size=(max(sizes) if sizes else 0.0),
        fills_per_file=(len(rows) / files if files else 0.0),
        shares_per_file=(shares / files if files else 0.0))


def summarize(rows, files):
    out = dict(files=len(files), total_fills=len(rows),
               total_shares=sum(x['size'] for x in rows),
               horizons={})
    for lo, hi, hlabel in HORIZONS:
        horizon = dict(bands={}, size_percentiles={})
        for blo, bhi, blabel in BANDS:
            rs = [x for x in rows
                  if lo <= x['lead'] < hi and blo <= x['price'] < bhi]
            horizon['bands'][blabel] = stats(rs, len(files))
        band_rows = [x for x in rows
                     if lo <= x['lead'] < hi and 0.80 <= x['price'] < 0.95]
        sizes = [x['size'] for x in band_rows]
        horizon['size_percentiles'] = dict(
            p50=size_percentile(sizes, 0.50),
            p90=size_percentile(sizes, 0.90),
            p99=size_percentile(sizes, 0.99),
            max_size=(max(sizes) if sizes else 0.0))
        horizon['size_buckets'] = {}
        for bucket in ('<5', '5-10', '10-20', '20-50', '50+'):
            rs = [x for x in band_rows if tra.size_bucket(x['size']) == bucket]
            if rs:
                horizon['size_buckets'][bucket] = stats(rs, len(files))
        out['horizons'][hlabel] = horizon
    return out


def print_summary(payload):
    print(f"files={payload['files']} fills={payload['total_fills']:,} "
          f"shares={payload['total_shares']:,.0f}")
    for hlabel, horizon in payload['horizons'].items():
        print(f'\n== {hlabel} ==')
        for blabel, row in horizon['bands'].items():
            print(f"  {blabel:9} n={row['fills']:5d} sh={row['shares']:8.1f} "
                  f"win={row['win_rate']:6.1%} avg={row['avg_price']:.4f} "
                  f"edge={row['edge_c']:+7.2f}c "
                  f"per_file={row['fills_per_file']:5.2f}f/"
                  f"{row['shares_per_file']:6.1f}sh")
        p = horizon['size_percentiles']
        print(f"  clip p50={p['p50']} p90={p['p90']} p99={p['p99']} "
              f"max={p['max_size']}")
        for bucket, row in horizon['size_buckets'].items():
            print(f"    {bucket:6} n={row['fills']:5d} sh={row['shares']:8.1f} "
                  f"win={row['win_rate']:6.1%} edge={row['edge_c']:+7.2f}c")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None,
                    help='activity JSONL glob; repeat for multiple sets')
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)
    globs = a.glob or ['data/activity_samples/*.jsonl',
                       'data/activity_windows/*.jsonl']
    rows, paths = load_rows(globs)
    payload = summarize(rows, paths)
    print_summary(payload)
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
