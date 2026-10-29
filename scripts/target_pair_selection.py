#!/usr/bin/env python3
"""Describe the target desk's pair-selection and completion features.

The study joins target activity windows to the frozen order-book tape.  It is
descriptive: no trading gate is fitted here.  The output is intended to answer
which first-leg conditions the target completes cheaply, and why 6-12h
completion behaves differently from faster or slower completion.

Run:
  python3 scripts/target_pair_selection.py \
    --glob 'data/activity_windows/2026-10-1[4-9]_24h.jsonl' \
    --glob 'data/activity_windows/2026-10-2[0-2]_24h.jsonl'
"""
import argparse
import bisect
import collections
import datetime as dt
import glob
import json
import math
import os
import statistics
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import pmlib
import book_tape
import target_first_leg as tfl


def _f(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def epoch_iso(value):
    if not value:
        return None
    try:
        text = str(value).replace('Z', '+00:00')
        parsed = dt.datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def parse_end_from_slug(slug):
    """Fallback end for daily highest-temperature slugs.

    The authoritative universe carries ``end``; this fallback is only used
    when a target condition is absent from both universe snapshots.  Daily
    temperature markets resolve at 12:00Z on the named date.
    """
    months = {name.lower(): i for i, name in enumerate(
        ('January', 'February', 'March', 'April', 'May', 'June', 'July',
         'August', 'September', 'October', 'November', 'December'), 1)}
    parts = (slug or '').lower().split('-on-')
    if len(parts) != 2:
        return None
    tail = parts[1].split('-')
    if len(tail) < 3:
        return None
    month = months.get(tail[0])
    try:
        day = int(tail[1])
        year = int(tail[2])
    except ValueError:
        return None
    if not month:
        return None
    try:
        return dt.datetime(year, month, day, 12, tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return None


def load_universe(paths):
    meta = {}
    event_buckets = collections.defaultdict(set)
    for path in paths:
        if not path or not os.path.exists(path):
            continue
        doc = pmlib.load_json_strict(path)
        rows = doc.get('rows') if isinstance(doc, dict) else doc
        if not isinstance(rows, list):
            raise ValueError(f'{path}: universe document has no row list')
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f'{path}: universe row is not an object')
            slug = str(row.get('slug') or '')
            event = str(row.get('event') or '')
            if 'highest-temperature' not in slug and 'highest temperature' not in event.lower():
                continue
            cond = str(row.get('conditionId') or '').lower()
            if not cond:
                continue
            end = row.get('end')
            meta[cond] = dict(
                event=event or slug.rsplit('-on-', 1)[0],
                bucket=str(row.get('bucket') or ''),
                slug=slug,
                end=end,
                end_ts=epoch_iso(end) if end else None,
                yes=str(row.get('yes') or ''),
                no=str(row.get('no') or ''),
            )
            event_buckets.setdefault(meta[cond]['event'], set()).add(cond)
    counts = {event: len(conds) for event, conds in event_buckets.items()}
    return meta, counts


def load_universe_history(path, meta, event_buckets):
    """Add conditions from the append-only universe snapshot tape.

    The current and old universe files only cover a small active set.  The
    historical tape carries the daily temperature buckets that the target
    actually traded, including conditions that had already left the active
    snapshot by the time the frozen tape was cut.
    """
    if not path or not os.path.exists(path):
        return 0
    added = 0
    for lineno, doc in pmlib.iter_jsonl(path, strict=True,
                                        require_object=True):
        rows = doc.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{path}:{lineno}: universe snapshot has no rows')
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: universe row is not an object')
            slug = str(row.get('slug') or '')
            event = str(row.get('event') or '')
            if 'highest-temperature' not in slug and 'highest temperature' not in event.lower():
                continue
            cond = str(row.get('conditionId') or '').lower()
            if not cond:
                continue
            end = row.get('end')
            meta[cond] = dict(
                event=event or slug.rsplit('-on-', 1)[0],
                bucket=str(row.get('bucket') or ''),
                slug=slug,
                end=end,
                end_ts=epoch_iso(end) if end else None,
                yes=str(row.get('yes') or ''),
                no=str(row.get('no') or ''),
            )
            event_buckets.setdefault(meta[cond]['event'], set()).add(cond)
            added += 1
    return added


def load_activity(patterns):
    files = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))
    files = sorted({p for p in files if os.path.getsize(p) > 0})
    by_cond = collections.defaultdict(lambda: dict(
        title='', event_slug='', buys=[], merge_shares=0.0))
    seen = set()
    for path in files:
        for line in open(path, encoding='utf-8'):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            cond = row.get('conditionId')
            typ = row.get('type')
            if not cond or typ not in ('TRADE', 'MERGE'):
                continue
            title = row.get('title') or ''
            if not tfl.is_highest(title):
                continue
            key = (typ, row.get('timestamp'), row.get('transactionHash'),
                   cond, row.get('asset'), row.get('outcome'), row.get('side'),
                   row.get('price'), row.get('size'))
            if key in seen:
                continue
            seen.add(key)
            rec = by_cond[cond]
            rec['title'] = title
            rec['event_slug'] = row.get('eventSlug') or rec['event_slug']
            if typ == 'MERGE':
                rec['merge_shares'] += _f(row.get('size'))
                continue
            if row.get('side') != 'BUY':
                continue
            side = (row.get('outcome') or '').lower()
            price, size = _f(row.get('price')), _f(row.get('size'))
            if side in ('yes', 'no') and price > 0 and size > 0:
                rec['buys'].append(dict(
                    ts=int(_f(row.get('timestamp'))), side=side,
                    price=price, size=size))
    return files, by_cond


def build_record(cond, rec, meta, event_counts, winner, event_target_n):
    buys = sorted(rec['buys'], key=lambda x: x['ts'])
    if not buys:
        return None
    first = buys[0]
    second = next((x for x in buys if x['side'] != first['side']), None)
    yes_sh = sum(x['size'] for x in buys if x['side'] == 'yes')
    no_sh = sum(x['size'] for x in buys if x['side'] == 'no')
    yes_cost = sum(x['size'] * x['price'] for x in buys if x['side'] == 'yes')
    no_cost = sum(x['size'] * x['price'] for x in buys if x['side'] == 'no')
    yes_avg = yes_cost / yes_sh if yes_sh else 0.0
    no_avg = no_cost / no_sh if no_sh else 0.0
    merged = min(rec['merge_shares'], yes_sh, no_sh)
    resid_yes = yes_sh - merged
    resid_no = no_sh - merged
    lock = merged * (1.0 - yes_avg - no_avg)
    resid_yes_pnl = (resid_yes * ((1.0 if winner == 'yes' else 0.0) - yes_avg)
                     if resid_yes else 0.0)
    resid_no_pnl = (resid_no * ((0.0 if winner == 'yes' else 1.0) - no_avg)
                    if resid_no else 0.0)
    m = meta.get(cond, {})
    end_ts = m.get('end_ts')
    if end_ts is None:
        end_ts = parse_end_from_slug(rec.get('event_slug') or m.get('slug'))
    hours_to_end = ((end_ts - first['ts']) / 3600.0
                    if end_ts is not None else None)
    event = m.get('event') or rec.get('event_slug') or ''
    return dict(
        cond=cond, title=rec['title'], event=event,
        bucket=m.get('bucket') or '',
        winner=winner,
        first_side=first['side'], first_ts=first['ts'],
        first_price=first['price'], first_size=first['size'],
        second_side=(second['side'] if second else None),
        second_ts=(second['ts'] if second else None),
        second_price=(second['price'] if second else None),
        second_size=(second['size'] if second else None),
        delay_h=((second['ts'] - first['ts']) / 3600.0 if second else None),
        yes_shares=yes_sh, no_shares=no_sh,
        yes_avg=yes_avg, no_avg=no_avg,
        pair_cost=(yes_avg + no_avg if yes_sh and no_sh else None),
        merged=merged, pair_lock=lock,
        residual=resid_yes_pnl + resid_no_pnl,
        total=lock + resid_yes_pnl + resid_no_pnl,
        both_sides=bool(yes_sh and no_sh),
        hours_to_end=hours_to_end,
        event_bucket_count=(event_counts.get(event)
                            or event_target_n.get(event)),
        target_event_n=event_target_n.get(event),
    )


def book_features(book, side, trade_price, trade_ts):
    if not isinstance(book, dict):
        return None
    bid = _f(book.get(f'{side}_bid'), None)
    ask = _f(book.get(f'{side}_ask'), None)
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        return None
    mid = (bid + ask) / 2.0
    return dict(
        book_ts=int(book.get('ts') or 0),
        book_age_s=max(0.0, float(trade_ts) - float(book.get('ts') or 0)),
        side=side, bid=bid, ask=ask, mid=mid, spread=ask - bid,
        bid_sz=_f(book.get(f'{side}_bid_sz'), None),
        ask_sz=_f(book.get(f'{side}_ask_sz'), None),
        yes_bid=_f(book.get('yes_bid'), None),
        yes_ask=_f(book.get('yes_ask'), None),
        no_bid=_f(book.get('no_bid'), None),
        no_ask=_f(book.get('no_ask'), None),
        price_minus_mid=trade_price - mid,
        price_minus_bid=trade_price - bid,
        price_minus_ask=trade_price - ask,
    )


def attach_books(rows, books_path, max_age=300.0, empty_path=None):
    """Attach the last book at/before each leg to every row.

    The frozen tape is append-ordered.  A decreasing timestamp is a data
    error, not something to silently sort away.  The two-pointer pass keeps
    memory bounded even though the tape is >1 GiB.
    """
    events = []
    for row in rows:
        if row.get('first_ts') is not None:
            events.append((row['first_ts'], row, 'first'))
        if row.get('second_ts') is not None:
            events.append((row['second_ts'], row, 'second'))
    events.sort(key=lambda x: (x[0], x[2]))
    if not events:
        return dict(events=0, attached=0, stale=0)
    max_ts = max(e[0] for e in events)
    last = {}
    ei = 0
    prev_book_ts = None
    attached = stale = 0
    for source, lineno, book in book_tape.iter_rows(
            books_path, empty_path=empty_path, strict=True):
        ts = int(_f(book.get('ts'), 0))
        if ts <= 0:
            raise ValueError(f'{source}:{lineno}: invalid book timestamp')
        if prev_book_ts is not None and ts < prev_book_ts:
            raise ValueError(f'{source}:{lineno}: book timestamps decrease')
        prev_book_ts = ts
        while ei < len(events) and events[ei][0] < ts:
            _attach_one(events[ei], last, max_age)
            ei += 1
        cond = str(book.get('cond') or '').lower()
        if cond:
            if book.get('empty') is True:
                last.pop(cond, None)
            else:
                last[cond] = book
        if ts > max_ts and ei >= len(events):
            break
    while ei < len(events):
        _attach_one(events[ei], last, max_age)
        ei += 1
    for row in rows:
        for kind, side_key, price_key in (
                ('first', 'first_side', 'first_price'),
                ('second', 'second_side', 'second_price')):
            feat = row.get(f'{kind}_book')
            if feat is None:
                continue
            if feat.get('book_age_s', max_age + 1) > max_age:
                row[f'{kind}_book'] = None
                stale += 1
            else:
                attached += 1
    return dict(events=len(events), attached=attached, stale=stale)


def _attach_one(event, last, max_age):
    ts, row, kind = event
    side_key = 'first_side' if kind == 'first' else 'second_side'
    price_key = 'first_price' if kind == 'first' else 'second_price'
    side = row.get(side_key)
    price = row.get(price_key)
    if not side or price is None:
        return
    book = last.get(row['cond'])
    if book is None:
        return
    feat = book_features(book, side, price, ts)
    if feat is not None:
        row[f'{kind}_book'] = feat


def price_band(price):
    for lo, hi in ((0.0, 0.05), (0.05, 0.10), (0.10, 0.20),
                   (0.20, 0.30), (0.30, 0.50), (0.50, 0.70),
                   (0.70, 0.80), (0.80, 0.90), (0.90, 0.95), (0.95, 1.01)):
        if lo <= price < hi:
            return f'{lo:.2f}-{hi:.2f}'
    return 'outside'


def hours_band(hours):
    if hours is None:
        return 'unknown'
    for lo, hi in ((0, 6), (6, 12), (12, 24), (24, 48), (48, 72), (72, 10**9)):
        if lo <= hours < hi:
            return f'{lo:g}-{hi:g}h' if hi < 10**9 else f'{lo:g}h+'
    return 'unknown'


def delay_bucket(hours):
    if hours is None:
        return 'no-second-leg'
    if hours < 0.25:
        return '0-15m'
    if hours < 1.0:
        return '15m-1h'
    if hours < 3.0:
        return '1-3h'
    if hours < 6.0:
        return '3-6h'
    if hours < 12.0:
        return '6-12h'
    return '12h+'


def bucket_count_band(n):
    if n is None:
        return 'unknown'
    if n <= 5:
        return '<=5'
    if n <= 10:
        return '6-10'
    if n <= 15:
        return '11-15'
    return '16+'


def _median(values):
    vals = [v for v in values if v is not None and math.isfinite(float(v))]
    return statistics.median(vals) if vals else None


def summarize(rows):
    paired = [r for r in rows if r['both_sides']]
    shares = sum(r['yes_shares'] + r['no_shares'] for r in rows)
    total = sum(r['total'] for r in rows)
    pcs = [r['pair_cost'] for r in paired if r['pair_cost'] is not None]
    feats = [r for r in rows if r.get('first_book')]
    return dict(
        n=len(rows), paired=len(paired),
        completion=(len(paired) / len(rows) if rows else 0.0),
        shares=shares, total=total,
        edge_c=(total / shares * 100.0 if shares else 0.0),
        pair_lock=sum(r['pair_lock'] for r in rows),
        residual=sum(r['residual'] for r in rows),
        merged_pct=(sum(1 for r in paired if r['merged'] > 0) / len(paired)
                    if paired else 0.0),
        pair_cost_median=_median(pcs),
        pair_cost_le_1=(sum(p <= 1.0 for p in pcs) / len(pcs) if pcs else 0.0),
        yes_first=(sum(1 for r in rows if r['first_side'] == 'yes') / len(rows)
                   if rows else 0.0),
        book_cov=(len(feats) / len(rows) if rows else 0.0),
        first_price=_median([r['first_price'] for r in rows]),
        first_mid=_median([r['first_book']['mid'] for r in feats]),
        price_minus_mid=_median([r['first_book']['price_minus_mid'] for r in feats]),
        first_spread=_median([r['first_book']['spread'] for r in feats]),
        first_depth=_median([
            (r['first_book']['bid_sz'] if r['first_price'] <= r['first_book']['mid']
             else r['first_book']['ask_sz']) for r in feats]),
        hours_to_end=_median([r['hours_to_end'] for r in rows]),
        bucket_count=_median([r['event_bucket_count'] for r in rows]),
        delay_h=_median([r['delay_h'] for r in paired]),
    )


def grouped(rows, key):
    out = collections.defaultdict(list)
    for row in rows:
        out[key(row)].append(row)
    return out


def print_group_table(title, groups):
    print(f'\n== {title} ==')
    print(f"{'group':26}{'n':>6}{'comp':>7}{'shares':>10}{'total$':>10}"
          f"{'edge_c':>8}{'lock$':>9}{'resid$':>9}{'pc_med':>8}{'pc<=1':>7}")
    for name in sorted(groups):
        s = summarize(groups[name])
        pc = f'{s["pair_cost_median"]:.4f}' if s['pair_cost_median'] is not None else '-'
        print(f'{name:26}{s["n"]:6d}{s["completion"]:7.1%}{s["shares"]:10,.0f}'
              f'{s["total"]:+10,.1f}{s["edge_c"]:+8.2f}{s["pair_lock"]:+9,.1f}'
              f'{s["residual"]:+9,.1f}{pc:>8}{s["pair_cost_le_1"]:7.1%}')


def print_feature_table(title, groups):
    print(f'\n== {title} ==')
    print(f"{'group':26}{'n':>6}{'book':>7}{'price':>8}{'mid':>8}"
          f"{'px-mid':>9}{'spread':>8}{'depth':>10}{'hours':>8}{'buckets':>8}")
    for name in sorted(groups):
        s = summarize(groups[name])
        def fmt(v, f='.3f'):
            return format(v, f) if v is not None else '-'
        print(f'{name:26}{s["n"]:6d}{s["book_cov"]:7.1%}'
              f'{fmt(s["first_price"]):>8}{fmt(s["first_mid"]):>8}'
              f'{fmt(s["price_minus_mid"], "+.3f"):>9}'
              f'{fmt(s["first_spread"]):>8}{fmt(s["first_depth"], ".0f"):>10}'
              f'{fmt(s["hours_to_end"], ".1f"):>8}'
              f'{fmt(s["bucket_count"], ".1f"):>8}')


def execution_style(rows):
    out = collections.defaultdict(collections.Counter)
    for row in rows:
        b = row.get('first_book')
        if not b:
            continue
        tol = 1e-6
        if row['first_price'] <= b['bid'] + tol:
            style = 'at-or-inside-bid'
        elif row['first_price'] >= b['ask'] - tol:
            style = 'at-or-above-ask'
        else:
            style = 'inside-spread'
        out[(row['first_side'], row['both_sides'])][style] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None)
    ap.add_argument('--books', default='data/research/_frozen/tape_20261025T1850Z/books.jsonl')
    ap.add_argument('--universe', action='append', default=None)
    ap.add_argument('--universe-hist',
                    default='data/research/_frozen/tape_20261025T1850Z/universe_hist.jsonl')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--max-book-age', type=float, default=300.0)
    ap.add_argument('--json', default=None)
    args = ap.parse_args()
    patterns = args.glob or [
        'data/activity_windows/2026-10-1[4-9]_24h.jsonl',
        'data/activity_windows/2026-10-2[0-2]_24h.jsonl',
    ]
    universe_paths = args.universe or [
        'data/research/_frozen/tape_20261025T1850Z/universe.json',
        'data/research/_frozen/tape_20261025T1850Z/universe_old.json',
    ]
    meta, _ = load_universe(universe_paths)
    hist_added = load_universe_history(
        args.universe_hist, meta, collections.defaultdict(set))
    event_buckets = collections.defaultdict(set)
    for cond, info in meta.items():
        event_buckets[info['event']].add(cond)
    event_counts = {event: len(conds) for event, conds in event_buckets.items()}
    files, by_cond = load_activity(patterns)
    outcomes = tfl.load_outcomes(args.settled, args.closed)
    event_target_n = collections.Counter()
    for cond, rec in by_cond.items():
        event = meta.get(cond, {}).get('event') or rec.get('event_slug') or ''
        if event:
            event_target_n[event] += 1
    rows = []
    unresolved = 0
    for cond, rec in by_cond.items():
        winner = outcomes.get(str(cond).lower())
        if winner is None:
            unresolved += 1
            continue
        event = meta.get(cond, {}).get('event') or rec.get('event_slug') or ''
        row = build_record(cond, rec, meta, event_counts, winner,
                           event_target_n)
        if row:
            rows.append(row)
    if not rows:
        raise SystemExit('no resolved highest-temperature activity records')
    book_stats = attach_books(rows, args.books, args.max_book_age)
    paired = [r for r in rows if r['both_sides']]
    print(f'files={len(files)} conditions={len(by_cond):,} resolved={len(rows):,} '
          f'unresolved={unresolved:,} paired={len(paired):,} '
          f'hist_meta_rows={hist_added:,} '
          f'book_events={book_stats["events"]:,} attached={book_stats["attached"]:,} '
          f'stale={book_stats["stale"]:,}')
    print_group_table('by first side (all)', grouped(rows, lambda r: r['first_side']))
    print_group_table('by first side (paired)', grouped(
        paired, lambda r: r['first_side']))
    print_group_table('paired by pair cost', grouped(
        paired, lambda r: 'pc<=1' if r['pair_cost'] is not None and r['pair_cost'] <= 1.0 else 'pc>1'))
    print_group_table('paired by completion delay', grouped(
        paired, lambda r: delay_bucket(r['delay_h'])))
    print_group_table('paired by first side + delay', grouped(
        paired, lambda r: f'{r["first_side"]} {delay_bucket(r["delay_h"])}'))
    print_group_table('paired by hours to end', grouped(
        paired, lambda r: hours_band(r['hours_to_end'])))
    print_group_table('paired by event bucket count', grouped(
        paired, lambda r: bucket_count_band(r['event_bucket_count'])))
    print_group_table('paired by first price', grouped(
        paired, lambda r: f'{r["first_side"]} {price_band(r["first_price"])}'))
    print_feature_table('first-leg features by pair cost', grouped(
        paired, lambda r: 'pc<=1' if r['pair_cost'] is not None and r['pair_cost'] <= 1.0 else 'pc>1'))
    print_feature_table('first-leg features by delay', grouped(
        paired, lambda r: delay_bucket(r['delay_h'])))
    print('\n== first-leg execution style ==')
    style = execution_style(rows)
    print(f"{'side':6}{'paired':8}{'at/inside bid':>15}{'inside spread':>15}{'at/above ask':>15}")
    for (side, both), counts in sorted(style.items()):
        n = sum(counts.values())
        print(f'{side:6}{str(both):8}{counts["at-or-inside-bid"] / n:15.1%}'
              f'{counts["inside-spread"] / n:15.1%}'
              f'{counts["at-or-above-ask"] / n:15.1%}')
    if args.json:
        payload = dict(
            files=files, unresolved=unresolved,
            book_stats=book_stats,
            all=summarize(rows),
            paired=summarize(paired),
            by_first_side={k: summarize(v) for k, v in grouped(
                rows, lambda r: r['first_side']).items()},
            by_pair_cost={k: summarize(v) for k, v in grouped(
                paired, lambda r: 'pc<=1' if r['pair_cost'] is not None and r['pair_cost'] <= 1.0 else 'pc>1').items()},
            by_delay={k: summarize(v) for k, v in grouped(
                paired, lambda r: delay_bucket(r['delay_h'])).items()},
            by_hours={k: summarize(v) for k, v in grouped(
                paired, lambda r: hours_band(r['hours_to_end'])).items()},
            by_bucket_count={k: summarize(v) for k, v in grouped(
                paired, lambda r: bucket_count_band(r['event_bucket_count'])).items()},
            rows=rows,
        )
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, indent=1)
            fh.write('\n')
        print(f'\n-> {args.json}')


if __name__ == '__main__':
    main()
