#!/usr/bin/env python3
"""Compare shadow arms on the same metrics that characterize the target desk.

Target benchmark from four complete 24h windows (FINDINGS 229-231):
  MERGE/buy shares 37%-45%, both-leg conditions 45%-62%,
  pair-cost median 0.9735-0.9802, NO notional 83%-86%,
  same-window pair lock 0.17%-1.21% of buys.

Usage: python3 scripts/arm_pair_audit.py [state dirs ...]
"""
import argparse
import collections
import json
import os
import re
import statistics


def last_log_metrics(state_dir):
    name = os.path.basename(state_dir)
    tag = name[len('shadow_'):] if name.startswith('shadow_') else name
    path = os.path.join('logs_shadow_' + tag + '.txt')
    if not os.path.exists(path):
        return {}
    last = ''
    for line in open(path, errors='ignore'):
        if 'cycle' in line:
            last = line
    vals = {}
    for key in ('quotes', 'inv_sz', 'eq_mkt', 'eq_wx', 'realized', 'cash'):
        m = re.search(r'\b' + key + r' ([-\d.]+)', last)
        if m:
            vals[key] = float(m.group(1))
    return vals


def audit(state_dir):
    events_path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(events_path):
        return None
    fills, merges, settles, flats = [], [], [], []
    for line in open(events_path):
        if not line.strip():
            continue
        e = json.loads(line)
        if e.get('ev') == 'fill':
            fills.append(e)
        elif e.get('ev') == 'merge':
            merges.append(e)
        elif e.get('ev') == 'settle':
            settles.append(e)
        elif e.get('ev') == 'flatten':
            flats.append(e)
    by_cond = collections.defaultdict(lambda: collections.Counter())
    side_n = collections.Counter()
    side_usd = collections.Counter()
    for e in fills:
        q = float(e.get('size') or 0)
        px = float(e.get('price') or 0)
        by_cond[e['cond']][e['leg']] += q
        side_n[e['leg']] += q
        side_usd[e['leg']] += q * px
    both = sum(1 for v in by_cond.values() if v['yes'] and v['no'])
    buy_sh = sum(side_n.values())
    buy_usd = sum(side_usd.values())
    pcs = []
    merged = gain = 0.0
    for e in merges:
        sz = float(e.get('size') or 0)
        g = float(e.get('gain') or 0)
        merged += sz
        gain += g
        if sz > 1e-9:
            pcs.append(1.0 - g / sz)
    log = last_log_metrics(state_dir)
    return dict(
        name=os.path.basename(state_dir), fills=len(fills), buy_sh=buy_sh,
        buy_usd=buy_usd, yes_usd=side_usd['yes'], no_usd=side_usd['no'],
        conds=len(by_cond), both=both, merged=merged, gain=gain,
        pc_med=statistics.median(pcs) if pcs else None,
        settle=sum(float(e.get('pnl') or 0) for e in settles),
        flat=sum(float(e.get('pnl') or 0) for e in flats),
        **log,
    )


def fmt(s, key, pattern='{:.0f}'):
    v = s.get(key)
    return '-' if v is None else pattern.format(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dirs', nargs='*', default=[
        'data/shadow_h8s5', 'data/shadow_h8s5y10',
        'data/shadow_h8fs7', 'data/shadow_h8fs10',
        'data/shadow_h8fav6f', 'data/shadow_h8fav8595m3t15',
        'data/shadow_h8fav8595m3t30', 'data/shadow_h8fav8595m3t45',
    ])
    a = ap.parse_args()
    print('arm                  fills  buy$   NO$%  both%  merge/buy  pc_med  gain/sh  eq_mkt  quotes')
    for d in a.dirs:
        s = audit(d)
        if not s:
            continue
        no_pct = s['no_usd'] / s['buy_usd'] if s['buy_usd'] else 0.0
        both_pct = s['both'] / s['conds'] if s['conds'] else 0.0
        mr = s['merged'] / s['buy_sh'] if s['buy_sh'] else 0.0
        gps = s['gain'] / s['merged'] * 100 if s['merged'] else 0.0
        print(f"{s['name'][:20]:20} {s['fills']:6d} {s['buy_usd']:7,.0f} "
              f"{no_pct:5.1%} {both_pct:6.1%} {mr:10.1%} "
              f"{fmt(s, 'pc_med', '{:.4f}'):>6} {gps:+7.2f}c "
              f"{fmt(s, 'eq_mkt', '{:+.1f}'):>7} {fmt(s, 'quotes', '{:.0f}'):>6}")
    print('\ntarget 4x24h        -     19k-29k 83-86% 45-62%     37-45%  0.9735-0.9802  0.5-2.6c    ~$40-250/day lock')


if __name__ == '__main__':
    main()
