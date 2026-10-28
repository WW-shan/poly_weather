#!/usr/bin/env python3
"""Check target closed NO bands on exact 0/1 settlement values.

The closed-position API reports `realizedPnl`, but a leg's realizedPnl can
include MERGE/CONVERSION cash and is not a clean settlement edge.  This script
therefore uses only clean single-leg NO conditions (no YES leg in the closed
book and no condition in the open book) and computes
`shares * (curPrice - avgPrice)` with curPrice exactly 0 or 1.

The "new-only" scope is the set of NO rows absent from the older closed
snapshot.  It is a delta of newly observed closed rows, not a lifetime total.
"""
import argparse
import collections
import json


BANDS = (
    ('0.80-0.90', 0.80, 0.90),
    ('0.90-0.92', 0.90, 0.92),
    ('0.92-0.95', 0.92, 0.95),
    ('0.90-0.95', 0.90, 0.95),
    ('0.95-1.00', 0.95, 1.01),
)


def load_closed(path):
    rows = {}
    with open(path) as fh:
        for line_no, line in enumerate(fh, 1):
            row = json.loads(line)
            side = (row.get('outcome') or '').lower()
            if side not in ('yes', 'no'):
                continue
            key = (row['conditionId'], side)
            if key in rows:
                raise SystemExit(f'{path}:{line_no}: duplicate {key}')
            rows[key] = row
    return rows


def load_open_conditions(path):
    out = collections.defaultdict(set)
    with open(path) as fh:
        for line in fh:
            row = json.loads(line)
            side = (row.get('outcome') or '').lower()
            if side in ('yes', 'no'):
                out[row['conditionId']].add(side)
    return out


def summarize(rows):
    rows = [r for r in rows if float(r.get('curPrice')) in (0.0, 1.0)]
    shares = sum(float(r.get('totalBought') or 0) for r in rows)
    pnl = sum(float(r.get('totalBought') or 0) *
              (float(r.get('curPrice')) - float(r.get('avgPrice') or 0))
              for r in rows)
    return dict(n=len(rows), shares=round(shares, 6),
                pnl=round(pnl, 6),
                edge_c=round(100.0 * pnl / shares, 6) if shares else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', default='data/target_closed.jsonl')
    ap.add_argument('--new', default='data/target_closed_2026-10-28.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
    ap.add_argument('--cutoff', default='2026-10-20')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    old = load_closed(args.old)
    new = load_closed(args.new)
    opened = load_open_conditions(args.open)

    by_cond = collections.defaultdict(dict)
    for (cid, side), row in new.items():
        by_cond[cid][side] = row

    clean = []
    for cid, legs in by_cond.items():
        if set(legs) != {'no'} or cid in opened:
            continue
        row = legs['no']
        if (row.get('endDate') or '')[:10] < args.cutoff:
            continue
        clean.append(row)

    new_only = [r for r in clean
                if (r['conditionId'], 'no') not in old]
    out = dict(
        source=dict(old=args.old, new=args.new, open=args.open,
                    cutoff=args.cutoff,
                    old_rows=len(old), new_rows=len(new),
                    new_only_no_rows=len(new_only)),
        method='clean single-leg NO; curPrice exactly 0/1; shares*(curPrice-avgPrice)',
        clean_snapshot=summarize(clean),
        new_only=summarize(new_only),
        clean_snapshot_by_band={}, new_only_by_band={},
    )
    for name, lo, hi in BANDS:
        out['clean_snapshot_by_band'][name] = summarize(
            [r for r in clean if lo <= float(r.get('avgPrice') or 0) < hi])
        out['new_only_by_band'][name] = summarize(
            [r for r in new_only if lo <= float(r.get('avgPrice') or 0) < hi])

    with open(args.out, 'w') as fh:
        json.dump(out, fh, indent=1)
        fh.write('\n')
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
