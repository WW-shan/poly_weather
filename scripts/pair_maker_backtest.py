#!/usr/bin/env python3
"""Historical target-like pair-maker backtest on the recorded tape.

This is NOT a queue model: fill_model assumes a print reaching our bid fills us.
It is useful for comparing rules over many days before forward shadow data is
available, not for proving live P&L.

Rules:
  * highest-temperature books only
  * bid at touch + 1 tick (fill_model)
  * cap each fill at --size shares
  * reject a second-leg fill that would make average pair cost > --pair-cap
  * merge complete pairs; settle residuals only when settled_cache has a result
  * optional YES mid floor/ceiling (target-like min_yes_mid)

Run: python3 scripts/pair_maker_backtest.py --days 7
"""
import argparse
import collections
import datetime
import heapq
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm


def load_window(days):
    since = time.time() - days * 86400
    books = [b for b in fm.load_books() if b.get('ts', 0) >= since]
    books = [b for b in books if 'highest-temperature' in (b.get('slug') or '')]
    keep = {b['cond'] for b in books}
    prints = [p for p in fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
              if p.get('ts', 0) >= since and p.get('cond') in keep]
    return prints, books, keep, since


def settled_map():
    raw = json.load(open('data/settled_cache.json'))
    return {c: bool(v.get('yes')) for c, v in raw.items()
            if isinstance(v, dict) and 'yes' in v and 'no' in v}


def end_map():
    out = {}
    for line in open('data/tape/universe_hist.jsonl'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        for r in d.get('rows', []):
            c, e = r.get('conditionId'), r.get('end')
            if not c or not e or c in out:
                continue
            try:
                out[c] = datetime.datetime.strptime(
                    e, '%Y-%m-%dT%H:%M:%SZ').replace(
                    tzinfo=datetime.timezone.utc).timestamp()
            except Exception:
                pass
    return out


def mark_map(books):
    return {b['cond']: ((float(b['yes_bid']) + float(b['yes_ask'])) / 2.0,
                        (float(b['no_bid']) + float(b['no_ask'])) / 2.0)
            for b in books}


def simulate(fills_by_leg, settled, ends, marks, size, pair_cap, exposure,
             min_yes_mid, tape_end):
    events = []
    for (cond, leg), rows in fills_by_leg.items():
        for ts, px, sz in rows:
            events.append((ts, cond, leg, float(px), min(float(sz), size)))
    events.sort()
    inv = collections.defaultdict(lambda: dict(y=0.0, n=0.0, yc=0.0, nc=0.0))
    total_cost = 0.0
    buy_cost = buy_sh = merged_sh = merge_pnl = 0.0
    pairs = 0
    peak_cost = 0.0
    accepted = 0
    settle_pnl = 0.0
    mark_pnl = 0.0
    due = []
    settled_sh = settled_cost = 0.0

    def settle_cond(cond):
        nonlocal total_cost, settle_pnl, settled_sh, settled_cost
        p = inv.get(cond)
        if not p:
            return
        qy, qn = p['y'], p['n']
        if qy <= 1e-9 and qn <= 1e-9:
            return
        cost = p['yc'] + p['nc']
        if cond not in settled:
            return
        payout = qy if settled[cond] else 0.0
        payout += 0.0 if settled[cond] else qn
        settle_pnl += payout - cost
        settled_sh += qy + qn
        settled_cost += cost
        total_cost -= cost
        p['y'] = p['n'] = p['yc'] = p['nc'] = 0.0

    for ts, cond, leg, px, qty in events:
        while due and due[0][0] <= ts:
            _, c = heapq.heappop(due)
            settle_cond(c)
        if qty <= 0:
            continue
        p = inv[cond]
        opp = 'n' if leg == 'yes' else 'y'
        if p[opp] > 1e-9:
            opp_avg = p[opp + 'c'] / p[opp]
            if opp_avg + px > pair_cap + 1e-12:
                continue
        if total_cost + qty * px > exposure + 1e-9:
            continue
        k = 'y' if leg == 'yes' else 'n'
        p[k] += qty
        p[k + 'c'] += qty * px
        if not p.get('_due'):
            p['_due'] = True
            e = ends.get(cond)
            if e:
                heapq.heappush(due, (e, cond))
        total_cost += qty * px
        buy_cost += qty * px
        buy_sh += qty
        accepted += 1
        peak_cost = max(peak_cost, total_cost)
        while p['y'] > 1e-9 and p['n'] > 1e-9:
            m = min(p['y'], p['n'])
            y_avg = p['yc'] / p['y']
            n_avg = p['nc'] / p['n']
            cost = m * (y_avg + n_avg)
            p['y'] -= m; p['n'] -= m
            p['yc'] -= m * y_avg; p['nc'] -= m * n_avg
            total_cost -= cost
            merged_sh += m
            merge_pnl += m - cost
            pairs += 1
    while due and due[0][0] <= tape_end:
        _, c = heapq.heappop(due)
        settle_cond(c)
    residual_sh = residual_cost = 0.0
    unknown_sh = unknown_cost = 0.0
    for cond, p in inv.items():
        qy, qn = p['y'], p['n']
        if qy <= 1e-9 and qn <= 1e-9:
            continue
        cost = p['yc'] + p['nc']
        residual_sh += qy + qn
        residual_cost += cost
        unknown_sh += qy + qn
        unknown_cost += cost
        if cond in marks:
            ym, nm = marks[cond]
            mark_pnl += qy * ym + qn * nm - cost
    return dict(fills=accepted, buy_sh=buy_sh, buy_cost=buy_cost,
                merged_sh=merged_sh, merge_pnl=merge_pnl, settle_pnl=settle_pnl,
                total=merge_pnl + settle_pnl + mark_pnl, residual_sh=residual_sh,
                mark_pnl=mark_pnl,
                residual_cost=residual_cost, unknown_sh=unknown_sh,
                unknown_cost=unknown_cost, peak_cost=peak_cost, pairs=pairs,
                settled_sh=settled_sh, settled_cost=settled_cost)


def run_config(prints, books, amap, since, min_yes_mid, args, ends, marks):
    cfg = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15,
               min_leg_price=0.0, max_leg_price=1.0,
               min_yes_mid=min_yes_mid, max_yes_mid=0.97)
    r = fm.run(ticks=1, pair_window=6 * 3600, cfg=cfg, prints=prints,
               books=books, amap=amap, since=since, return_fills=True)
    if not r:
        return None
    settled = settled_map()
    out = {}
    for cap in (args.pair_cap, 1.01):
        label = 'cap' if cap <= 1.0 else 'nocap'
        out[label] = simulate(r['fills_by_leg'], settled, ends, marks, args.size,
                              cap, args.exposure, min_yes_mid,
                              since + args.days * 86400)
    out['r'] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=float, default=7.0)
    ap.add_argument('--size', type=float, default=5.0)
    ap.add_argument('--pair-cap', type=float, default=0.99)
    ap.add_argument('--exposure', type=float, default=8000.0)
    a = ap.parse_args()
    prints, books, keep, since = load_window(a.days)
    amap = fm.asset_map()
    ends = end_map()
    marks = mark_map(books)
    print(f'tape: {len(prints):,} prints, {len(books):,} books, {len(keep):,} highest conds, '
          f'{a.days:.2f}d')
    for name, floor in (('h8s5', 0.0), ('h8s5y10', 0.10)):
        res = run_config(prints, books, amap, since, floor, a, ends, marks)
        if not res:
            print(name, 'no fills')
            continue
        r = res['r']
        print(f'\n{name}: fills={r["fills"]:,} conds={r["buckets"]:,} '
              f'pair_r={r["r"]:.3f} mature_r={r["r_m"]:.3f}')
        for cap_name in ('cap', 'nocap'):
            s = res[cap_name]
            buy = s['buy_cost']
            print(f'  pair-{cap_name:5} fills={s["fills"]:6,} buy=${buy:8,.0f} '
                  f'merge=${s["merge_pnl"]:7,.0f} settle=${s["settle_pnl"]:7,.0f} '
                  f'mark=${s["mark_pnl"]:7,.0f} '
                  f'total=${s["total"]:7,.0f} per_buy={s["total"]/buy*100 if buy else 0:+.2f}% '
                  f'merged={s["merged_sh"]:7,.0f} peak=${s["peak_cost"]:6,.0f} '
                  f'resid={s["residual_sh"]:6,.0f}sh/${s["residual_cost"]:6,.0f} '
                  f'unknown={s["unknown_sh"]:5,.0f}sh')


if __name__ == '__main__':
    main()
