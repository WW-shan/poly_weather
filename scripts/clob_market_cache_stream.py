#!/usr/bin/env python3
"""Sharded public CLOB market-channel feed feeding a local level-2 book cache."""
from __future__ import annotations

import asyncio
import json
import math
import time
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable, Iterable

import websockets

from clob_book_cache import BookCache
from clob_lane_event_merger import (
    BarrierStalledError, LaneEventMerger, LaneMergeError,
    LateLaneEventError,
)

DEFAULT_WS_URL = 'wss://ws-subscriptions-clob.polymarket.com/ws/market'
BOOKS_URL = 'https://clob.polymarket.com/books'
MAX_ASSETS_PER_SHARD = 2_000


def _norm_decimal(value: Any) -> str | None:
    if value is None or value == '':
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError('invalid decimal value') from exc
    if not number.is_finite():
        raise ValueError('invalid decimal value')
    return format(number.normalize(), 'f') if number != 0 else '0'


def _best(levels: Any, *, descending: bool) -> tuple[str | None, str | None]:
    if not isinstance(levels, list) or not levels:
        return None, None
    parsed: list[tuple[Decimal, str]] = []
    for level in levels:
        if not isinstance(level, dict):
            raise ValueError('book level must be an object')
        raw_price = level.get('price')
        price = Decimal(str(raw_price))
        size = Decimal(str(level.get('size')))
        if not price.is_finite() or not size.is_finite() or size < 0:
            raise ValueError('invalid book level')
        parsed.append((price, _norm_decimal(size) or '0'))
    price, size = sorted(parsed, key=lambda item: item[0], reverse=descending)[0]
    return _norm_decimal(price), size


def _rest_top(book: dict[str, Any]) -> dict[str, str | None]:
    bid, bid_size = _best(book.get('bids'), descending=True)
    ask, ask_size = _best(book.get('asks'), descending=False)
    return {
        'best_bid': bid,
        'best_bid_size': bid_size,
        'best_ask': ask,
        'best_ask_size': ask_size,
    }


def build_balanced_shards(
        tokens: Iterable[str], *, max_assets_per_shard: int = 200) -> list[list[str]]:
    """Split a token set into bounded deterministic shards.

    The public endpoint has no documented hard cap, but a single socket carrying
    hundreds of busy outcome IDs is an avoidable slow-consumer risk.  Keeping
    each connection small also limits the causal blast radius of a disconnect.
    """
    if int(max_assets_per_shard) <= 0:
        raise ValueError('max_assets_per_shard must be positive')
    unique = sorted({str(token) for token in tokens if token})
    size = int(max_assets_per_shard)
    return [unique[i:i + size] for i in range(0, len(unique), size)]


class ClobMarketCacheStream:
    """One bounded WebSocket reader per deterministic asset shard."""

    build_balanced_shards = staticmethod(build_balanced_shards)

    def __init__(
        self,
        cache: BookCache,
        shards: Iterable[Iterable[str]],
        *,
        ws_url: str = DEFAULT_WS_URL,
        proxy: str | None = None,
        connect_fn: Callable[..., Any] | None = None,
        clock_fn: Callable[[], float] = time.time,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        ready_timeout: float = 90.0,
        connect_timeout: float = 35.0,
        max_concurrent_connects: int = 2,
        ready_poll: float = 0.25,
        start_stagger: float = 1.0,
        reconnect_backoff: float = 1.0,
        max_reconnect_backoff: float = 30.0,
        max_assets_per_shard: int = MAX_ASSETS_PER_SHARD,
        http_timeout: float = 20.0,
        ping_interval: float | None = None,
        ping_timeout: float | None = None,
        heartbeat_interval: float = 10.0,
        heartbeat_timeout: float = 180.0,
        socket_close_timeout: float = 0.75,
        event_sink: Callable[[dict[str, Any]], None] | None = None,
        status_sink: Callable[[dict[str, Any]], None] | None = None,
        session_id: str | None = None,
        fee_schedules: dict[str, dict[str, Any]] | None = None,
        replicas_per_shard: int = 1,
        replica_reorder_ms: float = 5000.0,
        replica_seen_ttl_ms: float = 300_000.0,
        replica_max_pending_per_shard: int = 100_000,
        replica_barrier_stall_ms: float = 30_000.0,
    ) -> None:
        if not isinstance(cache, BookCache):
            raise TypeError('cache must be BookCache')
        if int(max_assets_per_shard) <= 0:
            raise ValueError('max_assets_per_shard must be positive')
        normalized: list[list[str]] = []
        all_tokens: set[str] = set()
        for raw_shard in shards:
            shard = [str(token) for token in raw_shard]
            if not shard:
                raise ValueError('shards must not be empty')
            if len(shard) > int(max_assets_per_shard):
                raise ValueError(f'shard exceeds {int(max_assets_per_shard)} assets')
            duplicates = all_tokens.intersection(shard)
            if duplicates:
                raise ValueError(f'duplicate token across shards: {sorted(duplicates)[0]}')
            if len(set(shard)) != len(shard):
                raise ValueError('duplicate token inside a shard')
            all_tokens.update(shard)
            normalized.append(shard)
        if not normalized:
            raise ValueError('at least one shard is required')
        if ready_timeout <= 0 or ready_poll <= 0 or start_stagger < 0:
            raise ValueError('invalid readiness/stagger values')
        if reconnect_backoff < 0 or max_reconnect_backoff < reconnect_backoff:
            raise ValueError('invalid reconnect backoff values')
        if ping_interval is not None and ping_interval <= 0:
            raise ValueError('ping_interval must be positive or None')
        if ping_timeout is not None and ping_timeout <= 0:
            raise ValueError('ping_timeout must be positive or None')
        if heartbeat_interval <= 0 or heartbeat_timeout <= 0:
            raise ValueError('heartbeat interval and timeout must be positive')
        if (not isinstance(replicas_per_shard, int)
                or isinstance(replicas_per_shard, bool)
                or replicas_per_shard <= 0):
            raise ValueError('replicas_per_shard must be a positive integer')
        if not math.isfinite(float(replica_reorder_ms)) or replica_reorder_ms < 0:
            raise ValueError('replica_reorder_ms must be finite and non-negative')
        if (not math.isfinite(float(replica_barrier_stall_ms))
                or replica_barrier_stall_ms < 0):
            raise ValueError(
                'replica_barrier_stall_ms must be finite and non-negative')
        if not math.isfinite(float(replica_seen_ttl_ms)) or replica_seen_ttl_ms < 0:
            raise ValueError('replica_seen_ttl_ms must be finite and non-negative')
        if int(replica_max_pending_per_shard) <= 0:
            raise ValueError('replica_max_pending_per_shard must be positive')
        self.cache = cache
        self.shards = normalized
        self.max_assets_per_shard = int(max_assets_per_shard)
        self.ws_url = ws_url
        self.proxy = proxy
        self.connect_fn = connect_fn or websockets.connect
        self.clock_fn = clock_fn
        self.sleep_fn = sleep_fn
        self.ready_timeout = float(ready_timeout)
        self.connect_timeout = float(connect_timeout)
        if not math.isfinite(self.connect_timeout) or self.connect_timeout <= 0:
            raise ValueError('connect_timeout must be finite and positive')
        if (not isinstance(max_concurrent_connects, int)
                or isinstance(max_concurrent_connects, bool)
                or max_concurrent_connects <= 0):
            raise ValueError('max_concurrent_connects must be a positive integer')
        self.max_concurrent_connects = int(max_concurrent_connects)
        self._connect_semaphore: asyncio.Semaphore | None = None
        self.ready_poll = float(ready_poll)
        self.start_stagger = float(start_stagger)
        self.reconnect_backoff = float(reconnect_backoff)
        self.max_reconnect_backoff = float(max_reconnect_backoff)
        self.http_timeout = float(http_timeout)
        self.ping_interval = ping_interval
        self.ping_timeout = ping_timeout
        # Polymarket's market channel also requires an application-level heartbeat:
        # send the text frame ``PING`` every 10 seconds and accept ``PONG``.
        # The websocket protocol-level ping remains separately configurable.
        self.heartbeat_interval = float(heartbeat_interval)
        self.heartbeat_timeout = float(heartbeat_timeout)
        self.socket_close_timeout = float(socket_close_timeout)
        if not math.isfinite(self.socket_close_timeout) or self.socket_close_timeout <= 0:
            raise ValueError('socket_close_timeout must be positive')
        self.event_sink = event_sink
        self.status_sink = status_sink
        self.session_id = str(session_id or '').strip() or None
        self.fee_schedules = {
            str(token): dict(schedule)
            for token, schedule in (fee_schedules or {}).items()
        }
        self.replicas_per_shard = int(replicas_per_shard)
        self.replica_reorder_ms = float(replica_reorder_ms)
        # Preserve the historical immediate path for one-lane callers.  The
        # reorder window exists only to merge independently timed replicas.
        self.replica_reorder_seconds = (
            self.replica_reorder_ms / 1000.0
            if self.replicas_per_shard > 1 else 0.0)
        self.replica_seen_ttl_seconds = float(replica_seen_ttl_ms) / 1000.0
        self.replica_max_pending_per_shard = int(
            replica_max_pending_per_shard)
        self.replica_barrier_stall_seconds = (
            float(replica_barrier_stall_ms) / 1000.0)

        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task[Any]] = []
        self._flush_task: asyncio.Task[Any] | None = None
        self._sockets: dict[tuple[int, int], Any] = {}
        self._lane_started: dict[tuple[int, int], asyncio.Event] = {}
        self._lane_health: dict[tuple[int, int], dict[str, Any]] = {}
        self._lane_seen_books: dict[tuple[int, int], set[str]] = {}
        self._last_emit_received: dict[int, float] = {}
        for shard in range(len(normalized)):
            for lane in range(self.replicas_per_shard):
                self._lane_started[(shard, lane)] = asyncio.Event()
                self._lane_seen_books[(shard, lane)] = set()
                self._lane_health[(shard, lane)] = {
                    'index': lane,
                    'shard': shard,
                    'lane': lane,
                    'assets': len(normalized[shard]),
                    'connected': False,
                    'ever_connected': False,
                    'ready': False,
                    'ready_generation': None,
                    'generation': 0,
                    'connections': 0,
                    'messages': 0,
                    'last_received_ts': None,
                    'last_data_ts': None,
                    'last_pong_ts': None,
                    'last_ping_sent_ts': None,
                    'heartbeats_sent': 0,
                    'pongs_received': 0,
                    'errors': 0,
                    'startup_errors': 0,
                    'reconnect_attempts': 0,
                }
        self._merger = LaneEventMerger(
            clock=self.clock_fn,
            reorder_seconds=self.replica_reorder_seconds,
            seen_ttl_seconds=self.replica_seen_ttl_seconds,
            max_pending=self.replica_max_pending_per_shard,
            enforce_server_order=self.replicas_per_shard > 1,
            barrier_stall_seconds=self.replica_barrier_stall_seconds,
        )
        self._running = False
        self._terminal_redundancy_ready: bool | None = None
        self._messages = 0
        self._bytes = 0
        self._event_types: Counter[str] = Counter()
        self._parse_errors = 0
        self._cache_rejections = 0
        self._cache_rejection_reasons: Counter[str] = Counter()
        self._stale_cache_skips = 0
        self._stale_lane_recoveries = 0
        self._barrier_stall_recoveries = 0
        self._stale_cache_skip_reasons: Counter[str] = Counter()
        self._connections = 0
        self._physical_disconnects = 0
        self._recovered_transport_losses = 0
        self._uncovered_transport_losses = 0
        self._redundancy_degraded_events = 0
        self._lane_reconnects = 0
        self._reconnects = 0
        self._gaps = 0
        self._logical_gap_generations: set[tuple[int, int]] = set()
        self._continuity_events: list[dict[str, Any]] = []
        self._initialized_shards: set[int] = set()
        self._initialized_at: dict[int, float] = {}
        # A shard becomes locally ready when both lanes have sent one book for
        # every token.  Live server-time emission must still wait until every
        # startup shard reaches that state; otherwise an early shard watermark
        # can advance while another lane is still draining its bootstrap burst.
        self._startup_barrier_at: float | None = None
        self._fatal_error: dict[str, str] | None = None
        self._replica_bootstrap_superseded = 0
        self._heartbeats_sent = 0
        self._pongs_received = 0
        self._persistence_errors = 0
        self._errors: list[dict[str, Any]] = []
        self._last_received_ts: float | None = None
        self._last_generation: dict[int, int] = {}
        self._shard_health: list[dict[str, Any]] = [
            {
                'index': index,
                'assets': len(tokens),
                'replicas': self.replicas_per_shard,
                'generation': 0,
                'gaps': 0,
                'startup_errors': 0,
                'errors': 0,
            }
            for index, tokens in enumerate(normalized)
        ]

    @staticmethod
    def _error_message(error: BaseException | str) -> str:
        message = str(error).strip()
        if isinstance(error, websockets.ConnectionClosed):
            rcvd = getattr(error, 'rcvd', None)
            sent = getattr(error, 'sent', None)
            code = getattr(rcvd, 'code', None)
            if code is None:
                code = getattr(sent, 'code', None)
            reason = getattr(rcvd, 'reason', None)
            if reason is None:
                reason = getattr(sent, 'reason', None)
            metadata = f'code={code}'
            if reason:
                metadata += f' reason={reason}'
            message = f'{message} ({metadata})' if message else metadata
        if not message:
            if isinstance(error, BaseException):
                message = f'{type(error).__name__} (no message)'
            else:
                message = 'unknown error (empty message)'
        return message

    def _record_error(
            self,
            shard: int,
            kind: str,
            error: BaseException | str,
            *,
            lane_id: int | None = None,
    ) -> None:
        shard = int(shard)
        message = self._error_message(error)
        self._shard_health[shard]['errors'] += 1
        startup_error = kind == 'startup' and message == 'initial books incomplete'
        if startup_error:
            self._shard_health[shard]['startup_errors'] = int(
                self._shard_health[shard].get('startup_errors', 0)) + 1
        if lane_id is not None:
            lane = self._lane_health.get((shard, int(lane_id)))
            if lane is not None:
                lane['errors'] = int(lane.get('errors', 0)) + 1
                if startup_error:
                    lane['startup_errors'] = int(
                        lane.get('startup_errors', 0)) + 1
        if len(self._errors) < 100:
            row = {
                'ts': self.clock_fn(), 'shard': shard, 'kind': kind,
                'error': message[:500],
            }
            if lane_id is not None:
                row['lane'] = int(lane_id)
            self._errors.append(row)

    def _record_continuity_event(self, row: dict[str, Any]) -> None:
        event = dict(row)
        event.setdefault('ts', self.clock_fn())
        self._continuity_events.append(event)
        if len(self._continuity_events) > 2_000:
            del self._continuity_events[:-2_000]

    def _ready_lane_ids(
            self, shard: int, *, exclude: int | None = None) -> list[int]:
        return sorted(
            lane for lane in range(self.replicas_per_shard)
            if lane != exclude
            and self._lane_health[(int(shard), lane)].get('connected') is True
            and self._lane_health[(int(shard), lane)].get('ready') is True)

    def _ready_lane_count(self, shard: int) -> int:
        return len(self._ready_lane_ids(int(shard)))

    def _redundancy_ready(self) -> bool:
        return all(
            self._ready_lane_count(shard) >= self.replicas_per_shard
            for shard in range(len(self.shards)))

    def _clear_resolved_startup_errors(self) -> None:
        """Drop startup readiness errors after full lane redundancy recovers."""
        expected = {token for shard in self.shards for token in shard}
        historical_ready = (
            self.replicas_per_shard == 1
            and bool(expected)
            and expected.issubset(set(self.cache.ready_tokens())))
        if not historical_ready and not self._redundancy_ready():
            return
        self._errors[:] = [
            row for row in self._errors
            if not (row.get('kind') == 'startup'
                    and row.get('error') == 'initial books incomplete')
        ]
        for shard in range(len(self.shards)):
            row = self._shard_health[shard]
            startup_errors = int(row.get('startup_errors', 0))
            if startup_errors:
                row['errors'] = max(0, int(row.get('errors', 0)) - startup_errors)
                row['startup_errors'] = 0
            for lane in range(self.replicas_per_shard):
                lane_row = self._lane_health[(shard, lane)]
                startup_errors = int(lane_row.get('startup_errors', 0))
                if startup_errors:
                    lane_row['errors'] = max(
                        0, int(lane_row.get('errors', 0)) - startup_errors)
                    lane_row['startup_errors'] = 0

    def _shard_projection(self, shard: int) -> dict[str, Any]:
        lanes = [
            dict(self._lane_health[(int(shard), lane)])
            for lane in range(self.replicas_per_shard)
        ]

        def maximum(key: str) -> float | None:
            values = [
                float(row[key]) for row in lanes
                if row.get(key) is not None]
            return max(values) if values else None

        ready_lanes = sum(
            1 for row in lanes
            if row.get('connected') is True and row.get('ready') is True)
        base = self._shard_health[int(shard)]
        return {
            'index': int(shard),
            'assets': int(base['assets']),
            'replicas': self.replicas_per_shard,
            'connected': any(row.get('connected') is True for row in lanes),
            'ever_connected': any(
                row.get('ever_connected') is True for row in lanes),
            'ready': ready_lanes > 0,
            'ready_lanes': ready_lanes,
            'generation': int(self.cache.shard_generation(int(shard))),
            'messages': sum(int(row.get('messages', 0)) for row in lanes),
            'last_received_ts': maximum('last_received_ts'),
            'last_data_ts': maximum('last_data_ts'),
            'last_pong_ts': maximum('last_pong_ts'),
            'last_ping_sent_ts': maximum('last_ping_sent_ts'),
            'gaps': int(base.get('gaps', 0)),
            'startup_errors': int(base.get('startup_errors', 0)),
            'heartbeats_sent': sum(
                int(row.get('heartbeats_sent', 0)) for row in lanes),
            'pongs_received': sum(
                int(row.get('pongs_received', 0)) for row in lanes),
            'errors': int(base.get('errors', 0)),
            'lanes': lanes,
        }

    def health(self) -> dict[str, Any]:
        self._clear_resolved_startup_errors()
        ready = len(self.cache.ready_tokens())
        return {
            'status': (
                'failed' if self._fatal_error is not None
                else 'running' if self._running else 'stopped'),
            'fatal_error': (
                dict(self._fatal_error)
                if self._fatal_error is not None else None),
            'running': self._running,
            'shards': [
                self._shard_projection(shard)
                for shard in range(len(self.shards))],
            'messages': self._messages,
            'bytes': self._bytes,
            'event_types': dict(sorted(self._event_types.items())),
            'parse_errors': self._parse_errors,
            'cache_rejections': self._cache_rejections,
            'cache_rejection_reasons': dict(sorted(
                self._cache_rejection_reasons.items())),
            'stale_cache_skips': self._stale_cache_skips,
            'stale_cache_skip_reasons': dict(sorted(
                self._stale_cache_skip_reasons.items())),
            'stale_lane_recoveries': self._stale_lane_recoveries,
            'barrier_stall_recoveries': self._barrier_stall_recoveries,
            'connections': self._connections,
            'physical_connections': self._connections,
            'physical_disconnects': self._physical_disconnects,
            'recovered_transport_losses': self._recovered_transport_losses,
            'uncovered_transport_losses': self._uncovered_transport_losses,
            'redundancy_degraded_events': self._redundancy_degraded_events,
            'replicas_per_shard': self.replicas_per_shard,
            'redundancy_ready': (
                self._redundancy_ready()
                if self._running or self._terminal_redundancy_ready is None
                else self._terminal_redundancy_ready),
            'lane_reconnects': self._lane_reconnects,
            'replica_duplicates': self._merger.duplicates,
            'replica_bootstrap_superseded': (
                self._replica_bootstrap_superseded),
            'replica_reorder_pending': self._merger.pending_total(),
            'merge_order_scope': 'per_token_server_time',
            'continuity_events': [dict(row) for row in self._continuity_events],
            'reconnects': self._reconnects,
            'gaps': self._gaps,
            'heartbeats_sent': self._heartbeats_sent,
            'pongs_received': self._pongs_received,
            'persistence_errors': self._persistence_errors,
            'last_received_ts': self._last_received_ts,
            'ready_tokens': ready,
            'registered_tokens': self.cache.stats()['registered_tokens'],
            'cache': self.cache.stats(),
            'errors': [dict(row) for row in self._errors],
        }

    def missing_tokens(self) -> list[str]:
        """Return tokens whose current logical shard lacks a ready book."""
        ready = set(self.cache.ready_tokens())
        return sorted({
            token for shard in self.shards for token in shard
            if token not in ready
        })

    def repair_required_tokens(self) -> list[str]:
        """Return books invalidated by an integrity failure, not by a gap."""
        return self.cache.repair_required_tokens()

    def _emit_status(self, row: dict[str, Any]) -> None:
        if self.status_sink is None:
            return
        try:
            payload = dict(row)
            payload['session_id'] = self.session_id
            self.status_sink(payload)
        except Exception as exc:  # persistence is part of the stream contract
            self._persistence_errors += 1
            self._record_error(
                int(row.get('shard', 0)), 'status_sink', exc,
                lane_id=row.get('lane'))
            self._stop_event.set()

    def _initial_frame(self, shard: int) -> dict[str, Any]:
        return {
            'type': 'market',
            'assets_ids': list(self.shards[shard]),
            'initial_dump': True,
            'level': 2,
            'custom_feature_enabled': False,
        }

    def _record_lane_message(
            self, shard: int, lane_id: int, raw: Any) -> None:
        received = float(self.clock_fn())
        self._messages += 1
        self._last_received_ts = received
        lane = self._lane_health[(int(shard), int(lane_id))]
        lane['messages'] = int(lane.get('messages', 0)) + 1
        lane['last_received_ts'] = received
        lane['last_data_ts'] = received
        if isinstance(raw, bytes):
            self._bytes += len(raw)
        elif isinstance(raw, str):
            self._bytes += len(raw)

    def _mark_lane_book(
            self, shard: int, lane_id: int, item: dict[str, Any]) -> None:
        token = str(item.get('asset_id') or '')
        if token not in self.shards[int(shard)]:
            return
        key = (int(shard), int(lane_id))
        self._lane_seen_books[key].add(token)
        lane = self._lane_health[key]
        if set(self.shards[int(shard)]).issubset(self._lane_seen_books[key]):
            lane['ready'] = True
            lane['ready_generation'] = int(lane.get('generation') or 0)
            self._merger.set_active_lanes(
                int(shard), self._ready_lane_ids(int(shard)))
            if self._ready_lane_count(int(shard)) >= self.replicas_per_shard:
                self._initialized_shards.add(int(shard))
                self._initialized_at.setdefault(
                    int(shard), float(self.clock_fn()))
                self._maybe_set_startup_barrier()

    def _replacement_bootstrap_is_superseded(
            self, shard: int, lane_id: int, item: dict[str, Any]) -> bool:
        """Return whether a replacement lane's bootstrap book is already old.

        The arrival-time check cannot be the only guard: with replica reorder,
        a bootstrap book can sit in the merge queue while the surviving lane's
        newer deltas advance the cache. Re-check immediately before the item is
        persisted and applied so safe duplicate bootstrap evidence is skipped
        instead of poisoning the strict stale-mutation counters.
        """
        key = (int(shard), int(lane_id))
        lane = self._lane_health.get(key) or {}
        if int(lane.get('connections') or 0) <= 1:
            return False
        token = str(item.get('asset_id') or '')
        if not token:
            return False
        current = self.cache.snapshot(token)
        if not isinstance(current, dict) or current.get('ready') is not True:
            return False
        try:
            incoming_ts = int(float(item.get('timestamp')))
        except (TypeError, ValueError, OverflowError):
            return False
        current_ts = int(current.get('last_applied_server_ts_ms') or 0)
        return current_ts > 0 and incoming_ts < current_ts

    def _maybe_set_startup_barrier(self) -> None:
        """Freeze one common live-watermark epoch for redundant startup."""
        if self.replicas_per_shard <= 1:
            if self._startup_barrier_at is None:
                self._startup_barrier_at = 0.0
            return
        if self._startup_barrier_at is not None:
            return
        if len(self._initialized_shards) != len(self.shards):
            return
        if any(
                self._ready_lane_count(shard) < self.replicas_per_shard
                for shard in range(len(self.shards))):
            return
        self._startup_barrier_at = max(
            float(self.clock_fn()),
            max(self._initialized_at.values(), default=0.0),
        )

    def _apply_item(
            self,
            item: dict[str, Any],
            *,
            shard: int,
            lane_id: int,
            generation: int,
            received_ts: float,
            source_received_ts: float,
    ) -> None:
        event_type = str(item.get('event_type') or '').strip()
        if (event_type == 'book'
                and self._replacement_bootstrap_is_superseded(
                    shard, lane_id, item)):
            self._replica_bootstrap_superseded += 1
            return
        self._event_types[event_type] += 1
        if self.event_sink is not None:
            try:
                self.event_sink({
                    'schema': 'poly_weather.clob_market_event_v1',
                    'received_ts': received_ts,
                    'source_received_ts': source_received_ts,
                    'shard': int(shard),
                    'lane': int(lane_id),
                    'generation': int(generation),
                    'session_id': self.session_id,
                    'event': item,
                })
            except Exception as exc:
                self._persistence_errors += 1
                self._record_error(
                    shard, 'event_sink', exc, lane_id=lane_id)
                self._stop_event.set()
                raise RuntimeError('market event persistence failed') from exc
        try:
            if event_type == 'book':
                result = self.cache.apply_book_with_reason(
                    item, shard=shard, generation=generation,
                    received_ts=received_ts)
                if result.skipped_stale:
                    self._stale_cache_skips += 1
                    self._stale_cache_skip_reasons[
                        str(result.reason or 'stale')] += 1
                elif not result.applied:
                    self._cache_rejections += 1
                    self._cache_rejection_reasons[
                        str(result.reason or 'unknown')] += 1
            elif event_type == 'price_change':
                self.cache.apply_price_change(
                    item, shard=shard, generation=generation,
                    received_ts=received_ts)
            elif event_type == 'tick_size_change':
                self.cache.apply_tick_size_change(
                    item, shard=shard, generation=generation,
                    received_ts=received_ts)
            elif event_type in {'error', 'ERROR'}:
                self._record_error(
                    shard, 'server', item, lane_id=lane_id)
        except (KeyError, TypeError, ValueError) as exc:
            self._cache_rejections += 1
            self._cache_rejection_reasons[
                f'{event_type}:{type(exc).__name__}'] += 1
            self._record_error(shard, 'cache', exc, lane_id=lane_id)

    def _flush_shard(self, shard: int, *, force: bool = False) -> int:
        # Do not emit the first lane's bootstrap before the second lane has
        # completed its initial dump.  Otherwise an independently timed older
        # standby dump is mistaken for a late causal event.
        if (not force and self.replicas_per_shard > 1
                and int(shard) not in self._initialized_shards):
            return 0
        if not force and self.replicas_per_shard > 1:
            if self._startup_barrier_at is None:
                return 0
            ready_at = max(
                self._startup_barrier_at,
                float(self._initialized_at.get(int(shard), 0.0)),
            )
            if (self.replica_reorder_seconds > 0
                    and float(self.clock_fn()) < (
                        ready_at + self.replica_reorder_seconds)):
                return 0
        rows = self._merger.drain(int(shard), force=force)
        emitted = 0
        for row in rows:
            now = float(self.clock_fn())
            prior = self._last_emit_received.get(int(shard))
            received = now if prior is None else max(now, float(prior) + 1e-6)
            self._last_emit_received[int(shard)] = received
            lanes = list(row.get('lanes') or [])
            lane_id = int(lanes[0]) if lanes else 0
            self._apply_item(
                row['item'], shard=int(shard), lane_id=lane_id,
                generation=self.cache.shard_generation(int(shard)),
                received_ts=received,
                source_received_ts=float(row['first_received_ts']))
            emitted += 1
        return emitted

    def _flush_all(self, *, force: bool = False) -> None:
        for shard in range(len(self.shards)):
            self._flush_shard(shard, force=force)

    def _fatal_merge_failure(self, exc: BaseException) -> None:
        if self._stop_event.is_set():
            return
        self._fatal_error = {
            'kind': 'merge',
            'error': self._error_message(exc),
        }
        self._record_error(0, 'merge', exc)
        self._stop_event.set()

    async def _recover_stale_lane(self, exc: LateLaneEventError) -> bool:
        """Recycle one lagging lane and repair only the affected token books.

        A unique frame older than a token's emitted watermark cannot be applied
        without rewinding authoritative state.  The surviving redundant lane
        remains the live source; the affected tokens are invalidated and the
        existing public REST repair loop is required to install fresh full
        books.  The lagging socket is closed so its stale backlog cannot keep
        re-poisoning the merge.
        """
        if (exc.shard is None or exc.lane_id is None
                or not exc.tokens):
            self._fatal_merge_failure(exc)
            return False
        shard = int(exc.shard)
        lane_id = int(exc.lane_id)
        survivors = self._ready_lane_ids(shard, exclude=lane_id)
        if not survivors:
            self._fatal_merge_failure(exc)
            return False

        discarded = self._merger.discard_lane(shard, lane_id)
        invalidated = []
        for token in exc.tokens:
            if self.cache.invalidate_token(
                    token, reason='stale_lane_backlog'):
                invalidated.append(token)

        lane = self._lane_health[(shard, lane_id)]
        lane['pending_failure'] = {
            'kind': 'stale_lane_backlog',
            'error': self._error_message(exc),
        }
        ws = self._sockets.get((shard, lane_id))
        if ws is not None:
            try:
                await asyncio.wait_for(
                    ws.close(), timeout=self.socket_close_timeout)
            except (Exception, asyncio.TimeoutError):
                pass

        self._stale_lane_recoveries += 1
        self._record_continuity_event({
            'event': 'stale_lane_backlog_recovered',
            'shard': shard,
            'lane': lane_id,
            'generation': int(lane.get('generation') or 0),
            'kind': 'stale_backlog',
            'error': self._error_message(exc),
            'covered': True,
            'ready_lanes_before': 1 + len(survivors),
            'ready_lanes_after': len(survivors),
            'survivors': survivors,
            'discarded_pending_frames': discarded,
            'invalidated_tokens': invalidated,
            'server_ts': exc.server_ts,
            'watermark': exc.watermark,
            'event_type': exc.event_type,
        })
        self._emit_status({
            'event': 'stale_lane_backlog_recovered',
            'shard': shard,
            'lane': lane_id,
            'generation': int(lane.get('generation') or 0),
            'received_ts': self.clock_fn(),
            'covered': True,
            'ready_lanes_after': len(survivors),
            'discarded_pending_frames': discarded,
            'invalidated_token_count': len(invalidated),
        })
        return True

    async def _recover_barrier_stalled_lane(
            self, exc: BarrierStalledError) -> bool:
        """Recycle an active lane whose server watermark stopped advancing.

        The survivor's pending fast-lane frames remain queued.  Removing the
        stalled peer from the active set releases the bounded barrier without
        rewinding any applied book or synthesizing depth.
        """
        shard = int(exc.shard)
        lane_id = int(exc.lane_id)
        survivors = self._ready_lane_ids(shard, exclude=lane_id)
        if not survivors:
            self._fatal_merge_failure(exc)
            return False

        discarded = self._merger.discard_lane(shard, lane_id)
        self._merger.set_active_lanes(shard, survivors)
        lane = self._lane_health[(shard, lane_id)]
        lane['pending_failure'] = {
            'kind': 'barrier_stall',
            'error': self._error_message(exc),
        }
        ws = self._sockets.get((shard, lane_id))
        if ws is not None:
            try:
                await asyncio.wait_for(
                    ws.close(), timeout=self.socket_close_timeout)
            except (Exception, asyncio.TimeoutError):
                pass

        self._barrier_stall_recoveries += 1
        self._record_continuity_event({
            'event': 'barrier_stalled_lane_recovered',
            'shard': shard,
            'lane': lane_id,
            'generation': int(lane.get('generation') or 0),
            'kind': 'barrier_stall',
            'error': self._error_message(exc),
            'covered': True,
            'ready_lanes_before': 1 + len(survivors),
            'ready_lanes_after': len(survivors),
            'survivors': survivors,
            'discarded_pending_frames': discarded,
            'server_ts': exc.server_ts,
            'blocked_server_ts': exc.blocked_server_ts,
        })
        self._emit_status({
            'event': 'barrier_stalled_lane_recovered',
            'shard': shard,
            'lane': lane_id,
            'generation': int(lane.get('generation') or 0),
            'received_ts': self.clock_fn(),
            'covered': True,
            'ready_lanes_after': len(survivors),
            'discarded_pending_frames': discarded,
        })
        return True

    async def _flush_loop(self) -> None:
        interval = min(0.25, max(0.01, self.replica_reorder_seconds / 10.0))
        while not self._stop_event.is_set():
            await self.sleep_fn(interval)
            if self._stop_event.is_set():
                return
            try:
                self._flush_all()
            except LateLaneEventError as exc:
                if not await self._recover_stale_lane(exc):
                    return
            except BarrierStalledError as exc:
                if not await self._recover_barrier_stalled_lane(exc):
                    return
            except Exception as exc:
                self._fatal_merge_failure(exc)
                return

    async def _process_raw(
            self, raw: Any, shard: int, lane_id: int, generation: int) -> None:
        received = float(self.clock_fn())
        self._record_lane_message(shard, lane_id, raw)
        if isinstance(raw, bytes):
            try:
                raw = raw.decode('utf-8')
            except UnicodeDecodeError as exc:
                self._parse_errors += 1
                self._record_error(
                    shard, 'decode', exc, lane_id=lane_id)
                return
        if isinstance(raw, str):
            control = raw.strip()
            if control.upper() == 'PONG':
                self._pongs_received += 1
                lane = self._lane_health[(int(shard), int(lane_id))]
                lane['pongs_received'] = int(
                    lane.get('pongs_received', 0)) + 1
                lane['last_pong_ts'] = received
                return
            if control.upper() == 'PING':
                return
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            self._parse_errors += 1
            self._record_error(shard, 'json', exc, lane_id=lane_id)
            return
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if not isinstance(item, dict):
                self._parse_errors += 1
                self._record_error(
                    shard, 'shape', 'event is not an object',
                    lane_id=lane_id)
                continue
            if str(item.get('event_type') or '').lower() == 'book':
                self._mark_lane_book(shard, lane_id, item)
                # A replacement lane starts with a fresh full dump.  When the
                # surviving lane has already advanced the canonical book, this
                # older redundant dump is not a new causal event.  Keep the
                # lane's readiness evidence but do not rewind the merge/tape.
                if self._replacement_bootstrap_is_superseded(
                        shard, lane_id, item):
                    self._replica_bootstrap_superseded += 1
                    continue
            try:
                accepted = self._merger.submit(
                    int(shard), item, lane_id=int(lane_id),
                    received_ts=received)
                if accepted and self.replica_reorder_seconds == 0:
                    self._flush_shard(int(shard))
            except (LaneMergeError, OverflowError) as exc:
                self._record_error(
                    shard, 'merge', exc, lane_id=lane_id)
                self._stop_event.set()
                raise

    async def _heartbeat_loop(self, ws: Any, shard: int, lane_id: int) -> None:
        """Keep one physical lane alive without poisoning a covered close."""
        lane = self._lane_health[(int(shard), int(lane_id))]
        last_activity = float(self.clock_fn())
        last_data = lane.get('last_received_ts')
        last_pong = int(lane.get('pongs_received', 0))
        while not self._stop_event.is_set():
            await self.sleep_fn(self.heartbeat_interval)
            if self._stop_event.is_set():
                return
            now = float(self.clock_fn())
            current_data = lane.get('last_received_ts')
            current_pong = int(lane.get('pongs_received', 0))
            if current_pong > last_pong:
                last_pong = current_pong
                last_activity = now
            if current_data is not None and (
                    last_data is None or float(current_data) > float(last_data)):
                last_data = current_data
                last_activity = now
            last_ping = lane.get('last_ping_sent_ts')
            if (last_ping is not None
                    and now - last_activity >= self.heartbeat_timeout):
                lane['pending_failure'] = {
                    'kind': 'heartbeat',
                    'error': 'market stream heartbeat timed out',
                }
                try:
                    await ws.close()
                except Exception:
                    pass
                return
            try:
                await ws.send('PING')
            except Exception as exc:
                lane['pending_failure'] = {
                    'kind': 'heartbeat',
                    'error': self._error_message(exc),
                }
                try:
                    await ws.close()
                except Exception:
                    pass
                return
            self._heartbeats_sent += 1
            lane['heartbeats_sent'] = int(
                lane.get('heartbeats_sent', 0)) + 1
            lane['last_ping_sent_ts'] = now

    async def _lane_loop(self, shard: int, lane_id: int) -> None:
        backoff = self.reconnect_backoff
        key = (int(shard), int(lane_id))
        lane = self._lane_health[key]
        while not self._stop_event.is_set():
            generation = self.cache.shard_generation(int(shard))
            lane['generation'] = generation
            lane['connected'] = False
            lane['ready'] = False
            lane['ready_generation'] = None
            self._lane_seen_books[key].clear()
            connected = False
            acquired = False
            failure: BaseException | str = ConnectionError('unknown transport error')
            failure_kind = 'connection'
            close_code = None
            close_reason = None
            try:
                semaphore = self._connect_semaphore
                if semaphore is None:
                    raise RuntimeError('connection semaphore is not initialized')
                await semaphore.acquire()
                acquired = True
                connect_kwargs: dict[str, Any] = {
                    'open_timeout': 30,
                    'close_timeout': 2,
                    'ping_interval': self.ping_interval,
                    'ping_timeout': self.ping_timeout,
                }
                if self.proxy is not None:
                    connect_kwargs['proxy'] = self.proxy
                async with self.connect_fn(self.ws_url, **connect_kwargs) as ws:
                    semaphore.release()
                    acquired = False
                    connected = True
                    self._sockets[key] = ws
                    self._connections += 1
                    lane['connected'] = True
                    lane['ever_connected'] = True
                    lane['connections'] = int(lane.get('connections', 0)) + 1
                    if int(lane['connections']) > 1:
                        self._lane_reconnects += 1
                    lane['generation'] = generation
                    self._lane_started[key].set()
                    self._emit_status({
                        'event': 'connected', 'shard': int(shard),
                        'lane': int(lane_id), 'generation': generation,
                        'received_ts': self.clock_fn(),
                    })
                    await ws.send(json.dumps(self._initial_frame(int(shard)),
                                             separators=(',', ':')))
                    heartbeat_task = asyncio.create_task(
                        self._heartbeat_loop(ws, int(shard), int(lane_id)))
                    try:
                        async for raw in ws:
                            await self._process_raw(
                                raw, int(shard), int(lane_id), generation)
                    finally:
                        heartbeat_task.cancel()
                        await asyncio.gather(
                            heartbeat_task, return_exceptions=True)
                    if not self._stop_event.is_set():
                        close_code = getattr(ws, 'close_code', None)
                        close_reason = getattr(ws, 'close_reason', None)
                        message = 'market stream closed'
                        if close_code is not None:
                            message += f' code={close_code}'
                        if close_reason:
                            message += f' reason={close_reason}'
                        raise ConnectionError(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failure = exc
                pending = lane.pop('pending_failure', None)
                if isinstance(pending, dict):
                    failure_kind = str(pending.get('kind') or failure_kind)
                    failure = str(pending.get('error') or exc)
            finally:
                if acquired and self._connect_semaphore is not None:
                    self._connect_semaphore.release()
                self._sockets.pop(key, None)
                lane['connected'] = False
                lane['ready'] = False
                self._merger.set_active_lanes(
                    int(shard), self._ready_lane_ids(int(shard)))
                covered = False
                survivors: list[int] = []
                if connected and not self._stop_event.is_set():
                    self._physical_disconnects += 1
                    survivors = self._ready_lane_ids(
                        int(shard), exclude=int(lane_id))
                    covered = bool(survivors)
                    ready_lanes_before = 1 + len(survivors)
                    ready_lanes_after = len(survivors)
                    event = {
                        'event': 'physical_lane_lost',
                        'shard': int(shard),
                        'lane': int(lane_id),
                        'generation': int(generation),
                        'kind': failure_kind,
                        'error': self._error_message(failure),
                        'close_code': close_code,
                        'close_reason': close_reason,
                        'covered': covered,
                        'ready_lanes_before': ready_lanes_before,
                        'ready_lanes_after': ready_lanes_after,
                        'survivors': survivors,
                    }
                    if covered:
                        self._recovered_transport_losses += 1
                        if ready_lanes_after < self.replicas_per_shard:
                            self._redundancy_degraded_events += 1
                    else:
                        self._uncovered_transport_losses += 1
                        self._record_error(
                            int(shard), failure_kind, failure,
                            lane_id=int(lane_id))
                    self._record_continuity_event(event)
                    if not covered and ready_lanes_before == 1:
                        generation_key = (int(shard), int(generation))
                        self._merger.discard(int(shard))
                        self.cache.invalidate_shard(
                            int(shard), reason='market stream disconnected')
                        self._last_generation[int(shard)] = int(generation)
                        self._gaps += 1
                        self._shard_health[int(shard)]['gaps'] += 1
                        if generation_key not in self._logical_gap_generations:
                            self._reconnects += 1
                            self._logical_gap_generations.add(generation_key)
                    self._emit_status({
                        'event': 'disconnected', 'shard': int(shard),
                        'lane': int(lane_id), 'generation': int(generation),
                        'received_ts': self.clock_fn(),
                        'covered': covered,
                        'ready_lanes_after': ready_lanes_after,
                    })
                elif connected and self._stop_event.is_set():
                    self._emit_status({
                        'event': 'disconnected', 'shard': int(shard),
                        'lane': int(lane_id), 'generation': int(generation),
                        'received_ts': self.clock_fn(), 'covered': True,
                        'ready_lanes_after': self._ready_lane_count(int(shard)),
                    })
                elif not connected and not self._stop_event.is_set():
                    survivors = self._ready_lane_ids(
                        int(shard), exclude=int(lane_id))
                    if survivors:
                        self._redundancy_degraded_events += 1
                        self._record_continuity_event({
                            'event': 'lane_unavailable',
                            'shard': int(shard),
                            'lane': int(lane_id),
                            'generation': int(generation),
                            'kind': failure_kind,
                            'error': self._error_message(failure),
                            'covered': True,
                            'ready_lanes_before': len(survivors),
                            'ready_lanes_after': len(survivors),
                            'survivors': survivors,
                        })
                    else:
                        self._record_error(
                            int(shard), failure_kind, failure,
                            lane_id=int(lane_id))
            if self._stop_event.is_set():
                break
            lane['reconnect_attempts'] = int(
                lane.get('reconnect_attempts', 0)) + 1
            await self.sleep_fn(backoff)
            backoff = min(self.max_reconnect_backoff, max(0.1, backoff * 2))

    async def _wait_ready(self, shard: int) -> bool:
        deadline = float(self.clock_fn()) + self.ready_timeout
        expected = set(self.shards[int(shard)])
        while not self._stop_event.is_set():
            if expected.issubset(set(self.cache.ready_tokens(shard=int(shard)))):
                return True
            if float(self.clock_fn()) >= deadline:
                return False
            await self.sleep_fn(self.ready_poll)
        return False

    async def _wait_lane_ready(self, shard: int, lane_id: int) -> bool:
        deadline = float(self.clock_fn()) + self.ready_timeout
        expected = set(self.shards[int(shard)])
        lane = self._lane_health[(int(shard), int(lane_id))]
        while not self._stop_event.is_set():
            if (lane.get('ready') is True
                    and expected.issubset(
                        set(self.cache.ready_tokens(shard=int(shard))))):
                return True
            if float(self.clock_fn()) >= deadline:
                return False
            await self.sleep_fn(self.ready_poll)
        return False

    def _append_lane_state(self, shard: int) -> None:
        self._merger.set_active_lanes(int(shard), set())
        for lane in range(self.replicas_per_shard):
            key = (int(shard), int(lane))
            self._lane_started[key] = asyncio.Event()
            self._lane_seen_books[key] = set()
            self._lane_health[key] = {
                'index': lane,
                'shard': int(shard),
                'lane': lane,
                'assets': len(self.shards[int(shard)]),
                'connected': False,
                'ever_connected': False,
                'ready': False,
                'ready_generation': None,
                'generation': 0,
                'connections': 0,
                'messages': 0,
                'last_received_ts': None,
                'last_data_ts': None,
                'last_pong_ts': None,
                'last_ping_sent_ts': None,
                'heartbeats_sent': 0,
                'pongs_received': 0,
                'errors': 0,
                'startup_errors': 0,
                'reconnect_attempts': 0,
            }

    async def add_shard(
            self,
            tokens: Iterable[str],
            *,
            fee_schedules: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Append a redundantly connected late-joining logical shard."""
        if not self._running:
            raise RuntimeError('stream is not running')
        shard = [str(token) for token in tokens]
        if not shard:
            raise ValueError('shard must not be empty')
        if len(shard) > self.max_assets_per_shard:
            raise ValueError(
                f'shard exceeds {self.max_assets_per_shard} assets')
        if len(set(shard)) != len(shard):
            raise ValueError('duplicate token inside a shard')
        registered = {
            token for existing in self.shards for token in existing}
        duplicates = registered.intersection(shard)
        if duplicates:
            raise ValueError(
                f'token already registered: {sorted(duplicates)[0]}')
        validated_schedules = {
            str(token): dict(schedule)
            for token, schedule in (fee_schedules or {}).items()
        }
        missing = sorted(token for token in shard
                         if token not in validated_schedules
                         and token not in self.fee_schedules)
        if missing:
            raise ValueError(f'fee schedule missing for {len(missing)} tokens')
        index = len(self.shards)
        self.shards.append(shard)
        self._shard_health.append({
            'index': index,
            'assets': len(shard),
            'replicas': self.replicas_per_shard,
            'generation': 0,
            'gaps': 0,
            'startup_errors': 0,
            'errors': 0,
        })
        self._append_lane_state(index)
        self.fee_schedules.update(validated_schedules)
        self.cache.register_tokens(
            shard, shard=index, generation=1,
            fee_schedules={
                token: self.fee_schedules[token]
                for token in shard if token in self.fee_schedules
            })
        keys = [(index, lane) for lane in range(self.replicas_per_shard)]
        for shard_index, lane in keys:
            self._tasks.append(asyncio.create_task(
                self._lane_loop(shard_index, lane)))
        started_results = await asyncio.gather(*[
            asyncio.wait_for(
                self._lane_started[key].wait(), timeout=self.connect_timeout)
            for key in keys
        ], return_exceptions=True)
        started_ok: dict[tuple[int, int], bool] = {}
        for key, result in zip(keys, started_results):
            ok = not isinstance(result, BaseException)
            started_ok[key] = ok
            if not ok:
                self._record_error(
                    index, 'startup', 'late shard did not start',
                    lane_id=key[1])
        if not all(started_ok.values()):
            raise RuntimeError('late shard did not start')
        ready_results = await asyncio.gather(*[
            self._wait_lane_ready(*key) for key in keys
        ])
        if not all(ready_results):
            for key, ready in zip(keys, ready_results):
                if not ready:
                    self._record_error(
                        index, 'startup', 'initial books incomplete',
                        lane_id=key[1])
            raise RuntimeError('late shard initial books incomplete')
        return self.health()

    async def start(self, *, wait_for_ready: bool = True) -> dict[str, Any]:
        if self._running:
            return self.health()
        self._stop_event.clear()
        self._terminal_redundancy_ready = None
        for index, tokens in enumerate(self.shards):
            self.cache.register_tokens(
                tokens, shard=index, generation=1,
                fee_schedules={
                    token: self.fee_schedules[token]
                    for token in tokens if token in self.fee_schedules
                })
        self._running = True
        self._connect_semaphore = asyncio.Semaphore(self.max_concurrent_connects)
        self._flush_task = asyncio.create_task(self._flush_loop())
        keys: list[tuple[int, int]] = []
        for index, _tokens in enumerate(self.shards):
            for lane in range(self.replicas_per_shard):
                key = (index, lane)
                keys.append(key)
                self._tasks.append(asyncio.create_task(
                    self._lane_loop(index, lane)))
            if index + 1 < len(self.shards) and self.start_stagger:
                await self.sleep_fn(self.start_stagger)

        started_results = await asyncio.gather(*[
            asyncio.wait_for(
                self._lane_started[key].wait(), timeout=self.connect_timeout)
            for key in keys
        ], return_exceptions=True)
        started_ok: dict[tuple[int, int], bool] = {}
        for key, result in zip(keys, started_results):
            ok = not isinstance(result, BaseException)
            started_ok[key] = ok
            if not ok:
                self._record_error(
                    key[0], 'startup', 'shard did not start',
                    lane_id=key[1])

        if wait_for_ready:
            ready_results = await asyncio.gather(*[
                self._wait_lane_ready(*key) if started_ok[key]
                else asyncio.sleep(0, result=False)
                for key in keys
            ])
            for key, ready in zip(keys, ready_results):
                if started_ok[key] and not ready:
                    self._record_error(
                        key[0], 'startup', 'initial books incomplete',
                        lane_id=key[1])
        return self.health()

    async def stop(self) -> dict[str, Any]:
        self._terminal_redundancy_ready = self._redundancy_ready()
        self._stop_event.set()

        async def close_one(ws: Any) -> None:
            try:
                await asyncio.wait_for(
                    ws.close(), timeout=self.socket_close_timeout)
            except (Exception, asyncio.TimeoutError):
                pass

        sockets = list(self._sockets.values())
        if sockets:
            await asyncio.gather(
                *(close_one(ws) for ws in sockets), return_exceptions=True)
        if self._flush_task is not None:
            self._flush_task.cancel()
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._flush_task is not None:
            await asyncio.gather(self._flush_task, return_exceptions=True)
        self._tasks.clear()
        self._flush_task = None
        self._sockets.clear()
        self._running = False
        for lane in self._lane_health.values():
            lane['connected'] = False
            lane['ready'] = False
        try:
            self._flush_all(force=True)
        except Exception as exc:
            self._record_error(0, 'merge', exc)
        return self.health()

    async def validate_tokens(
        self,
        tokens: Iterable[str],
        http_client: Any,
        *,
        batch_size: int = 100,
    ) -> dict[str, Any]:
        """Compare stable local snapshots to the read-only batch /books endpoint."""
        requested = [str(token) for token in tokens]
        before = {token: self.cache.snapshot(token) for token in requested}
        rest: dict[str, dict[str, Any]] = {}
        errors = 0
        for index in range(0, len(requested), int(batch_size)):
            chunk = requested[index:index + int(batch_size)]
            payload = [{'token_id': token} for token in chunk]
            try:
                response = await http_client.post(
                    BOOKS_URL, json=payload, timeout=self.http_timeout)
                response.raise_for_status()
                books = response.json()
                if not isinstance(books, list):
                    raise ValueError('batch /books response is not a list')
                for book in books:
                    if not isinstance(book, dict):
                        continue
                    token = str(book.get('asset_id') or book.get('token_id') or '')
                    if token:
                        rest[token] = book
            except Exception as exc:
                errors += len(chunk)
                self._record_error(0, 'rest_validation', exc)
        rows: list[dict[str, Any]] = []
        matched = mismatched = mutated = unavailable = compared = 0
        fields = ('best_bid', 'best_bid_size', 'best_ask', 'best_ask_size')
        for token in requested:
            first = before.get(token)
            last = self.cache.snapshot(token)
            row: dict[str, Any] = {
                'token': token,
                'status': 'unavailable',
                'mismatch_fields': [],
                'cache_version_before': first.get('version') if first else None,
                'cache_version_after': last.get('version') if last else None,
            }
            if first is None or last is None or not first.get('ready'):
                unavailable += 1
            elif first.get('version') != last.get('version'):
                row['status'] = 'mutated'
                mutated += 1
            elif token not in rest:
                unavailable += 1
            else:
                try:
                    ref = _rest_top(rest[token])
                except ValueError as exc:
                    row['status'] = 'error'
                    row['error'] = str(exc)
                    unavailable += 1
                    errors += 1
                    rows.append(row)
                    continue
                compared += 1
                mismatch = [field for field in fields if first.get(field) != ref.get(field)]
                row.update({
                    'status': 'match' if not mismatch else 'mismatch',
                    'mismatch_fields': mismatch,
                    'cache': {field: first.get(field) for field in fields},
                    'rest': {field: ref.get(field) for field in fields},
                })
                if mismatch:
                    mismatched += 1
                else:
                    matched += 1
            rows.append(row)
        return {
            'summary': {
                'requested': len(requested),
                'compared': compared,
                'matched': matched,
                'mismatched': mismatched,
                'mutated': mutated,
                'unavailable': unavailable,
                'errors': errors,
            },
            'rows': rows,
        }


__all__ = ['ClobMarketCacheStream', 'DEFAULT_WS_URL', 'BOOKS_URL']
