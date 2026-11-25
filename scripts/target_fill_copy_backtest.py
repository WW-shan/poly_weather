#!/usr/bin/env python3
"""Copy the target's observed BUY fills with a causal delay.

This is a research-only execution pilot, not a claim that the target's edge is
copyable.  The target's public BUY fills are used as an exogenous signal:

1. observe a target BUY at time t;
2. wait a fixed delay;
3. take the same side at the current visible ask plus one tick;
4. cap by displayed ask depth;
5. manage inventory with the Stage C MERGE/CONVERSION rules;
6. hold residual inventory to strict settlement.

The script deliberately does not use target MERGE/CONVERSION timestamps or
target future state.  It also does not use settlement outcomes as entry
features.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import random
import statistics
from pathlib import Path
from typing import Any, Iterable

import target_action_sequence as tas

TARGET_WALLET = tas.TARGET_WALLET
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _pct(values: Iterable[float], fraction: float) -> float | None:
    values = sorted(float(value) for value in values)
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return values[lower]
    weight = position - lower
    return values[lower] * (1.0 - weight) + values[upper] * weight


def load_outcomes(path: str | Path) -> dict[str, bool]:
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    out = {}
    for cond, row in doc.items():
        if not isinstance(row, dict):
            continue
        if row.get('yes') is True:
            out[str(cond).lower()] = True
        elif row.get('yes') is False:
            out[str(cond).lower()] = False
    return out


def load_target_buy_requests(activity_paths: Iterable[str | Path],
                             ledger_path: str | Path,
                             *, start_date: str, end_date: str,
                             delay_seconds: float,
                             wallet: str = TARGET_WALLET) -> list[dict[str, Any]]:
    ledger = tas.load_ledger_events(ledger_path)
    selected = {
        event: row for event, row in ledger.items()
        if row.get('inventoryComplete') is True
        and tas.event_date(event) is not None
        and str(start_date) <= str(tas.event_date(event)) <= str(end_date)
    }
    actions = tas.load_actions(activity_paths, selected, {}, wallet=wallet)
    out = []
    for event, rows in actions.items():
        markets = selected.get(event, {}).get('markets') or []
        if not markets:
            continue
        for action in rows:
            act = str(action.get('action') or '')
            if not act.startswith('BUY_'):
                continue
            side = act.split('_', 1)[1].lower()
            cond = str(action.get('condition') or '').lower()
            size = _finite(action.get('size'))
            ts = _finite(action.get('ts'))
            if not cond or side not in {'yes', 'no'} or size is None or size <= 0 or ts is None:
                continue
            out.append({
                'event': event,
                'cond': cond,
                'side': side,
                'target_size': size,
                'signal_price': _finite(action.get('price')),
                'signal_ts': ts,
                'exec_ts': ts + float(delay_seconds),
                'tx': str(action.get('tx') or ''),
                'markets': markets,
            })
    out.sort(key=lambda row: (row['exec_ts'], row['event'], row['cond'], row['tx']))
    return out


def _first_buy_only(requests: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    out = []
    for row in sorted(requests, key=lambda item: float(item.get('exec_ts') or 0.0)):
        key = (str(row.get('event') or ''), str(row.get('cond') or '').lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _attach_target_quote_prices(
        requests: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Use the observed target fill price as our passive quote level."""
    out = []
    for raw in requests:
        row = dict(raw)
        price = _finite(row.get('signal_price'))
        if price is not None and 0 < price < 1:
            row['quote_price'] = price
        out.append(row)
    return out


def _two_sided_requests(
        requests: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace each observed-side request with two passive bid requests."""
    out = []
    for index, raw in enumerate(requests):
        book = raw.get('book')
        if not isinstance(book, dict):
            continue
        source_side = str(raw.get('side') or '').lower()
        sides = ('yes', 'no') if index % 2 == 0 else ('no', 'yes')
        for side in sides:
            bid = _finite(book.get(f'{side}_bid'))
            if bid is None or bid <= 0 or bid > 1:
                continue
            row = dict(raw)
            row['side'] = side
            row['quote_price'] = bid
            row['quote_source'] = 'current_best_bid_two_sided'
            row['source_side'] = source_side
            if side != source_side:
                row['signal_price'] = None
            out.append(row)
    return out


def load_book_at_requests(requests: Iterable[dict[str, Any]],
                          books_path: str | Path,
                          empty_path: str | Path,
                          *, max_age: float = 300.0,
                          selection: str = 'latest_before',
                          max_wait: float | None = None
                          ) -> list[dict[str, Any]]:
    """Attach a causal book to each request.

    ``latest_before`` uses the latest observed book at or before the request
    time, bounded by ``max_age``.  This is suitable only when that old quote is
    known to remain executable.

    ``first_after`` waits for the first tape row at or after the request time,
    bounded by ``max_wait`` seconds.  The fill is timestamped at that book row,
    so the simulation never fills at a quote that had not yet been observed.
    Empty-book tombstones are final: they must not fall through to a later book.
    """
    import book_tape
    if selection not in {'latest_before', 'first_after'}:
        raise ValueError(f'unknown book selection mode: {selection!r}')
    if selection == 'first_after' and max_wait is None:
        raise ValueError('first_after requires max_wait')
    reqs = [dict(row) for row in requests]
    order = sorted(range(len(reqs)), key=lambda i: float(reqs[i]['exec_ts']))
    wanted = {str(row.get('cond') or '').lower() for row in reqs}
    out: list[dict[str, Any] | None] = [None] * len(reqs)

    if selection == 'latest_before':
        latest: dict[str, tuple[float, dict[str, Any] | None]] = {}
        cursor = 0

        def finalize(index: int) -> None:
            row = reqs[index]
            cond = str(row.get('cond') or '').lower()
            item = latest.get(cond)
            if item is None:
                out[index] = {**row, 'book': None, 'book_age': None,
                              'book_ts': None, 'book_wait': None,
                              'book_selection': selection}
                return
            book_ts, book = item
            age = float(row['exec_ts']) - book_ts
            if book is None or age < -EPS or age > float(max_age) + EPS:
                out[index] = {**row, 'book': None, 'book_age': age,
                              'book_ts': book_ts, 'book_wait': 0.0,
                              'book_selection': selection}
                return
            out[index] = {**row, 'book': book, 'book_age': age,
                          'book_ts': book_ts, 'book_wait': 0.0,
                          'book_selection': selection}

        for _source, _lineno, book in book_tape.iter_rows(
                str(books_path), empty_path=str(empty_path), strict=True):
            ts = _finite(book.get('ts'))
            if ts is None:
                continue
            while (cursor < len(order)
                   and float(reqs[order[cursor]]['exec_ts']) < ts):
                finalize(order[cursor])
                cursor += 1
            cond = str(book.get('cond') or '').lower()
            if cond in wanted:
                latest[cond] = (
                    ts, None if book.get('empty') is True else book)
        while cursor < len(order):
            finalize(order[cursor])
            cursor += 1
        return [row for row in out if row is not None]

    # first_after: requests become pending once their minimum delay has
    # elapsed.  The first subsequent row for their condition is the executable
    # snapshot (including an empty-book tombstone).
    pending_by_cond: dict[str, list[int]] = collections.defaultdict(list)
    cursor = 0
    expire_cursor = 0

    def finalize_none(index: int) -> None:
        row = reqs[index]
        out[index] = {**row, 'book': None, 'book_age': None,
                      'book_ts': None, 'book_wait': None,
                      'book_selection': selection}

    def process_timestamp(
            ts: float,
            states: dict[str, dict[str, Any] | None]) -> None:
        nonlocal cursor, expire_cursor
        while expire_cursor < len(order):
            index = order[expire_cursor]
            exec_ts = float(reqs[index]['exec_ts'])
            if exec_ts + float(max_wait) >= ts - EPS:
                break
            if out[index] is None:
                finalize_none(index)
            expire_cursor += 1
        while (cursor < len(order)
               and float(reqs[order[cursor]]['exec_ts']) <= ts + EPS):
            index = order[cursor]
            cond = str(reqs[index].get('cond') or '').lower()
            if cond in wanted:
                pending_by_cond[cond].append(index)
            cursor += 1
        for cond, payload in states.items():
            pending = pending_by_cond.get(cond)
            if not pending:
                continue
            for index in pending:
                if out[index] is not None:
                    continue
                exec_ts = float(reqs[index]['exec_ts'])
                out[index] = {**reqs[index], 'book': payload,
                              'book_age': None, 'book_ts': ts,
                              'book_wait': ts - exec_ts,
                              'book_selection': selection}
            pending_by_cond[cond] = []

    current_ts: float | None = None
    states: dict[str, dict[str, Any] | None] = {}
    for _source, _lineno, book in book_tape.iter_rows(
            str(books_path), empty_path=str(empty_path), strict=True):
        ts = _finite(book.get('ts'))
        if ts is None:
            continue
        if current_ts is not None and ts != current_ts:
            process_timestamp(current_ts, states)
            states = {}
        current_ts = ts
        cond = str(book.get('cond') or '').lower()
        if cond in wanted:
            states[cond] = None if book.get('empty') is True else book
    if current_ts is not None:
        process_timestamp(current_ts, states)
    for index in order:
        if out[index] is None:
            finalize_none(index)
    return [row for row in out if row is not None]


def _book_quote(book: dict[str, Any] | None, side: str, *,
                extra_ticks: float) -> tuple[float, float] | None:
    if not isinstance(book, dict):
        return None
    ask = _finite(book.get(f'{side}_ask'))
    depth = _finite(book.get(f'{side}_ask_sz'))
    if ask is None or depth is None or ask <= 0 or depth <= 0:
        return None
    tick = _finite(book.get('tick'))
    tick = 0.001 if tick is None or tick <= 0 else tick
    price = ask + float(extra_ticks) * tick
    if price <= 0 or price > 1.0 + EPS:
        return None
    return min(1.0, price), depth


def _request_effective_ts(request: dict[str, Any]) -> float:
    """Return when a modeled fill becomes inventory, not when it was queued."""
    if _finite(request.get('fill_price')) is not None:
        fill_ts = _finite(request.get('fill_ts'))
        if fill_ts is not None:
            return fill_ts
    exec_ts = float(request.get('exec_ts') or 0.0)
    if request.get('book_selection') == 'first_after':
        book_ts = _finite(request.get('book_ts'))
        if book_ts is not None:
            return max(exec_ts, book_ts)
    return exec_ts


def match_maker_fills(requests: Iterable[dict[str, Any]],
                      prints: Iterable[dict[str, Any]],
                      asset_map: dict[str, tuple[str, str]],
                      *, fill_fraction: float = 0.25,
                      max_wait: float = 300.0,
                      extra_ticks: float = 0.0) -> list[dict[str, Any]]:
    """Attach conservative maker fills from public prints.

    A resting bid on token T can fill through two channels:
    direct SELL prints on T at or below our bid, or complement BUY prints on
    other(T) at or above 1 - our bid.  ``fill_fraction`` is a queue/fill
    haircut applied to each public print.
    """
    reqs = list(requests)
    by_cond: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for print_index, row in enumerate(prints):
        key = asset_map.get(str(row.get('asset') or ''))
        if not key:
            continue
        cond, leg = key
        by_cond[str(cond).lower()].append({
            **row,
            '_leg': str(leg).lower(),
            '_ts': float(row.get('ts') or 0.0),
            '_print_index': print_index,
        })
    for rows in by_cond.values():
        rows.sort(key=lambda row: (row['_ts'], row['_print_index']))
    out: list[dict[str, Any] | None] = [None] * len(reqs)
    print_remaining: dict[int, float] = {}
    indexed_requests = list(enumerate(reqs))
    indexed_requests.sort(
        key=lambda item: (float(item[1].get('exec_ts') or 0.0), item[0]))
    for request_index, raw in indexed_requests:
        row = dict(raw)
        cond = str(row.get('cond') or '').lower()
        side = str(row.get('side') or '').lower()
        target_size = _finite(row.get('target_size'))
        exec_ts = _finite(row.get('exec_ts'))
        book = row.get('book')
        if not cond or side not in {'yes', 'no'} or target_size is None or exec_ts is None:
            out[request_index] = row
            continue
        if not isinstance(book, dict):
            out[request_index] = row
            continue
        bid = _finite(book.get(f'{side}_bid'))
        ask = _finite(book.get(f'{side}_ask'))
        if bid is None or ask is None or bid <= 0 or ask <= 0 or bid > ask:
            out[request_index] = row
            continue
        tick = _finite(book.get('tick'))
        tick = 0.001 if tick is None or tick <= 0 else tick
        quote_override = _finite(row.get('quote_price'))
        if quote_override is not None:
            if quote_override <= 0 or quote_override >= ask - EPS:
                out[request_index] = row
                continue
            quote = quote_override
        else:
            quote = bid + float(extra_ticks) * tick
            quote = min(quote, ask - tick)
            quote = max(bid, quote)
        remaining = float(target_size)
        filled = 0.0
        last_ts = None
        channel = None
        fill_events = []
        for print_row in by_cond.get(cond, []):
            ts = float(print_row['_ts'])
            if ts < exec_ts - EPS:
                continue
            if ts > exec_ts + float(max_wait) + EPS:
                break
            if remaining <= EPS:
                break
            leg = print_row['_leg']
            side_of_print = str(print_row.get('side') or '').upper()
            price = _finite(print_row.get('price'))
            size = _finite(print_row.get('size'))
            if price is None or size is None or size <= 0:
                continue
            eligible = False
            if leg == side and side_of_print == 'SELL' and price <= quote + EPS:
                eligible = True
                channel = 'direct'
            elif leg != side and side_of_print == 'BUY' and price >= 1.0 - quote - EPS:
                eligible = True
                channel = 'complement'
            if not eligible:
                continue
            print_index = int(print_row['_print_index'])
            available = print_remaining.get(
                print_index, max(0.0, float(size) * float(fill_fraction)))
            qty = min(remaining, available)
            if qty <= EPS:
                continue
            print_remaining[print_index] = available - qty
            filled += qty
            remaining -= qty
            last_ts = ts
            fill_events.append({
                'ts': ts, 'size': qty, 'channel': channel,
                'print_index': print_index,
            })
        if filled > EPS:
            row['fill_price'] = quote
            row['fill_size'] = filled
            row['fill_ts'] = last_ts
            row['fill_channel'] = channel
            row['fill_events'] = fill_events
        out[request_index] = row
    return [row for row in out if row is not None]


def _schedule_fills(requests: Iterable[dict[str, Any]], *,
                    copy_fraction: float,
                    extra_ticks: float,
                    max_slippage: float | None,
                    require_precomputed_fill: bool) -> list[dict[str, Any]]:
    """Expand requests into causally timed fill events.

    A maker request can fill in several public prints.  Each print is kept as
    a separate inventory event so MERGE/CONVERSION cannot act on shares before
    the print that supplied them.  Taker requests remain one event.
    """
    scheduled: list[dict[str, Any]] = []
    taker_depth_remaining: dict[tuple[object, ...], float] = {}
    indexed_requests = list(enumerate(requests))
    indexed_requests.sort(
        key=lambda item: (float(item[1].get('exec_ts') or 0.0), item[0]))
    for request_index, request in indexed_requests:
        cond = str(request.get('cond') or '').lower()
        side = str(request.get('side') or '').lower()
        target_size = _finite(request.get('target_size'))
        if (not cond or side not in {'yes', 'no'}
                or target_size is None or target_size <= 0):
            continue

        precomputed_price = _finite(request.get('fill_price'))
        precomputed_size = _finite(request.get('fill_size'))
        if require_precomputed_fill and precomputed_price is None:
            continue
        normalized_events = []
        raw_events = request.get('fill_events')
        if isinstance(raw_events, (list, tuple)):
            for event_index, raw_event in enumerate(raw_events):
                if not isinstance(raw_event, dict):
                    continue
                event_ts = _finite(raw_event.get('ts'))
                event_size = _finite(raw_event.get('size'))
                if (event_ts is None or event_size is None
                        or event_size <= EPS):
                    continue
                normalized_events.append((
                    event_ts, event_size, event_index,
                    str(raw_event.get('channel') or ''),
                ))
            normalized_events.sort(key=lambda item: (item[0], item[2]))

        if precomputed_price is not None:
            if precomputed_price <= 0 or precomputed_price > 1.0 + EPS:
                continue
            signal_price = _finite(request.get('signal_price'))
            if (max_slippage is not None and signal_price is not None
                    and precomputed_price - signal_price
                    > float(max_slippage) + EPS):
                continue
            if (require_precomputed_fill
                    and (precomputed_size is None or precomputed_size <= EPS)
                    and not normalized_events):
                continue
            price = precomputed_price
            cap = float(target_size) * float(copy_fraction)
            if precomputed_size is not None:
                cap = min(cap, max(0.0, float(precomputed_size)))
            if cap <= EPS:
                continue
            if normalized_events:
                remaining = cap
                for event_ts, event_size, event_index, channel in normalized_events:
                    size = min(remaining, event_size)
                    if size <= EPS:
                        continue
                    scheduled.append({
                        'request_index': request_index,
                        'event_index': event_index,
                        'request': request,
                        'cond': cond,
                        'side': side,
                        'price': price,
                        'size': size,
                        'ts': event_ts,
                        'channel': channel,
                    })
                    remaining -= size
                    if remaining <= EPS:
                        break
            else:
                scheduled.append({
                    'request_index': request_index,
                    'event_index': 0,
                    'request': request,
                    'cond': cond,
                    'side': side,
                    'price': price,
                    'size': cap,
                    'ts': _request_effective_ts(request),
                    'channel': '',
                })
            continue

        quote = _book_quote(request.get('book'), side, extra_ticks=extra_ticks)
        if quote is None:
            continue
        price, depth = quote
        signal_price = _finite(request.get('signal_price'))
        if (max_slippage is not None and signal_price is not None
                and price - signal_price > float(max_slippage) + EPS):
            continue
        exec_ts = _request_effective_ts(request)
        book = request.get('book')
        # A book snapshot is one displayed liquidity pool.  Requests at
        # different exec times but the same causal snapshot must not each
        # receive the full ask depth.
        book_ts = _finite(book.get('ts')) if isinstance(book, dict) else None
        depth_key = ((cond, side, book_ts) if book_ts is not None
                     else (cond, side, id(book)))
        available_depth = taker_depth_remaining.get(
            depth_key, float(depth))
        size = min(float(target_size) * float(copy_fraction),
                   float(available_depth))
        if size <= EPS:
            continue
        taker_depth_remaining[depth_key] = float(available_depth) - size
        scheduled.append({
            'request_index': request_index,
            'event_index': 0,
            'request': request,
            'cond': cond,
            'side': side,
            'price': price,
            'size': size,
            'ts': exec_ts,
            'channel': '',
        })

    filtered = []
    for fill in scheduled:
        signal_price = _finite(fill['request'].get('signal_price'))
        if (max_slippage is not None and signal_price is not None
                and fill['price'] - signal_price > float(max_slippage) + EPS):
            continue
        filtered.append(fill)
    filtered.sort(key=lambda row: (row['ts'], row['request_index'],
                                   row['event_index']))
    return filtered


def simulate_event(event: str,
                   requests: Iterable[dict[str, Any]],
                   markets: Iterable[dict[str, Any]],
                   outcomes: dict[str, bool] | None,
                   *,
                   copy_fraction: float = 1.0,
                   extra_ticks: float = 1.0,
                   fee_per_share: float = 0.0,
                   min_conversion_amount: float = 0.01,
                   max_slippage: float | None = None,
                   require_precomputed_fill: bool = False,
                   merge_threshold: float = 1.0,
                   max_inventory_loops: int = 20) -> dict[str, Any]:
    markets = list(markets)
    yes: collections.defaultdict[str, float] = collections.defaultdict(float)
    no: collections.defaultdict[str, float] = collections.defaultdict(float)
    spent_by_cond: collections.defaultdict[str, float] = collections.defaultdict(float)
    cash = 0.0
    buy_cost = 0.0
    fees = 0.0
    buy_shares = 0.0
    fills = 0
    merge_shares = 0.0
    merge_cash = 0.0
    conversion_count = 0
    conversion_cash = 0.0
    traded_conditions: set[str] = set()
    filled_request_ids: set[int] = set()
    fill_event_count = 0
    fill_details = []
    fill_indices_by_cond: collections.defaultdict[str, list[int]] = collections.defaultdict(list)
    merge_details = []
    conversion_details = []
    peak_capital = 0.0

    scheduled_fills = _schedule_fills(
        requests, copy_fraction=copy_fraction, extra_ticks=extra_ticks,
        max_slippage=max_slippage,
        require_precomputed_fill=require_precomputed_fill)
    for fill in scheduled_fills:
        request = fill['request']
        cond = fill['cond']
        side = fill['side']
        price = float(fill['price'])
        size = float(fill['size'])
        effective_ts = float(fill['ts'])
        cost = size * price
        fee = size * float(fee_per_share)
        cash -= cost + fee
        buy_cost += cost
        fees += fee
        buy_shares += size
        if fill['request_index'] not in filled_request_ids:
            filled_request_ids.add(fill['request_index'])
            fills += 1
        fill_event_count += 1
        traded_conditions.add(cond)
        spent_by_cond[cond] += cost + fee
        (yes if side == 'yes' else no)[cond] += size
        fill_index = len(fill_details)
        fill_details.append({
            'event': event, 'cond': cond, 'side': side,
            'ts': effective_ts,
            'price': price, 'size': size,
            'signal_ts': float(request.get('signal_ts') or 0.0),
            'signal_price': _finite(request.get('signal_price')),
            'target_size': _finite(request.get('target_size')),
            'book_selection': request.get('book_selection'),
            'book_ts': _finite(request.get('book_ts')),
            'book_wait': _finite(request.get('book_wait')),
            'request_index': fill['request_index'],
            'fill_event_index': fill['event_index'],
            'channel': fill.get('channel') or None,
        })
        fill_indices_by_cond[cond].append(fill_index)

        state = {'yes': yes, 'no': no}
        for _ in range(int(max_inventory_loops)):
            merge = tas.select_merge(state, min_size=merge_threshold)
            if merge is not None:
                merged = float(merge['size'])
                merge_cond = str(merge['condition'])
                yes[merge_cond] -= merged
                no[merge_cond] -= merged
                cash += merged
                merge_cash += merged
                merge_shares += merged
                merge_details.append({
                    'event': event, 'cond': merge_cond,
                    'ts': effective_ts,
                    'size': merged,
                })
                peak_capital = max(peak_capital, max(0.0, -cash))
                continue
            conversion = tas.select_conversion(state, markets)
            if (conversion is not None
                    and float(conversion.get('mergeable_shares') or 0.0) > EPS
                    and float(conversion.get('amount') or 0.0) >= float(min_conversion_amount)):
                bits = tuple(conversion['bits'])
                amount = float(conversion['amount'])
                tas.apply_action(state, conversion, markets)
                proceeds = (len(bits) - 1) * amount
                cash += proceeds
                conversion_cash += proceeds
                conversion_count += 1
                conversion_details.append({
                    'event': event, 'bits': bits, 'amount': amount,
                    'ts': effective_ts,
                    'proceeds': proceeds,
                })
                peak_capital = max(peak_capital, max(0.0, -cash))
                continue
            break
        peak_capital = max(peak_capital, max(0.0, -cash))

    payout = 0.0
    unresolved_shares = 0.0
    unresolved_max_payout = 0.0
    unresolved_cost = 0.0
    unresolved_conditions = []
    resolved_conditions = 0
    settlement_conditions = 0
    for cond in sorted(set(yes) | set(no)):
        y = max(0.0, float(yes.get(cond, 0.0)))
        n = max(0.0, float(no.get(cond, 0.0)))
        if y <= EPS and n <= EPS:
            continue
        settlement_conditions += 1
        outcome = None if outcomes is None else outcomes.get(cond)
        for fill_index in fill_indices_by_cond.get(cond, []):
            fill = fill_details[fill_index]
            fill['outcome_yes'] = outcome
            if outcome is None:
                fill['payout_unit'] = None
            else:
                won = bool(outcome) if fill['side'] == 'yes' else not bool(outcome)
                fill['payout_unit'] = 1.0 if won else 0.0
        if outcome is None:
            unresolved_shares += y + n
            unresolved_max_payout += max(y, n)
            spent = float(spent_by_cond.get(cond, 0.0))
            unresolved_cost += spent
            unresolved_conditions.append({
                'cond': cond, 'yes': y, 'no': n, 'spent': spent,
                'max_payout': max(y, n),
            })
        else:
            resolved_conditions += 1
            payout += y if outcome else n
    net_worst = cash + payout
    net_best = net_worst + unresolved_max_payout
    traded = len(traded_conditions)
    return {
        'event': event,
        'fills': fills,
        'fill_events': fill_event_count,
        'buy_shares': buy_shares,
        'buy_cost': buy_cost,
        'fees': fees,
        'merge_shares': merge_shares,
        'merge_cash': merge_cash,
        'conversion_count': conversion_count,
        'conversion_cash': conversion_cash,
        'traded_conditions': traded,
        'settlement_conditions': settlement_conditions,
        'resolved_conditions': resolved_conditions,
        'coverage': (resolved_conditions / settlement_conditions
                     if settlement_conditions else None),
        'residual_yes_shares': sum(max(0.0, float(v)) for v in yes.values()),
        'residual_no_shares': sum(max(0.0, float(v)) for v in no.values()),
        'unresolved_shares': unresolved_shares,
        'unresolved_cost': unresolved_cost,
        'unresolved_conditions': unresolved_conditions,
        'net_worst': net_worst,
        'net_best': net_best,
        'peak_capital': peak_capital,
        'fills_detail': fill_details,
        'merges': merge_details,
        'conversions': conversion_details,
    }


def _bootstrap_ci(values: Iterable[float], *, n: int = 2000,
                  seed: int = 20261104) -> list[float] | None:
    values = [float(value) for value in values if value is not None]
    if not values:
        return None
    rng = random.Random(int(seed))
    means = []
    for _ in range(int(n)):
        sample = [values[rng.randrange(len(values))] for _ in range(len(values))]
        means.append(sum(sample) / len(sample))
    return [_pct(means, 0.025), _pct(means, 0.975)]


def aggregate(event_results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(event_results)
    with_fills = [row for row in rows if int(row.get('fills') or 0) > 0]
    net = sum(float(row.get('net_worst') or 0.0) for row in rows)
    net_best = sum(float(row.get('net_best') or 0.0) for row in rows)
    buy = sum(float(row.get('buy_cost') or 0.0) for row in with_fills)
    shares = sum(float(row.get('buy_shares') or 0.0) for row in with_fills)
    merge = sum(float(row.get('merge_shares') or 0.0) for row in with_fills)
    unresolved_cost = sum(float(row.get('unresolved_cost') or 0.0) for row in with_fills)
    traded = sum(int(row.get('traded_conditions') or 0) for row in with_fills)
    settlement_conditions = sum(int(row.get('settlement_conditions') or 0) for row in with_fills)
    resolved = sum(int(row.get('resolved_conditions') or 0) for row in with_fills)
    positive = sorted((max(0.0, float(row.get('net_worst') or 0.0))
                       for row in rows), reverse=True)
    positive_total = sum(positive)
    top1 = positive[0] / positive_total if positive and positive_total > 0 else None
    top5 = sum(positive[:5]) / positive_total if positive and positive_total > 0 else None
    return {
        'events': len(rows),
        'events_with_fills': len(with_fills),
        'fills': sum(int(row.get('fills') or 0) for row in with_fills),
        'fill_events': sum(int(row.get('fill_events') or 0)
                           for row in with_fills),
        'buy_cost': buy,
        'buy_shares': shares,
        'merge_shares': merge,
        'merge_buy_ratio': merge / shares if shares > 0 else None,
        'conversion_count': sum(int(row.get('conversion_count') or 0) for row in with_fills),
        'net_worst': net,
        'net_best': net_best,
        'unit_edge': net / shares if shares > 0 else None,
        'traded_conditions': traded,
        'settlement_conditions': settlement_conditions,
        'coverage': resolved / settlement_conditions if settlement_conditions else None,
        'unresolved_cost': unresolved_cost,
        'unresolved_cost_fraction': unresolved_cost / buy if buy > 0 else None,
        'peak_capital': max((float(row.get('peak_capital') or 0.0) for row in with_fills), default=0.0),
        'top1_event_share': top1,
        'top5_event_share': top5,
        'bootstrap_95_net': _bootstrap_ci(float(row.get('net_worst') or 0.0) for row in rows),
    }


def run(*, activity_paths: Iterable[str | Path], ledger_path: str | Path,
        books_path: str | Path, empty_books_path: str | Path,
        settled_path: str | Path, start_date: str, end_date: str,
        output_dir: str | Path, delay_seconds: float = 30.0,
        copy_fraction: float = 1.0, extra_ticks: float = 1.0,
        fee_per_share: float = 0.0, max_book_age: float = 300.0,
        min_conversion_amount: float = 0.01,
        max_slippage: float | None = None,
        first_buy_only: bool = False) -> dict[str, Any]:
    requests = load_target_buy_requests(
        activity_paths, ledger_path, start_date=start_date, end_date=end_date,
        delay_seconds=delay_seconds)
    if first_buy_only:
        requests = _first_buy_only(requests)
    requests = load_book_at_requests(
        requests, books_path, empty_books_path, max_age=max_book_age)
    outcomes = load_outcomes(settled_path)
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    markets_by_event: dict[str, list[dict[str, Any]]] = {}
    for request in requests:
        by_event[request['event']].append(request)
        markets_by_event[request['event']] = request['markets']
    results = []
    for event in sorted(by_event):
        results.append(simulate_event(
            event, by_event[event], markets_by_event[event], outcomes,
            copy_fraction=copy_fraction, extra_ticks=extra_ticks,
            fee_per_share=fee_per_share,
            min_conversion_amount=min_conversion_amount,
            max_slippage=max_slippage))
    summary = aggregate(results)
    matched_requests = sum(1 for request in requests if request.get('book') is not None)
    summary['requests'] = len(requests)
    summary['matched_requests'] = matched_requests
    summary['request_coverage'] = matched_requests / len(requests) if requests else None
    summary['filled_requests'] = summary['fills']
    summary['fill_request_coverage'] = (
        summary['fills'] / len(requests) if requests else None)
    summary['verdict'] = (
        'DATA_BLOCKED'
        if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('request_coverage') is None
            or summary['request_coverage'] < 0.50)
        else 'REJECTED'
        if summary['net_worst'] <= 0
        else 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE')
    result = {
        'kind': 'target_fill_copy_backtest_v1',
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date, 'end_date': end_date,
            'activity_paths': list(map(str, activity_paths)),
            'ledger_path': str(ledger_path), 'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'settled_path': str(settled_path),
        },
        'protocol': {
            'delay_seconds': float(delay_seconds),
            'copy_fraction': float(copy_fraction),
            'extra_ticks': float(extra_ticks),
            'fee_per_share': float(fee_per_share),
            'max_book_age_seconds': float(max_book_age),
            'min_conversion_amount': float(min_conversion_amount),
            'max_slippage': None if max_slippage is None else float(max_slippage),
            'first_buy_only': bool(first_buy_only),
            'inventory_rules': 'Stage C MERGE/CONVERSION rules',
        },
        'summary': summary,
        'events': results,
        'limitations': [
            'Target BUY fills are used as an exogenous signal; this is a copy strategy, not a causal target-action predictor.',
            'Execution assumes a taker fill at the visible ask plus ticks, capped by displayed depth.',
            'No account-confirmed fills, queue position, cancel/replace, or exchange order IDs are available.',
            'The sample overlaps prior target research and is not a pristine economic holdout.',
            'Unresolved positions are marked at zero in net_worst and at maximum residual payout in net_best.',
            'MERGE and CONVERSION are inventory operations, not independent alpha.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def run_maker(*, activity_paths: Iterable[str | Path], ledger_path: str | Path,
              books_path: str | Path, empty_books_path: str | Path,
              prints_paths: Iterable[str | Path],
              universe_paths: Iterable[str | Path],
              settled_path: str | Path, start_date: str, end_date: str,
              output_dir: str | Path, delay_seconds: float = 30.0,
              fill_fraction: float = 0.25, max_wait: float = 300.0,
              extra_ticks: float = 0.0, fee_per_share: float = 0.0,
              max_book_age: float = 300.0,
              min_conversion_amount: float = 0.01,
              max_slippage: float | None = None,
              first_buy_only: bool = False,
              quote_at_target_price: bool = False,
              two_sided: bool = False) -> dict[str, Any]:
    import fill_model as fm
    if quote_at_target_price and two_sided:
        raise ValueError('quote_at_target_price and two_sided are mutually exclusive')
    requests = load_target_buy_requests(
        activity_paths, ledger_path, start_date=start_date, end_date=end_date,
        delay_seconds=delay_seconds)
    if first_buy_only:
        requests = _first_buy_only(requests)
    requests = load_book_at_requests(
        requests, books_path, empty_books_path, max_age=max_book_age)
    source_requests = len(requests)
    target_quote_requests = source_requests
    if two_sided:
        requests = _two_sided_requests(requests)
    elif quote_at_target_price:
        requests = [
            row for row in _attach_target_quote_prices(requests)
            if _finite(row.get('quote_price')) is not None
        ]
    prints = fm.load_prints(*[str(path) for path in prints_paths], strict=True)
    asset_map = fm.asset_map(tuple(str(path) for path in universe_paths), strict=True)
    requests = match_maker_fills(
        requests, prints, asset_map, fill_fraction=fill_fraction,
        max_wait=max_wait, extra_ticks=extra_ticks)
    outcomes = load_outcomes(settled_path)
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    markets_by_event: dict[str, list[dict[str, Any]]] = {}
    for request in requests:
        by_event[request['event']].append(request)
        markets_by_event[request['event']] = request['markets']
    results = []
    for event in sorted(by_event):
        results.append(simulate_event(
            event, by_event[event], markets_by_event[event], outcomes,
            copy_fraction=1.0, extra_ticks=extra_ticks,
            fee_per_share=fee_per_share,
            min_conversion_amount=min_conversion_amount,
            max_slippage=max_slippage,
            require_precomputed_fill=True))
    summary = aggregate(results)
    book_matched = sum(1 for request in requests if request.get('book') is not None)
    maker_candidates = sum(1 for request in requests if float(request.get('fill_size') or 0.0) > EPS)
    filled_requests = int(summary['fills'])
    summary['requests'] = len(requests)
    summary['book_matched_requests'] = book_matched
    summary['maker_candidate_requests'] = maker_candidates
    summary['filled_requests'] = filled_requests
    summary['book_coverage'] = book_matched / len(requests) if requests else None
    summary['request_coverage'] = filled_requests / len(requests) if requests else None
    summary['fill_rate_given_book'] = (
        filled_requests / book_matched if book_matched else None)
    summary['maker_filled_requests'] = filled_requests
    summary['maker_candidate_rate_given_book'] = (
        maker_candidates / book_matched if book_matched else None)
    summary['source_requests'] = source_requests
    summary['quote_requests'] = len(requests)
    summary['two_sided'] = bool(two_sided)
    summary['target_quote_requests'] = target_quote_requests
    summary['quote_eligible_requests'] = (
        len(requests) if quote_at_target_price and not two_sided else None)
    summary['verdict'] = (
        'DATA_BLOCKED'
        if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('book_coverage') is None
            or summary['book_coverage'] < 0.50
            or summary['fills'] < 1000)
        else 'REJECTED'
        if summary['net_worst'] <= 0
        or (summary.get('bootstrap_95_net') is not None
            and summary['bootstrap_95_net'][1] <= 0)
        else 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE')
    result = {
        'kind': ('target_two_sided_quote_replay_v1' if two_sided
                 else 'target_quote_replay_v1' if quote_at_target_price
                 else 'target_maker_copy_backtest_v1'),
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date, 'end_date': end_date,
            'activity_paths': list(map(str, activity_paths)),
            'ledger_path': str(ledger_path), 'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'prints_paths': list(map(str, prints_paths)),
            'universe_paths': list(map(str, universe_paths)),
            'settled_path': str(settled_path),
        },
        'protocol': {
            'mode': 'maker',
            'delay_seconds': float(delay_seconds),
            'fill_fraction': float(fill_fraction),
            'max_wait_seconds': float(max_wait),
            'extra_ticks': float(extra_ticks),
            'fee_per_share': float(fee_per_share),
            'max_book_age_seconds': float(max_book_age),
            'min_conversion_amount': float(min_conversion_amount),
            'max_slippage': None if max_slippage is None else float(max_slippage),
            'first_buy_only': bool(first_buy_only),
            'two_sided': bool(two_sided),
            'quote_at_target_price': bool(quote_at_target_price),
            'quote_source': ('current_best_bid_two_sided' if two_sided
                             else 'target_fill_price' if quote_at_target_price
                             else 'current_best_bid'),
            'quote_size': ('target_first_buy_size_per_side' if two_sided
                           else 'target_size'),
            'inventory_rules': 'Stage C MERGE/CONVERSION rules',
        },
        'summary': summary,
        'events': results,
        'limitations': [
            'Target BUY fills are used as an exogenous signal; this is a copy strategy, not a causal target-action predictor.',
            'Maker fills are inferred from public prints with a queue/fill haircut; no account-confirmed queue position exists.',
            'Direct SELL prints and complement BUY prints are both modeled, but order submissions and cancels are unavailable.',
            'The sample overlaps prior target research and is not a pristine economic holdout.',
            'Unresolved positions are marked at zero in net_worst and at maximum residual payout in net_best.',
            'MERGE and CONVERSION are inventory operations, not independent alpha.',
        ],
    }
    if quote_at_target_price:
        result['limitations'].append(
            'Quotes use the target observed fill price after the fixed delay; '
            'the target queue position and order lifecycle remain unobserved.')
    if two_sided:
        result['limitations'].append(
            'Two-sided quotes use the target selected condition, entry time, '
            'and first size as oracle inputs; the observed first side is ignored.')
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def _render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def money(value: Any) -> str:
        return '—' if value is None else f'{float(value):,.2f}'

    s = result['summary']
    lines = [
        '# Target Fill-Copy Execution Pilot',
        '',
        '> Research-only execution pilot. Target BUY fills are used as an exogenous signal.',
        '',
        f"- status: `{result['status']}`",
        f"- verdict: `{s['verdict']}`",
        f"- sample: {result['sample']['start_date']}..{result['sample']['end_date']}",
        f"- target BUY requests: **{s['requests']:,}**",
        f"- fills: **{s['fills']:,}**",
        f"- BUY cost: **${money(s['buy_cost'])}**",
        f"- MERGE / BUY shares: **{pct(s['merge_buy_ratio'])}**",
        f"- net worst: **${money(s['net_worst'])}**",
        f"- net best: **${money(s['net_best'])}**",
        f"- unit edge: **{pct(s['unit_edge'])}**",
        f"- settlement coverage: **{pct(s['coverage'])}**",
        f"- unresolved cost fraction: **{pct(s['unresolved_cost_fraction'])}**",
        f"- top-5 event share: **{pct(s['top5_event_share'])}**",
        f"- peak event capital: **${money(s['peak_capital'])}**",
        f"- event bootstrap 95% net: **{s['bootstrap_95_net']}**",
        '',
    ]
    if 'maker_candidate_requests' in s or 'maker_filled_requests' in s:
        lines += [
            f"- requests with causal book: **{s['book_matched_requests']:,}** ({pct(s['book_coverage'])})",
            f"- maker candidates before slippage: **{s['maker_candidate_requests']:,}**",
            f"- filled requests: **{s['filled_requests']:,}** ({pct(s['request_coverage'])})",
            f"- maker fill events: **{s['fill_events']:,}**",
            f"- fill rate given book: **{pct(s['fill_rate_given_book'])}**",
            '',
        ]
        if 'source_requests' in s:
            lines += [
                f"- source target requests: **{s['source_requests']:,}**",
                f"- quote requests after expansion: **{s['quote_requests']:,}**",
                '',
            ]
    else:
        lines += [
            f"- requests with causal book: **{s['matched_requests']:,}** ({pct(s['request_coverage'])})",
            f"- filled requests: **{s['filled_requests']:,}** ({pct(s['fill_request_coverage'])})",
            '',
        ]
    lines += [
        f"- events with fills: **{s['events_with_fills']:,} / {s['events']:,}**",
        '## Protocol',
        '',
        '```json',
        json.dumps(result['protocol'], indent=2),
        '```',
        '',
        '## Limitations',
        '',
    ]
    for limitation in result['limitations']:
        lines.append(f'- {limitation}')
    lines.append('')
    return '\n'.join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--books', default='data/tape/books.jsonl')
    parser.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    parser.add_argument('--settled', default='data/settled_cache.json')
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--delay-seconds', type=float, default=30.0)
    parser.add_argument('--copy-fraction', type=float, default=1.0)
    parser.add_argument('--extra-ticks', type=float, default=1.0)
    parser.add_argument('--fee-per-share', type=float, default=0.0)
    parser.add_argument('--maker', action='store_true')
    parser.add_argument('--prints', action='append', default=None)
    parser.add_argument('--universe', action='append', default=None)
    parser.add_argument('--fill-fraction', type=float, default=0.25)
    parser.add_argument('--max-wait', type=float, default=300.0)
    parser.add_argument('--max-book-age', type=float, default=300.0)
    parser.add_argument('--min-conversion-amount', type=float, default=0.01)
    parser.add_argument('--max-slippage', type=float, default=None)
    parser.add_argument('--first-buy-only', action='store_true')
    parser.add_argument('--quote-at-target-price', action='store_true')
    parser.add_argument('--two-sided-first-buy', action='store_true')
    args = parser.parse_args()
    if args.two_sided_first_buy and not args.maker:
        parser.error('--two-sided-first-buy requires --maker')
    if args.two_sided_first_buy and args.quote_at_target_price:
        parser.error('--two-sided-first-buy cannot be combined with --quote-at-target-price')
    if args.maker:
        result = run_maker(
            activity_paths=args.activity, ledger_path=args.ledger,
            books_path=args.books, empty_books_path=args.empty_books,
            prints_paths=args.prints or ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
            universe_paths=args.universe or ['data/tape/universe.json', 'data/tape/universe_hist.jsonl', 'data/tape/universe_old.json'],
            settled_path=args.settled, start_date=args.start_date,
            end_date=args.end_date, output_dir=args.output_dir,
            delay_seconds=args.delay_seconds, fill_fraction=args.fill_fraction,
            max_wait=args.max_wait, extra_ticks=args.extra_ticks,
            fee_per_share=args.fee_per_share, max_book_age=args.max_book_age,
            min_conversion_amount=args.min_conversion_amount,
            max_slippage=args.max_slippage,
            first_buy_only=args.first_buy_only or args.two_sided_first_buy,
            quote_at_target_price=args.quote_at_target_price,
            two_sided=args.two_sided_first_buy)
    else:
        result = run(
            activity_paths=args.activity, ledger_path=args.ledger,
            books_path=args.books, empty_books_path=args.empty_books,
            settled_path=args.settled, start_date=args.start_date,
            end_date=args.end_date, output_dir=args.output_dir,
            delay_seconds=args.delay_seconds, copy_fraction=args.copy_fraction,
            extra_ticks=args.extra_ticks, fee_per_share=args.fee_per_share,
            max_book_age=args.max_book_age,
            min_conversion_amount=args.min_conversion_amount,
            max_slippage=args.max_slippage,
            first_buy_only=args.first_buy_only)
    print(json.dumps(result['summary'], indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
