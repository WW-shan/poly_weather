#!/usr/bin/env python3
"""Attribute a replay payload's intraday marked-equity drawdown.

``maxdd`` here is a mark-to-market liquidity/path diagnostic.  It is not the
cash drawdown of a hold-to-settlement book.  Use ``realized_settle`` in the
output, or ``realized_drawdown.py``, for definite final-settlement cash P&L.
"""

import argparse
import bisect
import collections
import datetime as dt
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import pair_shadow_replay as psr
import pmlib


CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')


def iso(ts):
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).isoformat()


def load_meta(path, wanted):
    out = {}
    wanted = set(wanted)
    for _lineno, row in pmlib.iter_jsonl(path, strict=True,
                                         require_object=True):
        rows = row.get('rows')
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            cond = item.get('conditionId')
            if cond not in wanted:
                continue
            slug = item.get('slug') or ''
            event = item.get('event') or psr.event_key(slug)
            city_match = CITY_RE.search(slug)
            out[cond] = dict(
                slug=slug,
                event=event,
                city=(city_match.group(1) if city_match else '?'),
                end=(psr.epoch(item['end']) if item.get('end') else None),
            )
    return out


def load_series(path, start, end, conditions):
    rows = psr.load_books(start, end, set(conditions), mark_cutoff=end,
                          path=path)
    series = collections.defaultdict(list)
    for row in rows:
        ts = float(row['ts'])
        if row.get('empty') is True:
            series[row['cond']].append((ts, None, None, None, None))
            continue
        series[row['cond']].append((
            ts, float(row['yes_bid']), float(row['yes_ask']),
            float(row['no_bid']), float(row['no_ask'])))
    return series


def latest(series, cond, now, max_age=None):
    rows = series.get(cond) or ()
    i = bisect.bisect_right([row[0] for row in rows], float(now)) - 1
    if i < 0:
        return None
    row = rows[i]
    # The newest event wins.  A tombstone means no book; never fall through to
    # an older numeric row just because the current state is unquotable.
    if len(row) < 5 or any(value is None for value in row[1:5]):
        return None
    if max_age is not None and float(now) - row[0] > float(max_age) + 1e-9:
        return None
    return row


def mark_for(series, cond, now, book_age):
    row = latest(series, cond, now, max_age=book_age)
    if row is not None:
        mid = (row[1] + row[2]) / 2.0
        return dict(mid=mid, stale_mid=mid, fresh=True,
                    book_ts=row[0], age=now - row[0])
    stale = latest(series, cond, now, max_age=None)
    if stale is not None:
        stale_mid = (stale[1] + stale[2]) / 2.0
        return dict(mid=0.5, stale_mid=stale_mid, fresh=False, book_ts=stale[0],
                    age=now - stale[0])
    return dict(mid=0.5, stale_mid=None, fresh=False, book_ts=None, age=None)


def add_fill(pos, fill):
    leg = str(fill.get('leg') or '')
    if leg not in ('yes', 'no'):
        return
    size = float(fill.get('size') or 0.0)
    price = float(fill.get('price') or 0.0)
    alloc = fill.get('sleeve_alloc') or {}
    if alloc:
        parts = [(str(k), float(v)) for k, v in alloc.items() if float(v) > 0]
    else:
        parts = [('?', size)]
    total = sum(v for _k, v in parts)
    if total <= 0:
        return
    pos[leg] += size
    pos[leg + '_cost'] += size * price
    for sleeve, part in parts:
        qty = size * part / total
        pos['sleeve'][sleeve][leg] += qty
        pos['sleeve'][sleeve][leg + '_cost'] += qty * price


def merge_all(positions, cash):
    for pos in positions.values():
        while pos['yes'] > 1e-9 and pos['no'] > 1e-9:
            qty = min(pos['yes'], pos['no'])
            yes_avg = pos['yes_cost'] / pos['yes']
            no_avg = pos['no_cost'] / pos['no']
            pos['yes'] -= qty
            pos['no'] -= qty
            pos['yes_cost'] -= qty * yes_avg
            pos['no_cost'] -= qty * no_avg
            cash += qty
            for sleeve in pos['sleeve'].values():
                for leg, total_key, cost_key in (
                        ('yes', 'yes', 'yes_cost'), ('no', 'no', 'no_cost')):
                    held = pos[leg]
                    if held <= 1e-9:
                        sleeve[leg] = sleeve[leg + '_cost'] = 0.0
                        continue
                    share = min(1.0, qty / held)
                    sleeve[leg] -= sleeve[leg] * share
                    sleeve[leg + '_cost'] -= sleeve[leg + '_cost'] * share
    return cash


def snapshot(positions, series, now, book_age, meta):
    items = []
    totals = collections.defaultdict(float)
    for cond, pos in positions.items():
        if pos['yes'] <= 1e-9 and pos['no'] <= 1e-9:
            continue
        mark = mark_for(series, cond, now, book_age)
        mid = mark['mid']
        value = pos['yes'] * mid + pos['no'] * (1.0 - mid)
        cost = pos['yes_cost'] + pos['no_cost']
        pnl = value - cost
        stale = latest(series, cond, now, max_age=None)
        stale_value = None
        if stale is not None:
            stale_mid = (stale[1] + stale[2]) / 2.0
            stale_value = pos['yes'] * stale_mid + pos['no'] * (1.0 - stale_mid)
        cost_value = cost if not mark['fresh'] else value
        basis_value = cost
        sleeve_detail = {}
        for sleeve, sp in pos['sleeve'].items():
            s_cost = sp['yes_cost'] + sp['no_cost']
            s_value = sp['yes'] * mid + sp['no'] * (1.0 - mid)
            sleeve_detail[sleeve] = dict(
                yes=sp['yes'], no=sp['no'], cost=s_cost, value=s_value,
                pnl=s_value - s_cost)
        info = meta.get(cond) or {}
        item = dict(
            cond=cond, slug=info.get('slug'), event=info.get('event'),
            city=info.get('city'), end=info.get('end'),
            yes=pos['yes'], no=pos['no'], yes_cost=pos['yes_cost'],
            no_cost=pos['no_cost'], cost=cost, value=value, pnl=pnl,
            mid=mid, fresh=mark['fresh'], book_ts=mark['book_ts'],
            age=mark['age'], sleeves=sleeve_detail,
            stale_value=stale_value,
            cost_value=cost_value,
            basis_value=basis_value,
            fallback_effect=(value - stale_value if stale_value is not None
                             else None),
            entry_no=(pos['no_cost'] / pos['no'] if pos['no'] > 1e-9 else None),
            entry_yes=(pos['yes_cost'] / pos['yes'] if pos['yes'] > 1e-9 else None),
            entry_band=band(pos['no_cost'] / pos['no'] if pos['no'] > 1e-9 else None))
        items.append(item)
        totals['cost'] += cost
        totals['value'] += value
        totals['pnl'] += pnl
        totals['cost_value'] += cost_value
        totals['basis_value'] += basis_value
        if stale_value is not None:
            totals['stale_value'] += stale_value
            totals['stale_pnl'] += stale_value - cost
        if mark['fresh']:
            totals['fresh_cost'] += cost
            totals['fresh_value'] += value
            totals['fresh_pnl'] += pnl
            totals['fresh_n'] += 1
        else:
            totals['fallback_cost'] += cost
            totals['fallback_value'] += value
            totals['fallback_pnl'] += pnl
            totals['fallback_n'] += 1
            if item['fallback_effect'] is not None:
                totals['fallback_effect'] += item['fallback_effect']
        if mark['book_ts'] is None:
            totals['nobook_cost'] += cost
            totals['nobook_value'] += value
            totals['nobook_pnl'] += pnl
            totals['nobook_n'] += 1
    items.sort(key=lambda x: x['pnl'])
    return items, dict(totals)


def summarize_group(items, key):
    out = collections.defaultdict(lambda: dict(n=0, cost=0.0, value=0.0,
                                                pnl=0.0, shares=0.0))
    for item in items:
        if key == 'sleeve':
            for sleeve, detail in (item.get('sleeves') or {}).items():
                shares = (float(detail.get('yes') or 0.0)
                          + float(detail.get('no') or 0.0))
                if shares <= 1e-9:
                    continue
                row = out[sleeve]
                row['n'] += 1
                row['shares'] += shares
                row['cost'] += float(detail.get('cost') or 0.0)
                row['value'] += float(detail.get('value') or 0.0)
                row['pnl'] += float(detail.get('pnl') or 0.0)
        elif key == 'leg':
            for leg in ('yes', 'no'):
                if item[leg] <= 1e-9:
                    continue
                row = out[leg]
                row['n'] += 1
                row['shares'] += item[leg]
                row['cost'] += item[leg + '_cost']
                if leg == 'yes':
                    row['value'] += item['yes'] * item['mid']
                    row['pnl'] += item['yes'] * item['mid'] - item['yes_cost']
                else:
                    row['value'] += item['no'] * (1.0 - item['mid'])
                    row['pnl'] += item['no'] * (1.0 - item['mid']) - item['no_cost']
            continue
        else:
            value = item.get(key)
            row = out[value]
            row['n'] += 1
            row['shares'] += item['yes'] + item['no']
            row['cost'] += item['cost']
            row['value'] += item['value']
            row['pnl'] += item['pnl']
    return out


def band(price):
    if price is None:
        return '?'
    if price < 0.80:
        return '<0.80'
    if price < 0.85:
        return '0.80-0.85'
    if price < 0.90:
        return '0.85-0.90'
    if price < 0.92:
        return '0.90-0.92'
    return '0.92+'


def build_path(payload, series, meta, book_age):
    start = psr.epoch(payload['start'])
    end = psr.epoch(payload['end'])
    cycle = int((payload.get('config') or {}).get('cycle') or 30)
    exposure = float((payload.get('config') or {}).get('exposure') or 0.0)
    fills = payload.get('fills') or []
    settles = payload.get('settle_log') or []
    fills_by_cycle = collections.defaultdict(list)
    for fill in fills:
        raw = fill.get('cycle_ts')
        try:
            ts = int(float(raw))
        except (TypeError, ValueError):
            ts = int(start + ((float(fill.get('ts')) - start) // cycle) * cycle)
        fills_by_cycle[ts].append(fill)
    settles_by_cycle = collections.defaultdict(list)
    for event in settles:
        try:
            settles_by_cycle[int(float(event.get('ts')))].append(event)
        except (TypeError, ValueError):
            continue

    positions = collections.defaultdict(lambda: dict(
        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0,
        sleeve=collections.defaultdict(lambda: dict(
            yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))))
    cash = exposure
    peak = 0.0
    maxdd = 0.0
    min_eq = 0.0
    peak_ts = start
    trough_ts = start
    stale_peak = 0.0
    stale_maxdd = 0.0
    stale_peak_ts = start
    stale_trough_ts = start
    stale_dd_peak = 0.0
    stale_dd_peak_ts = start
    stale_dd_trough_eq = 0.0
    cost_peak = 0.0
    cost_maxdd = 0.0
    cost_peak_ts = start
    cost_trough_ts = start
    cost_dd_peak = 0.0
    cost_dd_peak_ts = start
    cost_dd_trough_eq = 0.0
    basis_peak = 0.0
    basis_maxdd = 0.0
    basis_peak_ts = start
    basis_trough_ts = start
    basis_dd_peak = 0.0
    basis_dd_peak_ts = start
    basis_dd_trough_eq = 0.0
    dd_peak = 0.0
    dd_peak_ts = start
    dd_trough_eq = 0.0
    peak_items = []
    trough_items = []
    path = []
    for now in range(int(start), int(end), cycle):
        for event in settles_by_cycle.get(now, ()):
            cond = str(event.get('cond') or '').lower()
            pos = positions.get(cond)
            winner = event.get('winner') or {}
            if pos is None or not psr.definite_winner(winner):
                continue
            cash += pos['yes'] if winner.get('yes') else pos['no']
            pos['yes'] = pos['no'] = pos['yes_cost'] = pos['no_cost'] = 0.0
            for sleeve in pos['sleeve'].values():
                sleeve['yes'] = sleeve['no'] = 0.0
                sleeve['yes_cost'] = sleeve['no_cost'] = 0.0
        for fill in fills_by_cycle.get(now, ()):
            cond = str(fill.get('cond') or '').lower()
            pos = positions[cond]
            add_fill(pos, fill)
            cash -= float(fill.get('size') or 0.0) * float(fill.get('price') or 0.0)
        cash = merge_all(positions, cash)
        items, totals = snapshot(positions, series, now, book_age, meta)
        marked = totals.get('value', 0.0)
        eq = cash - exposure + marked
        stale_marked = totals.get('stale_value', marked)
        eq_stale = cash - exposure + stale_marked
        cost_marked = totals.get('cost_value', marked)
        eq_cost = cash - exposure + cost_marked
        basis_marked = totals.get('basis_value', marked)
        eq_basis = cash - exposure + basis_marked
        if eq > peak:
            peak = eq
            peak_ts = now
            peak_items = items
        dd = peak - eq
        if dd > maxdd:
            maxdd = dd
            dd_peak = peak
            dd_peak_ts = peak_ts
            dd_trough_eq = eq
            trough_ts = now
            trough_items = items
        if eq_stale > stale_peak:
            stale_peak = eq_stale
            stale_peak_ts = now
        if stale_peak - eq_stale > stale_maxdd:
            stale_maxdd = stale_peak - eq_stale
            stale_dd_peak = stale_peak
            stale_dd_peak_ts = stale_peak_ts
            stale_dd_trough_eq = eq_stale
            stale_trough_ts = now
        if eq_cost > cost_peak:
            cost_peak = eq_cost
            cost_peak_ts = now
        if cost_peak - eq_cost > cost_maxdd:
            cost_maxdd = cost_peak - eq_cost
            cost_dd_peak = cost_peak
            cost_dd_peak_ts = cost_peak_ts
            cost_dd_trough_eq = eq_cost
            cost_trough_ts = now
        if eq_basis > basis_peak:
            basis_peak = eq_basis
            basis_peak_ts = now
        if basis_peak - eq_basis > basis_maxdd:
            basis_maxdd = basis_peak - eq_basis
            basis_dd_peak = basis_peak
            basis_dd_peak_ts = basis_peak_ts
            basis_dd_trough_eq = eq_basis
            basis_trough_ts = now
        min_eq = min(min_eq, eq)
        path.append(dict(ts=now, eq=eq, eq_stale=eq_stale, eq_cost=eq_cost,
                         eq_basis=eq_basis,
                         cash_pnl=cash - exposure,
                         marked=marked, peak=peak, dd=dd,
                         positions=len(items),
                         fresh_cost=totals.get('fresh_cost', 0.0),
                         fallback_cost=totals.get('fallback_cost', 0.0),
                         nobook_cost=totals.get('nobook_cost', 0.0),
                         fallback_n=totals.get('fallback_n', 0),
                         nobook_n=totals.get('nobook_n', 0),
                         unrealized=totals.get('pnl', 0.0)))
    return dict(start=start, end=end, cycle=cycle, exposure=exposure,
                peak=peak, maxdd=maxdd, min_eq=min_eq,
                peak_ts=peak_ts, trough_ts=trough_ts, path=path,
                peak_items=peak_items, trough_items=trough_items,
                dd_peak=dd_peak, dd_peak_ts=dd_peak_ts,
                dd_trough_eq=dd_trough_eq,
                stale_peak=stale_peak, stale_maxdd=stale_maxdd,
                stale_peak_ts=stale_peak_ts, stale_trough_ts=stale_trough_ts,
                stale_dd_peak=stale_dd_peak,
                stale_dd_peak_ts=stale_dd_peak_ts,
                stale_dd_trough_eq=stale_dd_trough_eq,
                cost_peak=cost_peak, cost_maxdd=cost_maxdd,
                cost_peak_ts=cost_peak_ts, cost_trough_ts=cost_trough_ts,
                cost_dd_peak=cost_dd_peak,
                cost_dd_peak_ts=cost_dd_peak_ts,
                cost_dd_trough_eq=cost_dd_trough_eq,
                basis_peak=basis_peak, basis_maxdd=basis_maxdd,
                basis_peak_ts=basis_peak_ts, basis_trough_ts=basis_trough_ts,
                basis_dd_peak=basis_dd_peak,
                basis_dd_peak_ts=basis_dd_peak_ts,
                basis_dd_trough_eq=basis_dd_trough_eq)


def group_rows(items, key):
    out = summarize_group(items, key)
    return sorted(out.items(), key=lambda kv: kv[1].get('pnl', 0.0))


def realized_settle_stats(payload):
    """Realized settlement stats, including final residuals when possible.

    The old implementation read only ``settle_log``.  Replays that settle
    residual positions in the final accounting pass have an empty
    ``settle_log``, so that implementation silently reported zero.  Use the
    independent settled-cash reconstruction when the payload has a causal
    resolution sidecar; keep the event-log fallback for older payloads.
    """
    try:
        import realized_drawdown as rd
        rebuilt = rd.summarize_payload(payload)
        if (rebuilt['settlement_wins'] + rebuilt['settlement_losses']
                + rebuilt['settlement_flats'] > 0):
            worst = rebuilt['worst_settlement']
            return dict(
                settles=(rebuilt['settlement_wins']
                         + rebuilt['settlement_losses']
                         + rebuilt['settlement_flats']),
                net=rebuilt['settle_pnl'],
                wins=rebuilt['settlement_wins'],
                losses=rebuilt['settlement_losses'],
                loss_sum=rebuilt['gross_settlement_losses'],
                worst_pnl=worst['pnl'] if worst else None,
                worst_event=worst,
                maxdd=rebuilt['realized_maxdd'],
                settlement_maxdd=rebuilt['settlement_maxdd'],
                loss_from_start=rebuilt['realized_loss_from_start'],
                settlement_loss_from_start=rebuilt[
                    'settlement_loss_from_start'],
                source='settled_cash',
            )
    except Exception as exc:
        rebuild_error = f'{type(exc).__name__}: {exc}'
    else:
        rebuild_error = 'no settled cash events'
    events = sorted(payload.get('settle_log') or [],
                    key=lambda row: float(row.get('ts') or 0.0))
    cum = peak = maxdd = min_cum = 0.0
    losses = []
    worst = None
    for event in events:
        try:
            pnl = float(event.get('pnl'))
        except (TypeError, ValueError):
            continue
        cum += pnl
        peak = max(peak, cum)
        min_cum = min(min_cum, cum)
        if peak - cum > maxdd:
            maxdd = peak - cum
        if pnl < 0:
            losses.append(pnl)
            if worst is None or pnl < float(worst.get('pnl')):
                worst = event
    return dict(
        settles=len(events),
        net=sum(float(e.get('pnl') or 0.0) for e in events),
        wins=len(events) - len(losses),
        losses=len(losses),
        loss_sum=sum(losses),
        worst_pnl=min(losses) if losses else None,
        worst_event=worst,
        maxdd=maxdd,
        settlement_maxdd=maxdd,
        loss_from_start=max(0.0, -min_cum),
        settlement_loss_from_start=max(0.0, -min_cum),
        source='settle_log',
        rebuild_error=rebuild_error,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('payload')
    ap.add_argument('--books',
                    default='data/research/_frozen/tape_20261025T1850Z/books.jsonl')
    ap.add_argument('--universe-hist',
                    default='data/research/_frozen/tape_20261025T1850Z/universe_hist.jsonl')
    ap.add_argument('--book-age', type=float, default=300.0)
    ap.add_argument('--json-out')
    args = ap.parse_args()
    payload = pmlib.load_json_strict(args.payload)
    conds = {str(f.get('cond') or '').lower() for f in payload.get('fills') or []}
    meta = load_meta(args.universe_hist, conds)
    series = load_series(args.books, psr.epoch(payload['start']),
                         psr.epoch(payload['end']), conds)
    result = build_path(payload, series, meta, args.book_age)
    result['payload'] = args.payload
    result['meta_missing'] = sorted(conds - set(meta))
    def totals_for(items):
        out = collections.defaultdict(float)
        for item in items:
            for key in ('cost', 'value', 'pnl'):
                out[key] += item[key]
            if item['fresh']:
                out['fresh_cost'] += item['cost']
                out['fresh_n'] += 1
            else:
                out['fallback_cost'] += item['cost']
                out['fallback_n'] += 1
                if item['fallback_effect'] is not None:
                    out['fallback_effect'] += item['fallback_effect']
        return dict(out)
    result['peak_totals'] = totals_for(result['peak_items'])
    result['trough_totals'] = totals_for(result['trough_items'])
    result['realized_settle'] = realized_settle_stats(payload)
    result['groups'] = {
        key: group_rows(result['trough_items'], key)
        for key in ('sleeve', 'leg', 'city', 'event', 'slug', 'entry_band')
    }
    result['peak_snapshot'] = {
        'ts': result['peak_ts'], 'items': result['peak_items']}
    if args.json_out:
        with open(args.json_out, 'w') as fh:
            json.dump(result, fh, indent=2, sort_keys=True)
    print(json.dumps({
        'payload': result['payload'], 'start': iso(result['start']),
        'end': iso(result['end']), 'peak_ts': iso(result['peak_ts']),
        'trough_ts': iso(result['trough_ts']), 'peak': result['peak'],
        'maxdd': result['maxdd'], 'min_eq': result['min_eq'],
        'maxdd_kind': 'intraday_mark_to_market_diagnostic',
        'maxdd_flat': result['maxdd'],
        'maxdd_last_mid': result['stale_maxdd'],
        'maxdd_cost_basis': result['basis_maxdd'],
        'maxdd_fresh_stale_hybrid': result['cost_maxdd'],
        'realized_settle': result['realized_settle'],
        'stale_maxdd_ratio': (result['stale_maxdd'] / result['maxdd']
                              if result['maxdd'] > 0 else None),
        'dd_peak': result['dd_peak'],
        'dd_peak_ts': iso(result['dd_peak_ts']),
        'dd_trough_eq': result['dd_trough_eq'],
        'stale_peak': result['stale_peak'],
        'stale_maxdd': result['stale_maxdd'],
        'stale_peak_ts': iso(result['stale_peak_ts']),
        'stale_trough_ts': iso(result['stale_trough_ts']),
        'stale_dd_peak': result['stale_dd_peak'],
        'stale_dd_peak_ts': iso(result['stale_dd_peak_ts']),
        'stale_dd_trough_eq': result['stale_dd_trough_eq'],
        'cost_peak': result['cost_peak'],
        'cost_maxdd': result['cost_maxdd'],
        'cost_peak_ts': iso(result['cost_peak_ts']),
        'cost_trough_ts': iso(result['cost_trough_ts']),
        'cost_dd_peak': result['cost_dd_peak'],
        'cost_dd_peak_ts': iso(result['cost_dd_peak_ts']),
        'cost_dd_trough_eq': result['cost_dd_trough_eq'],
        'basis_peak': result['basis_peak'],
        'basis_maxdd': result['basis_maxdd'],
        'basis_peak_ts': iso(result['basis_peak_ts']),
        'basis_trough_ts': iso(result['basis_trough_ts']),
        'basis_dd_peak': result['basis_dd_peak'],
        'basis_dd_peak_ts': iso(result['basis_dd_peak_ts']),
        'basis_dd_trough_eq': result['basis_dd_trough_eq'],
        'meta_missing': len(result['meta_missing']),
        'peak_totals': result['peak_totals'],
        'trough_totals': result['trough_totals'],
        'peak_positions': result['peak_items'][:8],
        'top_positions': result['trough_items'][:12],
        'by_sleeve': result['groups']['sleeve'],
        'by_leg': result['groups']['leg'],
        'by_city': result['groups']['city'][:10],
        'by_band': result['groups']['entry_band'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
