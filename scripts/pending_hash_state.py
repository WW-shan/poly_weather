#!/usr/bin/env python3
"""Bounded retry/accounting state for pending-transaction hash resolution."""
from __future__ import annotations

import time
from typing import Any, Callable, Iterable


class PendingHashState:
    """Track every observed hash through success, failure, or unresolved."""

    def __init__(
        self,
        *,
        max_attempts: int = 3,
        max_inflight: int = 128,
        retry_backoff: Iterable[float] = (0.25, 1.0, 2.0),
        clock: Callable[[], float] = time.time,
    ) -> None:
        if int(max_attempts) <= 0 or int(max_inflight) <= 0:
            raise ValueError('max_attempts and max_inflight must be positive')
        backoff = tuple(float(value) for value in retry_backoff)
        if not backoff or any(value < 0 for value in backoff):
            raise ValueError('retry_backoff must contain non-negative values')
        self.max_attempts = int(max_attempts)
        self.max_inflight = int(max_inflight)
        self.retry_backoff = backoff
        self._clock = clock
        self._states: dict[str, dict[str, Any]] = {}
        self._messages = 0
        self._duplicates = 0
        self._resolved = 0
        self._failed = 0
        self._unresolved = 0
        self._finalized = False

    def observe(self, tx_hash: str, *, seen_ts: float | None = None) -> bool:
        tx_hash = str(tx_hash).lower()
        if not tx_hash:
            raise ValueError('tx_hash must be non-empty')
        self._messages += 1
        if tx_hash in self._states:
            self._duplicates += 1
            return False
        self._states[tx_hash] = {
            'hash': tx_hash,
            'seen_ts': self._clock() if seen_ts is None else float(seen_ts),
            'attempts': 0,
            'status': 'pending',
            'next_attempt_ts': 0.0,
            'last_error': None,
        }
        return True

    def inflight_count(self) -> int:
        return sum(
            state['status'] == 'inflight' for state in self._states.values())

    def next_request(self, *, now: float | None = None) -> dict[str, Any] | None:
        if self.inflight_count() >= self.max_inflight:
            return None
        current = self._clock() if now is None else float(now)
        for state in self._states.values():
            if (state['status'] not in {'pending', 'retry'}
                    or state['attempts'] >= self.max_attempts
                    or state['next_attempt_ts'] > current):
                continue
            state['status'] = 'inflight'
            state['attempts'] += 1
            return {
                'hash': state['hash'],
                'seen_ts': state['seen_ts'],
                'attempt': state['attempts'],
            }
        return None

    def mark_resolved(self, tx_hash: str, *, latency_ms: float) -> None:
        state = self._states[str(tx_hash).lower()]
        if state['status'] == 'resolved':
            return
        state['status'] = 'resolved'
        state['latency_ms'] = float(latency_ms)
        self._resolved += 1

    def mark_error(
        self, tx_hash: str, error: Any, *, now: float | None = None
    ) -> str:
        tx_hash = str(tx_hash).lower()
        state = self._states[tx_hash]
        state['last_error'] = str(error)
        if state['attempts'] >= self.max_attempts:
            state['status'] = 'failed'
            self._failed += 1
            return 'failed'
        index = min(state['attempts'] - 1, len(self.retry_backoff) - 1)
        current = self._clock() if now is None else float(now)
        state['status'] = 'retry'
        state['next_attempt_ts'] = current + self.retry_backoff[index]
        return 'retry'

    def mark_disconnect(self, *, now: float | None = None) -> int:
        current = self._clock() if now is None else float(now)
        count = 0
        for state in self._states.values():
            if state['status'] != 'inflight':
                continue
            state['status'] = 'retry'
            state['next_attempt_ts'] = current
            count += 1
        return count

    def next_retry_delay(self, *, now: float | None = None) -> float | None:
        current = self._clock() if now is None else float(now)
        delays = [
            max(0.0, float(state['next_attempt_ts']) - current)
            for state in self._states.values()
            if state['status'] in {'pending', 'retry'}
            and state['attempts'] < self.max_attempts
        ]
        return min(delays) if delays else None

    def finalize(self) -> int:
        if self._finalized:
            return self._unresolved
        self._finalized = True
        for state in self._states.values():
            if state['status'] in {'pending', 'retry', 'inflight'}:
                state['status'] = 'unresolved'
                self._unresolved += 1
        return self._unresolved

    def stats(self) -> dict[str, Any]:
        unique = len(self._states)
        accounted = self._resolved + self._failed + self._unresolved
        return {
            'messages': self._messages,
            'unique': unique,
            'duplicates': self._duplicates,
            'resolved': self._resolved,
            'failed': self._failed,
            'unresolved': self._unresolved,
            'accounted': accounted,
            'fully_accounted': accounted == unique,
        }


__all__ = ['PendingHashState']
