#!/usr/bin/env python3
"""Reverse-engineer the reference address's operating rhythm and compare it to
our shadow arm: fills/condition, inter-fill gap, pair-completion latency,
merge latency, size distribution, and concurrent-condition breadth.
"""
import os, sys, json, time, statistics as st
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import datetime as dt
from load_all import load_all


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None


def summarize(name, fills, merges, span_h):
    """fills: list of (cond, leg, ts, size, price); merges: list of (cond, ts)."""
    byc = defaultdict(list)
    for c, leg, ts, sz, px in fills:
        byc[c].append((ts, leg, sz, px))
    n_fills = len(fills)
    per_cond = [len(v) for v in byc.values()]
    gaps = []
    for v in byc.values():
        v.sort()
        for a, b in zip(v, v[1:]):
            gaps.append(b[0] - a[0])
    # pair-completion latency: first fill -> first moment both legs exist
    pair_lat = []
    for v in byc.values():
        v.sort()
        seen = set(); t_first = v[0][0]; t_both = None
        for ts, leg, _, _ in v:
            seen.add(leg)
            if len(seen) >= 2:
                t_both = ts; break
        if t_both is not None:
            pair_lat.append(t_both - t_first)
    # merge latency: first merge after first pair completion
    mby = defaultdict(list)
    for c, ts in merges:
        mby[c].append(ts)
    merge_lat = []
    for c, v in byc.items():
        v.sort(); seen = set(); t_first = v[0][0]; t_both = None
        for ts, leg, _, _ in v:
            seen.add(leg)
            if len(seen) >= 2:
                t_both = ts; break
        if t_both is None or c not in mby:
            continue
        later = [t for t in mby[c] if t >= t_both]
        if later:
            merge_lat.append(min(later) - t_both)
    sizes = [f[3] for f in fills]
    prices = [f[4] for f in fills]
    # breadth: distinct conditions active per 30-min window
    if fills:
        t0 = min(f[2] for f in fills); t1 = max(f[2] for f in fills)
        wins = defaultdict(set)
        for c, leg, ts, sz, px in fills:
            wins[int((ts - t0) // 1800)].add(c)
        breadth = [len(v) for v in wins.values()]
    else:
        breadth = []
    print(f"\n=== {name}  ({span_h:.1f}h) ===")
    print(f"  fills={n_fills}  conditions={len(byc)}  fills/min={n_fills/span_h/60:.2f}")
    print(f"  fills/condition: median {st.median(per_cond):.0f}  p90 {q(per_cond,.9):.0f}  max {max(per_cond)}")
    print(f"  inter-fill gap (same cond): median {st.median(gaps):.0f}s  p25 {q(gaps,.25):.0f}s  p75 {q(gaps,.75):.0f}s" if gaps else "  no gaps")
    if pair_lat:
        print(f"  pair-completion latency: median {st.median(pair_lat):.0f}s  p25 {q(pair_lat,.25):.0f}s  p75 {q(pair_lat,.75):.0f}s  n={len(pair_lat)}")
    if merge_lat:
        print(f"  merge latency (pair->merge): median {st.median(merge_lat):.0f}s  p25 {q(merge_lat,.25):.0f}s  p75 {q(merge_lat,.75):.0f}s  n={len(merge_lat)}")
    print(f"  size: mean {st.mean(sizes):.1f}  median {st.median(sizes):.0f}  p90 {q(sizes,.9):.0f}  max {max(sizes):.0f}")
    print(f"  price: mean {st.mean(prices):.3f}  median {st.median(prices):.3f}")
    if breadth:
        print(f"  active conditions per 30min: median {st.median(breadth):.0f}  p90 {q(breadth,.9):.0f}")


def main():
    lo = int(dt.datetime(2026, 10, 12, 16, tzinfo=dt.timezone.utc).timestamp())
    hi = int(dt.datetime(2026, 10, 13, 13, tzinfo=dt.timezone.utc).timestamp())
    rows = [r for r in load_all() if lo <= r.get('timestamp', 0) < hi]
    tf = [(r['conditionId'], 'yes' if int(r.get('outcomeIndex', 0)) == 0 else 'no',
           r['timestamp'], float(r['size']), float(r['price']))
          for r in rows if r.get('type') == 'TRADE']
    tm = [(r['conditionId'], r['timestamp']) for r in rows if r.get('type') == 'MERGE']
    span = (max(r['timestamp'] for r in rows) - min(r['timestamp'] for r in rows)) / 3600
    summarize('TARGET 0x496f76', tf, tm, span)

    a = 'data/shadow_h8s5'
    ev = [json.loads(l) for l in open(a + '/events.jsonl') if l.strip()]
    f = [(e['cond'], e['leg'], e.get('print_ts') or e['ts'], float(e['size']), float(e['price']))
         for e in ev if e.get('ev') == 'fill']
    m = [(e['cond'], e.get('ts')) for e in ev if e.get('ev') == 'merge']
    stt = json.load(open(a + '/state.json'))
    age = (time.time() - stt.get('started', time.time())) / 3600
    summarize('OURS h8s5', f, m, age)


if __name__ == '__main__':
    main()
