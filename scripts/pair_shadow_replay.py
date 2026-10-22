#!/usr/bin/env python3
"""Event-driven historical replay of the pair-making quote engine.

Unlike fill_model, this calls the REAL shadow.make_quotes every 30 seconds,
carries inventory/cost, enforces the pair cap and $8K exposure, and merges
complete pairs.  It still assumes every print that reaches our bid fills
(no queue) and has no historical weather p_yes gate, so it is a middle bound
between fill_model and the forward shadow desk.

Run: python3 scripts/pair_shadow_replay.py --start 2026-10-19T12:00:00Z \
       --end 2026-10-20T12:00:00Z
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm
import shadow


def epoch(s):
    return int(dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())


def load_meta():
    tok, vol, tick, end, slug = {}, {}, {}, {}, {}
    for line in open('data/tape/universe_hist.jsonl'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        for r in d.get('rows', []):
            c = r.get('conditionId')
            if not c or not r.get('yes') or not r.get('no'):
                continue
            tok[c] = (str(r['yes']), str(r['no']))
            vol[c] = r.get('vol24', 0)
            tick[c] = r.get('tick') or 0.001
            slug[c] = r.get('slug', '')
            if r.get('end'):
                try:
                    end[c] = epoch(r['end'])
                except Exception:
                    pass
    keep = {c for c, s in slug.items() if 'highest-temperature' in s}
    return tok, vol, tick, end, keep


def load_books(start, end, keep):
    out = []
    for line in open('data/tape/books.jsonl'):
        try:
            b = json.loads(line)
        except Exception:
            continue
        if b.get('ts', 0) < start - 4 * 3600 - 1800 or b.get('ts', 0) > end:
            continue
        if b.get('cond') in keep:
            out.append(b)
    out.sort(key=lambda b: b['ts'])
    return out


def load_prints(start, end, keep, amap):
    out = []
    for p in fm.load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl'):
        if p.get('ts', 0) < start or p.get('ts', 0) >= end:
            continue
        x = amap.get(p.get('asset'))
        if x and x[0] in keep:
            out.append(p)
    out.sort(key=lambda p: p['ts'])
    return out


def load_pyes(start, end, keep):
    out = collections.defaultdict(list)
    path = 'data/weather/pyes_ledger.jsonl'
    if not os.path.exists(path):
        return out
    for line in open(path):
        try:
            d = json.loads(line)
        except Exception:
            continue
        c, ts, p = d.get('cond'), d.get('ts'), d.get('p')
        if c in keep and ts is not None and p is not None and start - 3600 <= ts <= end:
            out[c].append((int(ts), float(p)))
    for v in out.values():
        v.sort()
    return out


def merge_pairs(st, cond, merge_pnl, pc_list, pc_bins):
    p = st['positions'][cond]
    while p['yes'] > 1e-9 and p['no'] > 1e-9:
        m = min(p['yes'], p['no'])
        ya = p['yes_cost'] / p['yes']
        na = p['no_cost'] / p['no']
        cost = m * (ya + na)
        p['yes'] -= m; p['no'] -= m
        p['yes_cost'] -= m * ya; p['no_cost'] -= m * na
        st['cash'] += m
        st['realized'] += m - cost
        merge_pnl.append(m - cost)
        pc_list.append(ya + na)
        pc = ya + na
        b = '<.95' if pc < .95 else '.95-.98' if pc < .98 else '.98-1' if pc < 1 else '>=1'
        row = pc_bins[b]
        row[0] += 1; row[1] += m; row[2] += m - cost
        st['merged_sets'] = st.get('merged_sets', 0.0) + m


def simulate(tok, vol, tick, ends, prints, books, amap, start, end, min_yes_mid,
             size=5.0, exposure=8000.0, pair_cap=0.99, improve=1,
             pyes=None, gate=False, fav_frac=0.0, pair_at_cap=False,
             min_leg=None, max_leg=None, max_yes_mid=0.97, fav_size=None,
             max_no_spread=None, stable_3h=None, complete_naked=False,
             nontoxic=False, ladder=0, complete_max_cost=0.99,
             queue=False, sticky=False):
    saved_cfg = dict(shadow.CFG)
    real_time = shadow.time.time
    st = dict(cash=0.0, realized=0.0, positions={}, merged_sets=0.0,
              _mid_hist={}, _end=ends)
    bi = pi = 0
    latest = {}
    mid_hist = collections.defaultdict(list)
    last_sample = {}
    settle_pnl = 0.0
    buy_cost = buy_sh = 0.0
    side_usd = collections.Counter()
    side_sh = collections.Counter()
    merge_pnl = []
    pc_list = []
    pc_bins = collections.defaultdict(lambda: [0, 0.0, 0.0])
    quotes_n = 0
    fill_n = 0
    max_inv_cost = 0.0
    persistent = {}
    try:
        shadow.CFG.clear()
        shadow.CFG.update(saved_cfg)
        shadow.CFG.update(dict(size=size, min_size=5, min_edge=0.01,
                               tick=0.001, improve=improve, min_vol24=0,
                               max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
                               max_quotes=250, max_exposure=exposure,
                               min_yes_mid=min_yes_mid, max_mid=max_yes_mid,
                               min_leg_price=min_leg, max_leg_price=max_leg,
                               stable_3h_tol=stable_3h, max_no_spread=max_no_spread,
                               nontoxic=nontoxic, fav_size=fav_size,
                               fav_size_min=0.85,
                               fav_improve_frac=fav_frac,
                               pair_complete_at_cap=pair_at_cap,
                               complete_naked=complete_naked))
        def take_completions():
            """Complete a one-sided position at the opposite ask when it locks
            at least min_edge.  This is the target-style taker leg; the book's
            ask size caps each take so the replay does not assume infinite depth.
            """
            nonlocal buy_cost, buy_sh, fill_n, max_inv_cost
            for cond, pos in list(st['positions'].items()):
                y, n = pos['yes'], pos['no']
                if abs(y - n) <= 1e-9:
                    continue
                b = latest.get(cond)
                if not b:
                    continue
                held = 'yes' if y > n else 'no'
                opp = 'no' if held == 'yes' else 'yes'
                qty = abs(y - n)
                held_avg = pos[held + '_cost'] / pos[held]
                try:
                    ask = float(b[opp + '_ask'])
                except Exception:
                    continue
                if ask <= 0 or held_avg + ask > complete_max_cost + 1e-12:
                    continue
                ask_sz = float(b.get(opp + '_ask_sz') or qty)
                qty = min(qty, size, ask_sz)
                if qty <= 0:
                    continue
                inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                               for p2 in st['positions'].values())
                if inv_cost + qty * ask > exposure + 1e-9:
                    continue
                pos[opp] += qty
                pos[opp + '_cost'] += qty * ask
                buy_cost += qty * ask
                buy_sh += qty
                side_usd[opp] += qty * ask
                side_sh[opp] += qty
                fill_n += 1
                merge_pairs(st, cond, merge_pnl, pc_list, pc_bins)
                inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                               for p2 in st['positions'].values())
                max_inv_cost = max(max_inv_cost, inv_cost)

        for t in range(start, end, 30):
            while bi < len(books) and books[bi]['ts'] <= t:
                b = books[bi]; latest[b['cond']] = b; bi += 1
                c = b['cond']
                try:
                    mid = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
                except Exception:
                    continue
                if c not in last_sample or b['ts'] - last_sample[c] >= 600:
                    mid_hist[c].append([int(b['ts']), round(mid, 4)])
                    last_sample[c] = b['ts']
                    if len(mid_hist[c]) > 24:
                        del mid_hist[c][:-24]
            recent = {c: b for c, b in latest.items() if t - b['ts'] <= 900}
            pys = {}
            if gate and pyes:
                for c in recent:
                    arr = pyes.get(c)
                    if not arr:
                        continue
                    i = bisect.bisect_right(arr, (t, 2.0)) - 1
                    if i >= 0:
                        pys[c] = arr[i][1]
            shadow.time.time = lambda t=t: t
            st['_mid_hist'] = mid_hist
            out = shadow.make_quotes(recent, tok, vol, pys, st, tick, gate=gate)
            quotes_n += len(out)
            qmap = collections.defaultdict(list)
            new_persistent = {}
            for _, cond, yo, no in out:
                for leg, o in (('yes', yo), ('no', no)):
                    if o:
                        base = float(o['price'])
                        sz = float(o['size'])
                        tk = float((tick or {}).get(cond) or 0.001)
                        seen_px = set()
                        b = recent.get(cond) or {}
                        try:
                            bid = float(b[leg + '_bid'])
                            bid_sz = float(b.get(leg + '_bid_sz') or 0.0)
                        except Exception:
                            bid, bid_sz = None, 0.0
                        for level in range(max(0, ladder) + 1):
                            px = round(max(tk, base - level * tk), 4)
                            if px in seen_px:
                                continue
                            seen_px.add(px)
                            key = (cond, leg, px)
                            if sticky and key in persistent:
                                order = persistent[key]
                            else:
                                ahead = bid_sz if queue and bid is not None and px <= bid + 1e-9 else 0.0
                                order = [px, sz, ahead, key]
                            new_persistent[key] = order
                            qmap[(cond, leg)].append(order)
            for key in list(qmap):
                qmap[key].sort(key=lambda z: -z[0])
            if sticky:
                persistent = new_persistent
            while pi < len(prints) and prints[pi]['ts'] < t + 30:
                p = prints[pi]; pi += 1
                x = amap.get(p.get('asset'))
                if not x:
                    continue
                cond, leg = x
                other = 'no' if leg == 'yes' else 'yes'
                qleg = leg if p['side'] == 'SELL' else other
                arr = qmap.get((cond, qleg))
                if not arr:
                    continue
                left = float(p['size'])
                for order in list(arr):
                    if left <= 0:
                        break
                    px, rem, ahead, order_key = order
                    if p['side'] == 'SELL':
                        hit = float(p['price']) <= px + 1e-9
                    else:
                        hit = float(p['price']) >= 1 - px - 1e-9
                    if not hit:
                        break
                    if ahead > 1e-9:
                        eaten = min(left, ahead)
                        order[2] -= eaten
                        left -= eaten
                        if left <= 0:
                            break
                    qty = min(left, rem, size)
                    if qty <= 0:
                        continue
                    pos = st['positions'].setdefault(cond, dict(
                        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
                    opp = 'no' if qleg == 'yes' else 'yes'
                    if pos[opp] > 1e-9:
                        opp_avg = pos[opp + '_cost'] / pos[opp]
                        if opp_avg + px > pair_cap + 1e-12:
                            continue
                    inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                                   for p2 in st['positions'].values())
                    if inv_cost + qty * px > exposure + 1e-9:
                        continue
                    pos[qleg] += qty
                    pos[qleg + '_cost'] += qty * px
                    order[1] -= qty
                    left -= qty
                    if order[1] <= 1e-9:
                        arr.remove(order)
                    buy_cost += qty * px; buy_sh += qty
                    side_usd[qleg] += qty * px; side_sh[qleg] += qty
                    fill_n += 1
                    merge_pairs(st, cond, merge_pnl, pc_list, pc_bins)
                    inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                                   for p2 in st['positions'].values())
                    max_inv_cost = max(max_inv_cost, inv_cost)
            if sticky:
                for orders in qmap.values():
                    for order in orders:
                        if order[1] <= 1e-9:
                            persistent.pop(order[3], None)
            if complete_naked:
                take_completions()
        settled = json.load(open('data/settled_cache.json'))
        marks = {c: ((float(b['yes_bid']) + float(b['yes_ask'])) / 2.0,
                     (float(b['no_bid']) + float(b['no_ask'])) / 2.0)
                 for c, b in latest.items()
                 if all(k in b for k in ('yes_bid', 'yes_ask', 'no_bid', 'no_ask'))}
        mark_pnl = 0.0
        residual_sh = residual_cost = 0.0
        resid_yes_sh = resid_no_sh = resid_yes_cost = resid_no_cost = 0.0
        mark_yes_pnl = mark_no_pnl = settle_yes_pnl = settle_no_pnl = 0.0
        for c, p in st['positions'].items():
            qy, qn = p['yes'], p['no']
            if qy <= 1e-9 and qn <= 1e-9:
                continue
            cost = p['yes_cost'] + p['no_cost']
            residual_sh += qy + qn; residual_cost += cost
            resid_yes_sh += qy; resid_no_sh += qn
            resid_yes_cost += p['yes_cost']; resid_no_cost += p['no_cost']
            s = settled.get(c)
            if s is not None and ends.get(c, end + 1) <= end:
                payout = qy if s.get('yes') else qn
                settle_pnl += payout - cost
                settle_yes_pnl += (qy if s.get('yes') else 0.0) - p['yes_cost']
                settle_no_pnl += (qn if not s.get('yes') else 0.0) - p['no_cost']
            elif c in marks:
                ym, nm = marks[c]
                mark_pnl += qy * ym + qn * nm - cost
                mark_yes_pnl += qy * ym - p['yes_cost']
                mark_no_pnl += qn * nm - p['no_cost']
            else:
                mark_pnl -= cost
        both = sum(1 for p in st['positions'].values()
                   if p['yes'] > 1e-9 and p['no'] > 1e-9)
    finally:
        shadow.time.time = real_time
        shadow.CFG.clear(); shadow.CFG.update(saved_cfg)
    return dict(fills=fill_n, quotes=quotes_n, buy_cost=buy_cost, buy_sh=buy_sh,
                no_usd=side_usd['no'], yes_usd=side_usd['yes'],
                merged=st['merged_sets'], merge_pnl=sum(merge_pnl),
                settle_pnl=settle_pnl, mark_pnl=mark_pnl,
                total=sum(merge_pnl) + settle_pnl + mark_pnl,
                pc_med=statistics.median(pc_list) if pc_list else 0.0,
                pc_bins=dict(pc_bins),
                residual_sh=residual_sh, residual_cost=residual_cost,
                resid_yes_sh=resid_yes_sh, resid_no_sh=resid_no_sh,
                resid_yes_cost=resid_yes_cost, resid_no_cost=resid_no_cost,
                mark_yes_pnl=mark_yes_pnl, mark_no_pnl=mark_no_pnl,
                settle_yes_pnl=settle_yes_pnl, settle_no_pnl=settle_no_pnl,
                max_inv=max_inv_cost, both=both, positions=len(st['positions']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default='2026-10-19T12:00:00Z')
    ap.add_argument('--end', default='2026-10-20T12:00:00Z')
    ap.add_argument('--size', type=float, default=5.0)
    ap.add_argument('--exposure', type=float, default=8000.0)
    ap.add_argument('--gate', action='store_true')
    ap.add_argument('--fav-frac', type=float, default=0.0)
    ap.add_argument('--pair-at-cap', action='store_true')
    ap.add_argument('--min-leg', type=float)
    ap.add_argument('--max-leg', type=float)
    ap.add_argument('--max-yes-mid', type=float, default=0.97)
    ap.add_argument('--fav-size', type=float)
    ap.add_argument('--max-no-spread', type=float)
    ap.add_argument('--stable-3h', type=float)
    ap.add_argument('--complete-naked', action='store_true',
                    help='take the opposite ask to complete a pair when it still '
                         'locks min_edge (target-style taker completion)')
    ap.add_argument('--complete-max-cost', type=float, default=0.99,
                    help='maximum combined pair cost accepted by --complete-naked; '
                         'values just above 1.00 allow a small controlled loss')
    ap.add_argument('--nontoxic', action='store_true',
                    help='skip buckets with adverse 1h/3h NO drift (same rule as shadow)')
    ap.add_argument('--ladder', type=int, default=0,
                    help='number of extra deeper price levels per quote (each '
                         'level keeps the same share size; 0=off)')
    ap.add_argument('--queue', action='store_true',
                    help='FIFO model: a print must first consume the touch depth '
                         'recorded at quote time before it can fill us')
    ap.add_argument('--sticky', action='store_true',
                    help='keep an unchanged price-level order across cycles so its '
                         'FIFO queue position is not reset every 30s')
    ap.add_argument('--improve', type=int,
                    help='quote this many ticks relative to the touch; negative '
                         'tests a deeper resting bid (default: replay 1 and 0)')
    a = ap.parse_args()
    start, end = epoch(a.start), epoch(a.end)
    tok, vol, tick, ends, keep = load_meta()
    books = load_books(start, end, keep)
    amap = fm.asset_map()
    prints = load_prints(start, end, keep, amap)
    pyes = load_pyes(start, end, keep) if a.gate else None
    print(f'window {a.start} .. {a.end}: {len(books):,} books, {len(prints):,} prints, '
          f'{len(keep):,} highest conds')
    if not books or not prints:
        print('no tape coverage for this window (books/prints are only available '
              'for the recent recorder period); nothing replayed')
        return
    sfx = f'_f{a.fav_frac:g}' if a.fav_frac else ''
    if a.improve is None:
        configs = ((f'h8s5_i1{sfx}', 0.0, 1), (f'h8s5_i0{sfx}', 0.0, 0),
                   (f'h8s5y10_i1{sfx}', 0.10, 1), (f'h8s5y10_i0{sfx}', 0.10, 0))
    else:
        configs = ((f'h8s5_i{a.improve}{sfx}', 0.0, a.improve),
                   (f'h8s5y10_i{a.improve}{sfx}', 0.10, a.improve))
    for name, floor, improve in configs:
        s = simulate(tok, vol, tick, ends, prints, books, amap, start, end, floor,
                     size=a.size, exposure=a.exposure, improve=improve,
                     pyes=pyes, gate=a.gate, fav_frac=a.fav_frac,
                     pair_at_cap=a.pair_at_cap, min_leg=a.min_leg,
                     max_leg=a.max_leg, max_yes_mid=a.max_yes_mid,
                     fav_size=a.fav_size, max_no_spread=a.max_no_spread,
                     stable_3h=a.stable_3h, complete_naked=a.complete_naked,
                     nontoxic=a.nontoxic, ladder=a.ladder,
                     complete_max_cost=a.complete_max_cost, queue=a.queue,
                     sticky=a.sticky)
        buy = s['buy_cost']
        print(f'\n{name}: fills={s["fills"]:,} buy=${buy:,.0f} sh={s["buy_sh"]:,.0f} '
              f'NO$={s["no_usd"]/buy if buy else 0:.1%} merged={s["merged"]:,.0f} '
              f'merge/buy={s["merged"]/s["buy_sh"] if s["buy_sh"] else 0:.1%} '
              f'pc={s["pc_med"]:.4f}')
        print(f'  merge=${s["merge_pnl"]:,.0f} settle=${s["settle_pnl"]:,.0f} '
              f'mark=${s["mark_pnl"]:,.0f} total=${s["total"]:,.0f} '
              f'per_buy={s["total"]/buy*100 if buy else 0:+.2f}% '
              f'resid={s["residual_sh"]:,.0f}sh/${s["residual_cost"]:,.0f} '
              f'maxinv=${s["max_inv"]:,.0f} pos={s["positions"]}')
        print(f'  residual YES={s["resid_yes_sh"]:,.0f}sh/${s["resid_yes_cost"]:,.0f} '
              f'NO={s["resid_no_sh"]:,.0f}sh/${s["resid_no_cost"]:,.0f}; '
              f'mark YES=${s["mark_yes_pnl"]:,.0f} NO=${s["mark_no_pnl"]:,.0f}; '
              f'settle YES=${s["settle_yes_pnl"]:,.0f} NO=${s["settle_no_pnl"]:,.0f}')
        print('  pc bins: ' + ' '.join(
            f'{b}:n={v[0]},sh={v[1]:.0f},lock=${v[2]:.0f}'
            for b, v in sorted(s['pc_bins'].items())))


if __name__ == '__main__':
    main()
