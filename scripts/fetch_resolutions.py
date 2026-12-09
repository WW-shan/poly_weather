#!/usr/bin/env python3
"""Backfill settled_cache.json for markets whose end date has passed.

This deliberately avoids pmlib.resolved_winner's per-call cache writes: with
many workers that races on the JSON file.  Results are merged once at the end.

Example:
  python3 scripts/fetch_resolutions.py --family highest \
    --cutoff 2026-10-22T12:00:00Z --workers 8
"""
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import atomic_write_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')


def family_match(slug, family):
    if family == 'highest':
        return 'highest-temperature' in slug
    if family == 'lowest':
        return 'lowest-temperature' in slug
    if family == 'temperature':
        return ('highest-temperature' in slug) or ('lowest-temperature' in slug)
    if family == 'weather':
        return any(x in slug for x in ('highest-temperature', 'lowest-temperature',
                                       'precipitation', 'snow'))
    if family == 'all':
        return True
    raise ValueError(family)


def parse_market(d):
    """Definite winner from a CLOB market payload, else None.

    Closed-but-unresolved markets report winner=false on BOTH tokens and must
    never be cached as a resolution.  Neither must an open market.
    """
    if not isinstance(d, dict) or not d.get('closed'):
        return None
    win = {}
    for t in d.get('tokens') or []:
        if 'winner' in t:
            win[str(t.get('outcome', '')).lower()] = bool(t['winner'])
    if 'yes' in win and 'no' in win and win['yes'] != win['no']:
        return win
    return None


def market_status(d):
    if not isinstance(d, dict):
        return 'error'
    return 'resolved' if parse_market(d) else 'unresolved'


def fetch_winner(cond, tries=2):
    url = 'https://clob.polymarket.com/markets/' + cond
    status = 'error'
    for attempt in range(tries):
        try:
            r = subprocess.run(
                ['curl', '-sSL', '--max-time', '15', '-x', PROXY,
                 '-H', 'Accept: application/json', url],
                capture_output=True, text=True, timeout=20)
        except (subprocess.TimeoutExpired, OSError):
            status = 'error'
            time.sleep(0.4 * (attempt + 1))
            continue
        try:
            d = json.loads(r.stdout)
        except Exception:
            d = None
        status = market_status(d)
        if status == 'resolved':
            return cond, parse_market(d), status
        if status == 'unresolved':
            return cond, None, status
        time.sleep(0.4 * (attempt + 1))
    return cond, None, status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--family', default='highest',
                    choices=('highest', 'lowest', 'temperature', 'weather', 'all'))
    ap.add_argument('--cutoff', required=True,
                    help='ISO UTC; only markets with end <= cutoff are fetched')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--cache', default='data/settled_cache.json')
    a = ap.parse_args()

    ends = {}
    for line in open('data/tape/universe_hist.jsonl'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        for r in d.get('rows', []):
            cond, end, slug = r.get('conditionId'), r.get('end'), r.get('slug') or ''
            if cond and end and end <= a.cutoff and family_match(slug, a.family):
                ends[cond] = end
    cache = json.load(open(a.cache)) if os.path.exists(a.cache) else {}
    missing = [c for c in ends if c not in cache]
    print(f'family={a.family} due={len(ends):,} cached={len(ends) - len(missing):,} '
          f'todo={len(missing):,}', flush=True)
    todo = missing
    if a.limit:
        todo = todo[:a.limit]

    got, failed, unresolved = {}, [], []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(fetch_winner, c): c for c in todo}
        done = 0
        for fut in as_completed(futs):
            cond, win, status = fut.result()
            done += 1
            if win:
                got[cond] = win
            elif status == 'unresolved':
                unresolved.append(cond)
            else:
                failed.append(cond)
            if done % 200 == 0:
                print(f'  {done}/{len(todo)} resolved={len(got)} '
                      f'unresolved={len(unresolved)} failed={len(failed)} '
                      f'{time.time() - t0:.0f}s', flush=True)

    # Re-read at commit time so a concurrent shadow settlement is not clobbered
    # by the snapshot loaded before the long fetch pass.
    latest = json.load(open(a.cache)) if os.path.exists(a.cache) else {}
    merged = dict(latest)
    merged.update(got)
    # Unique tmp + replace: two resolution refreshers must never share a tmp
    # path and publish a half-written cache.
    atomic_write_json(a.cache, merged)
    print(f'added={len(got):,} unresolved={len(unresolved):,} '
          f'failed={len(failed):,} cache={len(merged):,} '
          f'in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
