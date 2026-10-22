#!/usr/bin/env python3
"""Authoritative long-horizon decomposition of the target wallet.

Data: COMPLETE /closed-positions (57,681) + /positions (20,804) snapshots.

Authoritative P&L rules
-----------------------
closed leg : realizedPnl is final.
open leg   : total P&L = realizedPnl + currentValue - initialValue.
             (realizedPnl is cash already booked; current-initial is the mark.)
condition  : a closed condition's P&L is the sum of its legs' realizedPnl.
             Its structure is paired / yes_only / no_only by which outcomes
             appear.  This is the ONLY clean way to attribute the +$168K:
             a synthetic matched_sh*(1-pair_cost) formula does NOT reconcile
             (it gives ~$94K because totalBought/avgPrice span multiple
             buy/merge/conversion cycles).
Run: PYTHONPATH=scripts python3 scripts/target_longterm_structure.py
"""
import json, collections, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load(path, open_pos):
    out = collections.defaultdict(dict)
    for line in open(path):
        r = json.loads(line)
        side = (r.get('outcome') or '').lower()
        if side not in ('yes', 'no'):
            continue
        shares = float(r.get('size', 0) if open_pos else r.get('totalBought', 0))
        if shares <= 0:
            continue
        rec = dict(shares=shares, avg=float(r.get('avgPrice', 0) or 0),
                   price=float(r.get('curPrice', 0) or 0),
                   end=(r.get('endDate') or '')[:7],
                   realized=float(r.get('realizedPnl', 0) or 0),
                   title=r.get('title', ''))
        rec['cost'] = rec['avg'] * shares
        rec['value'] = rec['price'] * shares
        if open_pos:
            rec['initv'] = float(r.get('initialValue', 0) or 0)
            rec['total'] = rec['realized'] + rec['value'] - rec['initv']
        else:
            rec['total'] = rec['realized']
        out[r['conditionId']][side] = rec
    return out


def conditions(closed, openp):
    rows = []
    for cid in set(closed) | set(openp):
        c, o = closed.get(cid, {}), openp.get(cid, {})
        rec = dict(cid=cid)
        for side in ('yes', 'no'):
            cl, op = c.get(side), o.get(side)
            rec[side] = cl or op
            rec[side + '_src'] = 'closed' if cl else ('open' if op else None)
            rec[side + '_c'] = cl
            rec[side + '_o'] = op
        rows.append(rec)
    return rows


def cond_pnl(r):
    """Both closed and open legs can exist for the same asset (131 overlaps)."""
    v = 0.0
    for s in ('yes', 'no'):
        if r[s + '_c']:
            v += r[s + '_c']['realized']
        if r[s + '_o']:
            v += r[s + '_o']['total']
    return v


def structure(r):
    return 'paired' if (r['yes'] and r['no']) else ('yes_only' if r['yes'] else 'no_only')


def month(r):
    for s in ('yes', 'no'):
        if r[s]:
            return r[s]['end'] or 'unknown'
    return 'unknown'


def main():
    closed = load('data/target_closed.jsonl', False)
    openp = load('data/target_open.jsonl', True)
    rows = conditions(closed, openp)

    # ---- closed condition-level structure (authoritative) ----
    cby = collections.defaultdict(lambda: [set(), 0.0])
    for cid, legs in closed.items():
        cby[cid][0] = set(legs)
        cby[cid][1] = sum(x['realized'] for x in legs.values())
    print('== CLOSED condition structure (sum of realizedPnl) ==')
    agg = collections.defaultdict(lambda: [0, 0.0])
    for cid, (sides, pnl) in cby.items():
        k = 'paired' if len(sides) == 2 else ('yes_only' if sides == {'yes'} else 'no_only')
        agg[k][0] += 1; agg[k][1] += pnl
    for k in ('paired', 'yes_only', 'no_only'):
        n, v = agg[k]
        print(f'  {k:9s} n={n:6d} pnl=${v:10,.0f}')
    file_total = sum(r['realized'] for legs in closed.values() for r in legs.values())
    print(f'  closed total = ${sum(v for _, v in agg.values()):,.0f} (file ${file_total:,.0f})')

    # ---- monthly: every condition once (closed legs + open marks) ----
    ms = collections.defaultdict(lambda: collections.defaultdict(float))
    for r in rows:
        ms[month(r)][structure(r)] += cond_pnl(r)
    print('\n== MONTHLY: all conditions once (closed realized + open mark) ==')
    for m in sorted(ms):
        if m < '2026-05':
            continue
        c = ms[m]
        print(f'  {m} paired=${c.get("paired",0):9,.0f} yes_only=${c.get("yes_only",0):8,.0f} '
              f'no_only=${c.get("no_only",0):8,.0f} TOTAL=${sum(c.values()):9,.0f}')
    print('\n== ALL conditions by structure (closed + open mark) ==')
    allo = collections.defaultdict(lambda: [0, 0.0])
    for r in rows:
        k = structure(r)
        allo[k][0] += 1; allo[k][1] += cond_pnl(r)
    for k in ('paired', 'yes_only', 'no_only'):
        n, v = allo[k]
        print(f'  {k:9s} n={n:6d} pnl=${v:10,.0f}')
    print(f'  ALL total = ${sum(v for _, v in allo.values()):,.0f}')

    # ---- clean single-leg settlement edge (closed only) ----
    print('\n== CLOSED single-leg: win rate vs entry price ==')
    buckets = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for r in rows:
        if r['yes'] and r['no']:
            continue
        for side in ('yes', 'no'):
            leg = r[side]
            if not leg or r[side + '_src'] != 'closed':
                continue
            b = min(int(leg['avg'] * 20) / 20, 0.95)
            a = buckets[(side, b)]
            a[0] += 1; a[1] += leg['shares']; a[2] += leg['cost']; a[3] += leg['value']
    for (side, b), (n, sh, cost, val) in sorted(buckets.items()):
        if n < 30:
            continue
        avg = cost / sh
        print(f'  {side:3s} {b:.2f}-{b+0.05:.2f} n={n:6d} sh={sh:9,.0f} '
              f'avg={avg:.3f} win={val/sh:6.1%} edge={(val-cost)/sh*100:+6.2f}c')

    # ---- paired conditions: P&L by synthetic pair cost (descriptive only) ----
    print('\n== CLOSED paired: net realizedPnl by synthetic pair cost (descriptive) ==')
    pc = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for cid, legs in closed.items():
        if set(legs) != {'yes', 'no'}:
            continue
        y, n = legs['yes'], legs['no']
        k = round(y['avg'] + n['avg'], 1)
        a = pc[k]
        a[0] += 1; a[1] += y['realized'] + n['realized']
        a[2] += min(y['shares'], n['shares'])
    tot = sum(a[1] for a in pc.values())
    for k in sorted(pc):
        n, v, sh = pc[k]
        print(f'  pc~{k:.1f} n={n:5d} pnl=${v:9,.0f} share={v/tot:5.1%} matched_sh={sh:10,.0f}')


if __name__ == '__main__':
    main()
