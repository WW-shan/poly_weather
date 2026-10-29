#!/usr/bin/env python3
"""Rebuild data/tape/universe.json as the union of recent snapshots (repair).

Recorder/sweeper used to blindly overwrite the universe with whatever gamma's
(occasionally partial) event paging returned, so one unlucky refresh silently
evicted live markets -- 2026-10-14 17:13 CST: 728 -> 348 buckets, with 138/197
held shadow conditions outside the new set.  merge_universe() stops that from
now on; this tool repairs a universe.json that was ALREADY clobbered, by
unioning every snapshot from the last `--hours` in universe_hist.jsonl (each
line's `rows` carries the full universe at that time) with the current file.
Expiry still applies: rows whose endDate has passed are dropped.

  python3 scripts/rebuild_universe.py                  # dry run: report only
  python3 scripts/rebuild_universe.py --apply          # atomic write
"""
import sys, os, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import atomic_write_json
from recorder import merge_universe, load_disk_universe

HIST = 'data/tape/universe_hist.jsonl'
UNI = 'data/tape/universe.json'

def collect(hist=HIST, uni=UNI, hours=12, now=None):
    """Union of: current universe + all hist snapshots inside the window.
    Returns (merged_rows, rows_before, n_snapshots)."""
    now = time.time() if now is None else now
    merged = load_disk_universe(uni)
    before = len(merged)
    snaps = []
    try:
        for ln in open(hist):
            try:
                d = json.loads(ln)
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            try:
                ts = float(d.get('ts'))
            except (TypeError, ValueError, OverflowError):
                continue
            if not (ts > 0 and now - ts <= hours * 3600):
                continue
            rows = d.get('rows')
            if not isinstance(rows, list):
                continue
            snaps.append(rows)
    except FileNotFoundError:
        pass
    for rows in snaps:
        merged = merge_universe(merged, rows, now=now)
    return merged, before, len(snaps)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hist', default=HIST)
    ap.add_argument('--universe', default=UNI)
    ap.add_argument('--hours', type=float, default=12)
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    merged, before, n = collect(a.hist, a.universe, a.hours)
    print(f"snapshots in window: {n}; current {before} -> merged {len(merged)} rows")
    if not a.apply:
        print("dry run (no write); pass --apply to commit")
        return
    atomic_write_json(a.universe, merged)
    print(f"wrote {a.universe}")

if __name__ == '__main__':
    main()
