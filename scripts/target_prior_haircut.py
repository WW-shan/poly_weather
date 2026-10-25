#!/usr/bin/env python3
"""Apply target long-horizon sleeve priors to local replay fills.

This is a sensitivity check, not a replay: local clean single-leg NO shares are
weighted by the target's strict settled 0/1 band edge.  Fills on conditions
that ever received a YES fill are excluded so pair/merge economics cannot be
double-counted.  Unresolved conditions remain unresolved and are never marked.
"""
import argparse
import glob
import json
import os


BANDS = (
    ('low_0.80-0.85_24-48h', 0.80, 0.85),
    ('q_0.85-0.88_3-12h', 0.85, 0.88),
    ('q_0.88-0.90_3-12h', 0.88, 0.90),
    ('q_0.90-0.92_3-12h', 0.90, 0.92),
    ('q_0.92-0.95_3-12h', 0.92, 0.95),
)


def band_for_price(price):
    for name, lo, hi in BANDS:
        if lo <= price < hi:
            return name
    return None


def summarize(replays, priors):
    totals = dict(shares=0.0, local_pnl_usd=0.0, haircut_pnl_usd=0.0,
                  unresolved_cost_usd=0.0)
    bands = {}
    for replay in replays:
        fills = replay.get('fills') or []
        settled = replay.get('settled') or {}
        yes_conds = {f.get('cond') for f in fills if f.get('leg') == 'yes'}
        for fill in fills:
            if fill.get('leg') != 'no' or fill.get('cond') in yes_conds:
                continue
            cond = fill.get('cond')
            try:
                price = float(fill.get('price') or 0.0)
                size = float(fill.get('size') or 0.0)
            except (TypeError, ValueError):
                continue
            if size <= 0:
                continue
            result = settled.get(cond)
            if result is None or 'no' not in result:
                totals['unresolved_cost_usd'] += size * price
                continue
            band = band_for_price(price)
            if band not in priors:
                continue
            prior_edge = float(priors[band]['edge_c']) / 100.0
            local_pnl = size * ((1.0 if result['no'] else 0.0) - price)
            haircut_pnl = size * prior_edge
            row = bands.setdefault(band, dict(fills=0, shares=0.0,
                                              local_pnl_usd=0.0,
                                              haircut_pnl_usd=0.0,
                                              prior_edge_c=prior_edge * 100.0))
            row['fills'] += 1
            row['shares'] += size
            row['local_pnl_usd'] += local_pnl
            row['haircut_pnl_usd'] += haircut_pnl
            totals['shares'] += size
            totals['local_pnl_usd'] += local_pnl
            totals['haircut_pnl_usd'] += haircut_pnl

    for row in bands.values():
        row['local_edge_c'] = (row['local_pnl_usd'] / row['shares'] * 100.0
                               if row['shares'] else 0.0)
    totals['local_edge_c'] = (totals['local_pnl_usd'] / totals['shares'] * 100.0
                              if totals['shares'] else 0.0)
    totals['haircut_edge_c'] = (totals['haircut_pnl_usd'] / totals['shares'] * 100.0
                                if totals['shares'] else 0.0)
    totals['bands'] = bands
    return totals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prior', required=True)
    ap.add_argument('--replay', action='append', required=True,
                    help='replay JSON path or glob; repeat as needed')
    ap.add_argument('--json')
    args = ap.parse_args()

    prior_payload = json.load(open(args.prior, encoding='utf-8'))
    priors = prior_payload.get('sleeves') or prior_payload
    paths = sorted({p for pattern in args.replay for p in glob.glob(pattern)})
    replays = [json.load(open(path, encoding='utf-8')) for path in paths]
    out = summarize(replays, priors)
    out.update(prior=args.prior, replays=paths)
    print(f"replays={len(paths)} shares={out['shares']:,.1f} "
          f"local={out['local_edge_c']:+.3f}c "
          f"haircut={out['haircut_edge_c']:+.3f}c")
    for name, row in out['bands'].items():
        print(f"  {name:28s} fills={row['fills']:4d} "
              f"shares={row['shares']:9.1f} local={row['local_edge_c']:+6.2f}c "
              f"prior={row['prior_edge_c']:+6.2f}c")
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, indent=1, sort_keys=True)
            fh.write('\n')
        print('wrote', args.json)


if __name__ == '__main__':
    main()
