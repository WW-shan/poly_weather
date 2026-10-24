#!/usr/bin/env python3
"""Fetch one contiguous window of the target wallet's activity.

Example (the local SOCKS proxy is required because direct Polymarket is blocked):
  ALL_PROXY=socks5h://127.0.0.1:10808 \
    python3 scripts/fetch_activity_window.py \
    --end 2026-10-20T12:00:00Z --hours 24 --out data/activity_windows/2026-10-20_24h.jsonl
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import time

USER = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
BASE = ('https://data-api.polymarket.com/activity?user=' + USER +
        '&limit=500&end=')
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')


def fetch(end, tries=4):
    last = None
    for attempt in range(tries):
        p = subprocess.run(['curl', '-sS', '--max-time', '30', '-x', PROXY,
                            BASE + str(end)],
                           capture_output=True, text=True)
        if p.returncode == 0 and p.stdout.strip():
            try:
                rows = json.loads(p.stdout)
                if isinstance(rows, list):
                    return rows
                last = rows
            except Exception as exc:
                last = str(exc)
        else:
            last = p.stderr.strip()
        time.sleep(1 + attempt)
    raise RuntimeError(f'fetch {end} failed: {last}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--end', required=True, help='ISO UTC end, inclusive')
    ap.add_argument('--hours', type=float, default=24.0)
    ap.add_argument('--out', required=True)
    ap.add_argument('--pages', type=int, default=80)
    a = ap.parse_args()
    end = int(dt.datetime.strptime(a.end, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())
    floor = end - int(a.hours * 3600)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    seen, rows = set(), []
    cur = end
    for page in range(a.pages):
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
        print(f'{page + 1}: {len(batch)} rows; oldest={oldest} '
              f'({(end - oldest) / 3600:.2f}h back)', flush=True)
        if oldest <= floor:
            break
        cur = oldest - 1 if oldest >= cur else oldest
        if len(batch) < 500:
            break
        time.sleep(0.12)
    rows = [r for r in rows if floor <= int(r['timestamp']) <= end]
    rows.sort(key=lambda r: r['timestamp'])
    with open(a.out, 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(',', ':')) + '\n')
    print(f'wrote {len(rows)} rows to {a.out}', flush=True)


if __name__ == '__main__':
    main()
