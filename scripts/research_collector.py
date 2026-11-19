#!/usr/bin/env python3
"""One supervised public-data collector for the weather research lake.

The collector intentionally reuses the existing, tested low-level writers:

* ``recorder.py`` keeps the CLOB book and real-time trade tape current.
* ``sweeper.py`` keeps the authoritative per-condition public print history.
* ``weather.py`` publishes point-in-time weather probabilities.
* ``collect_wallet_activity`` synchronizes selected public wallets.

Only this process owns supervision and lifecycle.  It keeps one lock, writes a
heartbeat/state/manifest, and fails each source independently.  Large tape files
remain in ``data/tape`` and are catalogued in place; they are never copied.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect_wallet_activity as cwa

ROOT = Path(__file__).resolve().parent.parent
LAKE = ROOT / 'data' / 'lake'
TAPE = ROOT / 'data' / 'tape'
STOP = False


DEFAULT_WALLETS = [
    {
        'name': 'target',
        'address': '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d',
        'bootstrap': (
            'data/research/target_behavior_replication_2026-11-04/'
            'continuous/target_behavior_replication_20261108T1224Z/'
            'artifacts/stage_cy_h061_forward_conversion_tail_prereg_20261110T0834Z/'
            'ACTIVITY_ALL_FINAL.jsonl'
        ),
    },
    {
        'name': 'hightemptation',
        'address': '0x6011655c4afb76f36dd1b08a137a1ba73466b31e',
        'bootstrap': 'data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl',
    },
]


def _utc(ts: float | int | None = None) -> str:
    value = time.time() if ts is None else float(ts)
    return dt.datetime.fromtimestamp(value, dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_bytes_atomic(path: str | Path, payload: bytes) -> None:
    """Durably replace one file without exposing a torn write."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + target.name + '.', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        _fsync_dir(target.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json_atomic(path: str | Path, value: Any) -> None:
    payload = (json.dumps(value, indent=1, sort_keys=True, allow_nan=False) +
               '\n').encode('utf-8')
    write_bytes_atomic(path, payload)


def write_jsonl_atomic(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    payload = ''.join(
        json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False) +
        '\n' for row in rows).encode('utf-8')
    write_bytes_atomic(path, payload)


def read_json(path: str | Path, default: Any = None) -> Any:
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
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
                rows.append(row)
    except FileNotFoundError:
        return []
    return rows


def tail_jsonl_record(path: str | Path, chunk_size: int = 512 * 1024) -> dict[str, Any] | None:
    """Read the last valid JSON object without scanning a multi-GB tape."""
    target = Path(path)
    try:
        with open(target, 'rb') as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            pos = size
            data = b''
            while pos > 0:
                take = min(chunk_size, pos)
                pos -= take
                fh.seek(pos)
                data = fh.read(take) + data
                lines = data.splitlines()
                for raw in reversed(lines):
                    if not raw.strip():
                        continue
                    try:
                        row = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    return row if isinstance(row, dict) else None
    except FileNotFoundError:
        return None
    return None


def activity_row_key(row: dict[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def merge_activity_rows(existing: Iterable[dict[str, Any]],
                        new_rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Exact-row dedup with a deterministic timestamp order."""
    merged: dict[str, dict[str, Any]] = {}
    for row in list(existing) + list(new_rows):
        merged[activity_row_key(row)] = row
    return sorted(
        merged.values(),
        key=lambda row: (int(row.get('timestamp') or 0), activity_row_key(row)))


def _max_timestamp(rows: Iterable[dict[str, Any]]) -> int | None:
    values = [int(row['timestamp']) for row in rows
              if isinstance(row.get('timestamp'), int) and
              not isinstance(row.get('timestamp'), bool)]
    return max(values) if values else None


def sync_wallet(*, name: str, address: str, directory: str | Path,
                fetch_page: Callable[[int | None, int, str | None], Any],
                now: int, overlap_seconds: int = 3600,
                page_limit: int = cwa.PAGE_LIMIT,
                max_pages: int = 500) -> dict[str, Any]:
    """Incrementally merge one public wallet activity stream.

    ``fetch_page(start, end, cursor)`` is the transport boundary.  Every
    canonical publish is atomic.  An incomplete cursor walk writes only
    ``.partial`` artifacts and leaves the last complete store untouched.
    """
    address = str(address).lower()
    if not address.startswith('0x') or len(address) != 42:
        raise ValueError('wallet address must be 42-character hex')
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    activity_path = directory / 'activity.jsonl'
    receipt_path = directory / 'activity.receipt.json'
    existing = read_jsonl(activity_path)
    old_receipt = read_json(receipt_path, {}) or {}
    last_complete = old_receipt.get('last_complete_timestamp')
    if not isinstance(last_complete, int):
        last_complete = _max_timestamp(existing)
    start = (max(0, int(last_complete) - int(overlap_seconds))
             if isinstance(last_complete, int) else None)

    def page(cursor: str | None) -> Any:
        return fetch_page(start, int(now), cursor)

    new_rows, walk = cwa.collect_activity(
        page, user=address, start=start, end=int(now),
        page_limit=int(page_limit), max_pages=int(max_pages))
    for row in new_rows:
        if str(row.get('proxyWallet') or '').lower() != address:
            raise ValueError('activity row wallet does not match requested address')
    merged = merge_activity_rows(existing, new_rows)
    latest = _max_timestamp(merged)
    complete = bool(walk.get('complete'))

    prior_sync = old_receipt.get('synced_at_epoch')
    synced_at = int(now) if complete else prior_sync
    receipt = {
        'schema': 'wallet_activity_receipt_v1',
        'name': name,
        'wallet': address,
        'complete': complete,
        'status': 'complete' if complete else 'incomplete',
        'row_count': len(merged),
        'last_complete_timestamp': latest,
        'last_success_timestamp': latest if complete else old_receipt.get(
            'last_success_timestamp'),
        'synced_at_epoch': synced_at,
        'synced_at_utc': _utc(synced_at) if synced_at else None,
        'overlap_seconds': int(overlap_seconds),
        'sync': {
            'start': start,
            'end': int(now),
            'new_unique_rows': len(merge_activity_rows([], new_rows)),
            'walk': walk,
        },
    }
    if complete:
        write_jsonl_atomic(activity_path, merged)
        write_json_atomic(receipt_path, receipt)
    else:
        write_jsonl_atomic(str(activity_path) + '.partial', merged)
        write_json_atomic(str(receipt_path) + '.partial', receipt)
    return receipt


def bootstrap_wallet(*, name: str, address: str, directory: str | Path,
                     bootstrap_path: str | Path | None,
                     now: int) -> dict[str, Any] | None:
    """Seed a new wallet store once from an existing audited local artifact."""
    directory = Path(directory)
    activity_path = directory / 'activity.jsonl'
    if activity_path.exists() or not bootstrap_path:
        return None
    source = Path(bootstrap_path)
    if not source.is_absolute():
        source = ROOT / source
    if not source.exists():
        return None
    address = str(address).lower()
    rows = [row for row in read_jsonl(source)
            if str(row.get('proxyWallet') or '').lower() == address]
    rows = merge_activity_rows([], rows)
    latest = _max_timestamp(rows)
    if not rows:
        return None
    write_jsonl_atomic(activity_path, rows)
    receipt = {
        'schema': 'wallet_activity_receipt_v1',
        'name': name,
        'wallet': address,
        'complete': False,
        'status': 'seeded',
        'row_count': len(rows),
        'last_complete_timestamp': latest,
        'last_success_timestamp': latest,
        'synced_at_epoch': None,
        'synced_at_utc': None,
        'bootstrap_path': str(source.relative_to(ROOT)) if source.is_relative_to(ROOT)
        else str(source),
        'bootstrap_rows': len(rows),
    }
    write_json_atomic(directory / 'activity.receipt.json', receipt)
    return receipt


def source_health(name: str, path: str | Path, *, now: float,
                  max_age_seconds: float, timestamp_key: str | None = None,
                  override: str | None = None,
                  error: str | None = None) -> dict[str, Any]:
    """Describe one source without letting another source's success hide it."""
    target = Path(path)
    result: dict[str, Any] = {
        'name': name,
        'path': str(target),
        'exists': target.exists(),
        'status': override or 'missing',
        'error': error,
    }
    if not target.exists():
        return result
    stat = target.stat()
    age = max(0.0, float(now) - stat.st_mtime)
    result.update({
        'size': stat.st_size,
        'mtime': stat.st_mtime,
        'mtime_utc': _utc(stat.st_mtime),
        'age_seconds': round(age, 3),
    })
    if override:
        return result
    if timestamp_key:
        record = tail_jsonl_record(target)
        last_ts = record.get(timestamp_key) if record else None
        if isinstance(last_ts, (int, float)) and not isinstance(last_ts, bool):
            result['last_ts'] = last_ts
            result['last_ts_utc'] = _utc(last_ts)
    result['status'] = 'fresh' if age <= float(max_age_seconds) else 'stale'
    return result


@contextlib.contextmanager
def exclusive_lock(path: str | Path, pid: int | None = None):
    """Acquire the single collector lock or fail without taking ownership."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fh = open(target, 'a+', encoding='utf-8')
    try:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            fh.seek(0)
            owner = fh.read().strip() or 'unknown owner'
            raise CollectorAlreadyRunning(
                f'collector already running: {owner}') from exc
        fh.seek(0)
        fh.truncate()
        fh.write(json.dumps({
            'pid': int(pid if pid is not None else os.getpid()),
            'acquired_at_epoch': int(time.time()),
            'acquired_at_utc': _utc(),
        }, sort_keys=True) + '\n')
        fh.flush()
        os.fsync(fh.fileno())
        yield fh
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


class CollectorAlreadyRunning(RuntimeError):
    pass


def worker_commands(*, python: str = sys.executable,
                    root: str | Path = ROOT) -> dict[str, list[str]]:
    root = Path(root)
    long_run = str(10_000_000)
    return {
        'recorder': [
            python, str(root / 'scripts' / 'recorder.py'), '--minutes', long_run,
            '--book-every', '60', '--trade-every', '4',
            '--refresh-every', '1800',
        ],
        'sweeper': [
            python, str(root / 'scripts' / 'sweeper.py'), '--minutes', long_run,
            '--workers', '4', '--hours', '6', '--refresh-every', '1800',
            '--reuse-universe',
        ],
    }


def wallet_sync_command(*, python: str, script: str | Path,
                        wallet: dict[str, Any], now: int) -> list[str]:
    """Build the bounded one-shot wallet synchronization worker."""
    cmd = [
        python, str(script), 'sync-wallet',
        '--name', str(wallet['name']),
        '--address', str(wallet['address']).lower(),
        '--now', str(int(now)),
    ]
    if wallet.get('bootstrap'):
        cmd.extend(['--bootstrap', str(wallet['bootstrap'])])
    return cmd


def _make_fetch_page(address: str, *, proxy: str, timeout: float,
                     retries: int,
                     page_limit: int = cwa.PAGE_LIMIT):
    from urllib.parse import urlencode

    def fetch(start: int | None, end: int, cursor: str | None) -> Any:
        params: dict[str, Any] = {
            'user': address.lower(),
            'limit': int(page_limit),
            'sort_by': cwa.SORT_BY,
            'sort_direction': cwa.SORT_DIRECTION,
            'end': int(end),
        }
        if start is not None:
            params['start'] = int(start)
        if cursor:
            params['cursor'] = cursor
        return cwa._curl_json(
            f'{cwa.BASE}?{urlencode(params)}', proxy=proxy,
            timeout=float(timeout), retries=int(retries))
    return fetch


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def build_source_snapshot(*, now: float, wallets: list[dict[str, Any]]) -> dict[str, Any]:
    sources = {
        'books': source_health(
            'books', TAPE / 'books.jsonl', now=now, max_age_seconds=300,
            timestamp_key='ts'),
        'realtime_trades': source_health(
            'realtime_trades', TAPE / 'trades.jsonl', now=now,
            max_age_seconds=300, timestamp_key='ts'),
        'print_history': source_health(
            'print_history', TAPE / 'gt.jsonl', now=now,
            max_age_seconds=1800, timestamp_key='ts'),
        'universe': source_health(
            'universe', TAPE / 'universe.json', now=now,
            max_age_seconds=3600),
    }
    weather_candidates = sorted((ROOT / 'data' / 'weather').glob('probs_*.json'))
    weather_path = weather_candidates[-1] if weather_candidates else (
        ROOT / 'data' / 'weather' / 'probs_missing.json')
    sources['weather'] = source_health(
        'weather', weather_path, now=now, max_age_seconds=1800)
    for wallet in wallets:
        name = str(wallet['name'])
        directory = LAKE / 'wallets' / name
        sources[f'wallet:{name}'] = source_health(
            f'wallet:{name}', directory / 'activity.receipt.json',
            now=now, max_age_seconds=3600)
    sources['resolution_times'] = source_health(
        'resolution_times', LAKE / 'resolution_times.json',
        now=now, max_age_seconds=6 * 3600)
    return sources


def overall_status(sources: dict[str, dict[str, Any]]) -> str:
    statuses = {row.get('status') for row in sources.values()}
    if statuses <= {'fresh'}:
        return 'fresh'
    if statuses & {'failed'}:
        return 'failed'
    if statuses & {'stale', 'missing', 'incomplete', 'seeded'}:
        return 'degraded'
    return 'degraded'


def _catalog_entry(path: Path, *, timestamp_key: str | None = None,
                   small_hash: bool = False) -> dict[str, Any]:
    if not path.exists():
        return {'path': str(path), 'exists': False}
    stat = path.stat()
    entry: dict[str, Any] = {
        'path': str(path),
        'exists': True,
        'size': stat.st_size,
        'mtime_epoch': stat.st_mtime,
        'mtime_utc': _utc(stat.st_mtime),
        'sha256': None,
        'sha256_reason': 'large append-only tape; catalogued in place',
    }
    if timestamp_key:
        row = tail_jsonl_record(path)
        if row and timestamp_key in row:
            entry['last_ts'] = row[timestamp_key]
            entry['last_ts_utc'] = _utc(row[timestamp_key])
    if small_hash and stat.st_size <= 64 * 1024 * 1024:
        digest = hashlib.sha256()
        with open(path, 'rb') as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b''):
                digest.update(chunk)
        entry['sha256'] = digest.hexdigest()
        entry['sha256_reason'] = None
    return entry


def build_manifest(*, wallets: list[dict[str, Any]],
                   sources: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        'schema': 'research_lake_manifest_v1',
        'generated_at_epoch': int(time.time()),
        'generated_at_utc': _utc(),
        'root': str(ROOT),
        'policy': {
            'canonical_tape': 'data/tape',
            'no_duplication': True,
            'failed_source_isolation': True,
        },
        'tape': {
            'books': _catalog_entry(TAPE / 'books.jsonl', timestamp_key='ts'),
            'realtime_trades': _catalog_entry(
                TAPE / 'trades.jsonl', timestamp_key='ts'),
            'print_history': _catalog_entry(TAPE / 'gt.jsonl', timestamp_key='ts'),
            'universe_history': _catalog_entry(
                TAPE / 'universe_hist.jsonl', timestamp_key='ts'),
            'universe': _catalog_entry(TAPE / 'universe.json'),
        },
        'weather': {
            'ledger': _catalog_entry(
                ROOT / 'data' / 'weather' / 'pyes_ledger.jsonl',
                timestamp_key='ts'),
        },
        'resolutions': _catalog_entry(
            LAKE / 'resolution_times.json', small_hash=True),
        'wallets': {
            wallet['name']: {
                'address': wallet['address'],
                'activity': _catalog_entry(
                    LAKE / 'wallets' / wallet['name'] / 'activity.jsonl',
                    small_hash=True),
                'receipt': _catalog_entry(
                    LAKE / 'wallets' / wallet['name'] / 'activity.receipt.json',
                    small_hash=True),
            }
            for wallet in wallets
        },
        'source_status': sources,
        'overall_status': overall_status(sources),
    }


def write_heartbeat(state: dict[str, Any]) -> None:
    payload = (f"{state['updated_at_utc']} pid={state['collector_pid']} "
               f"status={state['status']}\n").encode()
    write_bytes_atomic(LAKE / 'HEARTBEAT', payload)


def _wallet_config(value: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    rows = value or DEFAULT_WALLETS
    out = []
    seen = set()
    for row in rows:
        address = str(row.get('address') or '').lower()
        name = str(row.get('name') or '').strip()
        if not name or not address.startswith('0x') or len(address) != 42:
            raise ValueError('wallet config requires name and 42-character address')
        if name in seen:
            raise ValueError(f'duplicate wallet name {name}')
        seen.add(name)
        out.append(dict(row, name=name, address=address))
    return out


def _run_bounded(label: str, command: list[str], *, timeout: float,
                 env: dict[str, str] | None = None,
                 stop_fn: Callable[[], bool] | None = None,
                 heartbeat_fn: Callable[[], None] | None = None) -> dict[str, Any]:
    """Run one one-shot task with a hard deadline and prompt cancellation."""
    started = time.time()
    stop_fn = stop_fn or (lambda: STOP)
    with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as out_fh, \
            tempfile.TemporaryFile(mode='w+', encoding='utf-8') as err_fh:
        proc = subprocess.Popen(
            command, cwd=ROOT, stdout=out_fh, stderr=err_fh,
            env=env, text=True)
        deadline = time.monotonic() + float(timeout)
        outcome = None
        while proc.poll() is None:
            if heartbeat_fn:
                heartbeat_fn()
            if stop_fn():
                outcome = 'cancelled'
                break
            if time.monotonic() >= deadline:
                outcome = 'timeout'
                break
            time.sleep(0.2)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        out_fh.seek(0)
        err_fh.seek(0)
        stdout = out_fh.read()
        stderr = err_fh.read()
    if outcome == 'cancelled':
        return {
            'label': label,
            'ok': False,
            'exit_code': proc.returncode,
            'error': 'cancelled by collector stop',
            'stdout_tail': stdout[-4000:],
            'stderr_tail': stderr[-4000:],
            'duration_seconds': round(time.time() - started, 3),
        }
    if outcome == 'timeout':
        return {
            'label': label,
            'ok': False,
            'exit_code': proc.returncode,
            'error': f'timeout after {timeout}s',
            'stdout_tail': stdout[-4000:],
            'stderr_tail': stderr[-4000:],
            'duration_seconds': round(time.time() - started, 3),
        }
    return {
        'label': label,
        'ok': proc.returncode == 0,
        'exit_code': proc.returncode,
        'error': None if proc.returncode == 0 else f'exit {proc.returncode}',
        'stdout_tail': stdout[-4000:],
        'stderr_tail': stderr[-4000:],
        'duration_seconds': round(time.time() - started, 3),
    }

def _task_failure(name: str, task: dict[str, Any]) -> tuple[str, str]:
    return name, str(task.get('error') or task.get('stderr_tail') or
                     f'exit {task.get("exit_code")}')


def run_collector(*, minutes: float | None, wallets: list[dict[str, Any]],
                  proxy: str, sync_every: float, weather_every: float,
                  resolution_every: float, use_weather: bool = True,
                  use_resolution: bool = True) -> int:
    LAKE.mkdir(parents=True, exist_ok=True)
    (LAKE / 'wallets').mkdir(parents=True, exist_ok=True)
    logs = LAKE / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    lock_path = LAKE / 'COLLECTOR.lock'
    started = time.time()
    deadline = None if not minutes or minutes <= 0 else started + minutes * 60
    task_state: dict[str, Any] = {}
    last_sync = 0.0
    last_weather = 0.0
    last_resolution = 0.0
    env = dict(os.environ, PYTHONUNBUFFERED='1')

    def working_heartbeat() -> None:
        write_heartbeat({
            'updated_at_utc': _utc(),
            'collector_pid': os.getpid(),
            'status': 'working',
        })

    with exclusive_lock(lock_path):
        children: dict[str, subprocess.Popen] = {}
        child_meta: dict[str, dict[str, Any]] = {}
        try:
            for name, command in worker_commands(root=ROOT).items():
                log_path = logs / f'{name}.log'
                log_fh = open(log_path, 'a', buffering=1)
                proc = subprocess.Popen(
                    command, cwd=ROOT, stdout=log_fh, stderr=subprocess.STDOUT,
                    env=env, text=True)
                children[name] = proc
                child_meta[name] = {
                    'pid': proc.pid,
                    'started_at_epoch': int(time.time()),
                    'started_at_utc': _utc(),
                    'restarts': 0,
                    'last_exit_code': None,
                    'log': str(log_path.relative_to(ROOT)),
                    'handle': log_fh,
                    'command': command,
                }

            now = time.time()
            initial_sources = build_source_snapshot(now=now, wallets=wallets)
            initial_state = {
                'schema': 'research_collector_state_v1',
                'collector_pid': os.getpid(),
                'started_at_epoch': int(started),
                'started_at_utc': _utc(started),
                'updated_at_epoch': int(now),
                'updated_at_utc': _utc(now),
                'status': overall_status(initial_sources),
                'sources': initial_sources,
                'workers': {
                    name: {k: v for k, v in meta.items() if k != 'handle'}
                    for name, meta in child_meta.items()
                },
                'tasks': task_state,
            }
            write_json_atomic(LAKE / 'STATE.json', initial_state)
            write_json_atomic(
                LAKE / 'MANIFEST.json',
                build_manifest(wallets=wallets, sources=initial_sources))
            write_heartbeat(initial_state)

            while not STOP:
                now = time.time()
                if deadline is not None and now >= deadline:
                    break

                if now - last_sync >= sync_every:
                    for wallet in wallets:
                        name = wallet['name']
                        key = f'wallet:{name}'
                        task = _run_bounded(
                            key,
                            wallet_sync_command(
                                python=sys.executable,
                                script=ROOT / 'scripts' / 'research_collector.py',
                                wallet=wallet, now=int(now)),
                            timeout=900, env=env,
                            heartbeat_fn=working_heartbeat)
                        receipt_path = LAKE / 'wallets' / name / 'activity.receipt.json'
                        receipt = read_json(receipt_path, {}) or {}
                        if task.get('ok') and receipt:
                            task.update({
                                'status': receipt.get('status'),
                                'row_count': receipt.get('row_count'),
                                'last_complete_timestamp': receipt.get(
                                    'last_complete_timestamp'),
                            })
                        else:
                            task['status'] = 'failed'
                        task['updated_at_utc'] = _utc(now)
                        task_state[key] = task
                    last_sync = now

                if use_weather and now - last_weather >= weather_every:
                    task = _run_bounded(
                        'weather', [sys.executable, str(ROOT / 'scripts' / 'weather.py')],
                        timeout=600, env=env,
                        heartbeat_fn=working_heartbeat)
                    task_state['weather'] = task
                    last_weather = now

                if use_resolution and now - last_resolution >= resolution_every:
                    # Resolution timestamps are best-effort and separately
                    # receipted.  A network failure never blocks market tape.
                    try:
                        universe = read_json(TAPE / 'universe.json', []) or []
                        conditions = sorted({
                            str(row.get('conditionId') or '').lower()
                            for row in universe
                            if isinstance(row, dict) and row.get('conditionId')
                        })
                        if conditions:
                            conditions_path = LAKE / 'conditions.json'
                            write_json_atomic(conditions_path, conditions)
                            task = _run_bounded(
                                'resolution_times', [
                                    sys.executable,
                                    str(ROOT / 'scripts' / 'fetch_resolution_times.py'),
                                    '--conditions-file', str(conditions_path),
                                    '--out', str(LAKE / 'resolution_times.json'),
                                    '--settled-cache',
                                    str(ROOT / 'data' / 'settled_cache.json'),
                                ], timeout=1800, env=env,
                                heartbeat_fn=working_heartbeat)
                            task_state['resolution_times'] = task
                        else:
                            task_state['resolution_times'] = {
                                'label': 'resolution_times', 'ok': False,
                                'status': 'failed',
                                'error': 'universe has no condition ids',
                            }
                    except Exception as exc:  # noqa: BLE001
                        task_state['resolution_times'] = {
                            'label': 'resolution_times', 'ok': False,
                            'status': 'failed',
                            'error': f'{type(exc).__name__}: {exc}',
                        }
                    last_resolution = now

                # Supervise child workers.  Restart with a bounded delay so a
                # permanently bad child cannot become a hot restart loop.
                for name, proc in list(children.items()):
                    code = proc.poll()
                    if code is None:
                        continue
                    meta = child_meta[name]
                    meta['last_exit_code'] = code
                    time.sleep(min(30.0, 2.0 ** min(5, meta['restarts'])))
                    if STOP:
                        break
                    meta['restarts'] += 1
                    old_handle = meta.get('handle')
                    if old_handle:
                        old_handle.close()
                    log_fh = open(ROOT / meta['log'], 'ab', buffering=0)
                    new_proc = subprocess.Popen(
                        meta['command'], cwd=ROOT, stdout=log_fh,
                        stderr=subprocess.STDOUT, env=env, text=True)
                    children[name] = new_proc
                    meta.update({
                        'pid': new_proc.pid,
                        'started_at_epoch': int(time.time()),
                        'started_at_utc': _utc(),
                        'handle': log_fh,
                    })

                sources = build_source_snapshot(now=now, wallets=wallets)
                for key, task in task_state.items():
                    if key in sources:
                        sources[key] = dict(
                            sources[key], status=(
                                'fresh' if task.get('ok', task.get('status') == 'complete')
                                else 'failed'),
                            error=task.get('error'))
                state = {
                    'schema': 'research_collector_state_v1',
                    'collector_pid': os.getpid(),
                    'started_at_epoch': int(started),
                    'started_at_utc': _utc(started),
                    'updated_at_epoch': int(now),
                    'updated_at_utc': _utc(now),
                    'status': overall_status(sources),
                    'sources': sources,
                    'workers': {
                        name: {k: v for k, v in meta.items() if k != 'handle'}
                        for name, meta in child_meta.items()
                    },
                    'tasks': task_state,
                    'strategy_order': [
                        'collect_tape', 'collect_print_history',
                        'annotate_weather', 'sync_resolutions',
                        'sync_wallets', 'run_historical_backtest',
                    ],
                }
                write_json_atomic(LAKE / 'STATE.json', state)
                write_json_atomic(
                    LAKE / 'MANIFEST.json',
                    build_manifest(wallets=wallets, sources=sources))
                write_heartbeat(state)
                time.sleep(5)
        finally:
            for proc in children.values():
                if proc.poll() is None:
                    proc.terminate()
            for proc in children.values():
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            for meta in child_meta.values():
                handle = meta.get('handle')
                if handle:
                    handle.close()
    return 0


def status_payload() -> dict[str, Any]:
    state = read_json(LAKE / 'STATE.json', {}) or {}
    heartbeat = None
    try:
        heartbeat = (LAKE / 'HEARTBEAT').read_text().strip()
    except FileNotFoundError:
        pass
    alive = _pid_alive(state.get('collector_pid'))
    status = state.get('status') or 'missing'
    if state and not alive:
        status = 'stopped'
    return {
        'schema': 'research_collector_status_v1',
        'status': status,
        'collector_alive': alive,
        'heartbeat': heartbeat,
        'state': state,
    }


def _parse_wallets(path: str | None) -> list[dict[str, Any]]:
    if not path:
        return _wallet_config(DEFAULT_WALLETS)
    value = read_json(path)
    if isinstance(value, dict):
        value = value.get('wallets')
    if not isinstance(value, list):
        raise SystemExit('wallet config must be a JSON list or {"wallets": [...]}')
    return _wallet_config(value)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command')
    run = sub.add_parser('run', help='run the single supervised collector')
    run.add_argument('--minutes', type=float, default=0,
                     help='0 means run until stopped')
    run.add_argument('--wallets', help='JSON wallet config')
    run.add_argument('--proxy', default=os.environ.get(
        'PM_PROXY', cwa.DEFAULT_PROXY))
    run.add_argument('--sync-every', type=float, default=300)
    run.add_argument('--weather-every', type=float, default=900)
    run.add_argument('--resolution-every', type=float, default=3600)
    run.add_argument('--no-weather', action='store_true')
    run.add_argument('--no-resolution', action='store_true')
    sync = sub.add_parser(
        'sync-wallet', help='one bounded wallet synchronization worker')
    sync.add_argument('--name', required=True)
    sync.add_argument('--address', required=True)
    sync.add_argument('--bootstrap', default=None)
    sync.add_argument('--now', type=int, required=True)
    sync.add_argument('--proxy', default=os.environ.get(
        'PM_PROXY', cwa.DEFAULT_PROXY))
    sync.add_argument('--timeout', type=float, default=30.0)
    sync.add_argument('--retries', type=int, default=4)
    sync.add_argument('--max-pages', type=int, default=500)
    sub.add_parser('status', help='print freshness and process state as JSON')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.command in (None, 'status'):
        print(json.dumps(status_payload(), indent=2, sort_keys=True))
        return 0
    if args.command == 'sync-wallet':
        directory = LAKE / 'wallets' / args.name
        bootstrap_wallet(
            name=args.name, address=args.address, directory=directory,
            bootstrap_path=args.bootstrap, now=args.now)
        receipt = sync_wallet(
            name=args.name, address=args.address, directory=directory,
            fetch_page=_make_fetch_page(
                args.address, proxy=args.proxy, timeout=args.timeout,
                retries=args.retries),
            now=args.now, overlap_seconds=3600,
            max_pages=args.max_pages)
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0 if receipt.get('complete') else 2
    if args.command == 'run':
        return run_collector(
            minutes=args.minutes,
            wallets=_parse_wallets(args.wallets),
            proxy=args.proxy,
            sync_every=args.sync_every,
            weather_every=args.weather_every,
            resolution_every=args.resolution_every,
            use_weather=not args.no_weather,
            use_resolution=not args.no_resolution)
    raise SystemExit(f'unknown command {args.command}')


def _handle_stop(_signum, _frame):
    global STOP
    STOP = True


signal.signal(signal.SIGINT, _handle_stop)
signal.signal(signal.SIGTERM, _handle_stop)


if __name__ == '__main__':
    raise SystemExit(main())
