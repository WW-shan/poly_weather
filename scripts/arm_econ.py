#!/usr/bin/env python3
"""Compact economics readout for shadow arms: merge + residual settlement.

Why: `realized` alone is misleading (the target's +$39.6K is realized-only and
hides a -$119K open tail).  This tool always marks the residual with the primary
arm's historical per-share settlement rate, so an arm cannot look good just by
accumulating a lottery tail.

Usage:
  python3 scripts/arm_econ.py [--warmup-min 30] [--arms h8s5,h8fs,...]
"""
import os, sys, json, time, argparse
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from settle_projection import settle_rate_by_bucket


def bucket(px):
    return min(0.9, int(px * 10) / 10)


def load_arm(name, warmup_min):
    p = os.path.join('data', name)
    st = json.load(open(os.path.join(p, 'state.json')))
    started = st.get('started', time.time())
    cut = started + warmup_min * 60
    fills, merges, settles, flattens, completes = [], [], [], [], []
    for line in open(os.path.join(p, 'events.jsonl')):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get('ev') == 'fill' and (e.get('print_ts') or e.get('ts', 0)) >= cut:
            fills.append(e)
        elif e.get('ev') == 'merge' and e.get('ts', 0) >= cut:
            merges.append(e)
        elif e.get('ev') == 'settle' and e.get('ts', 0) >= cut:
            settles.append(e)
        elif e.get('ev') == 'flatten' and e.get('ts', 0) >= cut:
            flattens.append(e)
        elif e.get('ev') == 'complete' and e.get('ts', 0) >= cut:
            completes.append(e)
    buy = (sum(float(e['price']) * float(e['size']) for e in fills)
           + sum(float(e['price']) * float(e['size']) for e in completes))
    mg = sum(float(e.get('gain') or 0) for e in merges)
    settled = sum(float(e.get('pnl') or 0) for e in settles)
    flat = sum(float(e.get('pnl') or 0) for e in flattens)
    resid = defaultdict(lambda: [0.0, 0.0])  # (bucket, leg) -> shares, cost
    for pos in st.get('positions', {}).values():
        if pos.get('settled'):
            continue
        for leg in ('yes', 'no'):
            sh = float(pos.get(leg, 0) or 0)
            cost = float(pos.get(leg + '_cost', 0) or 0)
            if sh > 1e-9:
                k = bucket(cost / sh)
                resid[(k, leg)][0] += sh
                resid[(k, leg)][1] += cost
    return dict(name=name, age=(time.time() - started) / 3600, fills=len(fills),
                buy=buy, mg=mg, settled=settled, flat=flat,
                completes=len(completes), resid=resid, state=st)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--warmup-min', type=float, default=30)
    ap.add_argument('--arms', default='h8fav6,h8fav6f,h8fav6g,h8fav6j,h8fav6w,h8fav7,h8s5,h8c30,h8fs,h8f20,h8dg,h8y7,h8y3,h8best,h8clean,h8clean2,h8sweet,h8sweetf,h8fs7,h8join,h8join7')
    a = ap.parse_args()
    rate = settle_rate_by_bucket('data/shadow')
    names = [x.strip() for x in a.arms.split(',') if x.strip()]
    rows = []
    for n in names:
        try:
            r = load_arm('shadow_' + n, a.warmup_min)
        except Exception:
            continue
        est = 0.0; resid_cost = 0.0
        tail_yes_cost = tail_no_cost = 0.0
        for (k, leg), (sh, cost) in r['resid'].items():
            est += sh * rate.get(k, (0.0, 0))[0]
            resid_cost += cost
            if k < 0.1 and leg == 'yes':
                tail_yes_cost += cost
            if k >= 0.9 and leg == 'no':
                tail_no_cost += cost
        total = r['mg'] + r['settled'] + r['flat'] + est
        obs_h = max(r['age'] - a.warmup_min / 60, 1 / 60)
        rows.append(dict(r, est=est, resid_cost=resid_cost, total=total,
                         tail_yes=tail_yes_cost, tail_no=tail_no_cost,
                         fpm=r['fills'] / obs_h / 60,
                         netvol=total / r['buy'] if r['buy'] else 0,
                         netday=total / obs_h * 24))
    rows.sort(key=lambda x: -x['netvol'])
    print(f"warmup {a.warmup_min:.0f}m; settlement rates from data/shadow; "
          f"total = merge gain + settled + projected residual")
    hdr = (f"{'arm':10}{'age':>5}{'f/min':>6}{'buy$':>8}{'mergeG':>8}{'mg%':>7}"
           f"{'flat$':>8}{'resid$':>7}{'settleProj':>11}{'total$':>8}{'net/vol':>8}"
           f"{'net/day':>9}{'tailYES$':>9}{'NOins$':>8}")
    print(hdr)
    for x in rows:
        print(f"{x['name']:10}{x['age']:5.1f}{x['fpm']:6.2f}{x['buy']:8.0f}{x['mg']:8.2f}"
              f"{100*x['mg']/x['buy'] if x['buy'] else 0:7.1f}{x['flat']:8.2f}{x['resid_cost']:7.0f}"
              f"{x['est']:11.2f}{x['total']:8.2f}{100*x['netvol']:8.2f}"
              f"{x['netday']:9.2f}{x['tail_yes']:9.0f}{x['tail_no']:8.0f}")


if __name__ == '__main__':
    main()
