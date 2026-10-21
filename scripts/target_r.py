#!/usr/bin/env python3
"""Realized pairing rate r -- target desk vs our shadow desk, same methodology.

r = P(both legs filled | at least one leg filled), per condition.

Why this tool exists
--------------------
`fill_model.py` measures r as a *counterfactual* (would a resting improve1 bid
have filled?) against the tape, and that number is right-censored by how long we
have been recording.  Reading 0.25 against a break-even of 0.333 looked fatal,
but it was an artefact: pairing simply takes hours.

The clean way to check the strategy is to apply ONE estimator to BOTH desks'
realized fills.  The target desk (proven +$38.2K) is the benchmark.  If our
realized r tracks theirs at equal observation windows, we are on track.

  target fills : data/activity_*.json   (their own trade history)
  our fills    : data/shadow/events.jsonl  (ev=fill)

Two views:
  trailing W   conditions with a fill in [t_end-W, t_end]   (right-censored)
  uncensored   conditions whose FIRST fill is >= W before t_end (full time to pair)
"""
import json, glob, re, sys, os, time, argparse

def load_target():
    rows = []
    for f in sorted(glob.glob('data/activity_*.json')):
        raw = open(f, encoding='utf-8', errors='replace').read()
        raw = re.sub(r'\\(?!["\\/bfnrtu])', '', raw)
        try: d = json.loads(raw)
        except Exception: continue
        if isinstance(d, list): rows += d
    seen, out = set(), []
    for r in rows:
        if r.get('type') != 'TRADE' or not r.get('conditionId'): continue
        k = (r.get('transactionHash'), r.get('asset'), r.get('size'), r.get('price'))
        if k in seen: continue
        seen.add(k)
        out.append((r['conditionId'], r.get('outcome', ''), r['timestamp']))
    return out

def load_ours(p='data/shadow/events.jsonl'):
    if not os.path.exists(p): return []
    out = []
    for l in open(p):
        if not l.strip(): continue
        e = json.loads(l)
        if e.get('ev') == 'fill':
            out.append((e['cond'], e['leg'], e['print_ts']))
    return out

def r_trailing(rows, W, t_end):
    lo = t_end - W
    legs = {}
    for cond, leg, ts in rows:
        if lo <= ts <= t_end: legs.setdefault(cond, set()).add(leg)
    b = sum(1 for v in legs.values() if len(v) >= 2)
    o = sum(1 for v in legs.values() if len(v) == 1)
    return b, o

def r_uncensored(rows, W, t_end):
    hi = t_end - W
    legs = {}
    for cond, leg, ts in rows:
        if ts <= hi: legs.setdefault(cond, set()).add(leg)
    b = sum(1 for v in legs.values() if len(v) >= 2)
    o = sum(1 for v in legs.values() if len(v) == 1)
    return b, o

def line(name, rows):
    if not rows:
        print(f"{name}: no fills"); return
    ts = [t for _, _, t in rows]
    t_end, t0 = max(ts), min(ts)
    print(f"\n{name}: {len(rows)} fills over {(t_end-t0)/3600:.2f}h  "
          f"({time.strftime('%m-%d %H:%M', time.localtime(t0))} -> "
          f"{time.strftime('%m-%d %H:%M', time.localtime(t_end))})")
    print(f"  {'window':>8}{'conds':>8}{'both':>7}{'one':>7}{'r':>8}")
    for W in (600, 1800, 3600, 7200, 14400, 28800, 72000):
        b, o = r_trailing(rows, W, t_end)
        n = b + o
        if n == 0: continue
        print(f"  {W/3600:>7.1f}h{n:>8}{b:>7}{o:>7}{(b/n if n else 0):>8.3f}")
    print(f"  {'--uncensored--':>8}")
    for W in (1800, 3600, 7200):
        b, o = r_uncensored(rows, W, t_end)
        n = b + o
        if n == 0: continue
        print(f"  {W/3600:>7.1f}h{n:>8}{b:>7}{o:>7}{(b/n if n else 0):>8.3f}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dirs', nargs='+', default=['data/shadow'],
                    help='shadow state dirs to compare against the target')
    a = ap.parse_args()
    tgt = load_target()
    print("=" * 62)
    print("REALIZED pairing rate r  (both legs | >=1 leg), break-even = 0.333")
    print("=" * 62)
    line("TARGET desk (benchmark, +$38.2K)", tgt)
    arms = {}
    for d in a.dirs:
        rows = load_ours(os.path.join(d, 'events.jsonl'))
        arms[d] = rows
        line(f"OUR {d}", rows)
    # side-by-side at matched short windows
    if tgt:
        te = max(t for _, _, t in tgt)
        for d, ours in arms.items():
            if not ours:
                continue
            to = max(t for _, _, t in ours)
            print(f"\n== matched trailing windows: target vs {d} ==")
            print(f"  {'window':>8}{'target r':>10}{'n':>6}{'ours r':>9}{'n':>6}")
            for W in (900, 1800, 3600, 7200):
                bt, ot = r_trailing(tgt, W, te)
                bo, oo = r_trailing(ours, W, to)
                nt, no = bt + ot, bo + oo
                print(f"  {W/3600:>7.1f}h{(bt/nt if nt else 0):>10.3f}{nt:>6}"
                      f"{(bo/no if no else 0):>9.3f}{no:>6}")

if __name__ == '__main__':
    main()
