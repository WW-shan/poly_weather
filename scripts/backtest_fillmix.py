#!/usr/bin/env python3
"""Backtest fill intensity + pairing rate across quoting configs on the tape.

Uses fill_model.run() (print-vs-book replay).  This answers, over DAYS of
already-recorded tape instead of waiting for forward arms:
  - does restricting to tight books raise the pairing rate r?
  - does highest-only raise r vs all-temperature?
  - what does more aggressive price improvement do to fill intensity?

Run: python3 scripts/backtest_fillmix.py [--days 5] [--pair-window 3600]
"""
import os, sys, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm


def load_since(since, amap=None):
    paths = ('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
    prints = [t for t in fm.load_prints(*paths, amap=amap)
              if t.get('ts', 0) >= since]
    books = [b for b in fm.load_books() if b.get('ts', 0) >= since]
    return prints, books


def select_books(books, predicate):
    """Filter numeric rows by metadata while retaining their tombstones."""
    if predicate is None:
        return books
    keep = {
        b['cond'] for b in books
        if b.get('empty') is not True and predicate(b)
    }
    return [b for b in books if b.get('cond') in keep]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=float, default=5.0)
    ap.add_argument('--pair-window', type=int, default=3600)
    a = ap.parse_args()
    now = time.time()
    since = now - a.days * 86400
    t0 = time.time()
    amap = fm.asset_map()
    prints, books = load_since(since, amap=amap)
    print(f"tape: {len(prints):,} prints, {len(books):,} books, {a.days:.1f}d "
          f"(loaded {time.time()-t0:.1f}s)")

    def sub(cond_filter):
        if cond_filter is None:
            return prints, books
        b = select_books(books, cond_filter)
        keep = {x['cond'] for x in b if x.get('empty') is not True}
        p = [x for x in prints if amap.get(x.get('asset'), (None,))[0] in keep]
        return p, b

    highest = lambda x: 'highest-temperature' in (x.get('slug') or '')
    configs = [
        ('all wide .15', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15), None, 1),
        ('all tight .05', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.05), None, 1),
        ('all tight .03', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.03), None, 1),
        ('highest wide .15', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15), highest, 1),
        ('highest tight .05', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.05), highest, 1),
        ('highest wide imp5', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15), highest, 5),
        ('highest y<=0.7', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.70, max_spread=0.15), highest, 1),
        ('highest y<=0.5', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.50, max_spread=0.15), highest, 1),
        ('highest y<=0.3', dict(mid_tol=0.02, min_mid=0.03, max_mid=0.30, max_spread=0.15), highest, 1),
    ]
    cache = {}
    print(f"\n{'config':20s}{'buckets':>8}{'fills':>8}{'f/bkt/h':>9}{'fills/h':>9}{'r_all':>7}{'r_mat':>7}{'n_mat':>7}")
    for name, cfg, filt, tk in configs:
        key = 'highest' if filt else 'all'
        if key not in cache:
            cache[key] = sub(filt)
        p, b = cache[key]
        r = fm.run(ticks=tk, pair_window=a.pair_window, cfg=cfg, prints=p, books=b, amap=amap, since=since)
        if not r:
            print(f"{name:20s}  no data")
            continue
        fills_h = r['fph'] * r['buckets']
        print(f"{name:20s}{r['buckets']:>8}{r['fills']:>8}{r['fph']:>9.3f}{fills_h:>9.1f}"
              f"{r['r']:>7.3f}{r['r_m']:>7.3f}{r['both_m']+r['one_m']:>7}")


if __name__ == '__main__':
    main()
