#!/usr/bin/env python3
"""Long-horizon regime analysis of the reference weather desk.

Separates the two things that the headline +$31.8K hides:
  1. the broad paired-condition engine (the replicable part), and
  2. the naked/tail legs that offset most of it (the part we cannot copy).

Also summarizes short contiguous activity samples from data/activity_samples
so we can see when the desk changed from low-frequency trading to broad,
small-size, two-sided pair accumulation + MERGE/CONVERSION.

Run: python3 scripts/target_regime_analysis.py
"""
import collections
import glob
import json
import math
import os
import re
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load_positions(path, is_open):
    out = collections.defaultdict(dict)
    for line in open(path):
        r = json.loads(line)
        side = (r.get('outcome') or '').lower()
        if side not in ('yes', 'no'):
            continue
        shares = float((r.get('size') if is_open else r.get('totalBought')) or 0)
        if shares <= 0:
            continue
        rec = dict(shares=shares,
                   avg=float(r.get('avgPrice') or 0),
                   px=float(r.get('curPrice') or 0),
                   realized=float(r.get('realizedPnl') or 0),
                   end=(r.get('endDate') or '')[:7],
                   title=r.get('title', ''),
                   event=r.get('eventSlug', ''))
        rec['cost'] = float((r.get('initialValue') if is_open else shares * rec['avg']) or 0)
        rec['value'] = float((r.get('currentValue') if is_open else shares * rec['px']) or 0)
        rec['total'] = rec['realized'] + (rec['value'] - rec['cost'] if is_open else 0)
        out[r['conditionId']][side] = rec
    return out


def conditions(closed, opened):
    rows = []
    for cid in set(closed) | set(opened):
        c, o = closed.get(cid, {}), opened.get(cid, {})
        legs = {s: (c.get(s) or o.get(s)) for s in ('yes', 'no')}
        pnl = sum((c.get(s, {}).get('realized', 0.0) +
                   o.get(s, {}).get('total', 0.0)) for s in ('yes', 'no'))
        cost = sum(c.get(s, {}).get('cost', 0.0) + o.get(s, {}).get('cost', 0.0)
                   for s in ('yes', 'no'))
        sides = [s for s in ('yes', 'no') if legs[s]]
        typ = 'paired' if len(sides) == 2 else (sides[0] + '_only' if sides else '?')
        end = next((legs[s]['end'] for s in ('yes', 'no') if legs[s]), '?')
        rows.append(dict(cid=cid, typ=typ, pnl=pnl, cost=cost, end=end,
                         yes=legs.get('yes'), no=legs.get('no')))
    return rows


def top_share(values, frac):
    vals = sorted(values, reverse=True)
    total = sum(vals)
    if not total:
        return 0.0, 0.0
    k = max(1, math.ceil(len(vals) * frac))
    top = sum(vals[:k])
    return top, top / total


def monthly_positions(rows):
    print('== condition-level P&L by expiry month (closed + open mark) ==')
    print('month    type       n      pnl     cost    roi    pos%  top1%  ex-top1%')
    for month in [m for m in sorted({r['end'] for r in rows}) if m >= '2026-05']:
        for typ in ('paired', 'yes_only', 'no_only'):
            rs = [r for r in rows if r['end'] == month and r['typ'] == typ]
            if not rs:
                continue
            pnl = sum(r['pnl'] for r in rs)
            cost = sum(r['cost'] for r in rs)
            top, share = top_share([r['pnl'] for r in rs], 0.01)
            pos = sum(r['pnl'] > 0 for r in rs) / len(rs)
            print(f'{month} {typ:9} {len(rs):5d} {pnl:8,.0f} {cost:8,.0f} '
                  f'{pnl / cost * 100 if cost else 0:6.2f}% {pos:6.1%} '
                  f'{share:7.1%} {pnl - top:9,.0f}')


def monthly_naked_no(closed):
    print('\n== closed single-leg NO, settlement value by expiry month ==')
    print('month      band       n   shares  settle_c  realized_c  win%')
    for month in [m for m in sorted({x['end'] for legs in closed.values()
                                      for x in legs.values()}) if m >= '2026-05']:
        for lo, hi in ((0.80, 0.85), (0.85, 0.90), (0.90, 0.95), (0.95, 1.00)):
            rs = []
            for legs in closed.values():
                if set(legs) != {'no'}:
                    continue
                x = legs['no']
                if x['end'] == month and lo <= x['avg'] < hi:
                    rs.append(x)
            if not rs:
                continue
            sh = sum(x['shares'] for x in rs)
            settle = sum(x['value'] - x['cost'] for x in rs)
            realized = sum(x['realized'] for x in rs)
            win = sum(x['value'] for x in rs) / sh if sh else 0.0
            print(f'{month} {lo:.2f}-{hi:.2f} {len(rs):5d} {sh:8,.0f} '
                  f'{settle / sh * 100 if sh else 0:+8.2f}c '
                  f'{realized / sh * 100 if sh else 0:+9.2f}c {win:6.1%}')


def city_stability(closed):
    by_city = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0, 0.0]))
    city_re = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
    for legs in closed.values():
        if set(legs) != {'no'}:
            continue
        x = legs['no']
        if not (0.85 <= x['avg'] < 1.0):
            continue
        m = city_re.search((x.get('event') or '') + '-on-')
        city = m.group(1) if m else '?'
        row = by_city[city][x['end']]
        row[0] += 1
        row[1] += x['shares']
        row[2] += x['value'] - x['cost']
    stable = []
    for city, months in by_city.items():
        if len(months) < 3:
            continue
        shares = sum(v[1] for v in months.values())
        pnl = sum(v[2] for v in months.values())
        if shares < 1000:
            continue
        pos_months = sum(v[2] > 0 for v in months.values())
        stable.append((city, len(months), pos_months, shares, pnl / shares * 100))
    print(f'\n== city stability, closed NO 0.85-1.00 ==')
    print(f'cities >=3 months & >=1k shares: {len(stable)}; '
          f'majority-positive: {sum(x[2] / x[1] >= 0.6 for x in stable)}; '
          f'all-positive: {sum(x[1] == x[2] for x in stable)}')
    for x in sorted(stable, key=lambda z: z[4])[:10]:
        print(f'  {x[0]:16} months={x[1]} pos={x[2]} shares={x[3]:,.0f} edge={x[4]:+.2f}c')


def activity_samples():
    print('\n== activity-window samples (NOT full monthly history) ==')
    print('month  windows  hours  trades/h  buy$   sell$  actions')
    by_month = collections.defaultdict(list)
    for path in sorted(glob.glob('data/activity_samples/*.jsonl')):
        by_month[os.path.basename(path)[:7]].append(path)
    for month, paths in sorted(by_month.items()):
        rows = []
        hours = 0.0
        for path in paths:
            recs = [json.loads(line) for line in open(path)]
            rows += recs
            hours += (max(r['timestamp'] for r in recs) -
                      min(r['timestamp'] for r in recs)) / 3600.0
        trades = [r for r in rows if r.get('type') == 'TRADE' and r.get('side')]
        buy = sum(float(r.get('usdcSize') or 0) for r in trades if r['side'] == 'BUY')
        sell = sum(float(r.get('usdcSize') or 0) for r in trades if r['side'] == 'SELL')
        acts = collections.Counter(r.get('type') for r in rows)
        print(f'{month} {len(paths):7d} {hours:6.1f} {len(trades) / hours:8.0f} '
              f'{buy:7,.0f} {sell:7,.0f} '
              f'merge={acts.get("MERGE", 0)} conv={acts.get("CONVERSION", 0)} '
              f'cash={acts.get("REDEEM", 0)} rebate={acts.get("MAKER_REBATE", 0)}')


def main():
    closed = load_positions('data/target_closed.jsonl', False)
    opened = load_positions('data/target_open.jsonl', True)
    rows = conditions(closed, opened)
    print(f'conditions={len(rows):,} total=${sum(r["pnl"] for r in rows):,.0f}')
    monthly_positions(rows)
    monthly_naked_no(closed)
    city_stability(closed)
    activity_samples()


if __name__ == '__main__':
    main()
