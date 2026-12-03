#!/usr/bin/env python3
"""Read-only latency probe for public target BUY activity.

This script never signs or submits an order.  It polls the public Data API v2
activity feed, deduplicates new target BUYs, fetches the current CLOB book, and
measures whether five shares remain executable within one cent of the target's
observed price at the moment our process can see the fill.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import os
import statistics
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
ACTIVITY_API = 'https://data-api.polymarket.com/v2/activity'
BOOK_URL = 'https://clob.polymarket.com/book?token_id={token}'
EPS = 1e-9


def activity_url(limit: int) -> str:
    """Build the cursor-only v2 activity query required by the public API."""
    limit = int(limit)
    if limit <= 0:
        raise ValueError('limit must be positive')
    query = urlencode({
        "user": TARGET_WALLET,
        "limit": limit,
        "sort_by": "TIMESTAMP",
        "sort_direction": "DESC",
    })
    return f'{ACTIVITY_API}?{query}'


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def signal_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(row.get('tx') or ''), str(row.get('cond') or ''),
        str(row.get('token') or ''), str(row.get('side') or ''),
        str(row.get('outcome') or ''), _finite(row.get('activity_ts')),
        _finite(row.get('price')), _finite(row.get('size')),
    )


def normalise_activity_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        rows = payload.get('data')
    else:
        rows = payload
    if not isinstance(rows, list):
        raise ValueError('activity payload has no data list')
    out: dict[tuple[Any, ...], dict[str, Any]] = {}
    target = TARGET_WALLET.lower()
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get('proxy_wallet') or row.get('proxyWallet') or '').lower() != target:
            continue
        if str(row.get('type') or '').upper() != 'TRADE':
            continue
        if str(row.get('side') or '').upper() != 'BUY':
            continue
        cond = str(row.get('condition_id') or row.get('conditionId') or '').lower()
        token = str(row.get('token_id') or row.get('asset') or '')
        side = str(row.get('outcome') or '').lower()
        tx = str(row.get('transaction_hash') or row.get('transactionHash') or '')
        ts = _finite(row.get('timestamp'))
        price = _finite(row.get('price'))
        size = _finite(row.get('size'))
        if (not cond or not token or side not in {'yes', 'no'} or not tx
                or ts is None or price is None or size is None
                or not (0.0 < price < 1.0) or size <= 0.0):
            continue
        item = {
            'cond': cond, 'token': token, 'side': side, 'tx': tx,
            'activity_ts': float(ts), 'price': float(price),
            'size': float(size), 'outcome': side,
            'event_slug': str(row.get('event_slug') or row.get('eventSlug') or ''),
            'title': str(row.get('title') or ''),
        }
        out.setdefault(signal_key(item), item)
    return sorted(out.values(), key=lambda row: (
        float(row['activity_ts']), row['tx'], row['token'], row['price']))


def best_ask(book: Any) -> tuple[float, float] | None:
    if not isinstance(book, dict) or not isinstance(book.get('asks'), list):
        return None
    levels = []
    for row in book['asks']:
        if not isinstance(row, dict):
            continue
        price, size = _finite(row.get('price')), _finite(row.get('size'))
        if price is not None and size is not None and price > 0 and size > 0:
            levels.append((price, size))
    if not levels:
        return None
    price = min(item[0] for item in levels)
    size = sum(item[1] for item in levels if abs(item[0] - price) <= EPS)
    return price, size


def best_bid(book: Any) -> tuple[float, float] | None:
    if not isinstance(book, dict) or not isinstance(book.get('bids'), list):
        return None
    levels = []
    for row in book['bids']:
        if not isinstance(row, dict):
            continue
        price, size = _finite(row.get('price')), _finite(row.get('size'))
        if price is not None and size is not None and price > 0 and size > 0:
            levels.append((price, size))
    if not levels:
        return None
    price = max(item[0] for item in levels)
    size = sum(item[1] for item in levels if abs(item[0] - price) <= EPS)
    return price, size


def classify_signal(row: dict[str, Any], book: Any,
                    *, detected_ts: float) -> dict[str, Any]:
    detected_ts = float(detected_ts)
    activity_ts = float(row['activity_ts'])
    target_price = float(row['price'])
    tick = _finite(book.get('tick_size') if isinstance(book, dict) else None)
    tick = 0.001 if tick is None or tick <= 0 else tick
    ask = best_ask(book)
    bid = best_bid(book)
    book_ts_raw = _finite(book.get('timestamp') if isinstance(book, dict) else None)
    book_ts = book_ts_raw / 1000.0 if book_ts_raw is not None and book_ts_raw > 10_000_000_000 else book_ts_raw
    executable = min(1.0, ask[0] + tick) if ask else None
    slippage = executable - target_price if executable is not None else None
    copyable = (
        executable is not None and ask is not None and ask[1] + EPS >= 5.0
        and slippage is not None and slippage <= 0.01 + EPS
    )
    return {
        **row,
        'detected_ts': detected_ts,
        'detected_utc': dt.datetime.fromtimestamp(detected_ts, dt.timezone.utc).isoformat(),
        'activity_age_seconds': detected_ts - activity_ts,
        'book_timestamp': book_ts,
        'book_timestamp_age_seconds': (book_ts - activity_ts) if book_ts is not None else None,
        'book_age_relative_detection_seconds': (book_ts - detected_ts) if book_ts is not None else None,
        'tick': tick,
        'best_bid': bid[0] if bid else None,
        'bid_size': bid[1] if bid else None,
        'best_ask': ask[0] if ask else None,
        'ask_size': ask[1] if ask else None,
        'executable_price': executable,
        'slippage_vs_target': slippage,
        'copyable_5shares_1c': bool(copyable),
    }


def _fetch_json(url: str, *, timeout: float = 15.0) -> Any:
    proc = subprocess.run([
        'curl', '-sS', '-f', '--max-time', str(timeout),
        '--socks5-hostname', PROXY.replace('socks5h://', ''), url,
    ], capture_output=True, text=True, timeout=timeout + 3.0)
    if proc.returncode != 0:
        raise RuntimeError(f'curl failed rc={proc.returncode}: {proc.stderr[:300]}')
    return json.loads(proc.stdout)


def _quantiles(values: list[float]) -> dict[str, float | int | None]:
    clean = sorted(float(value) for value in values if math.isfinite(float(value)))
    if not clean:
        return {'count': 0, 'p50': None, 'p90': None, 'max': None}
    def q(fraction: float) -> float:
        return clean[round((len(clean) - 1) * fraction)]
    return {'count': len(clean), 'p50': q(.5), 'p90': q(.9), 'max': clean[-1]}


def _summary(rows: list[dict[str, Any]], *, started_ts: float,
             ended_ts: float, polls: int, errors: list[str]) -> dict[str, Any]:
    copyable = sum(bool(row.get('copyable_5shares_1c')) for row in rows)
    asks = [row['best_ask'] for row in rows if row.get('best_ask') is not None]
    slippage = [row['slippage_vs_target'] for row in rows
                if row.get('slippage_vs_target') is not None]
    return {
        'kind': 'target_live_signal_latency_probe_v1',
        'read_only': True,
        'orders_submitted': 0,
        'target': TARGET_WALLET,
        'started_ts': started_ts,
        'ended_ts': ended_ts,
        'duration_seconds': ended_ts - started_ts,
        'polls': polls,
        'errors': errors,
        'signals': len(rows),
        'unique_transactions': len({row['tx'] for row in rows}),
        'copyable_5shares_1c': copyable,
        'copyable_rate': copyable / len(rows) if rows else None,
        'activity_age_seconds': _quantiles([
            row['activity_age_seconds'] for row in rows
            if row.get('activity_age_seconds') is not None]),
        'book_timestamp_age_seconds': _quantiles([
            row['book_timestamp_age_seconds'] for row in rows
            if row.get('book_timestamp_age_seconds') is not None]),
        'slippage_vs_target': _quantiles(slippage),
        'best_ask': _quantiles(asks),
        'missing_book': sum(row.get('best_ask') is None for row in rows),
        'by_side': {
            side: {
                'signals': sum(row['side'] == side for row in rows),
                'copyable': sum(row['side'] == side and row.get('copyable_5shares_1c') for row in rows),
            }
            for side in ('yes', 'no')
        },
    }


def run_probe(*, minutes: float, interval: float, limit: int,
              max_signals: int, output_dir: str | Path) -> dict[str, Any]:
    if minutes <= 0 or interval <= 0 or limit <= 0 or max_signals <= 0:
        raise ValueError('minutes, interval, limit, and max_signals must be positive')
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    signals_path = out / 'signals.jsonl'
    signals_path.write_text('', encoding='utf-8')
    started_ts = time.time()
    stop_ts = started_ts + float(minutes) * 60.0
    seen: set[tuple[Any, ...]] = set()
    rows_written: list[dict[str, Any]] = []
    errors: list[str] = []
    polls = 0
    first_poll = True
    while time.time() < stop_ts and len(rows_written) < max_signals:
        polls += 1
        try:
            payload = _fetch_json(activity_url(limit))
            candidates = normalise_activity_rows(payload)
        except Exception as exc:
            errors.append(f'{dt.datetime.now(dt.timezone.utc).isoformat()} activity: {exc}')
            time.sleep(interval)
            continue
        pending = []
        for row in candidates:
            key = signal_key(row)
            if key in seen:
                continue
            seen.add(key)
            if first_poll and float(row['activity_ts']) < started_ts - 2.0:
                continue
            if float(row['activity_ts']) < started_ts - 2.0:
                continue
            pending.append(row)
        first_poll = False
        books: dict[str, Any] = {}
        for row in sorted(pending, key=lambda item: float(item['activity_ts'])):
            token = row['token']
            if token not in books:
                try:
                    books[token] = _fetch_json(BOOK_URL.format(token=token))
                except Exception as exc:
                    errors.append(
                        f'{dt.datetime.now(dt.timezone.utc).isoformat()} book {token}: {exc}')
                    books[token] = {}
            detected_ts = time.time()
            result = classify_signal(row, books[token], detected_ts=detected_ts)
            rows_written.append(result)
            with signals_path.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(result, sort_keys=True) + '\n')
            if len(rows_written) >= max_signals:
                break
        if time.time() < stop_ts:
            time.sleep(interval)
    ended_ts = time.time()
    summary = _summary(rows_written, started_ts=started_ts,
                       ended_ts=ended_ts, polls=polls, errors=errors)
    (out / 'SUMMARY.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'SUMMARY.md').write_text(
        '# Target Public-Signal Latency Probe\n\n'
        '- **Read only:** no order was signed or submitted.\n'
        f"- signals: **{summary['signals']}**\n"
        f"- unique transactions: **{summary['unique_transactions']}**\n"
        f"- copyable 5 shares within 1c: **{summary['copyable_5shares_1c']}**\n"
        f"- activity age p50/p90/max: **{summary['activity_age_seconds']}**\n"
        f"- book timestamp age p50/p90/max: **{summary['book_timestamp_age_seconds']}**\n"
        f"- slippage vs target p50/p90/max: **{summary['slippage_vs_target']}**\n"
        f"- missing books: **{summary['missing_book']}**\n",
        encoding='utf-8')
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=20.0)
    parser.add_argument('--interval', type=float, default=2.0)
    parser.add_argument('--limit', type=int, default=100)
    parser.add_argument('--max-signals', type=int, default=500)
    parser.add_argument('--output-dir', required=True)
    args = parser.parse_args(argv)
    summary = run_probe(
        minutes=args.minutes, interval=args.interval, limit=args.limit,
        max_signals=args.max_signals, output_dir=args.output_dir)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
