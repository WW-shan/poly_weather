#!/usr/bin/env python3
"""Compare execution quality of the reference desk with a shadow arm.

For every BUY, find the latest recorded book at or before the fill time and
classify the fill relative to that book's bid/ask.  This distinguishes passive
fills at the touch, deeper resting bids, and taker fills above mid.  It is a
descriptive execution audit, not a P&L claim.

Example:
  python3 scripts/target_execution.py \
    --shadow-dir data/shadow_h8s5 --shadow-dir data/shadow_h8s5j
"""
import argparse
import bisect
import collections
import glob
import json
import os
import statistics

import book_tape


CATS = ('below_bid', 'at_bid', 'bid_mid', 'mid_ask', 'at_ask', 'above_ask')


def classify(price, bid, ask, tol=0.005):
    mid = (bid + ask) / 2.0
    if price < bid - tol:
        return 'below_bid', mid - price
    if abs(price - bid) <= tol:
        return 'at_bid', mid - price
    if price < mid:
        return 'bid_mid', mid - price
    if price < ask - tol:
        return 'mid_ask', mid - price
    if abs(price - ask) <= tol:
        return 'at_ask', mid - price
    return 'above_ask', mid - price


def load_activity(path):
    rows = [json.loads(line) for line in open(path) if line.strip()]
    buys = [r for r in rows if r.get('type') == 'TRADE' and r.get('side') == 'BUY']
    if not buys:
        return None
    return dict(name=os.path.basename(path), buys=buys,
                t0=min(int(r['timestamp']) for r in rows),
                t1=max(int(r['timestamp']) for r in rows))


def load_shadow(path):
    fills = []
    events = os.path.join(path, 'events.jsonl')
    if not os.path.exists(events):
        return None
    for line in open(events):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get('ev') != 'fill' or not e.get('cond') or e.get('leg') not in ('yes', 'no'):
            continue
        ts = e.get('t0') or e.get('print_ts') or e.get('ts')
        if ts is None:
            continue
        fills.append(dict(conditionId=e['cond'], outcome=e['leg'],
                          timestamp=int(ts), price=float(e['price'])))
    if not fills:
        return None
    return dict(name=os.path.basename(path.rstrip('/')), buys=fills,
                t0=min(r['timestamp'] for r in fills),
                t1=max(r['timestamp'] for r in fills))


def load_books(needed, lo, hi, path, empty_path=None):
    out = collections.defaultdict(list)
    for _source, _lineno, b in book_tape.iter_rows(
            path, empty_path=empty_path, strict=False):
        c, ts = b.get('cond'), b.get('ts', 0)
        if c in needed and lo <= ts <= hi:
            out[c].append(b)
    for rows in out.values():
        rows.sort(key=lambda x: x['ts'])
    return out


def match(window, books, max_age):
    by_cond = collections.defaultdict(list)
    for r in window['buys']:
        by_cond[r['conditionId']].append(r)
    ts_by_cond = {c: [b['ts'] for b in rows] for c, rows in books.items()}
    out, missing = [], 0
    for cond, rows in by_cond.items():
        bs = books.get(cond) or []
        if not bs:
            missing += len(rows)
            continue
        for r in rows:
            i = bisect.bisect_right(ts_by_cond[cond], r['timestamp']) - 1
            if i < 0 or r['timestamp'] - bs[i]['ts'] > max_age:
                missing += 1
                continue
            b = bs[i]
            if b.get('empty') is True:
                missing += 1
                continue
            side = (r.get('outcome') or '').lower()
            if side not in ('yes', 'no'):
                missing += 1
                continue
            bid = float(b[side + '_bid'])
            ask = float(b[side + '_ask'])
            cat, edge = classify(float(r['price']), bid, ask)
            out.append(dict(side=side, cat=cat, edge=edge,
                            age=r['timestamp'] - b['ts']))
    return out, missing


def report(window, fills, missing, max_age):
    n = len(fills)
    print(f"\n== {window['name']} ==")
    print(f"buys={len(window['buys']):,} matched={n:,} missing={missing:,} "
          f"({missing / max(len(window['buys']), 1):.1%}); max book age={max_age}s")
    if not n:
        return
    all_edge = [x['edge'] for x in fills]
    print(f"edge vs mid: mean={statistics.mean(all_edge) * 100:+.2f}c "
          f"median={statistics.median(all_edge) * 100:+.2f}c")
    print('class          n   share  edge_mean  edge_med')
    counts = collections.Counter(x['cat'] for x in fills)
    for cat in CATS:
        vals = [x['edge'] for x in fills if x['cat'] == cat]
        if not vals:
            continue
        print(f"{cat:12} {len(vals):6d} {len(vals) / n:7.1%} "
              f"{statistics.mean(vals) * 100:+9.2f}c {statistics.median(vals) * 100:+8.2f}c")
    for side in ('yes', 'no'):
        vals = [x['edge'] for x in fills if x['side'] == side]
        if vals:
            print(f"  {side:3} n={len(vals):6d} mean={statistics.mean(vals) * 100:+.2f}c "
                  f"median={statistics.median(vals) * 100:+.2f}c")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default='data/activity_windows/*_24h.jsonl')
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--max-age', type=int, default=900)
    ap.add_argument('--shadow-dir', action='append', default=[])
    a = ap.parse_args()

    windows = []
    for path in sorted(glob.glob(a.glob)):
        w = load_activity(path)
        if w:
            windows.append(w)
    for path in a.shadow_dir:
        w = load_shadow(path)
        if w:
            windows.append(w)
    if not windows:
        raise SystemExit('no activity windows found')

    needed = {r['conditionId'] for w in windows for r in w['buys']}
    lo = min(w['t0'] for w in windows) - a.max_age
    hi = max(w['t1'] for w in windows) + 60
    print(f"loading books for {len(needed):,} conditions "
          f"from {lo}..{hi} ({a.books})")
    books = load_books(needed, lo, hi, a.books)
    print(f"loaded {sum(len(v) for v in books.values()):,} books / {len(books):,} conditions")
    for w in windows:
        fills, missing = match(w, books, a.max_age)
        report(w, fills, missing, a.max_age)


if __name__ == '__main__':
    main()
