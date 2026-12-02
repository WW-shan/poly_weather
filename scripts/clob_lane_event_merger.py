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

    def __init__(
            self,
            message: str,
            *,
            shard: int | None = None,
            lane_id: int | None = None,
            tokens: tuple[str, ...] = (),
            server_ts: int | None = None,
            watermark: int | None = None,
            event_type: str | None = None,
    ) -> None:
        super().__init__(message)
        self.shard = int(shard) if shard is not None else None
        self.lane_id = int(lane_id) if lane_id is not None else None
        self.tokens = tuple(str(token) for token in tokens if token)
        self.server_ts = int(server_ts) if server_ts is not None else None
        self.watermark = int(watermark) if watermark is not None else None
        self.event_type = event_type


class BarrierStalledError(LaneMergeError):
    """An active peer lane stopped advancing while it still blocks emission."""

    def __init__(
            self,
            message: str,
            *,
            shard: int,
            lane_id: int,
            server_ts: int,
            blocked_server_ts: int,
    ) -> None:
        super().__init__(message)
        self.shard = int(shard)
        self.lane_id = int(lane_id)
        self.server_ts = int(server_ts)
        self.blocked_server_ts = int(blocked_server_ts)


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
            barrier_stall_seconds: float = 30.0,
    ) -> None:
        if not callable(clock):
            raise TypeError('clock must be callable')
        if not math.isfinite(float(reorder_seconds)) or reorder_seconds < 0:
            raise ValueError('reorder_seconds must be finite and non-negative')
        if not math.isfinite(float(seen_ttl_seconds)) or seen_ttl_seconds < 0:
            raise ValueError('seen_ttl_seconds must be finite and non-negative')
        if int(max_pending) <= 0 or int(max_seen) <= 0:
            raise ValueError('max_pending and max_seen must be positive')
        if (not math.isfinite(float(barrier_stall_seconds))
                or float(barrier_stall_seconds) < 0):
            raise ValueError('barrier_stall_seconds must be finite and non-negative')
        self.clock = clock
        self.reorder_seconds = float(reorder_seconds)
        self.seen_ttl_seconds = float(seen_ttl_seconds)
        self.max_pending = int(max_pending)
        self.max_seen = int(max_seen)
        self.enforce_server_order = bool(enforce_server_order)
        self.barrier_stall_seconds = float(barrier_stall_seconds)
        self._pending: dict[int, list[dict[str, Any]]] = defaultdict(list)
        self._pending_keys: dict[int, set[str]] = defaultdict(set)
        self._pending_total = 0
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._token_watermarks: dict[int, dict[str, int]] = defaultdict(dict)
        self._active_lanes: dict[int, set[int]] = {}
        self._lane_latest_ts: dict[int, dict[int, int]] = {}
        self._lane_last_advanced_at: dict[int, dict[int, float]] = defaultdict(dict)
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

    @staticmethod
    def _event_tokens(item: dict[str, Any]) -> tuple[str, ...]:
        """Return the token books whose causal state this frame can mutate."""
        event_type = str(item.get('event_type') or '').strip().lower()
        if event_type not in {'price_change', 'tick_size_change'}:
            # Trade prints and server errors are observations, not depth
            # mutations.  Full books may legitimately arrive after a newer
            # delta and are handed to BookCache's stale-snapshot reconciler.
            return ()
        if event_type == 'price_change':
            rows = item.get('price_changes')
            if isinstance(rows, list):
                return tuple(sorted({
                    str(row.get('asset_id'))
                    for row in rows
                    if isinstance(row, dict) and row.get('asset_id')
                }))
            return ()
        token = item.get('asset_id', item.get('token_id'))
        return (str(token),) if token else ()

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
        now = float(self.clock())
        timestamp_ms = int(timestamp_ms)
        lane_latest = self._lane_latest_ts.setdefault(shard, {})
        prior_latest = lane_latest.get(lane_id)
        if prior_latest is None or timestamp_ms > int(prior_latest):
            lane_latest[lane_id] = timestamp_ms
            self._lane_last_advanced_at[shard][lane_id] = now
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
            'tokens': self._event_tokens(item),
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
                blocked = [
                    row for row in eligible
                    if int(row['timestamp_ms']) > server_barrier]
                if len(active_lanes) > 1 and blocked:
                    advanced = self._lane_last_advanced_at.get(shard, {})
                    max_latest = max(
                        int(lane_latest[lane]) for lane in active_lanes)
                    stall_ms = int(self.barrier_stall_seconds * 1000.0)
                    stalled = [
                        lane for lane in active_lanes
                        if int(lane_latest[lane]) < max_latest
                        and (
                            max_latest - int(lane_latest[lane]) >= stall_ms
                            or now - float(advanced.get(lane, now))
                            >= self.barrier_stall_seconds)]
                    if stalled:
                        lagging_lane = min(
                            stalled,
                            key=lambda lane: (
                                float(advanced.get(lane, now)), int(lane)))
                        blocked_server_ts = max(
                            int(row['timestamp_ms']) for row in blocked)
                        raise BarrierStalledError(
                            'active-lane barrier stalled: '
                            f'shard={shard} lane={lagging_lane} '
                            f'server_ts={server_barrier} '
                            f'blocked_server_ts={blocked_server_ts}',
                            shard=shard,
                            lane_id=lagging_lane,
                            server_ts=server_barrier,
                            blocked_server_ts=blocked_server_ts,
                        )
                eligible = [
                    row for row in eligible
                    if int(row['timestamp_ms']) <= server_barrier]
        if not eligible:
            return []
        token_watermarks = self._token_watermarks[shard]
        if self.enforce_server_order:
            late = []
            for row in eligible:
                for token in row['tokens']:
                    watermark = token_watermarks.get(token)
                    if (watermark is not None
                            and int(row['timestamp_ms']) < int(watermark)):
                        late.append((row, token, int(watermark)))
                        break
            if late:
                earliest, token, watermark = min(
                    late,
                    key=lambda value: (
                        int(value[0]['timestamp_ms']), value[1]))
                lanes = list(earliest.get('lanes') or [])
                raise LateLaneEventError(
                    'unique lane event is older than the emitted token '
                    f"watermark: server_ts={earliest['timestamp_ms']} "
                    f"watermark={watermark} token={token} "
                    'event_type='
                    f"{str(earliest['item'].get('event_type') or '')} "
                    f"lanes={lanes}",
                    shard=shard,
                    lane_id=(int(lanes[0]) if lanes else None),
                    tokens=tuple(earliest.get('tokens') or ()),
                    server_ts=int(earliest['timestamp_ms']),
                    watermark=int(watermark),
                    event_type=str(
                        earliest['item'].get('event_type') or ''),
                )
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
            if self.enforce_server_order:
                for token in row['tokens']:
                    token_watermarks[token] = max(
                        int(token_watermarks.get(token, 0)),
                        int(row['timestamp_ms']))
        self._pending_total -= len(eligible)
        self.emitted += len(eligible)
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

    def discard_lane(self, shard: int, lane_id: int) -> int:
        """Drop pending evidence from one lagging lane before recycling it.

        The caller must invalidate every affected token and restore it from an
        authoritative full book.  The other lane and all emitted watermarks
        remain intact, so no causal state is rewound or relabelled.
        """
        shard = int(shard)
        lane_id = int(lane_id)
        bucket = self._pending.get(shard, [])
        if not bucket:
            return 0
        keep = [
            row for row in bucket
            if int(row.get('lane_id', -1)) != lane_id]
        removed = len(bucket) - len(keep)
        if not removed:
            return 0
        removed_keys = {
            row['fingerprint'] for row in bucket
            if int(row.get('lane_id', -1)) == lane_id}
        self._pending_keys[shard].difference_update(removed_keys)
        self._pending_total -= removed
        if keep:
            self._pending[shard] = keep
        else:
            self._pending.pop(shard, None)
            self._pending_keys.pop(shard, None)
        return removed

    def pending(self, shard: int) -> int:
        return len(self._pending.get(int(shard), []))

    def pending_total(self) -> int:
        return int(self._pending_total)

    @property
    def seen_size(self) -> int:
        return len(self._seen)


__all__ = [
    'BarrierStalledError', 'LaneEventMerger', 'LaneMergeError',
    'LateLaneEventError', 'normalize_event_identity',
]
