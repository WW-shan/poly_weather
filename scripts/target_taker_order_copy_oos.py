#!/usr/bin/env python3
"""Causal copy audit for the target's fresh cheap taker-order branch.

The target's corrected on-chain orders distinguish maker and taker roles.  This
audit starts from an observed target taker order, waits 30 seconds, and buys the
same leg at the visible ask.  The primary branch is deliberately simple:

* target taker order;
* no prior target maker order in the same condition within one hour;
* target taker VWAP below 0.30;
* first causal book at/after execution, max wait 300s;
* ask + one tick, displayed-depth cap, 1c adverse-slippage cap;
* no MERGE/CONVERSION in the primary scenario.

This is a post-hoc behavioral replication test, not a production strategy.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_model as fm
import pmlib
import target_behavior_sample as tbs
import target_fill_copy_backtest as tfc
import target_first_buy_copy_oos as fb

TARGET = fb.TARGET_WALLET
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _paths(patterns: Iterable[str | Path]) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for pattern in patterns:
        text = str(pattern)
        matches = sorted(glob.glob(text))
        if not matches and Path(text).is_file():
            matches = [text]
        for match in matches:
            path = Path(match)
            key = str(path.resolve())
            if path.is_file() and key not in seen:
                seen.add(key)
                out.append(path)
    return out


def load_order_positions(fills_path: str | Path) -> dict[str, tuple[int, int]]:
    """Map target order hash -> earliest on-chain (block, log) position."""
    out: dict[str, tuple[int, int]] = {}
    with Path(fills_path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or not row.get('target_order'):
                continue
            order_hash = str(row.get('order_hash') or '').lower()
            try:
                block = int(row.get('block_number'))
                log_index = int(row.get('log_index'))
            except (TypeError, ValueError):
                continue
            if not order_hash or block < 0 or log_index < 0:
                continue
            position = (block, log_index)
            if order_hash not in out or position < out[order_hash]:
                out[order_hash] = position
    return out


def _chain_position(row: dict[str, Any]) -> tuple[int, int] | None:
    """Return a row's first-fill chain position when it is available."""
    try:
        block = int(row.get('_block_number'))
        log_index = int(row.get('_log_index'))
    except (TypeError, ValueError):
        return None
    if block < 0 or log_index < 0:
        return None
    return block, log_index


def load_condition_events(activity_paths: Iterable[str | Path]) -> dict[str, str]:
    """Map conditionId -> event slug from the target's local activity."""
    out: dict[str, str] = {}
    target = TARGET.lower()
    for path in _paths(activity_paths):
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('proxyWallet') or '').lower() != target:
                    continue
                cond = str(row.get('conditionId') or '').lower()
                event = str(row.get('eventSlug') or row.get('event') or '')
                if cond and event:
                    out.setdefault(cond, event)
    return out


def _signal_date(ts: float | None) -> str | None:
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).date().isoformat()


def load_target_orders(
    orders_path: str | Path,
    *,
    condition_events: dict[str, str],
    asset_map: dict[str, tuple[str, str]],
    start_date: str,
    end_date: str,
    stats: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Load target-owned orders and attach causal event/date/leg metadata."""
    counts = {
        'raw_rows': 0,
        'invalid_json': 0,
        'non_object': 0,
        'no_event': 0,
        'no_signal_date': 0,
        'non_buy_side': 0,
        'no_asset_leg': 0,
        'asset_condition_mismatch': 0,
        'outside_signal_window': 0,
        'admitted': 0,
        'raw_taker_rows': 0,
        'admitted_taker_rows': 0,
    }
    out: list[dict[str, Any]] = []
    with Path(orders_path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            counts['raw_rows'] += 1
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                counts['invalid_json'] += 1
                continue
            if not isinstance(row, dict):
                counts['non_object'] += 1
                continue
            role = str(row.get('role') or '').lower()
            if role == 'taker':
                counts['raw_taker_rows'] += 1
            if str(row.get('side') or '').lower() != 'buy':
                counts['non_buy_side'] += 1
                continue
            cond = str(row.get('condition') or '').lower()
            event = condition_events.get(cond, '')
            if not event:
                counts['no_event'] += 1
                continue
            event_date = tbs.event_date(event)
            ts = _finite(row.get('first_ts'))
            signal_date = _signal_date(ts)
            if not signal_date:
                counts['no_signal_date'] += 1
                continue
            token = str(row.get('token') or '')
            mapped_cond, leg = asset_map.get(token, (None, None))
            if leg not in {'yes', 'no'}:
                counts['no_asset_leg'] += 1
                continue
            if str(mapped_cond or '').lower() != cond:
                counts['asset_condition_mismatch'] += 1
                continue
            # A target order is a forward signal when it is observed in the
            # sample window, even if its weather event resolves on a later
            # date.  Filtering by event date would silently drop those signals.
            if not (str(start_date) <= signal_date <= str(end_date)):
                counts['outside_signal_window'] += 1
                continue
            row = dict(row)
            row.update(_event=event, _event_date=event_date,
                       _signal_date=signal_date, _date=signal_date, _leg=leg)
            out.append(row)
            counts['admitted'] += 1
            if role == 'taker':
                counts['admitted_taker_rows'] += 1
    out.sort(key=lambda row: (
        float(row.get('first_ts') or 0.0), str(row.get('order_hash') or '')))
    if stats is not None:
        stats.clear()
        stats.update(counts)
    return out


def annotate_taker_context(
    rows: Iterable[dict[str, Any]],
    *,
    window_seconds: float = 3600.0,
) -> list[dict[str, Any]]:
    """Annotate taker orders with causal prior-maker context.

    Timestamps only identify the one-hour window.  When two rows share the
    same second, ``block_number`` + ``log_index`` decides order.  If that
    position is unavailable, the same-second relation is ambiguous and the
    taker is excluded from ``fresh_any`` rather than guessed from a hash.
    """
    all_rows = [dict(row) for row in rows]
    makers_by_cond: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in all_rows:
        if str(row.get('role') or '').lower() == 'maker':
            makers_by_cond[str(row.get('condition') or '').lower()].append(row)
    out: list[dict[str, Any]] = []
    for raw in all_rows:
        if str(raw.get('role') or '').lower() != 'taker':
            continue
        row = dict(raw)
        cond = str(row.get('condition') or '').lower()
        ts = float(row.get('first_ts') or 0.0)
        taker_pos = _chain_position(row)
        taker_leg = str(row.get('_leg') or '').lower()
        prior_same = False
        prior_opp = False
        ambiguous_same = False
        ambiguous_opp = False
        for other in makers_by_cond.get(cond, []):
            other_ts = float(other.get('first_ts') or 0.0)
            if other_ts > ts + EPS:
                continue
            if ts - other_ts > float(window_seconds) + EPS:
                continue
            other_pos = _chain_position(other)
            if other_pos is not None and taker_pos is not None:
                if other_pos < taker_pos:
                    relation = 'prior'
                elif other_pos > taker_pos:
                    relation = 'future'
                else:
                    relation = 'ambiguous'
            elif other_ts < ts - EPS:
                relation = 'prior'
            elif abs(other_ts - ts) <= EPS:
                relation = 'ambiguous'
            else:
                relation = 'future'
            if relation == 'future':
                continue
            same_leg = str(other.get('_leg') or '').lower() == taker_leg
            if relation == 'prior':
                if same_leg:
                    prior_same = True
                else:
                    prior_opp = True
            else:
                if same_leg:
                    ambiguous_same = True
                else:
                    ambiguous_opp = True
        row['_prior_same_maker'] = bool(prior_same)
        row['_prior_opp_maker'] = bool(prior_opp)
        row['_ambiguous_same_maker'] = bool(ambiguous_same)
        row['_ambiguous_opp_maker'] = bool(ambiguous_opp)
        row['_fresh_any'] = not (
            prior_same or prior_opp or ambiguous_same or ambiguous_opp)
        out.append(row)
    return out

def fresh_taker_orders(
    rows: Iterable[dict[str, Any]],
    *,
    window_seconds: float = 3600.0,
) -> list[dict[str, Any]]:
    annotated = annotate_taker_context(rows, window_seconds=window_seconds)
    return [row for row in annotated if row['_fresh_any']]


def is_unfiltered_cheap_yes(
    row: dict[str, Any], *, max_price: float = .30,
) -> bool:
    """Return whether a request is a target-owned taker YES below price."""
    role = str(row.get('role') or row.get('source_role') or '').lower()
    price = _finite(row.get('_vwap'))
    return (
        role == 'taker'
        and str(row.get('_leg') or '').lower() == 'yes'
        and price is not None and 0 < price < float(max_price))


def temporal_split(
    start_date: str, end_date: str,
) -> tuple[tuple[str, str, str], tuple[str, str, str]]:
    """Split the sample into balanced chronological halves."""
    start = dt.date.fromisoformat(str(start_date))
    end = dt.date.fromisoformat(str(end_date))
    if end < start:
        raise ValueError('end_date must be >= start_date')
    days = (end - start).days + 1
    first_days = (days + 1) // 2
    first_end = start + dt.timedelta(days=first_days - 1)
    second_start = min(end, first_end + dt.timedelta(days=1))
    return (
        ('development', start.isoformat(), first_end.isoformat()),
        ('post_hoc_oos', second_start.isoformat(), end.isoformat()),
    )


def build_requests(
    orders: Iterable[dict[str, Any]],
    markets_by_event: dict[str, list[dict[str, Any]]],
    *,
    delay_seconds: float = 30.0,
) -> list[dict[str, Any]]:
    """Build causal same-side copy requests from target taker orders."""
    out: list[dict[str, Any]] = []
    for raw in orders:
        row = dict(raw)
        event = str(row.get('_event') or '')
        cond = str(row.get('condition') or '').lower()
        order_side = str(row.get('side') or '').lower()
        side = str(row.get('_leg') or '').lower()
        size = _finite(row.get('total_shares'))
        price = _finite(row.get('vwap'))
        signal_ts = _finite(row.get('first_ts'))
        markets = markets_by_event.get(event)
        if (not event or not cond or order_side != 'buy'
                or side not in {'yes', 'no'}
                or size is None or size <= 0 or price is None
                or not (0 < price < 1) or signal_ts is None or not markets):
            continue
        txs = row.get('txs') if isinstance(row.get('txs'), list) else []
        out.append({
            'event': event,
            'cond': cond,
            'side': side,
            'target_size': float(size),
            'signal_price': float(price),
            'signal_ts': float(signal_ts),
            'exec_ts': float(signal_ts) + float(delay_seconds),
            'tx': str(txs[0] if txs else ''),
            'markets': markets,
            'source_order_hash': str(row.get('order_hash') or ''),
            'source_role': str(row.get('role') or ''),
            '_leg': side,
            '_vwap': float(price),
            '_date': str(row.get('_date') or ''),
            '_signal_date': str(
                row.get('_signal_date') or _signal_date(signal_ts) or ''),
            '_event_date': str(row.get('_event_date') or ''),
            '_prior_same_maker': bool(row.get('_prior_same_maker')),
            '_prior_opp_maker': bool(row.get('_prior_opp_maker')),
            '_ambiguous_same_maker': bool(row.get('_ambiguous_same_maker')),
            '_ambiguous_opp_maker': bool(row.get('_ambiguous_opp_maker')),
            '_fresh_any': bool(row.get('_fresh_any')),
        })
    out.sort(key=lambda row: (row['exec_ts'], row['event'], row['cond']))
    return out


def dedupe_requests(requests: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate target orders from the same tx/condition/side into one copy."""
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for raw in requests:
        row = dict(raw)
        key = (row['cond'], row['side'], row['tx'] or row['source_order_hash'])
        grouped[key].append(row)
    out: list[dict[str, Any]] = []
    for items in grouped.values():
        items.sort(key=lambda row: (row['exec_ts'], row['source_order_hash']))
        total = sum(float(row['target_size']) for row in items)
        if total <= EPS:
            continue
        base = dict(items[0])
        base['target_size'] = total
        base['signal_price'] = sum(
            float(row['signal_price']) * float(row['target_size'])
            for row in items) / total
        base['exec_ts'] = min(float(row['exec_ts']) for row in items)
        base['signal_ts'] = min(float(row['signal_ts']) for row in items)
        base['_vwap'] = sum(
            float(row['_vwap']) * float(row['target_size'])
            for row in items) / total
        base['_prior_same_maker'] = any(
            bool(row.get('_prior_same_maker')) for row in items)
        base['_prior_opp_maker'] = any(
            bool(row.get('_prior_opp_maker')) for row in items)
        base['_ambiguous_same_maker'] = any(
            bool(row.get('_ambiguous_same_maker')) for row in items)
        base['_ambiguous_opp_maker'] = any(
            bool(row.get('_ambiguous_opp_maker')) for row in items)
        base['_fresh_any'] = all(bool(row.get('_fresh_any')) for row in items)
        base['source_order_hashes'] = [
            str(row.get('source_order_hash') or '') for row in items]
        out.append(base)
    out.sort(key=lambda row: (row['exec_ts'], row['event'], row['cond']))
    return out


def evaluate_requests(
    requests: Iterable[dict[str, Any]],
    *,
    markets_by_event: dict[str, list[dict[str, Any]]],
    outcomes: dict[str, bool],
    select_only: bool = True,
    fee_per_share: float = 0.0,
    extra_ticks: float = 1.0,
    max_slippage: float | None = 0.01,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = [dict(row) for row in requests]
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        by_event[row['event']].append(row)
    full_results: list[dict[str, Any]] = []
    for event in sorted(by_event):
        full_results.append(tfc.simulate_event(
            event,
            by_event[event],
            [] if select_only else markets_by_event.get(event, []),
            outcomes,
            copy_fraction=1.0,
            extra_ticks=float(extra_ticks),
            fee_per_share=float(fee_per_share),
            min_conversion_amount=0.01,
            max_slippage=max_slippage,
            require_precomputed_fill=False,
            merge_threshold=float('inf') if select_only else 1.0,
            max_inventory_loops=0 if select_only else 20,
        ))
    summary = tfc.aggregate(full_results)
    matched = sum(row.get('book') is not None for row in rows)
    summary['requests'] = len(rows)
    summary['matched_requests'] = matched
    summary['request_coverage'] = matched / len(rows) if rows else None
    summary['select_only'] = bool(select_only)
    ci = summary.get('bootstrap_95_net')
    if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('request_coverage') is None
            or summary['request_coverage'] < 0.50
            or summary.get('fills', 0) < 100):
        verdict = 'DATA_BLOCKED'
    elif summary.get('net_worst', 0.0) <= 0:
        verdict = 'REJECTED'
    elif ci is None or ci[0] <= 0:
        verdict = 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
    else:
        verdict = 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    summary['verdict'] = verdict
    return summary, full_results


def effective_outcomes(
    outcomes: dict[str, bool],
    events: Iterable[dict[str, Any]],
) -> dict[str, bool]:
    """Return only outcomes for conditions that actually filled."""
    traded: set[str] = set()
    for event in events:
        for fill in event.get('fills_detail') or []:
            if isinstance(fill, dict) and fill.get('cond'):
                traded.add(str(fill['cond']).lower())
    return {
        cond: bool(outcomes[cond])
        for cond in sorted(traded)
        if cond in outcomes
    }


def effective_outcomes_sha256(
    outcomes: dict[str, bool],
    events: Iterable[dict[str, Any]],
) -> str:
    return pmlib.canonical_json_sha256(effective_outcomes(outcomes, events))


def _compact_events(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = (
        'event', 'fills', 'fill_events', 'buy_cost', 'buy_shares',
        'merge_shares', 'merge_cash', 'conversion_count', 'conversion_cash',
        'net_worst', 'net_best', 'traded_conditions', 'settlement_conditions',
        'resolved_conditions', 'coverage', 'peak_capital',
    )
    return [{key: row.get(key) for key in keys} for row in rows]


def _summary_line(name: str, summary: dict[str, Any]) -> str:
    return (
        f"| {name} | {summary.get('requests', 0)} | "
        f"{(summary.get('request_coverage') or 0):.1%} | "
        f"{summary.get('fills', 0)} | {summary.get('events', 0)} | "
        f"{float(summary.get('buy_shares') or 0):.2f} | "
        f"{float(summary.get('net_worst') or 0):+.2f} | "
        f"{float(summary.get('unit_edge') or 0) * 100:+.2f}c | "
        f"{summary.get('bootstrap_95_net')} | {summary.get('verdict')} |"
    )


def run(
    *,
    orders_path: str | Path,
    fills_path: str | Path | None = None,
    activity_paths: Iterable[str | Path],
    books_path: str | Path,
    empty_books_path: str | Path,
    settled_path: str | Path,
    universe_paths: Iterable[str | Path],
    universe_hist: str | Path,
    start_date: str,
    end_date: str,
    output_dir: str | Path,
    delay_seconds: float = 30.0,
    max_book_wait: float = 300.0,
    max_book_age: float = 300.0,
    fresh_window_seconds: float = 3600.0,
    primary_price: float = 0.30,
    thresholds: Iterable[float] = (0.10, 0.20, 0.30, 0.40, 0.50),
    fees: Iterable[float] = (0.0, 0.005, 0.01),
    extra_ticks: float = 1.0,
    max_slippage: float | None = 0.01,
) -> dict[str, Any]:
    activity_paths = list(activity_paths)
    universe_paths = [str(path) for path in universe_paths]
    universe_hist = None if universe_hist is None else str(universe_hist)
    condition_events = load_condition_events(activity_paths)
    asset_map = fm.asset_map([*universe_paths, universe_hist], strict=True)
    outcomes = tfc.load_outcomes(settled_path)
    order_filter_counts: dict[str, int] = {}
    all_orders = load_target_orders(
        orders_path,
        condition_events=condition_events,
        asset_map=asset_map,
        start_date=start_date,
        end_date=end_date,
        stats=order_filter_counts,
    )
    positions = load_order_positions(fills_path) if fills_path else {}
    positioned = 0
    for row in all_orders:
        position = positions.get(str(row.get('order_hash') or '').lower())
        if position is not None:
            row['_block_number'], row['_log_index'] = position
            positioned += 1
    takers = annotate_taker_context(all_orders, window_seconds=fresh_window_seconds)
    # Do not filter signals by outcome availability.  Unresolved conditions
    # must stay in the denominator and make coverage DATA_BLOCKED; dropping
    # them would select on future settlement and bias a forward test.
    taker_outcome_count = sum(
        str(row.get('condition') or '').lower() in outcomes for row in takers)
    wanted_events = {row['_event'] for row in takers}
    markets_by_event = fb.load_markets(
        universe_paths, universe_hist, wanted_events=wanted_events)
    raw = build_requests(takers, markets_by_event, delay_seconds=delay_seconds)
    raw = dedupe_requests(raw)
    raw = tfc.load_book_at_requests(
        raw, books_path, empty_books_path, max_age=max_book_age,
        selection='first_after', max_wait=max_book_wait)

    def select(rows: list[dict[str, Any]], predicate) -> list[dict[str, Any]]:
        return [row for row in rows if predicate(row)]

    def evaluate(name: str, rows: list[dict[str, Any]], *, select_only: bool,
                 fee: float) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        summary, events = evaluate_requests(
            rows, markets_by_event=markets_by_event, outcomes=outcomes,
            select_only=select_only, fee_per_share=fee,
            extra_ticks=extra_ticks, max_slippage=max_slippage)
        summary['scenario'] = name
        return summary, events

    controls: dict[str, Any] = {}
    control_specs = (
        ('all_taker', lambda row: True),
        ('fresh_any', lambda row: row['_fresh_any']),
        ('prior_same_maker', lambda row: row['_prior_same_maker']),
        ('prior_opp_maker', lambda row: row['_prior_opp_maker']),
        ('cheap_yes_no_freshness', lambda row: is_unfiltered_cheap_yes(
            row, max_price=float(primary_price))),
        ('fresh_cheap_yes', lambda row: (
            bool(row['_fresh_any']) and is_unfiltered_cheap_yes(
                row, max_price=float(primary_price)))),
    )
    for name, pred in control_specs:
        rows = select(raw, pred)
        summary, events = evaluate(name, rows, select_only=True, fee=0.0)
        controls[name] = {'summary': summary, 'events': _compact_events(events)}

    unfiltered_rows = select(
        raw, lambda row: is_unfiltered_cheap_yes(
            row, max_price=float(primary_price)))
    unfiltered_by_fee: dict[str, Any] = {}
    unfiltered_full: list[dict[str, Any]] = []
    for fee in fees:
        summary, events = evaluate(
            f'unfiltered_cheap_yes_{primary_price:.2f}', unfiltered_rows,
            select_only=True, fee=float(fee))
        unfiltered_by_fee[f'{float(fee):.4f}'] = summary
        if abs(float(fee)) <= EPS or not unfiltered_full:
            unfiltered_full = events

    primary_rows = select(
        raw, lambda row: row['_fresh_any'] and row['_vwap'] < float(primary_price))
    primary_by_fee: dict[str, Any] = {}
    primary_full: list[dict[str, Any]] = []
    for fee in fees:
        summary, events = evaluate(
            f'fresh_cheap_{primary_price:.2f}', primary_rows,
            select_only=True, fee=float(fee))
        primary_by_fee[f'{float(fee):.4f}'] = summary
        if abs(float(fee)) <= EPS or not primary_full:
            primary_full = events

    sensitivity = {}
    for threshold in thresholds:
        rows = select(raw, lambda row, th=float(threshold): (
            row['_fresh_any'] and row['_vwap'] < th))
        summary, _ = evaluate(f'fresh_cheap_{threshold:.2f}', rows,
                              select_only=True, fee=0.0)
        sensitivity[f'{float(threshold):.2f}'] = summary

    by_date_rows: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in primary_rows:
        date = str(row.get('_signal_date') or '')
        if date:
            by_date_rows[date].append(row)
    date_summaries = {}
    for date, rows in sorted(by_date_rows.items()):
        summary, _ = evaluate(
            f'date_{date}', rows, select_only=True, fee=0.0)
        date_summaries[date] = summary
    halves = {}
    for label, lo, hi in temporal_split(start_date, end_date):
        rows = [
            row for date, items in by_date_rows.items()
            if lo <= date <= hi for row in items
        ]
        summary, _ = evaluate(label, rows, select_only=True, fee=0.0)
        halves[label] = summary

    unfiltered_by_date_rows: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in unfiltered_rows:
        date = str(row.get('_signal_date') or '')
        if date:
            unfiltered_by_date_rows[date].append(row)
    unfiltered_date_summaries = {}
    for date, rows in sorted(unfiltered_by_date_rows.items()):
        summary, _ = evaluate(
            f'unfiltered_date_{date}', rows, select_only=True, fee=0.0)
        unfiltered_date_summaries[date] = summary
    unfiltered_halves = {}
    for label, lo, hi in temporal_split(start_date, end_date):
        rows = [
            row for date, items in unfiltered_by_date_rows.items()
            if lo <= date <= hi for row in items
        ]
        summary, _ = evaluate(
            f'unfiltered_{label}', rows, select_only=True, fee=0.0)
        unfiltered_halves[label] = summary

    primary_summary = primary_by_fee.get('0.0000', {})
    unfiltered_summary = unfiltered_by_fee.get('0.0000', {})
    fresh_cheap_yes_rows = [
        row for row in raw
        if bool(row.get('_fresh_any')) and is_unfiltered_cheap_yes(
            row, max_price=float(primary_price))
    ]
    result = {
        'kind': 'target_taker_order_copy_oos_v4_signal_date',
        'status': 'EXPLORATORY_POST_HOC_SIGNAL_DATE',
        'production': 'NO-GO',
        'target': TARGET,
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'orders_path': str(orders_path),
            'orders_sha256': _sha256(orders_path),
            'settled_path': str(settled_path),
            'settled_sha256': _sha256(settled_path),
            'activity_paths': [str(path) for path in activity_paths],
            'universe_paths': [str(path) for path in universe_paths],
            'universe_hist': str(universe_hist),
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'fills_path': None if fills_path is None else str(fills_path),
            'fills_sha256': None if fills_path is None else _sha256(fills_path),
            'taker_orders': len(takers),
            'taker_orders_with_outcomes': taker_outcome_count,
            'raw_order_rows': order_filter_counts.get('raw_rows'),
            'admitted_order_rows': order_filter_counts.get('admitted'),
            'raw_taker_rows': order_filter_counts.get('raw_taker_rows'),
            'admitted_taker_rows': order_filter_counts.get('admitted_taker_rows'),
            'sample_basis': 'signal_date_utc',
            'taker_events': len(wanted_events),
            'order_positions': positioned,
            'order_position_coverage': (positioned / len(all_orders)
                                        if all_orders else None),
            'requests_after_tx_dedupe': len(raw),
            'book_matched_requests': sum(row.get('book') is not None for row in raw),
            'effective_outcomes_sha256': effective_outcomes_sha256(
                outcomes, primary_full),
        },
        'order_filter_counts': order_filter_counts,
        'protocol': {
            'signal': 'target-owned taker order first fill',
            'unfiltered_cheap_yes_branch': (
                'target-owned taker, BUY, YES, target VWAP < primary_price; '
                'no prior-maker freshness filter'),
            'freshness': (
                'no prior target maker order in same condition within 1h; '
                'same-second order is resolved by block_number+log_index; '
                'missing same-second positions are ambiguous and excluded'),
            'primary_price': float(primary_price),
            'delay_seconds': float(delay_seconds),
            'book_selection': 'first_after',
            'max_book_wait_seconds': float(max_book_wait),
            'max_book_age_seconds': float(max_book_age),
            'extra_ticks': float(extra_ticks),
            'max_slippage': None if max_slippage is None else float(max_slippage),
            'copy_fraction': 1.0,
            'depth_policy': 'displayed ask depth is shared per causal book snapshot',
            'inventory': 'select-only (MERGE/CONVERSION disabled)',
            'fees': [float(fee) for fee in fees],
            'threshold_sensitivity': [float(x) for x in thresholds],
            'temporal_split': [
                {'label': label, 'start': lo, 'end': hi}
                for label, lo, hi in temporal_split(start_date, end_date)
            ],
        },
        'context_counts': {
            'all_taker': len(takers),
            'fresh_any': sum(bool(row['_fresh_any']) for row in takers),
            'prior_same_maker': sum(bool(row['_prior_same_maker']) for row in takers),
            'prior_opp_maker': sum(bool(row['_prior_opp_maker']) for row in takers),
            'ambiguous_same_maker': sum(
                bool(row['_ambiguous_same_maker']) for row in takers),
            'ambiguous_opp_maker': sum(
                bool(row['_ambiguous_opp_maker']) for row in takers),
            'primary_price': len(primary_rows),
            'cheap_yes_no_freshness': len(unfiltered_rows),
            'fresh_cheap_yes': len(fresh_cheap_yes_rows),
        },
        'controls': controls,
        'unfiltered': {
            'summary_by_fee': unfiltered_by_fee,
            'summary': unfiltered_summary,
            'events': _compact_events(unfiltered_full),
            'date_summaries': unfiltered_date_summaries,
            'temporal_halves': unfiltered_halves,
            'selected_signals_path': 'selected_signals_unfiltered.jsonl',
            'effective_outcomes_sha256': effective_outcomes_sha256(
                outcomes, unfiltered_full),
        },
        'primary': {
            'summary_by_fee': primary_by_fee,
            'summary': primary_summary,
            'events': _compact_events(primary_full),
            'date_summaries': date_summaries,
            'temporal_halves': halves,
        },
        'threshold_sensitivity': sensitivity,
        'limitations': [
            'This is a post-hoc copy audit, not a causal predictor of target orders.',
            'The target taker fill timestamp is public; execution starts 30s later.',
            'Public books do not reveal queue position, hidden liquidity, or cancels.',
            'The temporal halves are post-hoc, not a pristine preregistered holdout.',
            'MERGE/CONVERSION are disabled in the primary scenario and are not alpha.',
            'The price threshold is a behavior-derived branch, not an optimized gate.',
            'The primary result is concentrated: top-5 event share is high and the development half is not diversified.',
            'Same-second rows without block/log positions are excluded as ambiguous; the Stage-T run supplies fills.jsonl for chain ordering.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    with (out / 'selected_signals.jsonl').open('w', encoding='utf-8') as handle:
        for row in primary_rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    with (out / 'selected_signals_unfiltered.jsonl').open('w', encoding='utf-8') as handle:
        for row in unfiltered_rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    lines = [
        '# Target Fresh-Cheap Taker Copy — Signal-Date Corrected Audit',
        '',
        f'- sample: {start_date}..{end_date}',
        f'- raw order rows: {order_filter_counts.get("raw_rows", 0)}; '
        f'admitted: {order_filter_counts.get("admitted", 0)}',
        f'- raw taker rows: {order_filter_counts.get("raw_taker_rows", 0)}; '
        f'admitted taker rows: {order_filter_counts.get("admitted_taker_rows", 0)}',
        f'- taker orders: {len(takers)}',
        f'- primary: fresh within {fresh_window_seconds:.0f}s, target VWAP < {primary_price:.2f}',
        f'- delay: {delay_seconds:.0f}s; first causal book; ask + {extra_ticks:g} tick',
        f'- max slippage: {max_slippage}; primary inventory: select-only',
        '- depth: displayed ask size shared per causal book snapshot',
        '- production: **NO-GO**',
        '',
        '| scenario | requests | request coverage | fills | events | shares | net | unit | CI95 net | verdict |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---|---|',
    ]
    for name in (
            'all_taker', 'fresh_any', 'prior_same_maker', 'prior_opp_maker',
            'cheap_yes_no_freshness', 'fresh_cheap_yes'):
        lines.append(_summary_line(name, controls[name]['summary']))
    for fee, summary in primary_by_fee.items():
        lines.append(_summary_line(f'fresh_cheap_{primary_price:.2f} fee={fee}', summary))
    for fee, summary in unfiltered_by_fee.items():
        lines.append(_summary_line(f'unfiltered_cheap_yes_{primary_price:.2f} fee={fee}', summary))
    lines += [
        '',
        f"- primary top1 event share: {(primary_summary.get('top1_event_share') or 0):.1%}",
        f"- primary top5 event share: {(primary_summary.get('top5_event_share') or 0):.1%}",
        f"- development net: {float(halves.get('development', {}).get('net_worst') or 0):+.2f}; "
        f"post-hoc OOS net: {float(halves.get('post_hoc_oos', {}).get('net_worst') or 0):+.2f}",
        '',
        '## Unfiltered cheap-YES ablation (no freshness)',
        '',
        f"- requests: {unfiltered_summary.get('requests', 0)}",
        f"- fills: {unfiltered_summary.get('fills', 0)}",
        f"- net: {float(unfiltered_summary.get('net_worst') or 0):+.2f}",
        f"- unit: {float(unfiltered_summary.get('unit_edge') or 0) * 100:+.2f}c",
        f"- development net: {float(unfiltered_halves.get('development', {}).get('net_worst') or 0):+.2f}",
        f"- post-hoc OOS net: {float(unfiltered_halves.get('post_hoc_oos', {}).get('net_worst') or 0):+.2f}",
        '',
        '## Threshold sensitivity',
        '',
        '| threshold | requests | fills | net | unit | CI95 net | verdict |',
        '|---:|---:|---:|---:|---:|---|---|',
    ]
    for threshold, summary in sensitivity.items():
        lines.append(
            f"| {threshold} | {summary.get('requests', 0)} | "
            f"{summary.get('fills', 0)} | {float(summary.get('net_worst') or 0):+.2f} | "
            f"{float(summary.get('unit_edge') or 0) * 100:+.2f}c | "
            f"{summary.get('bootstrap_95_net')} | {summary.get('verdict')} |")
    lines += [
        '',
        'The primary branch is exploratory. It is not promoted to paper or live.',
    ]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--orders', required=True)
    parser.add_argument('--fills', required=True)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--books', default='data/tape/books.jsonl')
    parser.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    parser.add_argument('--settled', required=True)
    parser.add_argument('--universe', action='append', required=True)
    parser.add_argument('--universe-hist', required=True)
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--delay-seconds', type=float, default=30.0)
    parser.add_argument('--max-book-wait', type=float, default=300.0)
    parser.add_argument('--max-book-age', type=float, default=300.0)
    parser.add_argument('--fresh-window-seconds', type=float, default=3600.0)
    parser.add_argument('--primary-price', type=float, default=0.30)
    parser.add_argument('--extra-ticks', type=float, default=1.0)
    parser.add_argument('--max-slippage', type=float, default=0.01)
    args = parser.parse_args()
    result = run(
        orders_path=args.orders,
        fills_path=args.fills,
        activity_paths=args.activity,
        books_path=args.books,
        empty_books_path=args.empty_books,
        settled_path=args.settled,
        universe_paths=args.universe,
        universe_hist=args.universe_hist,
        start_date=args.start_date,
        end_date=args.end_date,
        output_dir=args.output_dir,
        delay_seconds=args.delay_seconds,
        max_book_wait=args.max_book_wait,
        max_book_age=args.max_book_age,
        fresh_window_seconds=args.fresh_window_seconds,
        primary_price=args.primary_price,
        extra_ticks=args.extra_ticks,
        max_slippage=args.max_slippage,
    )
    print(json.dumps(result['context_counts'], indent=2, sort_keys=True))
    for fee, summary in result['primary']['summary_by_fee'].items():
        print(fee, json.dumps({k: summary.get(k) for k in (
            'requests', 'fills', 'events', 'buy_shares', 'net_worst',
            'unit_edge', 'request_coverage', 'bootstrap_95_net', 'verdict')},
            sort_keys=True))


if __name__ == '__main__':
    main()
