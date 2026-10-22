#!/usr/bin/env python3
"""Capacity of a band+filter at realistic quote sizes.

fill_model fills the whole print size (infinite depth).  Real orders are capped
at our quote size, so this tool re-caps each fill at S shares and reports
shares/day, $/day and capital/day for S=5..45.

Run: python3 scripts/band_capacity.py --lo 0.90 --hi 0.95 --filter stable
     python3 scripts/band_capacity.py --lo 0.85 --hi 0.95 --filter stable
"""
import os, sys, json, datetime, bisect, collections, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lo', type=float, default=0.90)
    ap.add_argument('--hi', type=float, default=0.95)
    ap.add_argument('--filter', choices=['stable', 'nontoxic', 'none'], default='stable')
    a = ap.parse_args()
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
               min_leg_price=a.lo, max_leg_price=a.hi)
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

    rows = []
    for c, ts, px, sz in fills:
        if c not in settled or c not in end: continue
        cur = at(c, ts); m3 = at(c, ts - 10800)
        if not cur: continue
        mom3 = (cur[1] - m3[1]) if m3 else None
        spread = cur[2]
        if a.filter == 'stable':
            if mom3 is None or abs(mom3) > 0.01 or spread >= 0.02: continue
        elif a.filter == 'nontoxic':
            m1 = at(c, ts - 3600)
            mom1 = (cur[1] - m1[1]) if m1 else None
            if ((mom1 is not None and mom1 > 0.02) or
                (mom3 is not None and (mom3 > 0.05 or mom3 < -0.05)) or
                spread >= 0.02):
                continue
        rows.append((c, ts, px, sz, 1.0 if settled[c].get('no') else 0.0))
    # Use the actual fill span.  The old hard-coded 5.0 came from a shorter
    # tape window and overstated daily capacity by ~45%.
    n_days = max(1.0 / 24.0, (max(x[1] for x in rows) - min(x[1] for x in rows)) / 86400.0)
    print(f'band {a.lo:.2f}-{a.hi:.2f} filter={a.filter}: '
          f'{len(rows)} fills, {len({x[0] for x in rows})} conds, '
          f'{sum(x[3] for x in rows):,.0f} print shares over {n_days:.2f}d')
    print(f"{'size':>5} {'cap_sh':>9} {'sh/day':>8} {'$/day':>8} {'cost/day':>10} {'win':>8}")
    for S in (5, 10, 15, 20, 30, 45):
        sh = sum(min(x[3], S) for x in rows)
        pnl = sum(min(x[3], S) * (x[4] - x[2]) for x in rows)
        cost = sum(min(x[3], S) * x[2] for x in rows)
        pay = sum(min(x[3], S) * x[4] for x in rows)
        print(f'{S:5d} {sh:9,.0f} {sh/n_days:8,.0f} {pnl/n_days:8,.1f} {cost/n_days:10,.0f} {pay/sh:8.2%}')


if __name__ == '__main__':
    main()
