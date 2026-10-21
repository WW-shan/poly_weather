#!/usr/bin/env python3
"""Clean per-leg settlement P&L per share, by entry price.

The raw events.jsonl has replay duplicates (159 groups / ~646 shares on the
main arm).  This tool replays the ledger exactly like repair_replay.py:
  * fills are capped at the original print size;
  * merges consume available inventory and recompute gain;
  * at each settle, winner is inferred from payout and the *corrected* leg
    inventory is used to book each leg's P&L separately.
It then aggregates by that leg's average entry price.  This is the correct
input for residual projections; do not use raw fill totals.

Usage: python3 scripts/settle_rates.py [--arm data/shadow] [--json out.json]
"""
import os, sys, json, argparse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from repair_replay import print_sizes


def rate_table(arm='data/shadow', prints=None):
    """Return {bucket: (pnl_per_share, shares)} from the clean replay."""
    if prints is None:
        prints = ['data/tape/gt.jsonl', 'data/tape/trades.jsonl']
    st = json.load(open(os.path.join(arm, 'state.json')))
    since = int(st.get('started', 0) or 0)
    sizes = print_sizes(prints)
    events = [json.loads(l) for l in open(os.path.join(arm, 'events.jsonl')) if l.strip()]
    pos = {}
    buckets = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    for e in events:
        if e.get('ts', 0) < since:
            continue
        c = e.get('cond')
        if not c:
            continue
        if e.get('ev') == 'fill':
            key = (e.get('print_ts'), c)
            allow = sizes.get(key)
            take = float(e.get('size') or 0)
            if allow is not None:
                take = min(take, max(0.0, allow)); sizes[key] = allow - take
            if take <= 1e-9:
                continue
            p = pos.setdefault(c, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            leg = e['leg']; px = float(e.get('price') or 0)
            p[leg] += take; p[leg + '_cost'] += take * px
        elif e.get('ev') == 'merge':
            p = pos.get(c)
            if not p:
                continue
            m = min(float(e.get('size') or 0), p['yes'], p['no'])
            if m <= 1e-9:
                continue
            ya = p['yes_cost'] / p['yes'] if p['yes'] else 0.0
            na = p['no_cost'] / p['no'] if p['no'] else 0.0
            p['yes'] -= m; p['no'] -= m
            p['yes_cost'] -= ya * m; p['no_cost'] -= na * m
        elif e.get('ev') == 'settle':
            p = pos.get(c)
            if not p:
                continue
            y, n = float(e.get('yes') or 0), float(e.get('no') or 0)
            payout = float(e.get('payout') or 0)
            tol = max(1e-3, 0.01 * max(y, n, 1.0))
            if payout <= 1e-9:
                py = 0.0 if y > 1e-9 and n <= 1e-9 else 1.0
            elif y > 1e-9 and abs(payout - y) <= tol:
                py = 1.0
            elif n > 1e-9 and abs(payout - n) <= tol:
                py = 0.0
            else:
                continue
            actual = p['yes'] * py + p['no'] * (1.0 - py)
            if abs(actual - payout) > max(0.05, 0.02 * max(y, n, 1.0)):
                continue
            for leg, won in (('yes', py > 0.5), ('no', py <= 0.5)):
                sh = p[leg]; cost = p[leg + '_cost']
                if sh <= 1e-9:
                    continue
                pnl = (sh if won else 0.0) - cost
                k = min(0.9, int((cost / sh) * 10) / 10)
                buckets[k][0] += sh; buckets[k][1] += cost; buckets[k][2] += pnl
            p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
    return {k: (v[2] / v[0] if v[0] else 0.0, v[0]) for k, v in buckets.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', default='data/shadow')
    ap.add_argument('--prints', nargs='+', default=['data/tape/gt.jsonl', 'data/tape/trades.jsonl'])
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    st = json.load(open(os.path.join(a.arm, 'state.json')))
    since = int(st.get('started', 0) or 0)
    sizes = print_sizes(a.prints)
    events = [json.loads(l) for l in open(os.path.join(a.arm, 'events.jsonl')) if l.strip()]
    pos = {}
    buckets = collections.defaultdict(lambda: [0.0, 0.0, 0.0])  # bucket -> sh,cost,pnl
    n_settle = n_good = n_bad = 0
    dropped = 0.0
    for e in events:
        if e.get('ts', 0) < since:
            continue
        c = e.get('cond')
        if not c:
            continue
        if e.get('ev') == 'fill':
            key = (e.get('print_ts'), c)
            allow = sizes.get(key)
            take = float(e.get('size') or 0)
            if allow is not None:
                take = min(take, max(0.0, allow)); sizes[key] = allow - take
            if take <= 1e-9:
                dropped += float(e.get('size') or 0); continue
            p = pos.setdefault(c, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            leg = e['leg']; px = float(e.get('price') or 0)
            p[leg] += take; p[leg + '_cost'] += take * px
        elif e.get('ev') == 'merge':
            p = pos.get(c)
            if not p: continue
            m = min(float(e.get('size') or 0), p['yes'], p['no'])
            if m <= 1e-9: continue
            ya = p['yes_cost'] / p['yes'] if p['yes'] else 0.0
            na = p['no_cost'] / p['no'] if p['no'] else 0.0
            p['yes'] -= m; p['no'] -= m
            p['yes_cost'] -= ya * m; p['no_cost'] -= na * m
        elif e.get('ev') == 'settle':
            p = pos.get(c)
            if not p: continue
            n_settle += 1
            y, n = float(e.get('yes') or 0), float(e.get('no') or 0)
            payout = float(e.get('payout') or 0)
            tol = max(1e-3, 0.01 * max(y, n, 1.0))
            if payout <= 1e-9:
                py = 0.0 if y > 1e-9 and n <= 1e-9 else 1.0
            elif y > 1e-9 and abs(payout - y) <= tol:
                py = 1.0
            elif n > 1e-9 and abs(payout - n) <= tol:
                py = 0.0
            else:
                n_bad += 1
                continue
            # The corrected position may differ from the event's raw yes/no
            # only because of replay duplicates; use the corrected one.
            actual = p['yes'] * py + p['no'] * (1.0 - py)
            if abs(actual - payout) > max(0.05, 0.02 * max(y, n, 1.0)):
                n_bad += 1
                continue
            n_good += 1
            for leg, won in (('yes', py > 0.5), ('no', py <= 0.5)):
                sh = p[leg]; cost = p[leg + '_cost']
                if sh <= 1e-9: continue
                pnl = (sh if won else 0.0) - cost
                k = min(0.9, int((cost / sh) * 10) / 10)
                buckets[k][0] += sh; buckets[k][1] += cost; buckets[k][2] += pnl
            p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
    print(f'arm {a.arm}  settles {n_settle}  good {n_good}  bad {n_bad}  '
          f'dropped {dropped:.2f} shares')
    print(f"{'leg price bucket':18}{'shares':>10}{'cost$':>10}{'pnl$':>10}{'per sh c':>10}{'roi':>8}")
    for k in sorted(buckets):
        sh, cost, pnl = buckets[k]
        print(f'{k:.1f}-{k+0.1:.1f}          {sh:10.0f}{cost:10.0f}{pnl:10.1f}'
              f'{pnl/sh*100:10.2f}{100*pnl/cost if cost else 0:7.1f}%')
    if a.json:
        json.dump({str(k): dict(shares=v[0], cost=v[1], pnl=v[2],
                               rate_per_share=v[2]/v[0] if v[0] else 0)
                   for k, v in buckets.items()}, open(a.json, 'w'), indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
