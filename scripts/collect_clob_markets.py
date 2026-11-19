#!/usr/bin/env python3
"""Collect official CLOB market records for wallet activity conditions."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterable

BASE = 'https://clob.polymarket.com/markets/'
DEFAULT_PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')


def load_condition_ids(paths: Iterable[str | Path]) -> list[str]:
    conditions: set[str] = set()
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
                if row.get('type') != 'TRADE':
                    continue
                condition = str(row.get('conditionId') or '').lower()
                if condition:
                    conditions.add(condition)
    return sorted(conditions)


def _fetch_one(condition: str, fetch_fn: Callable[[str], Any], retries: int,
               sleep_fn: Callable[[float], None]) -> dict[str, Any]:
    last_error = None
    for attempt in range(int(retries)):
        try:
            market = fetch_fn(condition)
            if not isinstance(market, dict):
                raise ValueError('market response is not an object')
            if str(market.get('condition_id') or '').lower() != condition:
                raise ValueError('market condition_id does not match request')
            return {'condition_id': condition, 'ok': True, 'market': market}
        except Exception as exc:  # noqa: BLE001 - retained per-condition evidence
            last_error = f'{type(exc).__name__}: {exc}'
            if attempt + 1 < int(retries):
                sleep_fn(min(4.0, 0.4 * (2 ** attempt)))
    return {'condition_id': condition, 'ok': False, 'error': last_error}


def collect_markets(condition_ids: Iterable[str],
                    fetch_fn: Callable[[str], Any], *, workers: int,
                    retries: int,
                    sleep_fn: Callable[[float], None] = time.sleep) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ids = [str(value).lower() for value in condition_ids]
    if not ids:
        raise ValueError('at least one condition is required')
    if len(set(ids)) != len(ids):
        raise ValueError('condition ids must be unique')
    if int(workers) <= 0 or int(retries) <= 0:
        raise ValueError('workers and retries must be positive')
    with concurrent.futures.ThreadPoolExecutor(max_workers=int(workers)) as executor:
        rows = list(executor.map(
            lambda condition: _fetch_one(condition, fetch_fn, retries, sleep_fn),
            ids))
    ok_count = sum(row['ok'] is True for row in rows)
    failed_count = len(rows) - ok_count
    receipt = {
        'schema_version': 1,
        'kind': 'clob_market_snapshot',
        'condition_count': len(ids),
        'row_count': len(rows),
        'ok_count': ok_count,
        'failed_count': failed_count,
        'complete': failed_count == 0,
        'errors': [row for row in rows if row['ok'] is not True][:100],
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


def _curl_market(condition: str, *, proxy: str, timeout: float) -> dict[str, Any]:
    proc = subprocess.run(
        ['/usr/bin/curl', '-sS', '--max-time', str(timeout), '-x', proxy,
         BASE + condition], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f'curl rc={proc.returncode}')
    payload = json.loads(proc.stdout)
    if not isinstance(payload, dict):
        raise ValueError('market response is not a JSON object')
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--retries', type=int, default=4)
    parser.add_argument('--timeout', type=float, default=30.0)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    args = parser.parse_args()

    conditions = load_condition_ids(args.activity)
    rows, receipt = collect_markets(
        conditions,
        lambda condition: _curl_market(
            condition, proxy=args.proxy, timeout=args.timeout),
        workers=args.workers, retries=args.retries)
    data_path, written = publish(args.out, args.receipt, rows, receipt)
    print(json.dumps({'data_path': data_path, **written}, indent=2,
                     sort_keys=True))
    if not written.get('complete'):
        raise SystemExit(2)


if __name__ == '__main__':
    main()
