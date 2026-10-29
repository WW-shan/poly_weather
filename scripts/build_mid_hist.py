#!/usr/bin/env python3
"""Build a prewarm NO-mid history for shadow --prewarm-mid.

The stable-3h filter needs a sample near now-3h.  A restart normally waits 3h
to rebuild it; this file reconstructs it from the recorded book tape once, so
multiple arms can start immediately.

Run: python3 scripts/build_mid_hist.py --hours 4
"""
import argparse
import collections
import json
import os
import sys
import time

sys_path = os.path.dirname(os.path.abspath(__file__))
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)
import pmlib
import book_tape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT = 'data/state/prewarm_mid_hist.json'


def build_history(rows, cutoff, step):
    """Build only the post-tombstone history segment for each condition.

    The stable-3h gate compares the current book with a sample three hours old.
    Keeping points from before an unquotable gap would let that comparison span
    a cleared book, so a tombstone resets the segment.
    """
    raw = collections.defaultdict(list)

    def row_key(b):
        try:
            ts = float(b.get('ts'))
        except (TypeError, ValueError, OverflowError):
            ts = float('-inf')
        return ts, 1 if b.get('empty') is True else 0

    for b in sorted(rows, key=row_key):
        cond = b.get('cond')
        try:
            ts = int(float(b['ts']))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not cond or ts < cutoff:
            continue
        if b.get('empty') is True:
            raw.pop(cond, None)
            continue
        try:
            mid = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
        except (KeyError, TypeError, ValueError, OverflowError):
            raw.pop(cond, None)
            continue
        raw[cond].append([ts, round(mid, 4)])

    hist = {}
    for cond, values in raw.items():
        values.sort(key=lambda point: point[0])
        keep = []
        for ts, mid in values:
            if not keep or ts - keep[-1][0] >= step:
                keep.append([ts, mid])
        if keep:
            hist[cond] = keep[-24:]
    return hist


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hours', type=float, default=4.0)
    ap.add_argument('--step', type=int, default=600)
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books-file', default=None)
    a = ap.parse_args()
    now = time.time()
    cutoff = now - a.hours * 3600
    conds = {r['conditionId'] for r in json.load(open('data/tape/universe.json'))
             if r.get('conditionId')}
    rows = (b for _source, _lineno, b in book_tape.iter_rows(
                a.books, empty_path=a.empty_books_file, strict=False)
            if b.get('cond') in conds)
    hist = build_history(rows, cutoff, a.step)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    # The watchdog and multiple shadow arms read this file while it is being
    # refreshed.  A truncating write exposes an empty/partial history and can
    # silently disable the stable-3h gate; publish tmp+rename instead.
    pmlib.atomic_write_json(
        a.out, dict(built_at=now, hours=a.hours, hist=hist))
    n = sum(len(v) for v in hist.values())
    print(f'wrote {len(hist):,} conditions / {n:,} points to {a.out} '
          f'({os.path.getsize(a.out) / 1e6:.2f} MB)')


if __name__ == '__main__':
    main()
