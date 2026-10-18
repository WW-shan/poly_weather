#!/usr/bin/env python3
"""Bounds on a cohort's A/B delta from its still-unresolved conditions.

The live batch delta is only final once every condition settles.  This tool
replays the corrected (print-size-capped) ledger, then enumerates YES/NO for
each remaining condition and reports the min/max contribution to
``sym - vg``.  A bound entirely above/below zero proves the batch direction
without guessing the missing outcomes.

Run: python3 scripts/cohort_bounds.py --cohort 2026-10-16T12:00:00Z
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repair_replay as rr
from cohort_preview import cond_end_map


def pnl_if(pos, winner):
    """P&L for one binary position if ``winner`` is 'yes' or 'no'."""
    yes = float(pos.get('yes') or 0)
    no = float(pos.get('no') or 0)
    cost = float(pos.get('yes_cost') or 0) + float(pos.get('no_cost') or 0)
    return (yes if winner == 'yes' else no) - cost


def bounds(positions_by_arm, ends, cohort, arms=('data/shadow', 'data/shadow_vg')):
    """(lo, hi, rows) for unresolved conditions in one cohort.

    ``positions_by_arm`` maps arm -> corrected replay positions.  The delta is
    always sym minus vg; a missing position contributes zero.
    """
    sym, vg = arms
    conds = set()
    for arm in arms:
        for c, p in (positions_by_arm.get(arm) or {}).items():
            if ends.get(c) == cohort and (p.get('yes', 0) > 1e-9 or p.get('no', 0) > 1e-9):
                conds.add(c)
    lo = hi = 0.0
    rows = []
    for c in sorted(conds):
        sy = pnl_if(positions_by_arm.get(sym, {}).get(c, {}), 'yes')
        sn = pnl_if(positions_by_arm.get(sym, {}).get(c, {}), 'no')
        vy = pnl_if(positions_by_arm.get(vg, {}).get(c, {}), 'yes')
        vn = pnl_if(positions_by_arm.get(vg, {}).get(c, {}), 'no')
        dy, dn = sy - vy, sn - vn
        lo += min(dy, dn)
        hi += max(dy, dn)
        rows.append(dict(cond=c, yes_delta=round(dy, 6), no_delta=round(dn, 6),
                         lo=round(min(dy, dn), 6), hi=round(max(dy, dn), 6)))
    return round(lo, 6), round(hi, 6), rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', nargs='+', required=True)
    ap.add_argument('--arms', nargs=2, default=['data/shadow', 'data/shadow_vg'])
    ap.add_argument('--prints', nargs='+',
                    default=['data/tape/gt.jsonl', 'data/tape/trades.jsonl'])
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    ends = cond_end_map()[0]
    out = {}
    for cohort in a.cohort:
        replayed = {}
        for arm in a.arms:
            st = json.load(open(os.path.join(arm, 'state.json')))
            ev = [json.loads(l) for l in open(os.path.join(arm, 'events.jsonl')) if l.strip()]
            replayed[arm] = rr.replay(ev, rr.print_sizes(a.prints),
                                      since=int(st.get('started', 0) or 0), ends=ends)
        cur = replayed[a.arms[0]]['cohort'].get(cohort, 0.0) - \
              replayed[a.arms[1]]['cohort'].get(cohort, 0.0)
        lo, hi, rows = bounds({k: v['positions'] for k, v in replayed.items()},
                              ends, cohort, tuple(a.arms))
        total_lo, total_hi = round(cur + lo, 2), round(cur + hi, 2)
        verdict = ('SYMMETRIC WINS IN ALL OUTCOMES' if total_lo > 0 else
                   'VALUE GATE WINS IN ALL OUTCOMES' if total_hi < 0 else
                   'UNRESOLVED (direction can flip)')
        out[cohort] = dict(current_delta=round(cur, 2), unresolved=len(rows),
                           unresolved_lo=lo, unresolved_hi=hi,
                           total_lo=total_lo, total_hi=total_hi,
                           verdict=verdict, rows=rows)
        print(f"cohort {cohort}")
        print(f"  corrected current Δbatch {cur:+.2f}; unresolved {len(rows)}")
        print(f"  unresolved contribution [{lo:+.2f}, {hi:+.2f}]")
        print(f"  total range [{total_lo:+.2f}, {total_hi:+.2f}] -> {verdict}")
    if a.json:
        json.dump(out, open(a.json, 'w'), indent=1)


if __name__ == '__main__':
    main()
