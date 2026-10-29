#!/usr/bin/env python3
"""Cache complete temperature-event bucket sets from Gamma for a date range.

The recorder only subscribes to conditions with live volume, so universe
snapshots can miss low-liquidity buckets.  Arbitrage accounting must never
assume a six-bucket event is exhaustive when Gamma says it has eleven.  This
tool fetches the authoritative closed-event membership once and writes a
compact JSON cache.

Run:
  python3 scripts/cache_weather_events.py \
    --start 2026-10-13T12:00:00Z --end 2026-10-23T13:00:00Z \
    --out data/research/end_horizon/weather_event_members_1014_1022.json
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import atomic_write_json, fetch


TEMP_RE = re.compile(r'^(highest|lowest)-temperature-in-')
BASE = ('https://gamma-api.polymarket.com/events?tag_slug=weather&closed=true'
        '&limit=100&offset={off}&end_date_min={start}&end_date_max={end}'
        '&order=endDate&ascending=true')


def compact(event):
    markets = []
    for i, market in enumerate(event.get('markets') or []):
        cond = market.get('conditionId')
        if not cond:
            continue
        markets.append(dict(idx=i, title=market.get('groupItemTitle') or market.get('title'),
                            conditionId=cond.lower()))
    if len(markets) < 5:
        return None
    return dict(title=event.get('title'), endDate=event.get('endDate'),
                markets=markets)


def collect(start, end, max_pages=80, timeout=40):
    events, seen, pages = {}, set(), 0
    for page in range(max_pages):
        off = page * 100
        url = BASE.format(off=off, start=start, end=end)
        rows = fetch(url, force=True, timeout=timeout, ttl=86400)
        pages += 1
        if rows is None:
            raise RuntimeError(f'event page fetch failed at offset {off}')
        if not isinstance(rows, list):
            raise RuntimeError(
                f'event page returned {type(rows).__name__} at offset {off}')
        if not rows:
            break
        for event in rows:
            slug = event.get('slug') or ''
            if not TEMP_RE.match(slug) or slug in seen:
                continue
            rec = compact(event)
            if rec:
                seen.add(slug)
                events[slug] = rec
        print(f'page {page + 1}: fetched {len(rows)} events, '
              f'temperature events={len(events)}', flush=True)
        if len(rows) < 100:
            break
    else:
        raise RuntimeError(
            f'event pagination reached max pages ({max_pages}); result is truncated')
    return dict(start=start, end=end, fetched_pages=pages, complete=True,
                event_count=len(events), events=events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--max-pages', type=int, default=80)
    ap.add_argument('--timeout', type=int, default=40)
    a = ap.parse_args()
    payload = collect(a.start, a.end, max_pages=a.max_pages, timeout=a.timeout)
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    atomic_write_json(a.out, payload)
    print(f'wrote {a.out}: {payload["event_count"]} events, '
          f'{payload["fetched_pages"]} pages')


if __name__ == '__main__':
    main()
