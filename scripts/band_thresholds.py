#!/usr/bin/env python3
"""Threshold scan for the NO 0.85-0.95 band: 3h stability vs capacity.

For each |mom3| threshold, apply NO spread<2c and report total edge, shares,
A/B half-sample edge, and capped capacity at size 15/30.  Looks for a middle
ground between stable3 (high edge, low capacity) and nontoxic (more capacity,
less stable).
Run: python3 scripts/band_thresholds.py
"""
import os, sys, json, datetime, bisect, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm

def main():
    end = {}
    for line in open('data/tape/universe_hist.jsonl'):
        try: d = json.loads(line)
        except Exception: continue
        for r in d.get('rows', []):
            if r.get('conditionId') and r.get('end'):
                try:
                    end[r['conditionId']] = datetime.datetime.strptime(
                        r['end'], '%Y-%m-%dT%H:%M:%SZ').replace(
                        tzinfo=datetime.timezone.utc).timestamp()
                except Exception: pass
    settled = json.load(open('data/settled_cache.json'))
    prints = fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
    books = fm.load_books(); amap = fm.asset_map()
    cfg = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.70, max_spread=0.15,
               min_leg_price=0.85, max_leg_price=0.95)
    r = fm.run(ticks=1, cfg=cfg, prints=prints, books=books, amap=amap,
               return_fills=True)
    fills = []
    for (c, leg), rows in (r or {}).get('fills_by_leg', {}).items():
        for ts, px, sz in rows:
            fills.append((c, ts, px, sz))
    conds = {c for c, _, _, _ in fills}
    series = collections.defaultdict(list)
    for b in books:
        c = b.get('cond')
        if c not in conds: continue
        try:
            series[c].append((b['ts'], (b['no_bid'] + b['no_ask']) / 2,
                              b['no_ask'] - b['no_bid']))
        except Exception: pass
    for c in series: series[c].sort()

    def at(c, ts):
        s = series.get(c)
        if not s: return None
        i = bisect.bisect_right(s, (ts, 2, 2)) - 1
        return s[i] if i >= 0 and ts - s[i][0] <= 900 else None

    recs = []
    for c, ts, px, sz in fills:
        if c not in settled or c not in end: continue
        cur = at(c, ts); m3 = at(c, ts - 10800)
        if not cur or not m3: continue
        m1 = at(c, ts - 3600)
        recs.append(dict(c=c, ts=ts, px=px, sz=sz, end=end[c],
                         win=1.0 if settled[c].get('no') else 0.0,
                         spread=cur[2], mom3=cur[1] - m3[1],
                         mom1=(cur[1] - m1[1]) if m1 else None))
    span_days = max(1.0 / 24.0, (max(x['ts'] for x in recs) - min(x['ts'] for x in recs)) / 86400.0)
    print(f'base fills {len(recs)} print shares {sum(x["sz"] for x in recs):,.0f} over {span_days:.2f}d')
    print(f"{'rule':>18} {'n':>5} {'print_sh':>9} {'edge':>7} {'win':>6} {'A':>7} {'B':>7} "
          f"{'sh/d15':>7} {'cost/d15':>9} {'$/d15':>7} {'$/d30':>7}")
    rules = [(f'|mom3|<={t:.3f}', lambda x, t=t: abs(x['mom3']) <= t) for t in (0.01, 0.015, 0.02, 0.03, 0.05)]
    rules += [(f'mom1<={t:.3f}', lambda x, t=t: x['mom1'] is not None and x['mom1'] <= t) for t in (0.005, 0.01, 0.02)]
    for name, fn in rules:
        rows = [x for x in recs if x['spread'] < 0.02 and fn(x)]
        if not rows: continue
        sh = sum(x['sz'] for x in rows)
        pnl = sum(x['sz'] * (x['win'] - x['px']) for x in rows)
        ah = [x for x in rows if datetime.datetime.utcfromtimestamp(x['ts']).strftime('%m-%d') <= '10-17']
        bh = [x for x in rows if datetime.datetime.utcfromtimestamp(x['ts']).strftime('%m-%d') > '10-17']
        def edge(rs):
            s = sum(x['sz'] for x in rs)
            return (sum(x['sz'] * (x['win'] - x['px']) for x in rs) / s * 100) if s else 0
        def cap(S):
            return sum(min(x['sz'], S) * (x['win'] - x['px']) for x in rows) / span_days
        def cap_sh(S):
            return sum(min(x['sz'], S) for x in rows) / span_days
        def cap_cost(S):
            return sum(min(x['sz'], S) * x['px'] for x in rows) / span_days
        print(f'{name:>18} {len(rows):5d} {sh:8,.0f} {pnl/sh*100:+7.2f}c '
              f'{sum(x["sz"]*x["win"] for x in rows)/sh:6.1%} '
              f'{edge(ah):+7.2f} {edge(bh):+7.2f} {cap_sh(15):7,.0f} '
              f'{cap_cost(15):9,.0f} {cap(15):7.0f} {cap(30):7.0f}')

if __name__ == '__main__':
    main()
