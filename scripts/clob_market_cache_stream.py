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

        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task[Any]] = []
        self._sockets: dict[int, Any] = {}
        self._started = [asyncio.Event() for _ in normalized]
        self._running = False
        self._messages = 0
        self._bytes = 0
        self._event_types: Counter[str] = Counter()
        self._parse_errors = 0
        self._cache_rejections = 0
        self._cache_rejection_reasons: Counter[str] = Counter()
        self._stale_cache_skips = 0
        self._stale_cache_skip_reasons: Counter[str] = Counter()
        self._connections = 0
        self._reconnects = 0
        self._gaps = 0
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
                'connected': False,
                'ever_connected': False,
                'generation': 0,
                'messages': 0,
                'last_received_ts': None,
                'last_data_ts': None,
                'last_pong_ts': None,
                'last_ping_sent_ts': None,
                'gaps': 0,
                'startup_errors': 0,
                'heartbeats_sent': 0,
                'pongs_received': 0,
                'errors': 0,
            }
            for index, tokens in enumerate(normalized)
        ]

    def _record_error(self, shard: int, kind: str, error: BaseException | str) -> None:
        message = str(error).strip()
        # Preserve websocket close metadata.  The most important transport
        # failures (notably 1006) otherwise collapse to the unhelpful string
        # "no close frame received or sent", hiding whether the server rejected
        # a slow consumer, policy violation, or the network dropped us.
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
        # Never emit an unexplained error row.  Some connection-closing
        # exceptions stringify to ''; retain the exception type instead so an
        # operator/audit can distinguish a real transport failure and the
        # replay remains fail-closed.
        if not message:
            if isinstance(error, BaseException):
                message = f'{type(error).__name__} (no message)'
            else:
                message = 'unknown error (empty message)'
        self._shard_health[shard]['errors'] += 1
        if kind == 'startup' and message == 'initial books incomplete':
            self._shard_health[shard]['startup_errors'] = int(
                self._shard_health[shard].get('startup_errors', 0)) + 1
        if len(self._errors) < 100:
            self._errors.append({
                'ts': self.clock_fn(), 'shard': shard, 'kind': kind,
                'error': message[:500],
            })

    def _clear_resolved_startup_errors(self) -> None:
        """Drop startup-readiness errors once every registered token is ready.

        A startup readiness deadline is a snapshot-time condition, not a
        permanent data defect.  If the stream subsequently receives all
        initial books, retaining the old timeout makes a clean session fail
        forever.  Keep all transport/parse/persistence errors untouched.
        """
        expected = {token for shard in self.shards for token in shard}
        if expected and expected.issubset(set(self.cache.ready_tokens())):
            self._errors[:] = [
                row for row in self._errors
                if not (row.get('kind') == 'startup'
                        and row.get('error') == 'initial books incomplete')
            ]
            # Keep the per-shard projection consistent with the top-level
            # error list.  Once every registered token has a usable book, a
            # startup-only readiness timeout is resolved evidence, not a live
            # shard failure.  Subtract only the startup class; transport,
            # parse, persistence, and cache errors remain visible.
            for shard in range(len(self.shards)):
                row = self._shard_health[shard]
                startup_errors = int(row.get('startup_errors', 0))
                if startup_errors:
                    row['errors'] = max(
                        0, int(row.get('errors', 0)) - startup_errors)
                    row['startup_errors'] = 0

    def health(self) -> dict[str, Any]:
        self._clear_resolved_startup_errors()
        ready = len(self.cache.ready_tokens())
        return {
            'running': self._running,
            'shards': [dict(row) for row in self._shard_health],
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
            'connections': self._connections,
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
        """Return tokens whose current shard generation lacks a ready book."""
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
            self._record_error(int(row.get('shard', 0)), 'status_sink', exc)
            self._stop_event.set()

    def _initial_frame(self, shard: int) -> dict[str, Any]:
        return {
            'type': 'market',
            'assets_ids': list(self.shards[shard]),
            'initial_dump': True,
            'level': 2,
            'custom_feature_enabled': False,
        }

    async def _process_raw(self, raw: Any, shard: int, generation: int) -> None:
        received = float(self.clock_fn())
        self._messages += 1
        self._last_received_ts = received
        self._shard_health[shard]['messages'] += 1
        self._shard_health[shard]['last_received_ts'] = received
        self._shard_health[shard]['last_data_ts'] = received
        if isinstance(raw, bytes):
            self._bytes += len(raw)
            try:
                raw = raw.decode('utf-8')
            except UnicodeDecodeError as exc:
                self._parse_errors += 1
                self._record_error(shard, 'decode', exc)
                return
        else:
            self._bytes += len(raw) if isinstance(raw, str) else 0
        if isinstance(raw, str):
            control = raw.strip()
            if control.upper() == 'PONG':
                self._pongs_received += 1
                self._shard_health[shard]['pongs_received'] = int(
                    self._shard_health[shard].get('pongs_received', 0)) + 1
                self._shard_health[shard]['last_pong_ts'] = received
                return
            if control.upper() == 'PING':
                # The protocol documents client PING/server PONG, but tolerate
                # a server-initiated PING without treating it as JSON noise.
                return
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            self._parse_errors += 1
            self._record_error(shard, 'json', exc)
            return
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if not isinstance(item, dict):
                self._parse_errors += 1
                self._record_error(shard, 'shape', 'event is not an object')
                continue
            event_type = str(item.get('event_type') or item.get('type') or 'unknown')
            self._event_types[event_type] += 1
            if self.event_sink is not None:
                try:
                    self.event_sink({
                        'schema': 'poly_weather.clob_market_event_v1',
                        'received_ts': received,
                        'shard': int(shard),
                        'generation': int(generation),
                        'session_id': self.session_id,
                        'event': item,
                    })
                except Exception as exc:
                    self._persistence_errors += 1
                    self._record_error(shard, 'event_sink', exc)
                    self._stop_event.set()
                    raise RuntimeError('market event persistence failed') from exc
            try:
                if event_type == 'book':
                    result = self.cache.apply_book_with_reason(
                        item, shard=shard, generation=generation,
                        received_ts=received)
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
                        received_ts=received)
                elif event_type == 'tick_size_change':
                    self.cache.apply_tick_size_change(
                        item, shard=shard, generation=generation,
                        received_ts=received)
                elif event_type in {'error', 'ERROR'}:
                    self._record_error(shard, 'server', item)
            except (KeyError, TypeError, ValueError) as exc:
                self._cache_rejections += 1
                self._cache_rejection_reasons[
                    f'{event_type}:{type(exc).__name__}'] += 1
                self._record_error(shard, 'cache', exc)

    async def _heartbeat_loop(self, ws: Any, shard: int) -> None:
        """Keep the market channel alive without treating a delayed PONG as a gap.

        PING is sent on a fixed cadence.  A socket is closed only after at
        least one PING has been successfully sent and there has been neither
        PONG nor market data for the configured grace period.  A missing PONG
        alone is not proof of a dead transport, and a delayed PONG must not
        block subsequent PINGs.
        """
        last_activity = float(self.clock_fn())
        last_data = self._shard_health[shard].get('last_received_ts')
        last_pong = int(self._shard_health[shard].get('pongs_received', 0))
        while not self._stop_event.is_set():
            await self.sleep_fn(self.heartbeat_interval)
            if self._stop_event.is_set():
                return
            now = float(self.clock_fn())
            current_data = self._shard_health[shard].get('last_received_ts')
            current_pong = int(self._shard_health[shard].get('pongs_received', 0))
            if current_pong > last_pong:
                last_pong = current_pong
                last_activity = now
            if current_data is not None and (
                    last_data is None or float(current_data) > float(last_data)):
                last_data = current_data
                last_activity = now
            last_ping = self._shard_health[shard].get('last_ping_sent_ts')
            if (last_ping is not None
                    and now - last_activity >= self.heartbeat_timeout):
                exc = ConnectionError('market stream heartbeat timed out')
                self._record_error(shard, 'heartbeat', exc)
                try:
                    await ws.close()
                except Exception:
                    pass
                return
            try:
                await ws.send('PING')
            except Exception as exc:
                self._record_error(shard, 'heartbeat', exc)
                try:
                    await ws.close()
                except Exception:
                    pass
                return
            self._heartbeats_sent += 1
            self._shard_health[shard]['heartbeats_sent'] = int(
                self._shard_health[shard].get('heartbeats_sent', 0)) + 1
            self._shard_health[shard]['last_ping_sent_ts'] = now

    async def _shard_loop(self, shard: int) -> None:
        backoff = self.reconnect_backoff
        while not self._stop_event.is_set():
            generation = self.cache.shard_generation(shard)
            connected = False
            acquired = False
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
                    'max_size': None,
                }
                # websockets 15 treats an explicit proxy=None as a proxy
                # request in the current environment and hangs the handshake.
                # Omit the keyword entirely for direct connections.
                if self.proxy is not None:
                    connect_kwargs['proxy'] = self.proxy
                async with self.connect_fn(self.ws_url, **connect_kwargs) as ws:
                    # Limit concurrent TLS/proxy handshakes, but do not hold a
                    # permit while the established socket is consuming events.
                    semaphore.release()
                    acquired = False
                    connected = True
                    self._sockets[shard] = ws
                    self._connections += 1
                    self._shard_health[shard]['connected'] = True
                    self._shard_health[shard]['ever_connected'] = True
                    self._shard_health[shard]['generation'] = generation
                    self._started[shard].set()
                    self._emit_status({
                        'event': 'connected', 'shard': shard,
                        'generation': generation, 'received_ts': self.clock_fn(),
                    })
                    await ws.send(json.dumps(self._initial_frame(shard),
                                             separators=(',', ':')))
                    heartbeat_task = asyncio.create_task(
                        self._heartbeat_loop(ws, shard))
                    try:
                        async for raw in ws:
                            await self._process_raw(raw, shard, generation)
                    finally:
                        heartbeat_task.cancel()
                        await asyncio.gather(
                            heartbeat_task, return_exceptions=True)
                    if not self._stop_event.is_set():
                        # websockets' async iterator ends normally after a
                        # close handshake.  Preserve the negotiated close
                        # metadata so a transport outage can be distinguished
                        # from a server policy stop or an idle timeout.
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
                if not self._stop_event.is_set():
                    self._record_error(shard, 'connection', exc)
            finally:
                if acquired and self._connect_semaphore is not None:
                    self._connect_semaphore.release()
                self._sockets.pop(shard, None)
                self._shard_health[shard]['connected'] = False
                if (connected and not self._stop_event.is_set()
                        and self._shard_health[shard].get('ever_connected')):
                    self.cache.invalidate_shard(shard, reason='market stream disconnected')
                    self._last_generation[shard] = int(generation)
                    self._gaps += 1
                    self._shard_health[shard]['gaps'] += 1
                    self._emit_status({
                        'event': 'disconnected', 'shard': shard,
                        'generation': generation, 'received_ts': self.clock_fn(),
                        'reason': 'market stream disconnected',
                    })
            if self._stop_event.is_set():
                break
            # A cold-start connection failure is a bounded retry, not a
            # mid-session reconnect.  Once this shard has ever connected,
            # every later loss is causal evidence and is counted.
            if self._shard_health[shard].get('ever_connected'):
                self._reconnects += 1
            await self.sleep_fn(backoff)
            backoff = min(self.max_reconnect_backoff, max(0.1, backoff * 2))

    async def _wait_ready(self, shard: int) -> bool:
        deadline = float(self.clock_fn()) + self.ready_timeout
        expected = set(self.shards[shard])
        while not self._stop_event.is_set():
            if expected.issubset(set(self.cache.ready_tokens(shard=shard))):
                return True
            if float(self.clock_fn()) >= deadline:
                return False
            await self.sleep_fn(self.ready_poll)
        return False

    async def add_shard(
            self,
            tokens: Iterable[str],
            *,
            fee_schedules: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Append a late-joining shard without touching existing shards."""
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
        self._started.append(asyncio.Event())
        self._shard_health.append({
            'index': index,
            'assets': len(shard),
            'connected': False,
            'ever_connected': False,
            'generation': 0,
            'messages': 0,
            'last_received_ts': None,
            'last_data_ts': None,
            'last_pong_ts': None,
            'last_ping_sent_ts': None,
            'gaps': 0,
            'startup_errors': 0,
            'heartbeats_sent': 0,
            'pongs_received': 0,
            'errors': 0,
        })
        self.fee_schedules.update(validated_schedules)
        self.cache.register_tokens(
            shard, shard=index, generation=1,
            fee_schedules={
                token: self.fee_schedules[token]
                for token in shard if token in self.fee_schedules
            })
        task = asyncio.create_task(self._shard_loop(index))
        self._tasks.append(task)
        try:
            await asyncio.wait_for(
                self._started[index].wait(), timeout=self.connect_timeout)
        except asyncio.TimeoutError as exc:
            self._record_error(index, 'startup', 'late shard did not start')
            raise RuntimeError('late shard did not start') from exc
        ready = await self._wait_ready(index)
        if not ready:
            self._record_error(index, 'startup', 'initial books incomplete')
            raise RuntimeError('late shard initial books incomplete')
        return self.health()

    async def start(self, *, wait_for_ready: bool = True) -> dict[str, Any]:
        if self._running:
            return self.health()
        self._stop_event.clear()
        for index, tokens in enumerate(self.shards):
            self.cache.register_tokens(
                tokens, shard=index, generation=1,
                fee_schedules={
                    token: self.fee_schedules[token]
                    for token in tokens if token in self.fee_schedules
                })
        self._running = True
        self._connect_semaphore = asyncio.Semaphore(self.max_concurrent_connects)
        for index, _tokens in enumerate(self.shards):
            task = asyncio.create_task(self._shard_loop(index))
            self._tasks.append(task)
            if index + 1 < len(self.shards) and self.start_stagger:
                await self.sleep_fn(self.start_stagger)

        # Wait for all shard connections concurrently.  A sequential
        # connect/readiness wait made two healthy shards look like a 3-4 minute
        # outage when one socket was slow.
        started_results = await asyncio.gather(*[
            asyncio.wait_for(
                self._started[index].wait(), timeout=self.connect_timeout)
            for index in range(len(self.shards))
        ], return_exceptions=True)
        started_ok: list[bool] = []
        for index, result in enumerate(started_results):
            ok = not isinstance(result, BaseException)
            started_ok.append(ok)
            if not ok:
                self._record_error(index, 'startup', 'shard did not start')

        if wait_for_ready:
            ready_results = await asyncio.gather(*[
                self._wait_ready(index) if started_ok[index]
                else asyncio.sleep(0, result=False)
                for index in range(len(self.shards))
            ])
            for index, ready in enumerate(ready_results):
                if started_ok[index] and not ready:
                    self._record_error(
                        index, 'startup', 'initial books incomplete')
        return self.health()

    async def stop(self) -> dict[str, Any]:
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
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._sockets.clear()
        self._running = False
        for row in self._shard_health:
            row['connected'] = False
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
