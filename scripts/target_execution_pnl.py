#!/usr/bin/env python3
"""Settlement P&L of target BUY fills by book-relative execution category.

The descriptive target_execution.py audit says about 30% of target buys fill
below the recorded bid.  That is only useful if those deep fills retain their
settlement edge.  This script joins target activity fills to resolved NO
positions and reports P&L by:

  * below_bid / at_bid / bid_mid / mid_ask / at_ask / above_ask
  * NO price band (0.80-0.90 / 0.90-0.95 by default)

Only conditions with a definite NO outcome are used.  The default activity
glob covers 10-14..10-19, where the tape has books and UMA has resolved the
weather markets.

Run:
  python3 scripts/target_execution_pnl.py \
    --glob 'data/activity_windows/2026-10-1[4-9]_24h.jsonl'
"""
import argparse
import bisect
import collections
import glob
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_execution as te


def load_no_outcomes(path, lo='2026-10-14', hi='2026-10-19'):
    """conditionId -> (won_no, end_date) for resolved closed NO legs."""
    out = {}
    for line in open(path):
        try:
            r = json.loads(line)
        except Exception:
            continue
        if (r.get('outcome') or '').lower() != 'no':
            continue
        end = (r.get('endDate') or '')[:10]
        if not (lo <= end <= hi):
            continue
        try:
            px = float(r.get('curPrice') or 0)
        except Exception:
            continue
        if px >= 0.95:
            out[r['conditionId']] = (True, end)
        elif px <= 0.05:
            out[r['conditionId']] = (False, end)
    return out


def load_fills(pattern):
    fills, seen = [], set()
    for path in sorted(glob.glob(pattern)):
        for line in open(path):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if (r.get('type') != 'TRADE' or r.get('side') != 'BUY' or
                    (r.get('outcome') or '').lower() != 'no'):
                continue
            key = (r.get('transactionHash'), r.get('timestamp'),
                   r.get('conditionId'), r.get('asset'), r.get('size'),
                   r.get('price'))
            if key in seen:
                continue
            seen.add(key)
            try:
                fills.append(dict(
                    cond=r['conditionId'], ts=int(r['timestamp']),
                    price=float(r.get('price') or 0),
                    size=float(r.get('size') or 0)))
            except Exception:
                continue
    return fills


def match_fills(fills, books, outcomes, max_age=900):
    by_cond = collections.defaultdict(list)
    for f in fills:
        by_cond[f['cond']].append(f)
    matched, missing, unresolved = [], 0, 0
    for cond, rows in by_cond.items():
        if cond not in outcomes:
            unresolved += len(rows)
            continue
        won, end = outcomes[cond]
        bs = books.get(cond) or []
        if not bs:
            missing += len(rows)
            continue
        ts_list = [b['ts'] for b in bs]
        for f in rows:
            i = bisect.bisect_right(ts_list, f['ts']) - 1
            if i < 0 or f['ts'] - bs[i]['ts'] > max_age:
                missing += 1
                continue
            b = bs[i]
            try:
                bid = float(b['no_bid'])
                ask = float(b['no_ask'])
            except Exception:
                missing += 1
                continue
            cat, mid_edge = te.classify(f['price'], bid, ask)
            matched.append(dict(**f, cat=cat, mid_edge=mid_edge,
                                won=1.0 if won else 0.0, end=end,
                                book_age=f['ts'] - b['ts']))
    return matched, missing, unresolved


def summarize(rows, key):
    out = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0, 0.0])
    for r in rows:
        a = out[r[key]]
        a[0] += 1
        a[1] += r['size']
        a[2] += r['size'] * r['price']
        a[3] += r['size'] * r['won']
        a[4] += r['size'] * (r['won'] - r['price'])
    return out


def print_table(title, agg, order):
    print(f'\n== {title} ==')
    print(f"{'bucket':12}{'n':>7}{'shares':>10}{'cost$':>10}{'win':>8}"
          f"{'settle_c':>10}{'pnl$':>10}")
    for key in order:
        if key not in agg:
            continue
        n, sh, cost, pay, pnl = agg[key]
        print(f'{key:12}{n:>7}{sh:>10,.0f}{cost:>10,.0f}{pay/sh:>8.1%}'
              f'{pnl/sh*100:>+10.2f}{pnl:>+10,.0f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default='data/activity_windows/2026-10-1[4-9]_24h.jsonl')
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--max-age', type=int, default=900)
    ap.add_argument('--band-lo', type=float, default=0.80)
    ap.add_argument('--band-hi', type=float, default=0.95)
    a = ap.parse_args()

    outcomes = load_no_outcomes(a.closed)
    fills = [f for f in load_fills(a.glob)
             if a.band_lo <= f['price'] < a.band_hi]
    print(f'fills in band {a.band_lo:.2f}-{a.band_hi:.2f}: {len(fills):,} '
          f'across {len(glob.glob(a.glob))} windows')
    print(f'resolved NO conditions: {len(outcomes):,}')
    if not fills:
        return
    needed = {f['cond'] for f in fills}
    lo = min(f['ts'] for f in fills) - a.max_age
    hi = max(f['ts'] for f in fills) + 60
    print(f'loading books for {len(needed):,} conditions ...', flush=True)
    books = te.load_books(needed, lo, hi, a.books)
    matched, missing, unresolved = match_fills(
        fills, books, outcomes, max_age=a.max_age)
    n = len(matched)
    print(f'matched={n:,} missing_book={missing:,} unresolved={unresolved:,}; '
          f'book_age median={statistics.median([r["book_age"] for r in matched]):.0f}s'
          if matched else 'matched=0')
    if not matched:
        return
    total_sh = sum(r['size'] for r in matched)
    total_pnl = sum(r['size'] * (r['won'] - r['price']) for r in matched)
    print(f'settlement edge={total_pnl/total_sh*100:+.2f}c/sh  '
          f'pnl=${total_pnl:+,.0f}  shares={total_sh:,.0f}')
    print_table('all matched by execution category',
                summarize(matched, 'cat'), te.CATS)
    for band, lo, hi in (('NO 0.80-0.90', 0.80, 0.90),
                         ('NO 0.90-0.95', 0.90, 0.95)):
        rs = [r for r in matched if lo <= r['price'] < hi]
        if rs:
            print_table(f'{band} by execution category',
                        summarize(rs, 'cat'), te.CATS)
    print_table('by expiry cohort', summarize(matched, 'end'),
                sorted({r['end'] for r in matched}))


if __name__ == '__main__':
    main()
