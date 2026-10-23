#!/usr/bin/env python3
"""Long-horizon persistence audit of the reference weather desk.

This is deliberately separate from the one-off regime script: it answers the
question "which part of the target's six-month profit survives when we remove
the best conditions, look at daily cohorts, and split clean single-leg NO from
paired inventory?"  It uses only the complete closed/open position snapshots
plus the recorded activity windows.  Marks are reported separately from
realized cash and are never treated as final P&L.

Run: python3 scripts/target_longterm_persistence.py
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
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for line in open(path):
        r = json.loads(line)
        side = (r.get('outcome') or '').lower()
        if side not in ('yes', 'no'):
            continue
        shares = float((r.get('size') if is_open else r.get('totalBought')) or 0)
        if shares <= 0:
            continue
        realized = float(r.get('realizedPnl') or 0)
        if is_open:
            cost = float(r.get('initialValue') or 0)
            value = float(r.get('currentValue') or 0)
            total = realized + value - cost
        else:
            cost = shares * float(r.get('avgPrice') or 0)
            value = shares * float(r.get('curPrice') or 0)
            total = realized
        out[r['conditionId']][side].append(dict(
            shares=shares,
            avg=float(r.get('avgPrice') or 0),
            cost=cost,
            value=value,
            realized=realized,
            total=total,
            end=(r.get('endDate') or '')[:10],
            title=r.get('title') or '',
            event=r.get('eventSlug') or '',
        ))
    return out


def aggregate(records):
    shares = sum(x['shares'] for x in records)
    if shares <= 0:
        return None
    return dict(
        shares=shares,
        avg=sum(x['shares'] * x['avg'] for x in records) / shares,
        cost=sum(x['cost'] for x in records),
        value=sum(x['value'] for x in records),
        realized=sum(x['realized'] for x in records),
        total=sum(x['total'] for x in records),
        end=max((x['end'] for x in records if x['end']), default='?'),
        title=records[0]['title'],
        event=records[0]['event'],
    )


def conditions(closed, opened):
    rows = []
    for cid in set(closed) | set(opened):
        legs = {}
        closed_pnl = closed_cost = 0.0
        all_pnl = all_cost = 0.0
        for side in ('yes', 'no'):
            c = aggregate(closed.get(cid, {}).get(side, []))
            o = aggregate(opened.get(cid, {}).get(side, []))
            if c:
                closed_pnl += c['realized']
                closed_cost += c['cost']
                all_pnl += c['realized']
                all_cost += c['cost']
            if o:
                all_pnl += o['total']
                all_cost += o['cost']
            if c or o:
                legs[side] = (c, o)
        if not legs:
            continue
        typ = 'paired' if len(legs) == 2 else ('yes_only' if 'yes' in legs else 'no_only')
        end = next((x[1]['end'] if x[1] else x[0]['end'] for x in legs.values()), '?')
        event = next((x[1]['event'] if x[1] else x[0]['event'] for x in legs.values()), '')
        rows.append(dict(cid=cid, typ=typ, legs=legs, closed_pnl=closed_pnl,
                         closed_cost=closed_cost, all_pnl=all_pnl,
                         all_cost=all_cost, end=end, event=event))
    return rows


def top_removed(values, frac):
    vals = sorted(values, reverse=True)
    k = max(1, math.ceil(len(vals) * frac)) if vals else 0
    return sum(vals[:k])


def monthly_table(rows):
    print('== monthly cash: closed-only vs closed+open mark ==')
    print('month     closed$  ex-top1$  ex-top5$    all$  all-ex-top1$  all-ex-top5$')
    for m in sorted({r['end'][:7] for r in rows if r['end'] and r['end'] != '?'}):
        rs = [r for r in rows if r['end'][:7] == m]
        if m < '2026-05':
            continue
        cp = sum(r['closed_pnl'] for r in rs)
        ap = sum(r['all_pnl'] for r in rs)
        c1 = top_removed([r['closed_pnl'] for r in rs], .01)
        c5 = top_removed([r['closed_pnl'] for r in rs], .05)
        a1 = top_removed([r['all_pnl'] for r in rs], .01)
        a5 = top_removed([r['all_pnl'] for r in rs], .05)
        print(f'{m} {cp:9,.0f} {cp-c1:9,.0f} {cp-c5:9,.0f} {ap:7,.0f} '
              f'{ap-a1:13,.0f} {ap-a5:13,.0f}')


def daily_table(rows):
    print('\n== expiry-cohort daily cash ==')
    print('basis    days  pos  neg  median$  worst$  best$  maxDD$')
    for key, label in (('closed_pnl', 'closed'), ('all_pnl', 'all')):
        by = collections.defaultdict(float)
        for r in rows:
            if r['end'] and r['end'] != '?':
                by[r['end']] += r[key]
        vals = [by[d] for d in sorted(by)]
        if not vals:
            continue
        cum = peak = mdd = 0.0
        for v in vals:
            cum += v
            peak = max(peak, cum)
            mdd = min(mdd, cum - peak)
        print(f'{label:8} {len(vals):4d} {sum(v>0 for v in vals):4d} '
              f'{sum(v<0 for v in vals):4d} {statistics.median(vals):8,.0f} '
              f'{min(vals):8,.0f} {max(vals):8,.0f} {mdd:8,.0f}')


def clean_no(closed, opened):
    print('\n== clean single-leg NO (closed, no open leg) ==')
    print('band       n    shares  realized$  real_c   settle$  settle_c  '
          'real_pos settle_pos')
    open_ids = set(opened)
    rows = []
    for cid, sides in closed.items():
        if cid in open_ids or set(sides) != {'no'}:
            continue
        x = aggregate(sides['no'])
        if x:
            rows.append(dict(cid=cid, **x))
    for lo, hi in ((0.80, 0.90), (0.90, 0.95), (0.80, 0.95), (0.95, 1.00)):
        rs = [x for x in rows if lo <= x['avg'] < hi]
        if not rs:
            continue
        sh = sum(x['shares'] for x in rs)
        pnl = sum(x['realized'] for x in rs)
        settle = sum(x['value'] - x['cost'] for x in rs)
        months = collections.defaultdict(lambda: [0.0, 0.0])
        for x in rs:
            months[x['end'][:7]][0] += x['realized']
            months[x['end'][:7]][1] += x['value'] - x['cost']
        pos = sum(v[0] > 0 for v in months.values())
        spos = sum(v[1] > 0 for v in months.values())
        print(f'{lo:.2f}-{hi:.2f} {len(rs):5d} {sh:9,.0f} {pnl:10,.0f} '
              f'{pnl/sh*100 if sh else 0:+7.2f} {settle:9,.0f} '
              f'{settle/sh*100 if sh else 0:+8.2f} '
              f'{pos:4d}/{len(months):<2d} {spos:4d}/{len(months):<2d}')
    print('  monthly 0.80-0.90:')
    rs = [x for x in rows if 0.80 <= x['avg'] < 0.90]
    for m in sorted({x['end'][:7] for x in rs}):
        z = [x for x in rs if x['end'][:7] == m]
        sh = sum(x['shares'] for x in z)
        pnl = sum(x['realized'] for x in z)
        settle = sum(x['value'] - x['cost'] for x in z)
        print(f'    {m} n={len(z):4d} sh={sh:8,.0f} pnl=${pnl:8,.0f} '
              f'realized={pnl/sh*100 if sh else 0:+7.2f}c '
              f'settle={settle/sh*100 if sh else 0:+7.2f}c')
    print('  NOTE: realized includes target MERGE/CONVERSION cash; settlement is '
          'the hold-to-resolution edge used by our carry.')


def pair_table(closed, opened):
    print('\n== paired conditions: lock vs residual ==')
    print('group          n      pnl$   lock$  residual$')
    all_legs = collections.defaultdict(lambda: collections.defaultdict(list))
    for path, is_open in ((closed, False), (opened, True)):
        for cid, sides in path.items():
            for side, recs in sides.items():
                all_legs[cid][side].extend(recs)
    rows = []
    for cid, sides in all_legs.items():
        if not sides.get('yes') or not sides.get('no'):
            continue
        y = aggregate(sides['yes']); n = aggregate(sides['no'])
        if not y or not n:
            continue
        matched = min(y['shares'], n['shares'])
        lock = matched * (1.0 - y['avg'] - n['avg'])
        pnl = y['total'] + n['total']
        resolved = (y['value'] / y['shares'] in (0.0, 1.0)
                    and n['value'] / n['shares'] in (0.0, 1.0))
        winner = ('YES' if y['value'] > n['value'] else 'NO') if resolved else '?'
        rows.append(dict(pnl=pnl, lock=lock, residual=pnl - lock, winner=winner,
                         end=y['end'], title=y['title']))
    for label, rs in (('all', rows), ('YES-win', [r for r in rows if r['winner'] == 'YES']),
                      ('NO-win', [r for r in rows if r['winner'] == 'NO'])):
        if not rs:
            continue
        print(f'{label:12} {len(rs):6d} {sum(r["pnl"] for r in rs):9,.0f} '
              f'{sum(r["lock"] for r in rs):8,.0f} {sum(r["residual"] for r in rs):10,.0f}')
    print('  by expiry month:')
    for m in sorted({r['end'][:7] for r in rows if r['end']}):
        rs = [r for r in rows if r['end'][:7] == m]
        print(f'    {m} n={len(rs):5d} pnl=${sum(r["pnl"] for r in rs):8,.0f} '
              f'lock=${sum(r["lock"] for r in rs):8,.0f} '
              f'residual=${sum(r["residual"] for r in rs):8,.0f}')


def activity_table():
    print('\n== recorded activity windows: execution footprint ==')
    print('month  windows  buys/day  median_size  buy$/day  merge$/day  conv$/day  pc_med  gap_h_med')
    by_month = collections.defaultdict(lambda: dict(files=0, buys=0, size=[], buy=0.0,
                                                     merge=0.0, conv=0.0, pc=[], gap=[]))
    for path in sorted(glob.glob('data/activity_windows/*_24h.jsonl')):
        rows = []
        for line in open(path):
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
        if not rows:
            continue
        m = os.path.basename(path)[:7]
        a = by_month[m]
        a['files'] += 1
        buys = [r for r in rows if r.get('type') == 'TRADE' and r.get('side') == 'BUY']
        a['buys'] += len(buys)
        a['size'].extend(float(r.get('size') or 0) for r in buys)
        a['buy'] += sum(float(r.get('usdcSize') or 0) for r in buys)
        a['merge'] += sum(float(r.get('usdcSize') or 0) for r in rows if r.get('type') == 'MERGE')
        a['conv'] += sum(float(r.get('usdcSize') or 0) for r in rows if r.get('type') == 'CONVERSION')
        by_cond = collections.defaultdict(lambda: {'yes': [], 'no': []})
        for r in buys:
            c = r.get('conditionId'); s = (r.get('outcome') or '').lower()
            if c and s in ('yes', 'no'):
                by_cond[c][s].append((int(r['timestamp']), float(r.get('size') or 0),
                                      float(r.get('price') or 0)))
        for d in by_cond.values():
            if not d['yes'] or not d['no']:
                continue
            a['gap'].append(abs(min(x[0] for x in d['yes']) - min(x[0] for x in d['no'])) / 3600)
            my = sum(x[1] for x in d['yes']); mn = sum(x[1] for x in d['no'])
            py = sum(x[1] * x[2] for x in d['yes']) / my if my else 0
            pn = sum(x[1] * x[2] for x in d['no']) / mn if mn else 0
            a['pc'].append(py + pn)
    for m, a in sorted(by_month.items()):
        n = max(a['files'], 1)
        print(f'{m} {a["files"]:7d} {a["buys"]/n:9,.0f} '
              f'{statistics.median(a["size"]) if a["size"] else 0:11.1f} '
              f'{a["buy"]/n:9,.0f} {a["merge"]/n:10,.0f} {a["conv"]/n:9,.0f} '
              f'{statistics.median(a["pc"]) if a["pc"] else 0:6.3f} '
              f'{statistics.median(a["gap"]) if a["gap"] else 0:8.2f}')


def main():
    closed = load_positions('data/target_closed.jsonl', False)
    opened = load_positions('data/target_open.jsonl', True)
    rows = conditions(closed, opened)
    print(f'conditions={len(rows):,}  total=${sum(r["all_pnl"] for r in rows):,.0f}')
    monthly_table(rows)
    daily_table(rows)
    clean_no(closed, opened)
    pair_table(closed, opened)
    activity_table()
    print('\n== long-horizon read ==')
    print('  target is profitable overall, but the whole-book result is tail-dependent:')
    print('  Aug-Oct turns negative after removing each month\'s top 1% conditions.')
    print('  durable independent edge: clean NO 0.80-0.90 carry; 0.90-0.95 is small;')
    print('  0.95+ and cheap YES are costs.  Pair lock is real, but residual is')
    print('  directional YES selection, not risk-free arbitrage.')


if __name__ == '__main__':
    main()
