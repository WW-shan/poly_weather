#!/usr/bin/env python3
"""Test whether the reference desk's BUY prints are copyable signals.

The experiment is deliberately optimistic: after a target BUY at price p, we
rest a passive bid at the same p, ignore queue position, and fill when any
later SELL print reaches p.  If even this upper-bound copy is negative, the
target's edge is in its own queue/fill selection rather than in the signal.

Run:
  python3 scripts/target_copy_signal.py
  python3 scripts/target_copy_signal.py --matrix
"""
import argparse
import bisect
import collections
import glob
import json
import os


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
DEFAULT_GLOB = 'data/activity_windows/2026-10-1[4-9]_24h.jsonl'


def price_band(side, price):
    if side == 'yes':
        if price < 0.10:
            return 'YES<0.10'
        if price < 0.20:
            return 'YES0.10-0.20'
        if price < 0.30:
            return 'YES0.20-0.30'
        if price < 0.50:
            return 'YES0.30-0.50'
        if price < 0.70:
            return 'YES0.50-0.70'
        return 'YES>=0.70'
    if price < 0.80:
        return 'NO<0.80'
    if price < 0.90:
        return 'NO0.80-0.90'
    if price < 0.95:
        return 'NO0.90-0.95'
    return 'NO>=0.95'


def load_signals(pattern):
    out = []
    for path in sorted(glob.glob(pattern)):
        for line in open(path):
            r = json.loads(line)
            if r.get('type') != 'TRADE' or r.get('side') != 'BUY':
                continue
            if 'highest-temperature' not in (r.get('slug') or ''):
                continue
            try:
                ts = int(r['timestamp'])
                price = float(r['price'])
                size = float(r['size'])
            except Exception:
                continue
            if size <= 0 or price <= 0 or price >= 1 or not r.get('asset'):
                continue
            out.append(dict(ts=ts, asset=r['asset'], cond=r.get('conditionId'),
                            side=(r.get('outcome') or '').lower(), price=price,
                            size=size))
    return out


def load_prints(assets):
    prints = collections.defaultdict(list)
    for line in open('data/tape/gt.jsonl'):
        r = json.loads(line)
        asset = r.get('asset')
        if asset not in assets or (r.get('wallet') or '').lower() == TARGET:
            continue
        try:
            ts = int(r['ts'])
            price = float(r['price'])
            size = float(r['size'])
        except Exception:
            continue
        if size <= 0:
            continue
        prints[asset].append((ts, r.get('side'), price, size))
    for rows in prints.values():
        rows.sort()
    return prints


def first_copy_fill(rows, start, end, price, max_size):
    """First later seller that reaches our bid; None if no fill."""
    lo = bisect.bisect_left(rows, (start,))
    for ts, side, px, size in rows[lo:]:
        if ts > end:
            break
        if side == 'SELL' and px <= price + 1e-9:
            return ts, min(max_size, size)
    return None


def aggregate(signals, prints, settled, delay, horizon, max_size):
    agg = collections.defaultdict(lambda: dict(
        signals=0, target_shares=0.0, target_pnl=0.0, copy_fills=0,
        copy_shares=0.0, copy_pnl=0.0))
    for s in signals:
        outcome = settled.get(s['cond'])
        if outcome is None:
            continue
        payout = 1.0 if outcome.get(s['side']) else 0.0
        row = agg[price_band(s['side'], s['price'])]
        row['signals'] += 1
        row['target_shares'] += s['size']
        row['target_pnl'] += s['size'] * (payout - s['price'])
        fill = first_copy_fill(prints.get(s['asset'], []), s['ts'] + delay,
                               s['ts'] + delay + horizon, s['price'], max_size)
        if fill:
            _, shares = fill
            row['copy_fills'] += 1
            row['copy_shares'] += shares
            row['copy_pnl'] += shares * (payout - s['price'])
    return agg


def print_table(title, agg):
    print(f'\n== {title} ==')
    print('band            signals  target_sh  target_c  copy_fill  copy_sh  copy_c  copy_pnl$')
    for band in ('NO0.80-0.90', 'NO0.90-0.95', 'YES<0.10', 'YES0.10-0.20',
                 'YES0.20-0.30', 'YES0.30-0.50', 'YES0.50-0.70', 'NO<0.80',
                 'NO>=0.95', 'YES>=0.70'):
        row = agg.get(band)
        if not row:
            continue
        tsh = row['target_shares']
        csh = row['copy_shares']
        print(f'{band:15} {row["signals"]:7d} {tsh:10,.0f} '
              f'{row["target_pnl"] / tsh * 100:+8.2f}c '
              f'{row["copy_fills"]:9d} {csh:8,.0f} '
              f'{(row["copy_pnl"] / csh * 100 if csh else 0):+7.2f}c '
              f'{row["copy_pnl"]:+9,.1f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default=DEFAULT_GLOB)
    ap.add_argument('--delay', type=int, default=30)
    ap.add_argument('--horizon', type=int, default=1800)
    ap.add_argument('--size', type=float, default=5.0)
    ap.add_argument('--matrix', action='store_true')
    a = ap.parse_args()

    signals = load_signals(a.glob)
    assets = {s['asset'] for s in signals}
    prints = load_prints(assets)
    settled = json.load(open('data/settled_cache.json'))
    resolved = [s for s in signals if s['cond'] in settled]
    print(f'target BUY signals={len(signals):,}  resolved={len(resolved):,}  '
          f'assets={len(assets):,}')

    agg = aggregate(resolved, prints, settled, a.delay, a.horizon, a.size)
    print_table(f'delay={a.delay}s horizon={a.horizon}s copy_size={a.size:g}',
                agg)
    if a.matrix:
        for delay in (30, 60, 300):
            for horizon in (1800, 7200, 21600):
                agg = aggregate(resolved, prints, settled, delay, horizon, a.size)
                total_pnl = sum(x['copy_pnl'] for x in agg.values())
                total_sh = sum(x['copy_shares'] for x in agg.values())
                print(f'matrix delay={delay:3d}s horizon={horizon:5d}s '
                      f'copy_sh={total_sh:8,.0f} '
                      f'edge={(total_pnl / total_sh * 100 if total_sh else 0):+6.2f}c '
                      f'pnl=${total_pnl:+8,.1f}')


if __name__ == '__main__':
    main()
