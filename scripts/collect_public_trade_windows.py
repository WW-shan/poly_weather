#!/usr/bin/env python3
"""Collect public print windows around a wallet's observed trades.

The data-api trade feed is descending and cursor-paginated.  For each selected
condition this collector keeps only prints in merged windows beginning at the
wallet's own trade timestamps.  That preserves the causal tape needed by the
public-print replay without storing every unrelated historical print.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlencode

BASE = 'https://data-api.polymarket.com/v2/trades'
DEFAULT_PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
PAGE_LIMIT = 1000


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def load_activity(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    rows = []
    for path in paths:
        with open(path, encoding='utf-8') as fh:
            for line_number, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f'{path}:{line_number}: invalid JSON') from exc
                if not isinstance(row, dict):
                    raise ValueError(f'{path}:{line_number}: row is not an object')
                rows.append(row)
    rows.sort(key=lambda row: int(row.get('timestamp') or 0))
    return rows


def _effective_price(row: dict[str, Any]) -> float:
    size = _finite(row.get('size')) or 0.0
    usdc = _finite(row.get('usdcSize'))
    if usdc is not None and size > 0:
        return usdc / size
    return float(row.get('price') or 0.0)


def _merge_intervals(intervals: Iterable[list[int]]) -> list[list[int]]:
    ordered = sorted((int(start), int(end)) for start, end in intervals)
    merged: list[list[int]] = []
    for start, end in ordered:
        if not merged or start > merged[-1][1] + 1:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return merged


def build_condition_windows(activity: Iterable[dict[str, Any]], *, outcomes: set[str] | None,
                            min_entry_price: float | None,
                            max_entry_price: float | None,
                            max_wait: int) -> dict[str, list[list[int]]]:
    rows = list(activity)
    selected_conditions = set()
    selected_assets: dict[str, set[str]] = {}
    normalized_outcomes = None if outcomes is None else {value.lower() for value in outcomes}
    for row in rows:
        if row.get('type') != 'TRADE' or row.get('side') != 'BUY':
            continue
        if normalized_outcomes is not None and str(row.get('outcome') or '').lower() not in normalized_outcomes:
            continue
        price = _effective_price(row)
        if min_entry_price is not None and price < float(min_entry_price):
            continue
        if max_entry_price is not None and price > float(max_entry_price):
            continue
        condition = str(row.get('conditionId') or '').lower()
        asset = str(row.get('asset') or '')
        if condition:
            selected_conditions.add(condition)
            selected_assets.setdefault(condition, set()).add(asset)
    if int(max_wait) <= 0:
        raise ValueError('max_wait must be positive')
    windows: dict[str, list[list[int]]] = {}
    for condition in sorted(selected_conditions):
        intervals = []
        for row in rows:
            if row.get('type') != 'TRADE':
                continue
            if str(row.get('conditionId') or '').lower() != condition:
                continue
            row_asset = str(row.get('asset') or '')
            if row.get('side') != 'BUY' and row_asset not in selected_assets[condition]:
                continue
            if row.get('side') == 'BUY':
                price = _effective_price(row)
                if normalized_outcomes is not None and str(row.get('outcome') or '').lower() not in normalized_outcomes:
                    continue
                if min_entry_price is not None and price < float(min_entry_price):
                    continue
                if max_entry_price is not None and price > float(max_entry_price):
                    continue
                if row_asset not in selected_assets[condition]:
                    continue
            ts = row.get('timestamp')
            if isinstance(ts, int) and not isinstance(ts, bool):
                intervals.append([ts, ts + int(max_wait)])
        windows[condition] = _merge_intervals(intervals)
    return windows


def _normalize_print(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'proxyWallet': row.get('proxy_wallet'),
        'timestamp': row.get('timestamp'),
        'conditionId': str(row.get('condition_id') or '').lower(),
        'asset': str(row.get('token_id') or ''),
        'side': str(row.get('side') or '').upper(),
        'size': row.get('size'),
        'price': row.get('price'),
        'outcome': row.get('outcome', ''),
        'outcomeIndex': row.get('outcome_index'),
        'transactionHash': row.get('transaction_hash'),
        'title': row.get('title', ''),
        'slug': row.get('slug', ''),
        'eventSlug': row.get('event_slug', ''),
    }


def _parse_page(payload: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError('trade response is not an object')
    raw_rows = payload.get('data')
    pagination = payload.get('pagination')
    if not isinstance(raw_rows, list):
        raise ValueError('trade response has no data list')
    if not isinstance(pagination, dict):
        raise ValueError('trade response pagination is not an object')
    has_more = pagination.get('has_more')
    next_cursor = pagination.get('next_cursor')
    if not isinstance(has_more, bool):
        raise ValueError('trade pagination has_more is not boolean')
    if has_more and (not isinstance(next_cursor, str) or not next_cursor):
        raise ValueError('trade pagination is missing next_cursor')
    if not has_more and next_cursor is not None:
        raise ValueError('terminal trade page has a next_cursor')
    if not raw_rows and has_more:
        raise ValueError('empty trade page claims more rows')
    limit = pagination.get('limit')
    offset = pagination.get('offset')
    if not isinstance(limit, int) or isinstance(limit, bool) or not (0 < limit <= PAGE_LIMIT):
        raise ValueError('trade pagination limit is invalid')
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError('trade pagination offset is invalid')
    return [_normalize_print(row) for row in raw_rows], pagination


def collect_condition_windows(condition: str,
                              windows: list[list[int]],
                              fetch_page: Callable[[str, str | None], Any], *,
                              max_pages: int = 100) -> dict[str, Any]:
    condition = str(condition).lower()
    if not windows or max_pages <= 0:
        raise ValueError('windows and max_pages must be non-empty')
    cursor: str | None = None
    seen_cursors: set[str] = set()
    kept: dict[str, dict[str, Any]] = {}
    pages = 0
    proof = 'page_cap'
    error = None
    min_start = min(start for start, _end in windows)
    try:
        while pages < int(max_pages):
            payload = fetch_page(condition, cursor)
            page_rows, pagination = _parse_page(payload)
            pages += 1
            timestamps = []
            for row in page_rows:
                if row['conditionId'] != condition:
                    raise ValueError('public print condition_id does not match request')
                ts = row.get('timestamp')
                if not isinstance(ts, int) or isinstance(ts, bool):
                    raise ValueError('public print timestamp is not an integer')
                timestamps.append(ts)
                if any(start <= ts <= end for start, end in windows):
                    key = json.dumps(row, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False)
                    kept[key] = row
            has_more = bool(pagination['has_more'])
            next_cursor = pagination.get('next_cursor')
            if not has_more:
                proof = 'cursor_exhausted'
                break
            if timestamps and min(timestamps) < min_start:
                proof = 'below_window'
                break
            if next_cursor in seen_cursors or next_cursor == cursor:
                raise RuntimeError(f'repeated cursor {next_cursor!r}')
            seen_cursors.add(str(next_cursor))
            cursor = str(next_cursor)
    except Exception as exc:  # noqa: BLE001 - retained per-condition evidence
        error = f'{type(exc).__name__}: {exc}'
    rows = sorted(kept.values(), key=lambda row: int(row['timestamp']))
    complete = error is None and proof != 'page_cap'
    return {
        'condition_id': condition,
        'ok': error is None,
        'complete': complete,
        'boundary_proof': proof,
        'pages': pages,
        'rows': rows,
        'error': error,
    }


def collect_all(activity: list[dict[str, Any]], *, outcomes: set[str] | None,
                min_entry_price: float | None,
                max_entry_price: float | None, max_wait: int,
                workers: int, max_pages: int,
                fetch_page: Callable[[str, str | None], Any],
                progress_fn: Callable[[int, int, int], None] | None = None
                ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    windows = build_condition_windows(
        activity, outcomes=outcomes, min_entry_price=min_entry_price,
        max_entry_price=max_entry_price, max_wait=max_wait)
    if not windows:
        raise ValueError('no matching entry conditions')
    if int(workers) <= 0:
        raise ValueError('workers must be positive')
    records = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=int(workers)) as executor:
        futures = {
            executor.submit(collect_condition_windows, condition, ranges,
                            fetch_page, max_pages=max_pages): condition
            for condition, ranges in windows.items()
        }
        for index, future in enumerate(concurrent.futures.as_completed(futures), 1):
            records.append(future.result())
            if progress_fn:
                progress_fn(index, len(futures),
                            sum(len(record['rows']) for record in records))
    records.sort(key=lambda record: record['condition_id'])
    rows = [row for record in records for row in record['rows']]
    rows.sort(key=lambda row: (int(row['timestamp']), row['conditionId'],
                               str(row.get('transactionHash') or '')))
    failed = [{'condition_id': record['condition_id'],
               'error': record['error']}
              for record in records if not record['complete']]
    receipt = {
        'schema_version': 1,
        'kind': 'public_trade_window_tape',
        'condition_count': len(records),
        'complete_condition_count': len(records) - len(failed),
        'failed_condition_count': len(failed),
        'row_count': len(rows),
        'max_wait_seconds': int(max_wait),
        'outcomes': sorted(outcomes) if outcomes is not None else None,
        'min_entry_price': min_entry_price,
        'max_entry_price': max_entry_price,
        'complete': not failed,
        'failures': failed[:100],
    }
    return rows, receipt


def _stage_bytes(path: str, payload: bytes) -> str:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.',
                              dir=directory)
    with os.fdopen(fd, 'wb') as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    return tmp


def publish(out: str | Path, receipt_path: str | Path | None,
            rows: list[dict[str, Any]], receipt: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    out = str(out)
    canonical = bool(receipt.get('complete') and receipt_path)
    data_path = out if canonical else out + '.partial'
    receipt_target = None
    if receipt_path:
        receipt_target = str(receipt_path) if canonical else str(receipt_path) + '.partial'
    payload = ''.join(json.dumps(row, separators=(',', ':')) + '\n'
                      for row in rows).encode('utf-8')
    written = dict(receipt)
    written.update({
        'data_path': os.path.basename(data_path),
        'data_sha256': hashlib.sha256(payload).hexdigest(),
        'published': canonical,
    })
    data_tmp = _stage_bytes(data_path, payload)
    receipt_tmp = None
    try:
        if receipt_target:
            receipt_payload = (json.dumps(written, indent=1, sort_keys=True) + '\n').encode('utf-8')
            receipt_tmp = _stage_bytes(receipt_target, receipt_payload)
        os.replace(data_tmp, data_path)
        data_tmp = None
        if receipt_tmp:
            os.replace(receipt_tmp, receipt_target)
            receipt_tmp = None
    finally:
        for tmp in (data_tmp, receipt_tmp):
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
    return data_path, written


def _curl_page(condition: str, cursor: str | None, *, proxy: str,
               timeout: float, retries: int) -> dict[str, Any]:
    params = {'condition': condition, 'limit': PAGE_LIMIT}
    if cursor:
        params['cursor'] = cursor
    url = f'{BASE}?{urlencode(params)}'
    last_error = None
    for attempt in range(int(retries)):
        proc = subprocess.run(
            ['/usr/bin/curl', '-sS', '--max-time', str(timeout), '-x', proxy,
             '--write-out', '\n%{http_code}', url],
            capture_output=True, text=True)
        body, sep, status = proc.stdout.rpartition('\n')
        if proc.returncode == 0 and sep and status.strip().isdigit() and 200 <= int(status.strip()) < 300:
            try:
                payload = json.loads(body)
            except Exception as exc:  # noqa: BLE001
                last_error = f'{type(exc).__name__}: {exc}'
            else:
                if isinstance(payload, dict):
                    return payload
                last_error = 'response is not a JSON object'
        else:
            last_error = proc.stderr.strip() or f'curl rc={proc.returncode} http={status.strip() or None}'
        time.sleep(min(5.0, 0.5 * (2 ** attempt)))
    raise RuntimeError(last_error or 'trade page unavailable')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--outcome', action='append', default=None)
    parser.add_argument('--min-entry-price', type=float, default=None)
    parser.add_argument('--max-entry-price', type=float, default=None)
    parser.add_argument('--max-wait', type=int, default=300)
    parser.add_argument('--workers', type=int, default=24)
    parser.add_argument('--max-pages', type=int, default=100)
    parser.add_argument('--timeout', type=float, default=30.0)
    parser.add_argument('--retries', type=int, default=4)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    args = parser.parse_args()

    activity = load_activity(args.activity)
    outcomes = set(args.outcome) if args.outcome else None

    def progress(done: int, total: int, rows: int) -> None:
        if done % 50 == 0 or done == total:
            print(f'conditions {done}/{total} rows={rows}', flush=True)

    def fetch(condition: str, cursor: str | None) -> dict[str, Any]:
        return _curl_page(condition, cursor, proxy=args.proxy,
                          timeout=args.timeout, retries=args.retries)

    rows, receipt = collect_all(
        activity, outcomes=outcomes, min_entry_price=args.min_entry_price,
        max_entry_price=args.max_entry_price, max_wait=args.max_wait,
        workers=args.workers, max_pages=args.max_pages, fetch_page=fetch,
        progress_fn=progress)
    data_path, written = publish(args.out, args.receipt, rows, receipt)
    print(json.dumps({'data_path': data_path, **written}, indent=2,
                     sort_keys=True))
    if not written.get('complete'):
        raise SystemExit(2)


if __name__ == '__main__':
    main()
