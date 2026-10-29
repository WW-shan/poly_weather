#!/usr/bin/env python3
"""Fast authenticated user-event wake-up for the live desk.

The account-trades endpoint remains the authoritative source for fills and
finality.  This watcher only shortens the latency between a user trade event
and the next fill-protection pass.  A dropped websocket therefore degrades to
the existing polling path; it can never create a fill by itself.
"""
import asyncio
import contextlib
import inspect
import threading
import time

import live_ledger


_FILL_ORDER_STATUSES = frozenset({
    'MATCHED', 'FILLED', 'PARTIALLY_FILLED',
})


def _field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _timestamp(value, default=0.0):
    """Epoch seconds from an SDK datetime, ISO string or numeric timestamp."""
    number = _number(value, 0.0)
    if number > 0:
        return number
    return live_ledger.epoch(value) or default


def is_fill_signal(event, wallet=None):
    """Whether a user event should wake the fill-protection loop.

    Trade events wake immediately, including pending statuses: cancelling an
    opposite quote on a not-yet-final match is safe and closes the stale-pair
    window.  Order events wake when the exchange reports a match or a positive
    matched size.  Other order updates are ignored to avoid a wake-up storm.
    """
    return normalize_fill_signal(event, wallet=wallet) is not None


def normalize_fill_signal(event, wallet=None):
    """Convert an SDK user event into a protection-only signal.

    The signal is deliberately not a ledger fill.  It carries enough fields to
    cancel the opposite quote and block placement until the authoritative
    account-trades endpoint confirms the trade.
    """
    kind = str(_field(event, 'type', '') or '').lower()
    payload = _field(event, 'payload', {})
    asset = _field(payload, 'asset_id', _field(payload, 'token_id'))
    condition = _field(payload, 'condition_id', _field(payload, 'market'))
    side = str(_field(payload, 'side', '') or '').upper()
    price = _number(_field(payload, 'price', 0.0))
    attribution_error = None
    if kind == 'trade':
        try:
            own = live_ledger.attribute_own_fill(payload, wallet)
        except ValueError as exc:
            attribution_error = str(exc)
            own = payload
        asset = _field(own, 'asset_id', _field(own, 'token_id'))
        condition = _field(own, 'condition_id', _field(own, 'market'))
        side = str(_field(own, 'side', '') or '').upper()
        size = _number(_field(own, 'size', 0.0))
        price = _number(_field(own, 'price', 0.0))
        status = str(_field(payload, 'status', '') or '').upper()
        ident = _field(payload, 'id', _field(payload, 'trade_id'))
        matched_at = _timestamp(_field(payload, 'matched_at', None))
        signal_kind = 'trade'
        if attribution_error is not None:
            side = 'UNKNOWN'
    elif kind == 'order':
        status = str(_field(payload, 'status', '') or '').upper()
        size = _number(_field(payload, 'size_matched', 0.0))
        if status not in _FILL_ORDER_STATUSES and size <= 1e-12:
            return None
        ident = _field(payload, 'id', _field(payload, 'order_id'))
        matched_at = _timestamp(_field(payload, 'timestamp', None))
        signal_kind = 'order'
    else:
        return None
    if (not asset or not condition
            or side not in ('BUY', 'SELL', 'UNKNOWN')
            or (side == 'UNKNOWN' and attribution_error is None)):
        return None
    if size < 0.0 or price < 0.0 or price > 1.0:
        return None
    if signal_kind == 'order' and status not in _FILL_ORDER_STATUSES and size <= 1e-12:
        return None
    if signal_kind == 'trade' and size <= 1e-12:
        return None
    if signal_kind == 'trade' and status == 'FAILED':
        # A failed trade is terminal and creates no position.  Do not queue a
        # protection signal that REST can never clear as a fill.
        return None
    signal = dict(
        kind=signal_kind,
        signal_id=None if ident is None else str(ident),
        asset_id=str(asset),
        condition_id=str(condition),
        side=side,
        size=size,
        price=price,
        status=status or None,
        matched_at=matched_at or None,
    )
    if attribution_error is not None:
        signal['attribution_error'] = attribution_error
    return signal


class FillWatcher:
    """Background authenticated user stream with polling-safe failure mode."""

    def __init__(self, *, private_key=None, wallet=None, credentials=None,
                 client_factory=None, spec_factory=None, reconnect_s=1.0,
                 max_reconnect_s=30.0, logger=print):
        self.private_key = private_key
        self.wallet = wallet
        self.credentials = credentials
        self.client_factory = client_factory
        self.spec_factory = spec_factory
        self.reconnect_s = max(0.05, float(reconnect_s))
        self.max_reconnect_s = max(self.reconnect_s, float(max_reconnect_s))
        self.logger = logger or (lambda *_a, **_k: None)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._loop = None
        self._stop_async = None
        self._last_error = None
        self._last_signal_ts = None
        self._signals = 0
        self._connections = 0
        self._signal_queue = []
        self._signal_keys = set()
        self._queue_overflow = False

    @property
    def ready(self):
        return self._ready.is_set()

    @property
    def signals(self):
        with self._lock:
            return self._signals

    @property
    def last_error(self):
        with self._lock:
            return self._last_error

    def status(self):
        with self._lock:
            return dict(
                ready=self._ready.is_set(),
                running=bool(self._thread and self._thread.is_alive()),
                signals=self._signals,
                connections=self._connections,
                queued=len(self._signal_queue),
                queue_overflow=self._queue_overflow,
                last_signal_ts=self._last_signal_ts,
                last_error=self._last_error,
            )

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return self
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name='polymarket-fill-watch', daemon=True)
        self._thread.start()
        return self

    def wait(self, timeout=None):
        """Block until a fill signal or timeout; returns True on a signal."""
        return self._wake.wait(timeout)

    def consume(self):
        self._wake.clear()

    def drain_signals(self):
        """Return and clear pending protection signals."""
        # Clear before taking the queue.  If a signal arrives between the two
        # operations it will either be included below or leave the wake flag
        # set for the next wait; the old order could lose that wake-up.
        self._wake.clear()
        with self._lock:
            out = list(self._signal_queue)
            self._signal_queue.clear()
        return out

    def _push_signal(self, signal):
        key = (signal['kind'], signal.get('signal_id'),
               signal.get('asset_id'), round(float(signal['size']), 8),
               signal.get('status'))
        with self._lock:
            if key in self._signal_keys:
                return
            self._signal_keys.add(key)
            if len(self._signal_keys) > 4096:
                self._signal_keys = set(list(self._signal_keys)[-2048:])
            if len(self._signal_queue) >= 256:
                # Keep the oldest unresolved fills and make the degradation
                # visible.  Polling remains authoritative; silently evicting the
                # first signal could leave its protective cancel unwoken.
                self._signal_keys.discard(key)
                self._queue_overflow = True
                self._last_error = ('fill-signal queue overflow; '
                                    'using REST polling fallback')
                self.logger('fill websocket queue overflow: keeping oldest '
                            'signals and relying on REST polling')
                self._wake.set()
                return
            self._signal_queue.append(signal)
            self._signals += 1
            self._last_signal_ts = time.time()
        self._wake.set()

    def stop(self, timeout_s=5.0):
        self._stop.set()
        self._wake.set()
        loop = self._loop
        stop_async = self._stop_async
        if loop is not None and stop_async is not None:
            try:
                loop.call_soon_threadsafe(stop_async.set)
            except RuntimeError:
                pass
        thread = self._thread
        if thread is not None:
            thread.join(timeout=max(0.1, float(timeout_s)))
        alive = bool(thread is not None and thread.is_alive())
        if not alive:
            self._thread = None
        return not alive

    def _run(self):
        try:
            asyncio.run(self._main())
        except BaseException as exc:
            self._set_error(exc)
            self.logger('fill websocket stopped:', type(exc).__name__,
                        str(exc)[:160])

    def _set_error(self, exc):
        with self._lock:
            self._last_error = f'{type(exc).__name__}: {exc}'
        self._ready.clear()

    async def _make_client(self):
        if self.client_factory is not None:
            client = self.client_factory()
        else:
            from polymarket import AsyncSecureClient
            kwargs = dict(private_key=self.private_key, wallet=self.wallet)
            if self.credentials is not None:
                kwargs['credentials'] = self.credentials
            client = AsyncSecureClient.create(**kwargs)
        if inspect.isawaitable(client):
            client = await client
        return client

    def _make_spec(self):
        if self.spec_factory is not None:
            return self.spec_factory()
        from polymarket.streams import UserSpec
        return UserSpec()

    async def _main(self):
        backoff = self.reconnect_s
        self._loop = asyncio.get_running_loop()
        self._stop_async = asyncio.Event()
        if self._stop.is_set():
            self._stop_async.set()
        while not self._stop.is_set():
            client = None
            handle = None
            close_task = None
            try:
                client = await self._make_client()
                handle = client.subscribe(self._make_spec())
                if inspect.isawaitable(handle):
                    handle = await handle
                with self._lock:
                    self._connections += 1
                    self._last_error = None
                self._ready.set()
                close_task = asyncio.create_task(
                    self._close_on_stop(handle))
                async for event in handle:
                    if self._stop.is_set():
                        break
                    signal = normalize_fill_signal(event, wallet=self.wallet)
                    if signal is None:
                        continue
                    self._push_signal(signal)
                backoff = self.reconnect_s
            except asyncio.CancelledError:
                raise
            except BaseException as exc:
                self._set_error(exc)
                self.logger('fill websocket error:', type(exc).__name__,
                            str(exc)[:160])
            finally:
                self._ready.clear()
                if close_task is not None:
                    close_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await close_task
                if handle is not None:
                    close = getattr(handle, 'close', None)
                    if callable(close):
                        try:
                            result = close()
                            if inspect.isawaitable(result):
                                await result
                        except Exception:
                            pass
                if client is not None:
                    close = getattr(client, 'close', None)
                    if callable(close):
                        try:
                            result = close()
                            if inspect.isawaitable(result):
                                await result
                        except Exception:
                            pass
            if self._stop.is_set():
                break
            deadline = time.monotonic() + backoff
            while not self._stop.is_set() and time.monotonic() < deadline:
                await asyncio.sleep(min(0.1, max(0.0, deadline - time.monotonic())))
            backoff = min(self.max_reconnect_s, backoff * 2.0)

    async def _close_on_stop(self, handle):
        """Close the stream as soon as ``stop()`` is requested.

        ``async for`` can otherwise sit in a blocking read forever.  Closing the
        handle from the same event loop unblocks it without relying on the
        thread join timeout in ``stop()``.
        """
        await self._stop_async.wait()
        close = getattr(handle, 'close', None)
        if not callable(close):
            return
        try:
            result = close()
            if inspect.isawaitable(result):
                await result
        except Exception as exc:
            self._set_error(exc)
            self.logger('fill websocket close error:', type(exc).__name__,
                        str(exc)[:160])
