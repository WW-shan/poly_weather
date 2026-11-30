#!/usr/bin/env python3
"""Bounded server-order merge for redundant public CLOB market lanes."""
from __future__ import annotations

import hashlib
import json
import math
from collections import OrderedDict, defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

_EVENT_PRIORITY = {
    'book': 0,
    'tick_size_change': 1,
    'price_change': 2,
    'last_trade_price': 3,
    'error': 4,
}


class LaneMergeError(ValueError):
    """A lane frame cannot be merged without losing causal information."""


class LateLaneEventError(LaneMergeError):
    """A unique lane frame arrived older than the emitted server watermark."""


def _canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _decimal_text(value: Any, *, field: str) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise LaneMergeError(f'invalid {field}') from exc
    if not number.is_finite():
        raise LaneMergeError(f'invalid {field}')
    if number == 0:
        return '0'
    return format(number.normalize(), 'f')


def _timestamp_ms(item: dict[str, Any], received_ts: float) -> int:
    raw = item.get('timestamp')
    if raw in (None, ''):
        return int(float(received_ts) * 1000)
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise LaneMergeError('invalid event timestamp') from exc
    if not value.is_finite() or value < 0:
        raise LaneMergeError('invalid event timestamp')
    return int(value)


def _book_identity(item: dict[str, Any], timestamp_ms: int) -> dict[str, Any]:
    def levels(side: str) -> list[list[str]]:
        rows = item.get(side)
        if not isinstance(rows, list):
            raise LaneMergeError(f'book lacks {side}')
        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                raise LaneMergeError(f'invalid {side} level')
            normalized.append([
                _decimal_text(row.get('price'), field=f'{side} price'),
                _decimal_text(row.get('size'), field=f'{side} size'),
            ])
        return sorted(normalized)

    return {
        'event_type': 'book',
        'asset_id': str(item.get('asset_id') or ''),
        'market': str(item.get('market') or item.get('condition_id') or ''),
        'timestamp': timestamp_ms,
        'hash': str(item.get('hash') or ''),
        'tick_size': (
            _decimal_text(item.get('tick_size'), field='tick_size')
            if item.get('tick_size') not in (None, '') else ''),
        'min_order_size': (
            _decimal_text(item.get('min_order_size'), field='min_order_size')
            if item.get('min_order_size') not in (None, '') else ''),
        'bids': levels('bids'),
        'asks': levels('asks'),
    }


def _price_change_identity(
        item: dict[str, Any], timestamp_ms: int) -> dict[str, Any]:
    rows = item.get('price_changes')
    if not isinstance(rows, list) or not rows:
        raise LaneMergeError('price_change lacks price_changes')
    changes = []
    for row in rows:
        if not isinstance(row, dict):
            raise LaneMergeError('invalid price change')
        changes.append({
            'asset_id': str(row.get('asset_id') or ''),
            'side': str(row.get('side') or '').upper(),
            'price': _decimal_text(row.get('price'), field='price'),
            'size': _decimal_text(row.get('size'), field='size'),
            'hash': str(row.get('hash') or ''),
        })
    changes.sort(key=_canonical)
    return {
        'event_type': 'price_change',
        'market': str(item.get('market') or ''),
        'timestamp': timestamp_ms,
        'price_changes': changes,
    }


def normalize_event_identity(
        item: dict[str, Any], *, received_ts: float) -> tuple[str, int, int]:
    """Return a server identity, timestamp and deterministic event priority."""
    if not isinstance(item, dict):
        raise LaneMergeError('lane event must be an object')
    event_type = str(item.get('event_type') or '').strip().lower()
    if not event_type:
        raise LaneMergeError('lane event lacks event_type')
    timestamp_ms = _timestamp_ms(item, received_ts)
    if event_type == 'book':
        normalized = _book_identity(item, timestamp_ms)
        if not normalized['asset_id'] or not normalized['market']:
            raise LaneMergeError('book lacks asset_id or market')
    elif event_type == 'price_change':
        normalized = _price_change_identity(item, timestamp_ms)
        if not normalized['market']:
            raise LaneMergeError('price_change lacks market')
    elif event_type == 'tick_size_change':
        normalized = {
            'event_type': event_type,
            'asset_id': str(item.get('asset_id') or ''),
            'market': str(item.get('market') or ''),
            'timestamp': timestamp_ms,
            'old_tick_size': _decimal_text(
                item.get('old_tick_size'), field='old_tick_size'),
            'new_tick_size': _decimal_text(
                item.get('new_tick_size'), field='new_tick_size'),
        }
        if not normalized['asset_id']:
            raise LaneMergeError('tick_size_change lacks asset_id')
    elif event_type == 'last_trade_price':
        normalized = dict(item)
        normalized['event_type'] = event_type
        normalized['timestamp'] = timestamp_ms
        if not str(normalized.get('asset_id') or ''):
            raise LaneMergeError('last_trade_price lacks asset_id')
    else:
        normalized = dict(item)
        normalized['event_type'] = event_type
        normalized['timestamp'] = timestamp_ms
    payload = _canonical(normalized).encode('utf-8')
    fingerprint = hashlib.sha256(payload).hexdigest()
    return fingerprint, timestamp_ms, int(_EVENT_PRIORITY.get(event_type, 5))


class LaneEventMerger:
    """Merge duplicate lane frames without dropping unique server evidence."""

    def __init__(
            self,
            *,
            clock: Callable[[], float],
            reorder_seconds: float = 5.0,
            seen_ttl_seconds: float = 300.0,
            max_pending: int = 100_000,
            max_seen: int = 1_000_000,
            enforce_server_order: bool = True,
            max_server_regression_ms: int = 0,
    ) -> None:
        if not callable(clock):
            raise TypeError('clock must be callable')
        if not math.isfinite(float(reorder_seconds)) or reorder_seconds < 0:
            raise ValueError('reorder_seconds must be finite and non-negative')
        if not math.isfinite(float(seen_ttl_seconds)) or seen_ttl_seconds < 0:
            raise ValueError('seen_ttl_seconds must be finite and non-negative')
        if int(max_pending) <= 0 or int(max_seen) <= 0:
            raise ValueError('max_pending and max_seen must be positive')
        if int(max_server_regression_ms) < 0:
            raise ValueError('max_server_regression_ms must be non-negative')
        self.clock = clock
        self.reorder_seconds = float(reorder_seconds)
        self.seen_ttl_seconds = float(seen_ttl_seconds)
        self.max_pending = int(max_pending)
        self.max_seen = int(max_seen)
        self.enforce_server_order = bool(enforce_server_order)
        self.max_server_regression_ms = int(max_server_regression_ms)
        self._pending: dict[int, list[dict[str, Any]]] = defaultdict(list)
        self._pending_keys: dict[int, set[str]] = defaultdict(set)
        self._pending_total = 0
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._watermarks: dict[int, int] = {}
        self._active_lanes: dict[int, set[int]] = {}
        self._lane_latest_ts: dict[int, dict[int, int]] = {}
        self.duplicates = 0
        self.emitted = 0

    def set_active_lanes(self, shard: int, lane_ids: set[int] | list[int]) -> None:
        """Set the lanes whose server timeline bounds safe emission."""
        shard = int(shard)
        lanes = {int(lane) for lane in lane_ids}
        if any(lane < 0 for lane in lanes):
            raise LaneMergeError('lane ids must be non-negative')
        self._active_lanes[shard] = lanes

    def _expire_seen(self, now: float) -> None:
        while self._seen:
            fingerprint, seen_at = next(iter(self._seen.items()))
            if now - seen_at <= self.seen_ttl_seconds:
                break
            self._seen.popitem(last=False)

    def submit(
            self,
            shard: int,
            item: dict[str, Any],
            *,
            lane_id: int,
            received_ts: float,
    ) -> bool:
        shard = int(shard)
        lane_id = int(lane_id)
        received = float(received_ts)
        if not math.isfinite(received):
            raise LaneMergeError('received_ts must be finite')
        fingerprint, timestamp_ms, priority = normalize_event_identity(
            item, received_ts=received)
        lane_latest = self._lane_latest_ts.setdefault(shard, {})
        lane_latest[lane_id] = max(
            int(timestamp_ms), int(lane_latest.get(lane_id, timestamp_ms)))
        now = float(self.clock())
        self._expire_seen(now)
        if (fingerprint in self._pending_keys[shard]
                or fingerprint in self._seen):
            self.duplicates += 1
            return False
        if len(self._pending[shard]) >= self.max_pending:
            raise OverflowError(
                f'lane merge pending queue overflow for shard {shard}')
        self._pending[shard].append({
            'fingerprint': fingerprint,
            'timestamp_ms': timestamp_ms,
            'priority': priority,
            'item': item,
            'first_received_ts': received,
            'lane_id': lane_id,
            'lanes': [lane_id],
        })
        self._pending_keys[shard].add(fingerprint)
        self._pending_total += 1
        return True

    def drain(self, shard: int, *, force: bool = False) -> list[dict[str, Any]]:
        shard = int(shard)
        now = float(self.clock())
        self._expire_seen(now)
        bucket = self._pending.get(shard, [])
        if not bucket:
            return []
        eligible = [
            row for row in bucket
            if force or now >= row['first_received_ts'] + self.reorder_seconds
        ]
        if eligible and self.enforce_server_order and not force:
            active_lanes = self._active_lanes.get(shard)
            if active_lanes:
                lane_latest = self._lane_latest_ts.get(shard, {})
                if any(lane not in lane_latest for lane in active_lanes):
                    return []
                server_barrier = min(
                    int(lane_latest[lane]) for lane in active_lanes)
                server_frontier = (
                    server_barrier - self.max_server_regression_ms)
                eligible = [
                    row for row in eligible
                    if int(row['timestamp_ms']) <= server_frontier]
        if not eligible:
            return []
        watermark = self._watermarks.get(shard)
        if watermark is not None and self.enforce_server_order:
            late = [
                row for row in eligible
                if int(row['timestamp_ms']) < int(watermark)
            ]
            if late:
                earliest = min(
                    late, key=lambda row: int(row['timestamp_ms']))
                raise LateLaneEventError(
                    'unique lane event is older than the emitted shard '
                    f"watermark: server_ts={earliest['timestamp_ms']} "
                    f"watermark={watermark} "
                    'event_type='
                    f"{str(earliest['item'].get('event_type') or '')} "
                    f"lanes={list(earliest.get('lanes') or [])}")
        eligible.sort(key=lambda row: (
            int(row['timestamp_ms']), int(row['priority']),
            str(row['fingerprint'])))
        emitted_ids = {id(row) for row in eligible}
        self._pending[shard] = [
            row for row in bucket if id(row) not in emitted_ids]
        for row in eligible:
            self._pending_keys[shard].discard(row['fingerprint'])
            self._seen[row['fingerprint']] = now
            self._seen.move_to_end(row['fingerprint'])
            while len(self._seen) > self.max_seen:
                self._seen.popitem(last=False)
        self._pending_total -= len(eligible)
        self.emitted += len(eligible)
        maximum = max(int(row['timestamp_ms']) for row in eligible)
        self._watermarks[shard] = max(
            maximum, int(watermark) if watermark is not None else maximum)
        return [
            {
                'item': row['item'],
                'first_received_ts': row['first_received_ts'],
                'lanes': list(row['lanes']),
            }
            for row in eligible
        ]

    def discard(self, shard: int) -> int:
        """Drop queued frames when their logical generation is invalidated."""
        shard = int(shard)
        bucket = self._pending.pop(shard, [])
        self._pending_keys.pop(shard, None)
        self._active_lanes.pop(shard, None)
        self._lane_latest_ts.pop(shard, None)
        count = len(bucket)
        self._pending_total -= count
        return count

    def pending(self, shard: int) -> int:
        return len(self._pending.get(int(shard), []))

    def pending_total(self) -> int:
        return int(self._pending_total)

    @property
    def seen_size(self) -> int:
        return len(self._seen)


__all__ = [
    'LaneEventMerger', 'LaneMergeError', 'LateLaneEventError',
    'normalize_event_identity',
]
