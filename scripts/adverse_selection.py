#!/usr/bin/env python3
"""Adverse selection: what does the mid do AFTER our quote gets filled?

For every (era-aligned) fill we look up the book mid for that side at the fill
instant and at +H minutes (H = 10, 60), then compute

    drift_H = mid(t0 + H) - fill_price

For a BUY (all our fills are buys) a NEGATIVE drift means the market repriced
through us -- we were picked off.  Aggregated by city this gives the mechanism
behind §89's persistent losers (atlanta/shenzhen/munich...) and a same-data
test of the nc-arm hypothesis, months before its 2-week P&L read.

Data: data/tape/books.jsonl (~2-min cadence per cond) + an arm's events.
Target snapshot = first one at/after t0+H within +H..H+600s; stale >600s -> drop.

Run: python3 scripts/adverse_selection.py [--dir data/shadow] [--top 12]
"""
import os, sys, json, re, argparse, bisect, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_check as qc
import book_tape

CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
HORIZONS = (600, 3600)          # seconds: +10 min, +1 h


def load_mid_index(conds, books_path='data/tape/books.jsonl', empty_path=None):
    """(cond, leg) -> [(ts, mid-or-None)] sorted, including clears."""
    idx = {}
    for _, _, b in book_tape.iter_rows(
            books_path, empty_path=empty_path, strict=False):
        c = b.get('cond')
        if c not in conds:
            continue
        ts = b.get('ts')
        if ts is None:
            continue
        if b.get('empty') is True:
            for leg in ('yes', 'no'):
                idx.setdefault((c, leg), []).append((ts, None))
            continue
        for leg in ('yes', 'no'):
            bid, ask = b.get(f'{leg}_bid'), b.get(f'{leg}_ask')
            if bid is None or ask is None:
                continue
            try:
                mid = (float(bid) + float(ask)) / 2
            except (TypeError, ValueError, OverflowError):
                continue
            idx.setdefault((c, leg), []).append((ts, mid))
    for v in idx.values():
        v.sort(key=lambda row: row[0])
    return idx


def mid_before(idx, cond, leg, ts):
    rows = idx.get((cond, leg)) or []
    i = bisect.bisect_right([r[0] for r in rows], ts) - 1
    return rows[i] if i >= 0 and rows[i][1] is not None else None


def mid_at(idx, cond, leg, t0, horizon, slack=600):
    rows = idx.get((cond, leg)) or []
    target = t0 + horizon
    left = bisect.bisect_right([r[0] for r in rows], target) - 1
    if left >= 0 and rows[left][1] is None:
        return None
    i = bisect.bisect_left([r[0] for r in rows], target)
    if i >= len(rows):
        return None
    ts, mid = rows[i]
    if mid is None or ts > target + slack:
        return None
    return ts, mid


def fill_drifts(fills, idx, horizons=HORIZONS, city_map=None):
    """[dict(cond, leg, price, size, city, drift_600, drift_3600)].  Fills whose
    quote-time mid is stale (>600s before the print) are dropped.  Fill events
    carry no slug, so the city comes from the universe map (city_pnl)."""
    out = []
    for f in fills:
        t0 = f.get('print_ts') or f.get('ts')
        base = mid_before(idx, f['cond'], f['leg'], t0)
        if not base or t0 - base[0] > 600:
            continue
        city = None
        if city_map:
            city = city_map.get(f['cond'], (None, None))[0]
        if city is None:
            m = CITY_RE.search(f.get('slug') or '')
            city = m.group(1) if m else None
        rec = dict(cond=f['cond'], leg=f['leg'], price=float(f['price']),
                   size=float(f['size']), city=city)
        for H in horizons:
            t = mid_at(idx, f['cond'], f['leg'], t0, H)
            rec[f'drift_{H}'] = (t[1] - rec['price']) if t else None
        out.append(rec)
    return out


def by_city(rows, horizon=3600):
    agg = {}
    for r in rows:
        d = r.get(f'drift_{horizon}')
        if d is None:
            continue
        a = agg.setdefault(r['city'] or '?', dict(n=0, drift=[], adv=0))
        a['n'] += 1
        a['drift'].append(d)
        a['adv'] += 1 if d < -0.01 else 0
    return {c: dict(n=a['n'], mean_drift=statistics.mean(a['drift']),
                    median_drift=statistics.median(a['drift']),
                    pickoff_frac=a['adv'] / a['n'])
            for c, a in agg.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='data/shadow')
    ap.add_argument('--top', type=int, default=12)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    fills, events = qc.load_fills(a.dir)
    try:
        n_have = int(json.load(open(os.path.join(a.dir, 'state.json')))['fills_count'])
        if n_have and n_have < len(fills):
            fills = fills[-n_have:]
    except Exception:
        pass
    from city_pnl import cond_city_map
    city_map = cond_city_map()
    idx = load_mid_index({f['cond'] for f in fills})
    rows = fill_drifts(fills, idx, city_map=city_map)
    print(f"fills analysed: {len(rows)} of {len(fills)} (with book base)")
    for H, label in ((600, '+10min'), (3600, '+1h')):
        vals = [r[f'drift_{H}'] for r in rows if r.get(f'drift_{H}') is not None]
        if not vals:
            continue
        adv = sum(1 for v in vals if v < -0.01) / len(vals)
        print(f"  all-market {label}: n={len(vals)}  mean drift {statistics.mean(vals):+.4f}"
              f"  median {statistics.median(vals):+.4f}  pickoff(<-1c) {adv:.1%}")
    agg = by_city(rows, 3600)
    ranked = sorted(agg.items(), key=lambda kv: kv[1]['mean_drift'])
    print(f"\n按城市 (+1h, 均值最差在前) top{min(a.top, len(ranked))}:")
    print(f"{'city':<16}{'n':>5}{'mean':>9}{'median':>9}{'pickoff':>9}")
    for c, s in ranked[:a.top]:
        print(f"{c:<16}{s['n']:>5}{s['mean_drift']:>+9.4f}{s['median_drift']:>+9.4f}"
              f"{s['pickoff_frac']:>9.1%}")
    print("\n最好 5 城:")
    for c, s in ranked[-5:]:
        print(f"{c:<16}{s['n']:>5}{s['mean_drift']:>+9.4f}{s['median_drift']:>+9.4f}"
              f"{s['pickoff_frac']:>9.1%}")
    if a.json:
        json.dump(agg, open(a.json, 'w'), indent=1)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
