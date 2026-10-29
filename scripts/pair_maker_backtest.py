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
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm


def load_window(days):
    since = time.time() - days * 86400
    tape_end = since + days * 86400
    rows = [b for b in fm.load_books()
            if since <= b.get('ts', 0) < tape_end]
    keep = {
        b['cond'] for b in rows
        if b.get('empty') is not True
        and 'highest-temperature' in (b.get('slug') or '')
    }
    # Keep tombstones for the selected conditions even when a legacy sidecar
    # row omitted the slug; otherwise fill_model can reuse a quote across a gap.
    books = [b for b in rows if b.get('cond') in keep]
    prints = [p for p in fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
              if since <= p.get('ts', 0) < tape_end and p.get('cond') in keep]
    return prints, books, keep, since


def _winner_bool(row):
    if isinstance(row, bool):
        return row
    if (isinstance(row, dict)
            and isinstance(row.get('yes'), bool)
            and isinstance(row.get('no'), bool)
            and row['yes'] != row['no']):
        return bool(row['yes'])
    return None


def settled_map(path='data/settled_cache.json'):
    raw = json.load(open(path))
    out = {}
    for cond, row in raw.items():
        winner = _winner_bool(row)
        if winner is not None:
            out[cond] = winner
    return out


def load_resolution_times(path):
    raw = json.load(open(path))
    if isinstance(raw, dict) and isinstance(raw.get('times'), dict):
        raw = raw['times']
    if not isinstance(raw, dict):
        raise ValueError('resolution-times must be an object')
    out = {}
    for cond, value in raw.items():
        if isinstance(value, dict):
            value = value.get('closed_ts', value.get('ts'))
        try:
            ts = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(ts) and ts > 0:
            out[str(cond).lower()] = ts
    return out


def end_map(path='data/tape/universe_hist.jsonl'):
    out = {}
    for line in open(path):
        try:
            d = json.loads(line)
        except Exception:
            continue
        for r in d.get('rows', []):
            c, e = r.get('conditionId'), r.get('end')
            if not c or not e or c in out:
                continue
            try:
                text = str(e).strip()
                if len(text) == 10:
                    parsed = datetime.datetime.strptime(text, '%Y-%m-%d')
                    parsed = parsed.replace(tzinfo=datetime.timezone.utc)
                else:
                    parsed = datetime.datetime.fromisoformat(
                        text.replace('Z', '+00:00'))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
                out[c] = parsed.timestamp()
            except Exception:
                pass
    return out


def mark_map(books, tape_end=None):
    """Latest numeric marks; a tombstone clears the condition until restored."""
    ordered = []
    for b in books:
        cond = b.get('cond')
        if not cond:
            continue
        try:
            ts = float(b.get('ts', 0))
        except (TypeError, ValueError, OverflowError):
            continue
        if tape_end is not None and ts >= float(tape_end):
            continue
        ordered.append((ts, 1 if b.get('empty') is True else 0, b))
    ordered.sort(key=lambda item: (item[0], item[1]))

    out = {}
    for _ts, _empty_order, b in ordered:
        cond = b['cond']
        if b.get('empty') is True:
            out.pop(cond, None)
            continue
        try:
            mark = ((float(b['yes_bid']) + float(b['yes_ask'])) / 2.0,
                    (float(b['no_bid']) + float(b['no_ask'])) / 2.0)
        except (KeyError, TypeError, ValueError, OverflowError):
            # A malformed numeric row cannot safely inherit an older quote.
            out.pop(cond, None)
            continue
        out[cond] = mark
    return out


def simulate(fills_by_leg, settled, ends, marks, size, pair_cap, exposure,
             min_yes_mid, tape_end, settle_grace=3600.0, resolution_times=None):
    try:
        settle_grace = float(settle_grace)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('settle_grace must be numeric')
    if not math.isfinite(settle_grace) or settle_grace < 0:
        raise ValueError('settle_grace must be finite and >= 0')
    resolution_times = (None if resolution_times is None
                        else dict(resolution_times))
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
        if cond not in settled or _winner_bool(settled[cond]) is None:
            return
        winner = _winner_bool(settled[cond])
        payout = qy if winner else 0.0
        payout += 0.0 if winner else qn
        settle_pnl += payout - cost
        settled_sh += qy + qn
        settled_cost += cost
        total_cost -= cost
        p['y'] = p['n'] = p['yc'] = p['nc'] = 0.0

    for ts, cond, leg, px, qty in events:
        while due and due[0][0] <= ts:
            _, c = heapq.heappop(due)
            settle_cond(c)
        end = ends.get(cond)
        if end is not None and float(ts) >= float(end):
            continue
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
                rt = (resolution_times.get(cond,
                                            resolution_times.get(str(cond).lower()))
                      if resolution_times is not None else None)
                if resolution_times is None:
                    due_ts = float(e) + settle_grace
                elif rt is not None:
                    due_ts = float(rt)
                else:
                    due_ts = float('inf')
                if math.isfinite(due_ts):
                    heapq.heappush(due, (due_ts, cond))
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
        end = ends.get(c)
        rt = (resolution_times.get(c, resolution_times.get(str(c).lower()))
              if resolution_times is not None else None)
        eligible = (float(rt) <= float(tape_end) if resolution_times is not None
                    and rt is not None
                    else resolution_times is None and end is not None
                    and float(end) + settle_grace <= float(tape_end))
        if eligible:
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


def run_config(prints, books, amap, since, min_yes_mid, args, ends, marks,
               settle_grace=3600.0, resolution_times=None):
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
                                  since + args.days * 86400,
                                  settle_grace=settle_grace,
                                  resolution_times=resolution_times)
    out['r'] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=float, default=7.0)
    ap.add_argument('--size', type=float, default=5.0)
    ap.add_argument('--pair-cap', type=float, default=0.99)
    ap.add_argument('--exposure', type=float, default=8000.0)
    ap.add_argument('--settle-grace', type=float, default=3600.0)
    ap.add_argument('--resolution-times', default=None)
    a = ap.parse_args()
    prints, books, keep, since = load_window(a.days)
    amap = fm.asset_map()
    ends = end_map()
    tape_end = since + a.days * 86400
    marks = mark_map(books, tape_end=tape_end)
    resolution_times = (load_resolution_times(a.resolution_times)
                        if a.resolution_times else None)
    print(f'tape: {len(prints):,} prints, {len(books):,} books, {len(keep):,} highest conds, '
          f'{a.days:.2f}d')
    for name, floor in (('h8s5', 0.0), ('h8s5y10', 0.10)):
        res = run_config(prints, books, amap, since, floor, a, ends, marks,
                         settle_grace=a.settle_grace,
                         resolution_times=resolution_times)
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
