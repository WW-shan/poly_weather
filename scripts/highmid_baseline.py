#!/usr/bin/env python3
"""Does buying the highest-mid bucket in each event have a settlement edge?

This completes the two-day high-mid clue from FINDINGS 299.  For each complete
weather event and each lead time, select the bucket with the highest YES mid in
[0.10, 0.60), then hold to settlement.  Report:

  * taker at yes_ask
  * passive at max(yes_bid, mid - 1c)   (optimistic maker)
  * passive at yes_bid                 (join-touch maker)

Only books from a single 5-minute event snapshot are used.  Event membership
comes from the complete Gamma cache, not from the live universe.

Run:
  python3 scripts/highmid_baseline.py \
    --start 2026-10-13T12:00:00Z --end 2026-10-22T12:00:00Z \
    --json data/research/end_horizon/highmid_baseline_2026-10-24.json
"""
import argparse
import collections
import datetime as dt
import json
import math
import random
import statistics
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import book_tape
from event_arb_scan import event_key


def epoch(iso):
    return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp()


def parse_epoch(iso):
    try:
        return epoch(iso)
    except Exception:
        return None


def choose_favorite(seen, expected, lo=0.10, hi=0.60, require_all=True):
    """Return (cond, mid, ask, bid) for the highest-mid eligible bucket."""
    if require_all and not all(c in seen for c in expected):
        return None
    if not require_all and len(seen) < 5:
        return None
    best = None
    for cond in (expected if require_all else seen):
        if cond not in seen:
            continue
        b = seen[cond]
        try:
            bid, ask = float(b['yes_bid']), float(b['yes_ask'])
        except (KeyError, TypeError, ValueError):
            return None
        if not (0.0 < bid <= ask < 1.0):
            return None
        mid = (bid + ask) / 2.0
        if lo <= mid < hi and (best is None or mid > best[1]):
            best = (cond, mid, ask, bid)
    return best


def bootstrap(vals, sims=5000, seed=20261024):
    if not vals:
        return None, None
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choice(vals) for _ in vals)
                   for _ in range(sims))
    return means[int(.05 * (len(means) - 1))], means[int(.95 * (len(means) - 1))]


def summarize(rows):
    out = {}
    for lead in sorted({r['lead'] for r in rows}):
        rs = [r for r in rows if r['lead'] == lead]
        if not rs:
            continue
        ev = collections.defaultdict(list)
        for r in rs:
            ev[r['event']].append(r)
        ev_taker = [statistics.mean(x['taker_c'] for x in v) for v in ev.values()]
        p05, p95 = bootstrap(ev_taker)
        days = collections.defaultdict(list)
        for r in rs:
            days[r['day']].append(r['taker_c'])
        out[lead] = dict(
            n=len(rs), events=len(ev), days=len(days),
            win=sum(r['won'] for r in rs) / len(rs),
            avg_mid=statistics.mean(r['mid'] for r in rs),
            avg_ask=statistics.mean(r['ask'] for r in rs),
            taker_c=statistics.mean(r['taker_c'] for r in rs),
            maker_mid_c=statistics.mean(r['maker_mid_c'] for r in rs),
            maker_bid_c=statistics.mean(r['maker_bid_c'] for r in rs),
            taker_event_ci=[p05, p95] if p05 is not None else None,
            positive_days=sum(statistics.mean(v) > 0 for v in days.values()),
            total_days=len(days),
        )
    return out


def scan(books_path, members, outcomes, start, end, leads,
         bucket_s=300, tol=900, require_complete=True, empty_path=None):
    events = {}
    for ev, meta in members.items():
        end_ts = parse_epoch(meta.get('endDate'))
        if end_ts is None:
            continue
        events[ev] = dict(end=end_ts, conds={m['conditionId'] for m in meta['markets']})
    best = {}
    snap = collections.defaultdict(dict)
    cur = None

    def flush(bucket, data):
        if bucket is None:
            return
        t = (bucket + 0.5) * bucket_s
        for ev, seen in data.items():
            meta = events.get(ev)
            if not meta:
                continue
            for lead in leads:
                target = meta['end'] - lead * 3600
                dist = abs(t - target)
                if dist > tol:
                    continue
                fav = choose_favorite(seen, meta['conds'],
                                      require_all=require_complete)
                if fav is None:
                    continue
                cond, mid, ask, bid = fav
                o = outcomes.get(cond)
                if not o:
                    continue
                won = 1 if o.get('yes') else 0
                maker_mid = min(ask, max(bid, mid - 0.01))
                rec = dict(
                    event=ev, lead=lead, ts=round(t, 3), day=dt.datetime.fromtimestamp(
                        meta['end'], dt.timezone.utc).strftime('%Y-%m-%d'),
                    cond=cond, mid=round(mid, 6), ask=round(ask, 6),
                    bid=round(bid, 6), won=won,
                    taker_c=round((won - ask) * 100, 4),
                    maker_mid_c=round((won - maker_mid) * 100, 4),
                    maker_bid_c=round((won - bid) * 100, 4),
                )
                prev = best.get((ev, lead))
                if prev is None or dist < prev[0]:
                    best[(ev, lead)] = (dist, rec)

    for _source, _lineno, b in book_tape.iter_rows(
            books_path, empty_path=empty_path, strict=False):
        ts = int(b.get('ts') or 0)
        if ts < start or ts > end:
            continue
        ev = event_key(b.get('slug'))
        if not ev or ev not in events:
            continue
        bucket = ts // bucket_s
        if cur is None:
            cur = bucket
        if bucket != cur:
            flush(cur, snap)
            snap = collections.defaultdict(dict)
            cur = bucket
        if b.get('empty') is True:
            seen = snap.get(ev)
            if seen is not None:
                seen.pop(b.get('cond'), None)
                if not seen:
                    snap.pop(ev, None)
            continue
        snap[ev][b.get('cond')] = b
    flush(cur, snap)
    return [v[1] for v in best.values()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--members', default='data/research/end_horizon/weather_event_members_1014_1022.json')
    ap.add_argument('--outcomes', default='data/settled_cache.json')
    ap.add_argument('--start', default='2026-10-13T12:00:00Z')
    ap.add_argument('--end', default='2026-10-22T12:00:00Z')
    ap.add_argument('--leads', default='1,3,6,12,24,48')
    ap.add_argument('--tol', type=int, default=900)
    ap.add_argument('--allow-incomplete', action='store_true',
                    help='select among tracked buckets (>=5), not all Gamma buckets')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    cache = json.load(open(a.members, encoding='utf-8'))
    members = cache.get('events') or {}
    outcomes = json.load(open(a.outcomes))
    leads = [float(x) for x in a.leads.split(',') if x.strip()]
    rows = scan(a.books, members, outcomes, epoch(a.start), epoch(a.end),
                leads, tol=a.tol, require_complete=not a.allow_incomplete)
    summary = summarize(rows)
    print(f'events={len(members)} outcomes={len(outcomes)} candidates={len(rows)}')
    print('lead  n   events days  win   avg_mid avg_ask  taker_c  maker_mid_c  maker_bid_c  event95')
    for lead, s in summary.items():
        ci = s['taker_event_ci']
        print(f'{lead:4.0f}h {s["n"]:4d} {s["events"]:7d} {s["days"]:4d} '
              f'{s["win"]:5.1%} {s["avg_mid"]:8.3f} {s["avg_ask"]:7.3f} '
              f'{s["taker_c"]:+8.2f} {s["maker_mid_c"]:+12.2f} '
              f'{s["maker_bid_c"]:+12.2f}  [{ci[0]:+.2f},{ci[1]:+.2f}]'
              if ci else '')
    if a.json:
        json.dump(dict(start=a.start, end=a.end, leads=leads, tol=a.tol,
                       allow_incomplete=a.allow_incomplete,
                       summary=summary, rows=rows), open(a.json, 'w'), indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
