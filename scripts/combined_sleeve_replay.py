#!/usr/bin/env python3
"""Replay two already-simulated sleeves in one shared-inventory portfolio.

The input files are pair_shadow_replay fill logs.  This script does not
re-quote; it re-accounts the buys from both sleeves as one portfolio:

- positions and pair merges are shared across sleeves;
- inventory is held until the market's real end date and settled only from
  the strict 0/1 map in the fill logs;
- optional shared per-event cost cap can reject fills that would breach it;
- optional shared total-inventory cost cap can reject fills that would breach
  the portfolio budget after accounting for pair merges;
- unresolved positions remain visible and are used for strict bounds.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pair_shadow_replay as psr


DAY_RE = re.compile(r'(\d{2}-\d{2})\.json$')


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def load_sleeve(pattern, sleeve):
    """Load fill logs and strict settlement maps, grouped by day suffix."""
    fills, settled, windows = [], {}, {}
    for path in sorted(glob.glob(pattern)):
        data = json.load(open(path, encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError(f'{path}: fill log is not an object')
        m = DAY_RE.search(os.path.basename(path))
        if not m:
            raise ValueError(f'cannot parse day from {path}')
        day = m.group(1)
        raw_fills = data.get('fills') or []
        raw_settled = data.get('settled') or {}
        if not isinstance(raw_fills, list) or not isinstance(raw_settled, dict):
            raise ValueError(f'{path}: fills/settled have invalid types')
        tagged = []
        for fill in raw_fills:
            if not isinstance(fill, dict):
                raise ValueError(f'{path}: fill row is not an object')
            row = dict(fill)
            row['sleeve'] = sleeve
            tagged.append(row)
        fills.extend(tagged)
        _merge_settled(settled, raw_settled, path)
        window = windows.setdefault(day, dict(fills=[], settled={}))
        window['fills'].extend(tagged)
        _merge_settled(window['settled'], raw_settled,
                       f'{path} ({day})')
    if not fills:
        raise ValueError(f'no fills matched {pattern}')
    return fills, settled, windows


def _merge_cost(pos, leg, qty, price):
    """Cost removed by merging a tentative fill, without mutating pos."""
    yes = pos['yes'] + (qty if leg == 'yes' else 0.0)
    no = pos['no'] + (qty if leg == 'no' else 0.0)
    yes_cost = pos['yes_cost'] + (qty * price if leg == 'yes' else 0.0)
    no_cost = pos['no_cost'] + (qty * price if leg == 'no' else 0.0)
    matched = min(yes, no)
    if matched <= 1e-12:
        return 0.0
    return matched * (yes_cost / yes + no_cost / no)


def _merge_settled(dst, src, source='settled'):
    """Merge strict settlement maps without silently choosing a winner."""
    for cond, winner in (src or {}).items():
        previous = dst.get(cond)
        if previous is not None and previous != winner:
            raise ValueError(
                f'conflicting settlement for {cond} in {source}: '
                f'{previous} vs {winner}')
        dst[cond] = winner


def load_resolution_times(path):
    raw = json.load(open(path, encoding='utf-8'))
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


def replay(fills, settled, ends, event_of, cutoff,
           event_cap=None, exposure_cap=None, priority=('q', 'low'),
           initial_cash=10500.0, settle_grace=3600.0, resolution_times=None):
    """Replay tagged buys as one portfolio and return accounting metrics."""
    try:
        settle_grace = float(settle_grace)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('settle_grace must be numeric')
    if not math.isfinite(settle_grace) or settle_grace < 0:
        raise ValueError('settle_grace must be finite and >= 0')
    resolution_times = (None if resolution_times is None
                        else dict(resolution_times))
    positions = {}
    cash = float(initial_cash)
    merged_sets = merged_cost = 0.0
    event_realized = collections.defaultdict(float)
    merge_pnl = []
    buy_usd = shares = 0.0
    fill_count = 0
    settle_pnl = settled_cost = 0.0
    max_inv = max_event = 0.0
    dropped = 0
    dropped_cost = 0.0
    priority = {name: i for i, name in enumerate(priority)}

    def merge_pairs(cond):
        nonlocal cash, merged_sets, merged_cost
        pos = positions[cond]
        while pos['yes'] > 1e-9 and pos['no'] > 1e-9:
            matched = min(pos['yes'], pos['no'])
            yes_avg = pos['yes_cost'] / pos['yes']
            no_avg = pos['no_cost'] / pos['no']
            cost = matched * (yes_avg + no_avg)
            pos['yes'] -= matched
            pos['no'] -= matched
            pos['yes_cost'] -= matched * yes_avg
            pos['no_cost'] -= matched * no_avg
            cash += matched
            merged_sets += matched
            merged_cost += cost
            event_realized[event_of.get(cond, cond)] += matched - cost
            merge_pnl.append(matched - cost)

    def settle_due(now):
        nonlocal cash, settle_pnl, settled_cost
        for cond, pos in list(positions.items()):
            if pos['yes'] <= 1e-9 and pos['no'] <= 1e-9:
                continue
            end = ends.get(cond)
            winner = settled.get(cond)
            if end is None or float(now) < float(end) or not psr.definite_winner(winner):
                continue
            rt = (None if resolution_times is None else
                  resolution_times.get(cond)
                  or resolution_times.get(str(cond).lower()))
            if resolution_times is not None:
                eligible = rt is not None and float(rt) <= float(now)
            else:
                eligible = float(end) + settle_grace <= float(now)
            if not eligible:
                continue
            cost = pos['yes_cost'] + pos['no_cost']
            payout = pos['yes'] if winner.get('yes') else pos['no']
            cash += payout
            settle_pnl += payout - cost
            settled_cost += cost
            event_realized[event_of.get(cond, cond)] += payout - cost
            positions.pop(cond, None)

    def event_cost(event):
        return sum(pos['yes_cost'] + pos['no_cost']
                   for cond, pos in positions.items()
                   if event_of.get(cond, cond) == event)

    def inventory_cost():
        return sum(pos['yes_cost'] + pos['no_cost']
                   for pos in positions.values())

    def refresh_peaks():
        nonlocal max_inv, max_event
        inventory = sum(pos['yes_cost'] + pos['no_cost']
                        for pos in positions.values())
        max_inv = max(max_inv, inventory)
        by_event = collections.defaultdict(float)
        for cond, pos in positions.items():
            by_event[event_of.get(cond, cond)] += pos['yes_cost'] + pos['no_cost']
        if by_event:
            max_event = max(max_event, max(by_event.values()))

    ordered = sorted(fills, key=lambda x: (x['ts'],
                                           priority.get(x.get('sleeve'), 99),
                                           x['cond'], x['leg']))
    for fill in ordered:
        settle_due(fill['ts'])
        cond, leg = fill['cond'], fill['leg']
        end = ends.get(cond)
        if end is not None and float(fill['ts']) >= float(end):
            continue
        qty, price = float(fill['size']), float(fill['price'])
        pos = positions.setdefault(cond, dict(yes=0.0, no=0.0,
                                              yes_cost=0.0, no_cost=0.0))
        event = event_of.get(cond, cond)
        old_cost = pos['yes_cost'] + pos['no_cost']
        post_cost = old_cost + qty * price - _merge_cost(pos, leg, qty, price)
        if event_cap is not None:
            post_event = event_cost(event) - old_cost + post_cost
            if post_event > float(event_cap) + 1e-9:
                dropped += 1
                dropped_cost += qty * price
                continue
        if exposure_cap is not None:
            post_inventory = inventory_cost() - old_cost + post_cost
            if post_inventory > float(exposure_cap) + 1e-9:
                dropped += 1
                dropped_cost += qty * price
                continue
        cash -= qty * price
        pos[leg] += qty
        pos[leg + '_cost'] += qty * price
        buy_usd += qty * price
        shares += qty
        fill_count += 1
        merge_pairs(cond)
        refresh_peaks()

    settle_due(cutoff)
    unresolved_cost = 0.0
    upper_extra = 0.0
    open_conditions = []
    for cond, pos in positions.items():
        if pos['yes'] <= 1e-9 and pos['no'] <= 1e-9:
            continue
        cost = pos['yes_cost'] + pos['no_cost']
        unresolved_cost += cost
        upper_extra += max(pos['yes'], pos['no']) - cost
        open_conditions.append(dict(
            cond=cond, event=event_of.get(cond, cond),
            yes=pos['yes'], no=pos['no'], cost=cost,
            end=ends.get(cond),
            settled=psr.definite_winner(settled.get(cond))))
    realized = sum(merge_pnl) + settle_pnl
    return dict(
        fills=fill_count, buy_usd=buy_usd, shares=shares,
        realized_usd=realized, edge_c=(realized / shares * 100.0) if shares else 0.0,
        merge_pnl=sum(merge_pnl), settle_pnl=settle_pnl,
        merged_sets=merged_sets, merged_cost=merged_cost,
        cash=cash,
        max_inv=max_inv, max_event=max_event,
        unresolved_cost=unresolved_cost,
        strict_bounds=[realized - unresolved_cost, realized + upper_extra],
        dropped_fills=dropped, dropped_cost=dropped_cost,
        event_pnl=dict(event_realized), open_conditions=open_conditions)


def _event_concentration(event_pnl):
    positive = sorted((v for v in event_pnl.values() if v > 0), reverse=True)
    total = sum(positive)
    if not positive or total <= 0:
        return dict(events=len(event_pnl), positive_events=0,
                    top1_share_pct=0.0, top5_share_pct=0.0)
    return dict(events=len(event_pnl), positive_events=len(positive),
                top1_share_pct=positive[0] / total * 100.0,
                top5_share_pct=sum(positive[:5]) / total * 100.0)


def _window_results(q_windows, low_windows, settled, ends, event_of, cutoff,
                    event_cap=None, exposure_cap=None, priority=('q', 'low'),
                    initial_cash=10500.0, settle_grace=3600.0,
                    resolution_times=None):
    rows = []
    for day in sorted(set(q_windows) | set(low_windows)):
        merged_settled = {}
        qw = q_windows.get(day) or {}
        lw = low_windows.get(day) or {}
        _merge_settled(merged_settled, qw.get('settled') or {},
                       f'q {day}')
        _merge_settled(merged_settled, lw.get('settled') or {},
                       f'low {day}')
        result = replay((qw.get('fills') or []) + (lw.get('fills') or []),
                        merged_settled, ends, event_of, cutoff,
                        event_cap=event_cap, exposure_cap=exposure_cap,
                        priority=priority,
                        initial_cash=initial_cash,
                        settle_grace=settle_grace,
                        resolution_times=resolution_times)
        rows.append(dict(day=day, realized_usd=result['realized_usd'],
                         fills=result['fills'], shares=result['shares'],
                         max_inv=result['max_inv'],
                         max_event=result['max_event']))
    return rows


def _metrics(result):
    return dict(fills=result['fills'], buy_usd=result['buy_usd'],
                shares=result['shares'], realized_usd=result['realized_usd'],
                edge_c=result['edge_c'], max_inv=result['max_inv'],
                max_event=result['max_event'],
                unresolved_cost=result['unresolved_cost'],
                strict_bounds=result['strict_bounds'],
                dropped_fills=result['dropped_fills'],
                dropped_cost=result['dropped_cost'])


def build_report(q_pattern, low_pattern, label, settle_cutoff,
                 event_cap=500.0, exposure_cap=None, initial_cash=10500.0,
                 settle_grace=3600.0, resolution_times=None):
    tok, vol, tick, ends, keep = psr.load_meta('highest')
    event_of = {}
    for line in open('data/tape/universe_hist.jsonl', encoding='utf-8'):
        try:
            data = json.loads(line)
        except Exception:
            continue
        for row in data.get('rows', []):
            cond, slug = row.get('conditionId'), row.get('slug', '')
            if cond and slug:
                event_of[cond] = psr.event_key(slug)

    q_fills, q_settled, q_windows = load_sleeve(q_pattern, 'q')
    low_fills, low_settled, low_windows = load_sleeve(low_pattern, 'low')
    settled = {}
    _merge_settled(settled, q_settled, 'q fills')
    _merge_settled(settled, low_settled, 'low fills')
    cutoff = psr.epoch(settle_cutoff)

    q_result = replay(q_fills, settled, ends, event_of, cutoff,
                      initial_cash=initial_cash, settle_grace=settle_grace,
                      resolution_times=resolution_times)
    low_result = replay(low_fills, settled, ends, event_of, cutoff,
                        initial_cash=initial_cash, settle_grace=settle_grace,
                        resolution_times=resolution_times)
    combined = replay(q_fills + low_fills, settled, ends, event_of, cutoff,
                      exposure_cap=exposure_cap, initial_cash=initial_cash,
                      settle_grace=settle_grace,
                      resolution_times=resolution_times)
    capped = replay(q_fills + low_fills, settled, ends, event_of, cutoff,
                    event_cap=event_cap, exposure_cap=exposure_cap,
                    initial_cash=initial_cash, settle_grace=settle_grace,
                    resolution_times=resolution_times)

    uncapped_windows = _window_results(q_windows, low_windows, settled, ends,
                                       event_of, cutoff,
                                       exposure_cap=exposure_cap,
                                       initial_cash=initial_cash,
                                       settle_grace=settle_grace,
                                       resolution_times=resolution_times)
    capped_windows = _window_results(q_windows, low_windows, settled, ends,
                                     event_of, cutoff, event_cap=event_cap,
                                     exposure_cap=exposure_cap,
                                     initial_cash=initial_cash,
                                     settle_grace=settle_grace,
                                     resolution_times=resolution_times)
    q_events = {event_of.get(f['cond'], f['cond']) for f in q_fills}
    low_events = {event_of.get(f['cond'], f['cond']) for f in low_fills}
    overlap = q_events & low_events
    report = dict(
        generated_utc=utc_now(), label=label,
        config=dict(settle_cutoff=settle_cutoff, event_cap=event_cap,
                    exposure_cap=exposure_cap, initial_cash=initial_cash,
                    settle_grace=settle_grace,
                    resolution_times='provided' if resolution_times else None,
                    q_pattern=q_pattern,
                    low_pattern=low_pattern),
        q=_metrics(q_result), low=_metrics(low_result),
        combined=_metrics(combined), capped=_metrics(capped),
        concentration=_event_concentration(combined['event_pnl']),
        capped_concentration=_event_concentration(capped['event_pnl']),
        event_overlap=len(overlap),
        low_overlap_pnl=sum(low_result['event_pnl'].get(e, 0.0) for e in overlap),
        combined_overlap_pnl=sum(combined['event_pnl'].get(e, 0.0) for e in overlap),
        windows=uncapped_windows, capped_windows=capped_windows,
        positive_windows=sum(1 for r in uncapped_windows if r['realized_usd'] > 0),
        worst_window_usd=min((r['realized_usd'] for r in uncapped_windows), default=0.0),
        capped_positive_windows=sum(1 for r in capped_windows if r['realized_usd'] > 0),
        capped_worst_window_usd=min((r['realized_usd'] for r in capped_windows), default=0.0),
        open_conditions=combined['open_conditions'],
        capped_open_conditions=capped['open_conditions'])
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--q-pattern', required=True)
    ap.add_argument('--low-pattern', required=True)
    ap.add_argument('--label', required=True)
    ap.add_argument('--settle-cutoff', default='2026-10-27T12:00:00Z')
    ap.add_argument('--event-cap', type=float, default=500.0)
    ap.add_argument('--max-exposure', type=float, default=None,
                    help='shared total inventory-cost cap across both sleeves; '
                         'post-hoc conservative filter, not a re-quote')
    ap.add_argument('--initial-cash', type=float, default=10500.0)
    ap.add_argument('--settle-grace', type=float, default=3600.0)
    ap.add_argument('--resolution-times', default=None)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    resolution_times = (load_resolution_times(args.resolution_times)
                        if args.resolution_times else None)
    report = build_report(args.q_pattern, args.low_pattern, args.label,
                          args.settle_cutoff, args.event_cap,
                          args.max_exposure, args.initial_cash,
                          args.settle_grace, resolution_times)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    tmp = args.out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
        fh.write('\n')
    os.replace(tmp, args.out)
    print(json.dumps({k: report[k] for k in
                      ('label', 'q', 'low', 'combined', 'capped',
                       'positive_windows', 'worst_window_usd',
                       'capped_positive_windows', 'capped_worst_window_usd',
                       'event_overlap', 'concentration')}, indent=2))


if __name__ == '__main__':
    main()
