#!/usr/bin/env python3
"""Conservative queue lower bound for the 24-48h low-band NO sleeve.

The model is intentionally pessimistic: a print must first consume the
recorded touch depth, and we can take at most ``--size-cap`` of the remainder.
Queue decay between book snapshots is ignored.  This is a capacity bound, not
a fill replay.

The original one-off analysis was not saved as code; this script preserves the
exact rule so the pre-registered sleeve can be reproduced:

  python3 scripts/low_band_queue_lower.py \
    --price-lo 0.80 --price-hi 0.85 \
    --out data/research/end_horizon/low24_48_8085_repro_2026-10-24.txt
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import os
import sqlite3
import book_tape


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def epoch(value):
    return int(dt.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())


def load_event_info(path, family='highest-temperature'):
    data = json.load(open(path))
    info = {}
    for name, event in (data.get('events') or {}).items():
        if not name.startswith(family):
            continue
        end = epoch(event['endDate'])
        for market in event.get('markets') or []:
            if market.get('conditionId'):
                info[market['conditionId']] = (name, end)
    return info


def load_tokens(path):
    con = sqlite3.connect(path)
    try:
        return {token: (cond, leg) for token, cond, leg in con.execute(
            'select token, cond, leg from tokens')}
    finally:
        con.close()


def queue_fill_size(print_size, touch_depth, size_cap=20.0):
    """Shares available after the existing touch queue, capped by our order."""
    return max(0.0, min(float(size_cap), float(print_size) - float(touch_depth)))


def size_bucket(shares):
    if shares < 5:
        return '<5'
    if shares < 10:
        return '5-10'
    if shares < 20:
        return '10-20'
    if shares < 50:
        return '20-50'
    return '50+'


def load_prints(path, start, end, event_info, outcomes, tokens,
                price_lo, price_hi, family='highest-temperature'):
    """Load distinct prints that could cross our NO bid in the target band."""
    prints = []
    needed = set()
    seen = set()
    for line in open(path, errors='ignore'):
        try:
            row = json.loads(line)
        except Exception:
            continue
        ts = int(row.get('ts') or 0)
        if not (start <= ts < end):
            continue
        cond = row.get('cond')
        info = event_info.get(cond)
        if not info:
            continue
        if not (24 <= (info[1] - ts) / 3600.0 < 48):
            continue
        token = tokens.get(row.get('asset'))
        if not token:
            continue
        price = float(row.get('price') or 0)
        size = float(row.get('size') or 0)
        if size <= 0:
            continue
        leg, side = token[1], row.get('side')
        if leg == 'no' and side == 'SELL':
            no_price, channel = price, 'direct'
        elif leg == 'yes' and side == 'BUY':
            no_price, channel = 1.0 - price, 'mint'
        else:
            continue
        if not (price_lo <= no_price < price_hi):
            continue
        key = (ts, cond, row.get('asset'), price, size, side,
               row.get('wallet'))
        if key in seen:
            continue
        seen.add(key)
        needed.add(cond)
        settled = cond in outcomes
        prints.append(dict(
            ts=ts, cond=cond, event=info[0], px=no_price, size=size,
            win=(0.0 if bool(outcomes[cond][0]) else 1.0) if settled else None,
            settled=settled, channel=channel, end=info[1]))
    return prints, needed


def load_books(path, needed, empty_path=None):
    series = collections.defaultdict(list)
    for _source, _lineno, book in book_tape.iter_rows(
            path, empty_path=empty_path, strict=False):
        cond = book.get('cond')
        if cond not in needed:
            continue
        try:
            ts = int(float(book['ts']))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if book.get('empty') is True:
            # Explicit non-numeric sentinel: it ends the quotable segment but
            # remains in the series so lookups cannot fall back across it.
            series[cond].append((ts, None, None, None, None))
            continue
        try:
            series[cond].append((
                ts, float(book['no_bid']),
                float(book['no_bid_sz']), float(book['no_ask']),
                float(book['no_ask_sz'])))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    for rows in series.values():
        rows.sort(key=lambda row: row[0])
    return series


def last_book(series, cond, ts, max_age):
    rows = series.get(cond) or []
    if not rows:
        return None
    idx = bisect.bisect_right([row[0] for row in rows], ts) - 1
    if idx < 0:
        return None
    row = rows[idx]
    if any(value is None for value in row[1:]):
        return None
    if ts - row[0] > max_age:
        return None
    return row


def evaluate(prints, series, start, days, size_cap=20.0,
             max_spread=0.04, max_depth=100.0, book_age=300, allow=None):
    fills = []
    all_conditions = set()
    settled_conditions = set()
    all_shares = 0.0
    settled_shares = 0.0
    for row in prints:
        book = last_book(series, row['cond'], row['ts'], book_age)
        if not book:
            continue
        spread = max(0.0, book[3] - book[1])
        depth = book[2]
        if not (spread < max_spread and depth < max_depth):
            continue
        shares = queue_fill_size(row['size'], depth, size_cap)
        if shares <= 0:
            continue
        all_conditions.add(row['cond'])
        all_shares += shares
        if not row.get('settled', True):
            continue
        settled_conditions.add(row['cond'])
        settled_shares += shares
        fills.append(dict(
            ts=row['ts'], cond=row['cond'], event=row['event'],
            px=row['px'], shares=shares, win=row['win'],
            channel=row['channel'], pnl=shares * (row['win'] - row['px']),
            cost=shares * row['px'], end=row['end']))

    by_size = collections.defaultdict(lambda: [0, 0.0, 0.0])
    by_channel = collections.defaultdict(lambda: [0, 0.0, 0.0])
    event_pnl = collections.defaultdict(float)
    event_cost = collections.defaultdict(float)
    windows = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for fill in fills:
        bucket = size_bucket(fill['shares'])
        for acc, key in ((by_size, bucket), (by_channel, fill['channel'])):
            row = acc[key]
            row[0] += 1
            row[1] += fill['shares']
            row[2] += fill['pnl']
        event_pnl[fill['event']] += fill['pnl']
        event_cost[fill['event']] += fill['cost']
        idx = int((fill['ts'] - start) // 86400)
        row = windows[idx]
        row[0] += 1
        row[1] += fill['shares']
        row[2] += fill['pnl']

    total = dict(
        n=len(fills),
        shares=sum(x['shares'] for x in fills),
        cost=sum(x['cost'] for x in fills),
        pnl=sum(x['pnl'] for x in fills))
    total['shares_per_day'] = total['shares'] / days if days else 0.0
    total['edge_c'] = (total['pnl'] / total['shares'] * 100.0
                       if total['shares'] else 0.0)

    # Maximum capital held at once, using event end as the release time.
    events = []
    for idx, fill in enumerate(fills):
        events.append((fill['ts'], fill['cost']))
        info = fill.get('end')
        if info:
            events.append((info, -fill['cost']))
    max_open = 0.0
    running = 0.0
    for _, delta in sorted(events, key=lambda row: (row[0], row[1] >= 0)):
        running += delta
        max_open = max(max_open, running)

    vals = sorted(event_pnl.values(), reverse=True)
    event_total = sum(vals)
    coverage = dict(
        all_shares=all_shares, settled_shares=settled_shares,
        share_coverage=(settled_shares / all_shares if all_shares else 0.0),
        all_conditions=len(all_conditions),
        settled_conditions=len(settled_conditions),
        condition_coverage=(len(settled_conditions) / len(all_conditions)
                            if all_conditions else 0.0))
    result = dict(
        total=total, by_size=dict(by_size), by_channel=dict(by_channel),
        windows=dict(windows), event_pnl=dict(event_pnl),
        event_cost=dict(event_cost), max_open_cost=max_open,
        max_event_cost=max(event_cost.values()) if event_cost else 0.0,
        events=len(event_pnl),
        top1=(vals[0] / event_total if event_total and vals else 0.0),
        top5=(sum(vals[:5]) / event_total if event_total else 0.0),
        negative_events=sum(value < 0 for value in vals),
        coverage=coverage)
    if allow is not None:
        in_allow = [f for f in fills if f['cond'] in allow]
        out_allow = [f for f in fills if f['cond'] not in allow]
        result['allow_filter'] = dict(
            allow_conditions=len(allow),
            in_allow=summarize_fills(in_allow),
            out_allow=summarize_fills(out_allow),
            share_coverage=(sum(f['shares'] for f in in_allow) /
                            total['shares'] if total['shares'] else 0.0))
    return result


def summarize_fills(fills):
    fills = list(fills)
    if not fills:
        return dict(fills=0, shares=0.0, pnl=0.0, edge_c=None)
    shares = sum(f['shares'] for f in fills)
    pnl = sum(f['pnl'] for f in fills)
    return dict(fills=len(fills), shares=shares, pnl=pnl,
                edge_c=(pnl / shares * 100.0 if shares else None))


def print_report(result, days, title):
    print(title)
    print('assumption: fill min(cap, print_size - touch_depth) only when '
          'print > depth; ignores queue decay between snapshots')
    for key, row in sorted(result['by_size'].items()):
        n, shares, pnl = row
        print(f'all    {key:6} n={n:5d} shares={shares:8.1f} '
              f'shares/day={shares / days:7.1f} '
              f'edge={pnl / shares * 100 if shares else 0:+6.2f}c '
              f'pnl={pnl:7.2f}')
    for key, row in sorted(result['by_channel'].items()):
        n, shares, pnl = row
        print(f'{key:6} all    n={n:5d} shares={shares:8.1f} '
              f'shares/day={shares / days:7.1f} '
              f'edge={pnl / shares * 100 if shares else 0:+6.2f}c '
              f'pnl={pnl:7.2f}')
    total = result['total']
    print(f'TOTAL n={total["n"]} shares={total["shares"]:.1f} '
          f'shares/day={total["shares_per_day"]:.1f} '
          f'pnl={total["pnl"]:.2f} edge={total["edge_c"]:+.2f}c')
    print(f'events={result["events"]} top1={result["top1"]:.1%} '
          f'top5={result["top5"]:.1%} '
          f'neg_events={result["negative_events"]}')
    print(f'max_open_cost={result["max_open_cost"]:.2f} '
          f'max_event_cost={result["max_event_cost"]:.2f}')
    coverage = result['coverage']
    print(f'coverage shares={coverage["share_coverage"]:.1%} '
          f'conditions={coverage["condition_coverage"]:.1%} '
          f'({coverage["settled_conditions"]}/{coverage["all_conditions"]})')
    if 'allow_filter' in result:
        af = result['allow_filter']
        inside = af['in_allow']
        print(f'allow-list conditions={af["allow_conditions"]:,} '
              f'shares={inside["shares"]:.1f} '
              f'({af["share_coverage"]:.1%}) pnl=${inside["pnl"]:.2f} '
              f'edge={inside["edge_c"] if inside["edge_c"] is not None else 0.0:+.2f}c')
    print('window pnl:', [round(result['windows'][i][2], 2)
                          for i in sorted(result['windows'])])
    print('positive windows:', sum(row[2] > 0 for row in
                                   result['windows'].values()),
          '/', len(result['windows']))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default='2026-10-14T12:00:00Z')
    ap.add_argument('--end', default='2026-10-22T12:00:00Z')
    ap.add_argument('--price-lo', type=float, default=0.80)
    ap.add_argument('--price-hi', type=float, default=0.90)
    ap.add_argument('--size-cap', type=float, default=20.0)
    ap.add_argument('--max-spread', type=float, default=0.04)
    ap.add_argument('--max-depth', type=float, default=100.0)
    ap.add_argument('--book-age', type=int, default=300)
    ap.add_argument('--members',
                    default='data/research/end_horizon/weather_event_members_1014_1022.json')
    ap.add_argument('--asset-index', default='data/tape/asset_index.sqlite')
    ap.add_argument('--prints', default='data/tape/gt.jsonl')
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books-file', default=None)
    ap.add_argument('--allow-file', default=None,
                    help='optional point-in-time condition allow-list JSON')
    ap.add_argument('--json', default=None)
    args = ap.parse_args(argv)

    import target_activity_econ as tae

    start, end = epoch(args.start), epoch(args.end)
    days = (end - start) / 86400.0
    info = load_event_info(args.members)
    outcomes = tae.load_outcomes()
    tokens = load_tokens(args.asset_index)
    prints, needed = load_prints(
        args.prints, start, end, info, outcomes, tokens,
        args.price_lo, args.price_hi)
    series = load_books(args.books, needed,
                        empty_path=args.empty_books_file)
    allow = set(json.load(open(args.allow_file))) if args.allow_file else None
    result = evaluate(
        prints, series, start, days, args.size_cap, args.max_spread,
        args.max_depth, args.book_age, allow=allow)
    print_report(result, days,
                 f'low-band {args.price_lo:.2f}-{args.price_hi:.2f} '
                 f'24-48h conservative queue lower bound')
    if args.json:
        result['metadata'] = dict(
            start=args.start, end=args.end, days=days,
            price_lo=args.price_lo, price_hi=args.price_hi,
            size_cap=args.size_cap, max_spread=args.max_spread,
            max_depth=args.max_depth, book_age=args.book_age,
            settled_cache_mtime=os.path.getmtime('data/settled_cache.json'))
        with open(args.json, 'w') as fh:
            json.dump(result, fh, indent=1)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
