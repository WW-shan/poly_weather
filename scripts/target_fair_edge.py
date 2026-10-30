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
Matched coverage is reported explicitly because unresolved conditions and
conditions outside our model ledger are excluded.
"""
import argparse
import bisect
import collections
import datetime
import glob
import json
import math
import os

import pmlib


TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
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
    (0.10, 1.01, '>10c'),
)


def _utc_date(ts):
    return datetime.datetime.fromtimestamp(
        int(ts), tz=datetime.timezone.utc).strftime('%Y-%m-%d')


def _utc_month(ts):
    return datetime.datetime.fromtimestamp(
        int(ts), tz=datetime.timezone.utc).strftime('%Y-%m')


def load_target_fills(patterns, expected_wallet=TARGET_WALLET):
    """Load unique target BUY fills, failing closed on malformed input."""
    paths = []
    for pattern in patterns:
        paths.extend(sorted(glob.glob(pattern)))
    if not paths:
        raise FileNotFoundError(f'no target activity files matched: {patterns}')
    expected_wallet = expected_wallet.lower()
    rows = []
    seen = set()
    for path in paths:
        with open(path) as fh:
            for lineno, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f'{path}:{lineno}: bad JSON') from exc
                if not isinstance(row, dict):
                    raise ValueError(f'{path}:{lineno}: activity row is not an object')
                if row.get('type') != 'TRADE':
                    continue
                wallet = str(row.get('proxyWallet') or '').lower()
                if wallet != expected_wallet:
                    raise ValueError(f'{path}:{lineno}: wrong target wallet')
                if row.get('side') != 'BUY':
                    continue
                side = str(row.get('outcome') or '').lower()
                if side not in ('yes', 'no'):
                    continue
                cond = row.get('conditionId')
                if not isinstance(cond, str) or not cond:
                    raise ValueError(f'{path}:{lineno}: missing conditionId')
                try:
                    size = float(row.get('size') or 0)
                    price = float(row.get('price') or 0)
                    raw_ts = float(row.get('timestamp') or 0)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError(f'{path}:{lineno}: non-numeric trade fields') from exc
                if not math.isfinite(size) or size <= 0:
                    raise ValueError(f'{path}:{lineno}: invalid size')
                if not math.isfinite(price) or not 0.0 <= price <= 1.0:
                    raise ValueError(f'{path}:{lineno}: invalid price')
                if (not math.isfinite(raw_ts) or raw_ts <= 0 or
                        not raw_ts.is_integer()):
                    raise ValueError(f'{path}:{lineno}: invalid timestamp')
                ts = int(raw_ts)
                key = (
                    row.get('transactionHash'), row.get('asset'), ts,
                    row.get('size'), row.get('price'), side,
                )
                if key in seen:
                    continue
                seen.add(key)
                rows.append(dict(
                    cond=cond, side=side, ts=ts, size=size, price=price,
                    event=row.get('eventSlug'), asset=row.get('asset'),
                ))
    rows.sort(key=lambda row: (row['ts'], row['cond'], row['side']))
    return rows


def load_ledger(path, conditions):
    """Load strict, last-write-wins point-in-time probabilities."""
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    rows = pmlib.load_pyes_ledger(path, conds=set(conditions), strict=True)
    ledger = collections.defaultdict(list)
    for row in rows:
        ledger[str(row['cond'])].append((float(row['ts']), float(row['p'])))
    for cond in ledger:
        ledger[cond].sort(key=lambda item: item[0])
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
    i = bisect.bisect_right(snapshots, (float(ts), float('inf'))) - 1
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


def match_fills(fills, ledger, outcomes, max_age=3600.0):
    """Match fills and return explicit coverage/unmatched diagnostics."""
    matched = []
    reasons = collections.Counter()
    loaded_month = collections.Counter()
    matched_month = collections.Counter()
    for fill in fills:
        month = _utc_month(fill['ts'])
        loaded_month[month] += 1
        if fill['cond'] not in outcomes:
            reasons['no_final_outcome'] += 1
            continue
        if fill['cond'] not in ledger:
            reasons['no_ledger_snapshot'] += 1
            continue
        row = match_fill(fill, ledger, outcomes, max_age=max_age)
        if row is None:
            reasons['stale_ledger_snapshot'] += 1
            continue
        matched.append(row)
        matched_month[month] += 1
    loaded = len(fills)
    matched_n = len(matched)
    date_range = None
    if matched:
        date_range = [_utc_date(matched[0]['ts']), _utc_date(matched[-1]['ts'])]
    coverage = dict(
        loaded=loaded,
        matched=matched_n,
        match_rate=(matched_n / loaded if loaded else 0.0),
        matched_date_range=date_range,
        loaded_by_month=dict(sorted(loaded_month.items())),
        matched_by_month=dict(sorted(matched_month.items())),
        month_match_rate={
            month: (matched_month[month] / count if count else 0.0)
            for month, count in sorted(loaded_month.items())
        },
        unmatched_reasons=dict(sorted(reasons.items())),
    )
    return matched, coverage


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
        if key in ('side', 'cond', 'event'):
            name = row[key]
        else:
            name = band_name(row[key], bands)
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


def fmt_pct(value):
    return 'n/a' if value is None else f'{value:.1%}'


def print_group(title, groups):
    print(f'\n== {title} ==')
    print(f'{"bucket":12}{"fills":>8}{"shares":>11}{"actual$":>11}'
          f'{"actual":>10}{"model$":>11}{"model":>10}{"win":>9}')
    for name in sorted(groups):
        row = groups[name]
        print(f'{name:12}{row["fills"]:8d}{row["shares"]:11,.1f}'
              f'{fmt_money(row["actual"]):>11}{fmt_cents(row["actual_c"]):>10}'
              f'{fmt_money(row["model"]):>11}{fmt_cents(row["model_c"]):>10}'
              f'{fmt_pct(row["win_rate"]):>9}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', dest='globs',
                    help='target activity JSONL glob; repeat for multiple sets')
    ap.add_argument('--ledger', default='data/weather/pyes_ledger.jsonl')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--max-age', type=float, default=3600.0)
    ap.add_argument('--min-match-rate', type=float, default=0.10)
    ap.add_argument('--allow-incomplete', action='store_true')
    ap.add_argument('--json', default=None)
    args = ap.parse_args()

    patterns = args.globs or ['data/activity_windows/*_24h.jsonl']
    fills = load_target_fills(patterns)
    outcomes = load_outcomes(args.settled)
    conds = {row['cond'] for row in fills if row['cond'] in outcomes}
    ledger = load_ledger(args.ledger, conds)
    rows, coverage = match_fills(
        fills, ledger, outcomes, max_age=args.max_age)
    summary = build_summary(rows)
    summary.update(
        source_globs=patterns, ledger=args.ledger, settled=args.settled,
        max_age=args.max_age, coverage=coverage,
        min_match_rate=args.min_match_rate,
    )

    total = summary['total']
    print(f'loaded BUY fills {coverage["loaded"]:,}  matched settled '
          f'{coverage["matched"]:,} ({coverage["match_rate"]:.1%})  '
          f'shares {total["shares"]:,.1f}')
    print(f'matched date range {coverage["matched_date_range"]}')
    print(f'unmatched reasons {coverage["unmatched_reasons"]}')
    print(f'hold-to-resolution actual {fmt_money(total["actual"])} '
          f'({fmt_cents(total["actual_c"])})  model {fmt_money(total["model"])} '
          f'({fmt_cents(total["model_c"])})  win {fmt_pct(total["win_rate"])}')
    print_group('by side', summary['by_side'])
    print_group('by buy price', summary['by_price'])
    print_group('by model edge', summary['by_model_edge'])

    if coverage['match_rate'] < args.min_match_rate and not args.allow_incomplete:
        raise SystemExit(
            f'matched coverage {coverage["match_rate"]:.1%} below required '
            f'{args.min_match_rate:.1%}; rerun with --allow-incomplete only '
            'for an explicitly partial diagnostic')

    if args.json:
        with open(args.json, 'w') as fh:
            json.dump(summary, fh, indent=1, sort_keys=True)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
