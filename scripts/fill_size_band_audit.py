#!/usr/bin/env python3
"""Settlement audit of clean NO fills by price band and fill size.

This is deliberately diagnostic-only.  A fill is included only when its
condition settled strictly as NO, and any condition that received a YES fill in
the same replay is excluded so pair/merge economics are not double-counted.

Run:
  python3 scripts/fill_size_band_audit.py \
    --glob 'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/q3tier_base5_2026-10-25/q1/*.json' \
    --json data/research/end_horizon/q3tier_base5_size_band_audit_2026-10-25.json

The old default glob pointed at pre-clean-tape replay output.  It is now
quarantined, so callers must pass an explicit glob.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import random
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import target_regime_analysis as tra


BANDS = ((0.80, 0.85, 'low_0.80-0.85'),
         (0.85, 0.88, 'q_0.85-0.88'),
         (0.88, 0.90, 'q_0.88-0.90'),
         (0.90, 0.92, 'q_0.90-0.92'),
         (0.92, 0.95, 'q_0.92-0.95'))
SIZE_ORDER = ('<5', '5-10', '10-20', '20-50', '50-100', '100+')


def size_bucket(shares):
    if shares < 5:
        return '<5'
    if shares < 10:
        return '5-10'
    if shares < 20:
        return '10-20'
    if shares < 50:
        return '20-50'
    if shares < 100:
        return '50-100'
    return '100+'


def band_for(price):
    for lo, hi, label in BANDS:
        if lo <= price < hi:
            return label
    return None


def settle_no_win(outcome):
    """Return strict 0/1 NO settlement, or None for a mark/inconsistent row."""
    if outcome is None:
        return None
    no, yes = outcome.get('no'), outcome.get('yes')
    if no is True and yes is False:
        return 1.0
    if no is False and yes is True:
        return 0.0
    return None


def blank_stats():
    return dict(fills=0, shares=0.0, cost=0.0, payout=0.0)


def add_stats(acc, row):
    acc['fills'] += 1
    acc['shares'] += row['size']
    acc['cost'] += row['size'] * row['price']
    acc['payout'] += row['size'] * row['win']


def finish_stats(acc):
    shares = acc['shares']
    pnl = acc['payout'] - acc['cost']
    return dict(fills=acc['fills'], shares=shares,
                win_rate=(acc['payout'] / shares if shares else 0.0),
                avg_price=(acc['cost'] / shares if shares else 0.0),
                edge_c=(100.0 * pnl / shares if shares else 0.0),
                pnl_usd=pnl)


def event_concentration(rows, bootstrap_n=20000, seed=20261025):
    by_event = collections.defaultdict(lambda: dict(shares=0.0, pnl=0.0,
                                                    fills=0))
    for row in rows:
        acc = by_event[row['event']]
        acc['fills'] += 1
        acc['shares'] += row['size']
        acc['pnl'] += (row['win'] - row['price']) * row['size']
    if not by_event:
        return dict(events=0, positive_events=0, negative_events=0)
    events = list(by_event.items())
    total_pnl = sum(v['pnl'] for _, v in events)
    total_shares = sum(v['shares'] for _, v in events)
    worst_event, worst = min(events, key=lambda item: item[1]['pnl'])
    ex_worst_shares = total_shares - worst['shares']
    ex_worst_pnl = total_pnl - worst['pnl']
    out = dict(events=len(events),
               positive_events=sum(v['pnl'] > 0 for _, v in events),
               negative_events=sum(v['pnl'] < 0 for _, v in events),
               worst_event=worst_event,
               worst_event_pnl_usd=worst['pnl'],
               ex_worst_event_edge_c=(100.0 * ex_worst_pnl / ex_worst_shares
                                      if ex_worst_shares else 0.0),
               ex_worst_event_pnl_usd=ex_worst_pnl)
    if bootstrap_n <= 0 or len(events) < 2:
        return out
    rng = random.Random(seed)
    vals = []
    for _ in range(bootstrap_n):
        shares = 0.0
        pnl = 0.0
        for _ in events:
            _, acc = events[rng.randrange(len(events))]
            shares += acc['shares']
            pnl += acc['pnl']
        vals.append(100.0 * pnl / shares)
    vals.sort()
    lo = vals[int(0.025 * (len(vals) - 1))]
    hi = vals[int(0.975 * (len(vals) - 1))]
    out['event_bootstrap_edge_ci95_c'] = [lo, hi]
    out['event_bootstrap_p_edge_positive'] = (
        sum(v > 0 for v in vals) / len(vals))
    return out


def summarize_rows(rows, bootstrap_n=20000):
    overall = blank_stats()
    bands = {label: blank_stats() for _, _, label in BANDS}
    sizes = {label: blank_stats() for label in SIZE_ORDER}
    cells = collections.defaultdict(blank_stats)
    rows_by_cell = collections.defaultdict(list)
    for row in rows:
        add_stats(overall, row)
        add_stats(bands[row['band']], row)
        add_stats(sizes[row['size_bucket']], row)
        key = (row['band'], row['size_bucket'])
        add_stats(cells[key], row)
        rows_by_cell[key].append(row)

    cell_out = {}
    for _, _, band in BANDS:
        for bucket in SIZE_ORDER:
            key = (band, bucket)
            if key not in cells:
                continue
            cell_out[f'{band}|{bucket}'] = dict(
                **finish_stats(cells[key]),
                concentration=event_concentration(rows_by_cell[key],
                                                  bootstrap_n=bootstrap_n))
    return dict(
        overall=finish_stats(overall),
        bands={label: finish_stats(acc) for label, acc in bands.items()},
        size_buckets={label: finish_stats(acc)
                      for label, acc in sizes.items()},
        cells=cell_out)


def load_event_map(closed_path, open_path):
    closed = tra.load_positions(closed_path, False)
    opened = tra.load_positions(open_path, True)
    out = {}
    for cid in set(closed) | set(opened):
        legs = opened.get(cid) or closed.get(cid)
        leg = legs.get('no') or legs.get('yes') or {}
        out[cid] = leg.get('event') or cid
    return out


def load_rows(globs, event_map):
    paths = sorted({path for pattern in globs for path in glob.glob(pattern)})
    rows = []
    excluded_fills = 0
    unresolved_fills = 0
    for path in paths:
        payload = json.load(open(path))
        fills = payload.get('fills') or []
        settled = payload.get('settled') or {}
        yes_conds = {x['cond'] for x in fills
                     if x.get('leg') == 'yes'}
        for fill in fills:
            if fill.get('leg') != 'no':
                continue
            cond = fill['cond']
            if cond in yes_conds:
                excluded_fills += 1
                continue
            # Strict 0/1 settlement: a mark or a one-sided NO flag is not enough.
            win = settle_no_win(settled.get(cond))
            if win is None:
                unresolved_fills += 1
                continue
            price = float(fill['price'])
            size = float(fill['size'])
            band = band_for(price)
            if band is None or size <= 0:
                continue
            rows.append(dict(cond=cond, event=event_map.get(cond, cond),
                             price=price, size=size, win=win,
                             band=band, size_bucket=size_bucket(size),
                             run=os.path.basename(path)))
    return rows, paths, excluded_fills, unresolved_fills


def print_report(payload):
    overall = payload['overall']
    print(f"fills={overall['fills']} shares={overall['shares']:,.1f} "
          f"edge={overall['edge_c']:+.2f}c pnl=${overall['pnl_usd']:+,.2f}")
    print(f"{'band':15} {'size':8} {'fills':>6} {'shares':>9} "
          f"{'win':>7} {'edge':>8} {'pnl':>9}")
    for key, row in payload['cells'].items():
        band, bucket = key.split('|')
        print(f"{band:15} {bucket:8} {row['fills']:6d} {row['shares']:9.1f} "
              f"{row['win_rate']:6.1%} {row['edge_c']:+7.2f}c "
              f"{row['pnl_usd']:+8.2f}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None,
                    help='replay JSON glob; repeat for multiple sets')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
    ap.add_argument('--bootstrap', type=int, default=20000)
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)
    globs = a.glob
    if not globs:
        raise SystemExit('--glob is required; the old pre-clean default was quarantined')
    event_map = load_event_map(a.closed, a.open)
    rows, paths, excluded, unresolved = load_rows(globs, event_map)
    if not rows:
        raise SystemExit('no strictly settled clean-NO fills')
    payload = summarize_rows(rows, bootstrap_n=a.bootstrap)
    payload.update(generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
                   inputs=paths,
                   method='strict 0/1 NO; exclude conditions with any YES fill; '
                          'event bootstrap clustered by city-date',
                   excluded_yes_fills=excluded,
                   unresolved_no_fills=unresolved)
    print_report(payload)
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
