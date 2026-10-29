#!/usr/bin/env python3
"""Fetch compact Gamma market-resolution evidence for fixed conditions.

The settlement cache stores winners but is itself a derived input.  Keeping a
small Gamma snapshot lets the final audit compare the cache and closedTime
sidecar with the original API fields instead of only proving that those two
files agree with each other.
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
from fetch_resolution_times import load_conditions
from pmlib import atomic_write_json


PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
GAMMA = 'https://gamma-api.polymarket.com/markets'


def parse_array(value, field):
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f'{field} is not JSON: {value!r}') from exc
        if isinstance(parsed, list):
            return parsed
    raise ValueError(f'{field} is not a JSON list: {value!r}')


def compact_market(row):
    """Keep the resolution fields used by the independent audit."""
    cond = str(row.get('conditionId') or '').strip().lower()
    if not cond:
        raise ValueError('market lacks conditionId')
    return {
        'condition_id': cond,
        'slug': row.get('slug'),
        'closed': row.get('closed'),
        'closed_time': row.get('closedTime'),
        'end_date': row.get('endDate'),
        'outcomes': parse_array(row.get('outcomes'), 'outcomes'),
        'outcome_prices': parse_array(row.get('outcomePrices'),
                                      'outcomePrices'),
        'uma_resolution_status': row.get('umaResolutionStatus'),
    }


def fetch_batch(ids, tries=3, timeout=45):
    query = '&'.join('condition_ids=' + urllib.parse.quote(cond, safe='')
                     for cond in ids)
    url = f'{GAMMA}?{query}&closed=true'
    last_shape = None
    for attempt in range(tries):
        try:
            result = subprocess.run(
                ['curl', '-sS', '--max-time', str(timeout), '-x', PROXY,
                 '-H', 'Accept: application/json', url],
                capture_output=True, text=True, timeout=timeout + 5)
            payload = json.loads(result.stdout) if result.stdout else None
        except Exception as exc:
            payload = None
            last_shape = type(exc).__name__
        if isinstance(payload, list):
            got = {}
            invalid = False
            for row in payload:
                if not isinstance(row, dict):
                    continue
                cond = str(row.get('conditionId') or '').strip().lower()
                if cond not in ids:
                    continue
                try:
                    got[cond] = compact_market(row)
                except Exception:
                    # One malformed market must not abort every other batch.
                    invalid = True
            return (got, [cond for cond in ids if cond not in got],
                    'invalid_market' if invalid else None)
        last_shape = type(payload).__name__
        time.sleep(0.4 * (attempt + 1))
    return {}, list(ids), last_shape


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--conditions-file', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--batch-size', type=int, default=20,
                    help='Gamma returns at most 20 rows; keep this <= 20')
    ap.add_argument('--tries', type=int, default=3)
    a = ap.parse_args()

    conditions = load_conditions(a.conditions_file)
    batch_size = max(1, min(int(a.batch_size), 20))
    batches = [conditions[i:i + batch_size]
               for i in range(0, len(conditions), batch_size)]
    print(f'conditions={len(conditions):,} batches={len(batches):,} '
          f'workers={a.workers}', flush=True)

    markets = {}
    missing = []
    failures = {}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futures = {pool.submit(fetch_batch, batch, a.tries): batch
                   for batch in batches}
        done = 0
        for future in as_completed(futures):
            got, absent, error = future.result()
            overlap = set(got) & set(markets)
            if overlap:
                raise RuntimeError(f'duplicate Gamma conditions: {sorted(overlap)}')
            markets.update(got)
            missing.extend(absent)
            if error:
                failures[error] = failures.get(error, 0) + len(absent)
            done += 1
            if done % 25 == 0 or done == len(batches):
                print(f'  batches {done}/{len(batches)} '
                      f'found={len(markets):,} missing={len(missing):,} '
                      f'{time.time() - t0:.0f}s', flush=True)

    payload = {
        'generated': dt.datetime.now(dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        'source': 'gamma-api.polymarket.com markets',
        'conditions_file': a.conditions_file,
        'conditions': len(conditions),
        'found': len(markets),
        'missing': sorted(set(missing)),
        'failures': failures,
        'markets': dict(sorted(markets.items())),
    }
    atomic_write_json(a.out, payload)
    print(f'wrote {a.out}: found={len(markets):,} missing={len(payload["missing"]):,} '
          f'in {time.time() - t0:.0f}s', flush=True)
    return 0 if not payload['missing'] else 1


if __name__ == '__main__':
    sys.exit(main())
