#!/usr/bin/env python3
"""Fetch short, contiguous samples of the target wallet's activity history.

The full 7-month activity feed is roughly 2M rows, which is unnecessary for
regime comparison.  This script samples a few 2-3 hour windows per month so we
can compare trade side/size/price structure without pretending the sample is
complete history.

Requires the local SOCKS proxy (the direct Polymarket route is usually blocked):
  ALL_PROXY=socks5h://127.0.0.1:10808 python3 scripts/fetch_activity_samples.py
"""
import datetime as dt
import json
import os
import subprocess
import sys
import time

USER = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'activity_samples')
BASE = ('https://data-api.polymarket.com/activity?user=' + USER +
        '&limit=500&end=')


def fetch(end, tries=4):
    url = BASE + str(end)
    last = None
    for attempt in range(tries):
        p = subprocess.run(['curl', '-sS', '--max-time', '25', url],
                           capture_output=True, text=True)
        if p.returncode == 0 and p.stdout.strip():
            try:
                rows = json.loads(p.stdout)
                if isinstance(rows, list):
                    return rows
                last = rows
            except Exception as e:
                last = str(e)
        else:
            last = p.stderr.strip()
        time.sleep(1 + attempt)
    raise RuntimeError(f'fetch {end} failed: {last}')


def sample(key, end, pages=3):
    path = os.path.join(OUT, key + '.jsonl')
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        n = sum(1 for _ in open(path))
        print(f'{key}: cached {n} rows', flush=True)
        return
    seen, rows = set(), []
    cur = end
    for page in range(pages):
        batch = fetch(cur)
        if not batch:
            break
        for r in batch:
            k = (r.get('transactionHash'), r.get('timestamp'), r.get('type'),
                 r.get('asset'), r.get('size'), r.get('price'))
            if k in seen:
                continue
            seen.add(k)
            rows.append(r)
        oldest = min(int(r['timestamp']) for r in batch)
        print(f'{key}: page {page + 1} {len(batch)} rows -> {oldest}', flush=True)
        if oldest >= cur:
            cur -= 1
        else:
            cur = oldest
        if len(batch) < 500:
            break
        time.sleep(0.15)
    rows.sort(key=lambda r: r.get('timestamp', 0))
    with open(path, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, separators=(',', ':')) + '\n')
    print(f'{key}: wrote {len(rows)} rows', flush=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    days = []
    for month in range(5, 11):
        for day in ((5, 15, 25) if month < 10 else (5, 12, 20)):
            days.append((month, day))
    for month, day in days:
        t = dt.datetime(2026, month, day, 12, tzinfo=dt.timezone.utc)
        key = t.strftime('%Y-%m-%d')
        sample(key, int(t.timestamp()), pages=3)


if __name__ == '__main__':
    main()
