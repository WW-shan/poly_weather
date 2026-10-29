#!/usr/bin/env python3
"""Scan recorded weather books for structural arbitrage.

Checks two independent opportunities:

1. exhaustive event: buy one YES in every bucket.  Exactly one pays $1, so
   profit = 1 - sum(yes_ask), limited by the smallest top-of-book ask size.
2. same condition: buy YES and NO together and merge.  Profit =
   1 - yes_ask - no_ask, limited by the smaller ask size.

The scan uses 5-minute buckets and requires every known bucket in an event to
have a book in that bucket.  That avoids false positives from a missing bucket.
It is a discovery tool, not an execution model: a positive result still needs
timestamp-level replay, fees and queue/latency checks.

Run:
  python3 scripts/event_arb_scan.py --start 2026-10-14T00:00:00Z \
      --end 2026-10-22T12:00:00Z --json data/research/end_horizon/event_arb_2026-10-24.json
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import re

import book_tape


EVENT_RE = re.compile(r'^(.*?-on-[a-z]+-\d+-\d{4})')


def epoch(iso):
    return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp()


def event_key(slug):
    """City-date event prefix shared by all temperature buckets."""
    m = EVENT_RE.match(slug or '')
    return m.group(1) if m else None


def load_members(paths):
    """event -> set(conditionId) from all universe snapshots."""
    out = collections.defaultdict(set)
    for path in paths:
        for line in open(path, encoding='utf-8'):
            try:
                d = json.loads(line)
            except Exception:
                continue
            rows = d.get('rows') if isinstance(d, dict) else d
            if not isinstance(rows, list):
                continue
            for row in rows:
                ev, cond = row.get('event'), row.get('conditionId')
                if ev and cond and ('temperature' in ev):
                    out[ev].add(cond)
    return out


def load_event_cache(directory):
    """event -> complete condition set from cached Gamma event JSONs."""
    out = {}
    if os.path.isfile(directory):
        try:
            d = json.load(open(directory, encoding='utf-8'))
        except Exception:
            return out
        for event, meta in (d.get('events') or {}).items():
            conds = {m.get('conditionId') for m in (meta.get('markets') or [])
                     if m.get('conditionId')}
            if len(conds) >= 5:
                out[event] = conds
        return out
    for path in sorted(glob.glob(os.path.join(directory, '*.json'))):
        try:
            d = json.load(open(path, encoding='utf-8'))
        except Exception:
            continue
        event = d.get('slug')
        conds = {m.get('conditionId') for m in (d.get('markets') or [])
                 if m.get('conditionId')}
        if event and len(conds) >= 5:
            out[event] = conds
    return out


def evaluate_event(seen, expected, fee=0.0, min_size=0.01):
    """Return bundle economics for one event snapshot, or None if incomplete."""
    if len(seen) != len(expected) or not all(c in seen for c in expected):
        return None
    rows = [seen[c] for c in expected]
    try:
        yes_ask = sum(float(r['yes_ask']) for r in rows)
        no_ask = sum(float(r['no_ask']) for r in rows)
        yes_sz = min(float(r.get('yes_ask_sz') or 0) for r in rows)
        no_sz = min(float(r.get('no_ask_sz') or 0) for r in rows)
    except (KeyError, TypeError, ValueError):
        return None
    if yes_sz < min_size or no_sz < min_size:
        return None
    n = len(rows)
    return dict(
        n=n,
        yes_cost=yes_ask,
        no_cost=no_ask,
        yes_edge=1.0 - yes_ask - n * fee,
        no_edge=(n - 1.0) - no_ask - n * fee,
        yes_size=yes_sz,
        no_size=no_sz,
    )


def add_candidate(store, key, event, ts, stats, side):
    edge, size = stats[f'{side}_edge'], stats[f'{side}_size']
    gross = edge * size
    old = store.get(key)
    rec = dict(event=event, ts=ts, side=side, edge_c=round(edge * 100, 3),
               size=round(size, 3), gross=round(gross, 2),
               n=stats['n'], cost=round(stats[f'{side}_cost'], 6))
    if old is None or gross > old['gross']:
        store[key] = rec


def scan(books_path, members, start, end, bucket_s=300, fee=0.0,
         min_size=0.01, edge_min=0.0, strict_events=None,
         empty_path=None):
    """Stream books and return aggregate + best candidates."""
    summary = dict(books=0, in_range=0, events=0, snapshots=0, complete=0,
                   yes_positive=0, no_positive=0, pair_positive=0,
                   yes_gross=0.0, no_gross=0.0, pair_gross=0.0,
                   yes_share=0.0, no_share=0.0, pair_share=0.0)
    best = {}
    cur_bucket = None
    snap = collections.defaultdict(dict)
    last_ts = 0
    out_of_order = 0

    def flush(bucket, data):
        if bucket is None:
            return
        ts = (bucket + 1) * bucket_s
        summary['snapshots'] += len(data)
        for ev, seen in data.items():
            if strict_events is not None and ev not in strict_events:
                continue
            expected = members.get(ev) or set()
            if len(expected) < 5:
                continue
            st = evaluate_event(seen, expected, fee=fee, min_size=min_size)
            if st is None:
                continue
            summary['complete'] += 1
            if st['yes_edge'] > edge_min:
                summary['yes_positive'] += 1
                summary['yes_gross'] += st['yes_edge'] * st['yes_size']
                summary['yes_share'] += st['yes_size'] * st['n']
                add_candidate(best, ('yes', ev), ev, ts, st, 'yes')
            if st['no_edge'] > edge_min:
                summary['no_positive'] += 1
                summary['no_gross'] += st['no_edge'] * st['no_size']
                summary['no_share'] += st['no_size'] * st['n']
                add_candidate(best, ('no', ev), ev, ts, st, 'no')

    for _source, _lineno, b in book_tape.iter_rows(
            books_path, empty_path=empty_path, strict=False):
        summary['books'] += 1
        ts = int(b.get('ts') or 0)
        if ts < start or ts > end:
            continue
        ev = event_key(b.get('slug'))
        if not ev or ev not in members:
            continue
        summary['in_range'] += 1
        if ts < last_ts:
            out_of_order += 1
        last_ts = ts
        if b.get('empty') is True:
            bucket = ts // bucket_s
            if cur_bucket is None:
                cur_bucket = bucket
            elif bucket != cur_bucket:
                flush(cur_bucket, snap)
                snap = collections.defaultdict(dict)
                cur_bucket = bucket
            seen = snap.get(ev)
            if seen is not None:
                seen.pop(b.get('cond'), None)
                if not seen:
                    snap.pop(ev, None)
            continue
        try:
            ya, na = float(b['yes_ask']), float(b['no_ask'])
            ysz, nsz = float(b.get('yes_ask_sz') or 0), float(b.get('no_ask_sz') or 0)
        except (KeyError, TypeError, ValueError):
            continue
        pair_edge = 1.0 - ya - na - 2.0 * fee
        pair_size = min(ysz, nsz)
        if pair_edge > edge_min and pair_size >= min_size:
            summary['pair_positive'] += 1
            summary['pair_gross'] += pair_edge * pair_size
            summary['pair_share'] += pair_size
            rec = dict(event=ev, ts=ts, side='pair',
                       edge_c=round(pair_edge * 100, 3),
                       size=round(pair_size, 3),
                       gross=round(pair_edge * pair_size, 2),
                       n=2, cost=round(ya + na, 6))
            key = ('pair', b.get('cond'))
            old = best.get(key)
            if old is None or rec['gross'] > old['gross']:
                best[key] = rec
        bucket = ts // bucket_s
        if cur_bucket is None:
            cur_bucket = bucket
        if bucket != cur_bucket:
            flush(cur_bucket, snap)
            snap = collections.defaultdict(dict)
            cur_bucket = bucket
        snap[ev][b.get('cond')] = b
    flush(cur_bucket, snap)
    summary['events'] = len(members)
    summary['out_of_order'] = out_of_order
    top = sorted(best.values(), key=lambda x: x['gross'], reverse=True)[:20]
    return summary, top


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--universes', nargs='+', default=[
        'data/tape/universe.json', 'data/tape/universe_hist.jsonl'])
    ap.add_argument('--event-cache', default=None,
                    help='directory of complete Gamma event JSONs (target_events)')
    ap.add_argument('--strict-cache', action='store_true',
                    help='only evaluate events present in --event-cache')
    ap.add_argument('--start', default='2026-10-14T00:00:00Z')
    ap.add_argument('--end', default='2026-10-22T12:00:00Z')
    ap.add_argument('--bucket', type=int, default=300)
    ap.add_argument('--fee-c', type=float, default=0.0,
                    help='per-share fee in cents, subtracted from each bundle edge')
    ap.add_argument('--min-size', type=float, default=0.01)
    ap.add_argument('--edge-c', type=float, default=0.0,
                    help='minimum edge in cents to record')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    members = load_members(a.universes)
    strict = None
    if a.event_cache:
        cached = load_event_cache(a.event_cache)
        members.update(cached)
        if a.strict_cache:
            strict = set(cached)
        print(f'event cache: {len(cached):,} complete events')
    s, top = scan(a.books, members, epoch(a.start), epoch(a.end),
                  bucket_s=a.bucket, fee=a.fee_c / 100.0,
                  min_size=a.min_size, edge_min=a.edge_c / 100.0,
                  strict_events=strict)
    print(f"books={s['books']:,} in-range={s['in_range']:,} "
          f"events={s['events']:,} out-of-order={s['out_of_order']:,}")
    print(f"5m event snapshots={s['snapshots']:,} complete={s['complete']:,}")
    print(f"  YES bundle positive={s['yes_positive']:,} gross=${s['yes_gross']:.2f} "
          f"shares={s['yes_share']:.1f}")
    print(f"  NO  bundle positive={s['no_positive']:,} gross=${s['no_gross']:.2f} "
          f"shares={s['no_share']:.1f}")
    print(f"  same-cond pair positive={s['pair_positive']:,} gross=${s['pair_gross']:.2f} "
          f"shares={s['pair_share']:.1f}")
    for r in top:
        print(f"  {r['side']:4} {r['event']} ts={r['ts']} "
              f"edge={r['edge_c']:+.3f}c size={r['size']:.2f} gross=${r['gross']:.2f}")
    if a.json:
        json.dump(dict(start=a.start, end=a.end, bucket=a.bucket,
                       fee_c=a.fee_c, min_size=a.min_size,
                       edge_c=a.edge_c, event_cache=a.event_cache,
                       strict_cache=a.strict_cache, summary=s, top=top),
                  open(a.json, 'w'), indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
