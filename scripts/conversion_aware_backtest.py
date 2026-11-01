#!/usr/bin/env python3
"""Frozen conversion-aware selected-range NO basket backtest.

The primary strategy buys NO on the market-implied top five contiguous buckets,
then uses a two-bit NegRisk conversion to turn two selected NO legs into YES on
the complement.  It merges the other three selected legs and holds the
unselected YES tail to settlement.  A direct-pair control and a NO-only control
are run on the same selected events.

Research only.  The strategy is frozen in backtest/PREREG.json before P&L.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import glob
import json
import math
import os
import random
import statistics
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import event_range_pair_pilot as pilot  # noqa: E402
import fill_model as fm  # noqa: E402

EPS = 1e-9


def parse_epoch(value: str) -> float:
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def load_catalog(path: str | Path, start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Load highest-temperature event ladders from causal universe snapshots."""
    events: dict[str, dict[str, Any]] = {}
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                snap = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows = snap.get('rows') if isinstance(snap, dict) else None
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                slug = str(row.get('event') or '')
                cond = str(row.get('conditionId') or '').lower()
                bucket = str(row.get('bucket') or '')
                end = str(row.get('end') or '')
                day = end[:10]
                if ('highest-temperature' not in slug or not cond or not bucket or
                        not day or day < start_date or day > end_date):
                    continue
                event = events.setdefault(slug, {'event': slug, 'end': end, 'markets': {}})
                event['markets'][cond] = bucket
    out = []
    for slug, event in sorted(events.items()):
        rows = list(event['markets'].items())

        def key(item: tuple[str, str]) -> tuple:
            value = pilot.bucket_value(item[1])
            return (value is None, value if value is not None else 0.0, item[1], item[0])

        rows.sort(key=key)
        try:
            end_ts = parse_epoch(event['end'])
        except (TypeError, ValueError, OverflowError):
            continue
        out.append({
            'event': slug,
            'city': pilot.city_from_event(slug),
            'end': event['end'],
            'end_ts': end_ts,
            'markets': [
                {'cond': cond, 'bucket': bucket, 'idx': idx,
                 'bucket_value': pilot.bucket_value(bucket)}
                for idx, (cond, bucket) in enumerate(rows)
            ],
        })
    return out


def choose_conversion_bits(selected: dict[str, Any]) -> list[int]:
    """Choose the two highest decision-time YES mids; ties use lower bucket index."""
    rows = sorted(
        selected['selected'],
        key=lambda row: (-float(row.get('decision_yes_mid') or 0.0), int(row['idx'])),
    )
    if len(rows) < 2:
        raise ValueError('conversion requires at least two selected buckets')
    return [int(rows[0]['idx']), int(rows[1]['idx'])]


def _winner(settled: dict[str, Any], cond: str) -> bool | None:
    row = settled.get(cond)
    if isinstance(row, bool):
        return row
    if isinstance(row, dict):
        yes = row.get('yes')
        no = row.get('no')
        if isinstance(yes, bool) and isinstance(no, bool) and yes != no:
            return yes
    return None


def account_completed_basket(
    selected: dict[str, Any],
    settled: dict[str, Any],
    *,
    no_cost: float,
    amount: float,
    conversion_bits: list[int],
    fee_per_share: float = 0.0,
    unselected_conditions: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Account for a full 5-leg NO basket completed by conversion + merge."""
    selected_conds = [row['cond'] for row in selected['selected']]
    bits = set(int(bit) for bit in conversion_bits)
    if len(bits) != 2:
        raise ValueError('exactly two conversion bits are required')
    if any(bit not in {int(row['idx']) for row in selected['selected']} for bit in bits):
        raise ValueError('conversion bits must be selected buckets')
    merge_conds = [row for row in selected['selected'] if int(row['idx']) not in bits]
    if len(merge_conds) != 3:
        raise ValueError('completed 5-bucket basket must merge three buckets')
    if unselected_conditions is None:
        unselected = []
    else:
        unselected = [str(cond).lower() for cond in unselected_conditions]
    conversion_cash = (len(bits) - 1) * amount
    merge_cash = len(merge_conds) * amount
    pair_floor = conversion_cash + merge_cash - no_cost
    tail_payout = 0.0
    unresolved_tail_shares = 0.0
    unresolved_tail_conditions = []
    for cond in unselected:
        winner = _winner(settled, cond)
        if winner is True:
            tail_payout += amount
        elif winner is None:
            unresolved_tail_shares += amount
            unresolved_tail_conditions.append(cond)
    buy_shares = 5.0 * amount
    fee_shares = buy_shares + amount + len(merge_conds) * amount
    fees = fee_per_share * fee_shares
    net_pnl = pair_floor + tail_payout - fees
    return {
        'completed': True,
        'amount': amount,
        'conversion_bits': sorted(bits),
        'merge_conditions': [row['cond'] for row in merge_conds],
        'unselected_conditions': unselected,
        'conversion_cash': conversion_cash,
        'merge_cash': merge_cash,
        'no_cost': no_cost,
        'pair_floor': pair_floor,
        'tail_payout': tail_payout,
        'fees': fees,
        'net_pnl': net_pnl,
        'unresolved_tail_shares': unresolved_tail_shares,
        'unresolved_tail_conditions': unresolved_tail_conditions,
        'all_unresolved_win_pnl': net_pnl + unresolved_tail_shares,
        'all_unresolved_loss_pnl': net_pnl,
        'buy_shares': buy_shares,
        'fee_shares': fee_shares,
        'selected_conditions': selected_conds,
    }


def account_incomplete_basket(
    selected: dict[str, Any],
    settled: dict[str, Any],
    no_positions: dict[str, dict[str, float]],
    *,
    fee_per_share: float = 0.0,
) -> dict[str, Any]:
    no_cost = sum(float(pos['cost']) for pos in no_positions.values())
    buy_shares = sum(float(pos['shares']) for pos in no_positions.values())
    payout = 0.0
    unresolved_shares = 0.0
    unresolved_conditions = []
    for row in selected['selected']:
        cond = row['cond']
        pos = no_positions.get(cond) or {'shares': 0.0}
        shares = float(pos.get('shares') or 0.0)
        if shares <= EPS:
            continue
        winner = _winner(settled, cond)
        if winner is False:
            payout += shares
        elif winner is None:
            unresolved_shares += shares
            unresolved_conditions.append(cond)
    fees = fee_per_share * buy_shares
    net_pnl = payout - no_cost - fees
    return {
        'completed': False,
        'no_cost': no_cost,
        'pair_floor': 0.0,
        'tail_payout': 0.0,
        'residual_payout': payout,
        'fees': fees,
        'net_pnl': net_pnl,
        'buy_shares': buy_shares,
        'fee_shares': buy_shares,
        'unresolved_tail_shares': unresolved_shares,
        'unresolved_tail_conditions': unresolved_conditions,
        'all_unresolved_win_pnl': net_pnl + unresolved_shares,
        'all_unresolved_loss_pnl': net_pnl,
        'selected_conditions': [row['cond'] for row in selected['selected']],
    }


def _print_fills_no(cond: str, print_row: dict[str, Any], book: dict[str, Any],
                    tick: float, print_leg: str) -> tuple[str, float] | None:
    """Return (leg, fill_price) if this print can fill our passive NO quote."""
    try:
        print_leg = str(print_leg or '')
        side = str(print_row.get('side') or '').upper()
        print_price = float(print_row.get('price'))
    except (TypeError, ValueError, OverflowError):
        return None
    if print_leg not in ('yes', 'no'):
        return None
    quote = pilot.quote_price(book, 'no', tick)
    if quote is None:
        return None
    if print_leg == 'no' and side == 'SELL' and print_price <= quote + EPS:
        return 'no', quote
    if print_leg == 'yes' and side == 'BUY' and print_price >= 1.0 - quote - EPS:
        return 'no', quote
    return None


def simulate_no_basket(
    event: dict[str, Any],
    selected: dict[str, Any],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prints: list[dict[str, Any]],
    settled: dict[str, Any],
    asset_map: dict[str, tuple[str, str]],
    *,
    size_shares: float,
    event_cap: float,
    fee_per_share: float,
    fill_fraction: float,
    entry_min_hours: float = 24.0,
    entry_max_hours: float = 48.0,
    max_book_age: float = 3600.0,
) -> dict[str, Any]:
    selected_conds = [row['cond'] for row in selected['selected']]
    by_cond = {row['cond']: row for row in selected['selected']}
    positions = {cond: {'shares': 0.0, 'cost': 0.0} for cond in selected_conds}
    fills = []
    open_cost = 0.0
    for print_row in sorted(prints, key=lambda row: (float(row.get('ts', 0)), str(row.get('asset') or ''))):
        try:
            ts = float(print_row['ts'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if ts < float(selected['decision_ts']) - EPS:
            continue
        hours = (float(event['end_ts']) - ts) / 3600.0
        if hours < entry_min_hours - EPS or hours > entry_max_hours + EPS:
            continue
        mapped = asset_map.get(str(print_row.get('asset') or ''))
        if not mapped:
            continue
        cond, print_leg = mapped
        cond = str(cond).lower()
        if cond not in positions:
            continue
        pos = positions[cond]
        remaining = size_shares - float(pos['shares'])
        if remaining <= EPS:
            continue
        book = pilot.last_book(series, times, cond, ts, max_book_age)
        if book is None:
            continue
        tick = pilot.tick_for_bucket(by_cond[cond]['bucket'])
        fill = _print_fills_no(cond, print_row, book, tick, print_leg)
        if not fill:
            continue
        _, fill_price = fill
        try:
            print_size = float(print_row['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        qty = min(print_size * fill_fraction, remaining)
        if qty <= EPS:
            continue
        added_cost = qty * fill_price
        if open_cost + added_cost > event_cap + EPS:
            continue
        pos['shares'] += qty
        pos['cost'] += added_cost
        open_cost += added_cost
        fills.append({
            'ts': ts, 'cond': cond, 'leg': 'no', 'price': fill_price,
            'size': qty, 'print_price': float(print_row['price']),
            'print_size': print_size, 'fee': qty * fee_per_share,
        })
    all_filled = all(float(pos['shares']) + EPS >= size_shares for pos in positions.values())
    if all_filled:
        amount = size_shares
        bits = choose_conversion_bits(selected)
        selected_ids = {row['cond'] for row in selected['selected']}
        unselected = [row['cond'] for row in event['markets'] if row['cond'] not in selected_ids]
        account = account_completed_basket(
            selected, settled, no_cost=sum(float(p['cost']) for p in positions.values()),
            amount=amount, conversion_bits=bits, fee_per_share=fee_per_share,
            unselected_conditions=unselected,
        )
    else:
        account = account_incomplete_basket(
            selected, settled, positions, fee_per_share=fee_per_share)
    account.update({
        'event': event['event'],
        'date': event['end'][:10],
        'decision_ts': selected['decision_ts'],
        'coverage': selected['coverage'],
        'range_start': selected['range_start'],
        'selected_buckets': [
            {'cond': row['cond'], 'bucket': row['bucket'],
             'yes_mid': row.get('decision_yes_mid')}
            for row in selected['selected']
        ],
        'fills': fills,
        'fill_count': len(fills),
        'open_cost': open_cost,
        'all_selected_filled': all_filled,
    })
    return account


def bootstrap_ci(values: Iterable[float], draws: int = 10000, seed: int = 42) -> tuple[float, float]:
    values = list(values)
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        means.append(sum(rng.choice(values) for _ in range(len(values))))
    means.sort()
    lo = means[int(0.025 * (len(means) - 1))]
    hi = means[int(0.975 * (len(means) - 1))]
    return (lo, hi)


def _date_key(date: str) -> str:
    return date


def aggregate(events: list[dict[str, Any]], draws: int = 10000, seed: int = 42) -> dict[str, Any]:
    traded = [e for e in events if e.get('fill_count', 0) > 0]
    completed = [e for e in events if e.get('completed')]
    nets = [float(e['net_pnl']) for e in traded]
    buy_shares = sum(float(e.get('buy_shares') or 0.0) for e in traded)
    total = sum(nets)
    ci = bootstrap_ci(nets, draws=draws, seed=seed)
    positives = sorted(nets, reverse=True)
    top5 = sum(positives[:5]) if positives else 0.0
    by_date = collections.defaultdict(lambda: {'events': 0, 'net_pnl': 0.0, 'completed': 0})
    for e in traded:
        d = by_date[e['date']]
        d['events'] += 1
        d['net_pnl'] += float(e['net_pnl'])
        d['completed'] += int(bool(e.get('completed')))
    direct = [e.get('direct_pair_control') for e in traded if e.get('direct_pair_control')]
    direct_net = sum(float(x.get('net_pnl') or 0.0) for x in direct)
    direct_shares = sum(float(x.get('buy_shares') or 0.0) for x in direct)
    return {
        'eligible_events': len(events),
        'traded_events': len(traded),
        'direct_pair_events': len(direct),
        'direct_pair_net_pnl': direct_net,
        'direct_pair_unit_edge_c': (direct_net / direct_shares * 100.0) if direct_shares else 0.0,
        'direct_pair_fills': sum(int(x.get('fills') or 0) for x in direct),
        'completed_baskets': len(completed),
        'fills': sum(int(e.get('fill_count') or 0) for e in traded),
        'buy_shares': buy_shares,
        'buy_cost': sum(float(e.get('no_cost') or 0.0) for e in traded),
        'net_pnl': total,
        'unit_edge_c': (total / buy_shares * 100.0) if buy_shares else 0.0,
        'event_ci95': list(ci),
        'all_unresolved_loss': sum(float(e.get('all_unresolved_loss_pnl') or 0.0) for e in traded),
        'all_unresolved_win': sum(float(e.get('all_unresolved_win_pnl') or 0.0) for e in traded),
        'top5_event_share': (top5 / total) if total > EPS else None,
        'dates': dict(sorted(by_date.items())),
        'positive_dates': sum(1 for d in by_date.values() if d['net_pnl'] > 0),
    }


def run_sample(
    events: list[dict[str, Any]],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prints: list[dict[str, Any]],
    settled: dict[str, Any],
    asset_map: dict[str, tuple[str, str]],
    *,
    fee_per_share: float,
    fill_fraction: float,
    range_size: int = 5,
    min_coverage: float = 0.70,
    max_book_age: float = 3600.0,
    event_cap: float = 25.0,
    size_shares: float = 5.0,
    include_direct_control: bool = False,
) -> dict[str, Any]:
    by_cond = collections.defaultdict(list)
    for row in prints:
        try:
            cond = str(row.get('cond') or '').lower()
        except Exception:
            continue
        if cond:
            by_cond[cond].append(row)
    results = []
    for event in events:
        decision_ts = float(event['end_ts']) - 30.0 * 3600.0
        selected = pilot.select_range(
            event, series, times, decision_ts, range_size, min_coverage, max_book_age)
        if selected is None:
            continue
        selected_conds = [row['cond'] for row in selected['selected']]
        if any(_winner(settled, cond) is None for cond in selected_conds):
            continue
        event_prints = []
        for cond in selected_conds:
            event_prints.extend(by_cond.get(cond, []))
        event_prints.sort(key=lambda row: (float(row.get('ts', 0)), str(row.get('asset') or '')))
        result = simulate_no_basket(
            event, selected, series, times, event_prints, settled, asset_map,
            size_shares=size_shares, event_cap=event_cap,
            fee_per_share=fee_per_share, fill_fraction=fill_fraction,
            entry_min_hours=24.0, entry_max_hours=48.0, max_book_age=max_book_age,
        )
        if include_direct_control:
            control = pilot.simulate_event(
                event, selected, series, times, event_prints, settled, asset_map,
                size_shares=size_shares, pair_cap=1.0, min_pair_edge=0.0,
                event_cap=event_cap, max_book_age=max_book_age,
                fee_per_share=fee_per_share, fill_fraction=fill_fraction,
                entry_min_hours_before_end=24.0, entry_max_hours_before_end=48.0,
            )
            result['direct_pair_control'] = {
                'net_pnl': control['net_pnl'],
                'fills': control['fills'],
                'buy_shares': control['buy_shares'],
                'buy_cost': control['buy_cost'],
                'merge_lock': control['merge_lock'],
                'residual_pnl': control['residual_pnl'],
            }
        results.append(result)
    return {'events': results, 'aggregate': aggregate(results)}


def _load_books(conditions: Iterable[str]) -> tuple[dict[str, list[tuple[float, dict | None]]], dict[str, list[float]]]:
    return pilot.load_book_series(conditions)


def _load_prints(conditions: Iterable[str]) -> list[dict[str, Any]]:
    # The sample is small enough to use the existing frozen print loader.
    return pilot.load_prints_for_conditions(conditions, 0.0, 2 ** 40)


def load_inputs(catalog_path: str, start_date: str, end_date: str,
                settled_path: str = 'data/settled_cache.json') -> dict[str, Any]:
    events = load_catalog(catalog_path, start_date, end_date)
    conditions = [row['cond'] for event in events for row in event['markets']]
    series, times = _load_books(conditions)
    prints = _load_prints(conditions)
    settled = json.load(open(settled_path, encoding='utf-8'))
    asset_map = fm.asset_map()
    return {
        'events': events, 'series': series, 'times': times, 'prints': prints,
        'settled': settled, 'asset_map': asset_map,
    }


def render_markdown(result: dict[str, Any], prereg: dict[str, Any]) -> str:
    agg = result['aggregate']
    lines = [
        '# Conversion-Aware Selected-Range NO Basket Backtest',
        '',
        f"- **Prereg SHA-256:** `{result.get('prereg_sha256', '')}`",
        f"- **Sample:** {prereg['sample']['catalog_dates'][0]} to {prereg['sample']['catalog_dates'][-1]}",
        '- **Status:** research only; production remains **NO-GO**.',
        '',
        '## Aggregate',
        '',
        '| metric | value |',
        '|---|---:|',
    ]
    for key in ('eligible_events', 'traded_events', 'completed_baskets', 'fills', 'buy_shares',
                'buy_cost', 'net_pnl', 'unit_edge_c', 'event_ci95',
                'all_unresolved_loss', 'all_unresolved_win', 'top5_event_share',
                'positive_dates'):
        lines.append(f'| {key} | {agg.get(key)} |')
    lines += ['', '## Dates', '', '| date | events | completed | net P&L |', '|---|---:|---:|---:|']
    for date, row in agg.get('dates', {}).items():
        lines.append(f"| {date} | {row['events']} | {row['completed']} | {row['net_pnl']:+.2f} |")
    lines += ['', '## Event results', '', '| event | date | completed | fills | net P&L | unresolved tail |', '|---|---|---|---:|---:|---:|']
    for event in result.get('events', []):
        lines.append(
            f"| {event['event']} | {event['date']} | {event.get('completed')} | "
            f"{event.get('fill_count', 0)} | {event.get('net_pnl', 0):+.2f} | "
            f"{event.get('unresolved_tail_shares', 0):.2f} |"
        )
    return '\n'.join(lines) + '\n'


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--prereg', required=True)
    ap.add_argument('--output', required=True)
    ap.add_argument('--markdown', required=True)
    ap.add_argument('--catalog', default='data/tape/universe_hist.jsonl')
    ap.add_argument('--start-date', default='2026-10-22')
    ap.add_argument('--end-date', default='2026-10-25')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--fee-per-share', type=float, default=0.0)
    ap.add_argument('--fill-fraction', type=float, default=1.0)
    ap.add_argument('--direct-control', action='store_true')
    args = ap.parse_args()
    prereg = json.loads(Path(args.prereg).read_text(encoding='utf-8'))
    import hashlib
    prereg_sha = hashlib.sha256(Path(args.prereg).read_bytes()).hexdigest()
    inputs = load_inputs(args.catalog, args.start_date, args.end_date, args.settled)
    result = run_sample(
        inputs['events'], inputs['series'], inputs['times'], inputs['prints'],
        inputs['settled'], inputs['asset_map'],
        fee_per_share=args.fee_per_share, fill_fraction=args.fill_fraction,
        include_direct_control=args.direct_control,
    )
    result['prereg_sha256'] = prereg_sha
    result['prereg'] = prereg
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    Path(args.markdown).write_text(render_markdown(result, prereg), encoding='utf-8')
    print(json.dumps(result['aggregate'], ensure_ascii=False, indent=2))
    print('wrote', args.output, args.markdown)


if __name__ == '__main__':
    main()
