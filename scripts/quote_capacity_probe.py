#!/usr/bin/env python3
"""Measure gross print capacity crossing our NO 0.80-0.95 quotes by horizon.

This is a lightweight capacity probe, not a fill simulation.  It counts taker
prints that could cross a resting NO bid in the validated band:

  * direct: SELL NO at 0.80-0.95
  * complement mint: BUY YES at 0.05-0.20 (1 - NO price)

It also checks whether our recorded fill sizes ever reached the 200-share base
or 67-share premium quote cap.  If they did not, increasing quote size cannot
add much volume without changing fill selection.

Run:
  python3 scripts/quote_capacity_probe.py \
    --start 2026-10-14T12:00:00Z --end 2026-10-21T12:00:00Z \
    --json data/research/end_horizon/quote_capacity_7w_2026-10-24.json
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import sqlite3


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

BUCKETS = ('0-3', '3-6', '6-9', '9-12', '12-24', '24-48', '48-72')


def epoch(iso):
    return int(dt.datetime.strptime(iso, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())


def horizon_bucket(hours):
    if hours < 3:
        return '0-3'
    if hours < 6:
        return '3-6'
    if hours < 9:
        return '6-9'
    if hours < 12:
        return '9-12'
    if hours < 24:
        return '12-24'
    if hours < 48:
        return '24-48'
    if hours <= 72:
        return '48-72'
    return None


def crossing_channel(leg, side, price):
    """Return direct/comp when a print could cross our NO 0.80-0.95 bid."""
    if leg == 'no' and side == 'SELL' and 0.80 <= price < 0.95:
        return 'direct_no'
    if leg == 'yes' and side == 'BUY' and 0.05 <= price < 0.20:
        return 'comp_yes'
    return None


def load_event_ends(path):
    data = json.load(open(path))
    ends = {}
    for event in data['events'].values():
        end = epoch(event['endDate'])
        for market in event.get('markets') or []:
            ends[market['conditionId']] = end
    return ends


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--members',
                    default='data/research/end_horizon/weather_event_members_1014_1022.json')
    ap.add_argument('--asset-index', default='data/tape/asset_index.sqlite')
    ap.add_argument('--prints', default='data/tape/gt.jsonl')
    ap.add_argument('--start', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--fill-glob', default='data/research/end_horizon/fill_m3_size200_2026-10-*.json')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()

    t0, t1 = epoch(a.start), epoch(a.end)
    days = (t1 - t0) / 86400.0
    ends = load_event_ends(a.members)
    con = sqlite3.connect(a.asset_index)
    tokens = {token: (cond, leg) for token, cond, leg in con.execute(
        'select token, cond, leg from tokens')}

    agg = collections.defaultdict(lambda: dict(prints=0, shares=0.0,
                                                conditions=set(),
                                                direct_no=0,
                                                comp_yes=0))
    seen = set()
    for line in open(a.prints):
        try:
            row = json.loads(line)
        except Exception:
            continue
        ts = int(row.get('ts') or 0)
        cond = row.get('cond')
        end = ends.get(cond)
        if not (t0 <= ts < t1) or not end:
            continue
        bucket = horizon_bucket((end - ts) / 3600.0)
        if bucket is None:
            continue
        token = tokens.get(row.get('asset'))
        if not token:
            continue
        price = float(row.get('price') or 0)
        size = float(row.get('size') or 0)
        if size <= 0:
            continue
        channel = crossing_channel(token[1], row.get('side'), price)
        if not channel:
            continue
        key = (ts, cond, row.get('asset'), price, size, row.get('side'),
               row.get('wallet'))
        if key in seen:
            continue
        seen.add(key)
        rec = agg[bucket]
        rec['prints'] += 1
        rec['shares'] += size
        rec['conditions'].add(cond)
        rec[channel] += 1

    bands = {}
    for bucket in BUCKETS:
        rec = agg.get(bucket)
        if not rec:
            continue
        bands[bucket] = dict(
            prints=rec['prints'], shares=rec['shares'],
            conditions=len(rec['conditions']),
            direct_no=rec['direct_no'], comp_yes=rec['comp_yes'],
            shares_per_day=rec['shares'] / days)

    fills = collections.Counter()
    for path in sorted(glob.glob(a.fill_glob)):
        window = json.load(open(path))
        for fill in window.get('fills') or []:
            if fill.get('leg') != 'no':
                continue
            end = ends.get(fill.get('cond'))
            if not end:
                continue
            ts = int(fill.get('ts') or 0)
            bucket = horizon_bucket((end - ts) / 3600.0)
            if bucket != '9-12':
                continue
            price = float(fill.get('price') or 0)
            size = float(fill.get('size') or 0)
            cap = 67.0 if price >= 0.90 else 200.0
            fills['n'] += 1
            fills['shares'] += size
            fills['at_cap'] += abs(size - cap) < 1e-6
            fills[f'at_cap_{int(cap)}'] += abs(size - cap) < 1e-6

    payload = dict(start=a.start, end=a.end, days=days, bands=bands,
                   fill_cap_check_9_12=dict(fills))
    print(f'print capacity {a.start} .. {a.end} ({days:.1f}d)')
    print(f'{"band":>7} {"prints":>8} {"shares":>10} {"sh/day":>9} '
          f'{"conds":>6} {"direct":>7} {"comp":>7}')
    for bucket, rec in bands.items():
        print(f'{bucket:>7} {rec["prints"]:8d} {rec["shares"]:10,.0f} '
              f'{rec["shares_per_day"]:9,.0f} {rec["conditions"]:6d} '
              f'{rec["direct_no"]:7d} {rec["comp_yes"]:7d}')
    if fills:
        print(f'9-12h NO fills: n={fills["n"]:,} shares={fills["shares"]:,.0f} '
              f'at_cap={fills["at_cap"]:,} '
              f'(base200={fills["at_cap_200"]}, premium67={fills["at_cap_67"]})')
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
