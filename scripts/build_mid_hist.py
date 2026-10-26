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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT = 'data/state/prewarm_mid_hist.json'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hours', type=float, default=4.0)
    ap.add_argument('--step', type=int, default=600)
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()
    now = time.time()
    cutoff = now - a.hours * 3600
    conds = {r['conditionId'] for r in json.load(open('data/tape/universe.json'))
             if r.get('conditionId')}
    raw = collections.defaultdict(list)
    for line in open('data/tape/books.jsonl'):
        try:
            b = json.loads(line)
        except Exception:
            continue
        if b.get('ts', 0) < cutoff or b.get('cond') not in conds:
            continue
        try:
            mid = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
        except Exception:
            continue
        raw[b['cond']].append([int(b['ts']), round(mid, 4)])
    hist = {}
    for c, rows in raw.items():
        rows.sort()
        keep = []
        for ts, mid in rows:
            if not keep or ts - keep[-1][0] >= a.step:
                keep.append([ts, mid])
        hist[c] = keep[-24:]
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
