#!/usr/bin/env python3
"""Continuously archive public CLOB market-channel level-2 events.

The REST book tape stores only the touch at a coarse interval.  That is enough
to find an edge, but not enough to replay order placement and fills.  This
worker persists the public ``book`` and ``price_change`` events as they arrive,
including their server timestamp, local receive timestamp and reconnect
generation.  A replay can therefore reconstruct the L2 state at any point and
mark a gap instead of silently carrying a stale touch forward.

This is public-data capture only.  Private order ids, queue position, maker/
taker role and wallet-attested fills require an authenticated user channel and
are deliberately out of scope here.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import math
import os
import signal
import sys
import tempfile
import time
import uuid
from collections import Counter

import httpx
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clob_book_cache import BookCache
from clob_market_cache_stream import BOOKS_URL, ClobMarketCacheStream
from worker_lock import WorkerLocked, exclusive_worker_lock
from weather_token_universe import _fee_schedule
import target_active_discovery as tad

ROOT = Path(__file__).resolve().parent.parent
TAPE = ROOT / 'data' / 'tape'
DEFAULT_OUTPUT = TAPE / 'l2'
DEFAULT_STATUS = ROOT / 'data' / 'lake' / 'l2_status.json'
STOP = False
SHUTDOWN_DEADLINE: float | None = None
# Natural period ends can coincide with a burst of websocket close frames.
# The stream closes ten sockets concurrently, and a 2s deadline occasionally
# canceled that graceful stop after the boundary's health snapshot was taken.
# Keep explicit SIGTERM bounded by SHUTDOWN_DEADLINE (2.5s), while allowing a
# natural period stop enough time to quiesce before writing its immutable
# session boundary.
TERMINAL_CLEANUP_TIMEOUT_SECONDS = 15.0
MAX_UNIVERSE_AGE_SECONDS = 3600.0


def _utc(ts: float | int | None = None) -> str:
    value = time.time() if ts is None else float(ts)
    return dt.datetime.fromtimestamp(value, dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(value, indent=1, sort_keys=True) + '\n')
    os.replace(tmp, path)


def _atomic_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix='.' + path.name + '.', dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        raise


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


class MembershipJournal:
    """Append-only session membership epochs with PIT source evidence."""

    SCHEMA = 'poly_weather.clob_l2_membership_journal_v1'

    def __init__(
            self,
            *,
            session_id: str,
            started_ts: float,
            initial_markets: list[dict[str, Any]],
            initial_shards: list[list[str]],
    ) -> None:
        self.session_id = str(session_id)
        self.started_ts = float(started_ts)
        self._epochs: list[dict[str, Any]] = []
        self._conditions: set[str] = set()
        self._tokens: set[str] = set()
        self._shards: list[list[str]] = []
        self._append(
            reason='startup',
            observed_ts=self.started_ts,
            source_ts=self.started_ts,
            source_sha256=None,
            markets=initial_markets,
            shards=initial_shards,
        )

    @property
    def epochs(self) -> int:
        return len(self._epochs)

    def _validate_markets(
            self, markets: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        normalized: list[dict[str, Any]] = []
        tokens: list[str] = []
        local_conditions: set[str] = set()
        local_tokens: set[str] = set()
        for raw in markets or []:
            if not isinstance(raw, dict):
                raise ValueError('membership market must be an object')
            condition = str(raw.get('conditionId') or '').strip().lower()
            yes = str(raw.get('yes') or '')
            no = str(raw.get('no') or '')
            if not condition or not yes or not no or yes == no:
                raise ValueError('membership market lacks condition/tokens')
            if condition in self._conditions or condition in local_conditions:
                raise ValueError(f'duplicate condition: {condition}')
            for token in (yes, no):
                if token in self._tokens or token in local_tokens:
                    raise ValueError(f'duplicate token: {token}')
                local_tokens.add(token)
                tokens.append(token)
            local_conditions.add(condition)
            normalized.append(dict(raw))
        return normalized, sorted(tokens)

    def _validate_shards(self, shards: list[list[str]]) -> list[list[str]]:
        out: list[list[str]] = []
        for raw in shards or []:
            if not isinstance(raw, list) or not raw:
                raise ValueError('membership shard must be a non-empty list')
            shard = [str(token) for token in raw]
            if len(set(shard)) != len(shard) or shard != sorted(shard):
                raise ValueError('membership shard tokens must be unique and sorted')
            out.append(shard)
        flat = [token for shard in out for token in shard]
        if len(flat) != len(set(flat)):
            raise ValueError('membership shards contain duplicate tokens')
        return out

    def _append(
            self,
            *,
            reason: str,
            observed_ts: float,
            source_ts: float | None,
            source_sha256: str | None,
            markets: list[dict[str, Any]],
            shards: list[list[str]],
    ) -> None:
        observed = float(observed_ts)
        if not math.isfinite(observed) or observed < self.started_ts:
            raise ValueError('observed_ts precedes session start')
        if self._epochs and observed < float(self._epochs[-1]['observed_ts']):
            raise ValueError('observed_ts is not monotonic')
        normalized_markets, expected_tokens = self._validate_markets(markets)
        normalized_shards = self._validate_shards(shards)
        shard_tokens = sorted(
            token for shard in normalized_shards for token in shard)
        if shard_tokens != expected_tokens:
            raise ValueError('membership shards do not exactly cover markets')
        epoch = len(self._epochs)
        row = {
            'schema': 'poly_weather.clob_l2_membership_epoch_v1',
            'session_id': self.session_id,
            'epoch': epoch,
            'reason': str(reason),
            'observed_ts': observed,
            'source_ts': None if source_ts is None else float(source_ts),
            'source_sha256': source_sha256,
            'markets': normalized_markets,
            'shards': normalized_shards,
            'tokens': expected_tokens,
            'condition_count': len(normalized_markets),
            'token_count': len(expected_tokens),
        }
        self._epochs.append(row)
        self._conditions.update(
            str(market['conditionId']).lower() for market in normalized_markets)
        self._tokens.update(expected_tokens)
        self._shards.extend(normalized_shards)

    def add(
            self,
            *,
            reason: str,
            observed_ts: float,
            source_ts: float | None,
            source_sha256: str | None,
            markets: list[dict[str, Any]],
            shards: list[list[str]],
    ) -> dict[str, Any]:
        self._append(
            reason=reason, observed_ts=observed_ts, source_ts=source_ts,
            source_sha256=source_sha256, markets=markets, shards=shards)
        return dict(self._epochs[-1])

    def tokens(self) -> list[str]:
        return sorted(self._tokens)

    def shards(self) -> list[list[str]]:
        return [list(shard) for shard in self._shards]

    def markets(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for epoch in self._epochs:
            out.extend(dict(row) for row in epoch['markets'])
        return out

    def serialize(self) -> bytes:
        payload = {
            'schema': self.SCHEMA,
            'session_id': self.session_id,
            'started_ts': self.started_ts,
            'epoch_count': len(self._epochs),
            'epochs': self._epochs,
        }
        return (json.dumps(
            payload, sort_keys=True, separators=(',', ':'),
            allow_nan=False) + '\n').encode('utf-8')


def write_membership_journal(
        root: str | Path, journal: MembershipJournal,
) -> dict[str, Any]:
    """Persist one immutable journal payload and return its reference."""
    payload = journal.serialize()
    digest = _sha256(payload)
    relative = (
        Path('session_manifests') / 'membership_journals' /
        f'{digest}.json')
    _write_content_addressed(Path(root) / relative, payload)
    return {
        'path': relative.as_posix(),
        'sha256': digest,
        'size': len(payload),
        'epoch_count': journal.epochs,
        'token_count': len(journal.tokens()),
        'condition_count': len(journal.markets()),
    }


def _status_tape_fields(
        sink: Any, *, session_id: str,
        session_start_events: int) -> dict[str, Any]:
    """Describe one session independently of the process-wide sink history.

    ``JsonlEventSink`` is deliberately reused by ``run_loop`` so a process can
    rotate through multiple bounded sessions without reopening the writer.
    Its ``events`` and ``files`` attributes are process-wide, however.  Keeping
    those values directly in a session status made a stopped or running status
    claim files from earlier sessions, including files that had already been
    removed by an evidence-retention cleanup.  Expose both views explicitly.
    """
    current_events = int(getattr(sink, 'events', 0))
    baseline = int(session_start_events)
    all_files = sorted(str(name) for name in getattr(sink, 'files', set()))
    session_files = sorted(
        name for name in all_files if str(session_id) and str(session_id) in name)
    return {
        'events_written': max(0, current_events - baseline),
        'files': session_files,
        'process_events_written': current_events,
        'process_files': all_files,
    }


def _write_content_addressed(path: Path, payload: bytes) -> None:
    """Write one immutable content-addressed object or verify the existing one."""
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(f'content-addressed object does not match: {path}')
        return
    _atomic_bytes(path, payload)


def write_session_manifest(
        root: str | Path,
        *,
        session_id: str,
        tokens: list[str],
        shards: list[list[str]],
        max_assets_per_shard: int,
        universe_raw: bytes | None = None,
        universe_metadata: dict[str, Any] | None = None,
        max_universe_age_seconds: float = 3600.0,
        created_at: float | None = None,
        membership_journal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist the exact expected-token universe for one L2 session.

    Start boundaries alone cannot distinguish a token that never emitted an
    event from a token that was never registered.  The manifest is immutable
    session evidence and is referenced by digest from the start/stop boundary.

    The large universe bytes and sorted token set are content-addressed and
    stored once.  Each session manifest carries only their digests plus exact
    contiguous shard ranges, avoiding a full universe copy per reconnect.
    """
    root = Path(root)
    normalized_tokens = sorted(str(token) for token in tokens if token)
    if len(normalized_tokens) != len(tokens):
        raise ValueError('session tokens must be unique and non-empty')
    normalized_shards = [
        sorted(str(token) for token in shard if token) for shard in shards]
    if not normalized_tokens:
        raise ValueError('session manifest requires at least one token')
    if len(normalized_tokens) != len(set(normalized_tokens)):
        raise ValueError('session tokens must be unique')
    flattened = [token for shard in normalized_shards for token in shard]
    if (len(flattened) != len(set(flattened))
            or set(flattened) != set(normalized_tokens)):
        raise ValueError('manifest shards do not exactly cover sorted tokens')
    if any(not shard for shard in normalized_shards):
        raise ValueError('manifest shard must not be empty')

    created = time.time() if created_at is None else float(created_at)
    max_universe_age = float(max_universe_age_seconds)
    if max_universe_age <= 0:
        raise ValueError('max_universe_age_seconds must be positive')
    universe_meta = dict(universe_metadata or {})
    universe_age: float | None = None
    universe_fresh = False
    try:
        universe_mtime = float(universe_meta.get('mtime_epoch'))
    except (TypeError, ValueError, OverflowError):
        universe_mtime = None
    if universe_meta.get('exists') is True and universe_mtime is not None:
        universe_age = round(created - universe_mtime, 3)
        # Small future skew is tolerable; a material future timestamp is not.
        universe_fresh = -300.0 <= universe_age <= max_universe_age
    session_dir = root / 'session_manifests'
    token_payload = (json.dumps({
        'schema': 'poly_weather.clob_l2_token_universe_v1',
        'tokens': normalized_tokens,
    }, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
    token_sha = _sha256(token_payload)
    token_rel = Path('session_manifests') / 'token_sets' / f'{token_sha}.json'
    _write_content_addressed(root / token_rel, token_payload)

    snapshot_ref = None
    if universe_raw is not None:
        snapshot_sha = _sha256(universe_raw)
        snapshot_rel = (
            Path('session_manifests') / 'universe_snapshots' /
            f'{snapshot_sha}.json')
        _write_content_addressed(root / snapshot_rel, universe_raw)
        snapshot_ref = {
            'path': snapshot_rel.as_posix(),
            'sha256': snapshot_sha,
            'size': len(universe_raw),
        }

    shard_ranges = []
    offset = 0
    for shard in normalized_shards:
        next_offset = offset + len(shard)
        shard_ranges.append([offset, next_offset])
        offset = next_offset
    canonical_ranges = [
        [offset, min(offset + int(max_assets_per_shard), len(normalized_tokens))]
        for offset in range(0, len(normalized_tokens), int(max_assets_per_shard))
    ]
    contiguous = (
        [token for shard in normalized_shards for token in shard]
        == normalized_tokens
        and shard_ranges == canonical_ranges)
    shard_membership_ref = None
    manifest_schema = 'poly_weather.clob_l2_session_manifest_v2'
    if not contiguous:
        manifest_schema = 'poly_weather.clob_l2_session_manifest_v3'
        membership_payload = (json.dumps({
            'schema': 'poly_weather.clob_l2_shard_membership_v1',
            'shards': normalized_shards,
        }, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
        membership_sha = _sha256(membership_payload)
        membership_rel = (
            Path('session_manifests') / 'shard_memberships' /
            f'{membership_sha}.json')
        _write_content_addressed(root / membership_rel, membership_payload)
        shard_membership_ref = {
            'path': membership_rel.as_posix(),
            'sha256': membership_sha,
            'size': len(membership_payload),
        }
    manifest = {
        'schema': manifest_schema,
        'session_id': session_id,
        'created_at_epoch': created,
        'created_at_utc': _utc(created),
        'collector_pid': os.getpid(),
        'token_count': len(normalized_tokens),
        'token_universe': {
            'path': token_rel.as_posix(),
            'sha256': token_sha,
            'size': len(token_payload),
            'token_count': len(normalized_tokens),
        },
        'shard_count': len(normalized_shards),
        'shard_ranges': shard_ranges,
        'max_assets_per_shard': int(max_assets_per_shard),
        **({'shard_membership': shard_membership_ref}
           if shard_membership_ref is not None else {}),
        'universe': universe_meta,
        'universe_age_seconds': universe_age,
        'universe_max_age_seconds': max_universe_age,
        'universe_fresh': universe_fresh,
        'universe_snapshot': snapshot_ref,
        **({'membership_journal': dict(membership_journal)}
           if membership_journal is not None else {}),
    }
    payload = (json.dumps(
        manifest, sort_keys=True, separators=(',', ':'), allow_nan=False
    ) + '\n').encode('utf-8')
    manifest_sha = _sha256(payload)
    manifest_store_rel = (
        Path('session_manifests') / 'manifests' / f'{manifest_sha}.json')
    # Keep an immutable copy in addition to the session-addressed convenience
    # path.  A cleanup or an accidental removal of the top-level name must not
    # destroy the only bytes that a start/stop boundary references.
    _write_content_addressed(root / manifest_store_rel, payload)
    manifest_rel = Path('session_manifests') / f'{session_id}.json'
    manifest_path = root / manifest_rel
    _atomic_bytes(manifest_path, payload)
    return {
        'path': manifest_rel.as_posix(),
        'sha256': manifest_sha,
        'size': len(payload),
        'content_addressed_path': manifest_store_rel.as_posix(),
        'token_count': len(normalized_tokens),
        'shard_count': len(normalized_shards),
        'universe_age_seconds': universe_age,
        'universe_max_age_seconds': max_universe_age,
        'universe_fresh': universe_fresh,
        'token_universe': {
            'path': token_rel.as_posix(),
            'sha256': token_sha,
            'size': len(token_payload),
            'token_count': len(normalized_tokens),
        },
        'snapshot': snapshot_ref,
        **({'membership_journal': dict(membership_journal)}
           if membership_journal is not None else {}),
    }


class JsonlEventSink:
    """Append one canonical event per line, rotating at UTC midnight.

    A file is never shared across collector sessions.  The first durable
    record of a new session opens a new file named after that session, so a
    completed session cannot be truncated safely by date alone and a later
    session can never append into an earlier session's file.  Legacy daily
    files remain readable; this class just stops creating new mixed-session
    files.
    """

    def __init__(self, root: str | Path, *, clock: Callable[[], float] = time.time,
                 fsync_every: int = 1000) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.fsync_every = max(1, int(fsync_every))
        self._path: Path | None = None
        self._session_id: str | None = None
        self._fh: Any = None
        self.events = 0
        self.files: set[str] = set()

    def _path_for(self, now: float, session_id: str | None) -> Path:
        # A session id is the stable lifecycle coordinate.  Once a session
        # file is open, keep using it across UTC midnight: splitting one
        # session across two day-named files makes a single-file replay
        # silently omit everything after midnight.  A different session still
        # gets its own file on its own start day.
        if session_id and self._path is not None and session_id == self._session_id:
            return self._path
        day = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime('%Y%m%d')
        if session_id:
            return self.root / f'events_{day}_{session_id}.jsonl'
        return self.root / f'events_{day}.jsonl'

    def __call__(self, envelope: dict[str, Any]) -> None:
        if not isinstance(envelope, dict):
            raise ValueError('event envelope must be an object')
        now = float(self.clock())
        session_id = envelope.get('session_id')
        session_id = str(session_id) if session_id else None
        path = self._path_for(now, session_id)
        if (self._fh is None or str(path) != self._path
                or session_id != self._session_id):
            if self._fh is not None:
                self._fh.flush()
                os.fsync(self._fh.fileno())
                self._fh.close()
            self._fh = path.open('a', encoding='utf-8')
            self._path = path
            self._session_id = session_id
            self.files.add(path.name)
        row = dict(envelope)
        row.setdefault('written_ts', now)
        self._fh.write(json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n')
        self._fh.flush()
        self.events += 1
        if self.events % self.fsync_every == 0:
            os.fsync(self._fh.fileno())

    def close(self) -> None:
        if self._fh is not None:
            self._fh.flush()
            os.fsync(self._fh.fileno())
            self._fh.close()
            self._fh = None


def _active_markets_from_rows(
        rows: Any, *, now: float,
        end_grace_seconds: float = 48 * 3600) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get('accepting') is not True:
            continue
        # Persisted V4 rows use an explicit policy marker so an admitted
        # market can remain subscribed after its current 24h volume dips below
        # $500.  Legacy/manual rows are still accepted only when they satisfy
        # the full current admission policy themselves.
        if str(row.get('policy') or '') not in {
                'highest-temperature>=500',
                'target-active-temperature-v1'}:
            try:
                volume = float(row.get('vol24') or 0)
            except (TypeError, ValueError, OverflowError):
                volume = 0.0
            if ('highest-temperature' not in str(row.get('slug') or '')
                    or not math.isfinite(volume) or volume < 500.0):
                continue
        end = row.get('end')
        if end:
            try:
                end_ts = float(dt.datetime.fromisoformat(
                    str(end).replace('Z', '+00:00')).timestamp())
            except (TypeError, ValueError, OverflowError):
                end_ts = 0.0
            if end_ts and end_ts < now - float(end_grace_seconds):
                continue
        out.append(row)
    return out


def _live_markets_from_active(
        markets: list[dict[str, Any]], *, now: float) -> list[dict[str, Any]]:
    """Drop markets whose endDate has already passed for a live L2 session.

    The recorder keeps ended markets for settlement retention; the live L2
    subscriber must not open sockets for them.  This helper intentionally
    performs only the endDate check because the source list has already passed
    the admission-policy filter in ``_active_markets_from_rows``.
    """
    out: list[dict[str, Any]] = []
    for row in markets:
        end = row.get('end')
        if end:
            try:
                end_ts = float(dt.datetime.fromisoformat(
                    str(end).replace('Z', '+00:00')).timestamp())
            except (TypeError, ValueError, OverflowError):
                end_ts = 0.0
            if end_ts and end_ts < float(now):
                continue
        out.append(row)
    return out


def load_universe_snapshot(
        path: str | Path = TAPE / 'universe.json',
        *, now: float | None = None,
        end_grace_seconds: float = 48 * 3600,
) -> tuple[list[dict[str, Any]], bytes, dict[str, Any]]:
    """Read one exact universe file generation and its active market subset."""
    now = time.time() if now is None else float(now)
    target = Path(path)
    metadata: dict[str, Any] = {'path': str(target), 'exists': False}
    try:
        with target.open('rb') as fh:
            stat = os.fstat(fh.fileno())
            raw = fh.read()
        metadata.update({
            'exists': True,
            'sha256': _sha256(raw),
            'size': len(raw),
            'mtime_epoch': float(stat.st_mtime),
            'mtime_utc': _utc(stat.st_mtime),
        })
        rows = json.loads(raw.decode('utf-8'))
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        metadata['error'] = f'{type(exc).__name__}: {exc}'
        return [], raw if 'raw' in locals() else b'', metadata
    active = _active_markets_from_rows(
        rows, now=now, end_grace_seconds=end_grace_seconds)
    return active, raw, metadata


def load_active_markets(path: str | Path = TAPE / 'universe.json',
                        *, now: float | None = None) -> list[dict[str, Any]]:
    """Return point-in-time metadata for currently accepting markets."""
    return load_universe_snapshot(path, now=now)[0]


def load_active_tokens(path: str | Path = TAPE / 'universe.json',
                       *, now: float | None = None) -> list[str]:
    """Return sorted YES/NO tokens for currently accepting markets."""
    out: set[str] = set()
    for row in load_active_markets(path, now=now):
        for leg in ('yes', 'no'):
            token = str(row.get(leg) or '')
            if token:
                out.add(token)
    return sorted(out)


def load_fee_schedules(
        path: str | Path = TAPE / 'universe.json',
        *, now: float | None = None) -> dict[str, dict[str, Any]]:
    """Return validated fee schedules for every active token."""
    return _fee_schedules_for_markets(load_active_markets(path, now=now))


def _fee_schedules_for_markets(
        markets: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Apply the same fee validation as the universe builder.

    Reading ``feeSchedule`` directly would classify an explicit
    ``feesEnabled=false`` market as missing and would bypass the contradictory
    enabled/rate check.  Keep one validation path for persisted universe rows.
    """
    out: dict[str, dict[str, Any]] = {}
    for row in markets:
        try:
            schedule = _fee_schedule(row)
        except ValueError:
            # Legacy universe rows without fee metadata remain visible through
            # the status path instead of being silently assigned zero fees.
            continue
        for leg in ('yes', 'no'):
            token = str(row.get(leg) or '')
            if token:
                out[token] = dict(schedule)
    return out


async def fetch_missing_books(
        tokens: list[str] | set[str],
        *,
        post: Callable[..., Any] | None = None,
        batch_size: int = 100,
        timeout: float = 20.0,
        proxy: str | None = None,
) -> tuple[dict[str, dict[str, Any] | None], set[str]]:
    """Fetch omitted stream books with explicit provenance.

    A returned REST row is retained intact, including its server timestamp and
    hash.  A token omitted from both the batch and its individual confirmation
    maps to ``None``: that is the endpoint's explicit empty-book omission, not a
    fabricated book.  Rows without timestamp/hash provenance are unavailable.
    """
    requested = sorted({str(token) for token in tokens if token})
    if not requested:
        return {}, set()
    if int(batch_size) <= 0:
        raise ValueError('batch_size must be positive')

    own_client = post is None
    client = None
    if own_client:
        client = httpx.AsyncClient(
            timeout=float(timeout), headers={'Accept': 'application/json'},
            proxy=proxy)
        async def post_fn(url: str, *, json: Any, timeout: float):
            return await client.post(url, json=json, timeout=timeout)
    else:
        post_fn = post

    def returned_map(payload: Any) -> dict[str, dict[str, Any]]:
        if not isinstance(payload, list):
            raise ValueError('books response must be a list')
        out: dict[str, dict[str, Any]] = {}
        for row in payload:
            if not isinstance(row, dict):
                raise ValueError('books response row must be an object')
            token = str(row.get('asset_id') or row.get('token_id') or '')
            if not token:
                raise ValueError('books response row lacks asset_id')
            out[token] = row
        return out

    confirmed: dict[str, dict[str, Any] | None] = {}
    unavailable: set[str] = set()

    def record(token: str, row: dict[str, Any] | None) -> None:
        if row is None:
            confirmed[token] = None
            return
        timestamp = row.get('timestamp')
        book_hash = str(row.get('hash') or '').strip()
        if timestamp in (None, '') or not book_hash:
            unavailable.add(token)
            return
        confirmed[token] = row

    async def query(ids: list[str]) -> dict[str, dict[str, Any]]:
        response = await post_fn(
            BOOKS_URL,
            json=[{'token_id': token} for token in ids],
            timeout=float(timeout),
        )
        response.raise_for_status()
        return returned_map(response.json())

    try:
        for offset in range(0, len(requested), int(batch_size)):
            chunk = requested[offset:offset + int(batch_size)]
            batch = await query(chunk)
            for token in chunk:
                row = batch.get(token)
                if row is not None:
                    record(token, row)
            pending = [token for token in chunk if token not in batch]
            # A batch omission is only a candidate; confirm every omitted token
            # individually, with bounded concurrency so a 40-token empty set
            # cannot make startup look like a multi-minute hang.
            semaphore = asyncio.Semaphore(10)

            async def confirm_one(token: str) -> tuple[str, dict[str, Any] | None]:
                async with semaphore:
                    one = await query([token])
                    return token, one.get(token)

            for token, row in await asyncio.gather(*[
                    confirm_one(token) for token in pending]):
                record(token, row)
    finally:
        if own_client and client is not None:
            await client.aclose()
    return confirmed, unavailable


async def fetch_missing_books_bounded(
        tokens: list[str] | set[str],
        *,
        post: Callable[..., Any] | None = None,
        batch_size: int = 100,
        timeout: float = 20.0,
        proxy: str | None = None,
        max_requests: int = 512,
) -> tuple[dict[str, dict[str, Any] | None], set[str], set[str]]:
    """Fetch omitted books without multiplying endpoint failures per token.

    Healthy responses keep the exact omission-confirmation semantics of
    ``fetch_missing_books``.  A failed batch marks only that batch unavailable;
    it is never retried once per omitted token.  A request budget bounds the
    remaining individual confirmations, and every unqueried token is returned
    as unavailable for fail-closed callers.
    """
    requested = sorted({str(token) for token in tokens if token})
    if not requested:
        return {}, set(), set()
    if int(batch_size) <= 0 or int(max_requests) < 0:
        raise ValueError('batch_size and max_requests must be bounded')

    own_client = post is None
    client = None
    if own_client:
        client = httpx.AsyncClient(
            timeout=float(timeout), headers={'Accept': 'application/json'},
            proxy=proxy)

        async def post_fn(url: str, *, json: Any, timeout: float):
            return await client.post(url, json=json, timeout=timeout)
    else:
        post_fn = post

    def returned_map(payload: Any) -> dict[str, dict[str, Any]]:
        if not isinstance(payload, list):
            raise ValueError('books response must be a list')
        out: dict[str, dict[str, Any]] = {}
        for row in payload:
            if not isinstance(row, dict):
                raise ValueError('books response row must be an object')
            token = str(row.get('asset_id') or row.get('token_id') or '')
            if not token:
                raise ValueError('books response row lacks asset_id')
            out[token] = row
        return out

    confirmed: dict[str, dict[str, Any] | None] = {}
    unavailable: set[str] = set()
    skipped: set[str] = set()
    requests_used = 0

    def record(token: str, row: dict[str, Any] | None) -> None:
        if row is None:
            confirmed[token] = None
            return
        timestamp = row.get('timestamp')
        book_hash = str(row.get('hash') or '').strip()
        if timestamp in (None, '') or not book_hash:
            unavailable.add(token)
            return
        confirmed[token] = row

    async def query(ids: list[str]) -> dict[str, dict[str, Any]]:
        nonlocal requests_used
        if requests_used >= int(max_requests):
            raise RuntimeError('book request budget exhausted')
        requests_used += 1
        response = await post_fn(
            BOOKS_URL,
            json=[{'token_id': token} for token in ids],
            timeout=float(timeout),
        )
        response.raise_for_status()
        return returned_map(response.json())

    try:
        for offset in range(0, len(requested), int(batch_size)):
            chunk = requested[offset:offset + int(batch_size)]
            try:
                batch = await query(chunk)
            except Exception:
                unavailable.update(chunk)
                continue
            for token in chunk:
                row = batch.get(token)
                if row is not None:
                    record(token, row)
            pending = [token for token in chunk if token not in batch]
            if not pending:
                continue
            if requests_used + len(pending) > int(max_requests):
                skipped.update(pending)
                unavailable.update(pending)
                continue
            semaphore = asyncio.Semaphore(10)

            async def confirm_one(token: str) -> tuple[str, dict[str, Any] | None]:
                async with semaphore:
                    one = await query([token])
                    return token, one.get(token)

            results = await asyncio.gather(*[
                confirm_one(token) for token in pending],
                return_exceptions=True)
            for token, result in zip(pending, results):
                if isinstance(result, BaseException):
                    unavailable.add(token)
                    continue
                _, row = result
                record(token, row)
    finally:
        if own_client and client is not None:
            await client.aclose()
    return confirmed, unavailable, skipped


async def confirm_empty_books(
        tokens: list[str] | set[str],
        *,
        post: Callable[..., Any] | None = None,
        batch_size: int = 100,
        timeout: float = 20.0,
        proxy: str | None = None,
) -> tuple[set[str], set[str]]:
    """Backward-compatible empty/live classification over REST rows."""
    confirmed, unavailable = await fetch_missing_books(
        tokens, post=post, batch_size=batch_size, timeout=timeout, proxy=proxy)
    empty = {
        token for token, row in confirmed.items()
        if row is None or not (row.get('bids') or row.get('asks'))
    }
    live = {
        token for token, row in confirmed.items()
        if row is not None and (row.get('bids') or row.get('asks'))
    }
    return empty, live.union(unavailable)


def apply_rest_books(
        cache: BookCache,
        shard_of: dict[str, int],
        confirmed: dict[str, dict[str, Any] | None],
        sink: JsonlEventSink,
        *,
        now: float,
        tick_by_token: dict[str, float] | None = None,
        session_id: str | None = None,
) -> dict[str, int]:
    """Apply REST-confirmed full or empty books with replayable provenance."""
    tick_by_token = tick_by_token or {}
    received = float(now)
    counts = {'full_books': 0, 'empty_books': 0, 'stale_books': 0}
    for token, row in sorted(confirmed.items()):
        shard = shard_of.get(token)
        if shard is None:
            raise ValueError(f'REST token is not registered in a shard: {token}')
        fallback_tick = float(tick_by_token.get(token, 0.001))
        if row is None:
            timestamp_ms = int(received * 1000)
            bids: list[dict[str, Any]] = []
            asks: list[dict[str, Any]] = []
            tick = fallback_tick
            min_size: Any = 0
            book_hash = None
            market = None
            proof = 'rest_omitted_empty_confirmation'
            event_type = 'book_empty'
        else:
            timestamp_raw = row.get('timestamp')
            book_hash = str(row.get('hash') or '').strip()
            if timestamp_raw in (None, '') or not book_hash:
                raise ValueError(f'REST book lacks timestamp/hash: {token}')
            timestamp_ms = int(timestamp_raw)
            bids = list(row.get('bids') or [])
            asks = list(row.get('asks') or [])
            tick = row.get('tick_size', fallback_tick)
            min_size = row.get('min_order_size', 0)
            market = row.get('market') or row.get('condition_id')
            empty = not bids and not asks
            proof = ('rest_empty_book' if empty
                     else 'rest_initial_book')
            event_type = 'book_empty' if empty else 'book'
            current = cache.snapshot(token)
            try:
                # The effective quote watermark includes WS deltas as well as
                # the last full snapshot.  A REST bootstrap can overlap a live
                # feed and return a snapshot newer than the last full book but
                # older than a delta already applied on top of it.  Skip that
                # snapshot here, before BookCache classifies it as a causal
                # server-time regression, so a routine startup race cannot
                # poison the session's integrity counters.
                current_ts = max(
                    int(current.get('book_timestamp_ms') or 0),
                    int(current.get('last_applied_server_ts_ms') or 0))
            except (AttributeError, TypeError, ValueError):
                current_ts = 0
            if (current is not None and current.get('ready') is True
                    and current_ts and timestamp_ms < current_ts):
                # This is a harmless startup overlap: the live socket has
                # already established a strictly newer full/delta state.  Do
                # not ask BookCache to treat the older REST repair snapshot as
                # a causal stale update; that would make every otherwise
                # complete session non-clean after a routine bootstrap.
                counts['stale_books'] += 1
                continue
        event = {
            'event_type': event_type,
            'asset_id': token,
            'market': market,
            'bids': bids,
            'asks': asks,
            'timestamp': str(timestamp_ms),
            'hash': book_hash,
            'tick_size': tick,
            'min_order_size': min_size,
            'synthetic': True,
            'proof': proof,
        }
        result = cache.apply_book_with_reason(
            event, shard=shard,
            generation=cache.shard_generation(shard),
            received_ts=received)
        if result.skipped_stale:
            # REST and the live websocket overlap.  A REST snapshot older than
            # the already-applied WS book must not replace newer state or kill
            # the collector.  The cache has retained the regression/stale
            # counters, so a session with this overlap remains non-clean while
            # the collector can continue repairing other tokens.
            counts['stale_books'] += 1
            continue
        if not result.applied:
            reason = result.reason or 'unknown'
            raise RuntimeError(
                f'REST book rejected by cache: {token} ({reason})')
        sink({
            'schema': 'poly_weather.clob_market_event_v1',
            'received_ts': received,
            'shard': shard,
            'generation': cache.shard_generation(shard),
            'session_id': session_id,
            'event': event,
        })
        key = 'empty_books' if event_type == 'book_empty' else 'full_books'
        counts[key] += 1
    return counts


def apply_empty_books(
        cache: BookCache,
        shard_of: dict[str, int],
        empty_tokens: set[str],
        sink: JsonlEventSink,
        *,
        now: float,
        tick_by_token: dict[str, float] | None = None,
        session_id: str | None = None,
) -> dict[str, int]:
    """Backward-compatible wrapper for confirmed omitted empty books."""
    return apply_rest_books(
        cache, shard_of, {token: None for token in empty_tokens}, sink,
        now=now, tick_by_token=tick_by_token, session_id=session_id)

def build_shards(tokens: list[str], *, max_assets_per_shard: int = 100) -> list[list[str]]:
    """Build deterministic shards no larger than the public stream limit."""
    if int(max_assets_per_shard) <= 0:
        raise ValueError('max_assets_per_shard must be positive')
    unique = sorted({str(token) for token in tokens if token})
    if not unique:
        return []
    size = int(max_assets_per_shard)
    return [unique[i:i + size] for i in range(0, len(unique), size)]


def build_pair_shards(
        markets: list[dict[str, Any]], *,
        max_assets_per_shard: int = 100) -> list[list[str]]:
    """Pack complete YES/NO condition pairs into deterministic bounded shards.

    A market-channel message can update both legs of one condition in a single
    ``price_change`` event.  Sorting all token ids first can place those legs on
    different sockets, causing the same multi-leg event to be delivered more
    than once.  Packing the pair together avoids that duplicated fan-out while
    retaining every token.

    A complete pair whose two tokens cannot fit in a fresh shard cannot be
    represented without exceeding the configured socket budget, so fail closed
    rather than silently choosing a partial pair.
    """
    if int(max_assets_per_shard) < 2:
        raise ValueError('max_assets_per_shard must be at least 2 for pairs')
    size = int(max_assets_per_shard)
    by_condition: dict[str, dict[str, Any]] = {}
    orphan_tokens: set[str] = set()
    seen_tokens: set[str] = set()
    for row in markets:
        if not isinstance(row, dict):
            raise ValueError('market must be an object')
        yes = str(row.get('yes') or '')
        no = str(row.get('no') or '')
        condition = str(
            row.get('conditionId') or row.get('condition_id') or '')
        if not condition:
            raise ValueError('market lacks condition id')
        if not yes or not no:
            raise ValueError(f'market {condition} lacks a YES/NO token')
        if yes == no:
            raise ValueError(f'market {condition} has identical YES/NO tokens')
        for token in (yes, no):
            if token in seen_tokens:
                raise ValueError(f'duplicate token across markets: {token}')
            seen_tokens.add(token)
        existing = by_condition.get(condition)
        pair = {'yes': yes, 'no': no}
        if existing is not None and existing != pair:
            raise ValueError(f'conflicting tokens for condition {condition}')
        by_condition[condition] = pair

    ordered = sorted(
        by_condition.items(),
        key=lambda item: (min(item[1]['yes'], item[1]['no']),
                          max(item[1]['yes'], item[1]['no']),
                          item[0]))
    shards: list[list[str]] = []
    current: list[str] = []
    for _condition, pair in ordered:
        tokens = sorted((pair['yes'], pair['no']))
        if len(tokens) > size:
            raise ValueError('condition pair exceeds max_assets_per_shard')
        if current and len(current) + len(tokens) > size:
            shards.append(sorted(current))
            current = []
        current.extend(tokens)
    if current:
        shards.append(sorted(current))

    covered = {token for shard in shards for token in shard}
    if covered != seen_tokens or len(covered) != len(seen_tokens):
        raise ValueError('pair shards do not exactly cover all condition tokens')
    return shards


def _stop(_signum, _frame) -> None:
    global STOP, SHUTDOWN_DEADLINE
    STOP = True
    if SHUTDOWN_DEADLINE is None:
        # Leave enough room inside the supervisor's SIGTERM grace window for
        # the stop boundary and final status to be fsynced.
        SHUTDOWN_DEADLINE = time.monotonic() + 2.5


def _cache_health_status(cache: BookCache, expected_tokens: int) -> str:
    stats = cache.stats()
    if any(int(stats.get(key, 0)) > 0 for key in
           ('buffer_drops', 'repair_required_tokens')):
        return 'degraded'
    if int(expected_tokens) > 0 and int(stats.get('ready_tokens', 0)) == int(expected_tokens):
        return 'running'
    return 'starting'


def _missing_token_evidence(
        expected_tokens: list[str], ready_tokens: set[str], *,
        sample_limit: int = 20) -> tuple[int, list[str]]:
    """Return bounded status evidence for tokens without a usable book."""
    missing = sorted({str(token) for token in expected_tokens if token} - ready_tokens)
    return len(missing), missing[:max(0, int(sample_limit))]


def write_membership_supplement(
        path: str | Path, journal: MembershipJournal,
) -> dict[str, Any]:
    """Publish the current union for trade-tape/sweeper readers."""
    rows = []
    for market in journal.markets():
        row = dict(market)
        row['policy'] = 'target-active-temperature-v1'
        rows.append(row)
    rows.sort(key=lambda row: str(row.get('conditionId') or ''))
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + f'.{os.getpid()}.tmp')
    payload = (json.dumps(rows, sort_keys=True, separators=(',', ':'),
                          allow_nan=False) + '\n').encode('utf-8')
    with tmp.open('wb') as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)
    return {
        'path': str(target),
        'sha256': _sha256(payload),
        'size': len(payload),
        'condition_count': len(rows),
        'token_count': len(journal.tokens()),
        'epoch_count': journal.epochs,
    }


async def apply_membership_candidate(
        stream: Any,
        journal: MembershipJournal,
        candidate: dict[str, Any],
        *,
        sink: Callable[[dict[str, Any]], None],
        session_id: str,
        max_assets_per_shard: int,
) -> dict[str, Any] | None:
    """Journal one candidate epoch, then open its late-joining shard(s)."""
    if not isinstance(candidate, dict):
        raise ValueError('membership candidate must be an object')
    markets = candidate.get('markets')
    if not isinstance(markets, list) or not markets:
        raise ValueError('membership candidate lacks markets')
    known = {
        str(market.get('conditionId') or '').lower()
        for market in journal.markets()
    }
    new_markets = [
        dict(market) for market in markets
        if str(market.get('conditionId') or '').lower() not in known
    ]
    if not new_markets:
        return None
    shards = build_pair_shards(
        new_markets, max_assets_per_shard=max_assets_per_shard)
    epoch = journal.add(
        reason=str(candidate.get('reason') or 'catalog_new'),
        observed_ts=float(candidate['observed_ts']),
        source_ts=(float(candidate['source_ts'])
                   if candidate.get('source_ts') is not None else None),
        source_sha256=(str(candidate['source_sha256'])
                       if candidate.get('source_sha256') else None),
        markets=new_markets,
        shards=shards,
    )
    sink({
        'schema': 'poly_weather.clob_l2_membership_event_v1',
        'session_id': session_id,
        'received_ts': time.time(),
        'membership': epoch,
    })
    fee_schedules = {
        str(token): _fee_schedule(market)
        for market in new_markets
        for token in (market.get('yes'), market.get('no'))
        if token
    }
    for shard in shards:
        await stream.add_shard(shard, fee_schedules=fee_schedules)
    return epoch


async def run_period(
    tokens: list[str],
    *,
    sink: JsonlEventSink,
    status_path: Path,
    period_seconds: float,
    max_assets_per_shard: int = 100,
    ready_timeout: float = 90.0,
    proxy: str | None = None,
    tick_by_token: dict[str, float] | None = None,
    fee_schedules: dict[str, dict[str, Any]] | None = None,
    universe_raw: bytes | None = None,
    universe_metadata: dict[str, Any] | None = None,
    markets: list[dict[str, Any]] | None = None,
    candidate_provider: Callable[[], Any] | None = None,
    candidate_ack: Callable[[Any], None] | None = None,
    discovery_interval: float = 30.0,
    membership_supplement_path: str | Path | None = None,
    replicas_per_shard: int = 1,
    replica_reorder_ms: float = 5000.0,
) -> dict[str, Any]:
    """Run one bounded connection generation over ``tokens``.

    A session is durable only after at least one shard has connected.  Failed
    startup attempts update ``status_path`` but create no JSONL tape, no
    manifest, and no session boundary.  Events that arrive while ``start()``
    is waiting for readiness are held in a small ordered buffer and flushed
    only after the start boundary exists.
    """
    if markets is not None:
        shards = build_pair_shards(
            markets, max_assets_per_shard=max_assets_per_shard)
        expected_tokens = sorted({
            str(token) for market in markets for token in (
                market.get('yes'), market.get('no')) if token})
        if sorted({str(token) for token in tokens if token}) != expected_tokens:
            raise ValueError('market rows and token list disagree')
    else:
        shards = build_shards(tokens, max_assets_per_shard=max_assets_per_shard)
    if not shards:
        raise ValueError('no active tokens to subscribe')
    fee_schedules = fee_schedules or {}
    missing_fees = sorted(
        token for shard in shards for token in shard
        if token not in fee_schedules)
    if missing_fees:
        # Fee completeness is a precondition of a replayable execution session.
        raise ValueError(
            f'fee schedule missing for {len(missing_fees)}/{len(tokens)} tokens: '
            + ','.join(missing_fees[:10]))
    cache = BookCache(
        max_buffered_events_per_token=5000,
        max_buffered_events_total=100_000,
    )
    session_id = uuid.uuid4().hex
    journal: MembershipJournal | None = None
    if markets is not None:
        journal = MembershipJournal(
            session_id=session_id,
            started_ts=time.time(),
            initial_markets=list(markets),
            initial_shards=shards,
        )
    if candidate_provider is not None:
        if journal is None:
            raise ValueError('dynamic discovery requires explicit market rows')
        if not math.isfinite(float(discovery_interval)) or float(discovery_interval) <= 0:
            raise ValueError('discovery_interval must be positive')
    # A long session still needs a recent scope snapshot.  The universe is
    # refreshed by the recorder independently; allowing a 12h file age would
    # silently admit markets that were absent from the current strategy lane.
    max_universe_age = MAX_UNIVERSE_AGE_SECONDS
    session_start_events = int(getattr(sink, 'events', 0))
    status: dict[str, Any] = {
        'schema': 'clob_l2_collector_status_v1',
        'session_id': session_id,
        'session_confirmed': False,
        'pid': os.getpid(),
        'updated_at_epoch': time.time(),
        'updated_at_utc': _utc(),
        'status': 'starting',
        'initial_universe': {
            'registered_tokens': len(tokens),
            'token_count': len(tokens),
            'shard_count': len(shards),
        },
        'registered_tokens': len(tokens),
        'ready_tokens': 0,
        'shards': len(shards),
        'universe_age_seconds': None,
        'universe_max_age_seconds': max_universe_age,
        'universe_fresh': False,
        'event_types': {},
        **_status_tape_fields(
            sink, session_id=session_id,
            session_start_events=session_start_events),
        'cache_stats': cache.stats(),
        'empty_tokens': 0,
        'bootstrapped_tokens': 0,
        'rest_stale_books': 0,
        'missing_token_count': len({str(token) for token in tokens if token}),
        'missing_tokens_sample': sorted({
            str(token) for token in tokens if token})[:20],
        'fee_schedule_tokens': sum(
            token in fee_schedules for token in tokens),
        'missing_fee_schedule_tokens': sum(
            token not in fee_schedules for token in tokens),
        'fee_schedule_status': (
            'complete' if all(token in fee_schedules for token in tokens)
            else 'incomplete'),
        'errors': [],
    }
    manifest: dict[str, Any] | None = None
    # Startup events are spooled to disk, not held in a bounded in-memory list.
    # The live market socket can deliver tens of thousands of updates while
    # readiness/manifest setup is still running; silently dropping them makes
    # the resulting session impossible to replay from its start boundary.
    startup_spool_path = sink.root / f'.startup_events_{session_id}.jsonl'
    startup_status_spool_path = sink.root / f'.startup_status_{session_id}.jsonl'
    startup_spool_count = 0
    startup_status_spool_count = 0
    startup_spool_fh: Any = None
    startup_status_spool_fh: Any = None
    persist_market_events = True

    def _append_spool(fh: Any, row: dict[str, Any]) -> None:
        fh.write(json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n')
        fh.flush()

    def _close_spools() -> None:
        nonlocal startup_spool_fh, startup_status_spool_fh
        for fh in (startup_spool_fh, startup_status_spool_fh):
            if fh is not None:
                try:
                    fh.flush()
                    os.fsync(fh.fileno())
                finally:
                    fh.close()
        startup_spool_fh = None
        startup_status_spool_fh = None

    def _iter_spool(path: Path):
        if not path.exists():
            return
        with path.open(encoding='utf-8') as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)

    shard_of = {
        token: shard_index
        for shard_index, shard in enumerate(shards)
        for token in shard
    }

    def publish(status_value: str = 'running') -> None:
        cache_status = _cache_health_status(cache, len(tokens))
        if status_value == 'degraded' and cache_status == 'starting':
            cache_status = 'degraded'
        ready = set(cache.ready_tokens())
        missing_count, missing_sample = _missing_token_evidence(tokens, ready)
        stream_health = stream.health()
        status.update({
            'updated_at_epoch': time.time(),
            'updated_at_utc': _utc(),
            'repair_attempts': int(status.get('repair_attempts', 0)),
            'status': cache_status,
            'current_universe_token_count': len(tokens),
            'ready_tokens': len(ready),
            'registered_tokens': len(tokens),
            'event_types': dict(sorted(stream_health.get('event_types', {}).items())),
            'heartbeats_sent': stream_health.get('heartbeats_sent'),
            'pongs_received': stream_health.get('pongs_received'),
            'connections': stream_health.get('connections'),
            'reconnects': stream_health.get('reconnects'),
            'gaps': stream_health.get('gaps'),
            'stale_cache_skips': stream_health.get('stale_cache_skips'),
            'stale_cache_skip_reasons': dict(
                stream_health.get('stale_cache_skip_reasons') or {}),
            'stream_config': {
                'heartbeat_interval': getattr(stream, 'heartbeat_interval', None),
                'heartbeat_timeout': getattr(stream, 'heartbeat_timeout', None),
                'connect_timeout': getattr(stream, 'connect_timeout', None),
                'max_concurrent_connects': getattr(
                    stream, 'max_concurrent_connects', None),
                'replicas_per_shard': getattr(
                    stream, 'replicas_per_shard', int(replicas_per_shard)),
                'replica_reorder_ms': getattr(
                    stream, 'replica_reorder_ms', float(replica_reorder_ms)),
                'replica_barrier_stall_ms': getattr(
                    stream, 'replica_barrier_stall_seconds', None) * 1000.0
                    if getattr(stream, 'replica_barrier_stall_seconds', None)
                    is not None else None,
                'merge_order_scope': stream_health.get('merge_order_scope'),
            },
            'physical_connections': stream_health.get(
                'physical_connections', stream_health.get('connections')),
            'physical_disconnects': stream_health.get('physical_disconnects'),
            'recovered_transport_losses': stream_health.get(
                'recovered_transport_losses'),
            'uncovered_transport_losses': stream_health.get(
                'uncovered_transport_losses'),
            'redundancy_degraded_events': stream_health.get(
                'redundancy_degraded_events'),
            'replicas_per_shard': stream_health.get(
                'replicas_per_shard', int(replicas_per_shard)),
            'redundancy_ready': stream_health.get('redundancy_ready'),
            'lane_reconnects': stream_health.get('lane_reconnects'),
            'replica_duplicates': stream_health.get('replica_duplicates'),
            'replica_bootstrap_superseded': stream_health.get(
                'replica_bootstrap_superseded'),
            'replica_reorder_pending': stream_health.get(
                'replica_reorder_pending'),
            'stale_lane_recoveries': stream_health.get(
                'stale_lane_recoveries'),
            'barrier_stall_recoveries': stream_health.get(
                'barrier_stall_recoveries'),
            'continuity_events': list(
                stream_health.get('continuity_events') or []),
            'fatal_error': stream_health.get('fatal_error'),
            'shard_health': [dict(row) for row in stream_health.get('shards', [])],
            **_status_tape_fields(
                sink, session_id=session_id,
                session_start_events=session_start_events),
            'cache_stats': cache.stats(),
            'empty_tokens': status.get('empty_tokens', 0),
            'bootstrapped_tokens': status.get('bootstrapped_tokens', 0),
            'rest_stale_books': status.get('rest_stale_books', 0),
            'missing_token_count': missing_count,
            'missing_tokens_sample': missing_sample,
            'fee_schedule_tokens': sum(
                token in fee_schedules for token in tokens),
            'missing_fee_schedule_tokens': sum(
                token not in fee_schedules for token in tokens),
            'fee_schedule_status': (
                'complete' if all(token in fee_schedules for token in tokens)
                else 'incomplete'),
            'errors': list(stream_health.get('errors', [])),
        })
        if stream_health.get('fatal_error'):
            status['status'] = 'failed'
        if status['missing_fee_schedule_tokens']:
            if cache_status == 'running':
                status['status'] = 'degraded'
            status['error'] = (
                f'fee schedule missing for '
                f'{status["missing_fee_schedule_tokens"]}/{len(tokens)} tokens')
        else:
            status.pop('error', None)
        _atomic_json(status_path, status)

    def event_sink(row: dict[str, Any]) -> None:
        if not persist_market_events:
            return
        # A websocket book can arrive before ``start()`` returns.  Spool it
        # until the manifest/start boundary has been committed so replay never
        # sees a market event outside an explicit session and no startup event
        # is silently lost under burst load.
        nonlocal startup_spool_fh, startup_spool_count
        if status.get('session_confirmed'):
            sink(row)
            return
        if startup_spool_fh is None:
            startup_spool_fh = startup_spool_path.open('a', encoding='utf-8')
        _append_spool(startup_spool_fh, dict(row))
        startup_spool_count += 1

    def status_sink(row: dict[str, Any]) -> None:
        if not persist_market_events:
            return
        nonlocal startup_status_spool_fh, startup_status_spool_count
        if status.get('session_confirmed'):
            sink({
                'schema': 'poly_weather.clob_stream_status_event_v1',
                'received_ts': time.time(),
                'session_id': session_id,
                'status_event': row,
            })
        else:
            if startup_status_spool_fh is None:
                startup_status_spool_fh = startup_status_spool_path.open(
                    'a', encoding='utf-8')
            _append_spool(startup_status_spool_fh, dict(row))
            startup_status_spool_count += 1
        publish('starting')

    stream = ClobMarketCacheStream(
        cache, shards, proxy=proxy, ready_timeout=ready_timeout,
        # The Japan VLESS route has measured TLS handshakes of 1.5-3s even
        # under modest parallel load.  Twenty seconds is too tight for nine
        # cold connections and turns a healthy-but-slow startup into a gap.
        connect_timeout=max(60.0, float(ready_timeout)),
        ready_poll=0.25, start_stagger=0.75,
        max_concurrent_connects=2,
        reconnect_backoff=1.0, max_reconnect_backoff=30.0,
        event_sink=event_sink, status_sink=status_sink, session_id=session_id,
        fee_schedules=fee_schedules,
        replicas_per_shard=int(replicas_per_shard),
        replica_reorder_ms=float(replica_reorder_ms),
    )
    publish('starting')
    heartbeat_done = False
    session_started = False
    startup_complete = False
    terminal_error: BaseException | None = None

    async def status_heartbeat() -> None:
        while not heartbeat_done:
            await asyncio.sleep(5)
            if heartbeat_done:
                break
            publish('starting')

    heartbeat_task = asyncio.create_task(status_heartbeat())

    def confirm_session(started_health: dict[str, Any]) -> dict[str, Any]:
        """Atomically publish the manifest and start boundary for one session."""
        nonlocal manifest
        manifest = write_session_manifest(
            sink.root,
            session_id=session_id,
            tokens=tokens,
            shards=shards,
            max_assets_per_shard=max_assets_per_shard,
            universe_raw=universe_raw,
            universe_metadata=universe_metadata,
            max_universe_age_seconds=max_universe_age,
        )
        if ((universe_metadata or {}).get('exists') is True
                and manifest.get('universe_fresh') is not True):
            raise RuntimeError(
                'L2 universe snapshot is stale at session start: '
                f"age={manifest.get('universe_age_seconds')}s")
        status.update({
            'session_confirmed': True,
            'manifest_path': manifest['path'],
            'manifest_sha256': manifest['sha256'],
            'universe_age_seconds': manifest['universe_age_seconds'],
            'universe_max_age_seconds': manifest['universe_max_age_seconds'],
            'universe_fresh': manifest['universe_fresh'],
        })
        sink({
            'schema': 'poly_weather.clob_l2_session_boundary_v1',
            'boundary': 'start',
            'session_id': session_id,
            'received_ts': time.time(),
            'registered_tokens': len(tokens),
            'shard_count': len(shards),
            'universe_age_seconds': manifest['universe_age_seconds'],
            'universe_max_age_seconds': manifest['universe_max_age_seconds'],
            'universe_fresh': manifest['universe_fresh'],
            'manifest_path': manifest['path'],
            'manifest_sha256': manifest['sha256'],
        })
        # Close and fsync the startup spools before publishing their contents.
        _close_spools()
        for row in _iter_spool(startup_status_spool_path):
            sink({
                'schema': 'poly_weather.clob_stream_status_event_v1',
                'received_ts': time.time(),
                'session_id': session_id,
                'status_event': row,
            })
        for row in _iter_spool(startup_spool_path):
            sink(row)
        status['startup_events_spooled'] = startup_spool_count
        if startup_status_spool_count:
            status['startup_status_events_spooled'] = startup_status_spool_count
        for path in (startup_spool_path, startup_status_spool_path):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        if journal is not None and membership_supplement_path is not None:
            supplement = write_membership_supplement(
                membership_supplement_path, journal)
            status['membership_supplement'] = supplement
        status['event_types'] = dict(sorted(
            started_health.get('event_types', {}).items()))
        return manifest

    try:
        health = await stream.start(wait_for_ready=True)
        if health.get('fatal_error'):
            raise RuntimeError(
                'L2 stream merge failed: '
                + str(health['fatal_error'].get('error') or 'unknown'))
        if heartbeat_task.done():
            await asyncio.gather(heartbeat_task, return_exceptions=True)
        if (int(replicas_per_shard) > 1
                and health.get('redundancy_ready') is not True):
            raise RuntimeError('L2 stream redundancy not ready')
        shard_rows = list(health.get('shards', []))
        shard_failures = [
            row for row in shard_rows if not row.get('connected')]
        connected_shards = [
            row for row in shard_rows if row.get('connected')]
        # A pure transport failure is not a session.  Once any shard has
        # connected, however, preserve the real evidence and close it as an
        # incomplete session rather than silently discarding it.
        if not connected_shards and not cache.ready_tokens():
            raise RuntimeError('L2 stream failed to connect')
        # Persist the session before any REST bootstrap event is emitted.
        manifest = confirm_session(health)
        session_period_started = time.monotonic()
        session_started = True
        ready = set(cache.ready_tokens())
        missing = set(tokens) - ready
        if missing:
            confirmed, unavailable, skipped = await fetch_missing_books_bounded(
                sorted(missing), proxy=proxy, max_requests=512)
            if skipped:
                status['bootstrap_request_budget_skipped'] = len(skipped)
            if unavailable:
                raise RuntimeError(
                    'L2 stream books unavailable from WebSocket/REST: ' +
                    ','.join(sorted(unavailable)[:10]))
            rest_counts = apply_rest_books(
                cache, shard_of, confirmed, sink, now=time.time(),
                tick_by_token=tick_by_token, session_id=session_id)
            status['empty_tokens'] = rest_counts['empty_books']
            status['bootstrapped_tokens'] = rest_counts['full_books']
            status['rest_stale_books'] = rest_counts['stale_books']
        ready = set(cache.ready_tokens())
        status['ready_tokens'] = len(ready)
        # Bootstrap REST is the authoritative repair attempt for this
        # generation.  Record it before entering the heartbeat loop so a
        # persistently missing token cannot trigger another request every
        # two seconds.
        repair_generations = status.setdefault('repair_generations', {})
        if not isinstance(repair_generations, dict):
            repair_generations = {}
            status['repair_generations'] = repair_generations
        bootstrap_epoch = int(cache.stats().get('integrity_epoch', 0))
        repair_epochs = status.setdefault('repair_integrity_epochs', {})
        if not isinstance(repair_epochs, dict):
            repair_epochs = {}
            status['repair_integrity_epochs'] = repair_epochs
        for shard in range(len(shards)):
            repair_generations[str(shard)] = str(cache.shard_generation(shard))
            repair_epochs[str(shard)] = str(bootstrap_epoch)
        startup_complete = True
        publish('running' if len(ready) == len(tokens) else 'degraded')
        deadline = session_period_started + max(0.0, float(period_seconds))
        next_discovery = time.monotonic() + float(discovery_interval)
        next_shard_index = len(shards)
        while not STOP and time.monotonic() < deadline:
            now = time.monotonic()
            sleep_for = min(2.0, max(0.1, deadline - now))
            if journal is not None and candidate_provider is not None:
                sleep_for = min(
                    sleep_for, max(0.01, next_discovery - now))
            await asyncio.sleep(sleep_for)
            stream_health = stream.health()
            if stream_health.get('fatal_error'):
                raise RuntimeError(
                    'L2 stream merge failed: '
                    + str(stream_health['fatal_error'].get('error') or 'unknown'))
            if (journal is not None and candidate_provider is not None
                    and time.monotonic() >= next_discovery):
                candidates = await candidate_provider()
                for candidate in candidates or []:
                    epoch = await apply_membership_candidate(
                        stream, journal, candidate, sink=sink,
                        session_id=session_id,
                        max_assets_per_shard=max_assets_per_shard)
                    if epoch is None:
                        if candidate_ack is not None:
                            candidate_ack([candidate])
                        continue
                    added_tokens = list(epoch['tokens'])
                    tokens = sorted(set(tokens).union(added_tokens))
                    for offset, shard in enumerate(epoch['shards']):
                        index = next_shard_index + offset
                        for token in shard:
                            shard_of[token] = index
                    next_shard_index += len(epoch['shards'])
                    for market in epoch['markets']:
                        schedule = _fee_schedule(market)
                        for token in (market.get('yes'), market.get('no')):
                            if token:
                                fee_schedules[str(token)] = dict(schedule)
                    if membership_supplement_path is not None:
                        status['membership_supplement'] = (
                            write_membership_supplement(
                                membership_supplement_path, journal))
                    status['membership_epochs'] = journal.epochs
                    if candidate_ack is not None:
                        candidate_ack([candidate])
                    publish('running' if set(journal.tokens()).issubset(
                        set(cache.ready_tokens())) else 'degraded')
                next_discovery = time.monotonic() + float(discovery_interval)
            live_shard_count = max(
                len(shards), len(getattr(stream, 'shards', [])),
                max(shard_of.values(), default=-1) + 1)
            current_generations = {
                int(shard): cache.shard_generation(int(shard))
                for shard in range(live_shard_count)
            }
            repair_generations = status.setdefault('repair_generations', {})
            if not isinstance(repair_generations, dict):
                repair_generations = {}
                status['repair_generations'] = repair_generations
            integrity_epoch = int(cache.stats().get('integrity_epoch', 0))
            repair_epochs = status.setdefault('repair_integrity_epochs', {})
            if not isinstance(repair_epochs, dict):
                repair_epochs = {}
                status['repair_integrity_epochs'] = repair_epochs
            if hasattr(stream, 'missing_tokens'):
                missing_now = stream.missing_tokens()
            else:
                missing_now = sorted(set(tokens) - set(cache.ready_tokens()))
            repairable = [
                token for token in missing_now
                if (str(current_generations.get(int(shard_of[token]), 0))
                    != str(repair_generations.get(str(shard_of[token]), ''))
                    or str(integrity_epoch)
                    != str(repair_epochs.get(str(shard_of[token]), '')))
            ]
            if repairable and time.monotonic() < deadline:
                confirmed, unavailable, skipped = await fetch_missing_books_bounded(
                    repairable, proxy=proxy, max_requests=512)
                status['repair_attempts'] = int(status.get('repair_attempts', 0)) + 1
                status['repair_missing_tokens'] = len(repairable)
                status['repair_unavailable_tokens'] = len(unavailable)
                status['repair_skipped_tokens'] = len(skipped)
                if not unavailable:
                    apply_rest_books(
                        cache, shard_of, confirmed, sink, now=time.time(),
                        tick_by_token=tick_by_token, session_id=session_id)
                # Mark a generation as attempted after success or failure.  A
                # future reconnect advances the generation and re-enables it.
                repaired_shards = {
                    int(shard_of[token]) for token in repairable}
                for shard in repaired_shards:
                    repair_generations[str(shard)] = str(
                        current_generations.get(shard, 0))
                    repair_epochs[str(shard)] = str(integrity_epoch)
            publish('degraded')
    except Exception as exc:
        terminal_error = exc
        try:
            publish('error')
        except Exception:
            pass
        # Preserve the concrete startup/readiness failure in status even when
        # no durable session was confirmed.  The outer run_loop rewrites this
        # atomically; this write closes the race window before stop().
        if not status.get('session_confirmed'):
            status['error'] = f'{type(exc).__name__}: {exc}'
        _atomic_json(status_path, status)
        raise
    finally:
        # The stop boundary is the final record for this session.  Sockets can
        # still dispatch buffered frames while ``stop()`` is closing, so seal
        # the market-event sink before appending the boundary.  Otherwise a
        # later restart would replay unrelated events after the stop and turn
        # a complete session into an ambiguous one.
        persist_market_events = False
        _close_spools()
        heartbeat_done = True
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task, return_exceptions=True)

        # Quiesce sockets/tasks before computing the final boundary.  The
        # boundary is immutable session evidence, so it must describe the same
        # stream state replay can reconstruct from the records before it.
        cleanup_error: str | None = None
        remaining = (
            max(0.05, SHUTDOWN_DEADLINE - time.monotonic())
            if SHUTDOWN_DEADLINE is not None
            else TERMINAL_CLEANUP_TIMEOUT_SECONDS)
        try:
            stopped_health = await asyncio.wait_for(
                stream.stop(), timeout=remaining)
            cleanup_health = (
                stopped_health if isinstance(stopped_health, dict)
                else stream.health())
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            cleanup_error = f'{type(exc).__name__}: cleanup deadline reached'
            cleanup_health = stream.health()
        except Exception as exc:  # keep the durable boundary on cleanup failure
            cleanup_error = f'{type(exc).__name__}: {exc}'
            cleanup_health = stream.health()
        final_manifest: dict[str, Any] | None = None
        final_journal_ref: dict[str, Any] | None = None
        if session_started and manifest is not None and journal is not None:
            finalized_at = time.time()
            final_journal_ref = write_membership_journal(sink.root, journal)
            final_markets = journal.markets()
            final_universe_raw = (json.dumps(
                final_markets, sort_keys=True, separators=(',', ':'),
                allow_nan=False) + '\n').encode('utf-8')
            final_manifest = write_session_manifest(
                sink.root,
                session_id=session_id,
                tokens=journal.tokens(),
                shards=journal.shards(),
                max_assets_per_shard=max_assets_per_shard,
                universe_raw=final_universe_raw,
                universe_metadata={
                    'exists': True,
                    'mtime_epoch': finalized_at,
                    'mtime_utc': _utc(finalized_at),
                    'membership_epochs': journal.epochs,
                },
                max_universe_age_seconds=max_universe_age,
                created_at=finalized_at,
                membership_journal=final_journal_ref,
            )
        if session_started and manifest is not None:
            final_ready = int(cleanup_health.get('ready_tokens', 0))
            final_errors = list(cleanup_health.get('errors', []))
            final_missing = sorted(set(tokens) - set(cache.ready_tokens()))
            final_cache_stats = cache.stats()
            final_gaps = cleanup_health.get('gaps')
            final_reconnects = cleanup_health.get('reconnects')
            final_parse_errors = cleanup_health.get('parse_errors')
            final_cache_rejections = cleanup_health.get('cache_rejections')
            final_persistence_errors = cleanup_health.get('persistence_errors')
            final_missing_fee = sorted(
                token for token in tokens if token not in fee_schedules)
            fee_complete = not final_missing_fee
            final_heartbeats = cleanup_health.get('heartbeats_sent')
            final_pongs = cleanup_health.get('pongs_received')
            heartbeat_evidence_complete = bool(
                isinstance(final_heartbeats, int)
                and not isinstance(final_heartbeats, bool)
                and final_heartbeats > 0
                and isinstance(final_pongs, int)
                and not isinstance(final_pongs, bool)
                and final_pongs > 0
            )
            session_complete = bool(
                startup_complete
                and not final_missing
                and not final_errors
                and final_gaps == 0
                and final_reconnects == 0
                and heartbeat_evidence_complete
                and final_parse_errors == 0
                and final_cache_rejections == 0
                and final_persistence_errors == 0
                and int(final_cache_stats.get('buffer_drops', 0)) == 0
                and int(final_cache_stats.get('repair_required_tokens', 0)) == 0
                and final_ready == len(tokens)
                and manifest.get('universe_fresh') is True
                and fee_complete
                and cleanup_error is None
            )
            # ``session_complete`` answers whether every token was covered;
            # ``session_clean`` is the stricter execution-evidence gate.
            # Small server-time regressions are safely skipped by the cache,
            # but an exact strict replay must not silently treat skipped
            # updates as a perfectly clean session.
            session_clean = bool(
                session_complete
                and int(final_cache_stats.get('server_time_regressions', 0)) == 0
                and int(final_cache_stats.get('large_server_time_regressions', 0)) == 0
                and int(final_cache_stats.get('stale_changes', 0)) == 0
                and cleanup_error is None
            )
            sink({
                'schema': 'poly_weather.clob_l2_session_boundary_v1',
                'boundary': 'stop',
                'session_id': session_id,
                'received_ts': time.time(),
                'registered_tokens': len(tokens),
                'ready_tokens': final_ready,
                'missing_token_count': len(final_missing),
                'missing_tokens_sample': final_missing[:20],
                'session_complete': session_complete,
                'session_clean': session_clean,
                'fee_schedule_status': (
                    'complete' if fee_complete else 'incomplete'),
                'missing_fee_schedule_tokens': len(final_missing_fee),
                'missing_fee_schedule_sample': final_missing_fee[:20],
                'stale_cache_skips': cleanup_health.get('stale_cache_skips'),
                'stale_cache_skip_reasons': dict(
                    cleanup_health.get('stale_cache_skip_reasons') or {}),
                'universe_age_seconds': manifest['universe_age_seconds'],
                'universe_max_age_seconds': manifest['universe_max_age_seconds'],
                'universe_fresh': manifest['universe_fresh'],
                'manifest_path': manifest['path'],
                'manifest_sha256': manifest['sha256'],
                'final_manifest_path': (
                    final_manifest['path'] if final_manifest else None),
                'final_manifest_sha256': (
                    final_manifest['sha256'] if final_manifest else None),
                'membership_journal': final_journal_ref,
                'membership_epochs': journal.epochs if journal else 0,
                'final_token_count': (
                    final_manifest['token_count'] if final_manifest
                    else len(tokens)),
                'final_shard_count': (
                    final_manifest['shard_count'] if final_manifest
                    else len(shards)),
                'cache_stats': final_cache_stats,
                'health': dict(cleanup_health),
            })

        if not session_started:
            status.update({
                'session_confirmed': False,
                'status': 'error',
                'ready_tokens': int(cleanup_health.get('ready_tokens', 0)),
                'errors': list(cleanup_health.get('errors', [])),
                'updated_at_epoch': time.time(),
                'updated_at_utc': _utc(),
            })
            if terminal_error is not None:
                status['error'] = (
                    f'{type(terminal_error).__name__}: {terminal_error}')
            if cleanup_error:
                status['cleanup_error'] = cleanup_error
            _atomic_json(status_path, status)
        elif manifest is not None:
            status.update({
                'status': (
                    'error' if terminal_error is not None or cleanup_error
                    else 'stopped'),
                'current_universe_token_count': len(tokens),
                'ready_tokens': final_ready,
                'registered_tokens': len(tokens),
                'manifest_path': manifest['path'],
                'manifest_sha256': manifest['sha256'],
                'final_manifest_path': (
                    final_manifest['path'] if final_manifest else None),
                'final_manifest_sha256': (
                    final_manifest['sha256'] if final_manifest else None),
                'membership_journal': final_journal_ref,
                'membership_epochs': journal.epochs if journal else 0,
                'universe_age_seconds': manifest['universe_age_seconds'],
                'universe_max_age_seconds': manifest['universe_max_age_seconds'],
                'universe_fresh': manifest['universe_fresh'],
                'event_types': dict(sorted(cleanup_health.get('event_types', {}).items())),
                'physical_connections': cleanup_health.get('physical_connections'),
                'physical_disconnects': cleanup_health.get('physical_disconnects'),
                'recovered_transport_losses': cleanup_health.get('recovered_transport_losses'),
                'uncovered_transport_losses': cleanup_health.get('uncovered_transport_losses'),
                'redundancy_degraded_events': cleanup_health.get('redundancy_degraded_events'),
                'replicas_per_shard': cleanup_health.get('replicas_per_shard'),
                'redundancy_ready': cleanup_health.get('redundancy_ready'),
                'lane_reconnects': cleanup_health.get('lane_reconnects'),
                'replica_duplicates': cleanup_health.get('replica_duplicates'),
                'replica_bootstrap_superseded': cleanup_health.get('replica_bootstrap_superseded'),
                'replica_reorder_pending': cleanup_health.get('replica_reorder_pending'),
                'stale_lane_recoveries': cleanup_health.get('stale_lane_recoveries'),
                'barrier_stall_recoveries': cleanup_health.get('barrier_stall_recoveries'),
                'continuity_events': list(cleanup_health.get('continuity_events') or []),
                **_status_tape_fields(
                    sink, session_id=session_id,
                    session_start_events=session_start_events),
                'cache_stats': final_cache_stats,
                'empty_tokens': status.get('empty_tokens', 0),
                'bootstrapped_tokens': status.get('bootstrapped_tokens', 0),
                'rest_stale_books': status.get('rest_stale_books', 0),
                'missing_token_count': len(final_missing),
                'missing_tokens_sample': final_missing[:20],
                'session_complete': session_complete,
                'session_clean': session_clean,
                'fee_schedule_status': (
                    'complete' if fee_complete else 'incomplete'),
                'missing_fee_schedule_tokens': len(final_missing_fee),
                'missing_fee_schedule_sample': final_missing_fee[:20],
                'errors': final_errors,
                'updated_at_epoch': time.time(),
                'updated_at_utc': _utc(),
            })
            if cleanup_error:
                status['cleanup_error'] = cleanup_error
            if terminal_error is not None:
                status['error'] = (
                    f'{type(terminal_error).__name__}: {terminal_error}')
            _atomic_json(status_path, status)
    return status


async def run_loop(
    *,
    output_dir: Path,
    status_path: Path,
    period_seconds: float,
    max_assets_per_shard: int,
    ready_timeout: float,
    proxy: str | None,
    universe_path: Path = TAPE / 'universe.json',
    catalog_baseline_path: Path | None = None,
    membership_supplement_path: Path | None = None,
    catalog_interval: float = 10.0,
    activity_interval: float = 2.0,
    replicas_per_shard: int = 1,
    replica_reorder_ms: float = 5000.0,
    max_periods: int = 0,
) -> int:
    sink = JsonlEventSink(output_dir)
    started = _utc()
    retry_backoff = 2.0
    retry_backoff_max = 300.0
    attempted_periods = 0
    try:
        while not STOP:
            if int(max_periods) > 0 and attempted_periods >= int(max_periods):
                break
            attempted_periods += 1
            # An L2 session is live market data, not the 48-hour settlement
            # retention view.  Subscribing to already-ended markets adds empty
            # shards and makes a transient server close look like a data gap
            # in the subsequent trade-coverage audit.
            active_markets, universe_raw, universe_metadata = (
                load_universe_snapshot(universe_path))
            active_markets = _live_markets_from_active(
                active_markets, now=time.time())
            tokens = sorted({
                str(row.get(leg) or '')
                for row in active_markets
                for leg in ('yes', 'no')
                if row.get(leg)
            })
            tick_by_token = {
                str(row.get(leg)): float(row.get('tick') or 0.001)
                for row in active_markets
                for leg in ('yes', 'no')
                if row.get(leg)
            }
            fee_schedules = _fee_schedules_for_markets(active_markets)
            if not tokens:
                previous_status: dict[str, Any] = {}
                try:
                    loaded_status = json.loads(status_path.read_text())
                    if isinstance(loaded_status, dict):
                        previous_status = loaded_status
                except (FileNotFoundError, json.JSONDecodeError, OSError):
                    pass
                previous_status.update({
                    'schema': 'clob_l2_collector_status_v1',
                    'pid': os.getpid(), 'started_at_utc': started,
                    'updated_at_epoch': time.time(), 'updated_at_utc': _utc(),
                    'status': 'no_active_universe', 'registered_tokens': 0,
                    'ready_tokens': 0, 'shards': 0, 'event_types': {},
                    'universe': universe_metadata,
                    'current_universe_token_count': 0,
                    'session_registered_token_count': previous_status.get(
                        'registered_tokens'),
                    'events_written': previous_status.get('events_written', 0),
                    'files': previous_status.get('files', []),
                    'process_events_written': sink.events,
                    'process_files': sorted(sink.files),
                    'errors': [f'{universe_path} has no active tokens'],
                })
                _atomic_json(status_path, previous_status)
                await asyncio.sleep(30)
                continue
            candidate_provider = None
            discovery_service = None
            if catalog_baseline_path is not None:
                baseline = tad.load_catalog_baseline(catalog_baseline_path)
                discovery = tad.TargetActiveDiscovery(
                    started_ts=time.time(),
                    catalog_baseline=baseline,
                    membership_markets={
                        str(row.get('conditionId') or '').lower(): dict(row)
                        for row in active_markets
                        if row.get('conditionId')
                    },
                )
                discovery_service = tad.TargetActiveDiscoveryService(
                    discovery,
                    catalog_fetcher=tad.fetch_active_temperature_catalog,
                    activity_fetcher=tad.fetch_target_activity,
                    catalog_interval=catalog_interval,
                    activity_interval=activity_interval,
                )
                candidate_provider = discovery_service.poll
            try:
                result = await run_period(
                    tokens, sink=sink, status_path=status_path,
                    period_seconds=period_seconds,
                    max_assets_per_shard=max_assets_per_shard,
                    ready_timeout=ready_timeout, proxy=proxy,
                    tick_by_token=tick_by_token,
                    fee_schedules=fee_schedules,
                    universe_raw=universe_raw,
                    universe_metadata=universe_metadata,
                    markets=active_markets,
                    candidate_provider=candidate_provider,
                    candidate_ack=(
                        discovery_service.acknowledge
                        if discovery_service is not None else None),
                    discovery_interval=1.0,
                    membership_supplement_path=membership_supplement_path,
                    replicas_per_shard=replicas_per_shard,
                    replica_reorder_ms=replica_reorder_ms,
                )
                if discovery_service is not None and discovery_service.errors:
                    result['discovery_errors'] = list(discovery_service.errors)
                if int(max_periods) > 0 and attempted_periods >= int(max_periods):
                    break
            except Exception as exc:  # retain status and continue bounded retries
                retry_delay = retry_backoff
                retry_backoff = min(
                    retry_backoff_max, max(0.1, retry_backoff * 2.0))
                previous_status: dict[str, Any] = {}
                try:
                    loaded_status = json.loads(status_path.read_text())
                    if isinstance(loaded_status, dict):
                        previous_status = loaded_status
                except (FileNotFoundError, json.JSONDecodeError, OSError):
                    pass
                legacy_missing = previous_status.pop('missing_tokens', None)
                if isinstance(legacy_missing, list):
                    legacy_missing = sorted({
                        str(token) for token in legacy_missing if token})
                    previous_status['missing_token_count'] = len(legacy_missing)
                    previous_status['missing_tokens_sample'] = legacy_missing[:20]
                else:
                    count = previous_status.get('missing_token_count')
                    sample = previous_status.get('missing_tokens_sample')
                    valid_count = (
                        isinstance(count, int) and not isinstance(count, bool)
                        and count >= 0)
                    valid_sample = isinstance(sample, list)
                    if valid_count and valid_sample:
                        previous_status['missing_tokens_sample'] = [
                            str(token) for token in sample if token][:20]
                    else:
                        normal_tokens = sorted({
                            str(token) for token in tokens if token})
                        previous_status['missing_token_count'] = len(normal_tokens)
                        previous_status['missing_tokens_sample'] = normal_tokens[:20]
                now = time.time()
                max_universe_age = MAX_UNIVERSE_AGE_SECONDS
                try:
                    universe_age = round(
                        now - float(universe_metadata.get('mtime_epoch')), 3)
                except (TypeError, ValueError, OverflowError):
                    universe_age = None
                universe_fresh = bool(
                    universe_metadata.get('exists') is True
                    and universe_age is not None
                    and -300.0 <= universe_age <= max_universe_age)
                fee_schedule_tokens = sum(
                    token in fee_schedules for token in tokens)
                missing_fee_schedule_tokens = sum(
                    token not in fee_schedules for token in tokens)
                previous_status.update({
                    'schema': 'clob_l2_collector_status_v1',
                    'pid': os.getpid(), 'started_at_utc': started,
                    'updated_at_epoch': now, 'updated_at_utc': _utc(now),
                    'status': 'error', 'registered_tokens': len(tokens),
                    'current_universe_token_count': len(tokens),
                    'ready_tokens': 0, 'shards': len(build_shards(
                        tokens, max_assets_per_shard=max_assets_per_shard)),
                    'event_types': {},
                    'events_written': previous_status.get('events_written', 0),
                    'files': previous_status.get('files', []),
                    'process_events_written': sink.events,
                    'process_files': sorted(sink.files),
                    'universe': universe_metadata,
                    'universe_age_seconds': universe_age,
                    'universe_max_age_seconds': max_universe_age,
                    'universe_fresh': universe_fresh,
                    'fee_schedule_tokens': fee_schedule_tokens,
                    'missing_fee_schedule_tokens': missing_fee_schedule_tokens,
                    'fee_schedule_status': (
                        'complete'
                        if missing_fee_schedule_tokens == 0 else 'incomplete'),
                    'errors': [f'{type(exc).__name__}: {exc}'],
                })
                _atomic_json(status_path, previous_status)
                if int(max_periods) > 0:
                    break
                await asyncio.sleep(retry_delay)
            else:
                retry_backoff = 2.0
                await asyncio.sleep(1)
    finally:
        sink.close()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output-dir', default=str(DEFAULT_OUTPUT))
    ap.add_argument('--status-path', default=str(DEFAULT_STATUS))
    ap.add_argument('--period-seconds', type=float, default=1800.0,
                    help='refresh universe and reconnect interval')
    ap.add_argument('--max-assets-per-shard', type=int, default=100)
    ap.add_argument('--replicas-per-shard', type=int, default=1)
    ap.add_argument('--replica-reorder-ms', type=float, default=5000.0)
    ap.add_argument('--ready-timeout', type=float, default=90.0)
    ap.add_argument('--universe-path', default=str(TAPE / 'universe.json'))
    ap.add_argument('--catalog-baseline-path')
    ap.add_argument('--membership-supplement-path')
    ap.add_argument('--catalog-interval', type=float, default=10.0)
    ap.add_argument('--activity-interval', type=float, default=2.0)
    ap.add_argument('--proxy', default=os.environ.get('PM_PROXY'),
                    help='optional websockets proxy; PM_PROXY is used when set')
    ap.add_argument('--minutes', type=float, default=0,
                    help='optional debug lifetime; 0 means until stopped')
    ap.add_argument('--max-periods', type=int, default=0,
                    help='stop after this many period attempts; 0 is unlimited')
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.period_seconds <= 0 or args.ready_timeout <= 0:
        raise SystemExit('period-seconds and ready-timeout must be positive')
    if args.replicas_per_shard <= 0:
        raise SystemExit('replicas-per-shard must be positive')
    if args.replica_reorder_ms < 0:
        raise SystemExit('replica-reorder-ms must be non-negative')
    if args.catalog_interval < 0 or args.activity_interval < 0:
        raise SystemExit('discovery intervals must be non-negative')
    if args.max_periods < 0:
        raise SystemExit('max-periods must be non-negative')
    if args.minutes and args.minutes > 0:
        deadline = time.monotonic() + args.minutes * 60
    else:
        deadline = None
    try:
        with exclusive_worker_lock('data/tape/.l2.lock', 'l2-recorder'):
            signal.signal(signal.SIGINT, _stop)
            signal.signal(signal.SIGTERM, _stop)
            if deadline is None:
                return asyncio.run(run_loop(
                    output_dir=Path(args.output_dir),
                    status_path=Path(args.status_path),
                    period_seconds=args.period_seconds,
                    max_assets_per_shard=args.max_assets_per_shard,
                    ready_timeout=args.ready_timeout,
                    proxy=args.proxy,
                    universe_path=Path(args.universe_path),
                    catalog_baseline_path=(
                        Path(args.catalog_baseline_path)
                        if args.catalog_baseline_path else None),
                    membership_supplement_path=(
                        Path(args.membership_supplement_path)
                        if args.membership_supplement_path else None),
                    catalog_interval=args.catalog_interval,
                    activity_interval=args.activity_interval,
                    replicas_per_shard=args.replicas_per_shard,
                    replica_reorder_ms=args.replica_reorder_ms,
                    max_periods=args.max_periods,
                ))
            async def bounded():
                task = asyncio.create_task(run_loop(
                    output_dir=Path(args.output_dir),
                    status_path=Path(args.status_path),
                    period_seconds=args.period_seconds,
                    max_assets_per_shard=args.max_assets_per_shard,
                    ready_timeout=args.ready_timeout,
                    proxy=args.proxy,
                    universe_path=Path(args.universe_path),
                    catalog_baseline_path=(
                        Path(args.catalog_baseline_path)
                        if args.catalog_baseline_path else None),
                    membership_supplement_path=(
                        Path(args.membership_supplement_path)
                        if args.membership_supplement_path else None),
                    catalog_interval=args.catalog_interval,
                    activity_interval=args.activity_interval,
                    replicas_per_shard=args.replicas_per_shard,
                    replica_reorder_ms=args.replica_reorder_ms,
                    max_periods=args.max_periods,
                ))
                timeout = max(0.1, deadline - time.monotonic())
                try:
                    return await asyncio.wait_for(task, timeout=timeout)
                except asyncio.TimeoutError:
                    global STOP
                    STOP = True
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    return 0
            return asyncio.run(bounded())
    except WorkerLocked as exc:
        print(f'refused: {exc}', flush=True)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
