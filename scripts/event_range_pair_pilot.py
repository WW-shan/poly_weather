#!/usr/bin/env python3
"""Preregistered event-range pair-assembly pilot.

This is a research-only, partial-coverage pilot.  It selects a contiguous
5-bucket window at a fixed decision time using only YES mid prices, then
simulates a state-dependent two-sided maker with a pair-cost cap.

It deliberately does NOT model conversion.  Conversion decode coverage is the
main blocker for a target-faithful replay; see
data/research/target_logic_2026-11-01/backtest/INFRASTRUCTURE_REVIEW.md.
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
import re
import statistics
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import book_tape  # noqa: E402
import fill_model as fm  # noqa: E402


EPS = 1e-9
EVENT_CITY_RE = re.compile(r'(?:highest|lowest)-temperature-in-(.+?)-on-')
DEFAULT_PREREG = ROOT / 'data/research/target_logic_2026-11-01/backtest/PREREG.json'


def parse_epoch(value: str) -> float:
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def city_from_event(event: str) -> str:
    match = EVENT_CITY_RE.search(event or '')
    return match.group(1) if match else '?'


def bucket_value(label: str) -> float | None:
    text = str(label or '').replace('°F', '').replace('°C', '')
    numbers = re.findall(r'-?\d+(?:\.\d+)?', text)
    if not numbers:
        return None
    values = [float(value) for value in numbers]
    return sum(values) / len(values)


def tick_for_bucket(label: str) -> float:
    return 0.01 if '°F' in str(label or '') else 0.001


def load_event_catalogs(pattern: str = 'data/target_events/*.json') -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for path in sorted(glob.glob(str(ROOT / pattern))):
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
        slug = str(doc.get('slug') or '')
        if 'highest-temperature' not in slug:
            continue
        end = str(doc.get('endDate') or '')
        markets = doc.get('markets')
        if not end or not isinstance(markets, list) or len(markets) < 5:
            continue
        try:
            end_ts = parse_epoch(end)
        except (TypeError, ValueError, OverflowError):
            continue
        parsed = []
        for index, market in enumerate(markets):
            cond = str(market.get('conditionId') or '').lower()
            if not cond:
                continue
            label = str(market.get('title') or market.get('bucket') or '')
            value = bucket_value(label)
            parsed.append({
                'cond': cond,
                'bucket': label,
                'idx': market.get('idx', index),
                'bucket_value': value,
            })
        if len(parsed) < 5:
            continue
        if all(isinstance(row['idx'], int) for row in parsed):
            parsed.sort(key=lambda row: row['idx'])
        elif all(row['bucket_value'] is not None for row in parsed):
            parsed.sort(key=lambda row: row['bucket_value'])
        else:
            continue
        events.append({
            'event': slug,
            'city': city_from_event(slug),
            'end': end,
            'end_ts': end_ts,
            'markets': parsed,
            'path': path,
        })
    return events


def load_book_series(
    conditions: Iterable[str],
    books_path: str = 'data/tape/books.jsonl',
    empty_path: str = 'data/tape/books_empty.jsonl',
) -> tuple[dict[str, list[tuple[float, dict | None]]], dict[str, list[float]]]:
    wanted = {str(cond).lower() for cond in conditions}
    series: dict[str, list[tuple[float, dict | None]]] = collections.defaultdict(list)
    for _source, _lineno, book in book_tape.iter_rows(
        str(ROOT / books_path), empty_path=str(ROOT / empty_path), strict=True
    ):
        cond = str(book.get('cond') or '').lower()
        if cond not in wanted:
            continue
        ts = float(book.get('ts', 0.0))
        series[cond].append((ts, None if book.get('empty') is True else book))
    times: dict[str, list[float]] = {}
    for cond, rows in series.items():
        rows.sort(key=lambda item: item[0])
        times[cond] = [row[0] for row in rows]
    return dict(series), times


def last_book(
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    cond: str,
    ts: float,
    max_age: float,
) -> dict | None:
    cond = cond.lower()
    rows = series.get(cond)
    stamps = times.get(cond)
    if not rows or not stamps:
        return None
    index = bisect.bisect_right(stamps, ts) - 1
    if index < 0:
        return None
    book_ts, book = rows[index]
    if book is None or ts - book_ts > max_age + EPS:
        return None
    return book


def yes_mid(book: dict) -> float | None:
    try:
        bid = float(book['yes_bid'])
        ask = float(book['yes_ask'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(bid) and math.isfinite(ask) and 0.0 <= bid < ask <= 1.0):
        return None
    return (bid + ask) / 2.0


def select_range(
    event: dict[str, Any],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    decision_ts: float,
    range_size: int,
    min_coverage: float,
    max_age: float,
) -> dict[str, Any] | None:
    markets = event['markets']
    books = {
        market['cond']: last_book(series, times, market['cond'], decision_ts, max_age)
        for market in markets
    }
    valid = [market for market in markets if books[market['cond']] is not None]
    coverage = len(valid) / len(markets) if markets else 0.0
    if coverage + EPS < min_coverage:
        return None
    windows = []
    for start in range(0, len(markets) - range_size + 1):
        window = markets[start:start + range_size]
        mids = [yes_mid(books[row['cond']]) for row in window]
        if any(mid is None for mid in mids):
            continue
        windows.append((sum(mids), start, window, mids))
    if not windows:
        return None
    score, start, window, mids = max(windows, key=lambda item: (item[0], -item[1]))
    return {
        'event': event['event'],
        'city': event['city'],
        'end': event['end'],
        'end_ts': event['end_ts'],
        'decision_ts': decision_ts,
        'coverage': coverage,
        'valid_buckets': len(valid),
        'total_buckets': len(markets),
        'range_start': start,
        'range_size': range_size,
        'range_score': score,
        'selected': [
            dict(market, decision_book=books[market['cond']], decision_yes_mid=mid)
            for market, mid in zip(window, mids)
        ],
    }


def load_prints_for_conditions(
    conditions: Iterable[str],
    since: float,
    until: float,
) -> list[dict[str, Any]]:
    wanted = {str(cond).lower() for cond in conditions}
    prints = fm.load_prints(
        str(ROOT / 'data/tape/gt.jsonl'),
        str(ROOT / 'data/tape/trades.jsonl'),
        strict=False,
    )
    out = []
    for row in prints:
        cond = str(row.get('cond') or '').lower()
        if cond not in wanted:
            continue
        try:
            ts = float(row['ts'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if since - EPS <= ts <= until + EPS:
            out.append(row)
    out.sort(key=lambda row: (float(row['ts']), str(row.get('asset') or '')))
    return out


def quote_price(book: dict, leg: str, tick: float) -> float | None:
    try:
        bid = float(book[f'{leg}_bid'])
        ask = float(book[f'{leg}_ask'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(bid) and math.isfinite(ask) and 0.0 < bid < ask <= 1.0):
        return None
    quote = min(bid + tick, ask - tick)
    if quote < bid:
        quote = bid
    return round(quote, 4)


def _empty_position() -> dict[str, Any]:
    return {
        'yes': 0.0,
        'no': 0.0,
        'yes_cost': 0.0,
        'no_cost': 0.0,
        'ever_yes': False,
        'ever_no': False,
        'first_side': None,
        'first_ts': None,
        'cycles': 0,
    }


def _open_cost(position: dict[str, Any]) -> float:
    return float(position['yes_cost']) + float(position['no_cost'])


def _settled_winner(settled: dict[str, Any], cond: str) -> bool | None:
    row = settled.get(cond)
    if isinstance(row, bool):
        return row
    if isinstance(row, dict):
        yes = row.get('yes')
        no = row.get('no')
        if isinstance(yes, bool) and isinstance(no, bool) and yes != no:
            return yes
    return None


def simulate_event(
    event: dict[str, Any],
    selected: dict[str, Any],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prints: list[dict[str, Any]],
    settled: dict[str, Any],
    asset_map: dict[str, tuple[str, str]],
    *,
    size_shares: float,
    pair_cap: float,
    min_pair_edge: float,
    event_cap: float,
    max_book_age: float,
    fee_per_share: float = 0.0,
    fill_fraction: float = 1.0,
    entry_min_hours_before_end: float | None = None,
    entry_max_hours_before_end: float | None = None,
    allowed_first_sides: dict[str, str] | None = None,
    cycle_reset: bool = False,
    max_cycles: int | None = None,
) -> dict[str, Any]:
    fee_per_share = float(fee_per_share)
    fill_fraction = float(fill_fraction)
    entry_min = (None if entry_min_hours_before_end is None
                 else float(entry_min_hours_before_end))
    entry_max = (None if entry_max_hours_before_end is None
                 else float(entry_max_hours_before_end))
    if not math.isfinite(fee_per_share) or fee_per_share < 0:
        raise ValueError('fee_per_share must be finite and >= 0')
    if not math.isfinite(fill_fraction) or not 0.0 <= fill_fraction <= 1.0:
        raise ValueError('fill_fraction must be finite and in [0, 1]')
    if entry_min is not None and (not math.isfinite(entry_min) or entry_min < 0):
        raise ValueError('entry_min_hours_before_end must be finite and >= 0')
    if entry_max is not None and (not math.isfinite(entry_max) or entry_max < 0):
        raise ValueError('entry_max_hours_before_end must be finite and >= 0')
    if entry_min is not None and entry_max is not None and entry_min > entry_max:
        raise ValueError('entry_min_hours_before_end must be <= entry_max_hours_before_end')
    if max_cycles is not None and (not isinstance(max_cycles, int) or max_cycles <= 0):
        raise ValueError('max_cycles must be a positive integer or None')
    if allowed_first_sides is not None:
        allowed_first_sides = {
            str(cond).lower(): str(side).lower()
            for cond, side in allowed_first_sides.items()
        }
        if any(side not in ('yes', 'no') for side in allowed_first_sides.values()):
            raise ValueError('allowed_first_sides values must be yes or no')
    selected_conds = {row['cond'] for row in selected['selected']}
    bucket_by_cond = {row['cond']: row for row in selected['selected']}
    positions = {cond: _empty_position() for cond in selected_conds}
    fills: list[dict[str, Any]] = []
    merges: list[dict[str, Any]] = []
    gross_buy_cost = 0.0
    gross_buy_shares = 0.0
    fees = 0.0
    open_cost = 0.0
    peak_open_cost = 0.0
    rejected_pair_cost = 0
    rejected_cap = 0
    for print_row in prints:
        try:
            ts = float(print_row['ts'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if ts < selected['decision_ts'] - EPS or ts > event['end_ts'] + EPS:
            continue
        hours_to_end = (float(event['end_ts']) - ts) / 3600.0
        if entry_min is not None and hours_to_end < entry_min - EPS:
            continue
        if entry_max is not None and hours_to_end > entry_max + EPS:
            continue
        key = asset_map.get(str(print_row.get('asset') or ''))
        if not key:
            continue
        cond, print_leg = key
        cond = str(cond).lower()
        if cond not in selected_conds:
            continue
        book = last_book(series, times, cond, ts, max_book_age)
        if book is None:
            continue
        tick = tick_for_bucket(bucket_by_cond[cond]['bucket'])
        if str(print_row.get('side') or '').upper() == 'SELL':
            fill_leg = print_leg
            fill_price = quote_price(book, fill_leg, tick)
            if fill_price is None or float(print_row['price']) > fill_price + EPS:
                continue
        else:
            fill_leg = 'no' if print_leg == 'yes' else 'yes'
            fill_price = quote_price(book, fill_leg, tick)
            if fill_price is None or float(print_row['price']) < 1.0 - fill_price - EPS:
                continue
        pos = positions[cond]
        if cycle_reset and max_cycles is not None and int(pos['cycles']) >= max_cycles:
            continue
        if (allowed_first_sides is not None and pos['first_side'] is None
                and allowed_first_sides.get(cond) not in (None, fill_leg)):
            continue
        side_qty = float(pos[fill_leg])
        if side_qty >= size_shares - EPS:
            continue
        try:
            print_size = float(print_row['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if print_size <= EPS:
            continue
        fill_qty = min(print_size * fill_fraction, size_shares - side_qty)
        if fill_qty <= EPS:
            continue
        opp_leg = 'no' if fill_leg == 'yes' else 'yes'
        opp_qty = float(pos[opp_leg])
        if opp_qty > EPS:
            opp_avg = float(pos[f'{opp_leg}_cost']) / opp_qty
            if opp_avg + fill_price + fee_per_share > pair_cap - min_pair_edge + EPS:
                rejected_pair_cost += 1
                continue
            fill_qty = min(fill_qty, opp_qty - side_qty)
            if fill_qty <= EPS:
                continue
        added_notional = fill_qty * fill_price
        added_fee = fill_qty * fee_per_share
        added_cost = added_notional + added_fee
        if open_cost + added_cost > event_cap + EPS:
            rejected_cap += 1
            continue
        pos[fill_leg] += fill_qty
        pos[f'{fill_leg}_cost'] += added_cost
        pos[f'ever_{fill_leg}'] = True
        if pos['first_side'] is None:
            pos['first_side'] = fill_leg
            pos['first_ts'] = ts
        open_cost += added_cost
        gross_buy_cost += added_notional
        gross_buy_shares += fill_qty
        fees += added_fee
        peak_open_cost = max(peak_open_cost, open_cost)
        fills.append({
            'ts': ts, 'cond': cond, 'leg': fill_leg,
            'price': fill_price, 'size': fill_qty,
            'fee': added_fee,
            'print_price': float(print_row['price']),
            'print_size': print_size,
            'effective_print_size': print_size * fill_fraction,
        })
        if opp_qty > EPS:
            merged = min(float(pos['yes']), float(pos['no']))
            if merged <= EPS:
                continue
            yes_avg = float(pos['yes_cost']) / float(pos['yes'])
            no_avg = float(pos['no_cost']) / float(pos['no'])
            merged_cost = merged * (yes_avg + no_avg)
            lock = merged - merged_cost
            pos['yes'] -= merged
            pos['no'] -= merged
            pos['yes_cost'] -= merged * yes_avg
            pos['no_cost'] -= merged * no_avg
            open_cost -= merged_cost
            merges.append({
                'ts': ts, 'cond': cond, 'merged': merged,
                'yes_avg': yes_avg, 'no_avg': no_avg,
                'pair_cost': yes_avg + no_avg, 'lock': lock,
            })
            if cycle_reset and float(pos['yes']) <= EPS and float(pos['no']) <= EPS:
                pos['cycles'] = int(pos['cycles']) + 1
                pos['first_side'] = None
                pos['first_ts'] = None
    residual_pnl = 0.0
    residual_cost = 0.0
    residual_shares = 0.0
    unresolved_cost = 0.0
    unresolved_shares = 0.0
    unresolved_yes_shares = 0.0
    unresolved_no_shares = 0.0
    condition_results = []
    for cond, pos in positions.items():
        qy, qn = float(pos['yes']), float(pos['no'])
        if qy <= EPS and qn <= EPS:
            continue
        cost = _open_cost(pos)
        winner = _settled_winner(settled, cond)
        if winner is None:
            unresolved_cost += cost
            unresolved_shares += qy + qn
            unresolved_yes_shares += qy
            unresolved_no_shares += qn
            condition_results.append({
                'cond': cond,
                'bucket': bucket_by_cond[cond]['bucket'],
                'decision_yes_mid': bucket_by_cond[cond].get('decision_yes_mid'),
                'first_side': pos['first_side'],
                'first_ts': pos['first_ts'],
                'cycles': int(pos['cycles']),
                'yes_shares': qy,
                'no_shares': qn,
                'yes_cost': float(pos['yes_cost']),
                'no_cost': float(pos['no_cost']),
                'cost': cost,
                'winner': None,
                'unresolved': True,
                'unresolved_yes_shares': qy,
                'unresolved_no_shares': qn,
                'payout': 0.0,
                'pnl': 0.0,
            })
            continue
        payout = qy if winner else qn
        residual_pnl += payout - cost
        residual_cost += cost
        residual_shares += qy + qn
        condition_results.append({
            'cond': cond,
            'bucket': bucket_by_cond[cond]['bucket'],
            'decision_yes_mid': bucket_by_cond[cond].get('decision_yes_mid'),
            'first_side': pos['first_side'],
            'first_ts': pos['first_ts'],
            'cycles': int(pos['cycles']),
            'yes_shares': qy,
            'no_shares': qn,
            'yes_cost': float(pos['yes_cost']),
            'no_cost': float(pos['no_cost']),
            'cost': cost,
            'winner': winner,
            'unresolved': False,
            'unresolved_yes_shares': 0.0,
            'unresolved_no_shares': 0.0,
            'payout': payout,
            'pnl': payout - cost,
        })
    pair_lock = sum(row['lock'] for row in merges)
    winner_in_range = None
    for cond in selected_conds:
        if _settled_winner(settled, cond) is True:
            winner_in_range = True
            break
    else:
        if all(_settled_winner(settled, cond) is not None for cond in selected_conds):
            winner_in_range = False
    traded = [pos for pos in positions.values() if pos['ever_yes'] or pos['ever_no']]
    completed = [pos for pos in traded if pos['ever_yes'] and pos['ever_no']]
    pair_costs = [row['pair_cost'] for row in merges]
    return {
        'event': event['event'],
        'city': event['city'],
        'end': event['end'],
        'decision_ts': selected['decision_ts'],
        'coverage': selected['coverage'],
        'range_start': selected['range_start'],
        'range_score': selected['range_score'],
        'selected_conditions': len(selected_conds),
        'selected_buckets': [
            {'cond': row['cond'], 'bucket': row['bucket'], 'yes_mid': row.get('decision_yes_mid')}
            for row in selected['selected']
        ],
        'winner_in_range': winner_in_range,
        'rejected_pair_cost': rejected_pair_cost,
        'rejected_cap': rejected_cap,
        'traded_conditions': len(traded),
        'completed_conditions': len(completed),
        'completion': (len(completed) / len(traded)) if traded else 0.0,
        'fills': len(fills),
        'buy_shares': gross_buy_shares,
        'buy_cost': gross_buy_cost,
        'fees': fees,
        'merge_shares': sum(row['merged'] for row in merges),
        'merge_lock': pair_lock,
        'residual_shares': residual_shares,
        'residual_cost': residual_cost,
        'residual_pnl': residual_pnl,
        'unresolved_cost': unresolved_cost,
        'unresolved_shares': unresolved_shares,
        'unresolved_yes_shares': unresolved_yes_shares,
        'unresolved_no_shares': unresolved_no_shares,
        'completed_cycles': sum(int(pos['cycles']) for pos in positions.values()),
        'condition_results': condition_results,
        'net_pnl': pair_lock + residual_pnl,
        'peak_open_cost': peak_open_cost,
        'pair_cost_median': statistics.median(pair_costs) if pair_costs else None,
        'pair_cost_le1': (
            sum(value <= 1.0 + EPS for value in pair_costs) / len(pair_costs)
            if pair_costs else 0.0
        ),
        'fills_detail': fills,
        'merges': merges,
    }


def bootstrap_ci(values: list[float], seed: int = 42, draws: int = 10000) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    sums = []
    n = len(values)
    for _ in range(draws):
        sums.append(sum(values[rng.randrange(n)] for _ in range(n)))
    sums.sort()
    return (sums[int(0.025 * draws)], sums[int(0.975 * draws) - 1])


def aggregate(event_results: list[dict[str, Any]]) -> dict[str, Any]:
    with_fills = [row for row in event_results if row['fills'] > 0]
    total_net = sum(row['net_pnl'] for row in with_fills)
    total_buy = sum(row['buy_cost'] for row in with_fills)
    total_shares = sum(row['buy_shares'] for row in with_fills)
    total_merge = sum(row['merge_shares'] for row in with_fills)
    total_completed = sum(row['completed_conditions'] for row in with_fills)
    total_traded = sum(row['traded_conditions'] for row in with_fills)
    pair_costs = [
        merge['pair_cost'] for row in with_fills for merge in row['merges']
    ]
    sorted_totals = sorted((row['net_pnl'] for row in with_fills), reverse=True)
    top5 = sum(sorted_totals[:5])
    ci_low, ci_high = bootstrap_ci([row['net_pnl'] for row in with_fills])
    changes: dict[float, float] = collections.defaultdict(float)
    for row in with_fills:
        for fill in row['fills_detail']:
            changes[float(fill['ts'])] += (
                float(fill['price']) * float(fill['size'])
                + float(fill.get('fee') or 0.0)
            )
        for merge in row['merges']:
            changes[float(merge['ts'])] -= float(merge['merged']) - float(merge['lock'])
        if row['residual_cost']:
            changes[parse_epoch(row['end'])] -= float(row['residual_cost'])
    running_open = 0.0
    peak_aggregate_open = 0.0
    for ts in sorted(changes):
        running_open += changes[ts]
        peak_aggregate_open = max(peak_aggregate_open, running_open)
    return {
        'eligible_events': len(event_results),
        'events_with_fills': len(with_fills),
        'events_without_fills': len(event_results) - len(with_fills),
        'fills': sum(row['fills'] for row in with_fills),
        'buy_shares': total_shares,
        'buy_cost': total_buy,
        'fees': sum(float(row.get('fees') or 0.0) for row in with_fills),
        'merge_shares': total_merge,
        'merge_buy': (total_merge / total_shares) if total_shares else 0.0,
        'pair_completion': (total_completed / total_traded) if total_traded else 0.0,
        'pair_cost_median': statistics.median(pair_costs) if pair_costs else None,
        'pair_cost_le1': (
            sum(value <= 1.0 + EPS for value in pair_costs) / len(pair_costs)
            if pair_costs else 0.0
        ),
        'merge_lock': sum(row['merge_lock'] for row in with_fills),
        'residual_pnl': sum(row['residual_pnl'] for row in with_fills),
        'residual_cost': sum(row['residual_cost'] for row in with_fills),
        'unresolved_cost': sum(row['unresolved_cost'] for row in with_fills),
        'net_pnl': total_net,
        'unit_edge_c': (100.0 * total_net / total_shares) if total_shares else 0.0,
        'net_pnl_event_ci95': [ci_low, ci_high],
        'top5_event_share': (top5 / total_net) if total_net else None,
        'max_event_open_cost': max((row['peak_open_cost'] for row in with_fills), default=0.0),
        'peak_aggregate_open_cost': peak_aggregate_open,
        'mean_coverage': statistics.mean((row['coverage'] for row in event_results)) if event_results else 0.0,
        'winner_in_range': (
            sum(row['winner_in_range'] is True for row in with_fills)
            / sum(row['winner_in_range'] is not None for row in with_fills)
            if sum(row['winner_in_range'] is not None for row in with_fills) else None
        ),
        'rejected_pair_cost': sum(row['rejected_pair_cost'] for row in with_fills),
        'rejected_cap': sum(row['rejected_cap'] for row in with_fills),
    }


def render_markdown(result: dict[str, Any]) -> str:
    agg = result['aggregate']
    lines = [
        '# Event-Range Pair-Assembly Pilot',
        '',
        '> Research-only, partial-coverage pilot. Conversion is not modeled.',
        '',
        '## Preregistration',
        '',
        f"- prereg sha256: `{result['prereg_sha256']}`",
        f"- decision: {result['decision_hours_before_end']}h before resolution",
        f"- range: contiguous {result['range_size']} buckets by market-implied YES mid",
        f"- minimum book coverage: {result['min_coverage']:.0%}",
        '',
        '## Aggregate',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| eligible events | {agg['eligible_events']:,} |",
        f"| events with fills | {agg['events_with_fills']:,} |",
        f"| fills | {agg['fills']:,} |",
        f"| buy cost | ${agg['buy_cost']:,.2f} |",
        f"| pair completion | {agg['pair_completion']:.1%} |",
        f"| merge / buy shares | {agg['merge_buy']:.1%} |",
        f"| pair cost median | {agg['pair_cost_median'] if agg['pair_cost_median'] is not None else '—'} |",
        f"| pair cost <=1 | {agg['pair_cost_le1']:.1%} |",
        f"| merge lock | ${agg['merge_lock']:,.2f} |",
        f"| residual P&L | ${agg['residual_pnl']:,.2f} |",
        f"| unresolved cost | ${agg['unresolved_cost']:,.2f} |",
        f"| net P&L | **${agg['net_pnl']:,.2f}** |",
        f"| unit edge | **{agg['unit_edge_c']:+.3f}c/share** |",
        f"| event-bootstrap 95% CI | [${agg['net_pnl_event_ci95'][0]:,.2f}, ${agg['net_pnl_event_ci95'][1]:,.2f}] |",
        f"| top-5 event share | {agg['top5_event_share']:.1%} |" if agg['top5_event_share'] is not None and agg['net_pnl'] > 0 else "| top-5 event share | n/a (net <=0) |",
        f"| max event open cost | ${agg['max_event_open_cost']:,.2f} |",
        f"| peak aggregate open cost | ${agg['peak_aggregate_open_cost']:,.2f} |",
        f"| winner in selected range | {agg['winner_in_range'] if agg['winner_in_range'] is not None else '—'} |",
        f"| rejected by pair cap | {agg['rejected_pair_cost']:,} |",
        f"| rejected by event cap | {agg['rejected_cap']:,} |",
        '',
        '## Event results',
        '',
        '| event | coverage | fills | buy | merge | residual | net |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for row in sorted(result['events'], key=lambda item: item['net_pnl'], reverse=True):
        lines.append(
            f"| {row['event']} | {row['coverage']:.0%} | {row['fills']} | "
            f"${row['buy_cost']:.2f} | ${row['merge_lock']:.2f} | "
            f"${row['residual_pnl']:.2f} | ${row['net_pnl']:.2f} |"
        )
    lines += [
        '',
        '## Limitations',
        '',
        '- Conversion is not modeled; this is a direct-BUY approximation.',
        '- Book coverage is partial; only events with enough ladder books are eligible.',
        '- Fill simulation is print-through, not queue-accurate.',
        '- No account-confirmed fills, fees, or queue position.',
        '- A positive result is only a pilot signal, not a production gate.',
        '',
    ]
    return '\n'.join(lines)


def prereg_simulation_kwargs(prereg: dict[str, Any]) -> dict[str, Any]:
    """Build simulator arguments directly from the frozen preregistration."""
    quote_rule = prereg['quote_rule']
    caps = prereg['caps']
    entry = quote_rule['entry_window_hours']
    return {
        'size_shares': float(quote_rule['size_shares']),
        'pair_cap': float(quote_rule['pair_cap']),
        'min_pair_edge': float(quote_rule['min_pair_edge']),
        'event_cap': float(caps['event_exposure_usd']),
        'max_book_age': float(prereg['decision_rule']['max_book_age_seconds']),
        'entry_min_hours_before_end': float(entry[0]),
        'entry_max_hours_before_end': float(entry[1]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prereg', default=str(DEFAULT_PREREG))
    parser.add_argument('--output', default=str(ROOT / 'data/research/target_logic_2026-11-01/backtest/result.json'))
    parser.add_argument('--markdown', default=str(ROOT / 'data/research/target_logic_2026-11-01/backtest/RESULTS.md'))
    parser.add_argument('--max-events', type=int, default=None)
    args = parser.parse_args()

    prereg_path = Path(args.prereg)
    prereg = json.loads(prereg_path.read_text(encoding='utf-8'))
    import hashlib
    prereg_sha = hashlib.sha256(prereg_path.read_bytes()).hexdigest()
    decision_hours = float(prereg['decision_rule']['decision_hours_before_end'])
    range_size = int(prereg['decision_rule']['range_size'])
    min_coverage = float(prereg['decision_rule']['min_book_coverage'])
    max_book_age = float(prereg['decision_rule']['max_book_age_seconds'])
    quote_rule = prereg['quote_rule']
    caps = prereg['caps']

    events = load_event_catalogs()
    conditions = {market['cond'] for event in events for market in event['markets']}
    print(f'events={len(events):,} conditions={len(conditions):,}', flush=True)
    series, times = load_book_series(conditions)
    print(f'book_series_conditions={len(series):,}', flush=True)

    selected_events = []
    for event in events:
        decision_ts = event['end_ts'] - decision_hours * 3600.0
        selected = select_range(
            event, series, times, decision_ts, range_size, min_coverage, max_book_age
        )
        if selected is not None:
            selected_events.append((event, selected))
    selected_events.sort(key=lambda item: item[0]['end_ts'])
    if args.max_events:
        selected_events = selected_events[:args.max_events]
    print(f'eligible_events={len(selected_events):,}', flush=True)
    if not selected_events:
        raise SystemExit('no eligible events')

    all_conditions = {
        row['cond'] for _event, selected in selected_events for row in selected['selected']
    }
    since = min(event['end_ts'] - 72 * 3600 for event, _ in selected_events)
    until = max(event['end_ts'] for event, _ in selected_events)
    prints = load_prints_for_conditions(all_conditions, since, until)
    print(f'prints={len(prints):,}', flush=True)
    settled = json.loads((ROOT / 'data/settled_cache.json').read_text(encoding='utf-8'))
    asset_map = fm.asset_map()
    results = []
    sim_kwargs = prereg_simulation_kwargs(prereg)
    for event, selected in selected_events:
        result = simulate_event(
            event,
            selected,
            series,
            times,
            prints,
            settled,
            asset_map,
            **sim_kwargs,
        )
        results.append(result)
        print(f"{event['event']}: fills={result['fills']} net=${result['net_pnl']:.2f}", flush=True)
    aggregate_result = aggregate(results)
    payload = {
        'kind': 'event_range_pair_assembly_pilot_v1',
        'research_only': True,
        'production_decision': 'NO-GO',
        'prereg_sha256': prereg_sha,
        'decision_hours_before_end': decision_hours,
        'range_size': range_size,
        'min_coverage': min_coverage,
        'aggregate': aggregate_result,
        'events': results,
    }
    Path(args.output).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    Path(args.markdown).write_text(render_markdown(payload) + '\n', encoding='utf-8')
    print(json.dumps(aggregate_result, indent=2))


if __name__ == '__main__':
    main()
