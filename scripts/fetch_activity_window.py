#!/usr/bin/env python3
"""Fetch one contiguous window of the target wallet's activity.

Pagination uses a fixed inclusive end timestamp plus a row offset.  The fixed
end prevents newly arriving activity from shifting the result set, and the
offset keeps multiple fills at the same timestamp from being skipped.
"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
import time
from urllib.parse import urlencode

USER = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
BASE = 'https://data-api.polymarket.com/v2/activity'
SORT_BY = 'TIMESTAMP'
SORT_DIRECTION = 'DESC'
_V2_STATE = {}
_V2_WINDOW_START = None
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
PAGE_LIMIT = 500
DEFAULT_PAGES = 100
EMPTY_CONFIRMATIONS = 3
PAGE_RETRIES = 4
KIND = 'activity_window'
RECEIPT_SCHEMA_VERSION = 6


def _normalize_v2_row(row):
    """Convert the v2 snake_case activity row to the existing local schema."""
    if not isinstance(row, dict):
        raise ValueError('activity row is not an object')
    if 'proxy_wallet' not in row:
        return row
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


def _parse_v2_payload(payload):
    if isinstance(payload, list):
        # A bare list carries no cursor/has_more proof.  Treating it as a
        # terminal page would silently truncate the window if the endpoint
        # shape ever changes.
        raise ValueError('activity response has no pagination object')
    if not isinstance(payload, dict):
        raise ValueError('activity response is not an object')
    rows = payload.get('data')
    if not isinstance(rows, list):
        raise ValueError('activity response has no data list')
    pagination = payload.get('pagination')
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
    if not rows and has_more:
        raise ValueError('empty activity page claims more rows')
    # The v2 contract echoes the requested limit and absolute row offset.
    # Validate them instead of silently accepting a server-side coercion.
    for field in ('limit', 'offset'):
        value = pagination.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f'activity pagination {field} is invalid')
    if not (0 < pagination.get('limit') <= int(PAGE_LIMIT)):
        raise ValueError('activity pagination limit exceeds request')
    return [_normalize_v2_row(row) for row in rows], pagination


class _CursorExhausted(Exception):
    """The server declared has_more=false on the last real page.

    This is a terminal proof, not an empty page.  It must not be counted as a
    request and must not be cached as if the server had returned three
    independent empty responses.
    """


def fetch(end, offset=0, tries=4):
    """Fetch one v2 keyset page through the legacy sequential-offset adapter.

    The v2 API uses an opaque cursor. ``fetch_window`` already requests pages in
    order, so this adapter maps its offset sequence onto the cursor sequence.
    Repeating an empty offset re-requests the same cursor so that
    empty-confirmation probes are real independent HTTP requests, never cached
    copies of one response.
    """
    last = None
    key = (int(end), _V2_WINDOW_START)
    state = _V2_STATE.get(key)
    if state is None:
        state = {
            'last_offset': None,
            'last_cursor': None,
            'next_offset': 0,
            'next_cursor': None,
            'rows': [],
            'exhausted': False,
        }
        _V2_STATE[key] = state
    if offset == 0:
        cursor = None
    elif offset == state.get('last_offset'):
        # Re-probe the exact page whose response was empty.
        cursor = state.get('last_cursor')
    elif offset == state.get('next_offset'):
        if state.get('exhausted'):
            raise _CursorExhausted()
        cursor = state.get('next_cursor')
        if not cursor:
            raise _CursorExhausted()
    else:
        # Direct callers that did not walk from page zero start from the first
        # page rather than inventing a cursor.
        cursor = None
    params = {
        'user': USER,
        'limit': int(PAGE_LIMIT),
        'sort_by': SORT_BY,
        'sort_direction': SORT_DIRECTION,
        'end': int(end),
    }
    if _V2_WINDOW_START is not None:
        params['start'] = int(_V2_WINDOW_START)
    if cursor:
        params['cursor'] = cursor
    url = f'{BASE}?{urlencode(params)}'
    for attempt in range(tries):
        proc = subprocess.run(
            ['/usr/bin/curl', '-sS', '--max-time', '30', '-x', PROXY,
             '--write-out', '\n%{http_code}', url],
            capture_output=True, text=True)
        body, sep, status = proc.stdout.rpartition('\n')
        if (proc.returncode == 0 and sep and status.strip().isdigit()
                and 200 <= int(status.strip()) < 300):
            try:
                raw = json.loads(body)
                rows, pagination = _parse_v2_payload(raw)
            except Exception as exc:
                last = str(exc)
            else:
                state['last_offset'] = int(offset)
                state['last_cursor'] = cursor
                state['rows'] = rows
                state['next_offset'] = int(offset) + len(rows)
                state['next_cursor'] = pagination.get('next_cursor')
                state['exhausted'] = not bool(
                    pagination.get('has_more') and state['next_cursor'])
                return list(rows)
        else:
            last = (proc.stderr.strip() or
                    f'curl rc={proc.returncode} http={status.strip() or None}')
        time.sleep(1 + attempt)
    raise RuntimeError(f'fetch {url} failed: {last}')

def _key(row):
    return (row.get('transactionHash'), row.get('timestamp'), row.get('type'),
            row.get('asset'), row.get('side'), row.get('outcome'),
            row.get('size'), row.get('price'), row.get('usdcSize'))


def _batch_error(batch):
    if len(batch) > PAGE_LIMIT:
        return f'page returned {len(batch)} rows > limit {PAGE_LIMIT}'
    return None


def _read_page(end, offset, fetch_fn, sleep_fn, tries, empty_confirmations):
    """Read one logical page and account for every request made.

    Returns six values; the final flag is True only when the cursor adapter
    proved terminality from the server's own ``has_more=false`` declaration.
    That path makes no HTTP request and must not claim empty confirmations.
    """
    empty_confirmations = int(empty_confirmations)
    if empty_confirmations <= 0:
        raise ValueError('empty_confirmations must be positive')
    last_error = None
    requests = 0
    empty_responses = 0
    for _attempt in range(PAGE_RETRIES):
        try:
            batch = fetch_fn(end, offset, tries=tries)
        except _CursorExhausted:
            return [], None, requests, requests, empty_responses, True
        except Exception as exc:
            requests += 1
            last_error = f'{type(exc).__name__}: {exc}'
            sleep_fn(0.2)
            continue
        requests += 1
        if not isinstance(batch, list):
            last_error = 'response was not a list'
            sleep_fn(0.2)
            continue
        error = _batch_error(batch)
        if error:
            return None, error, requests, requests, empty_responses, False
        if batch:
            return batch, None, requests, requests - 1, empty_responses, False

        empty_responses += 1
        confirmed = True
        for _confirm in range(empty_confirmations - 1):
            sleep_fn(0.2)
            try:
                probe = fetch_fn(end, offset, tries=tries)
            except Exception as exc:
                requests += 1
                last_error = f'{type(exc).__name__}: {exc}'
                confirmed = False
                break
            requests += 1
            if not isinstance(probe, list):
                last_error = 'empty confirmation was not a list'
                confirmed = False
                break
            error = _batch_error(probe)
            if error:
                return None, error, requests, requests, empty_responses, False
            if probe:
                return probe, None, requests, requests - 1, empty_responses, False
            empty_responses += 1
        if confirmed:
            return [], None, requests, requests - 1, empty_responses, False
    return (None, last_error or 'page unavailable', requests, requests,
            empty_responses, False)



def _stage_bytes(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.',
                              dir=directory)
    with os.fdopen(fd, 'wb') as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    return tmp


def _atomic_write_bytes(path, payload):
    tmp = _stage_bytes(path, payload)
    try:
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def _jsonl_bytes(rows):
    return ''.join(json.dumps(row, separators=(',', ':')) + '\n'
                   for row in rows).encode('utf-8')


def publish_output(out, receipt_path, rows, receipt, complete):
    """Publish activity data and receipt under one writer lock.

    The receipt is the commit marker and is replaced after data.  Canonical
    publication requires both a complete result and a receipt path; otherwise
    both files use ``.partial`` names and the previous canonical pair is kept.
    """
    canonical = bool(complete and receipt_path)
    data_path = out if canonical else out + '.partial'
    receipt_target = (receipt_path if canonical else
                      (receipt_path + '.partial' if receipt_path else None))
    payload = _jsonl_bytes(rows)
    updated = dict(receipt)
    updated['data_path'] = os.path.basename(data_path)
    updated['data_sha256'] = hashlib.sha256(payload).hexdigest()
    updated['published'] = canonical
    receipt_payload = None
    if receipt_target:
        receipt_payload = (
            json.dumps(updated, indent=1, sort_keys=True) + '\n').encode('utf-8')

    lock_path = out + '.publish.lock'
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    with open(lock_path, 'a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        data_tmp = receipt_tmp = None
        try:
            data_tmp = _stage_bytes(data_path, payload)
            if receipt_target:
                receipt_tmp = _stage_bytes(receipt_target, receipt_payload)
            os.replace(data_tmp, data_path)
            data_tmp = None
            if receipt_target:
                os.replace(receipt_tmp, receipt_target)
                receipt_tmp = None
        finally:
            for tmp in (data_tmp, receipt_tmp):
                if tmp and os.path.exists(tmp):
                    os.unlink(tmp)
    return data_path, updated


def fetch_window(end, floor, pages, out, receipt_path=None, fetch_fn=None,
                 sleep_fn=None, empty_confirmations=EMPTY_CONFIRMATIONS):
    """Fetch one window with ordered, confirmation-backed terminal proof."""
    global _V2_WINDOW_START
    _V2_WINDOW_START = int(floor)
    _V2_STATE.clear()
    fetch_fn = fetch_fn or fetch
    sleep_fn = sleep_fn or time.sleep
    end, floor, pages = int(end), int(floor), int(pages)
    empty_confirmations = int(empty_confirmations)
    if end <= floor:
        raise ValueError('end must be greater than floor')
    if pages <= 0 or PAGE_RETRIES <= 0 or PAGE_LIMIT <= 0:
        raise ValueError('pages, PAGE_RETRIES, and PAGE_LIMIT must be positive')
    if empty_confirmations <= 0:
        raise ValueError('empty_confirmations must be positive')

    rows = []
    page_offsets = []
    page_sizes = []
    page_timestamps = []
    page_row_keys = []
    offset_evidence = []
    page_first_ts = []
    page_last_ts = []
    seen_keys = set()
    cross_page_duplicate_count = 0
    errors = []
    reached_floor = False
    floor_boundary_exhausted = False
    floor_probe_required = False
    terminal_empty_confirmed = False
    oldest_seen_ts = None
    floor_rows = 0
    cap_hit = False
    offset = 0
    logical_pages = 0
    pages_fetched = 0
    retry_requests = 0
    terminal_confirmations = 0
    empty_responses = 0
    short_page_continued_count = 0
    page_timestamps_descending = True
    global_timestamps_descending = True
    previous_page_last_ts = None
    next_offset = 0
    next_offset_size = 0
    next_offset_empty_confirmations = 0
    next_offset_first_ts = None
    next_offset_last_ts = None
    next_offset_proof = None

    for page_index in range(pages):
        (batch, error, requests, retries, page_empty_responses,
         cursor_exhausted) = _read_page(
            end, offset, fetch_fn, sleep_fn, PAGE_RETRIES, empty_confirmations)
        pages_fetched += requests
        retry_requests += retries
        empty_responses += page_empty_responses
        if not cursor_exhausted:
            offset_evidence.append(dict(
                offset=offset,
                size=len(batch) if isinstance(batch, list) else 0,
                requests=requests,
                retries=retries,
                empty_responses=page_empty_responses,
                terminal_confirmation=bool(
                    not error and isinstance(batch, list) and not batch),
            ))
        if error:
            errors.append(f'offset {offset}: {error}')
            next_offset = offset
            break
        if cursor_exhausted:
            # The server declared has_more=false on the previous real page.
            # No empty page was fetched, so the receipt must say exactly that.
            terminal_empty_confirmed = False
            terminal_confirmations = 0
            reached_floor = True
            floor_boundary_exhausted = True
            next_offset = offset
            next_offset_size = 0
            next_offset_empty_confirmations = 0
            next_offset_first_ts = None
            next_offset_last_ts = None
            next_offset_proof = 'cursor_exhausted'
            break
        logical_pages += 1
        if not batch:
            terminal_empty_confirmed = True
            terminal_confirmations = page_empty_responses
            reached_floor = True
            floor_boundary_exhausted = True
            next_offset = offset
            next_offset_size = 0
            next_offset_empty_confirmations = page_empty_responses
            next_offset_first_ts = None
            next_offset_last_ts = None
            next_offset_proof = 'empty_confirmed'
            break

        page_offsets.append(offset)
        page_sizes.append(len(batch))
        try:
            timestamps = [int(row['timestamp']) for row in batch]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            errors.append(f'invalid batch timestamp at offset {offset}: {exc}')
            next_offset = offset
            break
        if any(ts > end for ts in timestamps):
            errors.append(f'batch at offset {offset} contains timestamp after end')
            next_offset = offset
            break
        page_timestamps.append(timestamps)
        page_row_keys.append([list(_key(row)) for row in batch])
        page_first_ts.append(timestamps[0])
        page_last_ts.append(timestamps[-1])

        within_page_descending = all(
            timestamps[i] >= timestamps[i + 1]
            for i in range(len(timestamps) - 1))
        if not within_page_descending:
            page_timestamps_descending = False
            errors.append(
                f'batch at offset {offset} timestamps are not descending')
        if (previous_page_last_ts is not None and
                previous_page_last_ts < timestamps[0]):
            global_timestamps_descending = False
            errors.append(
                f'page at offset {offset} is newer than the previous page tail')
        previous_page_last_ts = timestamps[-1]

        page_keys = [_key(row) for row in batch]
        page_key_set = set(page_keys)
        overlap = page_key_set & seen_keys
        if overlap:
            cross_page_duplicate_count += sum(
                1 for key in page_keys if key in seen_keys)
            errors.append(f'cross-page duplicate activity at offset {offset}')
        seen_keys.update(page_key_set)
        rows.extend(batch)
        floor_rows += sum(1 for ts in timestamps if ts == floor)
        oldest = min(timestamps)
        oldest_seen_ts = (oldest if oldest_seen_ts is None
                          else min(oldest_seen_ts, oldest))
        offset += len(batch)
        next_offset = offset

        if oldest < floor:
            reached_floor = True
            if floor_probe_required:
                if any(ts >= floor for ts in timestamps):
                    errors.append(
                        f'boundary probe at offset {offset} contains window rows')
                else:
                    floor_boundary_exhausted = True
                    next_offset = page_offsets[-1]
                    next_offset_size = len(batch)
                    next_offset_empty_confirmations = 0
                    next_offset_first_ts = timestamps[0]
                    next_offset_last_ts = timestamps[-1]
                    next_offset_proof = 'below_floor'
                    break
            else:
                floor_probe_required = True
        elif floor_probe_required:
            errors.append(
                f'boundary probe at offset {offset} contains window rows')
        if oldest <= floor:
            reached_floor = True
        if len(batch) < PAGE_LIMIT:
            # A short page is not a terminal proof.  Continue at the fixed
            # next offset until emptiness or a strictly below-floor row.
            short_page_continued_count += 1

        if page_index + 1 >= pages:
            cap_hit = True
    else:
        cap_hit = True

    filtered = [row for row in rows if floor <= int(row['timestamp']) <= end]
    filtered.sort(key=lambda row: int(row['timestamp']))
    row_count = len(filtered)
    empty_view = bool(
        row_count == 0 and floor_boundary_exhausted and not cap_hit and not errors)
    oldest_ts = min((int(row['timestamp']) for row in filtered), default=None)
    newest_ts = max((int(row['timestamp']) for row in filtered), default=None)
    complete = bool(
        next_offset_proof is not None and floor_boundary_exhausted and
        not cap_hit and not errors and cross_page_duplicate_count == 0 and
        page_timestamps_descending and global_timestamps_descending)

    receipt = dict(
        schema_version=RECEIPT_SCHEMA_VERSION,
        kind=KIND,
        end=end,
        floor=floor,
        sort_by=SORT_BY,
        sort_direction=SORT_DIRECTION,
        page_limit=PAGE_LIMIT,
        page_retries=PAGE_RETRIES,
        empty_confirmations=empty_confirmations,
        pages_requested=pages,
        pages_fetched=pages_fetched,
        logical_pages=logical_pages,
        retry_requests=retry_requests,
        terminal_confirmations=terminal_confirmations,
        empty_responses=empty_responses,
        page_offsets=page_offsets,
        page_sizes=page_sizes,
        page_timestamps=page_timestamps,
        page_row_keys=page_row_keys,
        page_first_ts=page_first_ts,
        page_last_ts=page_last_ts,
        rows_fetched=sum(page_sizes),
        row_count=row_count,
        oldest_seen_ts=oldest_seen_ts,
        oldest_ts=oldest_ts,
        newest_ts=newest_ts,
        reached_floor=reached_floor,
        floor_rows=floor_rows,
        floor_boundary_exhausted=floor_boundary_exhausted,
        short_page_terminal=False,
        short_page_continued_count=short_page_continued_count,
        terminal_empty_confirmed=terminal_empty_confirmed,
        next_offset=next_offset,
        next_offset_size=next_offset_size,
        next_offset_empty_confirmations=next_offset_empty_confirmations,
        next_offset_first_ts=next_offset_first_ts,
        next_offset_last_ts=next_offset_last_ts,
        next_offset_proof=next_offset_proof,
        offset_evidence=offset_evidence,
        page_timestamps_descending=page_timestamps_descending,
        global_timestamps_descending=global_timestamps_descending,
        empty_view=empty_view,
        cap_hit=cap_hit,
        cross_page_duplicate_count=cross_page_duplicate_count,
        errors=errors,
        complete=complete,
    )
    _data_path, receipt = publish_output(
        out, receipt_path, filtered, receipt, complete)
    return receipt

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--end', required=True, help='ISO UTC end, inclusive')
    ap.add_argument('--hours', type=float, default=24.0)
    ap.add_argument('--out', required=True)
    ap.add_argument('--receipt', default=None,
                    help='machine-readable pagination completeness receipt')
    ap.add_argument('--pages', type=int, default=DEFAULT_PAGES)
    a = ap.parse_args()
    end = int(dt.datetime.strptime(a.end, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())
    floor = end - int(a.hours * 3600)
    receipt = fetch_window(end, floor, a.pages, a.out, a.receipt)
    if not receipt['published']:
        print(f'INCOMPLETE activity window: {receipt}', flush=True)
        raise SystemExit(2)
    print(f"wrote {receipt['row_count']} rows to {a.out}", flush=True)


if __name__ == '__main__':
    main()
