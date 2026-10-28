#!/usr/bin/env python3
"""Order-heartbeat watchdog for the live CLOB desk.

The official SDK's heartbeat is API-key-wide: the first accepted send enables
server-side cancel-all ten seconds after the last accepted heartbeat.  This is
the crash safety net for resting maker orders.  The monitor only reports
health; the caller must stop placing new orders as soon as it is stale.
"""
import threading
import time


class OrderHeartbeatMonitor:
    def __init__(self, client_factory, interval_s=4.0, max_age_s=8.0,
                 on_event=None):
        self.client_factory = client_factory
        self.interval_s = float(interval_s)
        self.max_age_s = float(max_age_s)
        if self.interval_s <= 0 or self.max_age_s <= self.interval_s:
            raise ValueError('heartbeat interval must be positive and < max age')
        self.on_event = on_event or (lambda *_args, **_kwargs: None)
        self.client = None
        self.heartbeat_id = ''
        self.last_ok = None
        self.last_error = None
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._stale_reported = False

    def _send_once(self):
        from polymarket.errors import OrderHeartbeatMismatchError
        if self.client is None:
            self.client = self.client_factory()
        try:
            try:
                response = self.client.send_order_heartbeat(
                    heartbeat_id=self.heartbeat_id)
            except OrderHeartbeatMismatchError as exc:
                # A lost response or another process can advance the ID.  The
                # error carries the expected value; retry once immediately.
                response = self.client.send_order_heartbeat(
                    heartbeat_id=str(getattr(exc, 'heartbeat_id', '') or ''))
        except Exception as exc:
            with self._lock:
                self.last_error = f'{type(exc).__name__}: {exc}'
            self.on_event('heartbeat_error', error=self.last_error)
            return False
        with self._lock:
            self.heartbeat_id = str(response.heartbeat_id)
            self.last_ok = time.monotonic()
            self.last_error = None
            recovered = self._stale_reported
            self._stale_reported = False
        self.on_event('heartbeat_recovered' if recovered else 'heartbeat_ok',
                      heartbeat_id=self.heartbeat_id)
        return True

    def start(self):
        if self._thread is not None:
            return
        if not self._send_once():
            raise RuntimeError(
                f'order heartbeat could not be established: {self.last_error}')
        self._thread = threading.Thread(
            target=self._run, name='polymarket-order-heartbeat', daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self.interval_s):
            self._send_once()

    def healthy(self):
        with self._lock:
            last = self.last_ok
        return (last is not None
                and time.monotonic() - last <= self.max_age_s)

    def check(self):
        ok = self.healthy()
        if not ok and not self._stale_reported:
            with self._lock:
                self._stale_reported = True
                error = self.last_error
            self.on_event('heartbeat_stale', error=error)
        return ok

    def stop(self, timeout_s=None):
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout_s or max(1.0, self.interval_s + 1.0))
        self._thread = None
        self.on_event('heartbeat_stopped', heartbeat_id=self.heartbeat_id)
