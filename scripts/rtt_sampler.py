#!/usr/bin/env python3
"""Read-only CLOB RTT sampling with client rotation and recovery accounting."""
from __future__ import annotations

import time
from typing import Any, Callable

import httpx

CLOB_TIME_URL = 'https://clob.polymarket.com/time'
USER_AGENT = 'poly-weather-rtt-sampler/1'


def new_rtt_client(proxy: str | None = None, *, timeout: float = 8.0):
    """Create the isolated HTTP client used for read-only /time probes."""
    kwargs = {
        'timeout': httpx.Timeout(timeout),
        'trust_env': False,
        'headers': {'User-Agent': USER_AGENT},
    }
    if proxy:
        kwargs['proxy'] = proxy
    return httpx.AsyncClient(**kwargs)


class RttSampler:
    """Sample CLOB HTTP latency without reusing a client after failure.

    The sampled value is a public-network latency proxy, not proof of order
    acceptance. A failed request is persisted, counted, and followed by a new
    client; the first later success is counted as a recovery.
    """

    def __init__(
        self,
        *,
        client_factory: Callable[[], Any],
        append_row: Callable[[dict[str, Any]], None],
        error_sink: Callable[[str], None] | None = None,
        url: str = CLOB_TIME_URL,
        now: Callable[[], float] = time.time,
        perf_counter: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.client_factory = client_factory
        self.append_row = append_row
        self.error_sink = error_sink
        self.url = url
        self.now = now
        self.perf_counter = perf_counter
        self.client = client_factory()
        self.samples: list[dict[str, Any]] = []
        self.failures = 0
        self.client_rotations = 0
        self.recoveries = 0
        self._failed_since_success = False

    async def sample_once(self) -> dict[str, Any]:
        request_ts = self.now()
        started = self.perf_counter()
        error: str | None = None
        try:
            response = await self.client.get(self.url)
            response.raise_for_status()
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'
            self.failures += 1
            await self._rotate_client()
            self._failed_since_success = True
        elapsed = self.perf_counter() - started
        row = {
            'observed_ts': request_ts,
            'rtt_seconds': elapsed if error is None else None,
            'http_ok': error is None,
            'error': error,
        }
        self.append_row(row)
        if error is None:
            self.samples.append(row)
            if self._failed_since_success:
                self.recoveries += 1
                self._failed_since_success = False
        elif self.error_sink is not None:
            self.error_sink(f'RTT: {error}')
        return row

    async def _rotate_client(self) -> None:
        old = self.client
        self.client = self.client_factory()
        self.client_rotations += 1
        try:
            await old.aclose()
        except Exception:
            # The old client is already unusable; rotation is the recovery
            # action, and a close failure must not erase the sampled failure.
            pass

    async def close(self) -> None:
        client, self.client = self.client, None
        if client is not None:
            await client.aclose()
