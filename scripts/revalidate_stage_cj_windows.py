#!/usr/bin/env python3
"""Re-fetch and byte-compare legacy Stage CJ / Stage BL activity windows.

These windows fed the Stage CJ prior-activity anchor used by H-082.  The
pre-fix fetcher fabricated terminal empty confirmations; this tool re-fetches
each schema-v5 ``empty_confirmed`` COMPLETE window with the fixed fetcher and
requires exact archived ``data_sha256`` and row-count equality.  It does not
modify the frozen Stage CJ artifacts or evaluate any outcome.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_activity_window as faw

SCHEMA = 'poly_weather.stage_cj_legacy_window_revalidation.v1'
TERMINAL = {'MATCH', 'MISMATCH_SHA', 'MISMATCH_ROWS', 'MISMATCH_SHA_AND_ROWS'}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()]


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def receipt_proof(record: dict[str, Any]) -> tuple[int, str]:
    status = record.get('receipt_status') or {}
    receipt = record.get('receipt')
    data: dict[str, Any] = {}
    if isinstance(receipt, dict):
        data = receipt
    # WINDOW_EVENTS stores the full receipt path; the caller may inject its
    # already-loaded receipt under ``_receipt``.
    data = record.get('_receipt') or data or {}
    try:
        schema = int(data.get('schema_version') or status.get('schema_version') or 0)
    except (TypeError, ValueError):
        schema = 0
    proof = str(data.get('next_offset_proof') or status.get('next_offset_proof') or '')
    return schema, proof


def select_windows(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    selected = []
    for record in records:
        if str(record.get('outcome') or '') != 'COMPLETE':
            continue
        schema, proof = receipt_proof(record)
        if schema <= 5 and proof == 'empty_confirmed':
            selected.append(dict(record))
    selected.sort(key=lambda row: (int(row['floor']), int(row['end'])))
    return selected


def _pages(record: dict[str, Any], default: int = 20) -> int:
    command = record.get('command') or []
    if isinstance(command, list):
        for index, token in enumerate(command):
            if token == '--pages' and index + 1 < len(command):
                try:
                    return max(1, int(command[index + 1]))
                except (TypeError, ValueError):
                    break
    return int(default)


FetchOne = Callable[[dict[str, Any], Path, Path], dict[str, Any]]


def default_fetch_one(record: dict[str, Any], data_path: Path,
                      receipt_path: Path) -> dict[str, Any]:
    return faw.fetch_window(
        int(record['end']), int(record['floor']), _pages(record),
        str(data_path), str(receipt_path))


def revalidate_one(record: dict[str, Any], *, artifact: Path, work_dir: Path,
                   fetch_one: FetchOne = default_fetch_one) -> dict[str, Any]:
    status = record.get('receipt_status') or {}
    original_rel = str(record.get('output') or '')
    original_path = artifact / original_rel
    original_sha = str(status.get('data_sha256') or '').lower()
    if not original_sha and original_path.is_file():
        original_sha = sha256_file(original_path)
    try:
        original_rows = int(status.get('row_count'))
    except (TypeError, ValueError):
        original_rows = -1
    name = Path(original_rel).name or f"activity_{record['floor']}_{record['end']}.jsonl"
    staged = work_dir / 'activity' / name
    staged_receipt = work_dir / 'activity' / (name[:-6] + '.receipt.json')
    staged.parent.mkdir(parents=True, exist_ok=True)
    started = utc_now()
    try:
        receipt = fetch_one(record, staged, staged_receipt)
    except Exception as exc:
        return {'schema': SCHEMA, 'floor': int(record['floor']), 'end': int(record['end']),
                'original_output': original_rel, 'original_sha256': original_sha,
                'original_row_count': original_rows, 'status': 'FETCH_ERROR',
                'error': f'{type(exc).__name__}: {exc}', 'started_utc': started,
                'finished_utc': utc_now()}
    new_sha = str(receipt.get('data_sha256') or '').lower()
    try:
        new_rows = int(receipt.get('row_count'))
    except (TypeError, ValueError):
        new_rows = -1
    file_sha = sha256_file(staged) if staged.is_file() else None
    file_rows = (sum(1 for line in staged.read_text(encoding='utf-8').splitlines()
                     if line.strip()) if staged.is_file() else None)
    complete = bool(receipt.get('complete') and receipt.get('published')
                    and receipt.get('errors') == [])
    sha_match = bool(new_sha and new_sha == original_sha and file_sha == new_sha)
    rows_match = bool(new_rows >= 0 and new_rows == original_rows
                      and file_rows == new_rows)
    if not complete:
        state = 'FETCH_INCOMPLETE'
    elif sha_match and rows_match:
        state = 'MATCH'
    elif not sha_match and rows_match:
        state = 'MISMATCH_SHA'
    elif sha_match and not rows_match:
        state = 'MISMATCH_ROWS'
    else:
        state = 'MISMATCH_SHA_AND_ROWS'
    return {'schema': SCHEMA, 'floor': int(record['floor']), 'end': int(record['end']),
            'original_output': original_rel, 'original_sha256': original_sha,
            'original_row_count': original_rows, 'new_sha256': new_sha,
            'new_row_count': new_rows, 'new_file_sha256': file_sha,
            'new_file_row_count': file_rows, 'sha_match': sha_match,
            'row_count_match': rows_match,
            'new_receipt_schema_version': receipt.get('schema_version'),
            'new_next_offset_proof': receipt.get('next_offset_proof'),
            'new_terminal_confirmations': receipt.get('terminal_confirmations'),
            'receipt': receipt, 'staged_data_path': str(staged),
            'staged_receipt_path': str(staged_receipt), 'status': state,
            'started_utc': started, 'finished_utc': utc_now()}


def run(artifact: Path, window_events: Path, work_dir: Path, *,
        fetch_one: FetchOne = default_fetch_one, limit: int | None = None,
        resume: bool = False, retry_errors: bool = False) -> dict[str, Any]:
    artifact = Path(artifact).resolve()
    window_events = Path(window_events).resolve()
    work_dir = Path(work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    records = load_jsonl(window_events)
    # Load full receipts so schema/proof selection is exact.
    for record in records:
        rel = record.get('receipt')
        if isinstance(rel, str):
            path = artifact / rel
            if path.is_file():
                try:
                    record['_receipt'] = json.loads(path.read_text(encoding='utf-8'))
                except Exception:
                    pass
    selected = select_windows(records)
    if not selected:
        raise RuntimeError('no legacy windows selected')
    journal = work_dir / 'REVALIDATION_ATTEMPTS.jsonl'
    latest = {}
    if resume and journal.is_file():
        for row in load_jsonl(journal):
            latest[(int(row['floor']), int(row['end']))] = row
    chosen = selected if limit is None else selected[:int(limit)]
    results = []
    attempted = 0
    for record in chosen:
        key = (int(record['floor']), int(record['end']))
        prior = latest.get(key)
        if prior and prior.get('status') in TERMINAL:
            results.append(prior); continue
        if prior and prior.get('status') in {'FETCH_ERROR', 'FETCH_INCOMPLETE'} and not retry_errors:
            results.append(prior); continue
        result = revalidate_one(record, artifact=artifact, work_dir=work_dir,
                                fetch_one=fetch_one)
        append_jsonl(journal, result)
        results.append(result); attempted += 1
    results.sort(key=lambda row: (int(row['floor']), int(row['end'])))
    (work_dir / 'REVALIDATION.jsonl').write_text(''.join(
        json.dumps(row, sort_keys=True, ensure_ascii=False) + '\n' for row in results),
        encoding='utf-8')
    counts = {}
    for row in results:
        counts[row['status']] = counts.get(row['status'], 0) + 1
    matched = counts.get('MATCH', 0)
    all_match = len(results) == len(selected) and matched == len(selected)
    summary = {'schema': SCHEMA, 'generated_utc': utc_now(),
               'artifact': str(artifact), 'window_events': str(window_events),
               'legacy_windows': len(selected), 'attempted_windows': attempted,
               'result_windows': len(results), 'matched_windows': matched,
               'status_counts': dict(sorted(counts.items())),
               'all_match': all_match, 'gate': 'exact data_sha256 AND row_count equal',
               'pnl_used': False, 'settlement_outcome_used': False,
               'orders_submitted': 0, 'live_account_orders_signed': 0,
               'credentials_read': 0}
    (work_dir / 'REVALIDATION_SUMMARY.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--window-events', required=True)
    parser.add_argument('--work-dir', required=True)
    parser.add_argument('--limit', type=int, default=None)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--retry-errors', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if args.dry_run:
        artifact = Path(args.artifact).resolve()
        records = load_jsonl(Path(args.window_events))
        for record in records:
            rel = record.get('receipt')
            if isinstance(rel, str):
                path = artifact / rel
                if path.is_file():
                    try: record['_receipt'] = json.loads(path.read_text(encoding='utf-8'))
                    except Exception: pass
        selected = select_windows(records)
        print(json.dumps({'legacy_windows': len(selected),
                          'first': selected[0] if selected else None,
                          'last': selected[-1] if selected else None}, indent=2,
                         sort_keys=True, default=str))
        return 0
    summary = run(Path(args.artifact), Path(args.window_events), Path(args.work_dir),
                  limit=args.limit, resume=args.resume, retry_errors=args.retry_errors)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary['all_match'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
