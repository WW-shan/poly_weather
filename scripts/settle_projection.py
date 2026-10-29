#!/usr/bin/env python3
"""Project a new arm's settlement P&L from the primary arm's historical
per-price-bucket settlement rate, applied to the new arm's residual inventory.

Why: a forward arm shows only merge P&L until its first settlement.  The
primary arm has 900+ settled conditions, so we can estimate "what does a share
bought at price p actually return at settlement" and apply that to the new
arm's open residual.  This is an estimate, not a substitute for the real settle.
"""
import os, sys, json
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib


def settle_rate_by_bucket(arm='data/shadow'):
    """Clean per-leg settlement P&L per share, by leg entry price.

    Delegates to settle_rates.rate_table(), which replays the ledger with
    per-print size caps and removes replay duplicates before booking each
    leg at settlement.  Raw fill totals are NOT safe: the main arm has ~580
    duplicate shares, enough to flip several bucket signs.
    """
    from settle_rates import rate_table
    return rate_table(arm)


def residual_by_bucket(arm):
    st = pmlib.load_json_strict(os.path.join(arm, 'state.json'))
    if not isinstance(st, dict):
        raise ValueError(f'{arm}: state root is not an object')
    positions = st.get('positions') or {}
    if not isinstance(positions, dict):
        raise ValueError(f'{arm}: positions is not an object')
    buckets = defaultdict(lambda: [0.0, 0.0])
    for cond, p in positions.items():
        if not isinstance(p, dict):
            raise ValueError(f'{arm}: position {cond} is not an object')
        end = p.get('end')
        if not isinstance(end, str) or not end or pmlib.utc_epoch(end) is None:
            raise ValueError(f'{arm}: position {cond} end missing/invalid')
        for leg in ('yes', 'no'):
            try:
                sh = float(p.get(leg, 0.0))
                cost = float(p.get(leg + '_cost', 0.0))
            except (TypeError, ValueError) as exc:
                raise ValueError(f'{arm}: position {cond} has invalid {leg} amounts') from exc
            if sh > 1e-9:
                if cost < -1e-9:
                    raise ValueError(f'{arm}: position {cond} has negative {leg} cost')
                b = int((cost / sh) * 10) / 10
                buckets[b][0] += sh; buckets[b][1] += cost
    return buckets


def main():
    rate = settle_rate_by_bucket('data/shadow')
    print("primary settlement P&L per share, by buy-price bucket:")
    for b in sorted(rate):
        r, n = rate[b]
        print(f"  {b:.1f}-{b+0.1:.1f}: {r*100:+6.2f}c/sh  (n={n:,.0f} sh)")
    for arm in ('data/shadow_h8fav6f', 'data/shadow_h8fav6g', 'data/shadow_h8fav6',
                'data/shadow_h8s5', 'data/shadow_c8k', 'data/shadow_h8c30',
                'data/shadow_h8fs', 'data/shadow_h8f20', 'data/shadow_h8dg',
                'data/shadow_h8y7', 'data/shadow_h8y3', 'data/shadow_h8best'):
        res = residual_by_bucket(arm)
        est = 0.0; tot_cost = 0.0
        print(f"\n{arm}:")
        for b in sorted(res):
            sh, cost = res[b]
            r = rate.get(b, (0.0, 0))[0]
            e = sh * r
            est += e; tot_cost += cost
            print(f"  {b:.1f}-{b+0.1:.1f}: {sh:6.0f} sh  ${cost:6.0f}  rate {r*100:+6.2f}c -> ${e:+7.1f}")
        print(f"  residual cost ${tot_cost:,.0f} -> projected settlement ${est:+,.1f} "
              f"({est/tot_cost*100 if tot_cost else 0:+.1f}% of residual)")


if __name__ == '__main__':
    main()
