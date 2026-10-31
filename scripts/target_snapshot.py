#!/usr/bin/env python3
"""Fail-closed capture of concurrent, non-atomic target-account views.

The capture runs closed/open/activity fetchers concurrently into a private
staging directory.  A snapshot directory becomes visible only after all three
outputs and all three completeness receipts pass strict validation and the
manifest is written.  Concurrency is not exchange atomicity: the sources do not
share an exchange cutoff, and this fact is recorded explicitly in the manifest.
"""
import argparse
from collections import Counter
import concurrent.futures
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

try:
    import fetch_activity_window as activity_contract
    import fetch_target_full as closed_contract
    import fetch_target_open as open_contract
except ImportError:  # pragma: no cover - direct module loading outside scripts/
    activity_contract = closed_contract = open_contract = None

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SNAPSHOT_SCHEMA_VERSION = 2
RECEIPT_SCHEMA_VERSION = 5
# Sources are timed with wall clocks and ISO timestamps have second precision.
SOURCE_ELAPSED_TOLERANCE_SECONDS = 2.0
CAPTURE_ACTIVITY_PAGES = getattr(activity_contract, 'DEFAULT_PAGES', 100)
OUTPUT_NAMES = {
    'closed': 'closed.jsonl',
    'open': 'open.jsonl',
    'activity': 'activity.jsonl',
}
TEMPORAL_CONSISTENCY = (
    'concurrent live pagination; not exchange-atomic; no common cutoff')


def _iso_utc(value):
    text = str(value)
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _stamp(iso):
    return _iso_utc(iso).replace('-', '').replace(':', '')


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_jsonl(path):
    rows = []
    with open(path) as fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except (TypeError, ValueError) as exc:
                raise ValueError(f'{path}:{lineno}: bad JSON') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            rows.append(row)
    return rows


def _number(value, field):
    if value is None:
        raise ValueError(f'{field} is missing')
    if type(value) is bool:
        raise ValueError(f'{field} is not numeric')
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{field} is not numeric') from exc
    if not math.isfinite(out):
        raise ValueError(f'{field} is not finite')
    return out


def _require_text(row, field, path):
    value = row.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f'{path}: missing or invalid {field}')
    return value


def _validate_rows(rows, path, kind, unique_assets=False,
                   unique_activity=False, allow_empty=False):
    if not rows:
        if allow_empty and kind in ('closed', 'open', 'activity'):
            return
        raise ValueError(f'{path}: empty snapshot')
    seen_assets = set()
    seen_activity = set()
    for row in rows:
        wallet = str(row.get('proxyWallet') or '').lower()
        if wallet != TARGET_WALLET:
            raise ValueError(f'{path}: wrong target wallet')
        if kind in ('closed', 'open'):
            _require_text(row, 'asset', path)
            _require_text(row, 'conditionId', path)
            _require_text(row, 'outcome', path)
            for field in ('avgPrice', 'totalBought', 'realizedPnl', 'curPrice'):
                _number(row.get(field), f'{kind}.{field}')
            if kind == 'open':
                for field in ('cashPnl', 'initialValue', 'currentValue', 'size'):
                    _number(row.get(field), f'open.{field}')
            if unique_assets:
                asset = row['asset']
                if asset in seen_assets:
                    raise ValueError(f'{path}: duplicate asset {asset}')
                seen_assets.add(asset)
        elif kind == 'activity':
            _require_text(row, 'transactionHash', path)
            _require_text(row, 'type', path)
            for field in ('timestamp', 'size', 'price', 'usdcSize'):
                _number(row.get(field), f'activity.{field}')
            for field in ('asset', 'side', 'outcome'):
                if field not in row:
                    raise ValueError(f'{path}: missing activity field {field}')
            # The activity API can legitimately expose two identical-looking
            # fills.  Cross-page duplication is detected by the fetcher; the
            # manifest must not silently collapse legitimate same-page rows.
            if unique_activity:
                key = (
                    row.get('transactionHash'), row.get('timestamp'),
                    row.get('type'), row.get('asset'), row.get('size'),
                    row.get('price'),
                )
                if key in seen_activity:
                    raise ValueError(f'{path}: duplicate activity row')
                seen_activity.add(key)
        else:
            raise ValueError(f'{path}: unknown endpoint kind {kind!r}')


def receipt_expectations(end_iso, window_hours=24.0):
    """Return the immutable query contract used by the three fetchers."""
    if closed_contract is None or open_contract is None or activity_contract is None:
        raise RuntimeError('fetcher contracts are unavailable')
    if type(window_hours) is bool:
        raise ValueError('window_hours must be a positive finite number')
    try:
        hours = float(window_hours)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('window_hours must be a positive finite number') from exc
    if not math.isfinite(hours) or hours <= 0:
        raise ValueError('window_hours must be a positive finite number')
    end = int(dt.datetime.strptime(
        _iso_utc(end_iso), '%Y-%m-%dT%H:%M:%SZ').replace(
            tzinfo=dt.timezone.utc).timestamp())
    floor = end - int(hours * 3600)
    return {
        'closed': {
            'kind': closed_contract.KIND,
            'schema_version': RECEIPT_SCHEMA_VERSION,
            'max_offset': int(closed_contract.DEFAULT_MAX_OFFSET),
            'limit': int(closed_contract.LIMIT),
            'terminal_confirm_pages': int(closed_contract.TERMINAL_CONFIRM_PAGES),
            'empty_confirmations': int(closed_contract.EMPTY_CONFIRMATIONS),
            'max_retries': 5,
        },
        'open': {
            'kind': open_contract.KIND,
            'schema_version': RECEIPT_SCHEMA_VERSION,
            'sorts': list(open_contract.SORTS),
            'proof_sort': open_contract.PROOF_SORT,
            'page_limit': int(open_contract.PAGE_LIMIT),
            'cap_rows': int(open_contract.CAP_ROWS),
            'empty_confirmations': int(open_contract.EMPTY_CONFIRMATIONS),
            'page_retries': int(open_contract.MAX_PAGE_RETRIES),
        },
        'activity': {
            'kind': activity_contract.KIND,
            'schema_version': RECEIPT_SCHEMA_VERSION,
            'end': end,
            'floor': floor,
            'pages_requested': int(CAPTURE_ACTIVITY_PAGES),
            'page_limit': int(activity_contract.PAGE_LIMIT),
            'empty_confirmations': int(activity_contract.EMPTY_CONFIRMATIONS),
            'page_retries': int(activity_contract.PAGE_RETRIES),
            'sort_by': activity_contract.SORT_BY,
            'sort_direction': activity_contract.SORT_DIRECTION,
        },
    }


def _exact_keys(obj, keys, label):
    if not isinstance(obj, dict):
        raise ValueError(f'{label} must be an object')
    missing = sorted(set(keys) - set(obj))
    extra = sorted(set(obj) - set(keys))
    if missing or extra:
        raise ValueError(
            f'{label} fields mismatch: missing={missing} extra={extra}')


def _int(value, label):
    if type(value) is not int:
        raise ValueError(f'{label} must be an integer')
    return value


def _bool(value, label):
    if type(value) is not bool:
        raise ValueError(f'{label} must be a boolean')
    return value


def _list(value, label):
    if not isinstance(value, list):
        raise ValueError(f'{label} must be a list')
    return value


def _nonnegative_int(value, label):
    out = _int(value, label)
    if out < 0:
        raise ValueError(f'{label} must be non-negative')
    return out


def _int_list(value, label, sorted_unique=False):
    values = _list(value, label)
    out = [_int(item, label) for item in values]
    if any(item < 0 for item in out):
        raise ValueError(f'{label} must contain non-negative integers')
    if sorted_unique and out != sorted(set(out)):
        raise ValueError(f'{label} must be sorted and unique')
    return out


def _sha256_field(value, label):
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError(f'{label} must be a SHA-256 hex digest')
    try:
        int(value, 16)
    except ValueError as exc:
        raise ValueError(f'{label} must be a SHA-256 hex digest') from exc
    return value


def _asset_sha256(assets):
    payload = '\n'.join(sorted(str(asset) for asset in assets)).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _activity_key_text(key):
    return json.dumps(key, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'))


def _common_receipt(receipt, expected, data_path, data_sha):
    if receipt.get('schema_version') != expected['schema_version']:
        raise ValueError(
            f'receipt schema_version mismatch: {receipt.get("schema_version")} '
            f'!= {expected["schema_version"]}')
    if receipt.get('kind') != expected['kind']:
        raise ValueError(
            f'receipt kind mismatch: {receipt.get("kind")} != {expected["kind"]}')
    if receipt.get('data_path') != os.path.basename(data_path):
        raise ValueError(
            f'receipt data_path mismatch: {receipt.get("data_path")} != '
            f'{os.path.basename(data_path)}')
    if receipt.get('data_sha256') != data_sha:
        raise ValueError('receipt data_sha256 mismatch')
    if receipt.get('published') is not True:
        raise ValueError('receipt published must be true')
    if receipt.get('complete') is not True:
        raise ValueError('receipt complete must be true')


def _unique_asset_rows(data_rows, label):
    by_asset = {}
    for row in data_rows:
        asset = row.get('asset') if isinstance(row, dict) else None
        if not isinstance(asset, str) or not asset:
            raise ValueError(f'{label} data rows contain an invalid asset')
        if asset in by_asset:
            raise ValueError(f'{label} data rows contain duplicate asset {asset}')
        by_asset[asset] = row
    return by_asset


def _validate_closed_receipt(receipt, expected, data_rows, data_path, data_sha,
                             require_fresh=False):
    keys = (
        'schema_version', 'kind', 'max_offset', 'limit', 'pages_requested',
        'pages_fetched', 'pages_nonempty', 'pages_empty', 'pages_retried',
        'retry_requests', 'page_offsets', 'page_sizes', 'page_asset_ids',
        'page_hashes', 'page_hashes_sha256', 'terminal_requests',
        'continuation_page_offsets', 'continuation_page_sizes',
        'continuation_page_asset_ids', 'continuation_page_hashes',
        'continuation_pages', 'continuation_pages_sha256', 'offset_evidence',
        'fixed_boundary_probe_offsets', 'fixed_boundary_probe_requests',
        'fixed_boundary_probe_confirmations',
        'continuation_probe_offsets', 'continuation_probe_requests',
        'continuation_probe_confirmations',
        'terminal_confirmations',
        'terminal_offset_requests', 'terminal_offset_confirmations',
        'empty_confirmations', 'terminal_confirm_pages', 'max_retries',
        'initial_failures',
        'recovered_failures', 'recovered_empty_failures',
        'ignored_far_tail_recovered_empty_failures', 'unresolved_failures',
        'rows_fetched', 'unique_rows', 'published_rows',
        'fresh_rows_fetched', 'existing_rows', 'new_assets', 'last_page',
        'empty_history', 'short_page_offsets',
        'continuation_short_page_offsets',
        'nonterminal_short_page_offsets', 'duplicate_assets',
        'duplicate_asset_offsets', 'cross_page_duplicate_assets',
        'cross_page_duplicate_offsets', 'oversized_page_offsets', 'holes',
        'hole_count', 'terminal_offsets', 'terminal_verified', 'errors',
        'complete', 'data_path', 'data_sha256', 'published',
    )
    _exact_keys(receipt, keys, 'closed receipt')
    _common_receipt(receipt, expected, data_path, data_sha)
    max_offset = _int(receipt['max_offset'], 'closed.max_offset')
    limit = _int(receipt['limit'], 'closed.limit')
    if max_offset != expected['max_offset']:
        raise ValueError('closed max_offset mismatch')
    if limit != expected['limit'] or limit <= 0:
        raise ValueError('closed limit mismatch')
    expected_pages = (max_offset + limit - 1) // limit
    pages_requested = _nonnegative_int(
        receipt['pages_requested'], 'closed.pages_requested')
    pages_fetched = _nonnegative_int(
        receipt['pages_fetched'], 'closed.pages_fetched')
    pages_nonempty = _nonnegative_int(
        receipt['pages_nonempty'], 'closed.pages_nonempty')
    pages_empty = _nonnegative_int(
        receipt['pages_empty'], 'closed.pages_empty')
    pages_retried = _nonnegative_int(
        receipt['pages_retried'], 'closed.pages_retried')
    retry_requests = _nonnegative_int(
        receipt['retry_requests'], 'closed.retry_requests')
    terminal_requests = _nonnegative_int(
        receipt['terminal_requests'], 'closed.terminal_requests')
    terminal_confirmations = _nonnegative_int(
        receipt['terminal_confirmations'], 'closed.terminal_confirmations')
    empty_confirmations = _nonnegative_int(
        receipt['empty_confirmations'], 'closed.empty_confirmations')
    terminal_confirm_pages = _nonnegative_int(
        receipt['terminal_confirm_pages'], 'closed.terminal_confirm_pages')
    max_retries = _nonnegative_int(
        receipt['max_retries'], 'closed.max_retries')
    rows_fetched = _nonnegative_int(
        receipt['rows_fetched'], 'closed.rows_fetched')
    unique_rows = _nonnegative_int(
        receipt['unique_rows'], 'closed.unique_rows')
    published_rows = _nonnegative_int(
        receipt['published_rows'], 'closed.published_rows')
    fresh_rows_fetched = _nonnegative_int(
        receipt['fresh_rows_fetched'], 'closed.fresh_rows_fetched')
    existing_rows = _nonnegative_int(
        receipt['existing_rows'], 'closed.existing_rows')
    new_assets = _nonnegative_int(receipt['new_assets'], 'closed.new_assets')
    hole_count = _nonnegative_int(receipt['hole_count'], 'closed.hole_count')
    duplicate_assets = _nonnegative_int(
        receipt['duplicate_assets'], 'closed.duplicate_assets')
    cross_page_duplicates = _nonnegative_int(
        receipt['cross_page_duplicate_assets'],
        'closed.cross_page_duplicate_assets')

    if pages_requested != expected_pages:
        raise ValueError('closed pages_requested mismatch')
    if empty_confirmations <= 0 or terminal_confirm_pages <= 0:
        raise ValueError('closed confirmation configuration must be positive')
    if empty_confirmations != expected['empty_confirmations']:
        raise ValueError('closed empty_confirmations mismatch')
    if terminal_confirm_pages != expected['terminal_confirm_pages']:
        raise ValueError('closed terminal_confirm_pages mismatch')
    if max_retries <= 0 or max_retries != expected['max_retries']:
        raise ValueError('closed max_retries mismatch')
    expected_terminal_confirmations = empty_confirmations * terminal_confirm_pages
    if terminal_requests != expected_terminal_confirmations:
        raise ValueError('closed terminal_requests accounting mismatch')
    if terminal_confirmations != expected_terminal_confirmations:
        raise ValueError('closed terminal_confirmations accounting mismatch')
    if pages_fetched != pages_requested + retry_requests + terminal_requests:
        raise ValueError('closed pages_fetched accounting mismatch')
    if pages_retried != retry_requests:
        raise ValueError('closed pages_retried/retry_requests mismatch')

    page_offsets = _int_list(receipt['page_offsets'], 'closed.page_offsets')
    page_sizes = _int_list(receipt['page_sizes'], 'closed.page_sizes')
    page_asset_ids = _list(receipt['page_asset_ids'], 'closed.page_asset_ids')
    page_hashes = _list(receipt['page_hashes'], 'closed.page_hashes')
    if page_offsets != list(range(0, max_offset, limit)):
        raise ValueError('closed page_offsets do not cover the fixed range')
    if (len(page_sizes) != pages_requested or
            len(page_asset_ids) != pages_requested or
            len(page_hashes) != pages_requested):
        raise ValueError('closed page metadata length mismatch')
    for size in page_sizes:
        if size < 0 or size > limit:
            raise ValueError('closed page size is out of range')
    for value in page_hashes:
        _sha256_field(value, 'closed.page_hash')
    page_hashes_sha256 = _sha256_field(
        receipt['page_hashes_sha256'], 'closed.page_hashes_sha256')
    expected_hashes_sha = hashlib.sha256(
        '\n'.join(page_hashes).encode('utf-8')).hexdigest()
    if page_hashes_sha256 != expected_hashes_sha:
        raise ValueError('closed page hash chain mismatch')
    empty_page_hash = closed_contract._page_sha256([])
    flattened_assets = []
    for size, asset_ids, page_hash in zip(
            page_sizes, page_asset_ids, page_hashes):
        if not isinstance(asset_ids, list):
            raise ValueError('closed page_asset_ids entries must be lists')
        if (any(not isinstance(asset, str) or not asset for asset in asset_ids) or
                asset_ids != sorted(set(asset_ids))):
            raise ValueError('closed page_asset_ids must be sorted unique text')
        if len(asset_ids) != size:
            raise ValueError('closed page_asset_ids do not match page sizes')
        if size == 0 and page_hash != empty_page_hash:
            raise ValueError('closed empty page hash mismatch')
        flattened_assets.extend(asset_ids)
    nonempty_fixed_offsets = [
        off for off, size in zip(page_offsets, page_sizes) if size > 0]
    if nonempty_fixed_offsets:
        last_nonempty = max(nonempty_fixed_offsets)
        computed_holes = [
            off for off, size in zip(page_offsets, page_sizes)
            if off < last_nonempty and size == 0]
        if computed_holes:
            raise ValueError(
                'closed receipt contains an interior empty page before later rows')
    if len(flattened_assets) != len(set(flattened_assets)):
        raise ValueError('closed page_asset_ids contain duplicate assets across pages')

    continuation_page_offsets = _int_list(
        receipt['continuation_page_offsets'],
        'closed.continuation_page_offsets', sorted_unique=True)
    continuation_page_sizes = _int_list(
        receipt['continuation_page_sizes'],
        'closed.continuation_page_sizes')
    continuation_page_asset_ids = _list(
        receipt['continuation_page_asset_ids'],
        'closed.continuation_page_asset_ids')
    continuation_page_hashes = _list(
        receipt['continuation_page_hashes'],
        'closed.continuation_page_hashes')
    continuation_pages = _list(
        receipt['continuation_pages'], 'closed.continuation_pages')
    continuation_length = len(continuation_page_offsets)
    if (len(continuation_page_sizes) != continuation_length or
            len(continuation_page_asset_ids) != continuation_length or
            len(continuation_page_hashes) != continuation_length or
            len(continuation_pages) != continuation_length):
        raise ValueError('closed continuation page metadata length mismatch')
    if set(continuation_page_offsets) & set(page_offsets):
        raise ValueError('closed continuation offsets overlap the fixed scan')
    recorded_continuation_records = []
    continuation_flattened_assets = []
    for index, (offset, size, asset_ids, page_hash, record) in enumerate(zip(
            continuation_page_offsets, continuation_page_sizes,
            continuation_page_asset_ids, continuation_page_hashes,
            continuation_pages)):
        _exact_keys(
            record, ('offset', 'size', 'asset_ids', 'sha256'),
            f'closed.continuation_pages[{index}]')
        if (_int(record['offset'], 'closed.continuation.offset') != offset or
                _int(record['size'], 'closed.continuation.size') != size or
                record['asset_ids'] != asset_ids or
                record['sha256'] != page_hash):
            raise ValueError('closed continuation page arrays do not match records')
        if size <= 0 or size > limit:
            raise ValueError('closed continuation page size is out of range')
        if (not isinstance(asset_ids, list) or
                any(not isinstance(asset, str) or not asset for asset in asset_ids) or
                asset_ids != sorted(set(asset_ids)) or len(asset_ids) != size):
            raise ValueError('closed continuation asset IDs are invalid')
        _sha256_field(page_hash, 'closed.continuation.page_hash')
        continuation_flattened_assets.extend(asset_ids)
        recorded_continuation_records.append(dict(
            offset=offset, size=size, asset_ids=asset_ids, sha256=page_hash))
    if len(continuation_flattened_assets) != len(set(continuation_flattened_assets)):
        raise ValueError('closed continuation pages contain duplicate assets')
    if set(flattened_assets) & set(continuation_flattened_assets):
        raise ValueError('closed continuation assets duplicate fixed-scan assets')
    continuation_pages_sha256 = _sha256_field(
        receipt['continuation_pages_sha256'],
        'closed.continuation_pages_sha256')
    expected_continuation_sha = hashlib.sha256(
        json.dumps(recorded_continuation_records, ensure_ascii=False,
                   sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()
    if continuation_pages_sha256 != expected_continuation_sha:
        raise ValueError('closed continuation page hash chain mismatch')

    fixed_boundary_probe_offsets = _int_list(
        receipt['fixed_boundary_probe_offsets'],
        'closed.fixed_boundary_probe_offsets', sorted_unique=True)
    fixed_boundary_probe_requests = _int_list(
        receipt['fixed_boundary_probe_requests'],
        'closed.fixed_boundary_probe_requests')
    fixed_boundary_probe_confirmations = _int_list(
        receipt['fixed_boundary_probe_confirmations'],
        'closed.fixed_boundary_probe_confirmations')
    if (len(fixed_boundary_probe_requests) !=
            len(fixed_boundary_probe_offsets) or
            len(fixed_boundary_probe_confirmations) !=
            len(fixed_boundary_probe_offsets)):
        raise ValueError('closed fixed-boundary evidence length mismatch')
    for requests, confirmations in zip(
            fixed_boundary_probe_requests,
            fixed_boundary_probe_confirmations):
        if requests <= 0 or confirmations > requests:
            raise ValueError('closed fixed-boundary evidence is impossible')

    continuation_probe_offsets = _int_list(
        receipt['continuation_probe_offsets'],
        'closed.continuation_probe_offsets', sorted_unique=True)
    continuation_probe_requests = _int_list(
        receipt['continuation_probe_requests'],
        'closed.continuation_probe_requests')
    continuation_probe_confirmations = _int_list(
        receipt['continuation_probe_confirmations'],
        'closed.continuation_probe_confirmations')
    if (len(continuation_probe_requests) != len(continuation_probe_offsets) or
            len(continuation_probe_confirmations) !=
            len(continuation_probe_offsets)):
        raise ValueError('closed continuation-probe evidence length mismatch')
    for requests, confirmations in zip(
            continuation_probe_requests,
            continuation_probe_confirmations):
        if requests <= 0 or confirmations > requests:
            raise ValueError('closed continuation-probe evidence is impossible')

    by_asset = _unique_asset_rows(data_rows, 'closed')
    all_page_assets = flattened_assets + continuation_flattened_assets
    missing_assets = set(all_page_assets) - set(by_asset)
    if missing_assets:
        raise ValueError(
            f'closed page hashes cannot be bound to data rows: missing assets '
            f'{sorted(missing_assets)[:10]}')
    for asset_ids, page_hash in zip(page_asset_ids, page_hashes):
        actual_page_rows = [by_asset[asset] for asset in asset_ids]
        if closed_contract._page_sha256(actual_page_rows) != page_hash:
            raise ValueError(
                'closed page hash does not match the represented data rows')
    for asset_ids, page_hash in zip(
            continuation_page_asset_ids, continuation_page_hashes):
        actual_page_rows = [by_asset[asset] for asset in asset_ids]
        if closed_contract._page_sha256(actual_page_rows) != page_hash:
            raise ValueError(
                'closed continuation hash does not match the represented data rows')

    computed_nonempty = sum(1 for size in page_sizes if size > 0)
    if pages_nonempty != computed_nonempty:
        raise ValueError('closed pages_nonempty mismatch')
    if pages_empty != pages_requested - computed_nonempty:
        raise ValueError('closed pages_empty mismatch')
    page_size_by_offset = {
        off: size for off, size in zip(page_offsets, page_sizes) if size > 0}
    page_size_by_offset.update({
        off: size for off, size in zip(continuation_page_offsets,
                                       continuation_page_sizes)
        if size > 0})
    required_continuation_probes = set()
    pending_short_pages = sorted(page_size_by_offset.items())
    processed_short_pages = set()
    while pending_short_pages:
        off, size = pending_short_pages.pop(0)
        if off in processed_short_pages or not (0 < size < limit):
            continue
        processed_short_pages.add(off)
        next_off = off + size
        next_boundary = ((off // limit) + 1) * limit
        if next_off >= next_boundary:
            continue
        required_continuation_probes.add(next_off)
        if next_off in page_size_by_offset:
            pending_short_pages.append((next_off, page_size_by_offset[next_off]))
    if set(continuation_page_offsets) - required_continuation_probes:
        raise ValueError(
            'closed continuation offsets are not anchored to short pages')
    if set(continuation_probe_offsets) != required_continuation_probes:
        raise ValueError(
            'closed short pages lack complete continuation-probe evidence')
    continuation_page_set = set(continuation_page_offsets)
    for off, requests, confirmations in zip(
            continuation_probe_offsets, continuation_probe_requests,
            continuation_probe_confirmations):
        if off in continuation_page_set:
            if requests != confirmations + 1:
                raise ValueError(
                    'closed non-empty continuation probe evidence mismatch')
        elif requests != empty_confirmations or confirmations != empty_confirmations:
            raise ValueError(
                'closed empty continuation probe lacks full confirmation')
    if page_size_by_offset:
        last = max(page_size_by_offset)
        last_size = page_size_by_offset[last]
    else:
        last = None
        last_size = None
    reported_last = receipt['last_page']
    if reported_last is not None:
        reported_last = _nonnegative_int(reported_last, 'closed.last_page')
    if reported_last != last:
        raise ValueError('closed last_page mismatch')
    if _bool(receipt['empty_history'], 'closed.empty_history') != (last is None):
        raise ValueError('closed empty_history mismatch')

    if last is None:
        expected_terminal = page_offsets[:terminal_confirm_pages]
    else:
        terminal_start = last + last_size
        expected_terminal = [
            terminal_start + limit * step
            for step in range(terminal_confirm_pages)
        ]
        if terminal_start + limit * (terminal_confirm_pages - 1) >= max_offset:
            raise ValueError('closed last_page is too close to max_offset')
    terminal_offsets = _int_list(
        receipt['terminal_offsets'], 'closed.terminal_offsets')
    if terminal_offsets != expected_terminal:
        raise ValueError('closed terminal_offsets mismatch')
    if any(off >= max_offset for off in terminal_offsets):
        raise ValueError('closed terminal pages exceed max_offset')
    terminal_offset_requests = _int_list(
        receipt['terminal_offset_requests'],
        'closed.terminal_offset_requests')
    terminal_offset_confirmations = _int_list(
        receipt['terminal_offset_confirmations'],
        'closed.terminal_offset_confirmations')
    if terminal_offset_requests != [empty_confirmations] * terminal_confirm_pages:
        raise ValueError('closed terminal offset request counts mismatch')
    if terminal_offset_confirmations != [empty_confirmations] * terminal_confirm_pages:
        raise ValueError('closed terminal offset confirmations mismatch')
    if _bool(receipt['terminal_verified'], 'closed.terminal_verified') is not True:
        raise ValueError('closed terminal pages were not verified')

    offset_evidence = _list(receipt['offset_evidence'], 'closed.offset_evidence')
    evidence_records = {}
    evidence_order = []
    for index, record in enumerate(offset_evidence):
        label = f'closed.offset_evidence[{index}]'
        _exact_keys(
            record,
            ('offset', 'initial_requests', 'retry_requests',
             'terminal_probe_requests', 'terminal_confirmations',
             'empty_responses', 'requests'),
            label)
        offset = _nonnegative_int(record['offset'], f'{label}.offset')
        initial = _nonnegative_int(
            record['initial_requests'], f'{label}.initial_requests')
        retried = _nonnegative_int(
            record['retry_requests'], f'{label}.retry_requests')
        terminal_probe = _nonnegative_int(
            record['terminal_probe_requests'],
            f'{label}.terminal_probe_requests')
        terminal_confirmed = _nonnegative_int(
            record['terminal_confirmations'],
            f'{label}.terminal_confirmations')
        empty_responses = _nonnegative_int(
            record['empty_responses'], f'{label}.empty_responses')
        requests = _nonnegative_int(record['requests'], f'{label}.requests')
        if offset in evidence_records:
            raise ValueError('closed offset evidence contains duplicate offsets')
        if requests != initial + retried + terminal_probe:
            raise ValueError('closed offset evidence request components mismatch')
        if terminal_confirmed > empty_responses:
            raise ValueError('closed offset evidence confirmation count mismatch')
        if empty_responses > requests:
            raise ValueError('closed offset evidence empty responses exceed requests')
        evidence_order.append(offset)
        evidence_records[offset] = dict(
            offset=offset, initial_requests=initial, retry_requests=retried,
            terminal_probe_requests=terminal_probe,
            terminal_confirmations=terminal_confirmed,
            empty_responses=empty_responses, requests=requests)
    if evidence_order != sorted(set(evidence_order)):
        raise ValueError('closed offset evidence must be sorted and unique')
    required_evidence_offsets = (
        set(page_offsets) | set(continuation_page_offsets) |
        set(terminal_offsets) | set(continuation_probe_offsets))
    if set(evidence_records) != required_evidence_offsets:
        raise ValueError('closed offset evidence does not cover all requests')
    expected_fixed_boundaries = sorted({
        ((off // limit) + 1) * limit
        for off, size in zip(page_offsets, page_sizes)
        if 0 < size < limit
    } | {
        ((off // limit) + 1) * limit
        for off, size in zip(continuation_page_offsets,
                             continuation_page_sizes)
        if 0 < size < limit
    })
    if fixed_boundary_probe_offsets != expected_fixed_boundaries:
        raise ValueError('closed fixed-boundary coverage mismatch')
    for index, boundary in enumerate(fixed_boundary_probe_offsets):
        if boundary not in page_offsets:
            raise ValueError('closed fixed-boundary probe is not page-aligned')
        record = evidence_records[boundary]
        boundary_requests = fixed_boundary_probe_requests[index]
        boundary_confirmations = fixed_boundary_probe_confirmations[index]
        if (record['retry_requests'] < boundary_requests or
                record['empty_responses'] < boundary_confirmations):
            raise ValueError(
                'closed fixed-boundary evidence is not bound to offset evidence')
        page_size = page_sizes[page_offsets.index(boundary)]
        if page_size == 0:
            if (boundary_requests != empty_confirmations or
                    boundary_confirmations != empty_confirmations):
                raise ValueError(
                    'closed empty fixed boundary lacks confirmation proof')
        elif boundary_confirmations >= boundary_requests:
            raise ValueError(
                'closed non-empty fixed boundary has no non-empty response')
    for index, off in enumerate(continuation_probe_offsets):
        record = evidence_records[off]
        probe_requests = continuation_probe_requests[index]
        probe_confirmations = continuation_probe_confirmations[index]
        if (record['retry_requests'] < probe_requests or
                record['empty_responses'] < probe_confirmations):
            raise ValueError(
                'closed continuation-probe evidence is not bound to offset evidence')
    nonempty_page_offsets = {
        off for off, size in zip(page_offsets, page_sizes) if size > 0}
    nonempty_page_offsets.update(
        off for off, size in zip(continuation_page_offsets,
                                 continuation_page_sizes)
        if size > 0)
    for off in sorted(nonempty_page_offsets):
        if evidence_records[off]['requests'] <= 0:
            raise ValueError(
                'closed non-empty page lacks request evidence')
        if (evidence_records[off]['empty_responses'] >=
                evidence_records[off]['requests']):
            raise ValueError(
                'closed non-empty page has no non-empty response')
    for offset, record in evidence_records.items():
        expected_initial = 1 if offset in page_offsets else 0
        if record['initial_requests'] != expected_initial:
            raise ValueError('closed offset evidence initial request mismatch')
        if offset not in terminal_offsets and (
                record['terminal_probe_requests'] or
                record['terminal_confirmations']):
            raise ValueError('closed non-terminal offset has terminal evidence')
    if sum(record['requests'] for record in evidence_records.values()) != pages_fetched:
        raise ValueError('closed offset evidence pages_fetched mismatch')
    if sum(record['retry_requests'] for record in evidence_records.values()) != retry_requests:
        raise ValueError('closed offset evidence retry count mismatch')
    if sum(record['terminal_probe_requests'] for record in evidence_records.values()) != terminal_requests:
        raise ValueError('closed offset evidence terminal request count mismatch')
    if sum(record['terminal_confirmations'] for record in evidence_records.values()) != terminal_confirmations:
        raise ValueError('closed offset evidence confirmation count mismatch')
    if [evidence_records[off]['terminal_probe_requests']
            for off in terminal_offsets] != terminal_offset_requests:
        raise ValueError('closed terminal offset requests do not match evidence')
    if [evidence_records[off]['terminal_confirmations']
            for off in terminal_offsets] != terminal_offset_confirmations:
        raise ValueError('closed terminal confirmations do not match evidence')

    expected_short = [
        off for off, size in zip(page_offsets, page_sizes)
        if 0 < size < limit
    ]
    short_offsets = _int_list(
        receipt['short_page_offsets'], 'closed.short_page_offsets')
    if short_offsets != expected_short:
        raise ValueError('closed short_page_offsets mismatch')
    expected_nonterminal_short = [
        off for off in expected_short
        if ((off // limit) + 1) * limit not in fixed_boundary_probe_offsets]
    nonterminal_short = _int_list(
        receipt['nonterminal_short_page_offsets'],
        'closed.nonterminal_short_page_offsets')
    if nonterminal_short != expected_nonterminal_short or nonterminal_short:
        raise ValueError('closed non-terminal short pages remain')
    expected_continuation_short = [
        off for off, size in zip(continuation_page_offsets,
                                 continuation_page_sizes)
        if 0 < size < limit]
    continuation_short = _int_list(
        receipt['continuation_short_page_offsets'],
        'closed.continuation_short_page_offsets')
    if continuation_short != expected_continuation_short:
        raise ValueError('closed continuation short-page offsets mismatch')

    duplicate_offsets = _int_list(
        receipt['duplicate_asset_offsets'],
        'closed.duplicate_asset_offsets', sorted_unique=True)
    cross_duplicate_offsets = _int_list(
        receipt['cross_page_duplicate_offsets'],
        'closed.cross_page_duplicate_offsets', sorted_unique=True)
    oversized_offsets = _int_list(
        receipt['oversized_page_offsets'], 'closed.oversized_page_offsets')
    if (duplicate_assets or duplicate_offsets or cross_page_duplicates or
            cross_duplicate_offsets or oversized_offsets):
        raise ValueError('closed complete receipt contains page integrity failures')

    initial_failures = _int_list(
        receipt['initial_failures'], 'closed.initial_failures', sorted_unique=True)
    recovered_failures = _int_list(
        receipt['recovered_failures'], 'closed.recovered_failures',
        sorted_unique=True)
    recovered_empty_failures = _int_list(
        receipt['recovered_empty_failures'],
        'closed.recovered_empty_failures', sorted_unique=True)
    ignored_far_tail = _int_list(
        receipt['ignored_far_tail_recovered_empty_failures'],
        'closed.ignored_far_tail_recovered_empty_failures', sorted_unique=True)
    unresolved_failures = _int_list(
        receipt['unresolved_failures'], 'closed.unresolved_failures',
        sorted_unique=True)
    holes = _int_list(receipt['holes'], 'closed.holes', sorted_unique=True)
    errors = _list(receipt['errors'], 'closed.errors')
    valid_offsets = set(page_offsets)
    if not set(initial_failures) <= valid_offsets:
        raise ValueError('closed initial_failures are outside the scan')
    if not set(recovered_failures) <= set(initial_failures):
        raise ValueError('closed recovered_failures are not initial failures')
    if not set(recovered_empty_failures) <= set(recovered_failures):
        raise ValueError(
            'closed recovered_empty_failures are not recovered failures')
    if recovered_empty_failures:
        raise ValueError(
            'closed recovered-empty failure lacks full empty confirmation')
    for off in sorted(set(initial_failures) | set(recovered_failures)):
        if evidence_records[off]['retry_requests'] <= 0:
            raise ValueError(
                'closed initial/recovered failure offset lacks retry evidence')
    if retry_requests < len(initial_failures):
        raise ValueError('closed retry_requests do not cover initial_failures')
    retried_offsets = {
        off for off, record in evidence_records.items()
        if record['retry_requests'] > 0}
    allowed_retry_offsets = (
        set(initial_failures) | nonempty_page_offsets |
        set(fixed_boundary_probe_offsets) | set(continuation_probe_offsets))
    if retried_offsets - allowed_retry_offsets:
        raise ValueError('closed retry evidence appears on unrelated offsets')
    initial_unrecovered = set(initial_failures) - set(recovered_failures)
    if not initial_unrecovered <= set(terminal_offsets):
        raise ValueError('closed initial failures were not recovered or confirmed')
    if ignored_far_tail:
        raise ValueError(
            'closed recovered-empty failure cannot be ignored without confirmation')
    if unresolved_failures:
        raise ValueError('closed receipt has unresolved_failures')
    if holes or hole_count != 0:
        raise ValueError('closed receipt has pagination holes')
    if errors:
        raise ValueError('closed receipt errors are non-empty')

    if not (rows_fetched == unique_rows == published_rows == len(data_rows)):
        raise ValueError('closed published row counts do not match the output data')
    expected_fresh_rows = sum(page_sizes) + sum(continuation_page_sizes)
    if (fresh_rows_fetched != expected_fresh_rows or
            fresh_rows_fetched != len(all_page_assets)):
        raise ValueError('closed fresh_rows_fetched does not match page sizes')
    if existing_rows + new_assets != published_rows:
        raise ValueError('closed existing/new asset counts do not match published rows')
    if new_assets > fresh_rows_fetched or new_assets > published_rows:
        raise ValueError('closed new_assets count is inconsistent')
    if last is None and data_rows:
        raise ValueError('closed empty history has non-empty data')
    if require_fresh:
        if existing_rows != 0:
            raise ValueError('fresh closed receipt must have existing_rows=0')
        if fresh_rows_fetched != published_rows or new_assets != published_rows:
            raise ValueError('fresh closed receipt row counts do not cover the output')
        uncovered_assets = set(by_asset) - set(all_page_assets)
        if uncovered_assets:
            raise ValueError(
                f'fresh closed data has uncovered assets: '
                f'{sorted(uncovered_assets)[:10]}')

def _validate_open_direction(dstats, label, page_limit, cap_rows,
                             empty_confirmations, sort_unique, sort_asset_sha):
    direction_keys = (
        'unique_rows', 'asset_ids', 'asset_sha256', 'rows_fetched', 'pages_fetched',
        'logical_pages', 'retry_requests', 'terminal_confirmations',
        'terminal_confirmation_offsets',
        'empty_responses', 'page_offsets', 'page_sizes', 'empty_retries',
        'offset_evidence',
        'duplicate_assets',
        'terminal', 'cap_hit', 'max_rows_hit', 'failed_offsets', 'errors',
    )
    _exact_keys(dstats, direction_keys, label)
    unique_rows = _nonnegative_int(dstats['unique_rows'], f'{label}.unique_rows')
    asset_ids = _list(dstats['asset_ids'], f'{label}.asset_ids')
    if (any(not isinstance(asset, str) or not asset for asset in asset_ids) or
            asset_ids != sorted(set(asset_ids))):
        raise ValueError(f'{label}.asset_ids must be sorted unique text')
    rows_fetched = _nonnegative_int(dstats['rows_fetched'], f'{label}.rows_fetched')
    pages_fetched = _nonnegative_int(
        dstats['pages_fetched'], f'{label}.pages_fetched')
    logical_pages = _nonnegative_int(
        dstats['logical_pages'], f'{label}.logical_pages')
    retry_requests = _nonnegative_int(
        dstats['retry_requests'], f'{label}.retry_requests')
    terminal_confirmations = _nonnegative_int(
        dstats['terminal_confirmations'], f'{label}.terminal_confirmations')
    empty_responses = _nonnegative_int(
        dstats['empty_responses'], f'{label}.empty_responses')
    empty_retries = _nonnegative_int(
        dstats['empty_retries'], f'{label}.empty_retries')
    duplicate_assets = _nonnegative_int(
        dstats['duplicate_assets'], f'{label}.duplicate_assets')
    page_offsets = _int_list(dstats['page_offsets'], f'{label}.page_offsets')
    page_sizes = _int_list(dstats['page_sizes'], f'{label}.page_sizes')
    offset_evidence = _list(dstats['offset_evidence'], f'{label}.offset_evidence')
    terminal_offsets = _int_list(
        dstats['terminal_confirmation_offsets'],
        f'{label}.terminal_confirmation_offsets')
    failed_offsets = _int_list(
        dstats['failed_offsets'], f'{label}.failed_offsets', sorted_unique=True)
    errors = _list(dstats['errors'], f'{label}.errors')
    terminal = _bool(dstats['terminal'], f'{label}.terminal')
    cap_hit = _bool(dstats['cap_hit'], f'{label}.cap_hit')
    max_rows_hit = _bool(dstats['max_rows_hit'], f'{label}.max_rows_hit')
    asset_sha = _sha256_field(dstats['asset_sha256'], f'{label}.asset_sha256')

    if errors:
        raise ValueError(f'{label} has errors')
    if failed_offsets:
        raise ValueError(f'{label} has failed pages')
    if max_rows_hit:
        raise ValueError(f'{label} hit the hard scan limit')
    if terminal == cap_hit:
        raise ValueError(f'{label} must be exactly one of terminal or cap_hit')
    if len(page_offsets) != len(page_sizes):
        raise ValueError(f'{label} page metadata mismatch')
    evidence_records = []
    for index, record in enumerate(offset_evidence):
        record_label = f'{label}.offset_evidence[{index}]'
        _exact_keys(
            record,
            ('offset', 'size', 'requests', 'retries', 'empty_responses',
             'terminal_confirmation'),
            record_label)
        evidence_records.append(dict(
            offset=_nonnegative_int(record['offset'], f'{record_label}.offset'),
            size=_nonnegative_int(record['size'], f'{record_label}.size'),
            requests=_nonnegative_int(
                record['requests'], f'{record_label}.requests'),
            retries=_nonnegative_int(
                record['retries'], f'{record_label}.retries'),
            empty_responses=_nonnegative_int(
                record['empty_responses'], f'{record_label}.empty_responses'),
            terminal_confirmation=_bool(
                record['terminal_confirmation'],
                f'{record_label}.terminal_confirmation'),
        ))
    evidence_offsets = [record['offset'] for record in evidence_records]
    if evidence_offsets != sorted(set(evidence_offsets)):
        raise ValueError(f'{label} offset evidence must be sorted and unique')
    if len(evidence_records) != logical_pages:
        raise ValueError(f'{label} offset evidence logical page count mismatch')
    terminal_records = [
        record for record in evidence_records if record['terminal_confirmation']]
    data_records = [
        record for record in evidence_records if not record['terminal_confirmation']]
    if len(terminal_records) != 1:
        raise ValueError(f'{label} offset evidence lacks one terminal confirmation')
    if any(record['size'] <= 0 for record in data_records):
        raise ValueError(f'{label} non-terminal offset evidence has an empty page')
    terminal_record = terminal_records[0]
    if evidence_records[-1] is not terminal_record or terminal_record['size'] != 0:
        raise ValueError(f'{label} terminal confirmation is not the final logical page')
    if terminal_record['empty_responses'] != empty_confirmations:
        raise ValueError(f'{label} offset evidence confirmation count mismatch')
    for record in evidence_records:
        if record['requests'] <= 0 or record['retries'] != record['requests'] - 1:
            raise ValueError(f'{label} offset evidence request/retry mismatch')
        if record['empty_responses'] > record['requests']:
            raise ValueError(f'{label} offset evidence empty response count mismatch')
        if record['size'] > 0 and record['empty_responses'] >= record['requests']:
            raise ValueError(
                f'{label} non-empty page has no non-empty response')
    if [record['offset'] for record in data_records] != page_offsets:
        raise ValueError(f'{label} offset evidence page offsets mismatch')
    if [record['size'] for record in data_records] != page_sizes:
        raise ValueError(f'{label} offset evidence page sizes mismatch')
    if sum(record['requests'] for record in evidence_records) != pages_fetched:
        raise ValueError(f'{label} offset evidence pages_fetched mismatch')
    if sum(record['retries'] for record in evidence_records) != retry_requests:
        raise ValueError(f'{label} offset evidence retry count mismatch')
    if sum(record['empty_responses'] for record in evidence_records) != empty_responses:
        raise ValueError(f'{label} offset evidence empty response count mismatch')
    if logical_pages != len(page_sizes) + 1:
        raise ValueError(f'{label} logical_pages lacks terminal empty read')
    if pages_fetched != logical_pages + retry_requests:
        raise ValueError(f'{label} pages_fetched accounting mismatch')
    if empty_retries != retry_requests:
        raise ValueError(f'{label} retry request counts mismatch')
    if terminal_confirmations != empty_confirmations:
        raise ValueError(f'{label} terminal confirmations mismatch')
    if len(terminal_offsets) != 1:
        raise ValueError(f'{label} must record one terminal confirmation offset')
    if terminal_offsets != [terminal_record['offset']]:
        raise ValueError(
            f'{label} terminal confirmation offset does not match offset evidence')
    if empty_responses < terminal_confirmations:
        raise ValueError(f'{label} empty response count is too small')
    if retry_requests < terminal_confirmations - 1:
        raise ValueError(f'{label} retries do not cover confirmations')
    if rows_fetched != sum(page_sizes):
        raise ValueError(f'{label} rows_fetched mismatch')
    if len(asset_ids) != unique_rows:
        raise ValueError(f'{label} asset_ids count mismatch')
    if unique_rows + duplicate_assets != rows_fetched:
        raise ValueError(f'{label} unique/duplicate counts do not cover rows_fetched')
    if unique_rows > sort_unique:
        raise ValueError(f'{label} unique_rows exceeds sort unique')
    if duplicate_assets != 0:
        raise ValueError(f'{label} duplicate_assets must be zero')
    expected_offset = 0
    for page_offset, page_size in zip(page_offsets, page_sizes):
        if page_offset != expected_offset:
            raise ValueError(f'{label} page offsets are not monotonic')
        if page_size <= 0 or page_size > page_limit:
            raise ValueError(f'{label} page size is out of range')
        expected_offset += page_size
    expected_terminal_offset = (
        page_offsets[-1] + page_sizes[-1] if page_offsets else 0)
    if terminal_offsets != [expected_terminal_offset]:
        raise ValueError(f'{label} terminal confirmation offset mismatch')
    if page_offsets and terminal_offsets[0] <= page_offsets[-1]:
        raise ValueError(f'{label} terminal confirmation did not follow the last page')
    if asset_sha != _asset_sha256(asset_ids):
        raise ValueError(f'{label} asset hash does not match asset_ids')
    if unique_rows == sort_unique and asset_sha != sort_asset_sha:
        raise ValueError(f'{label} asset hash does not match the sort')
    if cap_hit:
        if unique_rows < cap_rows or rows_fetched < cap_rows:
            raise ValueError(f'{label} cap_hit has fewer than cap_rows unique rows')
        if expected_offset < cap_rows:
            raise ValueError(f'{label} cap_hit stopped before the cap boundary')
    return dict(
        unique_rows=unique_rows,
        asset_ids=asset_ids,
        asset_sha256=asset_sha,
        rows_fetched=rows_fetched,
        duplicate_assets=duplicate_assets,
        terminal=terminal,
        cap_hit=cap_hit,
    )


def _validate_open_proof(proof, asc, desc, cap_rows, label,
                         require_complete=False):
    _exact_keys(
        proof, ('complete', 'reason', 'inferred_total', 'union', 'intersection'),
        label)
    complete = _bool(proof['complete'], f'{label}.complete')
    if not isinstance(proof['reason'], str) or not proof['reason']:
        raise ValueError(f'{label}.reason must be non-empty text')
    inferred = proof['inferred_total']
    if inferred is not None:
        inferred = _nonnegative_int(inferred, f'{label}.inferred_total')
    union = _nonnegative_int(proof['union'], f'{label}.union')
    intersection = _nonnegative_int(
        proof['intersection'], f'{label}.intersection')

    asc_assets = set(asc['asset_ids'])
    desc_assets = set(desc['asset_ids'])
    exact_union = asc_assets | desc_assets
    exact_intersection = asc_assets & desc_assets
    if union != len(exact_union) or intersection != len(exact_intersection):
        raise ValueError(f'{label} union/intersection does not match asset_ids')
    if ((asc['terminal'] and asc['cap_hit']) or
            (desc['terminal'] and desc['cap_hit'])):
        raise ValueError(
            f'{label} direction cannot be both terminal and cap_hit')

    expected_inferred = None
    if asc['terminal'] and desc['terminal']:
        if asc_assets == desc_assets:
            expected_inferred = len(asc_assets)
        elif complete:
            raise ValueError(f'{label} claims equality for different terminal sets')
    elif asc['cap_hit'] and desc['cap_hit']:
        # A cap-hit page is a truncated view, not an exact-total observation.
        # Even identical capped sets can be identical prefix/suffix tie windows
        # with additional positions hidden beyond the cap.
        if len(asc_assets) < cap_rows or len(desc_assets) < cap_rows:
            raise ValueError(f'{label} capped direction is below cap_rows')
        if complete:
            raise ValueError(
                f'{label} two capped directions lack an exact-total or terminal proof')
    else:
        terminal = asc if asc['terminal'] else desc
        capped = desc if asc['terminal'] else asc
        terminal_assets = set(terminal['asset_ids'])
        capped_assets = set(capped['asset_ids'])
        if len(capped_assets) < cap_rows:
            raise ValueError(f'{label} capped direction is below cap_rows')
        if complete:
            if not capped_assets <= terminal_assets:
                raise ValueError(f'{label} terminal direction does not contain cap proof')
            expected_inferred = len(terminal_assets)

    if complete:
        if inferred != expected_inferred:
            raise ValueError(f'{label}.inferred_total mismatch')
    elif inferred is not None:
        raise ValueError(f'{label} incomplete proof has inferred_total')
    if require_complete and not complete:
        raise ValueError(f'{label} must be complete')
    return dict(
        complete=complete, reason=proof['reason'], inferred_total=inferred,
        union=union, intersection=intersection)

def _validate_open_receipt(receipt, expected, data_rows, data_path, data_sha):
    keys = (
        'schema_version', 'kind', 'sorts', 'proof_sort', 'page_limit',
        'cap_rows', 'empty_confirmations', 'page_retries', 'per_sort',
        'union', 'failed_pages', 'errors', 'proof',
        'proof_complete', 'proof_inferred_total', 'proof_union',
        'extra_assets_count', 'duplicate_assets', 'complete',
        'data_path', 'data_sha256',
        'published',
    )
    _exact_keys(receipt, keys, 'open receipt')
    _common_receipt(receipt, expected, data_path, data_sha)
    if receipt['sorts'] != expected['sorts']:
        raise ValueError('open sorts mismatch')
    if receipt['proof_sort'] != expected['proof_sort']:
        raise ValueError('open proof_sort mismatch')
    if _int(receipt['page_limit'], 'open.page_limit') != expected['page_limit']:
        raise ValueError('open page_limit mismatch')
    if _int(receipt['cap_rows'], 'open.cap_rows') != expected['cap_rows']:
        raise ValueError('open cap_rows mismatch')
    empty_confirmations = _nonnegative_int(
        receipt['empty_confirmations'], 'open.empty_confirmations')
    page_retries = _nonnegative_int(
        receipt['page_retries'], 'open.page_retries')
    if empty_confirmations <= 0 or page_retries <= 0:
        raise ValueError('open confirmation configuration must be positive')
    if empty_confirmations != expected['empty_confirmations']:
        raise ValueError('open empty_confirmations mismatch')
    if page_retries != expected['page_retries']:
        raise ValueError('open page_retries mismatch')
    failed_pages = _nonnegative_int(receipt['failed_pages'], 'open.failed_pages')
    union = _nonnegative_int(receipt['union'], 'open.union')
    extra_assets_count = _nonnegative_int(
        receipt['extra_assets_count'], 'open.extra_assets_count')
    duplicate_assets = _nonnegative_int(
        receipt['duplicate_assets'], 'open.duplicate_assets')
    proof_union = _nonnegative_int(receipt['proof_union'], 'open.proof_union')
    proof_inferred = _nonnegative_int(
        receipt['proof_inferred_total'], 'open.proof_inferred_total')
    if failed_pages != 0:
        raise ValueError('open failed_pages is non-zero')
    if _list(receipt['errors'], 'open.errors'):
        raise ValueError('open receipt errors are non-empty')
    if _bool(receipt['proof_complete'], 'open.proof_complete') is not True:
        raise ValueError('open proof_complete must be true')
    if receipt['complete'] is not True:
        raise ValueError('open complete must be true')
    if extra_assets_count != 0:
        raise ValueError('open receipt has extra assets outside the proof')
    if duplicate_assets != 0:
        raise ValueError('open complete receipt has duplicate_assets')
    if union != len(data_rows):
        raise ValueError(
            f'open union mismatch: {receipt["union"]} != {len(data_rows)}')
    if proof_union != union:
        raise ValueError('open proof_union mismatch')
    if proof_inferred != union:
        raise ValueError('open proof_inferred_total mismatch')
    per_sort = receipt['per_sort']
    if not isinstance(per_sort, dict) or set(per_sort) != set(expected['sorts']):
        raise ValueError('open per_sort keys mismatch')
    actual_assets = {row['asset'] for row in data_rows}
    actual_asset_sha = _asset_sha256(row['asset'] for row in data_rows)
    sum_added = 0
    cumulative_assets = set()
    validated_sort_assets = {}
    total_direction_duplicates = 0
    for sort in expected['sorts']:
        stats = per_sort[sort]
        sort_keys = (
            'unique', 'asset_sha256', 'added', 'rows_fetched', 'pages_requested',
            'pages_fetched', 'logical_pages', 'pages_retried',
            'retry_requests', 'terminal_confirmations', 'empty_retries',
            'failed_pages', 'failed_offsets', 'directions', 'proof',
        )
        _exact_keys(stats, sort_keys, f'open per_sort.{sort}')
        unique = _nonnegative_int(stats['unique'], f'open per_sort.{sort}.unique')
        added = _nonnegative_int(stats['added'], f'open per_sort.{sort}.added')
        rows_fetched = _nonnegative_int(
            stats['rows_fetched'], f'open per_sort.{sort}.rows_fetched')
        pages_requested = _nonnegative_int(
            stats['pages_requested'], f'open per_sort.{sort}.pages_requested')
        pages_fetched = _nonnegative_int(
            stats['pages_fetched'], f'open per_sort.{sort}.pages_fetched')
        logical_pages = _nonnegative_int(
            stats['logical_pages'], f'open per_sort.{sort}.logical_pages')
        pages_retried = _nonnegative_int(
            stats['pages_retried'], f'open per_sort.{sort}.pages_retried')
        retry_requests = _nonnegative_int(
            stats['retry_requests'], f'open per_sort.{sort}.retry_requests')
        terminal_confirmations = _nonnegative_int(
            stats['terminal_confirmations'],
            f'open per_sort.{sort}.terminal_confirmations')
        empty_retries = _nonnegative_int(
            stats['empty_retries'], f'open per_sort.{sort}.empty_retries')
        sort_failed_pages = _nonnegative_int(
            stats['failed_pages'], f'open per_sort.{sort}.failed_pages')
        failed_offsets = _int_list(
            stats['failed_offsets'], f'open per_sort.{sort}.failed_offsets',
            sorted_unique=True)
        sort_asset_sha = _sha256_field(
            stats['asset_sha256'], f'open per_sort.{sort}.asset_sha256')
        expected_sort_pages = 2 * (
            (expected['cap_rows'] + expected['page_limit'] - 1) //
            expected['page_limit'])
        if pages_requested != expected_sort_pages:
            raise ValueError(f'open per_sort.{sort}.pages_requested mismatch')
        if sort_failed_pages != 0 or failed_offsets:
            raise ValueError(f'open per_sort.{sort} has failed pages')
        if added > unique or unique > union:
            raise ValueError(f'open per_sort.{sort} unique/added counts are impossible')
        directions = stats['directions']
        if not isinstance(directions, dict) or set(directions) != {'ASC', 'DESC'}:
            raise ValueError(f'open per_sort.{sort}.directions mismatch')
        if rows_fetched != sum(
                directions[d]['rows_fetched'] for d in ('ASC', 'DESC')):
            raise ValueError(f'open per_sort.{sort}.rows_fetched mismatch')
        if pages_fetched != sum(
                directions[d]['pages_fetched'] for d in ('ASC', 'DESC')):
            raise ValueError(f'open per_sort.{sort}.pages_fetched mismatch')
        if logical_pages != sum(
                directions[d]['logical_pages'] for d in ('ASC', 'DESC')):
            raise ValueError(f'open per_sort.{sort}.logical_pages mismatch')
        if retry_requests != sum(
                directions[d]['retry_requests'] for d in ('ASC', 'DESC')):
            raise ValueError(f'open per_sort.{sort}.retry_requests mismatch')
        if terminal_confirmations != sum(
                directions[d]['terminal_confirmations'] for d in ('ASC', 'DESC')):
            raise ValueError(f'open per_sort.{sort}.terminal_confirmations mismatch')
        if empty_retries != sum(
                directions[d]['empty_retries'] for d in ('ASC', 'DESC')):
            raise ValueError(f'open per_sort.{sort}.empty_retries mismatch')
        if not (pages_retried == retry_requests == empty_retries):
            raise ValueError(f'open per_sort.{sort} retry counts mismatch')
        validated_directions = {}
        for direction in ('ASC', 'DESC'):
            validated_directions[direction] = _validate_open_direction(
                directions[direction], f'open {sort}.{direction}',
                expected['page_limit'], expected['cap_rows'],
                expected['empty_confirmations'], unique,
                sort_asset_sha)
            total_direction_duplicates += validated_directions[
                direction]['duplicate_assets']
        sort_assets = (
            set(validated_directions['ASC']['asset_ids']) |
            set(validated_directions['DESC']['asset_ids']))
        if len(sort_assets) != unique:
            raise ValueError(f'open per_sort.{sort} unique count mismatch')
        if _asset_sha256(sort_assets) != sort_asset_sha:
            raise ValueError(f'open per_sort.{sort} asset hash mismatch')
        if not sort_assets <= actual_assets:
            raise ValueError(f'open per_sort.{sort} has assets outside the payload')
        expected_added = len(sort_assets - cumulative_assets)
        if added != expected_added:
            raise ValueError(f'open per_sort.{sort} added count mismatch')
        sum_added += added
        cumulative_assets.update(sort_assets)
        validated_sort_assets[sort] = sort_assets
        _validate_open_proof(
            stats['proof'], validated_directions['ASC'],
            validated_directions['DESC'], expected['cap_rows'],
            f'open proof.{sort}', require_complete=(sort == expected['proof_sort']))
    if sum_added != union:
        raise ValueError('open per-sort added counts do not sum to the union')
    if duplicate_assets != total_direction_duplicates:
        raise ValueError('open duplicate_assets total mismatch')
    if cumulative_assets != actual_assets:
        raise ValueError('open per-sort assets do not cover the payload')
    proof_sort = expected['proof_sort']
    proof_stats = per_sort[proof_sort]
    if proof_stats['unique'] != union:
        raise ValueError('open proof-sort unique count does not match the union')
    if proof_stats['asset_sha256'] != actual_asset_sha:
        raise ValueError('open proof-sort asset hash does not match the payload')
    if validated_sort_assets[proof_sort] != actual_assets:
        raise ValueError('open proof-sort assets do not match the payload')
    proof = _validate_open_proof(
        receipt['proof'], _validate_open_direction(
            proof_stats['directions']['ASC'], f'open {proof_sort}.ASC',
            expected['page_limit'], expected['cap_rows'],
            expected['empty_confirmations'], union,
            actual_asset_sha), _validate_open_direction(
            proof_stats['directions']['DESC'], f'open {proof_sort}.DESC',
            expected['page_limit'], expected['cap_rows'],
            expected['empty_confirmations'], union,
            actual_asset_sha), expected['cap_rows'], 'open proof',
        require_complete=True)
    canonical_proof = per_sort[expected['proof_sort']]['proof']
    if proof != canonical_proof:
        raise ValueError('open proof does not match the proof-sort proof')
    if receipt['proof_complete'] != canonical_proof['complete']:
        raise ValueError('open proof_complete mismatch')
    if receipt['proof_inferred_total'] != canonical_proof['inferred_total']:
        raise ValueError('open proof_inferred_total mismatch')
    if receipt['proof_union'] != canonical_proof['union']:
        raise ValueError('open proof_union mismatch')
    if proof['inferred_total'] != receipt['union'] or proof['union'] != receipt['union']:
        raise ValueError('open proof totals mismatch')


def _validate_activity_receipt(receipt, expected, data_rows, data_path, data_sha):
    keys = (
        'schema_version', 'kind', 'end', 'floor', 'sort_by', 'sort_direction',
        'page_limit', 'page_retries', 'empty_confirmations', 'pages_requested',
        'pages_fetched', 'logical_pages', 'retry_requests',
        'terminal_confirmations', 'empty_responses', 'page_offsets',
        'page_sizes', 'page_timestamps', 'page_row_keys',
        'offset_evidence',
        'page_first_ts', 'page_last_ts',
        'rows_fetched', 'row_count', 'oldest_seen_ts', 'oldest_ts', 'newest_ts',
        'reached_floor', 'floor_rows', 'floor_boundary_exhausted',
        'short_page_terminal', 'short_page_continued_count',
        'terminal_empty_confirmed', 'next_offset', 'next_offset_size',
        'next_offset_empty_confirmations', 'next_offset_first_ts',
        'next_offset_last_ts', 'next_offset_proof',
        'page_timestamps_descending', 'global_timestamps_descending',
        'empty_view', 'cap_hit', 'cross_page_duplicate_count', 'errors',
        'complete', 'data_path', 'data_sha256', 'published',
    )
    _exact_keys(receipt, keys, 'activity receipt')
    _common_receipt(receipt, expected, data_path, data_sha)
    if _int(receipt['end'], 'activity.end') != expected['end']:
        raise ValueError('activity end mismatch')
    if _int(receipt['floor'], 'activity.floor') != expected['floor']:
        raise ValueError('activity floor mismatch')
    if receipt['sort_by'] != expected['sort_by']:
        raise ValueError('activity sort_by mismatch')
    if receipt['sort_direction'] != expected['sort_direction']:
        raise ValueError('activity sort_direction mismatch')
    if _int(receipt['page_limit'], 'activity.page_limit') != expected['page_limit']:
        raise ValueError('activity page_limit mismatch')
    if _int(receipt['page_retries'], 'activity.page_retries') != expected['page_retries']:
        raise ValueError('activity page_retries mismatch')
    empty_confirmations = _nonnegative_int(
        receipt['empty_confirmations'], 'activity.empty_confirmations')
    if empty_confirmations <= 0:
        raise ValueError('activity empty_confirmations must be positive')
    if empty_confirmations != expected['empty_confirmations']:
        raise ValueError('activity empty_confirmations mismatch')
    pages_requested = _nonnegative_int(
        receipt['pages_requested'], 'activity.pages_requested')
    if pages_requested != expected['pages_requested']:
        raise ValueError('activity pages_requested mismatch')
    pages_fetched = _nonnegative_int(
        receipt['pages_fetched'], 'activity.pages_fetched')
    logical_pages = _nonnegative_int(
        receipt['logical_pages'], 'activity.logical_pages')
    retry_requests = _nonnegative_int(
        receipt['retry_requests'], 'activity.retry_requests')
    terminal_confirmations = _nonnegative_int(
        receipt['terminal_confirmations'], 'activity.terminal_confirmations')
    empty_responses = _nonnegative_int(
        receipt['empty_responses'], 'activity.empty_responses')
    page_offsets = _int_list(receipt['page_offsets'], 'activity.page_offsets')
    page_sizes = _int_list(receipt['page_sizes'], 'activity.page_sizes')
    page_timestamps = _list(receipt['page_timestamps'], 'activity.page_timestamps')
    page_row_keys = _list(receipt['page_row_keys'], 'activity.page_row_keys')
    offset_evidence = _list(receipt['offset_evidence'], 'activity.offset_evidence')
    page_first_ts = _int_list(receipt['page_first_ts'], 'activity.page_first_ts')
    page_last_ts = _int_list(receipt['page_last_ts'], 'activity.page_last_ts')
    rows_fetched = _nonnegative_int(
        receipt['rows_fetched'], 'activity.rows_fetched')
    row_count = _nonnegative_int(receipt['row_count'], 'activity.row_count')
    floor_rows = _nonnegative_int(receipt['floor_rows'], 'activity.floor_rows')
    short_page_continued_count = _nonnegative_int(
        receipt['short_page_continued_count'],
        'activity.short_page_continued_count')
    duplicate_count = _nonnegative_int(
        receipt['cross_page_duplicate_count'],
        'activity.cross_page_duplicate_count')
    proof = receipt['next_offset_proof']
    if proof not in ('empty_confirmed', 'below_floor'):
        raise ValueError('activity next_offset_proof is missing')
    if terminal_confirmations not in (0, empty_confirmations):
        raise ValueError('activity terminal confirmation count is impossible')

    if pages_fetched != logical_pages + retry_requests:
        raise ValueError('activity pages_fetched accounting mismatch')
    if logical_pages <= 0 or logical_pages > pages_requested:
        raise ValueError('activity logical_pages exceeds pages_requested')
    if len(page_sizes) > pages_requested:
        raise ValueError('activity page count exceeds pages_requested')
    if (len(page_offsets) != len(page_sizes) or
            len(page_timestamps) != len(page_sizes) or
            len(page_row_keys) != len(page_sizes)):
        raise ValueError('activity page metadata length mismatch')
    if len(page_first_ts) != len(page_sizes) or len(page_last_ts) != len(page_sizes):
        raise ValueError('activity page timestamp metadata length mismatch')
    evidence_records = []
    for index, record in enumerate(offset_evidence):
        label = f'activity.offset_evidence[{index}]'
        _exact_keys(
            record,
            ('offset', 'size', 'requests', 'retries', 'empty_responses',
             'terminal_confirmation'),
            label)
        evidence_records.append(dict(
            offset=_nonnegative_int(record['offset'], f'{label}.offset'),
            size=_nonnegative_int(record['size'], f'{label}.size'),
            requests=_nonnegative_int(record['requests'], f'{label}.requests'),
            retries=_nonnegative_int(record['retries'], f'{label}.retries'),
            empty_responses=_nonnegative_int(
                record['empty_responses'], f'{label}.empty_responses'),
            terminal_confirmation=_bool(
                record['terminal_confirmation'],
                f'{label}.terminal_confirmation'),
        ))
    evidence_offsets = [record['offset'] for record in evidence_records]
    if evidence_offsets != sorted(set(evidence_offsets)):
        raise ValueError('activity offset evidence must be sorted and unique')
    if len(evidence_records) != logical_pages:
        raise ValueError('activity offset evidence logical page count mismatch')
    terminal_records = [
        record for record in evidence_records if record['terminal_confirmation']]
    data_records = [
        record for record in evidence_records if not record['terminal_confirmation']]
    if [record['offset'] for record in data_records] != page_offsets:
        raise ValueError('activity offset evidence page offsets mismatch')
    if [record['size'] for record in data_records] != page_sizes:
        raise ValueError('activity offset evidence page sizes mismatch')
    if proof == 'empty_confirmed':
        if len(terminal_records) != 1 or evidence_records[-1] is not terminal_records[0]:
            raise ValueError('activity empty proof lacks final terminal evidence')
        if terminal_records[0]['size'] != 0:
            raise ValueError('activity terminal evidence has a non-empty page')
        if terminal_records[0]['empty_responses'] != empty_confirmations:
            raise ValueError('activity terminal evidence confirmation count mismatch')
    elif terminal_records:
        raise ValueError('activity below-floor proof has terminal evidence')
    for record in evidence_records:
        if record['requests'] <= 0 or record['retries'] != record['requests'] - 1:
            raise ValueError('activity offset evidence request/retry mismatch')
        if record['empty_responses'] > record['requests']:
            raise ValueError('activity offset evidence empty response count mismatch')
        if record['size'] > 0 and record['empty_responses'] >= record['requests']:
            raise ValueError(
                'activity non-empty page has no non-empty response')
        if not record['terminal_confirmation'] and record['size'] <= 0:
            raise ValueError('activity non-terminal offset evidence is empty')
    if sum(record['requests'] for record in evidence_records) != pages_fetched:
        raise ValueError('activity offset evidence pages_fetched mismatch')
    if sum(record['retries'] for record in evidence_records) != retry_requests:
        raise ValueError('activity offset evidence retry count mismatch')
    if sum(record['empty_responses'] for record in evidence_records) != empty_responses:
        raise ValueError('activity offset evidence empty response count mismatch')
    expected_offset = 0
    page_key_texts = []
    for index, (offset, size, timestamps, row_keys) in enumerate(
            zip(page_offsets, page_sizes, page_timestamps, page_row_keys)):
        if offset != expected_offset or size <= 0 or size > expected['page_limit']:
            raise ValueError('activity page offset/size sequence mismatch')
        if not isinstance(timestamps, list) or len(timestamps) != size:
            raise ValueError('activity page timestamp length mismatch')
        page_ts = [_int(value, 'activity.page_timestamp') for value in timestamps]
        if any(value > expected['end'] for value in page_ts):
            raise ValueError('activity page timestamp is after the window end')
        if proof == 'below_floor':
            # The crossing page and its immediately following all-below-floor
            # probe are the only pages allowed to contain out-of-window rows.
            allow_below_floor = index >= len(page_sizes) - 2
        else:
            # An empty-confirmed proof may cross the floor on its last
            # non-empty page, then proves the following offset is empty.
            allow_below_floor = index == len(page_sizes) - 1
        if not allow_below_floor and any(value < expected['floor'] for value in page_ts):
            raise ValueError('activity page timestamp is before the window floor')
        if not all(page_ts[i] >= page_ts[i + 1] for i in range(len(page_ts) - 1)):
            raise ValueError('activity page timestamps are not descending')
        if page_first_ts[index] != page_ts[0] or page_last_ts[index] != page_ts[-1]:
            raise ValueError('activity page timestamp summary mismatch')
        if not isinstance(row_keys, list) or len(row_keys) != size:
            raise ValueError('activity page row-key membership length mismatch')
        normalized_keys = []
        for position, key in enumerate(row_keys):
            if (not isinstance(key, list) or len(key) != 9 or
                    any(isinstance(value, (dict, list)) for value in key)):
                raise ValueError('activity page row-key membership is malformed')
            if type(key[1]) is bool:
                raise ValueError('activity row key has an invalid timestamp')
            try:
                key_timestamp = int(key[1])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError('activity row key has an invalid timestamp') from exc
            if key_timestamp != page_ts[position]:
                raise ValueError('activity row-key membership timestamp mismatch')
            normalized_keys.append(_activity_key_text(key))
        page_key_texts.append(normalized_keys)
        expected_offset += size
    for index in range(1, len(page_sizes)):
        if page_last_ts[index - 1] < page_first_ts[index]:
            raise ValueError('activity global timestamps are not descending')
    recomputed_duplicates = 0
    seen_page_keys = set()
    for keys in page_key_texts:
        recomputed_duplicates += sum(1 for key in keys if key in seen_page_keys)
        seen_page_keys.update(keys)
    if duplicate_count != recomputed_duplicates:
        raise ValueError(
            'activity cross_page_duplicate_count does not match page membership')
    if rows_fetched != sum(page_sizes):
        raise ValueError('activity rows_fetched mismatch')
    if row_count != len(data_rows):
        raise ValueError(
            f'activity row_count mismatch: {row_count} != {len(data_rows)}')

    proof = receipt['next_offset_proof']
    if proof not in ('empty_confirmed', 'below_floor'):
        raise ValueError('activity next_offset_proof is missing')
    next_offset = _nonnegative_int(
        receipt['next_offset'], 'activity.next_offset')
    next_offset_size = _nonnegative_int(
        receipt['next_offset_size'], 'activity.next_offset_size')
    next_offset_empty_confirmations = _nonnegative_int(
        receipt['next_offset_empty_confirmations'],
        'activity.next_offset_empty_confirmations')
    if proof == 'empty_confirmed':
        if next_offset != sum(page_sizes):
            raise ValueError('activity next_offset mismatch')
        if terminal_records[0]['offset'] != next_offset:
            raise ValueError(
                'activity terminal evidence offset does not match next_offset')
        if logical_pages != len(page_sizes) + 1:
            raise ValueError('activity logical_pages lacks terminal empty read')
        if terminal_confirmations != empty_confirmations:
            raise ValueError('activity terminal confirmations mismatch')
        if next_offset_size != 0:
            raise ValueError('activity empty proof has a non-empty next page')
        if next_offset_empty_confirmations != empty_confirmations:
            raise ValueError('activity empty proof confirmation count mismatch')
        if (receipt['next_offset_first_ts'] is not None or
                receipt['next_offset_last_ts'] is not None):
            raise ValueError('activity empty proof has timestamp evidence')
    else:
        if next_offset != page_offsets[-1]:
            raise ValueError(
                'activity below-floor terminal evidence offset does not match next_offset')
        if next_offset + next_offset_size != sum(page_sizes):
            raise ValueError('activity below-floor next_offset range mismatch')
        if data_records[-1]['offset'] != next_offset:
            raise ValueError(
                'activity below-floor evidence offset does not match next_offset')
        if (logical_pages != len(page_sizes) or len(page_sizes) < 2):
            raise ValueError('activity below-floor proof lacks its page')
        if terminal_confirmations != 0 or next_offset_empty_confirmations != 0:
            raise ValueError('activity below-floor proof has empty confirmations')
        if next_offset_size != page_sizes[-1]:
            raise ValueError('activity below-floor proof size mismatch')
        if receipt['next_offset_first_ts'] != page_first_ts[-1] or                 receipt['next_offset_last_ts'] != page_last_ts[-1]:
            raise ValueError('activity below-floor timestamp evidence mismatch')
        if min(page_timestamps[-2]) >= expected['floor']:
            raise ValueError(
                'activity below-floor proof lacks a crossing page before its probe')
        if max(page_timestamps[-1]) >= expected['floor']:
            raise ValueError('activity below-floor proof page is not exclusively below floor')
    if empty_responses < terminal_confirmations:
        raise ValueError('activity empty response accounting mismatch')
    if empty_responses > pages_fetched or terminal_confirmations > pages_fetched:
        raise ValueError('activity empty response count exceeds requests made')
    if retry_requests < terminal_confirmations - 1:
        raise ValueError('activity retries do not cover empty confirmations')

    reached_floor = _bool(receipt['reached_floor'], 'activity.reached_floor')
    boundary_exhausted = _bool(
        receipt['floor_boundary_exhausted'],
        'activity.floor_boundary_exhausted')
    short_terminal = _bool(
        receipt['short_page_terminal'], 'activity.short_page_terminal')
    terminal_empty = _bool(
        receipt['terminal_empty_confirmed'],
        'activity.terminal_empty_confirmed')
    empty_view_flag = _bool(receipt['empty_view'], 'activity.empty_view')
    cap_hit = _bool(receipt['cap_hit'], 'activity.cap_hit')
    page_desc = _bool(
        receipt['page_timestamps_descending'],
        'activity.page_timestamps_descending')
    global_desc = _bool(
        receipt['global_timestamps_descending'],
        'activity.global_timestamps_descending')
    if reached_floor is not True or boundary_exhausted is not True:
        raise ValueError('activity did not establish the floor boundary')
    if short_terminal:
        raise ValueError('activity short_page_terminal must be false')
    if terminal_empty != (proof == 'empty_confirmed'):
        raise ValueError('activity terminal_empty_confirmed mismatch')
    if cap_hit:
        raise ValueError('activity hit the page cap')
    if duplicate_count != 0:
        raise ValueError('activity has cross-page duplicates')
    if page_desc is not True or global_desc is not True:
        raise ValueError('activity timestamps are not confirmed descending')
    if _list(receipt['errors'], 'activity.errors'):
        raise ValueError('activity receipt errors are non-empty')
    if receipt['complete'] is not True:
        raise ValueError('activity complete must be true')

    timestamps = [int(row['timestamp']) for row in data_rows]
    if any(ts < expected['floor'] or ts > expected['end'] for ts in timestamps):
        raise ValueError('activity data timestamp is outside the receipt window')
    fetched_window_timestamps = [
        ts for page in page_timestamps for ts in page
        if expected['floor'] <= int(ts) <= expected['end']]
    if Counter(fetched_window_timestamps) != Counter(timestamps):
        raise ValueError('activity page timestamps do not match the output data')
    fetched_window_keys = []
    for keys, page_ts in zip(page_key_texts, page_timestamps):
        fetched_window_keys.extend(
            key for key, ts in zip(keys, page_ts)
            if expected['floor'] <= int(ts) <= expected['end'])
    output_keys = [
        _activity_key_text(list(activity_contract._key(row))) for row in data_rows
    ]
    if Counter(fetched_window_keys) != Counter(output_keys):
        raise ValueError('activity page row-key membership does not match the output data')
    if floor_rows != sum(1 for ts in timestamps if ts == expected['floor']):
        raise ValueError('activity floor_rows mismatch')
    expected_oldest_seen = min(
        (int(ts) for page in page_timestamps for ts in page), default=None)
    if receipt['oldest_seen_ts'] != expected_oldest_seen:
        raise ValueError('activity oldest_seen_ts mismatch')
    empty_view = row_count == 0
    if empty_view_flag != empty_view:
        raise ValueError('activity empty_view mismatch')
    if empty_view:
        if not (proof == 'empty_confirmed' or
                (proof == 'below_floor' and min(page_timestamps[-1]) < expected['floor'])):
            raise ValueError('activity empty view lacks terminal boundary evidence')
    expected_continued = sum(
        1 for size in (page_sizes if proof == 'empty_confirmed' else page_sizes[:-1])
        if size < expected['page_limit'])
    if short_page_continued_count != expected_continued:
        raise ValueError('activity short_page_continued_count mismatch')
    if timestamps:
        if receipt['oldest_ts'] != min(timestamps):
            raise ValueError('activity oldest_ts mismatch')
        if receipt['newest_ts'] != max(timestamps):
            raise ValueError('activity newest_ts mismatch')
    elif receipt['oldest_ts'] is not None or receipt['newest_ts'] is not None:
        raise ValueError('activity timestamp summary must be null for an empty view')

def _validate_receipt(receipt, kind, expected, data_rows, data_path, data_sha):
    validators = {
        'closed': _validate_closed_receipt,
        'open': _validate_open_receipt,
        'activity': _validate_activity_receipt,
    }
    if kind == 'closed':
        _validate_closed_receipt(
            receipt, expected, data_rows, data_path, data_sha,
            require_fresh=True)
        return
    validators[kind](receipt, expected, data_rows, data_path, data_sha)


def _validate_sources(sources, capture_started_utc, capture_finished_utc):
    if not sources:
        return {}
    if set(sources) != set(OUTPUT_NAMES):
        raise ValueError('capture.sources must contain closed/open/activity')
    capture_started = _iso_utc(capture_started_utc)
    capture_finished = _iso_utc(capture_finished_utc)
    result = {}
    for name in OUTPUT_NAMES:
        source = sources[name]
        _exact_keys(
            source, ('started_utc', 'finished_utc', 'elapsed_seconds', 'returncode'),
            f'capture.sources.{name}')
        started = _iso_utc(source['started_utc'])
        finished = _iso_utc(source['finished_utc'])
        if finished < started:
            raise ValueError(f'capture.sources.{name} finishes before it starts')
        if started < capture_started or finished > capture_finished:
            raise ValueError(
                f'capture.sources.{name} timestamps are outside capture containment')
        returncode = _int(source['returncode'], f'capture.sources.{name}.returncode')
        if returncode != 0:
            raise ValueError(f'capture.sources.{name} returncode is not zero')
        elapsed = _number(
            source['elapsed_seconds'], f'capture.sources.{name}.elapsed_seconds')
        if elapsed < 0:
            raise ValueError(f'capture.sources.{name} elapsed_seconds is negative')
        started_dt = dt.datetime.strptime(started, '%Y-%m-%dT%H:%M:%SZ')
        finished_dt = dt.datetime.strptime(finished, '%Y-%m-%dT%H:%M:%SZ')
        interval = (finished_dt - started_dt).total_seconds()
        if abs(elapsed - interval) > SOURCE_ELAPSED_TOLERANCE_SECONDS:
            raise ValueError(
                f'capture.sources.{name} elapsed_seconds does not match its '
                f'started/finished interval')
        result[name] = dict(
            started_utc=started, finished_utc=finished,
            elapsed_seconds=elapsed, returncode=returncode)
    return result

def _final_price(row):
    if type(row.get('curPrice')) is bool:
        return False
    try:
        price = float(row.get('curPrice') or 0)
    except (TypeError, ValueError, OverflowError):
        return False
    return price in (0.0, 1.0)


def build_manifest(closed_path, open_path, activity_path,
                   capture_started_utc, capture_finished_utc, capture_end_utc,
                   receipt_paths=None, window_hours=24.0, sources=None,
                   temporal_consistency=TEMPORAL_CONSISTENCY):
    capture_started = _iso_utc(capture_started_utc)
    capture_finished = _iso_utc(capture_finished_utc)
    capture_end = _iso_utc(capture_end_utc)
    if capture_finished < capture_started:
        raise ValueError('capture_finished_utc is before capture_started_utc')
    if capture_end > capture_started:
        raise ValueError('capture_end_utc must not be after capture_started_utc')
    expectations = receipt_expectations(capture_end_utc, window_hours)
    if temporal_consistency != TEMPORAL_CONSISTENCY:
        raise ValueError(
            'temporal_consistency must explicitly state that the live capture '
            'is not exchange-atomic and has no common cutoff')
    closed = load_jsonl(closed_path)
    opened = load_jsonl(open_path)
    activity = load_jsonl(activity_path)
    allow_empty = bool(receipt_paths)
    _validate_rows(closed, closed_path, 'closed', unique_assets=True,
                   allow_empty=allow_empty)
    _validate_rows(opened, open_path, 'open', unique_assets=True,
                   allow_empty=allow_empty)
    _validate_rows(activity, activity_path, 'activity',
                   allow_empty=allow_empty)

    receipts = {}
    if receipt_paths and not sources:
        raise ValueError('capture sources are required when receipts are provided')
    if receipt_paths:
        if set(receipt_paths) != set(OUTPUT_NAMES):
            raise ValueError('receipt_paths must contain closed/open/activity')
        data = {'closed': closed, 'open': opened, 'activity': activity}
        paths = {'closed': closed_path, 'open': open_path,
                 'activity': activity_path}
        for key in ('closed', 'open', 'activity'):
            receipt_path = receipt_paths[key]
            with open(receipt_path, encoding='utf-8') as fh:
                try:
                    receipt = json.load(fh)
                except Exception as exc:
                    raise ValueError(f'{receipt_path}: bad receipt JSON') from exc
            data_sha = _sha256(paths[key])
            _validate_receipt(
                receipt, key, expectations[key], data[key], paths[key], data_sha)
            receipts[key] = dict(
                path=os.path.basename(receipt_path),
                sha256=_sha256(receipt_path), complete=True, data=receipt)

    closed_assets = {row['asset'] for row in closed}
    open_assets = {row['asset'] for row in opened}
    closed_conditions = {row.get('conditionId') for row in closed if row.get('conditionId')}
    open_conditions = {row.get('conditionId') for row in opened if row.get('conditionId')}

    closed_realized = sum(_number(row.get('realizedPnl'), 'closed.realizedPnl')
                          for row in closed)
    open_realized = sum(_number(row.get('realizedPnl'), 'open.realizedPnl')
                        for row in opened)
    open_cash = sum(_number(row.get('cashPnl'), 'open.cashPnl') for row in opened)
    open_initial = sum(_number(row.get('initialValue'), 'open.initialValue')
                       for row in opened)
    open_current = sum(_number(row.get('currentValue'), 'open.currentValue')
                       for row in opened)

    type_totals = {}
    side_totals = {}
    buy_usdc = sell_usdc = merge_usdc = conversion_usdc = redeem_usdc = 0.0
    rebate_usdc = reward_usdc = 0.0
    timestamps = []
    for row in activity:
        typ = str(row.get('type') or '?')
        usdc = _number(row.get('usdcSize'), 'activity.usdcSize')
        type_totals[typ] = type_totals.get(typ, 0) + 1
        side = str(row.get('side') or '?')
        side_totals[side] = side_totals.get(side, 0) + 1
        try:
            timestamps.append(int(row.get('timestamp')))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('activity.timestamp is not an integer') from exc
        if typ == 'TRADE' and side == 'BUY':
            buy_usdc += usdc
        elif typ == 'TRADE' and side == 'SELL':
            sell_usdc += usdc
        elif typ == 'MERGE':
            merge_usdc += usdc
        elif typ == 'CONVERSION':
            conversion_usdc += usdc
        elif typ == 'REDEEM':
            redeem_usdc += usdc
        elif 'REBATE' in typ:
            rebate_usdc += usdc
        elif typ == 'REWARD':
            reward_usdc += usdc

    manifest = dict(
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        target_wallet=TARGET_WALLET,
        capture=dict(
            started_utc=capture_started,
            finished_utc=capture_finished,
            end_utc=capture_end,
            window_hours=float(window_hours),
            sources=_validate_sources(sources, capture_started, capture_finished),
            temporal_consistency=temporal_consistency,
            exchange_atomic=False,
            common_cutoff_utc=None,
        ),
        files={
            'closed': dict(path=os.path.basename(closed_path),
                           rows=len(closed), sha256=_sha256(closed_path)),
            'open': dict(path=os.path.basename(open_path),
                         rows=len(opened), sha256=_sha256(open_path)),
            'activity': dict(path=os.path.basename(activity_path),
                             rows=len(activity), sha256=_sha256(activity_path)),
        },
        receipts=receipts,
        closed=dict(
            rows=len(closed), unique_assets=len(closed_assets),
            unique_conditions=len(closed_conditions),
            realized=closed_realized,
            final_0_1_rows=sum(_final_price(row) for row in closed),
            nonfinal_marks=sum(not _final_price(row) for row in closed),
        ),
        open=dict(
            rows=len(opened), unique_assets=len(open_assets),
            unique_conditions=len(open_conditions),
            realized=open_realized, cash_pnl=open_cash,
            initial_value=open_initial, current_value=open_current,
            net_mark=open_realized + open_cash,
            final_0_1_rows=sum(_final_price(row) for row in opened),
            nonfinal_marks=sum(not _final_price(row) for row in opened),
        ),
        overlap=dict(
            assets=len(closed_assets & open_assets),
            conditions=len(closed_conditions & open_conditions),
            note=('closed realized and open marks are not additive when overlap '
                  'is non-zero; keep overlap assets separate'),
        ),
        activity=dict(
            rows=len(activity), types=dict(sorted(type_totals.items())),
            sides=dict(sorted(side_totals.items())), buy_usdc=buy_usdc,
            sell_usdc=sell_usdc, merge_usdc=merge_usdc,
            conversion_usdc=conversion_usdc, redeem_usdc=redeem_usdc,
            rebate_usdc=rebate_usdc, reward_usdc=reward_usdc,
            first_ts=min(timestamps) if timestamps else None,
            last_ts=max(timestamps) if timestamps else None,
        ),
        warnings=[
            'single snapshot only; cash reconciliation requires bracketed snapshots plus deposits/withdrawals',
            'concurrent live pagination is not exchange-atomic and has no common cutoff',
            'open rows are marks, not final settlement',
            'activity window is intentionally bounded; it is not lifetime history',
        ],
    )
    return manifest


def _run_command(cmd, cwd, env, timeout, check=False,
                 capture_output=False, text=False):
    """Match the subprocess.run keyword contract used by capture_snapshot."""
    return subprocess.run(
        cmd, cwd=cwd, env=env, timeout=timeout, check=check,
        capture_output=capture_output, text=text,
    )


def capture_snapshot(root, out_root, end_iso, window_hours=24.0, timeout=1800,
                     runner=None, now_fn=None):
    """Capture three endpoints concurrently with strict completeness receipts.

    This is not an exchange-atomic snapshot: each source paginates a live
    account independently.  The manifest records per-source start/finish times
    and explicitly records that there is no common cutoff.
    """
    root = os.path.abspath(root)
    out_root = os.path.abspath(out_root)
    receipt_expectations(end_iso, window_hours)
    runner = runner or _run_command
    now_fn = now_fn or (lambda: dt.datetime.now(dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ'))
    started = _iso_utc(now_fn())
    if _iso_utc(end_iso) > started:
        raise ValueError('end_iso must not be after capture start')
    stamp = _stamp(started)
    final = os.path.join(out_root, stamp)
    os.makedirs(out_root, exist_ok=True)
    lock_path = os.path.join(out_root, '.publish.lock')
    with open(lock_path, 'a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if os.path.exists(final):
            raise FileExistsError(final)
        tmp = tempfile.mkdtemp(prefix=f'.{stamp}.', dir=out_root)
        paths = {name: os.path.join(tmp, filename)
                 for name, filename in OUTPUT_NAMES.items()}
        receipt_paths = {
            name: os.path.join(tmp, filename + '.receipt.json')
            for name, filename in OUTPUT_NAMES.items()
        }
        commands = {
            'closed': [
                sys.executable, os.path.join(root, 'scripts/fetch_target_full.py'),
                '--out', paths['closed'], '--max-offset',
                str(closed_contract.DEFAULT_MAX_OFFSET),
                '--receipt', receipt_paths['closed'],
            ],
            'open': [
                sys.executable, os.path.join(root, 'scripts/fetch_target_open.py'),
                '--out', paths['open'], '--receipt', receipt_paths['open'],
            ],
            'activity': [
                sys.executable, os.path.join(root, 'scripts/fetch_activity_window.py'),
                '--end', _iso_utc(end_iso), '--hours', str(window_hours),
                '--out', paths['activity'], '--pages',
                str(CAPTURE_ACTIVITY_PAGES), '--receipt', receipt_paths['activity'],
            ],
        }
        env = os.environ.copy()
        errors = []
        sources = {}

        def execute(name):
            source_started = _iso_utc(now_fn())
            source_start = time.time()
            try:
                proc = runner(
                    commands[name], cwd=root, env=env, timeout=timeout,
                    check=False, capture_output=True, text=True,
                )
                source_finished = _iso_utc(now_fn())
                sources[name] = dict(
                    started_utc=source_started, finished_utc=source_finished,
                    elapsed_seconds=round(time.time() - source_start, 3),
                    returncode=getattr(proc, 'returncode', None),
                )
                if getattr(proc, 'returncode', 1) != 0:
                    return name, (getattr(proc, 'stderr', '') or
                                  getattr(proc, 'stdout', '') or 'command failed')
                return name, None
            except Exception as exc:
                sources[name] = dict(
                    started_utc=source_started,
                    finished_utc=_iso_utc(now_fn()),
                    elapsed_seconds=round(time.time() - source_start, 3),
                    returncode=None, error=f'{type(exc).__name__}: {exc}',
                )
                return name, f'{type(exc).__name__}: {exc}'

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                for name, error in pool.map(execute, commands):
                    if error:
                        errors.append(f'{OUTPUT_NAMES[name]}: {error}')
            if errors:
                raise RuntimeError('; '.join(errors))
            finished = _iso_utc(now_fn())
            try:
                manifest = build_manifest(
                    paths['closed'], paths['open'], paths['activity'],
                    started, finished, end_iso, receipt_paths=receipt_paths,
                    window_hours=window_hours,
                    sources=sources,
                )
            except Exception as exc:
                raise RuntimeError(
                    f'snapshot validation failed: {type(exc).__name__}: {exc}'
                ) from exc
            with open(os.path.join(tmp, 'manifest.json'), 'w') as fh:
                json.dump(manifest, fh, indent=1, sort_keys=True)
            os.rename(tmp, final)
            return final
        except Exception:
            raise
        finally:
            if os.path.exists(tmp):
                shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='.')
    ap.add_argument('--out-root', default='data/target_snapshots')
    ap.add_argument('--end', default=None, help='ISO UTC activity-window end')
    ap.add_argument('--window-hours', type=float, default=24.0)
    ap.add_argument('--timeout', type=float, default=1800.0)
    args = ap.parse_args()
    end = args.end or dt.datetime.now(dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')
    final = capture_snapshot(
        args.root, args.out_root, end, window_hours=args.window_hours,
        timeout=args.timeout,
    )
    print(final)


if __name__ == '__main__':
    main()
