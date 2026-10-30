#!/usr/bin/env python3
"""Attribute target BUY fills against point-in-time weather probabilities.

This is a descriptive audit, not a trading simulator.  It joins each target
activity BUY row to the latest ``pyes_ledger`` snapshot available at decision
time and to the final 0/1 outcome.  Reported P&L is the counterfactual from
holding that individual fill to resolution; merge/conversion cash is not
included.

The useful question is whether the target's fills are systematically below
our model's fair value, or whether its apparent edge comes from condition
selection, queue position, and inventory turnover that this join cannot see.
"""
import argparse
import bisect
import collections
import glob
import json
import os


PRICE_BANDS = (
    (0.00, 0.10, '0.00-0.10'),
    (0.10, 0.30, '0.10-0.30'),
    (0.30, 0.50, '0.30-0.50'),
    (0.50, 0.70, '0.50-0.70'),
    (0.70, 0.80, '0.70-0.80'),
    (0.80, 0.90, '0.80-0.90'),
    (0.90, 0.95, '0.90-0.95'),
    (0.95, 1.01, '0.95-1.00'),
)
MODEL_EDGE_BANDS = (
    (-1.00, -0.10, '<=-10c'),
    (-0.10, -0.05, '-10..-5c'),
    (-0.05, 0.00, '-5..0c'),
    (0.00, 0.05, '0..5c'),
    (0.05, 0.10, '5..10c'),
    (0.10, 1.00, '>10c'),
)


def load_target_fills(patterns):
    """Load unique target BUY fills from one or more JSONL globs."""
    paths = []
    for pattern in patterns:
        paths.extend(sorted(glob.glob(pattern)))
    if not paths:
        raise FileNotFoundError(f'no target activity files matched: {patterns}')
    rows = []
    seen = set()
    for path in paths:
        with open(path) as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if row.get('type') != 'TRADE' or row.get('side') != 'BUY':
                    continue
                side = str(row.get('outcome') or '').lower()
                if side not in ('yes', 'no'):
                    continue
                cond = row.get('conditionId')
                if not cond:
                    continue
                key = (
                    row.get('transactionHash'), row.get('asset'),
                    row.get('timestamp'), row.get('size'),
                    row.get('price'), side,
                )
                if key in seen:
                    continue
                seen.add(key)
                try:
                    size = float(row.get('size') or 0)
                    price = float(row.get('price') or 0)
                    ts = int(row.get('timestamp') or 0)
                except (TypeError, ValueError):
                    continue
                if size <= 0 or not 0 <= price <= 1 or ts <= 0:
                    continue
                rows.append(dict(
                    cond=str(cond), side=side, ts=ts, size=size,
                    price=price, event=row.get('eventSlug'),
                    asset=row.get('asset'),
                ))
    rows.sort(key=lambda row: (row['ts'], row['cond'], row['side']))
    return rows


def load_ledger(path, conditions):
    """Stream a pyes ledger and retain snapshots for requested conditions."""
    wanted = set(conditions)
    ledger = collections.defaultdict(list)
    with open(path) as fh:
        for line in fh:
            if '"cond"' not in line:
                continue
            try:
                row = json.loads(line)
            except (TypeError, ValueError):
                continue
            cond = row.get('cond')
            if cond not in wanted:
                continue
            try:
                ledger[cond].append((float(row['ts']), float(row['p'])))
            except (KeyError, TypeError, ValueError):
                continue
    for cond in ledger:
        ledger[cond].sort()
    return dict(ledger)


def load_outcomes(path):
    """Load settled-cache rows and retain only exact YES/NO resolutions."""
    with open(path) as fh:
        raw = json.load(fh)
    out = {}
    for cond, row in raw.items():
        if not isinstance(row, dict):
            continue
        yes = row.get('yes')
        no = row.get('no')
        if not isinstance(yes, bool) or not isinstance(no, bool):
            continue
        if yes == no:
            continue
        out[str(cond)] = {'yes': yes, 'no': no}
    return out


def point_in_time(ledger, cond, ts, max_age):
    """Return the latest probability at or before ``ts`` within max_age."""
    snapshots = ledger.get(cond)
    if not snapshots:
        return None
    i = bisect.bisect_right(snapshots, (float(ts) + 1e-9, 2.0)) - 1
    if i < 0:
        return None
    snap_ts, p_yes = snapshots[i]
    if ts - snap_ts > max_age:
        return None
    return p_yes


def model_edge(side, price, p_yes):
    if side == 'yes':
        return p_yes - price
    if side == 'no':
        return (1.0 - p_yes) - price
    raise ValueError('side must be yes or no')


def match_fill(fill, ledger, outcomes, max_age=3600.0):
    """Join one fill to model and outcome; return None if either is missing."""
    p_yes = point_in_time(ledger, fill['cond'], fill['ts'], max_age)
    outcome = outcomes.get(fill['cond'])
    if p_yes is None or outcome is None:
        return None
    side = fill['side']
    won = bool(outcome[side])
    edge = model_edge(side, fill['price'], p_yes)
    row = dict(fill)
    row.update(
        p_yes=p_yes,
        won=won,
        model_edge=edge,
        pnl=fill['size'] * ((1.0 - fill['price']) if won else -fill['price']),
        model_pnl=fill['size'] * edge,
    )
    return row


def summarize(rows):
    shares = sum(row['size'] for row in rows)
    wins = sum(row['size'] for row in rows if row['won'])
    actual = sum(row['pnl'] for row in rows)
    model = sum(row['model_pnl'] for row in rows)
    return dict(
        fills=len(rows), shares=shares, won_shares=wins,
        actual=actual, actual_c=(actual / shares * 100.0 if shares else None),
        model=model, model_c=(model / shares * 100.0 if shares else None),
        win_rate=(wins / shares if shares else None),
    )


def band_name(value, bands):
    for lo, hi, name in bands:
        if lo <= value < hi:
            return name
    return None


def grouped_summary(rows, key, bands):
    groups = collections.defaultdict(list)
    for row in rows:
        value = row[key] if key in ('side', 'cond', 'event') else row[key]
        name = value if key in ('side', 'cond', 'event') else band_name(value, bands)
        if name is not None:
            groups[str(name)].append(row)
    return {name: summarize(group) for name, group in groups.items()}


def build_summary(rows):
    return dict(
        total=summarize(rows),
        by_side=grouped_summary(rows, 'side', ()),
        by_price=grouped_summary(rows, 'price', PRICE_BANDS),
        by_model_edge=grouped_summary(rows, 'model_edge', MODEL_EDGE_BANDS),
    )


def fmt_money(value):
    return 'n/a' if value is None else f'{value:+.2f}'


def fmt_cents(value):
    return 'n/a' if value is None else f'{value:+.2f}c'


def print_group(title, groups):
    print(f'\n== {title} ==')
    print(f'{"bucket":12}{"fills":>8}{"shares":>11}{"actual$":>11}'
          f'{"actual":>10}{"model$":>11}{"model":>10}{"win":>9}')
    for name in sorted(groups):
        row = groups[name]
        win = 'n/a' if row['win_rate'] is None else f'{row["win_rate"]:.1%}'
        print(f'{name:12}{row["fills"]:8d}{row["shares"]:11,.1f}'
              f'{fmt_money(row["actual"]):>11}{fmt_cents(row["actual_c"]):>10}'
              f'{fmt_money(row["model"]):>11}{fmt_cents(row["model_c"]):>10}'
              f'{win:>9}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', dest='globs',
                    help='target activity JSONL glob; repeat for multiple sets')
    ap.add_argument('--ledger', default='data/weather/pyes_ledger.jsonl')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--max-age', type=float, default=3600.0)
    ap.add_argument('--json', default=None)
    args = ap.parse_args()

    patterns = args.globs or ['data/activity_windows/*_24h.jsonl']
    fills = load_target_fills(patterns)
    outcomes = load_outcomes(args.settled)
    conds = {row['cond'] for row in fills if row['cond'] in outcomes}
    ledger = load_ledger(args.ledger, conds)
    rows = []
    for fill in fills:
        matched = match_fill(fill, ledger, outcomes, max_age=args.max_age)
        if matched is not None:
            rows.append(matched)
    summary = build_summary(rows)
    summary.update(
        source_globs=patterns, ledger=args.ledger, settled=args.settled,
        max_age=args.max_age, loaded_fills=len(fills),
    )

    total = summary['total']
    print(f'loaded BUY fills {len(fills):,}  matched settled {total["fills"]:,}  '
          f'shares {total["shares"]:,.1f}')
    print(f'hold-to-resolution actual {fmt_money(total["actual"])} '
          f'({fmt_cents(total["actual_c"])})  model {fmt_money(total["model"])} '
          f'({fmt_cents(total["model_c"])})  win {total["win_rate"]:.1%}')
    print_group('by side', summary['by_side'])
    print_group('by buy price', summary['by_price'])
    print_group('by model edge', summary['by_model_edge'])

    if args.json:
        with open(args.json, 'w') as fh:
            json.dump(summary, fh, indent=1, sort_keys=True)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
