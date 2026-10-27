#!/usr/bin/env python3
"""Mark a settlement cohort to the CURRENT CLOB price (FINDINGS §66).

The pre-registration (§64) freezes the book snapshot at registration time.  A
cohort that is about to resolve usually converges before it resolves: once the
observation day is over, the losing buckets quote at ~0.001 and the winning ones
at ~0.999.  That makes the mark a very good estimate of the settlement -- and a
decisive test of `eq_wx` (our model's mark) in the hours BEFORE the redemption
actually lands.

  python3 scripts/cohort_mark.py --end 2026-10-14T12:00:00Z
  python3 scripts/cohort_mark.py --end 2026-10-14T12:00:00Z --json

Read-only.  Uses pmlib.fetch (cached) against clob.polymarket.com.
"""
import os, sys, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib
from pmlib import fetch


def clob_yes_price(cond):
    """(yes_price, closed, source) from the CLOB market record, or (None, ...)."""
    try:
        d = fetch(f"https://clob.polymarket.com/markets/{cond}", force=False)
    except Exception as e:
        return None, None, f"error:{type(e).__name__}"
    if not isinstance(d, dict):
        return None, None, "no-record"
    toks = {str(t.get('outcome', '')).lower(): t for t in (d.get('tokens') or [])}
    y, n = toks.get('yes'), toks.get('no')
    if not y or not n:
        return None, d.get('closed'), "no-tokens"
    py, pn = y.get('price'), n.get('price')
    if py is not None and pn is not None and abs((float(py) + float(pn)) - 1.0) < 0.05:
        return float(py), d.get('closed'), 'clob'
    # fall back to a winner flag only if the market has RESOLVED: closed with
    # winner=false on BOTH tokens means "waiting for resolution", and marking
    # yes=0 there would claim the NO side is a certain dollar (FINDINGS §68).
    if d.get('closed') and 'winner' in y:
        wy, wn = bool(y['winner']), bool(n.get('winner'))
        if wy != wn:
            return (1.0 if wy else 0.0), True, 'winner'
        return None, True, 'unresolved'
    return (float(py) if py is not None else None), d.get('closed'), 'partial'


def mark(state_path, end, limit=None, quiet=False):
    st = pmlib.load_json_strict(state_path)
    if not isinstance(st, dict) or not isinstance(st.get('positions') or {}, dict):
        raise ValueError(f'{state_path}: invalid state structure')
    rows = [(c, p) for c, p in st.get('positions', {}).items()
            if (p['yes'] or p['no']) and p.get('end') == end]
    rows.sort(key=lambda kv: -(kv[1]['yes_cost'] + kv[1]['no_cost']))
    if limit:
        rows = rows[:limit]
    out, miss = [], 0
    for i, (c, p) in enumerate(rows):
        py, closed, src = clob_yes_price(c)
        if py is None:
            miss += 1
        if not quiet and (i + 1) % 25 == 0:
            print(f"    … {i+1}/{len(rows)}", flush=True)
        out.append(dict(cond=c, yes=p['yes'], no=p['no'],
                        cost=p['yes_cost'] + p['no_cost'],
                        yes_cost=p['yes_cost'], no_cost=p['no_cost'],
                        p_yes=py, closed=closed, src=src,
                        mark=None if py is None else round(p['yes'] * py + p['no'] * (1 - py), 4)))
    return out, miss


def summarize(rows, label):
    ok = [r for r in rows if r['mark'] is not None]
    cost = sum(r['cost'] for r in rows)
    mark = sum(r['mark'] for r in ok)
    dead = [r for r in ok if r['p_yes'] < 0.02]
    lock = [r for r in ok if r['p_yes'] > 0.98]
    cont = [r for r in ok if r not in dead and r not in lock]
    print(f"  {label:<10} n={len(ok):3d}  cost ${cost:8.2f}  current mark ${mark:8.2f}"
          f"  (pnl {mark-cost:+8.2f}, {100*(mark-cost)/cost if cost else 0:+.1f}%)")
    for name, grp in (('dead<2c', dead), ('locked>98c', lock), ('contested', cont)):
        if not grp:
            continue
        c = sum(r['cost'] for r in grp); m = sum(r['mark'] for r in grp)
        print(f"      {name:<10} n={len(grp):3d}  cost ${c:7.2f}  mark ${m:7.2f}  ({m-c:+7.2f})")
    return cost, mark


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--end', default='2026-10-14T12:00:00Z')
    ap.add_argument('--state', nargs='+', default=['data/shadow/state.json',
                                                   'data/shadow_vg/state.json'])
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    allrows = []
    for sp in a.state:
        if not os.path.exists(sp):
            continue
        print(f"== {sp}  end={a.end}")
        rows, miss = mark(sp, a.end, a.limit)
        if miss:
            print(f"  ({miss} positions had no usable CLOB price)")
        summarize(rows, os.path.dirname(sp))
        allrows += rows
    if len(a.state) > 1 and len({os.path.dirname(s) for s in a.state}) > 1:
        seen, merged = set(), []
        for r in allrows:                     # avoid double counting a shared bucket
            if r['cond'] in seen:
                continue
            seen.add(r['cond']); merged.append(r)
        print("== union (unique conditions)")
        summarize(merged, 'union')
    if a.json:
        print(json.dumps(allrows, indent=1))


if __name__ == '__main__':
    main()
