#!/usr/bin/env python3
"""Continuously snapshot the weather-market edge surface.

Usage:  python3 scripts/watch.py --interval 300 --count 288
        (5-min snapshots for 24h -> builds the time series a backtest needs)

Each snapshot records, for every quoted temperature bucket, the two-sided
spread (= the maker merge edge). From the series we can measure how often a
bucket is quotable, how the edge decays toward resolution, and how much size
is realistically available.
"""
import sys, os, time, json, argparse, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scan import scan

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--interval', type=int, default=300, help='seconds between snapshots')
    ap.add_argument('--count', type=int, default=1, help='number of snapshots (0 = forever)')
    a = ap.parse_args()
    i = 0
    while a.count == 0 or i < a.count:
        t0 = time.time()
        try:
            snap, path, n_ev, n_mkt, n_book = scan(force=True)
            sp = [b['spread'] for b in snap['buckets']]
            print(f"[{time.strftime('%H:%M:%S')}] {path}  events {n_ev}  "
                  f"markets {n_mkt}  books {n_book}  buckets {len(sp)}  "
                  f"median spread {st.median(sp)*100:.2f}%" if sp else "no buckets",
                  flush=True)
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] ERROR {e}", flush=True)
        i += 1
        if a.count and i >= a.count: break
        time.sleep(max(1, a.interval - (time.time() - t0)))

if __name__ == '__main__':
    main()
