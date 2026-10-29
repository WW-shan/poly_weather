#!/usr/bin/env python3
"""Test whether target clean-NO edge depends on resting queue depth.

The target desk trades small clips and claims maker fills.  A natural
execution hypothesis is that its edge comes from joining thin books, where its
order sits near the front of the FIFO queue.  This tool aligns the target's
NO BUY prints in 0.80-0.95 with the last book snapshot at or before the fill
and groups settlement edge by the recorded touch depth.

Only target fills with a final 0/1 outcome are used.  "Clean" excludes any
condition where the target also held a YES leg, so the result is comparable
to our NO-only carry rather than its pair engine.

Run:
  python3 scripts/target_depth_edge.py
  python3 scripts/target_depth_edge.py --json out.json
"""
import argparse
import bisect
import collections
import glob
import json
import os
import statistics

import book_tape


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

DEFAULT_GLOBS = [
    'data/activity_windows/2026-10-1[5-9]_24h.jsonl',
    'data/activity_windows/2026-10-20_24h.jsonl',
]


def fnum(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def load_fills(patterns, lo, hi):
    fills = []
    for path in sorted({p for pat in patterns for p in glob.glob(pat)}):
        for line in open(path):
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get('type') != 'TRADE' or row.get('side') != 'BUY':
                continue
            if 'highest-temperature' not in (row.get('slug') or ''):
                continue
            if (row.get('outcome') or '').lower() != 'no':
                continue
            price, size = fnum(row.get('price')), fnum(row.get('size'))
            if not (lo <= price < hi and size > 0 and row.get('conditionId')):
                continue
            fills.append(dict(cond=row['conditionId'], ts=int(row['timestamp']),
                              price=price, size=size,
                              window=os.path.basename(path)))
    return fills


def load_outcomes(closed_path, settled_path):
    outcomes = {}
    for line in open(closed_path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        side = (row.get('outcome') or '').lower()
        cur = fnum(row.get('curPrice'), -1.0)
        if side not in ('yes', 'no') or cur not in (0.0, 1.0):
            continue
        cond = row.get('conditionId')
        if not cond:
            continue
        outcomes[cond] = 'no' if (side == 'no') == (cur == 1.0) else 'yes'
    if os.path.exists(settled_path):
        for cond, row in json.load(open(settled_path)).items():
            if row.get('no') and not row.get('yes'):
                outcomes[cond] = 'no'
            elif row.get('yes') and not row.get('no'):
                outcomes[cond] = 'yes'
    return outcomes


def load_paired_conditions(closed_path, open_path):
    sides = collections.defaultdict(set)
    for path in (closed_path, open_path):
        if not os.path.exists(path):
            continue
        for line in open(path):
            try:
                row = json.loads(line)
            except Exception:
                continue
            cond = row.get('conditionId')
            side = (row.get('outcome') or '').lower()
            if cond and side in ('yes', 'no'):
                sides[cond].add(side)
    return {cond for cond, vals in sides.items() if len(vals) == 2}


def load_book_series(books_path, conditions, empty_path=None):
    series = collections.defaultdict(list)
    for _source, _lineno, row in book_tape.iter_rows(
            books_path, empty_path=empty_path, strict=False):
        cond = row.get('cond')
        if cond not in conditions:
            continue
        if row.get('empty') is True:
            try:
                series[cond].append(
                    (int(row['ts']), None, None, None, None))
            except (KeyError, TypeError, ValueError):
                continue
            continue
        try:
            series[cond].append((int(row['ts']), fnum(row.get('no_bid')),
                                 fnum(row.get('no_bid_sz')),
                                 fnum(row.get('no_ask')),
                                 fnum(row.get('no_ask_sz'))))
        except (KeyError, TypeError, ValueError):
            continue
    for rows in series.values():
        rows.sort(key=lambda row: row[0])
    return series


def last_book(series, cond, ts, max_age):
    rows = series.get(cond)
    if not rows:
        return None
    i = bisect.bisect_right(rows, ts, key=lambda row: row[0]) - 1
    if i < 0 or ts - rows[i][0] > max_age:
        return None
    if len(rows[i]) < 2 or rows[i][1] is None:
        return None
    return rows[i]


def depth_bin(depth):
    if depth < 20:
        return '<20'
    if depth < 50:
        return '20-50'
    if depth < 100:
        return '50-100'
    if depth < 250:
        return '100-250'
    return '250+'


def spread_bin(spread):
    if spread < 0.02:
        return '<2c'
    if spread < 0.04:
        return '2-4c'
    if spread < 0.10:
        return '4-10c'
    return '10c+'


def price_bin(price):
    if price < 0.85:
        return '0.80-0.85'
    if price < 0.90:
        return '0.85-0.90'
    return '0.90-0.95'


def summarize(rows, key):
    groups = collections.defaultdict(lambda: dict(n=0, shares=0.0, pnl=0.0,
                                                  wins=0))
    for row in rows:
        g = groups[key(row)]
        g['n'] += 1
        g['shares'] += row['size']
        g['pnl'] += row['size'] * row['edge']
        g['wins'] += int(row['edge'] > 0)
    out = {}
    for name, g in sorted(groups.items()):
        out[name] = dict(n=g['n'], shares=g['shares'], pnl=g['pnl'],
                         edge_c=(g['pnl'] / g['shares'] * 100 if g['shares'] else 0.0),
                         win_rate=(g['wins'] / g['n'] if g['n'] else 0.0))
    return out


def print_group(title, groups):
    print(f'\n{title}')
    print(f'  {"group":12} {"n":>6} {"shares":>9} {"edge_c":>8} {"win":>7}')
    for name, row in groups.items():
        print(f'  {name:12} {row["n"]:6d} {row["shares"]:9.0f} '
              f'{row["edge_c"]:8.2f} {row["win_rate"]:7.1%}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None,
                    help='target 24h activity glob; repeat for disjoint sets')
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--lo', type=float, default=0.80)
    ap.add_argument('--hi', type=float, default=0.95)
    ap.add_argument('--book-age', type=int, default=900)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()

    patterns = a.glob or DEFAULT_GLOBS
    fills = load_fills(patterns, a.lo, a.hi)
    outcomes = load_outcomes(a.closed, a.settled)
    paired = load_paired_conditions(a.closed, a.open)
    conditions = {x['cond'] for x in fills}
    series = load_book_series(a.books, conditions)

    rows = []
    missing_outcome = missing_book = 0
    for fill in fills:
        outcome = outcomes.get(fill['cond'])
        if outcome is None:
            missing_outcome += 1
            continue
        book = last_book(series, fill['cond'], fill['ts'], a.book_age)
        if book is None:
            missing_book += 1
            continue
        _, no_bid, no_bid_sz, no_ask, no_ask_sz = book
        rows.append(dict(
            cond=fill['cond'], ts=fill['ts'], price=fill['price'], size=fill['size'],
            window=fill['window'], edge=(1.0 if outcome == 'no' else 0.0) - fill['price'],
            depth=no_bid_sz, ask_depth=no_ask_sz, spread=max(0.0, no_ask - no_bid),
            paired=fill['cond'] in paired))

    clean = [row for row in rows if not row['paired']]
    groups = dict(
        all_by_depth=summarize(rows, lambda r: depth_bin(r['depth'])),
        clean_by_depth=summarize(clean, lambda r: depth_bin(r['depth'])),
        clean_by_spread=summarize(clean, lambda r: spread_bin(r['spread'])),
        clean_by_price=summarize(clean, lambda r: price_bin(r['price'])),
    )
    total_clean_sh = sum(row['size'] for row in clean)
    total_clean_pnl = sum(row['size'] * row['edge'] for row in clean)
    print(f'target NO BUY {a.lo:.2f}-{a.hi:.2f}: {len(fills):,} fills / '
          f'{sum(x["size"] for x in fills):,.0f} shares / '
          f'{len(conditions):,} conditions')
    print(f'matched {len(rows):,} fills / {sum(x["size"] for x in rows):,.0f} shares; '
          f'clean {len(clean):,} fills / {total_clean_sh:,.0f} shares / '
          f'{total_clean_pnl / total_clean_sh * 100 if total_clean_sh else 0:+.2f}c')
    print(f'excluded: {missing_outcome:,} without final outcome, '
          f'{missing_book:,} without a book within {a.book_age}s')
    for title, key in (('ALL fills by touch depth', 'all_by_depth'),
                       ('CLEAN NO by touch depth', 'clean_by_depth'),
                       ('CLEAN NO by spread', 'clean_by_spread'),
                       ('CLEAN NO by fill price', 'clean_by_price')):
        print_group(title, groups[key])

    if a.json:
        payload = dict(fills=len(fills), conditions=len(conditions),
                       matched=len(rows), clean=len(clean),
                       clean_shares=total_clean_sh, clean_pnl=total_clean_pnl,
                       clean_edge_c=(total_clean_pnl / total_clean_sh * 100
                                     if total_clean_sh else None),
                       missing_outcome=missing_outcome, missing_book=missing_book,
                       groups=groups)
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
