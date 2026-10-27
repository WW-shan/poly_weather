#!/usr/bin/env python3
"""Reconcile a shadow state's open inventory against actual settlement.

For every position still held in a shadow state file, fetch the market's
resolution from the CLOB (/markets/<conditionId> -> tokens[].winner) and compute
the cash that inventory would redeem for.  This is the decisive test of the
weather layer: the shadow's reported `eq_wx` (open inventory marked at the
weather p_yes) must materialise as real settlement cash.

  python3 scripts/reconcile_settle.py                       # current state
  python3 scripts/reconcile_settle.py --state data/shadow/state_phantomloss_*.json
"""
import sys, os, json, glob, argparse, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pmlib import fetch, resolved_winner, market_due, load_json_strict

_MEM = {}

def winner_of(cond):
    # closed-market resolutions are immutable -> cached on disk (pmlib.resolved_winner)
    return resolved_winner(cond, _MEM)


def load_state(path):
    st = load_json_strict(path)
    if not isinstance(st, dict) or not isinstance(st.get('positions') or {}, dict):
        raise ValueError(f'{path}: invalid state structure')
    return st

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', default='data/shadow/state.json')
    a = ap.parse_args()
    paths = glob.glob(a.state)
    if not paths: print("no state file:", a.state); return
    st = load_state(sorted(paths)[-1])
    print(f"state: {sorted(paths)[-1]}   cycle {st.get('cycle')}   cash {st.get('cash'):.2f} "
          f"realized {st.get('realized'):.2f}   eq_wx {st.get('eq_wx')}")
    pos = {c: p for c, p in st.get('positions', {}).items() if p['yes'] > 0 or p['no'] > 0}
    print(f"open positions: {len(pos)}")
    settled_pay = settled_cost = 0.0
    n_closed = 0
    open_left = []
    now = time.time()
    for cond, p in sorted(pos.items(), key=lambda kv: -(kv[1]['yes_cost'] + kv[1]['no_cost'])):
        if not market_due(p.get('end'), now):     # cannot be resolved yet
            open_left.append((cond, p)); continue
        w = winner_of(cond)
        cost = p['yes_cost'] + p['no_cost']
        if w is None:
            open_left.append((cond, p)); continue
        py, pn = (1.0 if w['yes'] else 0.0), (1.0 if w['no'] else 0.0)
        pay = p['yes'] * py + p['no'] * pn
        pnl = pay - cost
        settled_pay += pay; settled_cost += cost; n_closed += 1
        tag = "YES" if w['yes'] else "NO "
        print(f"  {cond[:12]}  winner={tag}  yes {p['yes']:7.2f}@{p['yes_cost']/max(p['yes'],1e-9):.3f} "
              f"no {p['no']:7.2f}@{p['no_cost']/max(p['no'],1e-9):.3f}  "
              f"cost {cost:7.2f} -> pay {pay:7.2f}  pnl {pnl:+7.2f}")
    print(f"\nclosed positions: {n_closed}   cost ${settled_cost:.2f} -> pay ${settled_pay:.2f}  "
          f"settlement pnl {settled_pay - settled_cost:+.2f}")
    if open_left:
        oc = sum(p['yes_cost'] + p['no_cost'] for _, p in open_left)
        osz = sum(p['yes'] + p['no'] for _, p in open_left)
        print(f"still open: {len(open_left)} positions   cost ${oc:.2f}   {osz:.1f} shares")
    # the shadow's prediction for the WHOLE book
    pred_open = (st.get('eq_wx') or 0) - (st.get('cash') or 0)
    print(f"\nshadow eq_wx {st.get('eq_wx')}  - cash {st.get('cash'):.2f}  = predicted open value ${pred_open:.2f}")
    if n_closed:
        print(f"realised on closed book: ${settled_pay:.2f}  (vs predicted share of open value)")

if __name__ == '__main__':
    main()
