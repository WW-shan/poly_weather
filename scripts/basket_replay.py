#!/usr/bin/env python3
"""Replay a full-event NO basket maker with N-way conversion.

The edge is structural: for a mutually exclusive event with N buckets, holding
one NO in every bucket pays N-1 at settlement.  If the sum of passive NO bids
is below N-1, a complete fill locks the difference.  This replay only quotes
events whose complete Gamma market list is known, and converts min(shares)
across all N buckets as soon as every leg has filled.

It is intentionally conservative about fills: --queue consumes the touch depth
recorded at quote time first, and --sticky preserves a price level between
cycles.  Residual (incomplete) baskets are marked/settled separately.

Run: python3 scripts/basket_replay.py --start 2026-10-19T12:00:00Z \
       --end 2026-10-20T12:00:00Z --size 20 --queue --sticky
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pair_shadow_replay as pr
import fill_model as fm


def epoch(s):
    return int(dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())


def settlement_winner(settled, cond):
    """Return a strict two-sided cache row, never a one-sided guess."""
    if not isinstance(settled, dict):
        return None
    row = settled.get(cond)
    if row is None:
        row = settled.get(str(cond).lower())
    return row if pr.definite_winner(row) else None


def settlement_eligible(cond, ended, settled, cutoff, settle_grace=3600.0,
                        resolution_times=None):
    """Whether a strict winner was knowable by ``cutoff``.

    With real closedTime data, that timestamp is authoritative.  Without it,
    endDate plus a conservative grace period is the only causal fallback.
    """
    winner = settlement_winner(settled, cond)
    if winner is None or ended is None:
        return False
    try:
        cutoff = float(cutoff)
        settle_grace = float(settle_grace)
    except (TypeError, ValueError, OverflowError):
        return False
    if not (math.isfinite(cutoff) and math.isfinite(settle_grace)
            and settle_grace >= 0):
        return False
    if resolution_times is not None:
        rt = resolution_times.get(cond, resolution_times.get(str(cond).lower()))
        try:
            return float(rt) <= cutoff
        except (TypeError, ValueError, OverflowError):
            return False
    return float(ended) + settle_grace <= cutoff + 1e-9


def load_resolution_times(path):
    raw = json.load(open(path, encoding='utf-8'))
    if isinstance(raw, dict) and isinstance(raw.get('times'), dict):
        raw = raw['times']
    if not isinstance(raw, dict):
        raise ValueError('resolution-times must be an object')
    out = {}
    for cond, value in raw.items():
        if isinstance(value, dict):
            value = value.get('closed_ts', value.get('ts'))
        try:
            ts = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(ts) and ts > 0:
            out[str(cond).lower()] = ts
    return out


def load_events(keep, ends):
    out = []
    seen = set()
    for path in sorted(glob.glob('data/target_events/*.json')):
        try:
            m = json.load(open(path))
        except Exception:
            continue
        slug = m.get('slug') or ''
        if 'highest-temperature' not in slug:
            continue
        cs = [str(x.get('conditionId') or '').lower()
              for x in (m.get('markets') or [])]
        cs = [c for c in cs if c]
        if len(cs) < 2 or len(set(cs)) != len(cs):
            continue
        if slug in seen or not all(c in keep for c in cs):
            continue
        event_ends = {ends.get(c) for c in cs}
        if len(event_ends) != 1 or None in event_ends:
            continue
        e = event_ends.pop()
        out.append(dict(slug=slug, conds=cs, end=e, n=len(cs)))
        seen.add(slug)
    return out


def apply_book_update(latest, book):
    """Apply one merged tape row without ever retaining a non-quotable tombstone."""
    cond = book.get('cond')
    if not cond:
        return
    if book.get('empty') is True:
        latest.pop(cond, None)
    else:
        latest[cond] = book


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--size', type=float, default=20.0)
    ap.add_argument('--exposure', type=float, default=8000.0)
    ap.add_argument('--improve', type=int, default=0,
                    help='ticks relative to NO bid; 0 is the required basket edge')
    ap.add_argument('--queue', action='store_true')
    ap.add_argument('--sticky', action='store_true')
    ap.add_argument('--min-hours', type=float, default=0.0)
    ap.add_argument('--max-hours', type=float, default=48.0)
    ap.add_argument('--settle-grace', type=float, default=3600.0)
    ap.add_argument('--resolution-times', default=None)
    a = ap.parse_args()
    start, end = epoch(a.start), epoch(a.end)

    tok, vol, tick, ends, keep = pr.load_meta('highest')
    events = load_events(keep, ends)
    books = pr.load_books(start, end, keep)
    amap = fm.asset_map()
    prints = pr.load_prints(start, end, keep, amap)
    print(f'window {a.start}..{a.end}: {len(events)} complete events, '
          f'{len(books):,} books, {len(prints):,} prints')

    by_cond = collections.defaultdict(list)
    for b in books:
        by_cond[b['cond']].append(b)
    for v in by_cond.values():
        v.sort(key=lambda x: x['ts'])
    cts = {c: [b['ts'] for b in v] for c, v in by_cond.items()}

    latest = {}
    bi = pi = 0
    orders = {}
    inv = collections.defaultdict(lambda: dict(sh=0.0, cost=0.0))
    realized = 0.0
    conversion_sh = 0.0
    conversion_n = 0
    conversion_events = collections.Counter()
    buy_cost = buy_sh = 0.0
    fills = 0
    peak_inv = 0.0
    quoted_events = set()

    def event_ready(ev, t):
        if not (ev['end'] > t + 1):
            return False
        hours = (ev['end'] - t) / 3600.0
        if hours < a.min_hours or hours > a.max_hours:
            return False
        for c in ev['conds']:
            b = latest.get(c)
            if not b or t - b['ts'] > 900:
                return False
        return True

    def convert(ev):
        nonlocal realized, conversion_sh, conversion_n
        m = min(inv[c]['sh'] for c in ev['conds'])
        if m <= 1e-9:
            return
        cost = 0.0
        for c in ev['conds']:
            p = inv[c]
            avg = p['cost'] / p['sh'] if p['sh'] else 0.0
            cost += m * avg
            p['sh'] -= m
            p['cost'] -= m * avg
        cash = m * (ev['n'] - 1)
        realized += cash - cost
        conversion_sh += m * ev['n']
        conversion_n += 1
        conversion_events[ev['slug']] += 1

    for t in range(start, end, 30):
        while bi < len(books) and books[bi]['ts'] <= t:
            apply_book_update(latest, books[bi])
            bi += 1
        desired = {}
        for ev in events:
            if not event_ready(ev, t):
                continue
            event_cost = 0.0
            cur = {}
            for c in ev['conds']:
                b = latest.get(c)
                if not b or b.get('empty') is True:
                    break
                tk = float((tick or {}).get(c) or 0.001)
                px = round(float(b['no_bid']) + a.improve * tk, 4)
                px = max(tk, px)
                if px >= float(b['no_ask']) - 1e-9:
                    break
                ahead = (float(b.get('no_bid_sz') or 0.0)
                         if a.queue and px <= float(b['no_bid']) + 1e-9 else 0.0)
                key = (c, px)
                if a.sticky and key in orders:
                    order = orders[key]
                else:
                    order = [px, a.size, ahead, key]
                cur[c] = order
                event_cost += px * a.size
            else:
                inv_cost = sum(p['cost'] for p in inv.values())
                if inv_cost + event_cost <= a.exposure + 1e-9:
                    desired.update(cur)
                    quoted_events.add(ev['slug'])
        if a.sticky:
            orders = desired
        else:
            orders = {}
        while pi < len(prints) and prints[pi]['ts'] < t + 30:
            p = prints[pi]
            pi += 1
            x = amap.get(p.get('asset'))
            if not x:
                continue
            cond, leg = x
            if leg == 'no' and p['side'] == 'SELL':
                order = desired.get(cond)
                hit = order and float(p['price']) <= order[0] + 1e-9
            elif leg == 'yes' and p['side'] == 'BUY':
                order = desired.get(cond)
                hit = order and float(p['price']) >= 1 - order[0] - 1e-9
            else:
                continue
            if not hit:
                continue
            left = float(p['size'])
            if order[2] > 1e-9:
                eaten = min(left, order[2])
                order[2] -= eaten
                left -= eaten
            qty = min(left, order[1], a.size)
            if qty <= 1e-9:
                continue
            cur_cost = sum(p2['cost'] for p2 in inv.values())
            if cur_cost + qty * order[0] > a.exposure + 1e-9:
                continue
            order[1] -= qty
            inv[cond]['sh'] += qty
            inv[cond]['cost'] += qty * order[0]
            buy_cost += qty * order[0]
            buy_sh += qty
            fills += 1
            cur_cost = sum(p2['cost'] for p2 in inv.values())
            peak_inv = max(peak_inv, cur_cost)
        for ev in events:
            if all(inv[c]['sh'] > 1e-9 for c in ev['conds']):
                convert(ev)

    settled = json.load(open('data/settled_cache.json'))
    resolution_times = (load_resolution_times(a.resolution_times)
                        if a.resolution_times else None)
    settle_pnl = mark_pnl = 0.0
    resid_sh = resid_cost = 0.0
    settled_cost = mark_cost = 0.0
    marks = {c: (float(b['no_bid']) + float(b['no_ask'])) / 2.0
             for c, b in latest.items()}
    for c, p in inv.items():
        if p['sh'] <= 1e-9:
            continue
        resid_sh += p['sh']
        resid_cost += p['cost']
        s = settlement_winner(settled, c)
        if s is not None and settlement_eligible(
                c, ends.get(c), settled, end, a.settle_grace,
                resolution_times):
            settled_cost += p['cost']
            settle_pnl += (0.0 if s.get('yes') else p['sh']) - p['cost']
        elif c in marks:
            mark_cost += p['cost']
            mark_pnl += p['sh'] * marks[c] - p['cost']
        else:
            mark_pnl -= p['cost']
    total = realized + settle_pnl + mark_pnl
    print(f'fills={fills:,} buy=${buy_cost:,.0f} sh={buy_sh:,.0f} '
          f'quoted_events={len(quoted_events)} conversions={conversion_n} '
          f'converted_sh={conversion_sh:,.0f}')
    print(f'conversion=${realized:,.0f} settle=${settle_pnl:,.0f} '
          f'mark=${mark_pnl:,.0f} total=${total:,.0f} '
          f'per_buy={total / buy_cost * 100 if buy_cost else 0:+.2f}%')
    print(f'residual={resid_sh:,.0f}sh/${resid_cost:,.0f} '
          f'settle_cov={settled_cost / resid_cost if resid_cost else 0:.1%} '
          f'peak_inv=${peak_inv:,.0f}')
    top = conversion_events.most_common(5)
    for s, n in top:
        print(f'  converted {n:3d}x {s}')


if __name__ == '__main__':
    main()
