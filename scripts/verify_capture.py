#!/usr/bin/env python3
"""Measure how complete our tape is, against per-market ground truth.

For a sample of markets we pull the authoritative per-market trade list from
data-api and compare it with what the global-feed recorder captured in the
same time window.  Prints the capture rate so we know whether fill-rate
measurements can be trusted.
"""
import sys, os, json, time, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import fetch

def load_tape(path='data/tape/trades.jsonl'):
    seen, out = set(), []
    if not os.path.exists(path): return out
    for l in open(path):
        if not l.strip(): continue
        t = json.loads(l)
        k = (t['ts'], t['cond'], t.get('asset'), t['price'], t['size'], t['side'])
        if k in seen: continue
        seen.add(k); out.append(t)
    return out

def main(n=12, minutes=20):
    tape = load_tape()
    if not tape:
        print("tape empty"); return
    t_lo, t_hi = min(t['ts'] for t in tape), max(t['ts'] for t in tape)
    t_lo = max(t_lo, t_hi - minutes*60)
    by_mkt = {}
    for t in tape:
        if t['ts'] >= t_lo: by_mkt.setdefault(t['cond'], []).append(t)
    cands = sorted(by_mkt, key=lambda c: -len(by_mkt[c]))[:n]
    tot_true = tot_got = 0
    print(f"window {minutes} min   tape trades {len(tape)}  markets with data {len(by_mkt)}\n")
    print(f"{'market':<16}{'tape':>6}{'truth':>7}{'captured':>10}")
    for c in cands:
        d = fetch(f'https://data-api.polymarket.com/trades?limit=500&market={c}', force=True) or []
        truth = [x for x in d if t_lo <= x['timestamp'] <= t_hi]
        tk = {(x['ts'], x['price'], x['size'], x['side']) for x in by_mkt[c]}
        got = 0
        for x in truth:
            if (x['timestamp'], x['price'], x['size'], x['side']) in tk: got += 1
        tot_true += len(truth); tot_got += got
        print(f"{c[:16]:<16}{len(by_mkt[c]):>6}{len(truth):>7}{got:>10}")
    if tot_true:
        print(f"\noverall capture rate: {tot_got}/{tot_true} = {100*tot_got/tot_true:.0f}%")
    else:
        print("\nno ground-truth trades in window")

if __name__ == '__main__':
    main()
