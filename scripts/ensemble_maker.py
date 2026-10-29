#!/usr/bin/env python3
"""Maker-only replay for the archived multi-model weather ensemble.

Signals are formed at a fixed lead before market close.  When the ensemble
probability disagrees with the observed YES mid by at least --min-edge, rest a
bid on the side the ensemble favours.  Fills are simulated only from later
trades that reach the bid (direct SELL) or mint the opposite leg (BUY at
>=1-bid).  Inventory is held to the recorded settlement.  This is an upper
bound because queue position is not modelled; use --queue-mult for a stress
test once a configuration is promising.
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import book_tape
from ensemble_forecast import (daily_maxima, bucket_probability, load_conditions,
                               event_date, fetch_city, EVENT_RE, MODELS)
from weather import bucket_bounds

WDIR = 'data/weather'


def epoch(iso):
    return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp()


def price_band(side, px):
    if side == 'yes':
        if px < 0.1: return 'YES<0.10'
        if px < 0.2: return 'YES0.10-0.20'
        if px < 0.3: return 'YES0.20-0.30'
        if px < 0.5: return 'YES0.30-0.50'
        if px < 0.7: return 'YES0.50-0.70'
        return 'YES>=0.70'
    if px < 0.8: return 'NO<0.80'
    if px < 0.9: return 'NO0.80-0.90'
    if px < 0.95: return 'NO0.90-0.95'
    return 'NO>=0.95'


def load_signal_books(signals, max_age=300, path='data/tape/books.jsonl',
                      empty_path=None):
    """Latest live book at or before each signal time, keyed by condition."""
    targets = {s['cond']: s['ts'] for s in signals}
    if not targets:
        return {}
    states = {c: dict(ts=None, book=None, empty=False) for c in targets}
    lo = min(targets.values()) - max_age
    hi = max(targets.values())
    for _, _, b in book_tape.iter_rows(path, empty_path=empty_path,
                                        strict=False):
        c = b.get('cond')
        if c not in targets:
            continue
        try:
            ts = float(b.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        if ts < lo or ts > hi:
            continue
        target = targets[c]
        if ts <= target:
            state = states[c]
            if state['ts'] is None or ts > state['ts']:
                state.update(ts=ts, book=b,
                             empty=b.get('empty') is True)
            elif ts == state['ts'] and b.get('empty') is True:
                state.update(empty=True)

    best = {}
    for c, state in states.items():
        if state['ts'] is None or state['empty']:
            continue
        if targets[c] - state['ts'] <= max_age:
            best[c] = (state['book'].get('ts'), state['book'])
    return best


def load_prints(assets):
    out = collections.defaultdict(list)
    for line in open('data/tape/gt.jsonl', encoding='utf-8'):
        try:
            r = json.loads(line)
        except Exception:
            continue
        asset = r.get('asset')
        if asset not in assets:
            continue
        try:
            out[asset].append((int(r['ts']), r.get('side'), float(r['price']),
                               float(r['size'])))
        except Exception:
            continue
    for rows in out.values():
        rows.sort()
    return out


def first_maker_fill(rows, start, end, own_asset, opposite_asset, bid, size,
                     max_ahead=0.0):
    """First later seller/mint that fills a resting bid."""
    lo = bisect.bisect_left(rows.get(own_asset, []), (start,))
    cands = []
    for ts, side, px, qty in rows.get(own_asset, [])[lo:]:
        if ts > end:
            break
        if side == 'SELL' and px <= bid + 1e-9:
            cands.append((ts, min(size, qty)))
            break
    # A BUY on the opposite token mints the pair at 1 - price.
    lo2 = bisect.bisect_left(rows.get(opposite_asset, []), (start,))
    for ts, side, px, qty in rows.get(opposite_asset, [])[lo2:]:
        if ts > end:
            break
        if side == 'BUY' and px >= 1.0 - bid - 1e-9:
            cands.append((ts, min(size, qty)))
            break
    if not cands:
        return None
    return min(cands, key=lambda x: x[0])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--lo', default='2026-10-13')
    ap.add_argument('--hi', default='2026-10-22')
    ap.add_argument('--lead-hours', type=float, default=24.0)
    ap.add_argument('--forecast-lead', type=int, default=1, choices=(1, 2),
                    help='previous_dayN forecast to use (default 1)')
    ap.add_argument('--mode', default='raw', choices=('raw', 'gauss'))
    ap.add_argument('--sigma', type=float, default=1.0)
    ap.add_argument('--min-edge', type=float, default=0.15)
    ap.add_argument('--improve', type=float, default=0.0,
                    help='dollars above the touch; must stay below the ask')
    ap.add_argument('--size', type=float, default=5.0)
    ap.add_argument('--horizon-hours', type=float, default=12.0)
    ap.add_argument('--book-age', type=float, default=300.0)
    ap.add_argument('--cities', default=None)
    ap.add_argument('--queue-mult', type=float, default=0.0,
                    help='shares already ahead at our price (stress only)')
    ap.add_argument('--json-out', default=None)
    args = ap.parse_args(argv)

    cities = json.load(open(os.path.join(WDIR, 'stations.json'), encoding='utf-8'))
    if args.cities:
        keep = {x.strip() for x in args.cities.split(',') if x.strip()}
        cities = {k: v for k, v in cities.items() if k in keep}
    rows = load_conditions(args.lo, args.hi)
    by_city = collections.defaultdict(list)
    for r in rows:
        m = EVENT_RE.match(r.get('event') or '')
        if m:
            by_city[m.group(2)].append(r)

    payloads = {}
    for name in by_city:
        if name not in cities:
            continue
        try:
            payloads[name] = fetch_city(cities[name], name)
        except Exception as exc:
            print('fetch', name, exc, file=sys.stderr)
    print(f'forecasts {len(payloads)}/{len(by_city)}; conditions {len(rows):,}')

    outcomes = json.load(open('data/settled_cache.json', encoding='utf-8'))
    signals = []
    for name, payload in payloads.items():
        fc = daily_maxima(payload, lead=args.forecast_lead)
        members = collections.defaultdict(list)
        for model, days in fc.items():
            for day, value in days.items():
                members[day].append(value)
        for row in by_city.get(name, []):
            cond = row['conditionId']
            if cond not in outcomes:
                continue
            date = event_date(row.get('event') or '')
            bounds = bucket_bounds(row.get('bucket') or '')
            if not date or not bounds:
                continue
            p = bucket_probability(members.get(date) or [], bounds,
                                   mode=args.mode, sigma=args.sigma)
            if p is None:
                continue
            end = epoch(row['end'])
            signals.append(dict(cond=cond, date=date, event=row.get('event'),
                                bucket=row.get('bucket'), p=p, end=end,
                                ts=end - args.lead_hours * 3600.0,
                                yes=row.get('yes'), no=row.get('no')))

    books = load_signal_books(signals, max_age=args.book_age)
    print(f'books {len(books):,} / signals {len(signals):,}')
    orders = []
    for s in signals:
        hit = books.get(s['cond'])
        if not hit:
            continue
        b = hit[1]
        try:
            yb, ya, nb, na = (float(b['yes_bid']), float(b['yes_ask']),
                              float(b['no_bid']), float(b['no_ask']))
            mid = (yb + ya) / 2.0
        except Exception:
            continue
        edge = s['p'] - mid
        if edge >= args.min_edge:
            side, bid, ask = 'yes', yb, ya
        elif -edge >= args.min_edge:
            side, bid, ask = 'no', nb, na
        else:
            continue
        px = round(bid + args.improve, 4)
        if px >= ask - 1e-9 or px <= 0:
            continue
        s = dict(s)
        s.update(side=side, mid=mid, bid=px, edge=edge,
                 own=s['yes'] if side == 'yes' else s['no'],
                 opp=s['no'] if side == 'yes' else s['yes'],
                 band=price_band(side, px))
        orders.append(s)

    assets = {x['own'] for x in orders} | {x['opp'] for x in orders}
    prints = load_prints(assets)
    print(f'orders {len(orders):,}; print assets {len(prints):,}')
    filled, missed = [], 0
    for s in orders:
        start = s['ts']
        end = min(s['end'], start + args.horizon_hours * 3600.0)
        fill = first_maker_fill(prints, start, end, s['own'], s['opp'],
                                s['bid'], args.size)
        if not fill:
            missed += 1
            continue
        ts, qty = fill
        y = 1.0 if outcomes[s['cond']].get(s['side']) else 0.0
        pnl = qty * (y - s['bid'])
        filled.append(dict(**s, fill_ts=ts, qty=qty, won=y, pnl=pnl))

    def report(label, z):
        if not z:
            return
        sh = sum(x['qty'] for x in z)
        p = sum(x['pnl'] for x in z)
        print(f'{label:16} n={len(z):5d} sh={sh:8,.0f} '
              f'edge={p / sh * 100:+6.2f}c pnl=${p:+8.2f} '
              f'win={sum(x["won"] * x["qty"] for x in z) / sh:.1%}')

    print(f'fills {len(filled):,} missed {missed:,}')
    report('ALL', filled)
    for side in ('yes', 'no'):
        report(side, [x for x in filled if x['side'] == side])
    for band in ('YES0.10-0.20', 'YES0.20-0.30', 'YES0.30-0.50',
                 'YES0.50-0.70', 'NO<0.80', 'NO0.80-0.90',
                 'NO0.90-0.95', 'NO>=0.95'):
        report(band, [x for x in filled if x['band'] == band])
    for day in sorted({x['date'] for x in filled}):
        report(day, [x for x in filled if x['date'] == day])
    if args.json_out:
        json.dump(dict(orders=len(orders), filled=filled), open(args.json_out, 'w'), indent=1)
        print('wrote', args.json_out)


if __name__ == '__main__':
    main()
