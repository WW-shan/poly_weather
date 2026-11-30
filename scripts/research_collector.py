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
import concurrent.futures
import datetime as dt
import fcntl
import heapq
import hashlib
import json
import math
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
STOP_DEADLINE: float | None = None
SHUTDOWN_BUDGET_SECONDS = 4.0


DEFAULT_WALLETS = [
    {
        'name': 'target',
        'address': '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d',
        # The old continuous artifact was purged as historical.  Keep the
        # address for explicit opt-in wallet sync, but do not point at a file
        # that no longer exists.
        'bootstrap': None,
    },
    {
        'name': 'hightemptation',
        'address': '0x6011655c4afb76f36dd1b08a137a1ba73466b31e',
        'bootstrap': 'data/research/wallet_hightemptation_2026-11-19/raw/activity.jsonl',
    },
]

# The strategy's execution window is measured in hours, not minutes.  A
# session must outlive the 3h lower bound so its L2 replay is not composed of
# tiny period rollovers with readiness gaps between generations.
L2_PERIOD_SECONDS = 86_400.0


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
    """Atomically write JSONL without materializing the complete payload."""
    _write_jsonl_atomic_with_stats(path, rows)


def _write_jsonl_atomic_with_stats(
        path: str | Path, rows: Iterable[dict[str, Any]]) -> tuple[int, int | None]:
    """Stream JSONL to a temporary file and return count and latest timestamp."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + target.name + '.', dir=target.parent)
    count = 0
    latest: int | None = None
    try:
        with os.fdopen(fd, 'wb') as fh:
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError('JSONL row is not an object')
                payload = json.dumps(
                    row, sort_keys=True, separators=(',', ':'),
                    allow_nan=False).encode('utf-8')
                fh.write(payload + b'\n')
                count += 1
                ts = row.get('timestamp')
                if isinstance(ts, int) and not isinstance(ts, bool):
                    latest = ts if latest is None else max(latest, ts)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        _fsync_dir(target.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return count, latest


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


def _iter_jsonl(path: str | Path):
    """Yield JSONL objects without retaining the complete file in memory."""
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
            yield row


def _activity_sort_key(row: dict[str, Any]) -> tuple[int, str]:
    raw = row.get('timestamp')
    try:
        timestamp = int(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('activity row timestamp is not an integer') from exc
    if isinstance(raw, bool):
        raise ValueError('activity row timestamp is not an integer')
    return timestamp, activity_row_key(row)


def _activity_file_stats(path: str | Path) -> dict[str, Any]:
    """Scan a canonical activity file once and verify its sort contract."""
    target = Path(path)
    if not target.exists():
        return {'rows': 0, 'max_ts': None, 'sorted': True}
    rows = 0
    max_ts: int | None = None
    previous: tuple[int, str] | None = None
    ordered = True
    for row in _iter_jsonl(target):
        key = _activity_sort_key(row)
        if previous is not None and key < previous:
            ordered = False
        previous = key
        rows += 1
        max_ts = key[0] if max_ts is None else max(max_ts, key[0])
    return {'rows': rows, 'max_ts': max_ts, 'sorted': ordered}


def _merge_activity_file_atomic(
        *, existing_path: str | Path, new_rows: Iterable[dict[str, Any]],
        output_path: str | Path,
        existing_stats: dict[str, Any] | None = None) -> tuple[int, int | None]:
    """Merge two sorted activity streams with a disk-backed atomic replace."""
    existing_path = Path(existing_path)
    stats = existing_stats or _activity_file_stats(existing_path)
    if not stats['sorted']:
        raise ValueError(f'activity file is not sorted: {existing_path}')
    ordered_new = sorted(new_rows, key=_activity_sort_key)
    existing = _iter_jsonl(existing_path) if existing_path.exists() else iter(())
    merged = heapq.merge(existing, ordered_new, key=_activity_sort_key)
    previous_key: str | None = None

    def unique_rows():
        nonlocal previous_key
        for row in merged:
            key = activity_row_key(row)
            # Both inputs are sorted by (timestamp, exact-row key), so all
            # occurrences of an exact duplicate are adjacent.  Keeping every
            # historical key in ``seen`` made this otherwise streaming merge
            # O(file size) in memory (17 MB at only 30k rows; the canonical
            # wallet files are already tens of MB).
            if key == previous_key:
                continue
            previous_key = key
            yield row

    return _write_jsonl_atomic_with_stats(output_path, unique_rows())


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
    existing_stats = _activity_file_stats(activity_path)
    old_receipt = read_json(receipt_path, {}) or {}
    last_complete = old_receipt.get('last_complete_timestamp')
    if not isinstance(last_complete, int):
        last_complete = existing_stats.get('max_ts')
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
    new_unique_rows = len({activity_row_key(row) for row in new_rows})
    complete = bool(walk.get('complete'))

    prior_sync = old_receipt.get('synced_at_epoch')
    synced_at = int(now) if complete else prior_sync
    receipt = {
        'schema': 'wallet_activity_receipt_v1',
        'name': name,
        'wallet': address,
        'complete': complete,
        'status': 'complete' if complete else 'incomplete',
        'synced_at_epoch': synced_at,
        'synced_at_utc': _utc(synced_at) if synced_at else None,
        'overlap_seconds': int(overlap_seconds),
        'sync': {
            'start': start,
            'end': int(now),
            'new_unique_rows': new_unique_rows,
            'walk': walk,
        },
    }
    output_path = activity_path if complete else Path(str(activity_path) + '.partial')
    row_count, latest = _merge_activity_file_atomic(
        existing_path=activity_path, new_rows=new_rows,
        output_path=output_path, existing_stats=existing_stats)
    receipt.update({
        'row_count': row_count,
        'last_complete_timestamp': latest,
        'last_success_timestamp': latest if complete else old_receipt.get(
            'last_success_timestamp'),
    })
    if complete:
        write_json_atomic(receipt_path, receipt)
    else:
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


def trade_feed_health(tape_path: str | Path, liveness_path: str | Path, *,
                      now: float, max_age_seconds: float,
                      timestamp_key: str = 'ts') -> dict[str, Any]:
    """Distinguish a quiet trade feed from stale or actively failing data.

    A recent trade remains the primary freshness proof.  If the tape is quiet,
    a recent successful poll of a valid (possibly empty) API envelope proves
    liveness without inventing a row.  A recent failed poll always fails closed.
    """
    current = float(now)
    threshold = max(1.0, float(max_age_seconds))
    result = source_health(
        'realtime_trades', tape_path, now=current,
        max_age_seconds=threshold, timestamp_key=timestamp_key)
    result['tape_status'] = result.get('status')
    result['tape_age_seconds'] = result.get('age_seconds')
    result['freshness_basis'] = (
        'recent_trade' if result.get('status') == 'fresh' else None)

    liveness_file = Path(liveness_path)
    result['feed_status_path'] = str(liveness_file)
    payload = read_json(liveness_file, None)
    if not isinstance(payload, dict):
        if result.get('status') == 'stale':
            result['error'] = (
                'trade tape is stale and no valid feed liveness receipt exists')
        return result

    attempt = payload.get('last_attempt_epoch')
    success = payload.get('last_success_epoch')
    failures = payload.get('consecutive_failures', 0)
    if not isinstance(failures, int) or isinstance(failures, bool):
        failures = None
    feed_status = payload.get('status')
    feed_error = payload.get('last_error')
    result.update({
        'feed_status': feed_status,
        'feed_last_attempt_epoch': attempt,
        'feed_last_success_epoch': success,
        'feed_consecutive_failures': failures,
        'feed_last_error': feed_error,
        'feed_successful_empty_poll': bool(
            payload.get('successful_empty_poll')),
    })
    if isinstance(attempt, (int, float)) and not isinstance(attempt, bool):
        result['feed_attempt_age_seconds'] = round(
            max(0.0, current - float(attempt)), 3)
        recent_attempt = current - float(attempt) <= threshold
    else:
        recent_attempt = False
    if isinstance(success, (int, float)) and not isinstance(success, bool):
        result['feed_success_age_seconds'] = round(
            max(0.0, current - float(success)), 3)
        recent_success = current - float(success) <= threshold
    else:
        recent_success = False

    if recent_attempt and (
            feed_status not in {None, 'fresh'}
            or (failures is not None and failures > 0)):
        result['status'] = 'incomplete'
        result['freshness_basis'] = 'failed_poll'
        result['error'] = (
            f'trade feed poll failed: {feed_error or "no error detail"}')
        return result

    if result.get('status') == 'stale':
        if (recent_attempt and recent_success and feed_status == 'fresh'
                and failures == 0):
            result['status'] = 'fresh'
            result['freshness_basis'] = 'successful_empty_poll'
            result['error'] = None
        else:
            result['error'] = (
                'trade tape is stale and the feed has no recent successful poll')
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
            '--refresh-every', '1800', '--no-extra',
        ],
        'sweeper': [
            python, str(root / 'scripts' / 'sweeper.py'), '--minutes', long_run,
            '--workers', '2', '--hours', '6', '--refresh-every', '1800',
            '--reuse-universe',
        ],
        'l2': [
            python, str(root / 'scripts' / 'clob_l2_recorder.py'),
            '--output-dir', str(root / 'data' / 'tape' / 'l2'),
            '--status-path', str(root / 'data' / 'lake' / 'l2_status.json'),
            '--universe-path', str(
                root / 'data' / 'tape' / 'target_active_l2_universe.json'),
            '--catalog-baseline-path', str(
                root / 'data' / 'tape' /
                'target_active_catalog_baseline.json'),
            '--membership-supplement-path', str(
                root / 'data' / 'tape' /
                'target_active_l2_membership.json'),
            '--period-seconds', str(int(L2_PERIOD_SECONDS)),
            '--ready-timeout', '90',
            '--max-assets-per-shard', '320',
            '--replicas-per-shard', '2',
            '--replica-reorder-ms', '5000',
            '--catalog-interval', '10',
            '--activity-interval', '2',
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


def collect_cumulative_conditions(
        *,
        tape: str | Path = TAPE,
        settled_path: str | Path = ROOT / 'data' / 'settled_cache.json',
        existing_path: str | Path | None = None) -> list[str]:
    """Return the strategy-scoped condition ids ever admitted to the tape.

    The frozen strategy only uses ``highest-temperature`` markets admitted at
    ``vol24 >= 500``.  Resolution refreshes must cover those markets after they
    leave the live universe, but unrelated rain/politics/crypto conditions must
    not bloat every hourly scan.  The explicit persisted policy marker keeps a
    market in scope after its current 24-hour volume drops.

    A torn final history line is ignored because the recorder may be appending
    it; any earlier malformed line fails closed.  ``existing_path`` remains in
    the signature for compatibility, but a legacy unscoped list is not trusted
    as strategy evidence.
    """
    ids: set[str] = set()

    def add(value: Any) -> None:
        cond = str(value or '').strip().lower()
        if cond:
            ids.add(cond)

    def in_strategy_scope(row: Any) -> bool:
        if not isinstance(row, dict):
            return False
        policy = str(row.get('policy') or '')
        family = 'highest-temperature' in (
            str(row.get('slug') or '') + ' ' + str(row.get('event') or ''))
        if policy == 'highest-temperature>=500':
            return True
        if not family:
            return False
        try:
            volume = float(row.get('vol24') or 0)
        except (TypeError, ValueError, OverflowError):
            return False
        return math.isfinite(volume) and volume >= 500.0

    universe = read_json(Path(tape) / 'universe.json', []) or []
    if isinstance(universe, list):
        for row in universe:
            if in_strategy_scope(row):
                add(row.get('conditionId'))

    history_path = Path(tape) / 'universe_hist.jsonl'
    try:
        with history_path.open('rb') as fh:
            for line_number, raw in enumerate(fh, 1):
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw.decode('utf-8'))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    if not raw.endswith(b'\n'):
                        break
                    raise ValueError(
                        f'{history_path}:{line_number}: invalid JSON') from exc
                if not isinstance(row, dict):
                    continue
                for item in row.get('rows') or []:
                    if in_strategy_scope(item):
                        add(item.get('conditionId'))
    except FileNotFoundError:
        pass

    return sorted(ids)


DATELINE_EVENT = __import__('re').compile(
    r'^events_(\d{8})(?:_[0-9a-f]{32})?\.jsonl$')


def latest_l2_event_file(root: str | Path = TAPE / 'l2') -> Path | None:
    """Return the most recently written L2 event file.

    Session ids are random, so file-name ordering says nothing about which
    session is live.  An old lexicographically-later hash file used to hide the
    active writer and make the collector report a healthy stream as incomplete.
    """
    files = []
    for path in Path(root).glob('events_*.jsonl'):
        if DATELINE_EVENT.fullmatch(path.name) and path.is_file():
            files.append(path)
    return max(files, key=lambda path: (path.stat().st_mtime_ns, path.name)) \
        if files else None


L2_MARKET_EVENT_TYPES = frozenset({
    'book', 'book_empty', 'price_change', 'last_trade_price',
    'tick_size_change',
})


def l2_events_health(path: str | Path, *, now: float,
                     max_age_seconds: float) -> dict[str, Any]:
    """Require a recent market event, not only a fresh session boundary."""
    result = source_health(
        'l2_events', path, now=now, max_age_seconds=max_age_seconds,
        timestamp_key='received_ts')
    if result.get('status') == 'missing':
        return result
    record = tail_jsonl_record(path)
    schema = record.get('schema') if isinstance(record, dict) else None
    event = record.get('event') if isinstance(record, dict) else None
    event_type = event.get('event_type') if isinstance(event, dict) else None
    result.update({
        'last_record_schema': schema,
        'last_event_type': str(event_type) if event_type else None,
    })
    if result.get('status') == 'stale':
        return result
    if schema != 'poly_weather.clob_market_event_v1' or event_type not in L2_MARKET_EVENT_TYPES:
        result.update({
            'status': 'incomplete',
            'error': (
                'latest L2 record is not a market event '
                f'(schema={schema!r}, event_type={event_type!r})'),
        })
        return result
    result['status'] = 'fresh'
    return result


def resolution_times_health(path: str | Path, *, now: float,
                            max_age_seconds: float) -> dict[str, Any]:
    """Fail closed when the resolution sidecar has incomplete semantic facts."""
    result = source_health(
        'resolution_times', path, now=now, max_age_seconds=max_age_seconds)
    if result.get('status') == 'missing':
        return result
    value = read_json(path, {})
    if not isinstance(value, dict):
        result.update({
            'status': 'failed',
            'error': 'invalid resolution_times JSON object',
        })
        return result

    conditions = value.get('conditions')
    resolved = value.get('resolved')
    missing_raw = value.get('missing_settled')
    scan_raw = value.get('scan_errors')
    times = value.get('times')
    valid_counts = all(
        isinstance(item, int) and not isinstance(item, bool) and item >= 0
        for item in (conditions, resolved)
    )
    if not valid_counts or not isinstance(missing_raw, list) or not isinstance(scan_raw, list):
        result.update({
            'status': 'failed',
            'error': 'resolution_times lacks valid counts, missing_settled, or scan_errors',
        })
        return result
    if not isinstance(times, dict):
        result.update({
            'status': 'failed',
            'error': 'resolution_times times must be an object',
        })
        return result

    missing = [str(item) for item in missing_raw if item]
    scan_errors = [str(item) for item in scan_raw if item]
    result.update({
        'conditions': conditions,
        'resolved': resolved,
        'missing_settled': len(missing),
        'scan_errors': len(scan_errors),
        'missing_settled_conditions': missing[:10],
        'scan_error_messages': scan_errors[:3],
    })
    issues: list[str] = []
    if int(resolved) != len(times):
        issues.append(
            f'resolved count {resolved} does not match times entries {len(times)}')
    if int(resolved) > int(conditions):
        issues.append(f'resolved {resolved} exceeds conditions {conditions}')
    if missing:
        issues.append(
            f'{len(missing)} settled conditions lack an exact resolution timestamp')
    if scan_errors:
        issues.append(f'{len(scan_errors)} resolution scan error(s): {scan_errors[0]}')
    if issues:
        result.update({
            'status': 'incomplete',
            'error': '; '.join(issues),
        })
        return result
    if result.get('status') == 'stale':
        return result
    result['status'] = 'fresh'
    return result


def l2_status_health(path: str | Path, *, now: float,
                     max_age_seconds: float) -> dict[str, Any]:
    """Health for the L2 recorder, failing closed on partial readiness.

    The stream can be alive but only subscribed to a subset of the requested
    tokens.  That is unsafe for replay: a missing token would look like a gap
    or an empty book.  Treat ``ready_tokens < registered_tokens`` as
    incomplete rather than fresh.
    """
    result = source_health(
        'l2_status', path, now=now, max_age_seconds=max_age_seconds)
    if result.get('status') in {'missing'}:
        return result
    value = read_json(path, {})
    if not isinstance(value, dict):
        result.update({'status': 'failed', 'error': 'invalid L2 status JSON'})
        return result
    status_value = str(value.get('status') or 'unknown')
    registered = value.get('registered_tokens')
    ready = value.get('ready_tokens')
    result.update({
        'l2_status': status_value,
        'registered_tokens': registered,
        'ready_tokens': ready,
        'missing_token_count': value.get('missing_token_count'),
        'startup_events_dropped': value.get('startup_events_dropped'),
        'initial_universe': value.get('initial_universe'),
        'current_universe_token_count': value.get('current_universe_token_count'),
        'events_written': value.get('events_written'),
        'empty_tokens': value.get('empty_tokens'),
        'bootstrapped_tokens': value.get('bootstrapped_tokens'),
        'fee_schedule_tokens': value.get('fee_schedule_tokens'),
        'missing_fee_schedule_tokens': value.get(
            'missing_fee_schedule_tokens'),
        'fee_schedule_status': value.get('fee_schedule_status'),
    })
    cache_stats = value.get('cache_stats')
    cache_drop_error = None
    if isinstance(cache_stats, dict):
        result['cache_stats'] = dict(cache_stats)
        drops = cache_stats.get('buffer_drops')
        if isinstance(drops, int) and not isinstance(drops, bool) and drops > 0:
            cache_drop_error = f'L2 cache dropped {drops} buffered delta event(s)'
        # Large timestamp overlaps between REST snapshots and WebSocket
        # deltas are retained in cache_stats for audit.  They are not data
        # loss and must not make an otherwise complete book unusable.
    errors = value.get('errors')
    live_errors = []
    if isinstance(errors, list):
        for row in errors:
            if (isinstance(row, dict)
                    and row.get('kind') == 'startup'
                    and row.get('error') == 'initial books incomplete'):
                # The recorder proves omitted empty books against REST and
                # persists an explicit ``book_empty`` event.  The stream's
                # generic startup warning is no longer an unresolved error.
                continue
            live_errors.append(row)
    if live_errors:
        result['error'] = '; '.join(str(row) for row in live_errors[-3:])
        # Any connection error inside the current session means the stream
        # crossed a causal gap, even if every book has since been repaired.
        # Keep the status fail-closed so a consumer cannot mistake a reconnected
        # session for a complete, gap-free tape.
        if any(
                isinstance(row, dict)
                and row.get('kind') == 'connection'
                and not str(row.get('error') or '').strip()
                for row in live_errors):
            result.update({
                'status': 'incomplete',
                'error': 'L2 connection error lacks a reason',
            })
            return result
        if any(isinstance(row, dict) and row.get('kind') == 'connection'
               for row in live_errors):
            result.update({
                'status': 'incomplete',
                'error': 'L2 connection error requires a new clean session',
            })
            return result
        if any(isinstance(row, dict) and row.get('kind') == 'heartbeat'
               for row in live_errors):
            result.update({
                'status': 'incomplete',
                'error': 'L2 heartbeat failure requires a new clean session',
            })
            return result
    if result.get('status') == 'stale':
        return result
    if status_value not in {'running', 'starting'}:
        result['status'] = 'failed'
        if status_value in {'no_active_universe', 'degraded', 'stopped'}:
            result['status'] = 'incomplete'
        return result
    if not isinstance(registered, int) or isinstance(registered, bool) or registered <= 0:
        result.update({
            'status': 'incomplete',
            'error': 'L2 status has no positive registered_tokens',
        })
        return result
    if not isinstance(ready, int) or isinstance(ready, bool) or ready < 0:
        result.update({
            'status': 'incomplete',
            'error': 'L2 status has no valid ready_tokens',
        })
        return result
    missing_fee = value.get('missing_fee_schedule_tokens')
    if (not isinstance(missing_fee, int) or isinstance(missing_fee, bool)
            or missing_fee < 0):
        result.update({
            'status': 'incomplete',
            'error': 'L2 status has no valid missing_fee_schedule_tokens',
        })
        return result
    if missing_fee > 0:
        result.update({
            'status': 'incomplete',
            'error': f'L2 fee schedule missing for {missing_fee} token(s)',
        })
        return result
    if ready < registered:
        message = f'L2 stream ready for {ready}/{registered} tokens'
        if cache_drop_error:
            message += f'; {cache_drop_error}'
        result.update({
            'status': 'incomplete',
            'error': message,
        })
        return result
    missing_count = value.get('missing_token_count')
    if (isinstance(missing_count, int) and not isinstance(missing_count, bool)
            and missing_count > 0):
        result.update({
            'status': 'incomplete',
            'error': f'L2 status reports {missing_count} missing token(s)',
        })
        return result
    startup_dropped = value.get('startup_events_dropped')
    if (isinstance(startup_dropped, int)
            and not isinstance(startup_dropped, bool)
            and startup_dropped > 0):
        result.update({
            'status': 'incomplete',
            'error': (
                'L2 startup dropped '
                f'{startup_dropped} event(s) before the session boundary'),
        })
        return result
    repair_required = (cache_stats.get('repair_required_tokens')
                       if isinstance(cache_stats, dict) else None)
    if (isinstance(repair_required, int)
            and not isinstance(repair_required, bool)
            and repair_required > 0):
        result.update({
            'status': 'incomplete',
            'error': f'L2 cache requires a fresh snapshot for {repair_required} token(s)',
        })
        return result
    if cache_drop_error:
        result.update({'status': 'incomplete', 'error': cache_drop_error})
        return result
    result['status'] = 'fresh'
    return result


def l2_session_integrity_violations(value: dict[str, Any]) -> dict[str, int]:
    """Return counters that permanently disqualify the current L2 session."""
    violations: dict[str, int] = {}
    errors = value.get('errors')
    if isinstance(errors, list) and errors:
        violations['errors'] = len(errors)
    for key in (
            'gaps', 'reconnects', 'parse_errors', 'cache_rejections',
            'persistence_errors', 'startup_events_dropped'):
        count = value.get(key)
        if (isinstance(count, int) and not isinstance(count, bool)
                and count > 0):
            violations[key] = count
    cache_stats = value.get('cache_stats')
    if isinstance(cache_stats, dict):
        # ``superseded_deltas`` are older updates already covered by a later
        # full book.  They neither mutate state nor leave a causal gap, so they
        # stay visible in status/replay evidence without retiring the worker.
        for key in (
                'server_time_regressions', 'large_server_time_regressions',
                'stale_changes', 'buffer_drops',
                'repair_required_tokens'):
            count = cache_stats.get(key)
            if (isinstance(count, int) and not isinstance(count, bool)
                    and count > 0):
                violations[key] = count
    return violations


def l2_worker_watchdog(path: str | Path, *, pid: int,
                       started_at_epoch: float, now: float,
                       max_age_seconds: float = 180.0) -> dict[str, Any]:
    """Classify whether a live L2 child stopped publishing liveness evidence."""
    target = Path(path)
    started_at = float(started_at_epoch)
    current = float(now)
    threshold = max(1.0, float(max_age_seconds))
    result = {
        'stale': False,
        'reason': None,
        'age_seconds': None,
        'started_age_seconds': round(current - started_at, 3),
    }
    try:
        stat = target.stat()
        payload = read_json(target, None)
    except OSError:
        stat = None
        payload = None
    if not isinstance(payload, dict):
        age = current - started_at
        result.update({
            'stale': age > threshold,
            'reason': 'status_missing' if age > threshold else None,
            'age_seconds': round(age, 3),
        })
        return result
    status_pid = payload.get('pid')
    if status_pid != int(pid):
        result.update({
            'stale': True,
            'reason': 'pid_replaced',
            'age_seconds': round(current - stat.st_mtime, 3),
        })
        return result
    violations = l2_session_integrity_violations(payload)
    if violations:
        result.update({
            'stale': True,
            'reason': 'session_integrity_failed',
            'age_seconds': round(current - stat.st_mtime, 3),
            'session_integrity_violations': violations,
        })
        return result
    mtime = float(stat.st_mtime)
    updated = payload.get('updated_at_epoch')
    if (isinstance(updated, (int, float)) and not isinstance(updated, bool)
            and math.isfinite(float(updated))):
        heartbeat = min(mtime, float(updated))
    else:
        heartbeat = mtime
    age = current - heartbeat
    result['age_seconds'] = round(age, 3)
    if age > threshold:
        result['stale'] = True
        result['reason'] = 'status_stale'
    return result


def build_source_snapshot(*, now: float, wallets: list[dict[str, Any]],
                          include_weather: bool = True) -> dict[str, Any]:
    sources = {
        'books': source_health(
            'books', TAPE / 'books.jsonl', now=now, max_age_seconds=300,
            timestamp_key='ts'),
        'realtime_trades': trade_feed_health(
            TAPE / 'trades.jsonl', LAKE / 'trade_feed_status.json',
            now=now, max_age_seconds=300, timestamp_key='ts'),
        'print_history': source_health(
            'print_history', TAPE / 'gt.jsonl', now=now,
            max_age_seconds=1800, timestamp_key='ts'),
        'print_history_coverage': source_health(
            'print_history_coverage', TAPE / 'gt_coverage.jsonl', now=now,
            max_age_seconds=1800, timestamp_key='finished_at_epoch'),
        'participant_history': source_health(
            'participant_history', TAPE / 'gt_participants.jsonl', now=now,
            max_age_seconds=1800, timestamp_key='ts'),
        'universe': source_health(
            'universe', TAPE / 'universe.json', now=now,
            max_age_seconds=3600),
    }
    # Weather probabilities and wallet activity are optional research lanes.
    # Only advertise them when their collectors are enabled; otherwise an old
    # cache or receipt would make the lean V4 lane look fresher than it is.
    if include_weather:
        weather_candidates = sorted(
            (ROOT / 'data' / 'weather').glob('probs_*.json'))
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
    sources['resolution_times'] = resolution_times_health(
        LAKE / 'resolution_times.json',
        now=now, max_age_seconds=6 * 3600)
    sources['l2_status'] = l2_status_health(
        LAKE / 'l2_status.json', now=now, max_age_seconds=180)
    latest_l2 = latest_l2_event_file(TAPE / 'l2')
    sources['l2_events'] = l2_events_health(
        latest_l2 or (TAPE / 'l2' / 'events_missing.jsonl'),
        now=now, max_age_seconds=35 * 60)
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


def apply_task_health(source: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    """Overlay task execution without discarding semantic source failures."""
    result = dict(source)
    if 'ok' not in task and task.get('status') in {'running', 'queued'}:
        # A background task has not produced a verdict yet. Keep the source's
        # last semantic health instead of turning every active task into a
        # transient failure.
        return result
    task_ok = bool(task.get('ok', task.get('status') == 'complete'))
    if not task_ok:
        current = result.get('status')
        if current not in {'failed', 'missing', 'incomplete'}:
            result['status'] = 'failed'
    task_error = task.get('error')
    if task_error:
        existing = result.get('error')
        result['error'] = (
            f'{existing}; task: {task_error}' if existing else str(task_error))
    return result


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
                   sources: dict[str, dict[str, Any]],
                   tape: str | Path | None = None,
                   lake: str | Path | None = None,
                   include_weather: bool = True) -> dict[str, Any]:
    tape = TAPE if tape is None else Path(tape)
    lake = LAKE if lake is None else Path(lake)
    l2_files = [
        _catalog_entry(path, timestamp_key='received_ts')
        for path in sorted((Path(tape) / 'l2').glob('events_*.jsonl'))
        if DATELINE_EVENT.fullmatch(path.name) and path.is_file()
    ]
    # Count only immutable top-level session objects.  Walking every
    # content-addressed token/snapshot subtree on each five-second state write
    # becomes an avoidable I/O hotspot as the session count grows.
    manifest_root = Path(tape) / 'l2' / 'session_manifests'
    session_manifest_count = 0
    if manifest_root.is_dir():
        with os.scandir(manifest_root) as entries:
            session_manifest_count = sum(
                1 for entry in entries
                if entry.is_file() and entry.name.endswith('.json')
                and not entry.name.endswith('.universe.json'))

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
            'books': _catalog_entry(tape / 'books.jsonl', timestamp_key='ts'),
            'realtime_trades': _catalog_entry(
                tape / 'trades.jsonl', timestamp_key='ts'),
            'print_history': _catalog_entry(tape / 'gt.jsonl', timestamp_key='ts'),
            'universe_history': _catalog_entry(
                tape / 'universe_hist.jsonl', timestamp_key='ts'),
            'universe': _catalog_entry(tape / 'universe.json'),
        },
        'l2': {
            'status': _catalog_entry(lake / 'l2_status.json', small_hash=True),
            'event_files': l2_files,
            'session_manifest_count': session_manifest_count,
        },
        **({'weather': {
            'ledger': _catalog_entry(
                ROOT / 'data' / 'weather' / 'pyes_ledger.jsonl',
                timestamp_key='ts'),
        }} if include_weather else {}),
        'resolutions': _catalog_entry(
            lake / 'resolution_times.json', small_hash=True),
        'conditions_archive': _catalog_entry(
            lake / 'conditions.json', small_hash=True),
        'wallets': {
            wallet['name']: {
                'address': wallet['address'],
                'activity': _catalog_entry(
                    lake / 'wallets' / wallet['name'] / 'activity.jsonl',
                    small_hash=True),
                'receipt': _catalog_entry(
                    lake / 'wallets' / wallet['name'] / 'activity.receipt.json',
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


def _terminate_process(proc: subprocess.Popen, *, timeout: float = 5.0) -> None:
    """Terminate a child and its process group, then escalate to SIGKILL."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.terminate()
        except ProcessLookupError:
            return
    try:
        proc.wait(timeout=_remaining_shutdown_time(timeout))
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except ProcessLookupError:
            return
    try:
        proc.wait(timeout=_remaining_shutdown_time(0.5))
    except subprocess.TimeoutExpired:
        pass


def _remaining_shutdown_time(default: float) -> float:
    """Clamp one cleanup wait to the shared SIGTERM grace budget."""
    seconds = max(0.05, float(default))
    if not STOP or STOP_DEADLINE is None:
        return seconds
    return max(0.05, min(seconds, STOP_DEADLINE - time.monotonic()))


def _sleep_until_stop(seconds: float, *, step: float = 0.1) -> None:
    """Sleep in short intervals so SIGTERM is not delayed by a long nap."""
    deadline = time.monotonic() + max(0.0, float(seconds))
    while not STOP:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(max(0.01, float(step)), remaining))


def _terminate_processes(procs: Iterable[subprocess.Popen], *,
                         timeout: float = 3.0) -> None:
    """Signal all child process groups within one shared shutdown deadline.

    ``_terminate_process`` waits up to five seconds per child.  Called
    sequentially for the recorder, sweeper, L2 worker and task workers, that
    can exceed launchd's five-second ExitTimeOut, so the supervisor is killed
    before it reaps its children and the workers become orphans.  Signal all
    groups first, then reap under one deadline.
    """
    timeout = _remaining_shutdown_time(timeout)
    pending = [proc for proc in procs if proc.poll() is None]
    if not pending:
        return

    def signal_group(proc: subprocess.Popen, signum: int) -> None:
        try:
            os.killpg(os.getpgid(proc.pid), signum)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                if signum == signal.SIGKILL:
                    proc.kill()
                else:
                    proc.terminate()
            except ProcessLookupError:
                pass

    for proc in pending:
        signal_group(proc, signal.SIGTERM)

    deadline = time.monotonic() + max(0.0, float(timeout))
    while pending and time.monotonic() < deadline:
        pending = [proc for proc in pending if proc.poll() is None]
        if pending:
            time.sleep(0.05)

    for proc in pending:
        signal_group(proc, signal.SIGKILL)

    # Give the kernel a bounded moment to reap the killed process groups.
    reap_deadline = min(time.monotonic() + 0.5, deadline)
    while pending and time.monotonic() < reap_deadline:
        pending = [proc for proc in pending if proc.poll() is None]
        if pending:
            time.sleep(0.05)


def _read_tail_text(stream: Any, *, max_chars: int = 4000) -> str:
    """Read only a bounded tail from a seekable byte stream."""
    limit = max(1, int(max_chars)) * 4
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(max(0, size - limit))
    raw = stream.read(min(limit, size))
    if isinstance(raw, bytes):
        text = raw.decode('utf-8', errors='replace')
    else:
        text = str(raw)
    return text[-max(1, int(max_chars)):]


def _run_bounded(label: str, command: list[str], *, timeout: float,
                 env: dict[str, str] | None = None,
                 stop_fn: Callable[[], bool] | None = None,
                 heartbeat_fn: Callable[[], None] | None = None) -> dict[str, Any]:
    """Run one one-shot task with a hard deadline and prompt cancellation."""
    started = time.time()
    stop_fn = stop_fn or (lambda: STOP)
    with tempfile.TemporaryFile(mode='w+b') as out_fh, \
            tempfile.TemporaryFile(mode='w+b') as err_fh:
        proc = subprocess.Popen(
            command, cwd=ROOT, stdout=out_fh, stderr=err_fh,
            env=env, text=True, start_new_session=True)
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
            _terminate_process(proc, timeout=3)
        stdout = _read_tail_text(out_fh)
        stderr = _read_tail_text(err_fh)
    if outcome == 'cancelled':
        return {
            'label': label,
            'ok': False,
            'exit_code': proc.returncode,
            'error': 'cancelled by collector stop',
            'stdout_tail': stdout,
            'stderr_tail': stderr,
            'duration_seconds': round(time.time() - started, 3),
        }
    if outcome == 'timeout':
        return {
            'label': label,
            'ok': False,
            'exit_code': proc.returncode,
            'error': f'timeout after {timeout}s',
            'stdout_tail': stdout,
            'stderr_tail': stderr,
            'duration_seconds': round(time.time() - started, 3),
        }
    return {
        'label': label,
        'ok': proc.returncode == 0,
        'exit_code': proc.returncode,
        'error': None if proc.returncode == 0 else f'exit {proc.returncode}',
        'stdout_tail': stdout,
        'stderr_tail': stderr,
        'duration_seconds': round(time.time() - started, 3),
    }


class _BoundedTaskPool:
    """Run one-shot collector tasks without blocking lifecycle supervision."""

    def __init__(self, *, max_workers: int = 1) -> None:
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, int(max_workers)),
            thread_name_prefix='collector-task')
        self._futures: dict[str, concurrent.futures.Future] = {}
        self._labels: dict[str, str] = {}
        self._submitted: dict[str, float] = {}
        self._started: dict[str, float] = {}
        self.stopping = False

    def submit(self, key: str, label: str, command: list[str], *,
               timeout: float, env: dict[str, str] | None = None,
               heartbeat_fn: Callable[[], None] | None = None) -> bool:
        if key in self._futures:
            return False
        if self.stopping:
            return False
        self._labels[key] = label
        self._submitted[key] = time.time()

        def run() -> dict[str, Any]:
            # Record the executor's actual start, not the submission time.
            # With one worker, every later future is queued for an arbitrary
            # interval and must not be reported as running.
            self._started[key] = time.time()
            return _run_bounded(
                label, command, timeout=timeout, env=env,
                stop_fn=lambda: bool(STOP or self.stopping),
                heartbeat_fn=heartbeat_fn)

        self._futures[key] = self._executor.submit(run)
        return True

    def active(self) -> dict[str, str]:
        return {key: label for key, label in self._labels.items()
                if key in self._futures}

    def statuses(self) -> dict[str, dict[str, Any]]:
        """Return truthful queued/running state for every active task."""
        out: dict[str, dict[str, Any]] = {}
        for key, label in self._labels.items():
            if key not in self._futures:
                continue
            started = self._started.get(key)
            submitted = self._submitted.get(key)
            out[key] = {
                'label': label,
                'status': 'running' if started is not None else 'queued',
                'submitted_at_utc': _utc(submitted) if submitted else None,
                'started_at_utc': _utc(started) if started else None,
            }
        return out

    def poll(self) -> list[tuple[str, dict[str, Any]]]:
        done: list[tuple[str, dict[str, Any]]] = []
        for key, future in list(self._futures.items()):
            if not future.done():
                continue
            label = self._labels.pop(key, key)
            self._futures.pop(key, None)
            self._submitted.pop(key, None)
            self._started.pop(key, None)
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001 - isolate task failure
                result = {
                    'label': label,
                    'ok': False,
                    'error': f'{type(exc).__name__}: {exc}',
                }
            done.append((key, result))
        return done

    def request_stop(self) -> None:
        """Signal active one-shot tasks to cancel without waiting for them."""
        self.stopping = True

    def close(self) -> None:
        self.request_stop()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._futures.clear()
        self._labels.clear()
        self._submitted.clear()
        self._started.clear()


def _task_failure(name: str, task: dict[str, Any]) -> tuple[str, str]:
    return name, str(task.get('error') or task.get('stderr_tail') or
                     f'exit {task.get("exit_code")}')


def _finish_wallet_task(name: str, task: dict[str, Any], *, lake: Path) -> dict[str, Any]:
    """Attach the durable wallet receipt to a completed bounded task."""
    receipt_path = lake / 'wallets' / name / 'activity.receipt.json'
    receipt = read_json(receipt_path, {}) or {}
    if task.get('ok') and receipt:
        task.update({
            'status': receipt.get('status'),
            'row_count': receipt.get('row_count'),
            'last_complete_timestamp': receipt.get('last_complete_timestamp'),
        })
    else:
        task['ok'] = False
        task['status'] = 'failed'
        if not task.get('error'):
            task['error'] = 'wallet receipt missing or unreadable'
    task['updated_at_utc'] = _utc()
    return task


def run_collector(*, minutes: float | None, wallets: list[dict[str, Any]],
                  proxy: str, sync_every: float, weather_every: float,
                  resolution_every: float, use_weather: bool = False,
                  use_resolution: bool = True,
                  use_wallets: bool = False) -> int:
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
        task_pool = _BoundedTaskPool()
        children: dict[str, subprocess.Popen] = {}
        child_meta: dict[str, dict[str, Any]] = {}
        try:
            for name, command in worker_commands(root=ROOT).items():
                log_path = logs / f'{name}.log'
                log_fh = open(log_path, 'a', buffering=1)
                proc = subprocess.Popen(
                    command, cwd=ROOT, stdout=log_fh, stderr=subprocess.STDOUT,
                    env=env, text=True, start_new_session=True)
                children[name] = proc
                child_meta[name] = {
                    'pid': proc.pid,
                    'started_at_epoch': int(time.time()),
                    'started_at_utc': _utc(),
                    'restarts': 0,
                    'watchdog_restarts': 0,
                    'last_exit_code': None,
                    'log': str(log_path.relative_to(ROOT)),
                    'handle': log_fh,
                    'command': command,
                }

            now = time.time()
            initial_sources = build_source_snapshot(
                now=now, wallets=wallets if use_wallets else [],
                include_weather=use_weather)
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
                build_manifest(wallets=wallets if use_wallets else [],
                               sources=initial_sources,
                               include_weather=use_weather))
            write_heartbeat(initial_state)

            while not STOP:
                now = time.time()
                if deadline is not None and now >= deadline:
                    break

                # Collect one-shot results in the main loop so STATE.json,
                # heartbeat and child-worker supervision stay observable while
                # a wallet/resolution task is still running.
                for key, task in task_pool.poll():
                    if key.startswith('wallet:'):
                        task = _finish_wallet_task(
                            key.split(':', 1)[1], task, lake=LAKE)
                    else:
                        task['updated_at_utc'] = _utc(now)
                    task_state[key] = task

                # A bounded worker may still be waiting behind an earlier
                # task.  Refresh labels from the pool's actual thread state so
                # STATE.json never calls a queued future "running".
                for key, status in task_pool.statuses().items():
                    task = task_state.get(key)
                    if not isinstance(task, dict) or 'ok' in task:
                        continue
                    task.update(status)
                    task['updated_at_utc'] = _utc(now)

                if use_wallets and now - last_sync >= sync_every:
                    for wallet in wallets:
                        name = wallet['name']
                        key = f'wallet:{name}'
                        if key in set(task_pool.active()):
                            continue
                        command = wallet_sync_command(
                            python=sys.executable,
                            script=ROOT / 'scripts' / 'research_collector.py',
                            wallet=wallet, now=int(now))
                        if task_pool.submit(
                                key, key, command, timeout=900, env=env,
                                heartbeat_fn=working_heartbeat):
                            task_state[key] = {
                                **task_pool.statuses().get(key, {}),
                                'label': key,
                                'updated_at_utc': _utc(now),
                            }
                    last_sync = now

                if use_weather and now - last_weather >= weather_every:
                    if 'weather' not in set(task_pool.active()) and task_pool.submit(
                            'weather', 'weather',
                            [sys.executable, str(ROOT / 'scripts' / 'weather.py')],
                            timeout=600, env=env,
                            heartbeat_fn=working_heartbeat):
                        task_state['weather'] = {
                            **task_pool.statuses().get('weather', {}),
                            'label': 'weather',
                            'updated_at_utc': _utc(now),
                        }
                    last_weather = now

                if use_resolution and now - last_resolution >= resolution_every:
                    # Resolution timestamps are best-effort and separately
                    # receipted.  A network failure never blocks market tape.
                    try:
                        conditions_path = LAKE / 'conditions.json'
                        conditions = collect_cumulative_conditions(
                            tape=TAPE,
                            settled_path=ROOT / 'data' / 'settled_cache.json',
                            existing_path=conditions_path)
                        if conditions:
                            write_json_atomic(conditions_path, conditions)
                            if task_pool.submit(
                                    'resolution_times', 'resolution_times', [
                                        sys.executable,
                                        str(ROOT / 'scripts' / 'fetch_resolution_times.py'),
                                        '--conditions-file', str(conditions_path),
                                        '--out', str(LAKE / 'resolution_times.json'),
                                        '--settled-cache',
                                        str(ROOT / 'data' / 'settled_cache.json'),
                                    ], timeout=1800, env=env,
                                    heartbeat_fn=working_heartbeat):
                                task_state['resolution_times'] = {
                                    **task_pool.statuses().get(
                                        'resolution_times', {}),
                                    'label': 'resolution_times',
                                    'updated_at_utc': _utc(now),
                                }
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
                    if name == 'l2' and proc.poll() is None:
                        meta = child_meta[name]
                        watchdog = l2_worker_watchdog(
                            LAKE / 'l2_status.json', pid=proc.pid,
                            started_at_epoch=meta['started_at_epoch'],
                            now=now, max_age_seconds=180.0)
                        if watchdog['stale']:
                            meta['watchdog_restarts'] = int(
                                meta.get('watchdog_restarts', 0)) + 1
                            meta['watchdog_reason'] = watchdog['reason']
                            meta['watchdog_age_seconds'] = watchdog['age_seconds']
                            meta['watchdog_integrity_violations'] = watchdog.get(
                                'session_integrity_violations')
                            meta['watchdog_detected_at_utc'] = _utc(now)
                            print(
                                f'watchdog: restarting l2 pid={proc.pid} '
                                f'reason={watchdog["reason"]} '
                                f'age={watchdog["age_seconds"]}s '
                                f'violations={watchdog.get("session_integrity_violations")}',
                                flush=True)
                            _terminate_process(proc, timeout=4.0)
                    code = proc.poll()
                    if code is None:
                        continue
                    meta = child_meta[name]
                    meta['last_exit_code'] = code
                    _sleep_until_stop(min(30.0, 2.0 ** min(5, meta['restarts'])))
                    if STOP:
                        break
                    meta['restarts'] += 1
                    old_handle = meta.get('handle')
                    if old_handle:
                        old_handle.close()
                    log_fh = open(ROOT / meta['log'], 'ab', buffering=0)
                    new_proc = subprocess.Popen(
                        meta['command'], cwd=ROOT, stdout=log_fh,
                        stderr=subprocess.STDOUT, env=env, text=True,
                        start_new_session=True)
                    children[name] = new_proc
                    meta.update({
                        'pid': new_proc.pid,
                        'started_at_epoch': int(time.time()),
                        'started_at_utc': _utc(),
                        'handle': log_fh,
                    })

                sources = build_source_snapshot(
                    now=now, wallets=wallets if use_wallets else [],
                    include_weather=use_weather)
                for key, task in task_state.items():
                    if key in sources:
                        sources[key] = apply_task_health(sources[key], task)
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
                        'sync_resolutions', 'run_historical_backtest',
                    ] + (['annotate_weather'] if use_weather else [])
                      + (['sync_wallets'] if use_wallets else []),
                    'lane': {
                        'family': 'highest-temperature',
                        'min_vol24': 500.0,
                        'weather_probabilities': use_weather,
                        'wallet_sync': use_wallets,
                        'resolution_times': use_resolution,
                    },
                }
                write_json_atomic(LAKE / 'STATE.json', state)
                write_json_atomic(
                    LAKE / 'MANIFEST.json',
                    build_manifest(wallets=wallets if use_wallets else [],
                                   sources=sources,
                                   include_weather=use_weather))
                write_heartbeat(state)
                _sleep_until_stop(5)
        finally:
            # launchd allows five seconds for this process to exit.  Tear down
            # all supervised children under one deadline so the parent is not
            # SIGKILLed before it can prevent orphaned writers.
            task_pool.request_stop()
            _terminate_processes(children.values(), timeout=3.0)
            for meta in child_meta.values():
                handle = meta.get('handle')
                if handle:
                    handle.close()
            task_pool.close()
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
    run.add_argument('--no-weather', action='store_true',
                     help='disable weather-probability collection (V4 default)')
    run.add_argument('--no-resolution', action='store_true')
    run.add_argument('--no-wallets', action='store_true',
                     help='disable public wallet synchronization (V4 default)')
    run.add_argument('--wallets-enabled', action='store_true',
                     help='enable public wallet synchronization explicitly')
    run.add_argument('--weather-enabled', action='store_true',
                     help='enable weather-probability collection explicitly')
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
            use_weather=(args.weather_enabled and not args.no_weather),
            use_resolution=not args.no_resolution,
            use_wallets=args.wallets_enabled and not args.no_wallets)
    raise SystemExit(f'unknown command {args.command}')


def _handle_stop(_signum, _frame):
    global STOP, STOP_DEADLINE
    if not STOP:
        STOP = True
        # Leave one second of launchd's five-second ExitTimeOut for Python to
        # finish interpreter shutdown after all child groups are reaped.
        STOP_DEADLINE = time.monotonic() + SHUTDOWN_BUDGET_SECONDS


signal.signal(signal.SIGINT, _handle_stop)
signal.signal(signal.SIGTERM, _handle_stop)


if __name__ == '__main__':
    raise SystemExit(main())
