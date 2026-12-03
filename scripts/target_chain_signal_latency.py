#!/usr/bin/env python3
"""Read-only on-chain target fill latency probe.

This watches CTFExchange ``OrderFilled`` logs for the target wallet, decodes
the target's side/role/token/price/size, maps the token to YES/NO through the
local asset index, and measures how quickly a live observer can see a
five-share copy within a strict one-cent adverse-slippage budget.

No order is signed or submitted.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import os
import sqlite3
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_live_signal_latency as probe
import target_order_lifecycle_audit as life

DEFAULT_RPC = 'https://polygon-bor-rpc.publicnode.com'
DEFAULT_ASSET_INDEX = 'data/tape/asset_index.sqlite'
DEFAULT_UNIVERSE_HISTORY = 'data/tape/universe_hist.jsonl'
KIND = 'target_chain_signal_latency_probe_v1'
EPS = 1e-9


def rpc_call(method: str, params: list[Any], *, rpc_url: str = DEFAULT_RPC,
             timeout: float = 20.0, attempts: int = 3) -> Any:
    last: str | None = None
    for attempt in range(max(1, int(attempts))):
        try:
            response = requests.post(
                rpc_url,
                json={'jsonrpc': '2.0', 'id': 1, 'method': method,
                      'params': params},
                timeout=timeout)
            response.raise_for_status()
            payload = response.json()
            if 'result' in payload:
                return payload['result']
            last = json.dumps(payload.get('error'), sort_keys=True)
        except Exception as exc:
            last = f'{type(exc).__name__}: {exc}'
        if attempt + 1 < attempts:
            time.sleep(.4 * (attempt + 1))
    raise RuntimeError(f'RPC {method} failed: {last}')


def load_token_index(path: str | Path = DEFAULT_ASSET_INDEX) -> dict[str, tuple[str, str]]:
    uri = f'file:{Path(path).resolve()}?mode=ro'
    with sqlite3.connect(uri, uri=True) as connection:
        rows = connection.execute('SELECT token, cond, leg FROM tokens').fetchall()
    return {str(token): (str(cond).lower(), str(leg).lower())
            for token, cond, leg in rows}


def load_fee_schedules(
    path: str | Path = DEFAULT_UNIVERSE_HISTORY,
) -> dict[str, dict[str, Any]]:
    """Return each token's latest observed point-in-time fee schedule.

    This latest-value index is not sufficient for a historical causal replay;
    callers must still verify that the schedule was observed no later than the
    decision timestamp.  The live chain probe uses it only for a signal whose
    snapshot is contemporaneous with the current universe record.
    """
    from weather_token_universe import _fee_schedule

    out: dict[str, dict[str, Any]] = {}
    with Path(path).open(encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                snapshot = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{line_number}: invalid JSON') from exc
            if not isinstance(snapshot, dict):
                raise ValueError(f'{path}:{line_number}: snapshot is not an object')
            rows = snapshot.get('rows')
            if not isinstance(rows, list):
                raise ValueError(f'{path}:{line_number}: rows is not a list')
            seen_at = snapshot.get('ts')
            try:
                seen_at = float(seen_at)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'{path}:{line_number}: invalid snapshot ts') from exc
            if not math.isfinite(seen_at) or seen_at <= 0:
                raise ValueError(f'{path}:{line_number}: invalid snapshot ts')
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError(f'{path}:{line_number}: row is not an object')
                schedule = row.get('feeSchedule')
                if schedule is None:
                    continue
                try:
                    schedule = _fee_schedule({
                        'feeSchedule': schedule,
                        'feesEnabled': row.get('feesEnabled'),
                    })
                except ValueError as exc:
                    raise ValueError(
                        f'{path}:{line_number}: invalid fee schedule') from exc
                for token in (row.get('yes'), row.get('no')):
                    if token:
                        out[str(token)] = {
                            **schedule,
                            'observed_ts': seen_at,
                        }
    return out


def normalise_decoded_fill(
    fill: dict[str, Any],
    *,
    token_map: dict[str, tuple[str, str]],
    max_price: float = .30,
) -> dict[str, Any] | None:
    """Convert a decoded OrderFilled row into a live-observable target BUY."""
    if str(fill.get('side') or '').lower() != 'buy':
        return None
    token = str(fill.get('token') or '')
    mapped = token_map.get(token)
    if mapped is None:
        return None
    cond, leg = mapped
    if leg not in {'yes', 'no'}:
        return None
    cash, shares = life._target_cash_shares(fill)
    price = cash / shares if shares > EPS else float(fill.get('implied_price') or 0.0)
    if not math.isfinite(price) or not (0.0 < price < 1.0):
        return None
    if not math.isfinite(shares) or shares <= 0.0:
        return None
    role = str(fill.get('role') or 'missing')
    order_role = fill.get('order_role')
    return {
        'kind': KIND,
        'order_hash': str(fill.get('order_hash') or '').lower(),
        'tx': str(fill.get('tx') or '').lower(),
        'log_index': fill.get('log_index'),
        'block_number': fill.get('block_number'),
        'role': role,
        'order_role': order_role,
        'target_order': bool(fill.get('target_order')),
        'token': token,
        'cond': cond,
        'leg': leg,
        'side': 'buy',
        'price': price,
        'size': shares,
        'cheap_yes': leg == 'yes' and price < float(max_price),
        'taker_cheap_yes': (
            leg == 'yes' and price < float(max_price)
            and bool(fill.get('target_order'))
            and str(order_role or '').lower() == 'taker'),
    }


def annotate_book(
    row: dict[str, Any], book: dict[str, Any], *, detected_ts: float,
) -> dict[str, Any]:
    context = {
        'cond': row['cond'],
        'side': row['leg'],
        'activity_ts': float(row.get('block_ts') or row.get('observed_ts') or detected_ts),
        'price': float(row['price']),
        'size': float(row['size']),
        'tx': row.get('tx') or '',
        'token': row['token'],
    }
    out = dict(row)
    out.update(probe.classify_signal(context, book, detected_ts=detected_ts))
    return out


def _quantiles(values: list[float]) -> dict[str, Any]:
    vals = sorted(float(value) for value in values if value is not None)
    if not vals:
        return {'count': 0, 'p50': None, 'p90': None, 'max': None}
    return {
        'count': len(vals),
        'p50': statistics.median(vals),
        'p90': vals[int(.9 * (len(vals) - 1))],
        'max': max(vals),
    }


def signal_breakdowns(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize copyability without conflating event and order roles."""
    def group(selected: list[dict[str, Any]]) -> dict[str, Any]:
        copyable = sum(bool(row.get('copyable_5shares_1c'))
                       for row in selected)
        return {
            'signals': len(selected),
            'copyable': copyable,
            'copyable_rate': copyable / len(selected) if selected else None,
            'copyable_unique_transactions': len({
                row.get('tx') for row in selected
                if row.get('copyable_5shares_1c') and row.get('tx')}),
            'copyable_unique_conditions': len({
                row.get('cond') for row in selected
                if row.get('copyable_5shares_1c') and row.get('cond')}),
        }

    def order_role(row: dict[str, Any]) -> str:
        if not bool(row.get('target_order')):
            return 'not_target_order'
        return str(row.get('order_role') or 'missing').lower()

    return {
        'all': group(rows),
        'by_leg': {
            leg: group([row for row in rows if row.get('leg') == leg])
            for leg in ('yes', 'no')
        },
        'by_event_role': {
            role: group([row for row in rows if row.get('role') == role])
            for role in ('maker', 'taker', 'both')
        },
        'by_target_order_role': {
            role: group([row for row in rows if order_role(row) == role])
            for role in ('maker', 'taker', 'missing', 'not_target_order')
        },
        'cheap_yes': group([row for row in rows if row.get('cheap_yes')]),
        'taker_cheap_yes': group([
            row for row in rows if row.get('taker_cheap_yes')]),
        'book_timestamp_after_block': sum(
            row.get('book_timestamp_age_seconds') is not None
            and float(row['book_timestamp_age_seconds']) >= 0
            for row in rows),
        'copyable_book_after_block': sum(
            bool(row.get('copyable_5shares_1c'))
            and row.get('book_timestamp_age_seconds') is not None
            and float(row['book_timestamp_age_seconds']) >= 0
            for row in rows),
        'copyable_book_before_block': sum(
            bool(row.get('copyable_5shares_1c'))
            and row.get('book_timestamp_age_seconds') is not None
            and float(row['book_timestamp_age_seconds']) < 0
            for row in rows),
    }


def run_probe(
    *,
    minutes: float,
    interval: float,
    output_dir: str | Path,
    rpc_url: str = DEFAULT_RPC,
    asset_index: str | Path = DEFAULT_ASSET_INDEX,
    max_signals: int = 500,
    max_price: float = .30,
    book_timeout: float = 20.0,
) -> dict[str, Any]:
    if minutes <= 0 or interval <= 0 or max_signals <= 0:
        raise ValueError('minutes, interval, and max_signals must be positive')
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    token_map = load_token_index(asset_index)
    started = time.time()
    stop = started + float(minutes) * 60.0
    head = int(rpc_call('eth_blockNumber', [], rpc_url=rpc_url), 16)
    last_block = head - 1
    seen: set[tuple[str, Any]] = set()
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    polls = 0
    signals_path = out / 'signals.jsonl'
    signals_path.write_text('', encoding='utf-8')
    while time.time() < stop and len(rows) < int(max_signals):
        polls += 1
        tick_start = time.time()
        try:
            head = int(rpc_call('eth_blockNumber', [], rpc_url=rpc_url), 16)
            if head > last_block:
                logs = rpc_call(
                    'eth_getLogs',
                    [{'address': life.CTF_EXCHANGE,
                      'fromBlock': hex(last_block + 1),
                      'toBlock': hex(head),
                      'topics': [life.ORDER_FILLED_TOPIC]}],
                    rpc_url=rpc_url)
                decoded = []
                for log in logs or []:
                    fill = life.decode_order_filled(log)
                    if not fill:
                        continue
                    key = (str(fill.get('tx') or ''), fill.get('log_index'))
                    if key in seen:
                        continue
                    seen.add(key)
                    decoded.append(fill)
                block_ts: dict[int, int] = {}
                for block in sorted({int(f['block_number']) for f in decoded}):
                    header = rpc_call(
                        'eth_getBlockByNumber', [hex(block), False],
                        rpc_url=rpc_url)
                    block_ts[block] = int(header['timestamp'], 16)
                for fill in decoded:
                    row = normalise_decoded_fill(
                        fill, token_map=token_map, max_price=max_price)
                    if row is None:
                        continue
                    observed = time.time()
                    bts = block_ts.get(int(fill['block_number']))
                    row['block_ts'] = bts
                    row['observed_ts'] = observed
                    row['detected_utc'] = dt.datetime.fromtimestamp(
                        observed, dt.timezone.utc).isoformat()
                    row['chain_age_seconds'] = (
                        observed - float(bts) if bts is not None else None)
                    try:
                        book = probe._fetch_json(
                            probe.BOOK_URL.format(token=row['token']),
                            timeout=book_timeout)
                        row = annotate_book(row, book, detected_ts=time.time())
                        row['book'] = {
                            'timestamp': book.get('timestamp'),
                            'tick': row.get('tick'),
                            'best_bid': row.get('best_bid'),
                            'best_ask': row.get('best_ask'),
                            'ask_size': row.get('ask_size'),
                        }
                    except Exception as exc:
                        errors.append(
                            f'{row.get("detected_utc")} book {row["token"][:12]}: {exc}')
                    rows.append(row)
                    with signals_path.open('a', encoding='utf-8') as handle:
                        handle.write(json.dumps(row, sort_keys=True) + '\n')
                last_block = head
        except Exception as exc:
            errors.append(
                f'{dt.datetime.now(dt.timezone.utc).isoformat()} poll: {exc}')
        elapsed = time.time() - tick_start
        if elapsed < interval and time.time() < stop:
            time.sleep(interval - elapsed)

    summary = {
        'kind': KIND,
        'read_only': True,
        'orders_submitted': 0,
        'started_ts': started,
        'ended_ts': time.time(),
        'polls': polls,
        'errors': errors,
        'target_buys': len(rows),
        'mapped': sum(bool(row.get('cond')) for row in rows),
        'copyable_5shares_1c': sum(
            bool(row.get('copyable_5shares_1c')) for row in rows),
        'cheap_yes': sum(bool(row.get('cheap_yes')) for row in rows),
        'taker_cheap_yes': sum(bool(row.get('taker_cheap_yes')) for row in rows),
        'by_leg': {leg: sum(row.get('leg') == leg for row in rows)
                   for leg in ('yes', 'no')},
        'by_event_role': {role: sum(row.get('role') == role for row in rows)
                          for role in ('maker', 'taker', 'both')},
        'by_role': {role: sum(row.get('role') == role for row in rows)
                    for role in ('maker', 'taker', 'both')},
        'breakdowns': signal_breakdowns(rows),
    }
    for key in ('chain_age_seconds', 'book_timestamp_age_seconds',
                'slippage_vs_target', 'activity_age_seconds'):
        summary[key] = _quantiles([
            float(row[key]) for row in rows if row.get(key) is not None])
    (out / 'SUMMARY.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=20.0)
    parser.add_argument('--interval', type=float, default=2.0)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--rpc-url', default=DEFAULT_RPC)
    parser.add_argument('--asset-index', default=DEFAULT_ASSET_INDEX)
    parser.add_argument('--max-signals', type=int, default=500)
    parser.add_argument('--max-price', type=float, default=.30)
    parser.add_argument('--book-timeout', type=float, default=20.0)
    args = parser.parse_args(argv)
    summary = run_probe(
        minutes=args.minutes, interval=args.interval,
        output_dir=args.output_dir, rpc_url=args.rpc_url,
        asset_index=args.asset_index, max_signals=args.max_signals,
        max_price=args.max_price, book_timeout=args.book_timeout)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
