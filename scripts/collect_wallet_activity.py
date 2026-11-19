#!/usr/bin/env python3
"""Collect a Polymarket wallet's public activity into a verified local store.

The Data API uses opaque forward cursors.  This collector never invents row
offsets, follows every returned cursor exactly once, and publishes canonical
JSONL only after either cursor exhaustion or the requested start boundary is
proved.  Interrupted/capped runs are written with ``.partial`` suffixes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

BASE = 'https://data-api.polymarket.com/v2/activity'
SORT_BY = 'TIMESTAMP'
SORT_DIRECTION = 'DESC'
DEFAULT_PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
PAGE_LIMIT = 500
PAGE_RETRIES = 4
DEFAULT_MAX_PAGES = 10_000


def _normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Convert the v2 snake_case payload to the repository activity schema."""
    if not isinstance(row, dict):
        raise ValueError('activity row is not an object')
    if 'proxy_wallet' not in row:
        return dict(row)
    return {
        'proxyWallet': row.get('proxy_wallet'),
        'timestamp': row.get('timestamp'),
        'conditionId': row.get('condition_id'),
        'type': row.get('type'),
        'size': row.get('size'),
        'usdcSize': row.get('usdc_size'),
        'transactionHash': row.get('transaction_hash'),
        'price': row.get('price'),
        'asset': row.get('token_id'),
        'side': row.get('side'),
        'outcomeIndex': row.get('outcome_index'),
        'title': row.get('title', ''),
        'slug': row.get('slug', ''),
        'icon': row.get('icon', ''),
        'eventSlug': row.get('event_slug', ''),
        'outcome': row.get('outcome', ''),
        'name': row.get('name', ''),
        'pseudonym': row.get('pseudonym', ''),
        'bio': row.get('bio', ''),
        'profileImage': row.get('profile_image', ''),
        'profileImageOptimized': row.get('profile_image_optimized', ''),
    }


def _canonical_row(row: dict[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def parse_page(payload: Any, *, requested_limit: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError('activity response is not an object')
    raw_rows = payload.get('data')
    pagination = payload.get('pagination')
    if not isinstance(raw_rows, list):
        raise ValueError('activity response has no data list')
    if not isinstance(pagination, dict):
        raise ValueError('activity response pagination is not an object')
    has_more = pagination.get('has_more')
    next_cursor = pagination.get('next_cursor')
    if not isinstance(has_more, bool):
        raise ValueError('activity pagination has_more is not boolean')
    if has_more and (not isinstance(next_cursor, str) or not next_cursor):
        raise ValueError('activity pagination is missing next_cursor')
    if not has_more and next_cursor is not None:
        raise ValueError('terminal activity page has a next_cursor')
    if not raw_rows and has_more:
        raise ValueError('empty activity page claims more rows')
    limit = pagination.get('limit')
    offset = pagination.get('offset')
    if not isinstance(limit, int) or isinstance(limit, bool) or not (0 < limit <= requested_limit):
        raise ValueError('activity pagination limit is invalid')
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError('activity pagination offset is invalid')
    rows = [_normalize_row(row) for row in raw_rows]
    if len(rows) > requested_limit:
        raise ValueError('activity page exceeds requested limit')
    return rows, pagination


def collect_activity(fetch_page: Callable[[str | None], Any], *, user: str,
                     start: int | None = None, end: int | None = None,
                     page_limit: int = PAGE_LIMIT,
                     max_pages: int = DEFAULT_MAX_PAGES) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Follow cursors and return rows plus a completeness receipt."""
    user = str(user).lower()
    if not user.startswith('0x') or len(user) != 42:
        raise ValueError('user must be a 42-character hex address')
    page_limit = int(page_limit)
    max_pages = int(max_pages)
    if page_limit <= 0 or max_pages <= 0:
        raise ValueError('page_limit and max_pages must be positive')
    if start is not None and end is not None and int(start) >= int(end):
        raise ValueError('start must be less than end')

    cursor: str | None = None
    seen_cursors: set[str] = set()
    rows_by_key: dict[str, dict[str, Any]] = {}
    pages = 0
    raw_row_count = 0
    duplicates = 0
    outside_start = 0
    saw_start_boundary = False
    proof = 'page_cap'
    errors: list[str] = []

    while pages < max_pages:
        payload = fetch_page(cursor)
        page_rows, pagination = parse_page(payload, requested_limit=page_limit)
        pages += 1
        raw_row_count += len(page_rows)
        for row in page_rows:
            ts = row.get('timestamp')
            if not isinstance(ts, int) or isinstance(ts, bool):
                raise ValueError('activity row timestamp is not an integer')
            if str(row.get('proxyWallet') or '').lower() != user:
                raise ValueError('activity row belongs to a different wallet')
            if start is not None and ts < int(start):
                saw_start_boundary = True
                outside_start += 1
                continue
            if end is not None and ts > int(end):
                continue
            key = _canonical_row(row)
            if key in rows_by_key:
                duplicates += 1
                continue
            rows_by_key[key] = row

        has_more = bool(pagination['has_more'])
        next_cursor = pagination.get('next_cursor')
        if not has_more:
            proof = 'cursor_exhausted'
            break
        if saw_start_boundary:
            proof = 'start_reached'
            break
        if next_cursor in seen_cursors or next_cursor == cursor:
            raise RuntimeError(f'repeated cursor {next_cursor!r}')
        seen_cursors.add(str(next_cursor))
        cursor = str(next_cursor)

    rows = sorted(rows_by_key.values(), key=lambda row: int(row['timestamp']))
    complete = proof != 'page_cap' and not errors
    receipt = {
        'schema_version': 1,
        'kind': 'wallet_activity_cursor',
        'user': user,
        'start': start,
        'end': end,
        'page_limit': page_limit,
        'pages_fetched': pages,
        'rows_fetched': raw_row_count,
        'row_count': len(rows),
        'unique_row_count': len(rows),
        'exact_duplicate_count': duplicates,
        'rows_outside_start': outside_start,
        'oldest_ts': min((int(row['timestamp']) for row in rows), default=None),
        'newest_ts': max((int(row['timestamp']) for row in rows), default=None),
        'next_cursor': cursor,
        'next_offset_proof': proof,
        'errors': errors,
        'complete': complete,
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
    """Atomically write data, then the receipt as the commit marker."""
    out = str(out)
    canonical = bool(receipt.get('complete') and receipt_path)
    data_path = out if canonical else out + '.partial'
    receipt_target = None
    if receipt_path:
        receipt_target = str(receipt_path) if canonical else str(receipt_path) + '.partial'
    data_payload = ''.join(json.dumps(row, separators=(',', ':')) + '\n'
                           for row in rows).encode('utf-8')
    written = dict(receipt)
    written['data_path'] = os.path.basename(data_path)
    written['data_sha256'] = hashlib.sha256(data_payload).hexdigest()
    written['published'] = canonical

    data_tmp = _stage_bytes(data_path, data_payload)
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


def _curl_json(url: str, *, proxy: str, timeout: float,
               retries: int) -> dict[str, Any]:
    last_error = None
    for attempt in range(int(retries)):
        proc = subprocess.run(
            ['/usr/bin/curl', '-sS', '--max-time', str(timeout), '-x', proxy,
             '--write-out', '\n%{http_code}', url],
            capture_output=True, text=True)
        body, sep, status = proc.stdout.rpartition('\n')
        if proc.returncode == 0 and sep and status.strip().isdigit() and 200 <= int(status.strip()) < 300:
            try:
                parsed = json.loads(body)
            except Exception as exc:  # noqa: BLE001 - transport error is surfaced
                last_error = f'{type(exc).__name__}: {exc}'
            else:
                if not isinstance(parsed, dict):
                    last_error = 'response is not a JSON object'
                else:
                    return parsed
        else:
            last_error = proc.stderr.strip() or f'curl rc={proc.returncode} http={status.strip() or None}'
        time.sleep(min(8.0, 0.5 * (2 ** attempt)))
    raise RuntimeError(f'activity fetch failed: {last_error}')


def _iso_ts(value: str | None) -> int | None:
    if value is None:
        return None
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return int(parsed.timestamp())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--start', help='inclusive ISO-8601 UTC lower bound')
    parser.add_argument('--end', help='inclusive ISO-8601 UTC upper bound; default now')
    parser.add_argument('--page-limit', type=int, default=PAGE_LIMIT)
    parser.add_argument('--max-pages', type=int, default=DEFAULT_MAX_PAGES)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    parser.add_argument('--timeout', type=float, default=30.0)
    parser.add_argument('--retries', type=int, default=PAGE_RETRIES)
    args = parser.parse_args()

    start = _iso_ts(args.start)
    end = _iso_ts(args.end) if args.end else int(time.time())
    if end is None:
        raise SystemExit('invalid end')
    base_params: dict[str, Any] = {
        'user': args.user.lower(),
        'limit': args.page_limit,
        'sort_by': SORT_BY,
        'sort_direction': SORT_DIRECTION,
        'end': end,
    }
    if start is not None:
        base_params['start'] = start

    def fetch_page(cursor: str | None) -> dict[str, Any]:
        params = dict(base_params)
        if cursor:
            params['cursor'] = cursor
        return _curl_json(f'{BASE}?{urlencode(params)}', proxy=args.proxy,
                          timeout=args.timeout, retries=args.retries)

    rows, receipt = collect_activity(
        fetch_page, user=args.user, start=start, end=end,
        page_limit=args.page_limit, max_pages=args.max_pages)
    data_path, written = publish(args.out, args.receipt, rows, receipt)
    print(json.dumps({'data_path': data_path, **written}, indent=2,
                     sort_keys=True))
    if not written.get('complete'):
        raise SystemExit(2)


if __name__ == '__main__':
    main()
