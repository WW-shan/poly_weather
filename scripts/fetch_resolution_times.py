#!/usr/bin/env python3
"""Fetch real market-resolution timestamps from Gamma's ``closedTime``.

``data/settled_cache.json`` stores the final winner but not when it became
known.  Historical replays that use an end-date cutoff therefore need a
separate timestamp sidecar; otherwise a market that ended before the cutoff
but resolved after it is silently booked with future information.

Gamma exposes ``closedTime`` for closed markets.  The API accepts repeated
``condition_ids`` query parameters and returns at most 20 rows per request, so
this tool batches in groups of 20.  A missing timestamp is kept missing; the
replay treats such a winner as unresolved rather than guessing.

Example:
  python3 scripts/fetch_resolution_times.py \
    --conditions-file data/research/end_horizon/allow_5954_universe_hist_20261023T1630Z.json \
    --out data/research/end_horizon/resolution_times_2026-10-26.json
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from pmlib import atomic_write_json


PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
GAMMA = 'https://gamma-api.polymarket.com/markets'


def parse_closed_time(value):
    """Parse Gamma's ``closedTime`` into a UTC epoch, or return None.

    Gamma currently returns strings such as ``2024-05-10 19:20:08+00``.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith('Z'):
            text = text[:-1] + '+00:00'
        parsed = dt.datetime.fromisoformat(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    try:
        return int(parsed.timestamp())
    except (OverflowError, OSError, ValueError):
        return None


def load_conditions(path):
    """Read a JSON list or a wrapper containing ``conditions``/``conds``."""
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        data = data.get('conditions') or data.get('conds') or []
    if not isinstance(data, list):
        raise ValueError('conditions file must contain a list')
    out, seen = [], set()
    for value in data:
        cond = str(value or '').lower()
        if cond and cond not in seen:
            seen.add(cond)
            out.append(cond)
    return out


def fetch_batch(ids, tries=3, timeout=45):
    """Fetch one batch and return (condition -> closedTime, missing ids)."""
    query = '&'.join('condition_ids=' + urllib.parse.quote(cond, safe='')
                     for cond in ids)
    url = f'{GAMMA}?{query}&closed=true'
    for attempt in range(tries):
        try:
            result = subprocess.run(
                ['curl', '-sS', '--max-time', str(timeout), '-x', PROXY,
                 '-H', 'Accept: application/json', url],
                capture_output=True, text=True, timeout=timeout + 5)
            payload = json.loads(result.stdout) if result.stdout else None
        except Exception:
            payload = None
        if isinstance(payload, list):
            got = {}
            for row in payload:
                if not isinstance(row, dict):
                    continue
                cond = str(row.get('conditionId') or '').lower()
                closed = row.get('closedTime')
                if cond in ids and parse_closed_time(closed) is not None:
                    got[cond] = closed
            return got, [cond for cond in ids if cond not in got]
        time.sleep(0.4 * (attempt + 1))
    return {}, list(ids)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--conditions-file', required=True,
                    help='JSON list of condition ids (or {"conditions": [...]})')
    ap.add_argument('--out', required=True)
    ap.add_argument('--settled-cache', default='data/settled_cache.json',
                    help='only retry missing conditions known to have a winner')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--batch-size', type=int, default=20,
                    help='Gamma returns at most 20 rows; keep this <= 20')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--tries', type=int, default=3)
    a = ap.parse_args()

    conditions = load_conditions(a.conditions_file)
    if a.limit:
        conditions = conditions[:a.limit]
    batch_size = max(1, min(int(a.batch_size), 20))
    batches = [conditions[i:i + batch_size]
               for i in range(0, len(conditions), batch_size)]
    print(f'conditions={len(conditions):,} batches={len(batches):,} '
          f'workers={a.workers}', flush=True)

    raw = {}
    failed = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futures = {pool.submit(fetch_batch, batch, a.tries): batch
                   for batch in batches}
        done = 0
        for future in as_completed(futures):
            got, missing = future.result()
            raw.update(got)
            failed.extend(missing)
            done += 1
            if done % 25 == 0 or done == len(batches):
                print(f'  batches {done}/{len(batches)} resolved={len(raw):,} '
                      f'missing={len(failed):,} {time.time() - t0:.0f}s',
                      flush=True)

    # A missing id can simply mean "not closed yet".  Retry individually only
    # when the permanent winner cache says the market did resolve; this avoids
    # thousands of pointless calls for future/open markets.
    settled = {}
    if a.settled_cache and os.path.exists(a.settled_cache):
        with open(a.settled_cache, encoding='utf-8') as fh:
            settled = json.load(fh)
    retry = [cond for cond in failed if cond in settled]
    if retry:
        print(f'retrying {len(retry):,} settled-but-missing conditions one-by-one',
              flush=True)
        with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
            futures = {pool.submit(fetch_batch, [cond], a.tries): cond
                       for cond in retry}
            for future in as_completed(futures):
                got, _missing = future.result()
                raw.update(got)

    times = {}
    bad = []
    for cond, value in raw.items():
        ts = parse_closed_time(value)
        if ts is None:
            bad.append(cond)
        else:
            times[cond] = ts
    missing_settled = sorted(cond for cond in conditions
                             if cond in settled and cond not in times)
    payload = {
        'generated': dt.datetime.now(dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        'source': 'gamma-api.polymarket.com markets.closedTime',
        'conditions_file': a.conditions_file,
        'conditions': len(conditions),
        'resolved': len(times),
        'missing_settled': missing_settled,
        'times': dict(sorted(times.items())),
    }
    atomic_write_json(a.out, payload)
    print(f'wrote {a.out}: resolved={len(times):,} '
          f'missing_settled={len(missing_settled):,} bad={len(bad):,} '
          f'in {time.time() - t0:.0f}s', flush=True)
    return 0 if not missing_settled else 1


if __name__ == '__main__':
    sys.exit(main())
