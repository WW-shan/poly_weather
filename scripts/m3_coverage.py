#!/usr/bin/env python3
"""Historical coverage and size-cap replay for the m3t band.

fill_model counts every qualifying print, but the arm only posts ~18 quotes at a
time.  For each m3t fill, rebuild the book at that instant and call the REAL
shadow.make_quotes with the m3t15 config; count the fill only if the condition
is actually in the quote set.  Caps each fill at size 15.  This measures the
coverage/fill-rate gap that fill_model cannot see.

Run: python3 scripts/m3_coverage.py --sizes 15,30,45
"""
import os, sys, json, datetime, bisect, collections, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm
import shadow

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sizes', default='15,30,45')
    ap.add_argument('--max-quotes', type=int, default=250)
    ap.add_argument('--max-exposure', type=float, default=8000.0)
    a = ap.parse_args()
    sizes = [float(x) for x in a.sizes.split(',') if x.strip()]
    end = {}
    meta = {}
    for line in open('data/tape/universe_hist.jsonl'):
        try: d = json.loads(line)
        except Exception: continue
        for r in d.get('rows', []):
            c = r.get('conditionId')
            if not c: continue
            meta[c] = r
            if r.get('end'):
                try:
                    end[c] = datetime.datetime.strptime(
                        r['end'], '%Y-%m-%dT%H:%M:%SZ').replace(
                        tzinfo=datetime.timezone.utc).timestamp()
                except Exception: pass
    tok = {c: (r['yes'], r['no']) for c, r in meta.items()}
    vol = {c: r.get('vol24', 0) for c, r in meta.items()}
    tick = {c: r.get('tick') or 0.001 for c, r in meta.items()}
    pys = {c: 0.05 for c in tok}
    settled = json.load(open('data/settled_cache.json'))
    prints = fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
    books = fm.load_books(); amap = fm.asset_map()
    cfg = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.70, max_spread=0.15,
               min_leg_price=0.85, max_leg_price=0.95)
    r = fm.run(ticks=1, cfg=cfg, prints=prints, books=books, amap=amap,
               return_fills=True)
    raw = []
    for (c, leg), rows in (r or {}).get('fills_by_leg', {}).items():
        for ts, px, sz in rows:
            raw.append((c, ts, px, sz))
    conds = {c for c, _, _, _ in raw}
    # per-cond 10-min NO mid history; latest book is advanced per fill below
    hist = collections.defaultdict(list)
    books_sorted = sorted(books, key=lambda x: x.get('ts', 0))
    for b in books_sorted:
        c = b.get('cond')
        if c not in conds: continue
        try:
            mid = (b['no_bid'] + b['no_ask']) / 2
        except Exception:
            continue
        arr = hist[c]
        if not arr or b['ts'] - arr[-1][0] >= 600:
            arr.append([b['ts'], mid])
    # m3t filter on the raw fills (spread/mom3 at fill time)
    series = collections.defaultdict(list)
    for b in books:
        c = b.get('cond')
        if c in conds:
            try: series[c].append((b['ts'], (b['no_bid'] + b['no_ask']) / 2,
                                   b['no_ask'] - b['no_bid']))
            except Exception: pass
    for c in series: series[c].sort()

    def at(c, ts):
        s = series.get(c)
        if not s: return None
        i = bisect.bisect_right(s, (ts, 2, 2)) - 1
        return s[i] if i >= 0 and ts - s[i][0] <= 900 else None

    m3 = []
    for c, ts, px, sz in raw:
        if c not in settled: continue
        cur = at(c, ts); m3v = at(c, ts - 10800)
        if not cur or not m3v: continue
        if abs(cur[1] - m3v[1]) > 0.03 or cur[2] >= 0.02: continue
        m3.append((c, ts, px, sz))
    print(f'm3 fills {len(m3)}; replaying real make_quotes coverage...')

    span_days = max(1.0 / 24.0, (max(x[1] for x in m3) - min(x[1] for x in m3)) / 86400.0)
    print(f'span {span_days:.2f} days; max_quotes={a.max_quotes} max_exposure=${a.max_exposure:,.0f}')
    saved = dict(shadow.CFG)
    real_time = shadow.time.time
    try:
        for S in sizes:
            shadow.CFG.clear(); shadow.CFG.update(saved)
            shadow.CFG.update(dict(size=S, min_size=5, min_edge=0.0, tick=0.001,
                                   improve=1, min_vol24=0, max_spread=0.15,
                                   mid_tol=0.02, min_p_side=0.02, max_quotes=a.max_quotes,
                                   max_exposure=a.max_exposure, min_leg_price=0.85,
                                   max_leg_price=0.95, stable_3h_tol=0.03,
                                   max_no_spread=0.02, fav_size=S, fav_size_min=0.85,
                                   max_mid=0.70, nontoxic=False))
            bi = 0
            latest = {}
            quoted = 0; captured_sh = 0.0; captured_pnl = 0.0; captured_cost = 0.0
            per_day = collections.defaultdict(lambda: [0, 0.0, 0.0])
            for c, ts, px, sz in sorted(m3, key=lambda x: x[1]):
                while bi < len(books_sorted) and books_sorted[bi]['ts'] <= ts:
                    b = books_sorted[bi]; bi += 1
                    latest[b.get('cond')] = b
                recent = {k: v for k, v in latest.items()
                          if k in tok and ts - v['ts'] <= 900}
                st = {'positions': {}, '_mid_hist': {k: [x for x in v if x[0] <= ts][-24:]
                                                    for k, v in hist.items() if k in tok},
                      '_end': end}
                shadow.time.time = lambda ts=ts: ts
                out = shadow.make_quotes(recent, tok, vol, pys, st, tick, gate=False)
                no = next((o for _, cc, _, o in out if cc == c and o), None)
                if not no:
                    continue
                quoted += 1
                cap = min(sz, float(no.get('size') or S))
                fill_px = float(no.get('price') or px)
                win = 1.0 if settled[c].get('no') else 0.0
                captured_sh += cap
                captured_cost += cap * fill_px
                captured_pnl += cap * (win - fill_px)
                d = datetime.datetime.utcfromtimestamp(ts).strftime('%m-%d')
                per_day[d][0] += 1; per_day[d][1] += cap; per_day[d][2] += cap * (win - fill_px)
            print(f'\nsize {S:g}: quoted {quoted}/{len(m3)} = {quoted/max(len(m3),1):.1%} '
                  f'shares {captured_sh:,.0f} ({captured_sh/span_days:,.0f}/d) '
                  f'cost ${captured_cost:,.0f} (${captured_cost/span_days:,.0f}/d) '
                  f'pnl ${captured_pnl:,.0f} (${captured_pnl/span_days:,.1f}/d) '
                  f'edge {captured_pnl/captured_sh*100 if captured_sh else 0:+.2f}c')
            if S == sizes[0]:
                print('per day (first size):')
                for d in sorted(per_day):
                    n, sh, pnl = per_day[d]
                    print(f'  {d} fills={n:4d} sh={sh:7,.0f} pnl=${pnl:7,.0f} '
                          f'edge={pnl/sh*100 if sh else 0:+.2f}c')
    finally:
        shadow.time.time = real_time
        shadow.CFG.clear(); shadow.CFG.update(saved)

if __name__ == '__main__':
    main()
