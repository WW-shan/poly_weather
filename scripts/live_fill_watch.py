#!/usr/bin/env python3
"""Fast authenticated user-event wake-up for the live desk.

The account-trades endpoint remains the authoritative source for fills and
finality.  This watcher only shortens the latency between a user trade event
and the next fill-protection pass.  A dropped websocket therefore degrades to
the existing polling path; it can never create a fill by itself.
"""
import asyncio
import inspect
import threading
import time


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


def is_fill_signal(event):
    """Whether a user event should wake the fill-protection loop.

    Trade events wake immediately, including pending statuses: cancelling an
    opposite quote on a not-yet-final match is safe and closes the stale-pair
    window.  Order events wake when the exchange reports a match or a positive
    matched size.  Other order updates are ignored to avoid a wake-up storm.
    """
    kind = str(_field(event, 'type', '') or '').lower()
    if kind == 'trade':
        return True
    if kind != 'order':
        return False
    payload = _field(event, 'payload', {})
    status = str(_field(payload, 'status', '') or '').upper()
    if status in _FILL_ORDER_STATUSES:
        return True
    return _number(_field(payload, 'size_matched', 0.0)) > 1e-12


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
        self._last_error = None
        self._last_signal_ts = None
        self._signals = 0
        self._connections = 0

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

    def stop(self, timeout_s=5.0):
        self._stop.set()
        self._wake.set()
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
        while not self._stop.is_set():
            client = None
            handle = None
            try:
                client = await self._make_client()
                handle = client.subscribe(self._make_spec())
                if inspect.isawaitable(handle):
                    handle = await handle
                with self._lock:
                    self._connections += 1
                    self._last_error = None
                self._ready.set()
                async for event in handle:
                    if self._stop.is_set():
                        break
                    if not is_fill_signal(event):
                        continue
                    with self._lock:
                        self._signals += 1
                        self._last_signal_ts = time.time()
                    self._wake.set()
                backoff = self.reconnect_s
            except asyncio.CancelledError:
                raise
            except BaseException as exc:
                self._set_error(exc)
                self.logger('fill websocket error:', type(exc).__name__,
                            str(exc)[:160])
            finally:
                self._ready.clear()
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
