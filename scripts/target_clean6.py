#!/usr/bin/env python3
"""Reproduce the target's highest-temperature clean-six activity benchmark.

The activity files are named by their END date.  For example,
``2026-10-16_24h.jsonl`` covers ``2026-10-15T12:00Z..2026-10-16T12:00Z`` and
therefore belongs to replay window b15.  This script applies the same
half-open bounds and highest-temperature filter used by ``target_first_leg``,
then writes a standalone evidence file for the clean-six comparison.
"""
import argparse
import datetime as dt
import json
import os
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import target_first_leg as tfl


WINDOWS = (
    ('b15', '2026-10-15T12:00:00Z', '2026-10-16T12:00:00Z',
     '2026-10-16_24h.jsonl'),
    ('b16', '2026-10-16T12:00:00Z', '2026-10-17T12:00:00Z',
     '2026-10-17_24h.jsonl'),
    ('b18', '2026-10-18T12:00:00Z', '2026-10-19T12:00:00Z',
     '2026-10-19_24h.jsonl'),
    ('b19', '2026-10-19T12:00:00Z', '2026-10-20T12:00:00Z',
     '2026-10-20_24h.jsonl'),
    ('b20', '2026-10-20T12:00:00Z', '2026-10-21T12:00:00Z',
     '2026-10-21_24h.jsonl'),
    ('b21', '2026-10-21T12:00:00Z', '2026-10-22T12:00:00Z',
     '2026-10-22_24h.jsonl'),
)

WINDOWS_EXTRA = (
    ('b14', '2026-10-14T12:00:00Z', '2026-10-15T12:00:00Z',
     '2026-10-15_24h.jsonl'),
    ('b17', '2026-10-17T12:00:00Z', '2026-10-18T12:00:00Z',
     '2026-10-18_24h.jsonl'),
)


def epoch(iso):
    return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp()


def summarize_window(name, start, end, path, outcomes):
    by_cond = tfl.load_window(path, start=epoch(start), end=epoch(end))
    rows = []
    unresolved = 0
    for cond, rec in by_cond.items():
        winner = outcomes.get(str(cond).lower())
        if winner is None:
            unresolved += 1
            continue
        row = tfl.condition_record(name, cond, rec, winner)
        if row:
            rows.append(row)
    summary = tfl.summarize(rows)
    merged_shares = sum(float(row['merged']) for row in rows)
    return dict(
        window=name,
        start=start,
        end=end,
        activity_file=os.path.relpath(path, ROOT),
        conditions=summary['n'],
        shares=summary['shares'],
        total=summary['total'],
        edge_c=summary['edge_c'],
        pair_lock=summary['pair_lock'],
        residual=summary['residual'],
        merged_shares=merged_shares,
        merged_conditions=sum(1 for row in rows if row['merged'] > 0),
        merge_share_ratio=(merged_shares / summary['shares']
                           if summary['shares'] else 0.0),
        unresolved=unresolved,
    )


def aggregate(rows):
    shares = sum(float(r['shares']) for r in rows)
    total = sum(float(r['total']) for r in rows)
    merged_shares = sum(float(r.get('merged_shares', 0.0)) for r in rows)
    return dict(
        windows=len(rows),
        conditions=sum(int(r['conditions']) for r in rows),
        shares=shares,
        total=total,
        pair_lock=sum(float(r.get('pair_lock', 0.0)) for r in rows),
        residual=sum(float(r.get('residual', 0.0)) for r in rows),
        merged_shares=merged_shares,
        merge_share_ratio=(merged_shares / shares if shares else 0.0),
        edge_c=(total / shares * 100.0 if shares else 0.0),
        positive_windows=sum(float(r['total']) > 0 for r in rows),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity-dir', default='data/activity_windows')
    ap.add_argument(
        '--settled',
        default='data/research/_frozen/resolution_20261026T2042Z/settled_cache.json')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--scope', choices=('six', 'eight'), default='six',
                    help='six = clean-six primary; eight = all b14..b21')
    ap.add_argument(
        '--json',
        default=None)
    a = ap.parse_args()

    outcomes = tfl.load_outcomes(a.settled, a.closed)
    window_defs = (WINDOWS if a.scope == 'six'
                   else sorted(WINDOWS_EXTRA + WINDOWS, key=lambda x: x[1]))
    rows = []
    for name, start, end, filename in window_defs:
        path = os.path.join(a.activity_dir, filename)
        if not os.path.exists(path):
            raise SystemExit(f'missing activity window: {path}')
        row = summarize_window(name, start, end, path, outcomes)
        rows.append(row)
        print(f"{name} conditions={row['conditions']:5d} "
              f"shares={row['shares']:10,.2f} total=${row['total']:+9,.2f} "
              f"edge={row['edge_c']:+.3f}c merge={row['merge_share_ratio']:.2%} "
              f"unresolved={row['unresolved']}")

    totals = aggregate(rows)
    if a.scope == 'six':
        sensitivity = {
            'five_windows_ex_b18': aggregate(
                [r for r in rows if r['window'] != 'b18']),
            'four_windows_ex_b18_b20': aggregate(
                [r for r in rows if r['window'] not in ('b18', 'b20')]),
        }
    else:
        sensitivity = {
            'clean_six': aggregate(
                [r for r in rows if r['window'] not in ('b14', 'b17')]),
            'primary_five': aggregate(
                [r for r in rows if r['window'] in
                 ('b15', 'b16', 'b19', 'b20', 'b21')]),
        }
    scope = ('target highest-temperature clean-six half-open activity windows'
             if a.scope == 'six'
             else 'target highest-temperature eight-window half-open activity windows')
    payload = dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        scope=scope,
        settlement=dict(
            settled=a.settled,
            closed=a.closed,
            convention='activity file named by END date; [start,end) filtering',
        ),
        windows=rows,
        totals=totals,
        sensitivity=sensitivity,
        caveats=[
            'Activity-window estimate, not a full target-wallet equity curve.',
            'CONVERSION is value-neutral by contract identity but can change residual inventory.',
            'MERGE is capped at min(same-window YES shares, same-window NO shares).',
            'The 10-17T12:00Z boundary row belongs to b17 and is excluded from b16.',
        ],
    )
    print(f"TOTAL conditions={totals['conditions']} shares={totals['shares']:,.2f} "
          f"total=${totals['total']:+,.2f} edge={totals['edge_c']:+.3f}c "
          f"merge={totals['merge_share_ratio']:.2%} "
          f"positive={totals['positive_windows']}/{totals['windows']}")
    out = a.json
    if not out:
        out = ('data/research/end_horizon/clean6_final_2026-10-27/target_clean6.json'
               if a.scope == 'six'
               else 'data/research/end_horizon/clean6_final_2026-10-27/target_8w.json')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, indent=1)
        fh.write('\n')
    print('wrote', out)


if __name__ == '__main__':
    main()
