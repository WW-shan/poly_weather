#!/usr/bin/env python3
"""Fetch the reference address's complete closed-position history.

The data-api /closed-positions endpoint returns max 50 rows/page and can return
a transient empty page or a rate-limit error.  A single empty page is not a
reliable end marker.  The scanner records a status for every requested offset,
retries every failed page, rejects interior holes, and verifies a run of empty
terminal pages before publishing the canonical output.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

ADDR = '0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
BASE = 'https://data-api.polymarket.com'
LIMIT = 50
DEFAULT_MAX_OFFSET = 80000
TERMINAL_CONFIRM_PAGES = 2
EMPTY_CONFIRMATIONS = 3
KIND = 'target_closed_pagination'
RECEIPT_SCHEMA_VERSION = 5


def _http_json(url, timeout=45, retries=4):
    """Return a JSON list only from a successful HTTP 2xx response."""
    for attempt in range(retries):
        proc = subprocess.run(
            ['curl', '-sS', '-L', '--max-time', str(timeout), '--proxy', PROXY,
             '--write-out', '\n%{http_code}', url],
            capture_output=True, text=True)
        body, sep, status = proc.stdout.rpartition('\n')
        if proc.returncode == 0 and sep and status.strip().isdigit() and \
                200 <= int(status.strip()) < 300:
            try:
                payload = json.loads(body)
            except Exception:
                payload = None
            if isinstance(payload, list):
                return payload
        time.sleep(1 + attempt)
    return None


def curl_json(url, timeout=45, retries=4):
    return _http_json(url, timeout=timeout, retries=retries)


def closed_page(off):
    url = (f'{BASE}/closed-positions?user={ADDR}&limit={LIMIT}&offset={off}'
           f'&sortBy=TIMESTAMP&sortDirection=DESC')
    return curl_json(url)


def merge_rows(existing, fetched):
    """Union closed positions by asset, preferring the fresh row."""
    merged = {r['asset']: r for r in existing if r.get('asset')}
    new_assets = 0
    for r in fetched:
        asset = r.get('asset')
        if not asset:
            continue
        if asset not in merged:
            new_assets += 1
        merged[asset] = r
    return merged, new_assets


def page_holes(pages):
    """Offsets before the last non-empty page that still returned no rows."""
    nonempty = [off for off, rows in pages.items() if rows]
    if not nonempty:
        return [], None
    last = max(nonempty)
    return sorted(off for off, rows in pages.items() if off < last and not rows), last


def pagination_complete(holes, last, max_offset, limit=LIMIT,
                        unresolved_failures=None, terminal_verified=False,
                        recovered_empty_failures=None,
                        terminal_offsets=None,
                        nonterminal_short_page_offsets=None,
                        duplicate_assets=0, empty_history=False,
                        terminal_requests=0, terminal_confirmations=0,
                        empty_confirmations=EMPTY_CONFIRMATIONS,
                        terminal_confirm_pages=TERMINAL_CONFIRM_PAGES):
    unresolved_failures = unresolved_failures or []
    recovered_empty_failures = recovered_empty_failures or []
    terminal_offsets = terminal_offsets or []
    nonterminal_short_page_offsets = nonterminal_short_page_offsets or []
    empty_confirmations = int(empty_confirmations)
    terminal_confirm_pages = int(terminal_confirm_pages)
    if empty_confirmations <= 0:
        raise ValueError('empty_confirmations must be positive')
    if terminal_confirm_pages <= 0:
        raise ValueError('terminal_confirm_pages must be positive')
    if terminal_offsets:
        expected_confirmations = empty_confirmations * terminal_confirm_pages
        accounting_ok = (
            terminal_requests == terminal_confirmations == expected_confirmations)
    else:
        accounting_ok = True
    tail_ok = bool(
        empty_history or
        (last is not None and
         int(last) < int(max_offset) - int(terminal_confirm_pages) * int(limit)))
    return bool(
        bool(terminal_offsets) and
        not holes and not unresolved_failures and terminal_verified
        and not recovered_empty_failures
        and not nonterminal_short_page_offsets
        and int(duplicate_assets) == 0
        and accounting_ok and tail_ok)


def _page_error(value, limit=LIMIT):
    if not isinstance(value, list):
        return 'response was not a list'
    if len(value) > int(limit):
        return f'page returned {len(value)} rows > limit {limit}'
    seen = set()
    for row in value:
        if not isinstance(row, dict) or not row.get('asset'):
            return 'page contains a row without a valid asset'
        asset = row['asset']
        if asset in seen:
            return 'page contains duplicate assets'
        seen.add(asset)
    return None


def _page_sha256(value):
    if not isinstance(value, list):
        value = []
    value = sorted(
        value,
        key=lambda row: json.dumps(
            row.get('asset') if isinstance(row, dict) else None,
            ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    payload = ''.join(
        json.dumps(row, ensure_ascii=False, sort_keys=True,
                   separators=(',', ':')) + '\n'
        for row in value).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _fetch_one(off, fetch_page):
    try:
        return off, fetch_page(off)
    except Exception as exc:
        return off, None, f'{type(exc).__name__}: {exc}'


def _retry_page(off, fetch_page, max_retries, sleep_fn):
    """Retry one offset and return the last response plus request count.

    The caller validates the response.  Returning the final invalid payload is
    intentional: it lets the receipt preserve duplicate/oversized-page evidence
    instead of silently converting a malformed tail into an empty page.
    """
    attempts = 0
    last_value = None
    for _ in range(int(max_retries)):
        sleep_fn(0.2)
        attempts += 1
        result = _fetch_one(off, fetch_page)
        last_value = result[1] if len(result) == 2 else None
        if _page_error(last_value) is None:
            return last_value, attempts
    return last_value, attempts


def _confirm_empty(off, fetch_page, sleep_fn, empty_confirmations):
    """Require every confirmation to be a successful empty response."""
    empty_confirmations = int(empty_confirmations)
    if empty_confirmations <= 0:
        raise ValueError('empty_confirmations must be positive')
    attempts = 0
    empty_responses = 0
    for attempt in range(empty_confirmations):
        if attempt:
            sleep_fn(0.2)
        attempts += 1
        result = _fetch_one(off, fetch_page)
        value = result[1] if len(result) == 2 else None
        error = _page_error(value)
        if error is not None:
            return value, False, attempts, empty_responses
        if value:
            return value, False, attempts, empty_responses
        empty_responses += 1
    return [], True, attempts, empty_responses


def scan_closed(max_offset, fetch_page=None, workers=12, sleep_fn=None,
                max_retries=5, terminal_confirm_pages=TERMINAL_CONFIRM_PAGES,
                empty_confirmations=EMPTY_CONFIRMATIONS):
    """Scan a fixed range and return a fully auditable pagination result."""
    fetch_page = fetch_page or closed_page
    sleep_fn = sleep_fn or time.sleep
    max_offset = int(max_offset)
    workers = int(workers)
    max_retries = int(max_retries)
    terminal_confirm_pages = int(terminal_confirm_pages)
    empty_confirmations = int(empty_confirmations)
    if max_offset <= 0 or LIMIT <= 0:
        raise ValueError('max_offset and LIMIT must be positive')
    if workers <= 0 or max_retries <= 0:
        raise ValueError('workers and max_retries must be positive')
    if terminal_confirm_pages <= 0 or empty_confirmations <= 0:
        raise ValueError(
            'terminal_confirm_pages and empty_confirmations must be positive')

    limit = LIMIT
    offsets = list(range(0, max_offset, limit))
    request_initial = {off: 1 for off in offsets}
    request_retry = {off: 0 for off in offsets}
    request_terminal_requests = {off: 0 for off in offsets}
    request_terminal_confirmations = {off: 0 for off in offsets}
    request_empty_responses = {off: 0 for off in offsets}
    continuation_offsets = set()

    def _ensure_offset(off):
        request_initial.setdefault(off, 0)
        request_retry.setdefault(off, 0)
        request_terminal_requests.setdefault(off, 0)
        request_terminal_confirmations.setdefault(off, 0)
        request_empty_responses.setdefault(off, 0)
    pages = {}
    status = {}
    last_values = {}
    page_errors = {}
    initial_failures = []
    errors = []
    confirmation_failures = set()
    retry_requests = 0

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_fetch_one, off, fetch_page): off for off in offsets}
        for future in as_completed(futures):
            result = future.result()
            off = result[0]
            value = result[1] if len(result) == 2 else None
            last_values[off] = value
            error = _page_error(value)
            if error is None:
                pages[off] = list(value)
                status[off] = 'rows' if pages[off] else 'empty'
            else:
                pages[off] = []
                status[off] = 'error'
                page_errors[off] = error
                initial_failures.append(off)
                errors.append(f'offset {off}: {error}')

    recovered_failures = []
    recovered_empty_failures = []
    for off in sorted(initial_failures):
        value, attempts = _retry_page(
            off, fetch_page, max_retries, sleep_fn)
        retry_requests += attempts
        request_retry[off] += attempts
        last_values[off] = value
        error = _page_error(value)
        if error is None:
            pages[off] = list(value)
            status[off] = 'rows' if pages[off] else 'empty'
            recovered_failures.append(off)
            if not pages[off]:
                recovered_empty_failures.append(off)
            errors = [e for e in errors if not e.startswith(f'offset {off}:')]
            page_errors.pop(off, None)
        elif error is not None:
            page_errors[off] = error

    # Resolve interior empty holes.  A page is a hole only if it remains empty
    # after retries and another later page is non-empty.
    for _pass in range(5):
        holes, _last = page_holes(pages)
        if not holes:
            break
        changed = False
        for off in holes:
            value, attempts = _retry_page(
                off, fetch_page, max_retries, sleep_fn)
            retry_requests += attempts
            request_retry[off] += attempts
            last_values[off] = value
            error = _page_error(value)
            if error is None and value:
                pages[off] = list(value)
                status[off] = 'rows'
                if off in recovered_empty_failures:
                    recovered_empty_failures.remove(off)
                changed = True
                page_errors.pop(off, None)
            elif error is not None:
                page_errors[off] = error
        if not changed:
            break

    unresolved_failures = sorted(
        off for off, value in status.items() if value == 'error')
    terminal_offsets = []
    terminal_verified = False
    terminal_requests = 0
    terminal_confirmations = 0
    terminal_offset_requests = {}
    terminal_offset_confirmations = {}
    fixed_boundary_probe_requests = {}
    fixed_boundary_probe_confirmations = {}
    fixed_boundary_satisfied = set()
    continuation_probe_requests = {}
    continuation_probe_confirmations = {}

    def _account_retry(offset_requests, offset_confirmations):
        nonlocal retry_requests
        retry_requests += sum(offset_requests.values())
        for off, attempts in offset_requests.items():
            request_retry[off] += attempts
            request_empty_responses[off] += offset_confirmations.get(off, 0)

    def _required_fixed_boundaries():
        required = set()
        for off, value in pages.items():
            if value and 0 < len(value) < limit:
                required.add(((int(off) // limit) + 1) * limit)
        return sorted(required)

    def _fixed_scan_holes():
        fixed_pages = {off: pages.get(off, []) for off in offsets}
        holes, _last = page_holes(fixed_pages)
        return holes

    def _record_continuation_probe(off, attempts, empty_responses):
        continuation_probe_requests[off] = (
            continuation_probe_requests.get(off, 0) + attempts)
        continuation_probe_confirmations[off] = (
            continuation_probe_confirmations.get(off, 0) + empty_responses)

    # A short page's real continuation is its actual row offset, not the next
    # aligned scan boundary.  Probe every such continuation until it empties or
    # reaches the next fixed boundary; fixed-boundary probes alone can miss rows
    # returned between those two offsets.
    def _probe_short_page_chains():
        while True:
            pending = {}
            for off, value in pages.items():
                if status.get(off) != 'rows' or not (0 < len(value) < limit):
                    continue
                next_off = off + len(value)
                next_boundary = ((off // limit) + 1) * limit
                if next_off >= next_boundary:
                    continue
                if status.get(next_off) in ('rows', 'empty'):
                    continue
                pending[next_off] = off
            if not pending:
                return False
            for next_off in sorted(pending):
                _ensure_offset(next_off)
                value, verified_empty, attempts, empty_responses = _confirm_empty(
                    next_off, fetch_page, sleep_fn, empty_confirmations)
                _record_continuation_probe(
                    next_off, attempts, empty_responses)
                _account_retry({next_off: attempts},
                               {next_off: empty_responses})
                last_values[next_off] = value
                error = _page_error(value)
                if error is None and value:
                    pages[next_off] = list(value)
                    status[next_off] = 'rows'
                    if next_off not in offsets:
                        continuation_offsets.add(next_off)
                    if next_off in recovered_empty_failures:
                        recovered_empty_failures.remove(next_off)
                    if next_off in unresolved_failures:
                        unresolved_failures.remove(next_off)
                    page_errors.pop(next_off, None)
                elif verified_empty:
                    pages[next_off] = []
                    status[next_off] = 'empty'
                    if next_off in recovered_empty_failures:
                        recovered_empty_failures.remove(next_off)
                    if next_off in unresolved_failures:
                        unresolved_failures.remove(next_off)
                    page_errors.pop(next_off, None)
                else:
                    status[next_off] = 'error'
                    confirmation_failures.add(next_off)
                    if error is not None:
                        page_errors[next_off] = error
                    if next_off not in unresolved_failures:
                        unresolved_failures.append(next_off)
                    return True

    # Verify consecutive terminal empty pages.  If history is genuinely empty,
    # the first two aligned offsets prove that there is no first page to anchor.
    for _attempt in range(len(offsets) + 10):
        if _probe_short_page_chains():
            break
        holes = _fixed_scan_holes()
        _unused_holes, last = page_holes(pages)
        if holes:
            errors.append(
                f'unresolved interior holes after continuation: {holes}')
            break
        if last is None:
            terminal_start = 0
        else:
            # Continue from the first row not covered by the last page.  A
            # short page therefore advances to its actual row-continuation
            # offset, not to the next page-aligned scan offset.
            terminal_start = last + len(pages[last])
        terminal_offsets = [
            terminal_start + limit * step
            for step in range(terminal_confirm_pages)
        ]
        if any(off >= max_offset for off in terminal_offsets):
            break
        changed = False
        failed = False
        candidate_requests = 0
        candidate_confirmations = 0
        candidate_offset_requests = {}
        candidate_offset_confirmations = {}

        # First prove the actual row-continuation offset after the last page.
        off = terminal_start
        _ensure_offset(off)
        value, verified_empty, attempts, empty_responses = _confirm_empty(
            off, fetch_page, sleep_fn, empty_confirmations)
        candidate_requests += attempts
        candidate_confirmations += empty_responses
        candidate_offset_requests[off] = attempts
        candidate_offset_confirmations[off] = empty_responses
        first_terminal_attempts = attempts
        first_terminal_empty_responses = empty_responses
        last_values[off] = value
        error = _page_error(value)
        if error is None and value:
            pages[off] = list(value)
            status[off] = 'rows'
            if off in recovered_empty_failures:
                recovered_empty_failures.remove(off)
            if off not in offsets:
                continuation_offsets.add(off)
            changed = True
            page_errors.pop(off, None)
        elif verified_empty:
            pages[off] = []
            status[off] = 'empty'
            if off in recovered_empty_failures:
                recovered_empty_failures.remove(off)
            if off in unresolved_failures:
                unresolved_failures.remove(off)
            page_errors.pop(off, None)
        else:
            status[off] = 'error'
            confirmation_failures.add(off)
            if error is not None:
                page_errors[off] = error
            if off not in unresolved_failures:
                unresolved_failures.append(off)
            failed = True

        if changed:
            _account_retry(candidate_offset_requests,
                           candidate_offset_confirmations)
            continue
        if failed:
            _account_retry(candidate_offset_requests,
                           candidate_offset_confirmations)
            break

        # A short page can be followed by a later fixed-boundary page that was
        # transiently empty during the initial parallel scan.  Re-probe every
        # boundary implied by a short page before accepting terminal proof.
        required_boundaries = _required_fixed_boundaries()
        for boundary in required_boundaries:
            if boundary in fixed_boundary_satisfied:
                continue
            if boundary >= max_offset:
                message = (
                    f'fixed boundary {boundary} is outside max_offset')
                errors.append(message)
                if boundary not in unresolved_failures:
                    unresolved_failures.append(boundary)
                failed = True
                break
            _ensure_offset(boundary)
            value, verified_empty, attempts, empty_responses = _confirm_empty(
                boundary, fetch_page, sleep_fn, empty_confirmations)
            fixed_boundary_probe_requests[boundary] = (
                fixed_boundary_probe_requests.get(boundary, 0) + attempts)
            fixed_boundary_probe_confirmations[boundary] = (
                fixed_boundary_probe_confirmations.get(boundary, 0) +
                empty_responses)
            request_retry[boundary] += attempts
            request_empty_responses[boundary] += empty_responses
            retry_requests += attempts
            last_values[boundary] = value
            error = _page_error(value)
            existing = pages.get(boundary, [])
            if error is None and value:
                if (existing and
                        _page_sha256(existing) != _page_sha256(value)):
                    message = (
                        f'fixed boundary {boundary} changed after re-probe')
                    errors.append(message)
                    page_errors[boundary] = message
                    status[boundary] = 'error'
                    if boundary not in unresolved_failures:
                        unresolved_failures.append(boundary)
                    failed = True
                    break
                pages[boundary] = list(value)
                status[boundary] = 'rows'
                if boundary in recovered_empty_failures:
                    recovered_empty_failures.remove(boundary)
                if boundary in unresolved_failures:
                    unresolved_failures.remove(boundary)
                page_errors.pop(boundary, None)
                fixed_boundary_satisfied.add(boundary)
                if not existing:
                    changed = True
                    break
            elif verified_empty:
                if existing:
                    message = (
                        f'fixed boundary {boundary} became empty after re-probe')
                    errors.append(message)
                    page_errors[boundary] = message
                    status[boundary] = 'error'
                    if boundary not in unresolved_failures:
                        unresolved_failures.append(boundary)
                    failed = True
                    break
                pages[boundary] = []
                status[boundary] = 'empty'
                if boundary in recovered_empty_failures:
                    recovered_empty_failures.remove(boundary)
                if boundary in unresolved_failures:
                    unresolved_failures.remove(boundary)
                page_errors.pop(boundary, None)
                fixed_boundary_satisfied.add(boundary)
            else:
                status[boundary] = 'error'
                confirmation_failures.add(boundary)
                if error is not None:
                    page_errors[boundary] = error
                if boundary not in unresolved_failures:
                    unresolved_failures.append(boundary)
                failed = True
                break

        if changed:
            _account_retry(candidate_offset_requests,
                           candidate_offset_confirmations)
            continue
        if failed:
            _account_retry(candidate_offset_requests,
                           candidate_offset_confirmations)
            break
        if any(boundary not in fixed_boundary_satisfied
               for boundary in required_boundaries):
            errors.append('fixed-boundary re-probe proof is incomplete')
            _account_retry(candidate_offset_requests,
                           candidate_offset_confirmations)
            break

        # The first terminal offset was confirmed above.  Confirm the remaining
        # terminal pages only after fixed-boundary coverage is established.
        for off in terminal_offsets[1:]:
            _ensure_offset(off)
            value, verified_empty, attempts, empty_responses = _confirm_empty(
                off, fetch_page, sleep_fn, empty_confirmations)
            candidate_requests += attempts
            candidate_confirmations += empty_responses
            candidate_offset_requests[off] = attempts
            candidate_offset_confirmations[off] = empty_responses
            last_values[off] = value
            error = _page_error(value)
            if error is None and value:
                message = (
                    f'continuation probe at offset {off} skipped expected '
                    f'offset {terminal_start}')
                errors.append(message)
                page_errors[off] = message
                status[off] = 'error'
                if off not in unresolved_failures:
                    unresolved_failures.append(off)
                failed = True
                break
            if verified_empty:
                pages[off] = []
                status[off] = 'empty'
                if off in unresolved_failures:
                    unresolved_failures.remove(off)
                page_errors.pop(off, None)
            else:
                status[off] = 'error'
                confirmation_failures.add(off)
                if error is not None:
                    page_errors[off] = error
                if off not in unresolved_failures:
                    unresolved_failures.append(off)
                failed = True
                break
        if failed:
            _account_retry(candidate_offset_requests,
                           candidate_offset_confirmations)
            break

        terminal_requests = candidate_requests
        terminal_confirmations = candidate_confirmations
        terminal_offset_requests = candidate_offset_requests
        terminal_offset_confirmations = candidate_offset_confirmations
        for off in candidate_offset_requests:
            request_terminal_requests[off] += candidate_offset_requests[off]
            request_terminal_confirmations[off] += candidate_offset_confirmations[off]
            request_empty_responses[off] += candidate_offset_confirmations[off]
        terminal_verified = all(
            status.get(off) == 'empty' and
            terminal_offset_confirmations.get(off) == empty_confirmations
            for off in terminal_offsets)
        break

    holes = _fixed_scan_holes()
    _unused_holes, last = page_holes(pages)
    if confirmation_failures & set(terminal_offsets):
        terminal_verified = False
    unresolved_failures = sorted(set(
        set(unresolved_failures) | confirmation_failures |
        {off for off, value in status.items() if value == 'error'}))

    observed_offsets = sorted(
        off for off, value in status.items() if value == 'rows')
    continuation_page_offsets = sorted(continuation_offsets)
    short_page_offsets = [
        off for off in offsets
        if status.get(off) == 'rows' and 0 < len(pages[off]) < limit]
    nonterminal_short_page_offsets = [
        off for off in short_page_offsets
        if ((off // limit) + 1) * limit not in fixed_boundary_satisfied]
    continuation_short_page_offsets = [
        off for off in continuation_page_offsets
        if 0 < len(pages[off]) < limit]

    duplicate_assets = 0
    duplicate_asset_offsets = set()
    oversized_page_offsets = []
    evidence_scan_offsets = sorted(
        set(offsets) | set(continuation_offsets) | set(observed_offsets))
    for off in evidence_scan_offsets:
        value = last_values.get(off)
        if isinstance(value, list) and len(value) > limit:
            oversized_page_offsets.append(off)
        if not isinstance(value, list):
            continue
        seen_in_page = set()
        for row in value:
            if not isinstance(row, dict) or not row.get('asset'):
                continue
            asset = row['asset']
            if asset in seen_in_page:
                duplicate_assets += 1
                duplicate_asset_offsets.add(off)
            seen_in_page.add(asset)

    seen_assets = {}
    cross_page_duplicate_assets = 0
    cross_page_duplicate_offsets = set()
    for off in observed_offsets:
        for row in pages[off]:
            asset = row['asset']
            if asset in seen_assets:
                cross_page_duplicate_assets += 1
                duplicate_asset_offsets.add(off)
            else:
                seen_assets[asset] = off
    duplicate_assets += cross_page_duplicate_assets

    if nonterminal_short_page_offsets:
        errors.append(
            f'non-terminal short pages: {nonterminal_short_page_offsets}')
    if duplicate_assets:
        errors.append(f'duplicate assets: {sorted(duplicate_asset_offsets)}')
    if oversized_page_offsets:
        errors.append(f'oversized pages: {oversized_page_offsets}')

    recovered_empty_failures = sorted(
        off for off in recovered_empty_failures if status.get(off) == 'empty')
    proof_end = max(terminal_offsets, default=-1)
    ignored_far_tail_recovered_empty_failures = sorted(
        off for off in recovered_empty_failures if off > proof_end)
    if recovered_empty_failures:
        unresolved_failures = sorted(set(
            unresolved_failures + recovered_empty_failures))
        errors.append(
            'retried empty failures lack full empty-confirmation proof: '
            f'{recovered_empty_failures}')

    empty_history = last is None
    complete = pagination_complete(
        holes, last, max_offset, limit,
        unresolved_failures=unresolved_failures,
        terminal_verified=terminal_verified,
        recovered_empty_failures=recovered_empty_failures,
        terminal_offsets=terminal_offsets,
        nonterminal_short_page_offsets=nonterminal_short_page_offsets,
        duplicate_assets=duplicate_assets,
        empty_history=empty_history,
        terminal_requests=terminal_requests,
        terminal_confirmations=terminal_confirmations,
        empty_confirmations=empty_confirmations,
        terminal_confirm_pages=terminal_confirm_pages)
    if page_errors and not complete:
        errors.extend(
            f'offset {off}: {error}' for off, error in sorted(page_errors.items())
            if f'offset {off}: {error}' not in errors)

    rows = []
    for off in observed_offsets:
        rows.extend(pages[off])

    page_sizes = [len(pages.get(off, [])) for off in offsets]
    page_hashes = [_page_sha256(pages.get(off, [])) for off in offsets]
    page_asset_ids = [
        sorted(row['asset'] for row in pages.get(off, [])) for off in offsets
    ]
    continuation_page_hashes = [
        _page_sha256(pages.get(off, [])) for off in continuation_page_offsets
    ]
    continuation_page_sizes = [
        len(pages.get(off, [])) for off in continuation_page_offsets]
    continuation_page_asset_ids = [
        sorted(row['asset'] for row in pages.get(off, []))
        for off in continuation_page_offsets
    ]
    continuation_records = [
        dict(offset=off, size=len(pages.get(off, [])),
             asset_ids=asset_ids, sha256=page_hash)
        for off, asset_ids, page_hash in zip(
            continuation_page_offsets, continuation_page_asset_ids,
            continuation_page_hashes)
    ]
    offset_evidence = []
    for off in sorted(set(request_initial) | set(request_retry) |
                      set(request_terminal_requests)):
        initial = request_initial.get(off, 0)
        retried = request_retry.get(off, 0)
        terminal_probe = request_terminal_requests.get(off, 0)
        offset_evidence.append(dict(
            offset=off,
            initial_requests=initial,
            retry_requests=retried,
            terminal_probe_requests=terminal_probe,
            terminal_confirmations=request_terminal_confirmations.get(off, 0),
            empty_responses=request_empty_responses.get(off, 0),
            requests=initial + retried + terminal_probe,
        ))
    evidence_by_offset = {
        record['offset']: record for record in offset_evidence}
    nonempty_page_offsets = {
        off for off, size in zip(offsets, page_sizes) if size > 0}
    nonempty_page_offsets.update(
        off for off, size in zip(continuation_page_offsets,
                                 continuation_page_sizes)
        if size > 0)
    evidence_errors = []
    for off in sorted(nonempty_page_offsets):
        if evidence_by_offset[off]['requests'] <= 0:
            evidence_errors.append(
                f'non-empty page at offset {off} lacks request evidence')
        if (evidence_by_offset[off]['empty_responses'] >=
                evidence_by_offset[off]['requests']):
            evidence_errors.append(
                f'non-empty page at offset {off} has no non-empty response')
    for off in sorted(set(initial_failures) | set(recovered_failures)):
        if evidence_by_offset[off]['retry_requests'] <= 0:
            evidence_errors.append(
                f'failure at offset {off} lacks retry evidence')
    allowed_retry_offsets = (
        set(initial_failures) | nonempty_page_offsets |
        set(fixed_boundary_probe_requests) |
        set(continuation_probe_requests))
    for record in offset_evidence:
        if record['empty_responses'] > record['requests']:
            evidence_errors.append(
                f'offset {record["offset"]} has more empty responses than requests')
        if (record['retry_requests'] > 0 and
                record['offset'] not in allowed_retry_offsets):
            evidence_errors.append(
                f'retry evidence appears on unrelated offset {record["offset"]}')
    if evidence_errors:
        errors.extend(evidence_errors)
        complete = False
    pages_fetched = sum(record['requests'] for record in offset_evidence)
    expected_pages_fetched = (
        len(offsets) + retry_requests + terminal_requests)
    if pages_fetched != expected_pages_fetched:
        errors.append(
            'per-offset request evidence does not match aggregate page counts')
    return dict(
        rows=rows,
        offsets=offsets,
        pages=pages,
        status=status,
        max_offset=max_offset,
        limit=limit,
        pages_requested=len(offsets),
        pages_fetched=pages_fetched,
        pages_nonempty=sum(1 for off in offsets if pages.get(off)),
        pages_empty=sum(1 for off in offsets if not pages.get(off)),
        pages_retried=retry_requests,
        retry_requests=retry_requests,
        page_offsets=list(offsets),
        page_sizes=page_sizes,
        page_asset_ids=page_asset_ids,
        page_hashes=page_hashes,
        page_hashes_sha256=hashlib.sha256(
            '\n'.join(page_hashes).encode('utf-8')).hexdigest(),
        continuation_page_offsets=continuation_page_offsets,
        continuation_page_sizes=continuation_page_sizes,
        continuation_page_asset_ids=continuation_page_asset_ids,
        continuation_page_hashes=continuation_page_hashes,
        continuation_pages=continuation_records,
        continuation_pages_sha256=hashlib.sha256(
            json.dumps(continuation_records, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':')).encode('utf-8')).hexdigest(),
        offset_evidence=offset_evidence,
        fixed_boundary_probe_offsets=sorted(fixed_boundary_probe_requests),
        fixed_boundary_probe_requests=[
            fixed_boundary_probe_requests[off]
            for off in sorted(fixed_boundary_probe_requests)],
        fixed_boundary_probe_confirmations=[
            fixed_boundary_probe_confirmations[off]
            for off in sorted(fixed_boundary_probe_requests)],
        continuation_probe_offsets=sorted(continuation_probe_requests),
        continuation_probe_requests=[
            continuation_probe_requests[off]
            for off in sorted(continuation_probe_requests)],
        continuation_probe_confirmations=[
            continuation_probe_confirmations[off]
            for off in sorted(continuation_probe_requests)],
        terminal_requests=terminal_requests,
        terminal_confirmations=terminal_confirmations,
        terminal_offset_requests=[
            terminal_offset_requests.get(off, 0) for off in terminal_offsets],
        terminal_offset_confirmations=[
            terminal_offset_confirmations.get(off, 0) for off in terminal_offsets],
        empty_confirmations=empty_confirmations,
        terminal_confirm_pages=terminal_confirm_pages,
        max_retries=max_retries,
        initial_failures=sorted(initial_failures),
        recovered_failures=sorted(recovered_failures),
        recovered_empty_failures=recovered_empty_failures,
        ignored_far_tail_recovered_empty_failures=(
            ignored_far_tail_recovered_empty_failures),
        unresolved_failures=unresolved_failures,
        rows_fetched=len(rows),
        last_page=last,
        empty_history=empty_history,
        short_page_offsets=short_page_offsets,
        continuation_short_page_offsets=continuation_short_page_offsets,
        nonterminal_short_page_offsets=nonterminal_short_page_offsets,
        duplicate_assets=duplicate_assets,
        duplicate_asset_offsets=sorted(duplicate_asset_offsets),
        cross_page_duplicate_assets=cross_page_duplicate_assets,
        cross_page_duplicate_offsets=sorted(cross_page_duplicate_offsets),
        oversized_page_offsets=oversized_page_offsets,
        holes=holes,
        hole_count=len(holes),
        terminal_offsets=terminal_offsets,
        terminal_verified=terminal_verified,
        errors=[] if complete else errors,
        complete=complete,
    )

def _jsonl_bytes(rows):
    return ''.join(json.dumps(row, ensure_ascii=False) + '\n'
                   for row in rows).encode('utf-8')


def _atomic_write_bytes(path, payload):
    tmp = _stage_bytes(path, payload)
    try:
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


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


@contextlib.contextmanager
def _writer_lock(out):
    lock_path = out + '.publish.lock'
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    with open(lock_path, 'a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def publish_output(out, receipt_path, rows, receipt, complete, lock_held=False):
    """Publish a locked data+receipt pair with the receipt as commit marker.

    The lock is keyed to the canonical output.  Data is replaced before the
    receipt; readers must treat a missing or hash-mismatched receipt as an
    uncommitted output.  A complete scan without a receipt, or any incomplete
    scan, is written only to ``.partial`` paths and never becomes canonical.
    """
    canonical = bool(complete and receipt_path)
    data_path = out if canonical else out + '.partial'
    receipt_target = (receipt_path if canonical else
                      (receipt_path + '.partial' if receipt_path else None))
    if isinstance(rows, dict):
        ordered = [rows[asset] for asset in sorted(rows)]
    else:
        ordered = sorted(rows, key=lambda row: row.get('asset', ''))
    payload = _jsonl_bytes(ordered)
    updated = dict(receipt)
    updated['data_path'] = os.path.basename(data_path)
    updated['data_sha256'] = hashlib.sha256(payload).hexdigest()
    updated['published'] = canonical
    receipt_payload = None
    if receipt_target:
        receipt_payload = (
            json.dumps(updated, indent=1, sort_keys=True) + '\n').encode('utf-8')

    context = contextlib.nullcontext() if lock_held else _writer_lock(out)
    with context:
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


def _read_existing_rows(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path) as fh:
            return [json.loads(line) for line in fh if line.strip()]
    except Exception as exc:
        raise ValueError(f'could not read existing history {path}: {exc}') from exc


def _validated_existing_rows(out, receipt_path, max_offset):
    """Return only rows committed by a matching canonical receipt."""
    data_exists = os.path.exists(out)
    receipt_exists = bool(receipt_path and os.path.exists(receipt_path))
    if data_exists and not receipt_exists:
        raise ValueError(
            'closed canonical data has no matching receipt; ignoring uncommitted rows')
    if receipt_exists and not data_exists:
        raise ValueError('closed canonical receipt has no matching data file')
    if not data_exists:
        return []

    rows = _read_existing_rows(out)
    seen = set()
    for row in rows:
        asset = row.get('asset') if isinstance(row, dict) else None
        if not asset:
            raise ValueError('existing closed history has a row without asset')
        if asset in seen:
            raise ValueError(f'existing closed history has duplicate asset {asset}')
        seen.add(asset)

    try:
        with open(receipt_path, encoding='utf-8') as fh:
            receipt = json.load(fh)
    except Exception as exc:
        raise ValueError(
            f'could not read existing canonical receipt {receipt_path}: {exc}') from exc

    # Imported lazily because target_snapshot imports this module as its closed
    # fetcher contract.
    import target_snapshot as snapshot_contract

    expected = dict(snapshot_contract.receipt_expectations(
        '1970-01-02T00:00:00Z', window_hours=24.0)['closed'])
    expected['max_offset'] = int(max_offset)
    data_sha = hashlib.sha256()
    with open(out, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            data_sha.update(chunk)
    snapshot_contract._validate_closed_receipt(
        receipt, expected, rows, out, data_sha.hexdigest())
    return rows


def merge_and_publish(out, receipt_path, fetched, scan, max_offset):
    """Merge fresh closed history into the prior output under one writer lock."""
    with _writer_lock(out):
        existing = _validated_existing_rows(out, receipt_path, max_offset)
        merged, new_assets = merge_rows(existing, fetched)
        out_rows = [merged[asset] for asset in sorted(merged)]
        receipt = dict(
            schema_version=RECEIPT_SCHEMA_VERSION,
            kind=KIND,
            max_offset=max_offset,
            limit=LIMIT,
            pages_requested=scan['pages_requested'],
            pages_fetched=scan['pages_fetched'],
            pages_nonempty=scan['pages_nonempty'],
            pages_empty=scan['pages_empty'],
            pages_retried=scan['pages_retried'],
            retry_requests=scan['retry_requests'],
            page_offsets=scan['page_offsets'],
            page_sizes=scan['page_sizes'],
            page_asset_ids=scan['page_asset_ids'],
            page_hashes=scan['page_hashes'],
            page_hashes_sha256=scan['page_hashes_sha256'],
            continuation_page_offsets=scan['continuation_page_offsets'],
            continuation_page_sizes=scan['continuation_page_sizes'],
            continuation_page_asset_ids=scan['continuation_page_asset_ids'],
            continuation_page_hashes=scan['continuation_page_hashes'],
            continuation_pages=scan['continuation_pages'],
            continuation_pages_sha256=scan['continuation_pages_sha256'],
            offset_evidence=scan['offset_evidence'],
            fixed_boundary_probe_offsets=scan['fixed_boundary_probe_offsets'],
            fixed_boundary_probe_requests=scan['fixed_boundary_probe_requests'],
            fixed_boundary_probe_confirmations=(
                scan['fixed_boundary_probe_confirmations']),
            continuation_probe_offsets=scan['continuation_probe_offsets'],
            continuation_probe_requests=scan['continuation_probe_requests'],
            continuation_probe_confirmations=(
                scan['continuation_probe_confirmations']),
            terminal_requests=scan['terminal_requests'],
            terminal_confirmations=scan['terminal_confirmations'],
            terminal_offset_requests=scan['terminal_offset_requests'],
            terminal_offset_confirmations=scan['terminal_offset_confirmations'],
            empty_confirmations=scan['empty_confirmations'],
            terminal_confirm_pages=scan['terminal_confirm_pages'],
            max_retries=scan['max_retries'],
            initial_failures=scan['initial_failures'],
            recovered_failures=scan['recovered_failures'],
            recovered_empty_failures=scan['recovered_empty_failures'],
            ignored_far_tail_recovered_empty_failures=(
                scan['ignored_far_tail_recovered_empty_failures']),
            unresolved_failures=scan['unresolved_failures'],
            rows_fetched=len(out_rows),
            unique_rows=len(out_rows),
            published_rows=len(out_rows),
            fresh_rows_fetched=scan['rows_fetched'],
            existing_rows=len(existing),
            new_assets=new_assets,
            last_page=scan['last_page'],
            empty_history=scan['empty_history'],
            short_page_offsets=scan['short_page_offsets'],
            continuation_short_page_offsets=(
                scan['continuation_short_page_offsets']),
            nonterminal_short_page_offsets=(
                scan['nonterminal_short_page_offsets']),
            duplicate_assets=scan['duplicate_assets'],
            duplicate_asset_offsets=scan['duplicate_asset_offsets'],
            cross_page_duplicate_assets=scan['cross_page_duplicate_assets'],
            cross_page_duplicate_offsets=scan['cross_page_duplicate_offsets'],
            oversized_page_offsets=scan['oversized_page_offsets'],
            holes=scan['holes'][:100],
            hole_count=scan['hole_count'],
            terminal_offsets=scan['terminal_offsets'],
            terminal_verified=scan['terminal_verified'],
            errors=scan['errors'],
            complete=scan['complete'],
        )
        data_path, receipt = publish_output(
            out, receipt_path, out_rows, receipt, scan['complete'],
            lock_held=True)
    return data_path, receipt, len(existing), new_assets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='data/target_closed.jsonl')
    ap.add_argument('--workers', type=int, default=12)
    ap.add_argument('--receipt', default=None)
    ap.add_argument('--max-offset', type=int, default=DEFAULT_MAX_OFFSET,
                    help='scan offsets [0, max_offset); default covers the current '
                         'book with room for redemptions the API drops')
    a = ap.parse_args()

    scan = scan_closed(a.max_offset, workers=a.workers)
    fetched = scan['rows']
    try:
        data_path, receipt, existing_count, new_assets = merge_and_publish(
            a.out, a.receipt, fetched, scan, a.max_offset)
    except ValueError as exc:
        print(str(exc))
        raise SystemExit(2) from exc

    print(f"wrote {receipt['published_rows']} unique closed positions -> {data_path}  "
              f"fetched={scan['rows_fetched']} existing={existing_count} "
          f"new_assets={new_assets} complete={scan['complete']} "
          f"unresolved={len(scan['unresolved_failures'])}")
    if not receipt['published']:
        print(f"INCOMPLETE: holes={scan['hole_count']} "
              f"unresolved={scan['unresolved_failures'][:20]} "
              f"last_page={scan['last_page']} published={receipt['published']}",
              flush=True)
        raise SystemExit(2)


if __name__ == '__main__':
    main()
