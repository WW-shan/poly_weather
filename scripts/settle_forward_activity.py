#!/usr/bin/env python3
"""Run two complete refetch passes and require an identical activity union."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Iterable

import revalidate_h073_windows as rw

FetchOne = Callable[[dict[str, Any], Path, Path], dict[str, Any]]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()]


def load_observer(path: Path):
    spec = importlib.util.spec_from_file_location('h090_observer_union', path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'cannot load observer module: {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def select_intervals(records: Iterable[dict[str, Any]]) -> list[tuple[int, int, dict[str, Any]]]:
    grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        try:
            key = (int(record['floor']), int(record['end']))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('activity record has an invalid interval') from exc
        grouped.setdefault(key, []).append(record)
    selected = []
    for key in sorted(grouped):
        complete = [row for row in grouped[key]
                    if str(row.get('status') or '') == 'COMPLETE']
        selected.append((key[0], key[1], (complete or grouped[key])[-1]))
    return selected


def _validated_window(record: dict[str, Any], data_path: Path,
                      receipt_path: Path, receipt: Any) -> dict[str, Any]:
    if not isinstance(receipt, dict):
        raise RuntimeError('fetcher returned a non-object receipt')
    floor, end = int(record['floor']), int(record['end'])
    data_sha = sha256_file(data_path) if data_path.is_file() else None
    rows = (sum(1 for line in data_path.read_text(encoding='utf-8').splitlines()
                if line.strip()) if data_path.is_file() else None)
    complete = (
        receipt.get('complete') is True
        and receipt.get('published') is True
        and receipt.get('cap_hit') is False
        and receipt.get('errors') == []
        and int(receipt.get('cross_page_duplicate_count', -1)) == 0
        and int(receipt.get('floor', -1)) == floor
        and int(receipt.get('end', -1)) == end
        and int(receipt.get('schema_version', 0)) >= 6
        and receipt.get('next_offset_proof') in {'cursor_exhausted', 'below_floor', 'empty_confirmed'}
        and data_sha is not None
        and str(receipt.get('data_sha256') or '').lower() == data_sha
        and rows == int(receipt.get('row_count', -1))
    )
    if not complete:
        raise RuntimeError(f'activity refetch is incomplete for {floor}-{end}')
    return {
        'schema': 'poly_weather.settle_activity_window.v1',
        'label': record.get('label'),
        'status': 'COMPLETE',
        'floor': floor,
        'end': end,
        'end_utc': record.get('end_utc'),
        'data_path': str(data_path.relative_to(data_path.parents[2])),
        'data_sha256': data_sha,
        'row_count': rows,
        'receipt': receipt,
    }


def _write_summary(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _link_or_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def build_settled_artifact(source: Path, destination: Path,
                           pass_dir: Path) -> dict[str, Any]:
    """Build a derived artifact from the second settled refetch pass only."""
    source = Path(source).resolve()
    destination = Path(destination).resolve()
    pass_dir = Path(pass_dir).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir(parents=True)
    excluded = {
        'ACTIVITY_WINDOWS.jsonl', 'ACTIVITY_UNION.jsonl',
        'ACTIVITY_UNION_AUDIT.json', 'OBSERVER_STATE.json',
        'OBSERVER_EVENTS.jsonl', 'TERMINAL.json', 'OBSERVER.lock',
        'OBSERVER.launch.stdout.log', 'OBSERVER.launch.stderr.log',
        '__pycache__',
    }
    for child in source.iterdir():
        if child.name in excluded:
            continue
        if child.is_dir():
            for path in child.rglob('*'):
                if path.is_file() and 'raw/activity' not in str(path.relative_to(source)):
                    _link_or_copy(path, destination / path.relative_to(source))
        elif child.is_file():
            _link_or_copy(child, destination / child.name)
    for name in ('ACTIVITY_WINDOWS.jsonl', 'ACTIVITY_UNION.jsonl',
                 'ACTIVITY_UNION_AUDIT.json'):
        src = pass_dir / name
        if not src.is_file():
            raise FileNotFoundError(src)
        _link_or_copy(src, destination / name)
    for path in (pass_dir / 'raw/activity').rglob('*'):
        if path.is_file():
            _link_or_copy(path, destination / path.relative_to(pass_dir))
    manifest = {
        'schema': 'poly_weather.settle_forward_artifact.v1',
        'status': 'SETTLED',
        'source_artifact': str(source),
        'settle_pass': str(pass_dir),
        'revalidated_artifact': True,
        'source_artifact_untouched': True,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': 0,
    }
    (destination / 'REVALIDATION_MANIFEST.json').write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return manifest


def run_settle(source: Path, work_dir: Path, *, observer_path: Path,
               lookback_start_ts: int, max_end_ts: int,
               passes: int = 2, settle_seconds: int = 300,
               fetch_one: FetchOne | None = None,
               sleep_fn: Callable[[float], None] = time.sleep,
               build_artifact: Path | None = None) -> dict[str, Any]:
    if passes < 2:
        raise ValueError('settle audit requires at least two passes')
    if settle_seconds < 0:
        raise ValueError('settle_seconds must be non-negative')
    source = Path(source).resolve()
    work_dir = Path(work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=False)
    observer = load_observer(Path(observer_path))
    records = read_jsonl(source / 'ACTIVITY_WINDOWS.jsonl')
    intervals = select_intervals(records)
    if not intervals:
        raise RuntimeError('no activity intervals selected')
    fetch = fetch_one or rw.default_fetch_one
    union_hashes: list[str] = []
    pass_summaries: list[dict[str, Any]] = []
    for pass_index in range(passes):
        pass_dir = work_dir / f'pass_{pass_index + 1}'
        activity_dir = pass_dir / 'raw/activity'
        activity_dir.mkdir(parents=True)
        windows = []
        for floor, end, record in intervals:
            stem = f"{record.get('label') or 'WINDOW'}_{floor}_{end}"
            data_path = activity_dir / f'{stem}.jsonl'
            receipt_path = activity_dir / f'{stem}.receipt.json'
            receipt = fetch(record, data_path, receipt_path)
            windows.append(_validated_window(record, data_path, receipt_path, receipt))
        with (pass_dir / 'ACTIVITY_WINDOWS.jsonl').open('w', encoding='utf-8') as handle:
            for window in sorted(windows, key=lambda row: (
                    int(row['floor']), int(row['end']))):
                handle.write(json.dumps(window, sort_keys=True) + '\n')
        union_path = pass_dir / 'ACTIVITY_UNION.jsonl'
        audit_path = pass_dir / 'ACTIVITY_UNION_AUDIT.json'
        audit = observer.finalize_activity_union(
            windows, artifact=pass_dir, lookback_start_ts=lookback_start_ts,
            max_end_ts=max_end_ts, union_path=union_path, audit_path=audit_path)
        union_hash = sha256_file(union_path)
        union_hashes.append(union_hash)
        pass_summaries.append({
            'pass': pass_index + 1,
            'windows': len(windows),
            'union_rows': audit.get('deduplicated_rows'),
            'union_sha256': union_hash,
        })
        if pass_index and union_hash != union_hashes[0]:
            summary = {
                'schema': 'poly_weather.h090_settle_audit.v1',
                'status': 'DATA_INCOMPLETE',
                'reason': 'union changed between complete refetch passes',
                'union_hashes': union_hashes,
                'passes': pass_summaries,
            }
            _write_summary(work_dir / 'SETTLE_SUMMARY.json', summary)
            raise RuntimeError('union changed between complete refetch passes')
        if pass_index + 1 < passes:
            sleep_fn(settle_seconds)
    summary = {
        'schema': 'poly_weather.h090_settle_audit.v1',
        'status': 'SETTLED',
        'source_artifact': str(source),
        'lookback_start_ts': int(lookback_start_ts),
        'max_end_ts': int(max_end_ts),
        'passes': pass_summaries,
        'union_hashes': union_hashes,
        'settle_seconds': int(settle_seconds),
        'credentials_read': 0,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
    }
    if build_artifact is not None:
        manifest = build_settled_artifact(
            source, Path(build_artifact), work_dir / f'pass_{passes}')
        summary['revalidated_artifact'] = str(Path(build_artifact).resolve())
        summary['revalidation_manifest'] = manifest
    _write_summary(work_dir / 'SETTLE_SUMMARY.json', summary)
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--work-dir', required=True)
    parser.add_argument('--observer', required=True)
    parser.add_argument('--lookback-start-ts', required=True, type=int)
    parser.add_argument('--max-end-ts', required=True, type=int)
    parser.add_argument('--passes', type=int, default=2)
    parser.add_argument('--settle-seconds', type=int, default=300)
    parser.add_argument('--build-artifact', default=None)
    args = parser.parse_args(argv)
    summary = run_settle(
        Path(args.artifact), Path(args.work_dir), observer_path=Path(args.observer),
        lookback_start_ts=args.lookback_start_ts, max_end_ts=args.max_end_ts,
        passes=args.passes, settle_seconds=args.settle_seconds,
        build_artifact=Path(args.build_artifact) if args.build_artifact else None)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
