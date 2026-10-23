#!/usr/bin/env python3
"""Attribute the reference desk's paired-condition P&L.

The headline ``paired conditions = +$162K`` is not the same as ``pair lock =
+$162K``.  A paired condition contains both a YES and a NO leg, but the legs
can be very different in size and can be acquired hours apart.  This script
separates:

  * pair lock: matched shares * (1 - YES VWAP - NO VWAP)
  * residual: actual P&L minus pair lock

It then splits the result by the winning side, YES entry band, and expiry
month.  The residual is directional inventory P&L, not arbitrage.

Inputs are the complete closed/open position snapshots built by
``fetch_target_full.py`` and ``fetch_target_open.py``.

Run: python3 scripts/target_pair_attribution.py
"""
import argparse
import collections
import json
import os


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load_legs(path, is_open):
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for line in open(path):
        r = json.loads(line)
        side = (r.get('outcome') or '').lower()
        if side not in ('yes', 'no'):
            continue
        shares = float((r.get('size') if is_open else r.get('totalBought')) or 0)
        if shares <= 0:
            continue
        pnl = float(r.get('realizedPnl') or 0)
        if is_open:
            pnl += float(r.get('currentValue') or 0) - float(r.get('initialValue') or 0)
        out[r['conditionId']][side].append(dict(
            shares=shares,
            avg=float(r.get('avgPrice') or 0),
            pnl=pnl,
            cur=float(r.get('curPrice') or 0),
            end=(r.get('endDate') or '')[:10],
            title=r.get('title') or '',
        ))
    return out


def aggregate(records):
    shares = sum(x['shares'] for x in records)
    if shares <= 0:
        return None
    return dict(
        shares=shares,
        avg=sum(x['shares'] * x['avg'] for x in records) / shares,
        pnl=sum(x['pnl'] for x in records),
        cur=max(x['cur'] for x in records),
        end=max(x['end'] for x in records),
        title=records[0]['title'],
    )


def paired_conditions(legs):
    rows = []
    for cid, sides in legs.items():
        if not sides.get('yes') or not sides.get('no'):
            continue
        yes = aggregate(sides['yes'])
        no = aggregate(sides['no'])
        if not yes or not no:
            continue
        matched = min(yes['shares'], no['shares'])
        pair_cost = yes['avg'] + no['avg']
        pair_lock = matched * (1.0 - pair_cost)
        pnl = yes['pnl'] + no['pnl']
        resolved = (yes['cur'] in (0.0, 1.0) and no['cur'] in (0.0, 1.0)
                    and yes['cur'] != no['cur'])
        winner = ('YES' if yes['cur'] > no['cur'] else 'NO') if resolved else '?'
        rows.append(dict(
            cid=cid, yes=yes, no=no, matched=matched, pair_cost=pair_cost,
            pair_lock=pair_lock, residual=pnl - pair_lock, pnl=pnl,
            resolved=resolved, winner=winner, end=max(yes['end'], no['end']),
        ))
    return rows


def yes_band(px):
    if px < 0.05:
        return '0.00-0.05'
    if px < 0.10:
        return '0.05-0.10'
    if px < 0.20:
        return '0.10-0.20'
    if px < 0.30:
        return '0.20-0.30'
    if px < 0.50:
        return '0.30-0.50'
    if px < 0.70:
        return '0.50-0.70'
    if px < 0.90:
        return '0.70-0.90'
    return '0.90-1.01'


def open_tail(path):
    rows = [json.loads(line) for line in open(path)]
    print('\n== open-position tail (mark, not realized) ==')
    print('side       n      cost$      value$     realized$       net$')
    for side in ('yes', 'no'):
        z = [r for r in rows if (r.get('outcome') or '').lower() == side]
        cost = sum(float(r.get('initialValue') or 0) for r in z)
        value = sum(float(r.get('currentValue') or 0) for r in z)
        realized = sum(float(r.get('realizedPnl') or 0) for r in z)
        print(f'{side:4} {len(z):7,} {cost:11,.0f} {value:10,.0f} '
              f'{realized:12,.0f} {realized + value - cost:10,.0f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--open', default='data/target_open.jsonl')
    ap.add_argument('--top', type=int, default=10)
    args = ap.parse_args()

    legs = load_legs(args.closed, False)
    for cid, sides in load_legs(args.open, True).items():
        for side, records in sides.items():
            legs[cid][side].extend(records)
    rows = paired_conditions(legs)
    resolved = [r for r in rows if r['resolved']]

    pnl = sum(r['pnl'] for r in rows)
    lock = sum(r['pair_lock'] for r in rows)
    residual = sum(r['residual'] for r in rows)
    print(f'paired conditions={len(rows):,}  pnl=${pnl:+,.0f}  '
          f'pair_lock=${lock:+,.0f}  residual=${residual:+,.0f}')
    print(f'resolved={len(resolved):,}  pnl=${sum(r["pnl"] for r in resolved):+,.0f}  '
          f'pair_lock=${sum(r["pair_lock"] for r in resolved):+,.0f}  '
          f'residual=${sum(r["residual"] for r in resolved):+,.0f}')

    print('\n== resolved paired conditions by winner ==')
    print('winner    n   pnl$    pair_lock$  residual$   yes_shares  no_shares')
    for winner in ('YES', 'NO'):
        z = [r for r in resolved if r['winner'] == winner]
        if not z:
            continue
        print(f'{winner:4} {len(z):6,} {sum(r["pnl"] for r in z):+9,.0f} '
              f'{sum(r["pair_lock"] for r in z):+12,.0f} '
              f'{sum(r["residual"] for r in z):+10,.0f} '
              f'{sum(r["yes"]["shares"] for r in z):11,.0f} '
              f'{sum(r["no"]["shares"] for r in z):10,.0f}')

    print('\n== resolved paired conditions by YES entry band ==')
    print('band          n   yes_avg  yes_win    edge  pnl$    pair_lock$  residual$')
    for band in ('0.00-0.05', '0.05-0.10', '0.10-0.20', '0.20-0.30',
                 '0.30-0.50', '0.50-0.70', '0.70-0.90', '0.90-1.01'):
        z = [r for r in resolved if yes_band(r['yes']['avg']) == band]
        if not z:
            continue
        shares = sum(r['yes']['shares'] for r in z)
        avg = sum(r['yes']['shares'] * r['yes']['avg'] for r in z) / shares
        win = sum(r['yes']['shares'] for r in z if r['winner'] == 'YES') / shares
        print(f'{band:12} {len(z):6,} {avg:7.3f} {win:8.1%} '
              f'{(win - avg) * 100:+6.1f}c {sum(r["pnl"] for r in z):+8,.0f} '
              f'{sum(r["pair_lock"] for r in z):+11,.0f} '
              f'{sum(r["residual"] for r in z):+10,.0f}')

    print('\n== resolved paired conditions by expiry month ==')
    print('month      n      pnl$    pair_lock$  residual$   yes_win$   no_win$')
    for month in sorted({r['end'][:7] for r in resolved if r['end'] >= '2026-05'}):
        z = [r for r in resolved if r['end'][:7] == month]
        if not z:
            continue
        print(f'{month} {len(z):6,} {sum(r["pnl"] for r in z):+9,.0f} '
              f'{sum(r["pair_lock"] for r in z):+12,.0f} '
              f'{sum(r["residual"] for r in z):+10,.0f} '
              f'{sum(r["pnl"] for r in z if r["winner"] == "YES"):+10,.0f} '
              f'{sum(r["pnl"] for r in z if r["winner"] == "NO"):+10,.0f}')

    print(f'\n== top {args.top} paired conditions by actual P&L ==')
    for r in sorted(rows, key=lambda x: x['pnl'], reverse=True)[:args.top]:
        print(f'{r["pnl"]:+8,.1f} {r["winner"]:>3} {r["end"]} '
              f'YES {r["yes"]["shares"]:8,.1f}@{r["yes"]["avg"]:.3f} '
              f'({r["yes"]["pnl"]:+8,.1f})  '
              f'NO {r["no"]["shares"]:8,.1f}@{r["no"]["avg"]:.3f} '
              f'({r["no"]["pnl"]:+8,.1f})  lock={r["pair_lock"]:+7,.1f}  '
              f'{r["yes"]["title"]}')

    open_tail(args.open)


if __name__ == '__main__':
    main()
