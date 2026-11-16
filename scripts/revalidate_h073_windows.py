#!/usr/bin/env python3
"""Re-fetch and byte-compare legacy H-073 activity windows.

The pre-2026-11-16 activity adapter fabricated three terminal empty
confirmations for a page whose server response already had ``has_more=false``.
The data rows may still be complete, but the receipt is not independent proof.
This tool re-fetches every schema-v5 ``empty_confirmed`` window with the fixed
fetcher, compares the archived ``data_sha256`` and row count, and (only when
every window matches) builds a derived artifact whose ACTIVITY_WINDOWS.jsonl
and legacy raw files are replaced by the re-fetched copies.

It never evaluates outcomes, reads PnL, places orders, or signs anything.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_activity_window as faw

SCHEMA = 'poly_weather.h073_legacy_window_revalidation.v1'
LEGACY_SCHEMA_MAX = 5
LEGACY_PROOF = 'empty_confirmed'
TERMINAL_STATUSES = {
    'MATCH', 'MISMATCH_SHA', 'MISMATCH_ROWS', 'MISMATCH_SHA_AND_ROWS',
}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            rows.append(json.loads(line))
    return rows


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def _receipt_schema(record: dict[str, Any]) -> int:
    try:
        return int((record.get('receipt') or {}).get('schema_version'))
    except (TypeError, ValueError):
        return 0


def is_legacy_window(record: dict[str, Any]) -> bool:
    receipt = record.get('receipt') or {}
    return (
        str(record.get('status') or '') == 'COMPLETE'
        and _receipt_schema(record) <= LEGACY_SCHEMA_MAX
        and str(receipt.get('next_offset_proof') or '') == LEGACY_PROOF
    )


def select_legacy_windows(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    selected = [dict(record) for record in records if is_legacy_window(record)]
    selected.sort(key=lambda row: (int(row['floor']), int(row['end']),
                                   str(row.get('data_path') or '')))
    return selected


def _pages_from_command(record: dict[str, Any], default: int = 30) -> int:
    command = record.get('command') or []
    if isinstance(command, list):
        for index, token in enumerate(command):
            if token == '--pages' and index + 1 < len(command):
                try:
                    return max(1, int(command[index + 1]))
                except (TypeError, ValueError):
                    break
    return int(default)


def canonical_set_sha256(path: Path) -> str:
    """Hash a row multiset independent of file row order.

    This is diagnostic only.  The acceptance gate is the exact archived
    ``data_sha256`` so a silent ordering change cannot pass as a match.
    """
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()]
    encoded = sorted(json.dumps(row, sort_keys=True, separators=(',', ':'),
                                ensure_ascii=False) for row in rows)
    digest = hashlib.sha256()
    for line in encoded:
        digest.update(line.encode('utf-8'))
        digest.update(b'\n')
    return digest.hexdigest()


def default_fetch_one(record: dict[str, Any], data_path: Path,
                      receipt_path: Path) -> dict[str, Any]:
    """Fetch one window with the fixed fetcher."""
    end = int(record['end'])
    floor = int(record['floor'])
    pages = _pages_from_command(record)
    receipt = faw.fetch_window(
        end, floor, pages, str(data_path), str(receipt_path),
        empty_confirmations=int((record.get('receipt') or {}).get(
            'empty_confirmations') or faw.EMPTY_CONFIRMATIONS))
    return receipt


FetchOne = Callable[[dict[str, Any], Path, Path], dict[str, Any]]


def revalidate_one(record: dict[str, Any], *, work_dir: Path,
                   fetch_one: FetchOne = default_fetch_one) -> dict[str, Any]:
    """Re-fetch one legacy window and compare its bytes and row count."""
    original_data = Path(record.get('data_path') or '')
    original_sha = str(record.get('data_sha256') or '').lower()
    try:
        original_rows = int(record.get('row_count'))
    except (TypeError, ValueError):
        original_rows = -1
    stem = original_data.name or f"{record.get('label','WINDOW')}_{record['floor']}_{record['end']}.jsonl"
    if not stem.endswith('.jsonl'):
        stem += '.jsonl'
    staged_data = work_dir / 'activity' / stem
    staged_receipt = work_dir / 'activity' / (stem[:-6] + '.receipt.json')
    staged_data.parent.mkdir(parents=True, exist_ok=True)

    started = utc_now()
    try:
        receipt = fetch_one(record, staged_data, staged_receipt)
    except Exception as exc:  # preserve every failure as evidence
        return {
            'schema': SCHEMA,
            'label': record.get('label'),
            'floor': int(record['floor']),
            'end': int(record['end']),
            'end_utc': record.get('end_utc'),
            'original_data_path': record.get('data_path'),
            'original_sha256': original_sha,
            'original_row_count': original_rows,
            'status': 'FETCH_ERROR',
            'error': f'{type(exc).__name__}: {exc}',
            'started_utc': started,
            'finished_utc': utc_now(),
        }

    if not isinstance(receipt, dict):
        return {
            'schema': SCHEMA,
            'label': record.get('label'),
            'floor': int(record['floor']),
            'end': int(record['end']),
            'end_utc': record.get('end_utc'),
            'original_data_path': record.get('data_path'),
            'original_sha256': original_sha,
            'original_row_count': original_rows,
            'status': 'FETCH_ERROR',
            'error': 'fetcher returned a non-object receipt',
            'started_utc': started,
            'finished_utc': utc_now(),
        }

    new_sha = str(receipt.get('data_sha256') or '').lower()
    try:
        new_rows = int(receipt.get('row_count'))
    except (TypeError, ValueError):
        new_rows = -1
    file_sha = sha256_file(staged_data) if staged_data.is_file() else None
    file_rows = (sum(1 for line in staged_data.read_text(encoding='utf-8').splitlines()
                     if line.strip()) if staged_data.is_file() else None)
    complete = bool(receipt.get('complete') and receipt.get('published')
                    and receipt.get('errors') == [])
    sha_match = bool(new_sha and new_sha == original_sha and file_sha == new_sha)
    rows_match = bool(new_rows >= 0 and new_rows == original_rows
                      and file_rows == new_rows)
    if not complete:
        status = 'FETCH_INCOMPLETE'
    elif sha_match and rows_match:
        status = 'MATCH'
    elif not sha_match and rows_match:
        status = 'MISMATCH_SHA'
    elif sha_match and not rows_match:
        status = 'MISMATCH_ROWS'
    else:
        status = 'MISMATCH_SHA_AND_ROWS'
    set_match = None
    if staged_data.is_file() and not sha_match:
        try:
            set_match = canonical_set_sha256(staged_data) == canonical_set_sha256(
                Path(record['_source_artifact']) / str(record['data_path']))
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            set_match = None
    return {
        'schema': SCHEMA,
        'label': record.get('label'),
        'floor': int(record['floor']),
        'end': int(record['end']),
        'end_utc': record.get('end_utc'),
        'original_data_path': record.get('data_path'),
        'original_sha256': original_sha,
        'original_row_count': original_rows,
        'new_sha256': new_sha,
        'new_row_count': new_rows,
        'new_file_sha256': file_sha,
        'new_file_row_count': file_rows,
        'sha_match': sha_match,
        'row_count_match': rows_match,
        'canonical_set_match': set_match,
        'new_receipt_schema_version': receipt.get('schema_version'),
        'new_next_offset_proof': receipt.get('next_offset_proof'),
        'new_terminal_confirmations': receipt.get('terminal_confirmations'),
        'new_pages_fetched': receipt.get('pages_fetched'),
        'new_retry_requests': receipt.get('retry_requests'),
        'status': status,
        'receipt': receipt,
        'staged_data_path': str(staged_data),
        'staged_receipt_path': str(staged_receipt),
        'started_utc': started,
        'finished_utc': utc_now(),
    }


def _latest_results(path: Path) -> dict[tuple[int, int, str], dict[str, Any]]:
    latest: dict[tuple[int, int, str], dict[str, Any]] = {}
    if not path.is_file():
        return latest
    for row in read_jsonl(path):
        key = (int(row['floor']), int(row['end']), str(row.get('original_data_path')))
        latest[key] = row
    return latest


def summarize(records: list[dict[str, Any]], results: list[dict[str, Any]],
              *, attempted: int) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for row in results:
        status = str(row.get('status') or 'UNKNOWN')
        counts[status] = counts.get(status, 0) + 1
    matched = sum(1 for row in results if row.get('status') == 'MATCH')
    all_match = bool(results) and matched == len(records) and len(results) == len(records)
    return {
        'schema': SCHEMA,
        'generated_utc': utc_now(),
        'legacy_windows': len(records),
        'attempted_windows': attempted,
        'result_windows': len(results),
        'matched_windows': matched,
        'status_counts': dict(sorted(counts.items())),
        'all_match': all_match,
        'revalidated_artifact_ready': all_match,
        'gate': 'exact data_sha256 AND row_count equal for every legacy window',
        'pnl_used': False,
        'settlement_outcome_used': False,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
    }


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True,
                              ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _link_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def build_revalidated_artifact(source: Path, destination: Path,
                               records: list[dict[str, Any]],
                               results: list[dict[str, Any]],
                               work_dir: Path) -> Path:
    """Build a derived artifact with re-fetched legacy bytes.

    Hardlinks are used for immutable large files; ``raw/activity`` is copied so
    the legacy raw files can be replaced without touching the source artifact.
    """
    if destination.exists():
        raise FileExistsError(f'destination exists: {destination}')
    if _is_within(destination, source):
        raise ValueError('destination must not be inside the source artifact')
    work_dir = work_dir.resolve()
    by_key = {(int(row['floor']), int(row['end']),
               str(row.get('original_data_path'))): row for row in results}
    for record in records:
        key = (int(record['floor']), int(record['end']),
               str(record.get('data_path')))
        result = by_key.get(key)
        if not result or result.get('status') != 'MATCH':
            raise RuntimeError(f'cannot build: window is not MATCH: {key}')

    destination.mkdir(parents=True)
    def skip(path: Path) -> bool:
        return _is_within(path, work_dir) or _is_within(path, destination)

    # Large immutable trees/files are linked, not copied.
    for child in source.iterdir():
        if child.name in {'ACTIVITY_WINDOWS.jsonl', 'raw'} or skip(child):
            continue
        target = destination / child.name
        if child.is_dir():
            for path in child.rglob('*'):
                if path.is_file() and not skip(path):
                    _link_or_copy(path, destination / path.relative_to(source))
        elif child.is_file():
            _link_or_copy(child, target)
    for path in (source / 'raw').rglob('*'):
        rel = path.relative_to(source)
        if not path.is_file() or skip(path):
            continue
        if rel.parts[:2] == ('raw', 'activity'):
            _copy_file(path, destination / rel)
        else:
            _link_or_copy(path, destination / rel)

    window_rows = []
    for record in read_jsonl(source / 'ACTIVITY_WINDOWS.jsonl'):
        key = (int(record['floor']), int(record['end']),
               str(record.get('data_path')))
        result = by_key.get(key)
        if result:
            updated = dict(record)
            updated['receipt'] = result['receipt']
            updated['data_sha256'] = result['new_sha256']
            updated['row_count'] = result['new_row_count']
            updated['revalidation'] = {
                'status': 'MATCH',
                'original_data_sha256': result['original_sha256'],
                'original_row_count': result['original_row_count'],
                'new_receipt_schema_version': result['new_receipt_schema_version'],
                'new_next_offset_proof': result['new_next_offset_proof'],
                'revalidated_utc': result['finished_utc'],
                'tool': 'revalidate_h073_windows.py',
            }
            window_rows.append(updated)
            _copy_file(Path(result['staged_data_path']),
                       destination / str(record['data_path']))
            receipt_target = record.get('receipt_path')
            if receipt_target:
                _copy_file(Path(result['staged_receipt_path']),
                           destination / str(receipt_target))
        else:
            window_rows.append(record)
    tmp = destination / 'ACTIVITY_WINDOWS.jsonl.tmp'
    with tmp.open('w', encoding='utf-8') as handle:
        for row in window_rows:
            handle.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + '\n')
    os.replace(tmp, destination / 'ACTIVITY_WINDOWS.jsonl')
    _copy_file(work_dir / 'REVALIDATION.jsonl',
               destination / 'REVALIDATION.jsonl')
    _copy_file(work_dir / 'REVALIDATION_SUMMARY.json',
               destination / 'REVALIDATION_SUMMARY.json')
    if (work_dir / 'LEGACY_SELECTION.json').is_file():
        _copy_file(work_dir / 'LEGACY_SELECTION.json',
                   destination / 'LEGACY_SELECTION.json')
    _write_json(destination / 'REVALIDATION_MANIFEST.json', {
        'schema': SCHEMA,
        'source_artifact': str(source),
        'created_utc': utc_now(),
        'legacy_windows_replaced': len(records),
        'gate': 'exact data_sha256 AND row_count equal',
        'source_artifact_untouched': True,
        'revalidated_artifact': True,
    })
    return destination


def run_revalidation(source: Path, work_dir: Path, *, fetch_one: FetchOne,
                     limit: int | None = None, resume: bool = False,
                     retry_errors: bool = False,
                     build_artifact: Path | None = None) -> dict[str, Any]:
    source = Path(source).resolve()
    work_dir = Path(work_dir).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f'source artifact is not a directory: {source}')
    if work_dir == source:
        raise ValueError('work directory must be separate from the source artifact')
    work_dir.mkdir(parents=True, exist_ok=True)
    journal = work_dir / 'REVALIDATION_ATTEMPTS.jsonl'
    windows_path = source / 'ACTIVITY_WINDOWS.jsonl'
    source_hash_before = sha256_file(windows_path)
    windows = select_legacy_windows(read_jsonl(windows_path))
    if not windows:
        raise RuntimeError('no legacy empty_confirmed windows found')
    for record in windows:
        record['_source_artifact'] = str(source)
    latest = _latest_results(journal) if resume else {}
    attempted = 0
    results: list[dict[str, Any]] = []
    selected = windows if limit is None else windows[:int(limit)]
    for record in selected:
        key = (int(record['floor']), int(record['end']),
               str(record.get('data_path')))
        prior = latest.get(key)
        if prior and prior.get('status') in TERMINAL_STATUSES:
            results.append(prior)
            continue
        if prior and prior.get('status') in {'FETCH_ERROR', 'FETCH_INCOMPLETE'} and not retry_errors:
            results.append(prior)
            continue
        result = revalidate_one(record, work_dir=work_dir, fetch_one=fetch_one)
        append_jsonl(journal, result)
        results.append(result)
        attempted += 1
    results.sort(key=lambda row: (int(row['floor']), int(row['end']),
                                  str(row.get('original_data_path'))))
    attempts_path = work_dir / 'REVALIDATION.jsonl'
    attempts_path.write_text(''.join(
        json.dumps(row, sort_keys=True, ensure_ascii=False) + '\n'
        for row in results), encoding='utf-8')
    source_hash_after = sha256_file(windows_path)
    source_stable = source_hash_before == source_hash_after
    summary = summarize(windows, results, attempted=attempted)
    if not source_stable:
        summary['all_match'] = False
        summary['revalidated_artifact_ready'] = False
    summary['limited_to'] = limit
    summary['source_artifact'] = str(source)
    summary['source_windows_sha256'] = source_hash_before
    summary['source_windows_sha256_after'] = source_hash_after
    summary['source_stable'] = source_stable
    summary['work_dir'] = str(work_dir)
    _write_json(work_dir / 'REVALIDATION_SUMMARY.json', summary)
    if build_artifact is not None:
        if not summary['all_match']:
            raise RuntimeError('refusing to build artifact: not all legacy windows match')
        build_revalidated_artifact(source, Path(build_artifact), windows,
                                   results, work_dir)
        summary['revalidated_artifact'] = str(Path(build_artifact).resolve())
        _write_json(work_dir / 'REVALIDATION_SUMMARY.json', summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True,
                        help='H-073 artifact containing ACTIVITY_WINDOWS.jsonl')
    parser.add_argument('--work-dir', required=True,
                        help='new output directory for re-fetched files and audit')
    parser.add_argument('--limit', type=int, default=None,
                        help='smoke-test limit; a limited run cannot build an artifact')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--retry-errors', action='store_true')
    parser.add_argument('--build-artifact', default=None,
                        help='destination for a derived revalidated artifact')
    parser.add_argument('--dry-run', action='store_true',
                        help='list selected legacy windows without fetching')
    args = parser.parse_args(argv)
    source = Path(args.artifact)
    windows = select_legacy_windows(read_jsonl(source / 'ACTIVITY_WINDOWS.jsonl'))
    if args.dry_run:
        work = Path(args.work_dir)
        work.mkdir(parents=True, exist_ok=True)
        selection = {
            'schema': SCHEMA,
            'created_utc': utc_now(),
            'source_artifact': str(source.resolve()),
            'activity_windows_sha256': sha256_file(source / 'ACTIVITY_WINDOWS.jsonl'),
            'legacy_windows': len(windows),
            'windows': [{
                'label': row.get('label'),
                'floor': int(row['floor']),
                'end': int(row['end']),
                'end_utc': row.get('end_utc'),
                'data_path': row.get('data_path'),
                'data_sha256': row.get('data_sha256'),
                'row_count': row.get('row_count'),
                'receipt_schema_version': _receipt_schema(row),
                'next_offset_proof': (row.get('receipt') or {}).get('next_offset_proof'),
            } for row in windows],
        }
        _write_json(work / 'LEGACY_SELECTION.json', selection)
        print(json.dumps({
            'legacy_windows': len(windows),
            'selection_manifest': str(work / 'LEGACY_SELECTION.json'),
            'first': {k: windows[0].get(k) for k in ('label', 'floor', 'end', 'data_path')} if windows else None,
            'last': {k: windows[-1].get(k) for k in ('label', 'floor', 'end', 'data_path')} if windows else None,
        }, indent=2, sort_keys=True))
        return 0
    summary = run_revalidation(
        source, Path(args.work_dir), fetch_one=default_fetch_one,
        limit=args.limit, resume=args.resume, retry_errors=args.retry_errors,
        build_artifact=Path(args.build_artifact) if args.build_artifact else None)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary['all_match'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
