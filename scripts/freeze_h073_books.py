#!/usr/bin/env python3
"""Atomically exclude post-freeze book rows from a derived H-073 artifact."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any

SCHEMA = 'poly_weather.h073_book_freeze.v1'
BOOK_FILES = ('BOOK_SNAPSHOTS.jsonl', 'BOOK_SNAPSHOT_ATTEMPTS.jsonl')


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _filter_file(path: Path, *, max_end_ts: int,
                 excluded_path: Path | None = None) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(path)
    source_sha = _sha256(path)
    tmp = path.with_name(path.name + '.freeze.tmp')
    stats: dict[str, Any] = {
        'path': path.name, 'source_sha256': source_sha,
        'source_rows': 0, 'kept_rows': 0, 'excluded_rows': 0,
        'first_excluded_ts': None, 'last_excluded_ts': None,
    }
    excluded_handle = (excluded_path.open('w', encoding='utf-8')
                       if excluded_path is not None else None)
    try:
        with path.open(encoding='utf-8') as source, tmp.open('w', encoding='utf-8') as target:
            for line_number, line in enumerate(source, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError('row is not an object')
                    snapshot_ts = int(row['snapshot_ts'])
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    raise ValueError(f'{path.name}:{line_number}: invalid snapshot_ts') from exc
                stats['source_rows'] += 1
                if snapshot_ts > int(max_end_ts):
                    stats['excluded_rows'] += 1
                    first = stats['first_excluded_ts']
                    stats['first_excluded_ts'] = (
                        snapshot_ts if first is None else min(first, snapshot_ts))
                    last = stats['last_excluded_ts']
                    stats['last_excluded_ts'] = (
                        snapshot_ts if last is None else max(last, snapshot_ts))
                    if excluded_handle is not None:
                        excluded_handle.write(line)
                    continue
                stats['kept_rows'] += 1
                target.write(line)
        if excluded_handle is not None:
            excluded_handle.close()
            excluded_handle = None
        os.replace(tmp, path)
    except Exception:
        if excluded_handle is not None:
            excluded_handle.close()
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        raise
    stats['filtered_sha256'] = _sha256(path)
    return stats


def freeze(artifact: Path, *, max_end_ts: int,
           manifest_path: Path | None = None) -> dict[str, Any]:
    artifact = Path(artifact)
    revalidation_manifest = artifact / 'REVALIDATION_MANIFEST.json'
    if not revalidation_manifest.is_file():
        raise ValueError(
            f'artifact is not a revalidated derived artifact: missing '
            f'REVALIDATION_MANIFEST.json in {artifact}')
    revalidation = json.loads(revalidation_manifest.read_text(encoding='utf-8'))
    if not isinstance(revalidation, dict) or revalidation.get(
            'revalidated_artifact') is not True:
        raise ValueError('REVALIDATION_MANIFEST.json does not attest a revalidated artifact')
    excluded_attempts = artifact / 'BOOK_POST_END_ATTEMPTS.jsonl'
    books = _filter_file(artifact / 'BOOK_SNAPSHOTS.jsonl',
                         max_end_ts=max_end_ts)
    attempts = _filter_file(artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl',
                            max_end_ts=max_end_ts,
                            excluded_path=excluded_attempts)
    manifest_path = Path(manifest_path) if manifest_path else artifact / 'BOOK_FREEZE.json'
    result = {
        'schema': SCHEMA,
        'status': 'COMPLETE',
        'created_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'cutoff_ts': int(max_end_ts),
        'books': books,
        'attempts': attempts,
        'excluded_attempts_path': excluded_attempts.name,
        'policy': 'exclude every book row and attempt with snapshot_ts > cutoff_ts',
        'operation': 'in_place_filter_of_derived_artifact_only',
        'pnl_used': False,
        'settlement_outcome_used': False,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': 0,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                             encoding='utf-8')
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True,
                        help='derived H-073 artifact to filter in place')
    parser.add_argument('--max-end-ts', required=True, type=int)
    parser.add_argument('--manifest', default=None)
    args = parser.parse_args()
    result = freeze(Path(args.artifact), max_end_ts=args.max_end_ts,
                    manifest_path=Path(args.manifest) if args.manifest else None)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
