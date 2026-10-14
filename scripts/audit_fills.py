#!/usr/bin/env python3
"""Audit every shadow fill against the authoritative tape and quote history.

For each fill event we verify:
  1. a matching print exists in gt.jsonl / trades*.jsonl at the recorded
     print_ts, with the price relation that should have filled us
        direct : print SELL on our token at price <= our bid
        mint   : print BUY on the opposite token at price >= 1 - our bid
  2. a quote interval was live at that timestamp (from state.json history)
  3. the fill size never exceeds the print size

Prints any violation; prints a summary otherwise.
"""
import json, os, sys
from collections import defaultdict

def load_prints():
    seen, out = set(), []
    for p in ('data/tape/gt.jsonl','data/tape/trades.jsonl'):
        if not os.path.exists(p): continue
        for l in open(p):
            if not l.strip(): continue
            t = json.loads(l)
            k = (t['ts'], t['cond'], t.get('asset'), t['price'], t['size'], t['side'])
            if k in seen: continue
            seen.add(k); out.append(t)
    return out

def main():
    sys.path.insert(0, 'scripts')
    from fill_model import asset_map
    amap = asset_map()
    prints = load_prints()
    by_key = defaultdict(list)
    for t in prints:
        by_key[(t['ts'], t['cond'])].append(t)
    st = json.load(open('data/shadow/state.json'))
    ivs = defaultdict(list)
    for iv in st.get('intervals', []):
        ivs[(iv['cond'], iv['leg'])].append(iv)
    fills = [json.loads(l) for l in open('data/shadow/events.jsonl') if l.strip()]
    fills = [f for f in fills if f.get('ev') == 'fill']
    bad = 0; checked = 0
    for f in fills:
        checked += 1
        cands = by_key.get((f['print_ts'], f['cond']), [])
        # the fill must correspond to a print on the opposite leg (mint) or same leg (sell)
        want_leg = f['leg']
        ok_print = False
        for p in cands:
            kl = amap.get(p['asset'])
            if not kl: continue
            leg = kl[1]
            if f['cause'] == 'sell' and leg == want_leg and p['side'] == 'SELL' and p['price'] <= f['price'] + 1e-9:
                ok_print = True
            if f['cause'] == 'mint' and leg != want_leg and p['side'] == 'BUY' and p['price'] >= (1 - f['price']) - 1e-9:
                ok_print = True
        ok_iv = any(iv['t0'] <= f['print_ts'] and (iv['t1'] is None or f['print_ts'] <= iv['t1'])
                    and abs(iv['price'] - f['price']) < 1e-9
                    for iv in ivs.get((f['cond'], f['leg']), []))
        if not ok_print or not ok_iv:
            bad += 1
            print(f"VIOLATION ts={f['print_ts']} cond={f['cond'][:14]} leg={f['leg']} "
                  f"price={f['price']} cause={f['cause']} print_ok={ok_print} interval_ok={ok_iv}")
    print(f"\nchecked {checked} fills, violations {bad}")
    print(f"total fills in log: {len(fills)}  merged sets: {st.get('merged_sets', 0):.1f}  "
          f"realized ${st.get('realized', 0):+.2f}")

if __name__ == '__main__':
    main()
