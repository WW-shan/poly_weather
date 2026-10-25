#!/usr/bin/env python3
"""How much capital does the weather desk actually need?

The primary arms run with CFG max_exposure=$2000 and (since 10-16) sit pinned
against it: inventory cost ~$1.93-1.94k -> only ~$60-70 of new quotes per
cycle.  This tool replays one arm's events (era-aligned to state.fills_count,
same convention as queue_check) and tracks the cost basis of open inventory
over time, then answers:

  * max / time-weighted p50 / p95 inventory cost
  * fraction of time the arm was effectively capital-blocked (cost >= cap-100)
  * net inventory BUILD RATE ($/day) -- how fast leftovers accumulate
  * what cap would have kept the arm un-blocked 95% / 99% of the time

Pure read; nothing is written.

Run: python3 scripts/capital_need.py [--dir data/shadow] [--cap 2000]
"""
import os, sys, json, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_check as qc


def replay_inventory(events):
    """[(ts, total_cost, n_open_conds)] after every event."""
    pos = {}
    series = []
    for e in events:
        c = e.get('cond')
        ev = e.get('ev')
        if not c or ev not in ('fill', 'complete', 'merge', 'flatten', 'settle'):
            continue
        if ev == 'settle':
            pos.pop(c, None)
        else:
            p = pos.setdefault(c, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            if ev == 'fill':
                leg, sz, px = e['leg'], float(e.get('size') or 0), float(e.get('price') or 0)
                p[leg] += sz
                p[leg + '_cost'] += sz * px
            elif ev == 'complete':
                leg, sz, px = e['leg'], float(e.get('size') or 0), float(e.get('price') or 0)
                p[leg] += sz
                p[leg + '_cost'] += sz * px
            elif ev == 'merge':
                m = float(e.get('size') or 0)
                ya = float(e.get('yes_avg') or 0)
                na = float(e.get('no_avg') or 0)
                if m > 0 and p['yes'] > 0 and p['no'] > 0:
                    m = min(m, p['yes'], p['no'])
                    p['yes'] -= m; p['no'] -= m
                    p['yes_cost'] -= ya * m; p['no_cost'] -= na * m
                    if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
                        pos.pop(c, None)
            elif ev == 'flatten':
                leg = e.get('leg')
                if leg not in ('yes', 'no'):
                    continue
                qty = min(float(e.get('size') or 0), p[leg])
                avg = float(e.get('avg') or 0)
                if avg <= 0 and p[leg] > 0:
                    avg = p[leg + '_cost'] / p[leg]
                p[leg] -= qty
                p[leg + '_cost'] -= avg * qty
                if p[leg] <= 1e-9:
                    p[leg] = p[leg + '_cost'] = 0.0
                if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
                    pos.pop(c, None)
        total = sum(max(0.0, q['yes_cost']) + max(0.0, q['no_cost']) for q in pos.values())
        if series and series[-1][0] == e.get('ts'):
            series[-1] = (e.get('ts'), total, len(pos))
        else:
            series.append((e.get('ts'), total, len(pos)))
    return series


def weighted_stats(series, cap, block_gap=100.0):
    if len(series) < 2:
        return {}
    dur = [(series[i + 1][0] - series[i][0], series[i][1]) for i in range(len(series) - 1)
           if series[i + 1][0] > series[i][0]]
    total_t = sum(d for d, _c in dur)
    if total_t <= 0:
        return {}
    costs = sorted((c, d) for d, c in dur)
    def wq(frac):
        acc = 0.0
        for c, d in costs:
            acc += d
            if acc >= frac * total_t:
                return c
        return costs[-1][0]
    blocked = sum(d for d, c in dur if c >= cap - block_gap) / total_t
    over = sum(d for d, c in dur if c >= cap) / total_t
    return dict(window_h=total_t / 3600.0, max=max(c for _d, c in dur),
                p50=wq(0.50), p95=wq(0.95), p99=wq(0.99),
                blocked_frac=blocked, over_frac=over,
                open_first=series[0][2], open_last=series[-1][2],
                build_per_day=(series[-1][1] - series[0][1]) / (total_t / 86400.0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='data/shadow')
    ap.add_argument('--cap', type=float, default=2000.0)
    a = ap.parse_args()
    fills, events = qc.load_fills(a.dir)
    try:
        n_have = int(json.load(open(os.path.join(a.dir, 'state.json')))['fills_count'])
        if n_have and n_have < len(fills):
            fills = fills[-n_have:]
            keep = {id(f) for f in fills}
            events = [e for e in events if e.get('ev') != 'fill' or id(e) in keep]
    except Exception:
        pass
    series = replay_inventory(events)
    s = weighted_stats(series, a.cap)
    if not s:
        print('not enough events'); return
    print(f"=== {a.dir}  cap ${a.cap:.0f}  window {s['window_h']:.1f}h "
          f"({s['window_h']/24:.1f}d)")
    print(f"  inventory cost: max ${s['max']:.0f}  p50 ${s['p50']:.0f}  "
          f"p95 ${s['p95']:.0f}  p99 ${s['p99']:.0f}")
    print(f"  blocked (>=cap-100): {s['blocked_frac']:.1%} of time   "
          f"over cap: {s['over_frac']:.1%}   open conds {s['open_first']}->{s['open_last']}")
    print(f"  net inventory build: ${s['build_per_day']:+.0f}/day")
    for target, frac in (('95%', 0.95), ('99%', 0.99)):
        print(f"  cap needed to be unblocked {target} of time: ${_cap_for(series, frac):.0f}")


def _cap_for(series, frac):
    if len(series) < 2:
        return 0.0
    dur = [(series[i + 1][0] - series[i][0], series[i][1]) for i in range(len(series) - 1)
           if series[i + 1][0] > series[i][0]]
    total_t = sum(d for d, _c in dur)
    costs = sorted((c, d) for d, c in dur)
    acc = 0.0
    for c, d in costs:
        acc += d
        if acc >= frac * total_t:
            return c
    return costs[-1][0]


if __name__ == '__main__':
    main()
