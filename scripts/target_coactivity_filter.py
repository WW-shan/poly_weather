#!/usr/bin/env python3
"""Test whether a target NO buy predicts edge on our later NO fill.

The filter is deliberately causal: a condition is marked only when the target
bought NO in the same condition *strictly before* our first NO fill and within
the lookback window.  Target buys after our fill, or at the exact fill second,
are ignored.  The eighth-window fill log is an optional holdout so a filter
that merely repairs the 10-14 bad day does not get promoted.

Run:
  python3 scripts/target_coactivity_filter.py \
    --oos-fill /tmp/eighth_cap100_exact_fill.json \
    --json data/research/end_horizon/target_coactivity_filter_2026-10-24.json
"""
import argparse
import bisect
import collections
import datetime as dt
import glob
import json
import os
import statistics


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def _f(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def load_target_side(paths, side='no'):
    """condition -> sorted [(timestamp, price)] for one target BUY outcome."""
    side = str(side).lower()
    if side not in ('yes', 'no'):
        raise ValueError(f'unsupported target side {side!r}')
    out = collections.defaultdict(set)
    for path in paths:
        for line in open(path, errors='ignore'):
            try:
                row = json.loads(line)
            except Exception:
                continue
            if (row.get('type') != 'TRADE' or row.get('side') != 'BUY' or
                    (row.get('outcome') or '').lower() != side):
                continue
            cond = row.get('conditionId')
            if not cond:
                continue
            try:
                ts = int(row['timestamp'])
                price = float(row['price'])
            except (KeyError, TypeError, ValueError):
                continue
            if 0.0 < price < 1.0:
                out[cond].add((ts, price))
    return {cond: sorted(rows) for cond, rows in out.items()}


def load_target_no(paths):
    return load_target_side(paths, 'no')


def load_our_no(path, price_lo=0.80, price_hi=0.95):
    """Aggregate our settled NO fills by condition for one replay window."""
    data = json.load(open(path))
    settled = data.get('settled') or {}
    by_cond = {}
    for fill in data.get('fills') or []:
        if fill.get('leg') != 'no':
            continue
        cond = fill.get('cond')
        outcome = settled.get(cond)
        if not cond or outcome is None:
            continue
        price = _f(fill.get('price'))
        size = _f(fill.get('size'))
        if not (price_lo <= price < price_hi) or size <= 0:
            continue
        try:
            ts = int(fill['ts'])
        except (KeyError, TypeError, ValueError):
            continue
        row = by_cond.setdefault(cond, dict(
            shares=0.0, cost=0.0, first_ts=ts,
            win=1.0 if outcome.get('no') else 0.0))
        row['shares'] += size
        row['cost'] += size * price
        row['first_ts'] = min(row['first_ts'], ts)
    return by_cond


def target_bought_before(target, condition, first_ts, hours,
                         price_lo=None, price_hi=None):
    """True only for a target NO print in [first-hours, first)."""
    rows = target.get(condition) or []
    if not rows:
        return False
    cutoff = int(first_ts - hours * 3600)
    i = bisect.bisect_left(rows, (cutoff, -1.0))
    for ts, price in rows[i:]:
        if ts >= first_ts:
            break
        if price_lo is not None and price < price_lo:
            continue
        if price_hi is not None and price >= price_hi:
            continue
        return True
    return False


def summarize(rows):
    rows = list(rows)
    if not rows:
        return dict(conditions=0, shares=0.0, cost=0.0, pnl=0.0,
                    edge_c=None, win_rate=None)
    shares = sum(row['shares'] for row in rows)
    cost = sum(row['cost'] for row in rows)
    payout = sum(row['shares'] * row['win'] for row in rows)
    return dict(
        conditions=len(rows), shares=shares, cost=cost,
        pnl=payout - cost,
        edge_c=((payout - cost) / shares * 100.0 if shares else None),
        win_rate=(payout / shares if shares else None))


def split(by_cond, target, hours, target_price_lo=None, target_price_hi=None):
    yes, no = [], []
    for cond, row in by_cond.items():
        bucket = yes if target_bought_before(
            target, cond, row['first_ts'], hours,
            target_price_lo, target_price_hi) else no
        bucket.append(row)
    return yes, no


def fill_days(pattern, price_lo=0.80, price_hi=0.95):
    out = []
    for path in sorted(glob.glob(pattern)):
        data = json.load(open(path))
        start = data.get('start')
        if not start:
            continue
        out.append((path, start, load_our_no(path, price_lo, price_hi)))
    return out


def report(name, yes, no):
    payload = dict(with_target=summarize(yes), without_target=summarize(no))
    print(f'== {name} ==')
    for label, row in (('target-before', payload['with_target']),
                       ('no-target', payload['without_target'])):
        edge = row['edge_c']
        print(f'  {label:14} conditions={row["conditions"]:3d} '
              f'shares={row["shares"]:8.1f} pnl=${row["pnl"]:+8.1f} '
              f'edge={edge if edge is not None else 0.0:+7.2f}c '
              f'win={(row["win_rate"] or 0.0):6.1%}')
    return payload


def evaluate_days(days, target, hours, price_lo, price_hi):
    details = []
    for path, start, by_cond in days:
        yes, no = split(by_cond, target, hours, price_lo, price_hi)
        yes_s, no_s = summarize(yes), summarize(no)
        if not yes_s['conditions'] or not no_s['conditions']:
            continue
        details.append(dict(
            fill_file=os.path.basename(path), start=start,
            with_target=yes_s, without_target=no_s,
            edge_diff_c=yes_s['edge_c'] - no_s['edge_c']))
    diffs = [row['edge_diff_c'] for row in details]
    ex_bad = [row['edge_diff_c'] for row in details
              if not row['start'].startswith('2026-10-14')]
    return dict(
        per_day=details,
        mean_edge_diff_c=(statistics.mean(diffs) if diffs else None),
        positive_days=sum(diff > 0 for diff in diffs),
        days=len(diffs),
        ex_1014_mean_edge_diff_c=(
            statistics.mean(ex_bad) if ex_bad else None),
        ex_1014_positive_days=sum(diff > 0 for diff in ex_bad),
        ex_1014_days=len(ex_bad))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--fills-glob',
                    default='data/research/end_horizon/fill_m3_size200_2026-10-*.json')
    ap.add_argument('--activity-glob',
                    default='data/activity_windows/*_24h.jsonl')
    ap.add_argument('--target-side', choices=('no', 'yes'), default='no',
                    help='target BUY outcome used as the causal condition marker')
    ap.add_argument('--lookback-hours', type=float, default=12.0)
    ap.add_argument('--target-price-lo', type=float, default=0.80)
    ap.add_argument('--target-price-hi', type=float, default=0.90)
    ap.add_argument('--ours-price-lo', type=float, default=0.80)
    ap.add_argument('--ours-price-hi', type=float, default=0.95)
    ap.add_argument('--oos-fill', default=None)
    ap.add_argument('--oos-start', default='2026-10-21T12:00:00Z')
    ap.add_argument('--json', default=None)
    args = ap.parse_args(argv)

    activity = sorted(glob.glob(args.activity_glob))
    target = load_target_side(activity, args.target_side)
    days = fill_days(args.fills_glob, args.ours_price_lo, args.ours_price_hi)

    total_yes, total_no = [], []
    for _, _, by_cond in days:
        yes, no = split(by_cond, target, args.lookback_hours,
                        args.target_price_lo, args.target_price_hi)
        total_yes.extend(yes)
        total_no.extend(no)
    payload = dict(
        target_side=args.target_side,
        lookback_hours=args.lookback_hours,
        target_price=[args.target_price_lo, args.target_price_hi],
        our_price=[args.ours_price_lo, args.ours_price_hi],
        activity_files=len(activity),
        in_sample=report('IN-SAMPLE', total_yes, total_no),
        stability=evaluate_days(
            days, target, args.lookback_hours,
            args.target_price_lo, args.target_price_hi))

    if args.oos_fill and os.path.exists(args.oos_fill):
        by_cond = load_our_no(
            args.oos_fill, args.ours_price_lo, args.ours_price_hi)
        yes, no = split(by_cond, target, args.lookback_hours,
                        args.target_price_lo, args.target_price_hi)
        payload['out_of_sample'] = report('OUT-OF-SAMPLE', yes, no)
        payload['out_of_sample']['fill_file'] = args.oos_fill
        payload['out_of_sample']['start'] = args.oos_start

    oos = payload.get('out_of_sample') or {}
    with_edge = (oos.get('with_target') or {}).get('edge_c')
    without_edge = (oos.get('without_target') or {}).get('edge_c')
    if with_edge is None or without_edge is None:
        verdict = 'NO-OOS'
    elif with_edge <= without_edge or with_edge < 4.0:
        verdict = 'REJECT'
    else:
        verdict = 'HOLD-FOR-FORWARD'
    payload['verdict'] = verdict
    print(f'verdict: {verdict}')

    if args.json:
        with open(args.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
