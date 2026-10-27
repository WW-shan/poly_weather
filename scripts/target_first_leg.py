#!/usr/bin/env python3
"""Decompose the target desk's activity by first leg and pair completion.

The closed-position ledger mixes pair lock, residual inventory and merge
proceeds.  This tool starts from disjoint 24h activity windows and answers a
different question: does initiating YES or NO first, or completing the pair
quickly, carry an independent edge after controlling for entry price?

Only highest-temperature conditions with a definite YES/NO outcome are used.
The numerical shortcut is intentionally identical to target_activity_econ:

    pair lock = merged shares * (1 - YES VWAP - NO VWAP)
    residual   = remaining shares * (final payout - own VWAP)

This is window-level activity P&L, not a full lifecycle reconstruction.  A
merge or a residual share can belong to a position opened before the window.
Use it for first-leg/queue research, never as a settlement-coverage substitute.

Run:
  python3 scripts/target_first_leg.py \
    --glob 'data/activity_windows/2026-0[89]-*_24h.jsonl' \
    --glob 'data/activity_windows/2026-10-*_24h.jsonl'
"""
import argparse
import collections
import glob
import json
import os
import statistics


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def _f(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def build_outcomes(settled, closed_legs):
    """Return condition -> 'yes'/'no' using strict final data only.

    ``settled`` is the authoritative winner cache.  Closed-position prices are
    a fallback only when they are exactly 0 or 1; near-1 marks are unresolved
    UMA markets and must never be converted into winners.
    """
    out = {}
    for cond, row in settled.items():
        if not isinstance(row, dict) or row.get('yes') is None:
            continue
        out[str(cond).lower()] = 'yes' if bool(row['yes']) else 'no'

    for cond, legs in closed_legs.items():
        cond = str(cond).lower()
        if cond in out:
            continue
        evidence = set()
        yes = legs.get('yes')
        no = legs.get('no')
        if yes in (0.0, 1.0):
            evidence.add('yes' if yes == 1.0 else 'no')
        if no in (0.0, 1.0):
            evidence.add('no' if no == 1.0 else 'yes')
        if len(evidence) == 1:
            out[cond] = evidence.pop()
    return out


def load_outcomes(settled_path='data/settled_cache.json',
                  closed_path='data/target_closed.jsonl'):
    settled = {}
    if os.path.exists(settled_path):
        try:
            settled = json.load(open(settled_path))
        except Exception:
            settled = {}

    closed_legs = collections.defaultdict(dict)
    if os.path.exists(closed_path):
        for line in open(closed_path):
            try:
                row = json.loads(line)
            except Exception:
                continue
            cond = row.get('conditionId')
            side = (row.get('outcome') or '').lower()
            if not cond or side not in ('yes', 'no'):
                continue
            try:
                price = float(row.get('curPrice'))
            except (TypeError, ValueError):
                continue
            closed_legs[str(cond).lower()][side] = price
    return build_outcomes(settled, closed_legs)


def is_highest(title):
    return 'highest temperature' in (title or '').lower()


def load_window(path, start=None, end=None):
    """Aggregate one activity JSONL by condition, de-duplicating API pages.

    ``start``/``end`` are optional half-open epoch bounds.  They are needed
    when a file named by its END date is used for an exact replay window: the
    shared 12:00Z boundary row belongs to the next window, not this one.
    """
    by_cond = collections.defaultdict(lambda: dict(
        title='', buys=[], merge_shares=0.0))
    seen = set()
    for line in open(path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        ts = _f(row.get('timestamp'))
        if start is not None and ts < float(start):
            continue
        if end is not None and ts >= float(end):
            continue
        cond = row.get('conditionId')
        typ = row.get('type')
        if not cond or typ not in ('TRADE', 'MERGE'):
            continue
        title = row.get('title') or ''
        if not is_highest(title):
            continue
        key = (typ, row.get('timestamp'), row.get('transactionHash'),
               cond, row.get('asset'), row.get('outcome'), row.get('side'),
               row.get('price'), row.get('size'))
        if key in seen:
            continue
        seen.add(key)
        rec = by_cond[cond]
        rec['title'] = title
        if typ == 'MERGE':
            rec['merge_shares'] += _f(row.get('size'))
            continue
        if row.get('side') != 'BUY':
            continue
        side = (row.get('outcome') or '').lower()
        price, size = _f(row.get('price')), _f(row.get('size'))
        if side in ('yes', 'no') and price > 0 and size > 0:
            rec['buys'].append(dict(
                ts=int(_f(row.get('timestamp'))), side=side,
                price=price, size=size))
    return by_cond


def condition_record(day, cond, rec, winner):
    buys = sorted(rec['buys'], key=lambda x: x['ts'])
    if not buys:
        return None
    first = buys[0]
    opposite = next((x for x in buys if x['side'] != first['side']), None)
    yes_sh = sum(x['size'] for x in buys if x['side'] == 'yes')
    no_sh = sum(x['size'] for x in buys if x['side'] == 'no')
    yes_cost = sum(x['size'] * x['price'] for x in buys if x['side'] == 'yes')
    no_cost = sum(x['size'] * x['price'] for x in buys if x['side'] == 'no')
    yes_avg = yes_cost / yes_sh if yes_sh else 0.0
    no_avg = no_cost / no_sh if no_sh else 0.0
    merged = min(rec['merge_shares'], yes_sh, no_sh)
    resid_yes = yes_sh - merged
    resid_no = no_sh - merged

    lock = merged * (1.0 - yes_avg - no_avg)
    resid_yes_pnl = (resid_yes * ((1.0 if winner == 'yes' else 0.0) - yes_avg)
                     if resid_yes else 0.0)
    resid_no_pnl = (resid_no * ((0.0 if winner == 'yes' else 1.0) - no_avg)
                    if resid_no else 0.0)
    return dict(
        day=day, cond=cond, title=rec['title'], winner=winner,
        first_side=first['side'], first_price=first['price'],
        first_size=first['size'], second_side=(opposite['side']
                                               if opposite else None),
        delay_h=((opposite['ts'] - first['ts']) / 3600.0
                 if opposite else None),
        yes_shares=yes_sh, no_shares=no_sh,
        yes_avg=yes_avg, no_avg=no_avg,
        pair_cost=(yes_avg + no_avg if yes_sh and no_sh else None),
        merged=merged, pair_lock=lock, residual=resid_yes_pnl + resid_no_pnl,
        total=lock + resid_yes_pnl + resid_no_pnl,
        both_sides=bool(yes_sh and no_sh),
    )


def load_records(patterns, outcomes):
    files = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))
    files = sorted({p for p in files if os.path.getsize(p) > 0})
    rows, unresolved = [], 0
    for path in files:
        day = os.path.basename(path).split('_')[0]
        for cond, rec in load_window(path).items():
            winner = outcomes.get(str(cond).lower())
            if winner is None:
                unresolved += 1
                continue
            row = condition_record(day, cond, rec, winner)
            if row:
                rows.append(row)
    return files, rows, unresolved


def summarize(rows):
    shares = sum(r['yes_shares'] + r['no_shares'] for r in rows)
    total = sum(r['total'] for r in rows)
    merged = sum(1 for r in rows if r['merged'] > 0)
    pcs = [r['pair_cost'] for r in rows if r['pair_cost'] is not None]
    return dict(n=len(rows), shares=shares, total=total,
                pair_lock=sum(r['pair_lock'] for r in rows),
                residual=sum(r['residual'] for r in rows),
                edge_c=(total / shares * 100.0 if shares else 0.0),
                merged_pct=(merged / len(rows) if rows else 0.0),
                pair_cost_median=(statistics.median(pcs) if pcs else None),
                pair_cost_le_1=(sum(p <= 1.0 for p in pcs) / len(pcs)
                                if pcs else 0.0))


def price_band(price):
    for lo, hi in ((0.0, 0.10), (0.10, 0.20), (0.20, 0.30),
                   (0.30, 0.50), (0.50, 0.70), (0.70, 0.80),
                   (0.80, 0.90), (0.90, 0.95), (0.95, 1.01)):
        if lo <= price < hi:
            return f'{lo:.2f}-{hi:.2f}'
    return 'outside'


def delay_bucket(hours):
    if hours is None:
        return 'no-second-leg'
    if hours < 0.25:
        return '0-15m'
    if hours < 1.0:
        return '15m-1h'
    if hours < 3.0:
        return '1-3h'
    if hours < 6.0:
        return '3-6h'
    if hours < 12.0:
        return '6-12h'
    return '12h+'


def grouped(rows, key):
    out = collections.defaultdict(list)
    for row in rows:
        out[key(row)].append(row)
    return out


def print_table(title, groups):
    print(f'\n== {title} ==')
    print(f"{'group':24}{'n':>6}{'shares':>11}{'merged':>8}"
          f"{'total$':>11}{'edge_c':>9}")
    for name in sorted(groups):
        z = groups[name]
        s = summarize(z)
        print(f'{name:24}{s["n"]:6d}{s["shares"]:11,.0f}'
              f'{s["merged_pct"]:8.1%}{s["total"]:+11,.0f}'
              f'{s["edge_c"]:+9.2f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None,
                    help='24h activity JSONL glob; repeat for disjoint sets')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--json', default=None)
    args = ap.parse_args()

    patterns = args.glob or ['data/activity_windows/2026-*_24h.jsonl']
    outcomes = load_outcomes(args.settled, args.closed)
    files, rows, unresolved = load_records(patterns, outcomes)
    if not rows:
        raise SystemExit('no resolved highest-temperature activity records')

    print(f'windows={len(files)}  resolved conditions={len(rows):,}  '
          f'unresolved excluded={unresolved:,}')
    paired = [r for r in rows if r['both_sides']]
    print_table('paired conditions by first leg', grouped(
        paired, lambda r: r['first_side']))
    print_table('paired conditions by first leg and price', grouped(
        paired, lambda r: f'{r["first_side"]} {price_band(r["first_price"])}'))
    print_table('paired conditions by time to opposite leg', grouped(
        paired, lambda r: delay_bucket(r['delay_h'])))
    print_table('paired conditions by first-side delay',
                grouped(paired, lambda r: f'{r["first_side"]} '
                         f'{delay_bucket(r["delay_h"])}'))

    print('\n== first leg: directional settlement edge (unpaired too) ==')
    print(f"{'side':8}{'n':>6}{'shares':>11}{'avg':>8}{'win':>8}{'edge_c':>9}")
    for side in ('yes', 'no'):
        z = [r for r in rows if r['first_side'] == side]
        shares = sum(r['first_size'] for r in z)
        cost = sum(r['first_size'] * r['first_price'] for r in z)
        pay = sum(r['first_size'] for r in z if r['winner'] == side)
        print(f'{side:8}{len(z):6d}{shares:11,.0f}'
              f'{(cost / shares if shares else 0):8.3f}'
              f'{(pay / shares if shares else 0):8.1%}'
              f'{((pay - cost) / shares * 100 if shares else 0):+9.2f}')

    print('\n== pair-cost distribution (paired, window VWAP) ==')
    for side in ('yes', 'no'):
        pcs = [r['pair_cost'] for r in paired
               if r['first_side'] == side and r['pair_cost'] is not None]
        if pcs:
            print(f'{side}: n={len(pcs)} median={statistics.median(pcs):.4f} '
                  f'<=1.00={sum(p <= 1.0 for p in pcs) / len(pcs):.1%} '
                  f'<=0.99={sum(p <= 0.99 for p in pcs) / len(pcs):.1%}')

    if args.json:
        payload = dict(files=files, unresolved=unresolved,
                       all=summarize(rows),
                       by_first_leg={k: summarize(v) for k, v in grouped(
                           paired, lambda r: r['first_side']).items()},
                       by_delay={k: summarize(v) for k, v in grouped(
                           paired, lambda r: delay_bucket(r['delay_h'])).items()})
        json.dump(payload, open(args.json, 'w'), indent=1)
        print(f'\n-> {args.json}')


if __name__ == '__main__':
    main()
