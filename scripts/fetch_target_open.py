#!/usr/bin/env python3
"""Fetch a complete open-position snapshot with explicit saturation proof.

The /positions endpoint exposes offset pagination and each
(sortBy, sortDirection) scan is capped near 10,000 rows.  We scan both
directions of a sort.  If both directions terminate naturally, their asset
sets must agree.  A cap hit is not an exact-total proof: tied rows can make
both directions return the same capped subset even when more positions exist.
At least one direction must therefore follow a non-cap pagination path to a
confirmed terminal empty page; otherwise the view remains incomplete.  Other
sorts are retained as cross-checks but never allowed to add rows outside the
proven set.
"""
import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
import time

ADDR = '0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
BASE = 'https://data-api.polymarket.com'
PAGE_LIMIT = 500
CAP_ROWS = 10000
MAX_ROWS = 50000
EMPTY_CONFIRMATIONS = 3
PAGE_RETRIES = 5
MAX_PAGE_RETRIES = 4
PROOF_SORT = 'TOKENS'
KIND = 'target_open_union'
RECEIPT_SCHEMA_VERSION = 5
SORTS = ('CURRENT', 'INITIAL', 'TOKENS', 'CASHPNL', 'PERCENTPNL', 'PRICE',
         'AVGPRICE', 'TITLE', 'RESOLVING')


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


def page(sort, direction, off, limit=None):
    limit = PAGE_LIMIT if limit is None else int(limit)
    url = (f'{BASE}/positions?user={ADDR}&sizeThreshold=0&limit={limit}'
           f'&offset={off}&sortBy={sort}&sortDirection={direction}')
    return curl_json(url)


def _batch_error(batch, page_limit):
    if len(batch) > page_limit:
        return f'page returned {len(batch)} rows > limit {page_limit}'
    if batch and any(not isinstance(row, dict) or not row.get('asset')
                     for row in batch):
        return 'page contains a row without a valid asset'
    return None


def _asset_sha256(assets):
    payload = '\n'.join(sorted(str(asset) for asset in assets)).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _read_page(sort, direction, off, fetch_page, page_limit,
               empty_confirmations, sleep_fn, max_retries=MAX_PAGE_RETRIES):
    """Read one logical page and account for confirmations and retries."""
    empty_confirmations = int(empty_confirmations)
    if empty_confirmations <= 0:
        raise ValueError('empty_confirmations must be positive')
    requests = 0
    empty_responses = 0
    last_error = None
    for _ in range(int(max_retries)):
        batch = fetch_page(sort, direction, off)
        requests += 1
        if not isinstance(batch, list):
            last_error = 'non-200, invalid JSON, or unavailable page'
            sleep_fn(0.2)
            continue
        error = _batch_error(batch, page_limit)
        if error:
            return None, error, requests, requests, empty_responses, False
        if batch:
            return batch, None, requests, requests - 1, empty_responses, False

        empty_responses += 1
        confirmed = True
        for _confirm in range(empty_confirmations - 1):
            sleep_fn(0.2)
            probe = fetch_page(sort, direction, off)
            requests += 1
            if not isinstance(probe, list):
                confirmed = False
                last_error = 'empty confirmation was not a successful list'
                break
            error = _batch_error(probe, page_limit)
            if error:
                return None, error, requests, requests, empty_responses, False
            if probe:
                return probe, None, requests, requests - 1, empty_responses, False
            empty_responses += 1
        if confirmed:
            return [], None, requests, requests - 1, empty_responses, True
    return (None, last_error or 'page unavailable after retries', requests,
            requests, empty_responses, False)



def _fetch_direction(sort, direction, fetch_page=None, page_limit=None,
                     cap_rows=None, max_rows=None, empty_confirmations=None,
                     sleep_fn=None):
    fetch_page = fetch_page or page
    page_limit = PAGE_LIMIT if page_limit is None else int(page_limit)
    cap_rows = CAP_ROWS if cap_rows is None else int(cap_rows)
    max_rows = MAX_ROWS if max_rows is None else int(max_rows)
    empty_confirmations = (EMPTY_CONFIRMATIONS if empty_confirmations is None
                           else int(empty_confirmations))
    sleep_fn = sleep_fn or time.sleep
    if page_limit <= 0 or cap_rows <= 0 or max_rows <= 0:
        raise ValueError('page_limit, cap_rows, and max_rows must be positive')
    if empty_confirmations <= 0 or MAX_PAGE_RETRIES <= 0:
        raise ValueError('empty confirmations and page retries must be positive')

    rows = {}
    errors = []
    failed_offsets = []
    page_offsets = []
    page_sizes = []
    offset_evidence = []
    pages_fetched = 0
    logical_pages = 0
    retry_requests = 0
    terminal_confirmations = 0
    terminal_confirmation_offsets = []
    empty_responses = 0
    duplicate_assets = 0
    rows_fetched = 0
    offset = 0
    terminal = False
    cap_hit = False
    max_rows_hit = False
    fetched_beyond_cap = False

    while offset < max_rows:
        (batch, error, requests, retries, page_empty_responses,
         empty_confirmed) = _read_page(
            sort, direction, offset, fetch_page, page_limit,
            empty_confirmations, sleep_fn)
        pages_fetched += requests
        retry_requests += retries
        empty_responses += page_empty_responses
        offset_evidence.append(dict(
            offset=offset,
            size=len(batch) if isinstance(batch, list) else 0,
            requests=requests,
            retries=retries,
            empty_responses=page_empty_responses,
            terminal_confirmation=bool(
                not error and isinstance(batch, list) and not batch and
                empty_confirmed),
        ))
        if error:
            errors.append(f'{direction}@{offset}: {error}')
            failed_offsets.append(offset)
            break
        logical_pages += 1
        if not batch:
            terminal_confirmations += page_empty_responses
            terminal_confirmation_offsets.append(offset)
            if (offset >= cap_rows and len(rows) >= cap_rows and
                    not fetched_beyond_cap):
                cap_hit = True
            else:
                terminal = True
            break

        page_offsets.append(offset)
        page_sizes.append(len(batch))
        rows_fetched += len(batch)
        if offset >= cap_rows:
            fetched_beyond_cap = True
        for row in batch:
            asset = row['asset']
            if asset in rows:
                duplicate_assets += 1
            else:
                rows[asset] = row
        offset += len(batch)
        if offset >= max_rows:
            max_rows_hit = True

    stats = dict(
        unique_rows=len(rows),
        asset_ids=sorted(rows),
        asset_sha256=_asset_sha256(rows),
        rows_fetched=rows_fetched,
        pages_fetched=pages_fetched,
        logical_pages=logical_pages,
        retry_requests=retry_requests,
        terminal_confirmations=terminal_confirmations,
        terminal_confirmation_offsets=terminal_confirmation_offsets,
        empty_responses=empty_responses,
        page_offsets=page_offsets,
        page_sizes=page_sizes,
        offset_evidence=offset_evidence,
        empty_retries=retry_requests,
        duplicate_assets=duplicate_assets,
        terminal=terminal,
        cap_hit=cap_hit,
        max_rows_hit=max_rows_hit,
        failed_offsets=failed_offsets,
        errors=errors,
    )
    return rows, stats



def _sort_proof(asc_rows, asc_stats, desc_rows, desc_stats, cap_rows=None):
    cap_rows = CAP_ROWS if cap_rows is None else int(cap_rows)
    asc = set(asc_rows)
    desc = set(desc_rows)
    union = asc | desc
    intersection = asc & desc
    reason = None
    complete = False
    inferred_total = None

    if asc_stats.get('errors') or desc_stats.get('errors'):
        reason = 'one or both directions have unresolved page errors'
    elif asc_stats.get('duplicate_assets') or desc_stats.get('duplicate_assets'):
        reason = 'duplicate assets within a direction indicate unstable pagination'
    elif asc_stats.get('max_rows_hit') or desc_stats.get('max_rows_hit'):
        reason = 'hard scan limit reached before saturation'
    elif ((asc_stats.get('terminal') and asc_stats.get('cap_hit')) or
          (desc_stats.get('terminal') and desc_stats.get('cap_hit'))):
        reason = 'a direction cannot be both terminal and cap_hit'
    elif asc_stats.get('terminal') and desc_stats.get('terminal'):
        if asc == desc:
            # Two independently confirmed terminal scans agree, including the
            # legitimate empty-book case.  Emptiness is a proof only because
            # both directions exhausted pagination after repeated empty reads.
            complete = True
            inferred_total = len(asc)
            reason = 'both directions terminated with identical asset sets'
        else:
            reason = 'directions terminated with different asset sets'
    elif asc_stats.get('terminal') or desc_stats.get('terminal'):
        terminal_set = asc if asc_stats.get('terminal') else desc
        capped_set = desc if asc_stats.get('terminal') else asc
        if capped_set <= terminal_set and terminal_set:
            complete = True
            inferred_total = len(terminal_set)
            reason = 'one direction terminated and contains the capped direction'
        else:
            reason = 'terminal direction does not contain the capped direction'
    elif asc_stats.get('cap_hit') and desc_stats.get('cap_hit'):
        reason = (f'both directions hit the {cap_rows}-row cap; capped-set '
                  'overlap cannot prove an exact total or rule out tied hidden rows')
    else:
        reason = 'neither natural termination nor two-sided cap proof was established'

    return dict(
        complete=bool(complete),
        reason=reason,
        inferred_total=inferred_total,
        union=len(union),
        intersection=len(intersection),
    )


def fetch_sort_result(sort, workers=4):
    # Directions are intentionally fetched sequentially.  Parallel offsets
    # against a live sort order can skip rows while the order changes.
    del workers
    asc_rows, asc_stats = _fetch_direction(sort, 'ASC')
    desc_rows, desc_stats = _fetch_direction(sort, 'DESC')
    proof = _sort_proof(asc_rows, asc_stats, desc_rows, desc_stats)
    seen = dict(asc_rows)
    for asset, row in desc_rows.items():
        seen.setdefault(asset, row)
    failed = len(asc_stats['failed_offsets']) + len(desc_stats['failed_offsets'])
    stats = dict(
        unique=len(seen),
        asset_sha256=_asset_sha256(seen),
        rows_fetched=asc_stats['rows_fetched'] + desc_stats['rows_fetched'],
        pages_requested=2 * ((CAP_ROWS + PAGE_LIMIT - 1) // PAGE_LIMIT),
        pages_fetched=asc_stats['pages_fetched'] + desc_stats['pages_fetched'],
        logical_pages=asc_stats['logical_pages'] + desc_stats['logical_pages'],
        pages_retried=asc_stats['retry_requests'] + desc_stats['retry_requests'],
        retry_requests=asc_stats['retry_requests'] + desc_stats['retry_requests'],
        terminal_confirmations=(asc_stats['terminal_confirmations'] +
                                desc_stats['terminal_confirmations']),
        empty_retries=asc_stats['retry_requests'] + desc_stats['retry_requests'],
        failed_pages=failed,
        failed_offsets=asc_stats['failed_offsets'] + desc_stats['failed_offsets'],
        directions={'ASC': asc_stats, 'DESC': desc_stats},
        proof=proof,
    )
    return seen, failed, stats


def fetch_sort(sort, workers=4):
    return fetch_sort_result(sort, workers=workers)[0]


def combine_sort_results(results, proof_sort=PROOF_SORT):
    """Union all sorts, but require the canonical sort proof to cover them."""
    allm = {}
    per_sort = {}
    failed_pages = 0
    errors = []
    for sort in SORTS:
        if sort not in results:
            errors.append(f'{sort}: missing sort result')
            continue
        seen = results[sort]['seen']
        stats = results[sort]['stats']
        added = len(set(seen) - set(allm))
        entry = dict(stats)
        entry['unique'] = len(seen)
        entry['added'] = added
        per_sort[sort] = entry
        failed_pages += int(results[sort].get('failed', 0))
        allm.update(seen)
        for error in stats.get('errors', []):
            errors.append(f'{sort}:{error}')
        for direction, dstats in stats.get('directions', {}).items():
            for error in dstats.get('errors', []):
                errors.append(f'{sort}:{direction}:{error}')

    if proof_sort not in results:
        return dict(
            rows=allm, per_sort=per_sort, union=len(allm),
            failed_pages=failed_pages, errors=errors + [f'{proof_sort}: missing'],
            proof_sort=proof_sort, proof=dict(
                complete=False, reason='proof sort missing', inferred_total=None,
                union=0, intersection=0),
            proof_union=0, extra_assets_count=0, duplicate_assets=0,
            complete=False)

    proof_assets = set(results[proof_sort]['seen'])
    proof = results[proof_sort]['stats']['proof']
    extra_assets = set(allm) - proof_assets
    proof_union = len(proof_assets)
    duplicate_assets = sum(
        int(direction.get('duplicate_assets', 0))
        for entry in per_sort.values()
        for direction in entry.get('directions', {}).values())
    complete = bool(
        proof.get('complete') and failed_pages == 0 and not errors
        and duplicate_assets == 0
        and not extra_assets and proof.get('inferred_total') == proof_union
        and proof_union == len(allm))
    return dict(
        rows=allm,
        per_sort=per_sort,
        union=len(allm),
        failed_pages=failed_pages,
        errors=errors,
        proof_sort=proof_sort,
        proof=proof,
        proof_union=proof_union,
        extra_assets_count=len(extra_assets),
        duplicate_assets=duplicate_assets,
        complete=complete,
    )


def _jsonl_bytes(rows):
    return ''.join(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n'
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


def publish_output(out, receipt_path, rows, receipt, complete):
    """Publish a locked pair with receipt-last commit semantics.

    Canonical publication requires both a complete scan and a receipt.  Other
    runs use ``.partial`` data and receipt paths and leave the prior canonical
    pair untouched.  A canonical data file without its matching receipt hash is
    not a committed snapshot.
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='data/target_open.jsonl')
    ap.add_argument('--receipt', default=None)
    a = ap.parse_args()

    results = {}
    for sort in SORTS:
        seen, failed, stats = fetch_sort_result(sort)
        results[sort] = dict(seen=seen, failed=failed, stats=stats)
        print(f"{sort:10} unique={len(seen):6d} failed={failed:3d} "
              f"proof={stats['proof']['complete']}", flush=True)

    combined = combine_sort_results(results)
    receipt = dict(
        schema_version=RECEIPT_SCHEMA_VERSION,
        kind=KIND,
        sorts=list(SORTS),
        proof_sort=PROOF_SORT,
        page_limit=PAGE_LIMIT,
        cap_rows=CAP_ROWS,
        empty_confirmations=EMPTY_CONFIRMATIONS,
        page_retries=MAX_PAGE_RETRIES,
        per_sort=combined['per_sort'],
        union=combined['union'],
        failed_pages=combined['failed_pages'],
        errors=combined['errors'],
        proof=combined['proof'],
        proof_complete=bool(combined['proof'].get('complete')),
        proof_inferred_total=combined['proof'].get('inferred_total'),
        proof_union=combined['proof_union'],
        extra_assets_count=combined['extra_assets_count'],
        duplicate_assets=combined['duplicate_assets'],
        complete=bool(combined['complete']),
    )
    data_path, receipt = publish_output(
        a.out, a.receipt, combined['rows'], receipt, combined['complete'])

    print(f"union unique {combined['union']} complete={combined['complete']} "
          f"failed_pages={combined['failed_pages']} "
          f"extra_assets={combined['extra_assets_count']}", flush=True)
    if not receipt['published']:
        print(f"INCOMPLETE: open-position union did not prove saturation; "
              f"partial output {data_path}", flush=True)
        raise SystemExit(2)
    print('wrote', data_path)


if __name__ == '__main__':
    main()
