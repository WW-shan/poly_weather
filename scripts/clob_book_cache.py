#!/usr/bin/env python3
"""Bounded in-memory CLOB level-2 order-book cache.

The cache consumes public market-channel ``book`` and ``price_change`` payloads.
It is deliberately conservative around reconnects: a shard generation change
invalidates every book in that shard, and stale-generation messages are rejected.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

DEFAULT_TICK = Decimal('0.01')
MAX_CAUSAL_SERVER_REGRESSION_MS = 1000


def _asset_id(payload: dict[str, Any]) -> str | None:
    value = payload.get('asset_id', payload.get('token_id'))
    if value is None:
        return None
    token = str(value)
    return token or None


def _decimal(value: Any, *, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid {field}')
    return number


def _price(value: Any) -> Decimal:
    number = _decimal(value, field='price')
    if number < 0 or number > 1:
        raise ValueError('level price must be within [0, 1]')
    return number


def _size(value: Any) -> Decimal:
    number = _decimal(value, field='size')
    if number < 0:
        raise ValueError('level size must be non-negative')
    return number


@dataclass(frozen=True)
class BookApplyResult:
    applied: bool
    reason: str | None = None
    skipped_stale: bool = False


def _timestamp_ms(value: Any) -> int:
    if value is None or value == '':
        raise ValueError('timestamp is required')
    try:
        number = int(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError('timestamp must be integer milliseconds') from exc
    if number <= 0:
        raise ValueError('timestamp must be positive')
    return number


def _decimal_str(value: Decimal) -> str:
    if value == 0:
        return '0'
    return format(value.normalize(), 'f')


def _fee_schedule(value: Any) -> dict[str, Any]:
    """Validate a point-in-time fee schedule retained with the token."""
    if not isinstance(value, dict):
        raise ValueError('fee schedule must be an object')
    schedule = dict(value)
    rate = _decimal(schedule.get('rate'), field='fee schedule rate')
    exponent = _decimal(schedule.get('exponent'), field='fee schedule exponent')
    if rate < 0 or rate > 1:
        raise ValueError('fee schedule rate must be within [0, 1]')
    if exponent < 0 or exponent > 16 or exponent != int(exponent):
        raise ValueError('fee schedule exponent must be a non-negative integer')
    taker_only = schedule.get('takerOnly', schedule.get('taker_only'))
    if not isinstance(taker_only, bool):
        raise ValueError('fee schedule takerOnly must be boolean')
    rebate = schedule.get('rebateRate', schedule.get('rebate_rate'))
    if rebate is not None:
        rebate = _decimal(rebate, field='fee schedule rebateRate')
        if rebate < 0 or rebate > 1:
            raise ValueError('fee schedule rebateRate must be within [0, 1]')
        schedule['rebateRate'] = float(rebate)
    schedule.update({
        'rate': float(rate),
        'exponent': int(exponent),
        'takerOnly': taker_only,
    })
    return schedule


def _levels(raw: Any, *, side: str) -> dict[Decimal, Decimal]:
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise ValueError(f'{side} levels must be a list')
    out: dict[Decimal, Decimal] = {}
    for level in raw:
        if not isinstance(level, dict):
            raise ValueError('level must be an object')
        price = _price(level.get('price'))
        size = _size(level.get('size'))
        if price in out:
            raise ValueError(f'duplicate level price {_decimal_str(price)}')
        if size > 0:
            out[price] = size
    return out


def _ordered_levels(levels: dict[Decimal, Decimal], *, descending: bool,
                    limit: int | None) -> list[dict[str, str]]:
    ordered = sorted(levels.items(), key=lambda item: item[0], reverse=descending)
    if limit is not None:
        ordered = ordered[:max(1, int(limit))]
    return [
        {'price': _decimal_str(price), 'size': _decimal_str(size)}
        for price, size in ordered
    ]


def _changes_are_idempotent(
        state: dict[str, Any], changes: list[dict[str, Any]]) -> bool:
    """Return whether a price-change batch cannot change the book state."""
    if not state.get('ready'):
        return False
    for change in changes:
        levels = (
            state['asks'] if change['side'] == 'SELL' else state['bids'])
        current = levels.get(change['price'])
        if change['size'] == 0:
            if current is not None:
                return False
        elif current != change['size']:
            return False
    return bool(changes)


class BookCache:
    """Per-token L2 book state with generation-aware buffering."""

    def __init__(self, *, max_buffered_events_per_token: int = 1_000,
                 max_buffered_events_total: int = 100_000,
                 max_delta_history_per_token: int = 128) -> None:
        if int(max_buffered_events_per_token) <= 0:
            raise ValueError('max_buffered_events_per_token must be positive')
        if int(max_buffered_events_total) <= 0:
            raise ValueError('max_buffered_events_total must be positive')
        if int(max_delta_history_per_token) <= 0:
            raise ValueError('max_delta_history_per_token must be positive')
        self._max_buffer = int(max_buffered_events_per_token)
        self._max_total_buffer = int(max_buffered_events_total)
        self._max_delta_history = int(max_delta_history_per_token)
        self._token_shard: dict[str, int] = {}
        self._shard_generation: dict[int, int] = {}
        self._states: dict[str, dict[str, Any]] = {}
        self._buffers: dict[str, deque[int]] = {}
        self._delta_history: dict[str, deque[dict[str, Any]]] = {}
        self._delta_history_truncated: dict[str, bool] = {}
        self._buffer_order: OrderedDict[int, tuple[str, dict[str, Any]]] = OrderedDict()
        self._buffer_seq = 0
        self._buffer_total = 0
        self._buffer_drops = 0
        self._buffer_total_drops = 0
        self._stale_changes = 0
        self._superseded_deltas = 0
        self._server_time_regressions = 0
        self._large_server_time_regressions = 0
        self._rejected_large_server_updates = 0
        self._invalidations = 0
        self._integrity_epoch = 0
        self._reconciled_stale_snapshots = 0

    def register_tokens(self, tokens: Iterable[str], *, shard: int,
                        generation: int = 1,
                        fee_schedules: dict[str, dict[str, Any]] | None = None) -> None:
        """Register a deterministic set of token IDs in one shard."""
        shard = int(shard)
        generation = int(generation)
        if generation <= 0:
            raise ValueError('generation must be positive')
        current = self._shard_generation.get(shard)
        if current is None:
            self._shard_generation[shard] = generation
        elif generation > current:
            self._shard_generation[shard] = generation
            self._invalidate_states_in_shard(shard, reason='generation advanced')
        validated_schedules: dict[str, dict[str, Any]] = {}
        if fee_schedules is not None:
            if not isinstance(fee_schedules, dict):
                raise ValueError('fee_schedules must be an object')
            for raw_token, raw_schedule in fee_schedules.items():
                validated_schedules[str(raw_token)] = _fee_schedule(raw_schedule)

        for raw in tokens:
            token = str(raw)
            if not token:
                raise ValueError('token must be non-empty')
            existing = self._token_shard.get(token)
            if existing is not None and existing != shard:
                raise ValueError(f'token {token} already belongs to shard {existing}')
            self._token_shard[token] = shard
            if token not in self._states:
                self._states[token] = self._blank_state(token, shard, generation)
                self._buffers[token] = deque()
                self._delta_history[token] = deque()
                self._delta_history_truncated[token] = False
            if token in validated_schedules:
                self._states[token].update({
                    'fee_schedule': dict(validated_schedules[token]),
                    'fee_schedule_source': 'registered_point_in_time',
                })

    def _blank_state(self, token: str, shard: int, generation: int) -> dict[str, Any]:
        return {
            'asset_id': token,
            'condition_id': None,
            'shard': shard,
            'generation': generation,
            'tick_size': DEFAULT_TICK,
            'min_order_size': Decimal('0'),
            'bids': {},
            'asks': {},
            'book_timestamp_ms': None,
            'book_hash': None,
            'last_update_ts_ms': None,
            'last_adjacent_server_ts_ms': None,
            'last_applied_server_ts_ms': None,
            'received_ts': None,
            'last_received_ts': None,
            'last_applied_received_ts': None,
            'server_time_regressions': 0,
            'version': 0,
            'ready': False,
            'error_reason': 'initial book not received',
            'repair_required': False,
            'buffered_applied': 0,
            'buffered_skipped': 0,
            'buffer_drops': 0,
            'buffer_total_cap_drops': 0,
            'synthetic': False,
            'proof': None,
            'fee_schedule': None,
            'fee_schedule_source': None,
        }

    def shard_generation(self, shard: int) -> int:
        return int(self._shard_generation.get(int(shard), 0))

    def buffered_count(self, token: str) -> int:
        return len(self._buffers.get(str(token), ()))

    def _clear_buffer(self, token: str) -> None:
        buffer = self._buffers.get(str(token))
        if buffer:
            for seq in buffer:
                self._buffer_order.pop(seq, None)
            self._buffer_total -= len(buffer)
            buffer.clear()

    def _clear_delta_history(self, token: str) -> None:
        history = self._delta_history.get(str(token))
        if history is not None:
            history.clear()
        self._delta_history_truncated[str(token)] = False

    def _record_delta_history(
            self, state: dict[str, Any], changes: list[dict[str, Any]], *,
            timestamp_ms: int | None, received_ts: float | None) -> None:
        if timestamp_ms is None:
            return
        token = str(state['asset_id'])
        history = self._delta_history.setdefault(token, deque())
        if len(history) >= self._max_delta_history:
            history.popleft()
            self._delta_history_truncated[token] = True
        history.append({
            'timestamp_ms': int(timestamp_ms),
            'received_ts': received_ts,
            'changes': changes,
        })

    def _reconciles_stale_book(
            self, state: dict[str, Any], *, bids: dict[Decimal, Decimal],
            asks: dict[Decimal, Decimal], book_ts: int, tick: Decimal,
            min_size: Decimal) -> bool:
        """Prove a late full book can be folded into the applied delta chain.

        A live snapshot at ``t`` can arrive after deltas for ``t + a few ms``.
        If the snapshot plus every retained applied delta newer than ``t``
        reproduces the current aggregate exactly, the snapshot is an auditable
        no-op.  If history is truncated before covering ``t`` or any unmatched
        level remains, the conservative stale-snapshot anomaly is preserved.
        """
        if not state.get('ready'):
            return False
        if (state.get('tick_size') != tick
                or state.get('min_order_size') != min_size):
            return False
        token = str(state['asset_id'])
        history = self._delta_history.get(token)
        if not history:
            return False
        history_rows = list(history)
        oldest = int(history_rows[0]['timestamp_ms'])
        if self._delta_history_truncated.get(token) and book_ts < oldest:
            return False
        newer = [
            row for row in history_rows
            if int(row['timestamp_ms']) > int(book_ts)
        ]
        if not newer:
            return False
        candidate_bids = dict(bids)
        candidate_asks = dict(asks)
        for row in newer:
            for change in row['changes']:
                levels = (
                    candidate_asks if change['side'] == 'SELL'
                    else candidate_bids)
                if change['size'] == 0:
                    levels.pop(change['price'], None)
                else:
                    levels[change['price']] = change['size']
        return (candidate_bids == state['bids']
                and candidate_asks == state['asks'])

    def _drop_oldest_buffered(self) -> None:
        seq, (token, _row) = next(iter(self._buffer_order.items()))
        del self._buffer_order[seq]
        buffer = self._buffers[token]
        if buffer and buffer[0] == seq:
            buffer.popleft()
        else:  # defensive recovery from an inconsistent stale reference
            buffer.remove(seq)
        self._buffer_total -= 1
        self._buffer_total_drops += 1
        state = self._states.get(token)
        if state is not None:
            state['buffer_total_cap_drops'] = int(
                state.get('buffer_total_cap_drops', 0)) + 1

    def _check_generation(self, shard: int, generation: int | None) -> bool:
        expected = self._shard_generation.get(int(shard))
        if expected is None:
            return False
        if generation is None:
            return True
        return int(generation) == int(expected)

    def _state_for(self, token: str, shard: int | None,
                   generation: int | None) -> dict[str, Any] | None:
        state = self._states.get(token)
        if state is None:
            return None
        if shard is not None and int(shard) != int(state['shard']):
            return None
        actual_shard = int(state['shard'])
        if not self._check_generation(actual_shard, generation):
            return None
        return state

    def _invalidate_states_in_shard(self, shard: int, *, reason: str,
                                    bump_version: bool = True) -> None:
        generation = self._shard_generation[int(shard)]
        for token, state in self._states.items():
            if int(state['shard']) != int(shard):
                continue
            if bump_version:
                state['version'] = int(state['version']) + 1
            state.update({
                'generation': generation,
                'bids': {},
                'asks': {},
                'book_timestamp_ms': None,
                'book_hash': None,
                'last_update_ts_ms': None,
                'last_adjacent_server_ts_ms': None,
                'last_applied_server_ts_ms': None,
                'received_ts': None,
                'last_received_ts': None,
                'last_applied_received_ts': None,
                'ready': False,
                'error_reason': reason,
                'repair_required': False,
                'synthetic': False,
                'proof': None,
            })
            self._clear_buffer(token)
            self._clear_delta_history(token)

    def _invalidate_token(self, token: str, *, reason: str) -> None:
        """Drop one unusable book while retaining its shard registration."""
        state = self._states.get(str(token))
        if state is None:
            return
        state.update({
            'bids': {},
            'asks': {},
            'book_timestamp_ms': None,
            'book_hash': None,
            'last_update_ts_ms': None,
            'last_adjacent_server_ts_ms': None,
            'last_applied_server_ts_ms': None,
            'received_ts': None,
            'last_received_ts': None,
            'last_applied_received_ts': None,
            'ready': False,
            'error_reason': reason,
            'synthetic': False,
            'proof': None,
        })
        state['version'] = int(state['version']) + 1
        state['repair_required'] = True
        self._integrity_epoch += 1
        self._clear_buffer(str(token))
        self._clear_delta_history(str(token))

    def invalidate_token(self, token: str, reason: str) -> bool:
        """Invalidate one book after an ambiguous causal gap.

        The token remains registered so a later authoritative full book can
        restore it.  Callers must not treat the stale aggregate as usable.
        """
        if str(token) not in self._states:
            return False
        self._invalidate_token(str(token), reason=str(reason))
        return True

    def repair_required_tokens(self) -> list[str]:
        return sorted(
            token for token, state in self._states.items()
            if not state.get('ready')
            and state.get('repair_required') is True)

    def invalidate_shard(self, shard: int, reason: str) -> None:
        """Invalidate all books in a shard and advance its generation."""
        shard = int(shard)
        if shard not in self._shard_generation:
            raise KeyError(f'unknown shard {shard}')
        self._shard_generation[shard] = self._shard_generation[shard] + 1
        self._invalidations += 1
        self._integrity_epoch += 1
        self._invalidate_states_in_shard(shard, reason=str(reason), bump_version=True)

    def apply_book_with_reason(
            self, payload: dict[str, Any], *, shard: int | None = None,
            generation: int | None = None,
            received_ts: float | None = None) -> BookApplyResult:
        """Apply a full snapshot and distinguish rejected vs stale-skipped."""
        if not isinstance(payload, dict):
            raise ValueError('book payload must be an object')
        token = _asset_id(payload)
        if token is None:
            raise ValueError('book payload lacks asset_id')
        state = self._state_for(token, shard, generation)
        if state is None:
            return BookApplyResult(
                applied=False,
                reason='unregistered_or_stale_generation')

        bids = _levels(payload.get('bids'), side='bids')
        asks = _levels(payload.get('asks'), side='asks')
        # Initial market-channel books carry ``tick_size``; routine full-book
        # refreshes omit both tick and minimum-order-size metadata.  Absence
        # means "unchanged", not "reset to the global defaults": a token on a
        # 0.001 grid must stay on that grid across every refresh, and a
        # late refresh must remain comparable with its newer deltas.
        raw_tick = payload.get('tick_size')
        if raw_tick in (None, ''):
            tick = _decimal(
                state.get('tick_size', DEFAULT_TICK), field='tick_size')
        else:
            tick = _decimal(raw_tick, field='tick_size')
        if tick <= 0 or tick > 1:
            raise ValueError('tick_size must be within (0, 1]')
        raw_min_size = payload.get('min_order_size')
        if raw_min_size in (None, ''):
            min_size = _decimal(
                state.get('min_order_size', 0), field='min_order_size')
        else:
            min_size = _decimal(raw_min_size, field='min_order_size')
        if min_size < 0:
            raise ValueError('min_order_size must be non-negative')
        book_ts = _timestamp_ms(payload.get('timestamp'))
        previous_adjacent = state.get('last_adjacent_server_ts_ms')
        previous_received = state.get('last_received_ts')
        received_value = float(received_ts) if received_ts is not None else None
        previous_hash = state.get('book_hash')
        previous_bids = state.get('bids')
        previous_asks = state.get('asks')
        if (state.get('ready')
                and previous_bids == bids and previous_asks == asks
                and state.get('tick_size') == tick
                and state.get('min_order_size') == min_size):
            # A full-book snapshot carrying exactly the current aggregate is an
            # idempotent retransmission.  It cannot rewind or otherwise mutate
            # the visible levels, so it must not poison integrity counters.
            # A *newer* identical snapshot still advances the causal server
            # watermark; otherwise an older delta would look current relative
            # to a stale snapshot timestamp.
            previous_book_ts = state.get('book_timestamp_ms')
            if (previous_book_ts is None
                    or book_ts >= int(previous_book_ts)):
                state['book_timestamp_ms'] = book_ts
                state['last_update_ts_ms'] = max(
                    int(state.get('last_update_ts_ms') or 0), book_ts)
                state['last_adjacent_server_ts_ms'] = book_ts
                state['last_applied_server_ts_ms'] = book_ts
                if payload.get('hash'):
                    state['book_hash'] = str(payload.get('hash')).strip()
                state['synthetic'] = bool(payload.get('synthetic'))
                state['proof'] = payload.get('proof')
            if received_value is not None:
                state['last_received_ts'] = max(
                    float(state.get('last_received_ts') or 0.0),
                    received_value)
            return BookApplyResult(applied=True)
        if (received_value is not None and previous_received is not None
                and received_value < float(previous_received)):
            self._stale_changes += 1
            return BookApplyResult(
                applied=False, reason='stale_receive_order',
                skipped_stale=True)
        if previous_adjacent is not None and book_ts < int(previous_adjacent):
            if self._reconciles_stale_book(
                    state, bids=bids, asks=asks, book_ts=book_ts,
                    tick=tick, min_size=min_size):
                if received_value is not None:
                    state['last_received_ts'] = max(
                        float(state.get('last_received_ts') or 0.0),
                        received_value)
                    state['received_ts'] = received_value
                self._reconciled_stale_snapshots += 1
                return BookApplyResult(
                    applied=True, reason='reconciled_stale_snapshot')
            state['server_time_regressions'] = int(
                state.get('server_time_regressions', 0)) + 1
            self._server_time_regressions += 1
            regression = int(previous_adjacent) - book_ts
            if regression > MAX_CAUSAL_SERVER_REGRESSION_MS:
                self._large_server_time_regressions += 1
                self._rejected_large_server_updates += 1
            # A full snapshot can be older than the last applied update when a
            # REST bootstrap overlaps the live WebSocket feed.  It is stale,
            # not evidence that the current aggregate is corrupt.  Skip it and
            # keep the newer book; a receive-order violation or a real stream
            # gap remains the only repair trigger.
            self._stale_changes += 1
            return BookApplyResult(
                applied=False, reason='stale_snapshot', skipped_stale=True)

        if (state.get('ready')
                and previous_bids == bids and previous_asks == asks
                and state.get('book_timestamp_ms') == book_ts
                and state.get('tick_size') == tick
                and state.get('min_order_size') == min_size
                and (not payload.get('hash')
                     or str(payload.get('hash')).strip() == str(previous_hash).strip())):
            # Exact full-book retransmissions are idempotent.  They may repeat
            # many times in a burst; preserve the state/version while
            # retaining the latest receive timestamp.
            if received_value is not None:
                state['last_received_ts'] = received_value
            return BookApplyResult(applied=True)

        # All validation above succeeds before mutating the previous snapshot.
        state.update({
            'condition_id': payload.get('market', payload.get('condition_id')),
            'tick_size': tick,
            'min_order_size': min_size,
            'bids': bids,
            'asks': asks,
            'book_timestamp_ms': book_ts,
            'book_hash': (str(payload.get('hash')).strip()
                          if payload.get('hash') else None),
            'last_update_ts_ms': max(int(previous_adjacent or 0), book_ts),
            'last_adjacent_server_ts_ms': book_ts,
            'last_applied_server_ts_ms': book_ts,
            'received_ts': received_value,
            'last_received_ts': received_value,
            'last_applied_received_ts': received_value,
            'version': int(state['version']) + 1,
            'ready': True,
            'error_reason': None,
            'repair_required': False,
            'synthetic': bool(payload.get('synthetic')),
            'proof': payload.get('proof'),
            'fee_schedule': (
                _fee_schedule(payload['fee_schedule'])
                if payload.get('fee_schedule') is not None
                else state.get('fee_schedule')),
            'fee_schedule_source': (
                'market_book_payload'
                if payload.get('fee_schedule') is not None
                else state.get('fee_schedule_source')),
        })

        seqs = list(self._buffers[token])
        buffered = [self._buffer_order.pop(seq)[1] for seq in seqs]
        self._clear_buffer(token)
        self._clear_delta_history(token)
        applied = skipped = 0
        for row in buffered:
            change_ts = row.get('timestamp_ms')
            if book_ts is not None and change_ts is not None and change_ts <= book_ts:
                skipped += 1
                continue
            # These deltas were received before the initial full book but are
            # newer in exchange time; apply them by timestamp, not by the
            # later full-book receive clock.  Never let a buffered update older
            # than the snapshot's adjacent watermark overwrite that snapshot.
            last_adjacent = state.get('last_adjacent_server_ts_ms')
            if (change_ts is not None and last_adjacent is not None
                    and int(change_ts) < int(last_adjacent)):
                regression = int(last_adjacent) - int(change_ts)
                state['server_time_regressions'] = int(
                    state.get('server_time_regressions', 0)) + 1
                self._server_time_regressions += 1
                if regression > MAX_CAUSAL_SERVER_REGRESSION_MS:
                    self._large_server_time_regressions += 1
                    self._rejected_large_server_updates += 1
                    self._invalidate_token(
                        token,
                        reason='large server-time regression; snapshot required')
                    skipped += 1
                    break
            count = self._apply_changes_to_state(
                state, row['changes'], timestamp_ms=change_ts,
                received_ts=None,
                history_received_ts=row.get('received_ts'))
            if count:
                applied += 1
            else:
                skipped += 1
        state['buffered_applied'] = int(state['buffered_applied']) + applied
        state['buffered_skipped'] = int(state['buffered_skipped']) + skipped
        if applied:
            state['version'] = int(state['version']) + applied
        return BookApplyResult(applied=True)

    def apply_book(self, payload: dict[str, Any], *, shard: int | None = None,
                   generation: int | None = None,
                   received_ts: float | None = None) -> bool:
        """Backward-compatible boolean wrapper for apply_book_with_reason."""
        return self.apply_book_with_reason(
            payload, shard=shard, generation=generation,
            received_ts=received_ts).applied

    def _parse_changes(self, payload: dict[str, Any]) -> tuple[int | None,
                                                               dict[str, list[dict[str, Any]]]]:
        changes = payload.get('price_changes')
        if not isinstance(changes, list) or not changes:
            raise ValueError('price_change payload lacks price_changes')
        event_ts = _timestamp_ms(payload.get('timestamp'))
        grouped: dict[str, list[dict[str, Any]]] = {}
        for raw in changes:
            if not isinstance(raw, dict):
                raise ValueError('price change must be an object')
            token = _asset_id(raw)
            if token is None:
                raise ValueError('price change lacks asset_id')
            side = str(raw.get('side') or '').upper()
            if side not in {'BUY', 'SELL'}:
                raise ValueError('price change side must be BUY or SELL')
            price = _price(raw.get('price'))
            size = _size(raw.get('size'))
            entry = {'side': side, 'price': price, 'size': size}
            if raw.get('hash'):
                entry['hash'] = str(raw['hash']).strip()
            grouped.setdefault(token, []).append(entry)
        return event_ts, grouped

    def _accepts_update(self, state: dict[str, Any], *,
                        timestamp_ms: int | None,
                        received_ts: float | None) -> bool:
        """Use receive order for a live stream, server time only as fallback.

        The exchange can emit updates whose millisecond server timestamps
        regress by a few milliseconds while the websocket still delivers them
        in causal order.  A live cache must apply the received order; rejecting
        those deltas leaves the book on an older aggregate.  When no local
        receive timestamp is available (replay/unit callers), retain the strict
        server-time rule.
        """
        last = state.get('last_adjacent_server_ts_ms')
        last_received = state.get('last_received_ts')
        received = None if received_ts is None else float(received_ts)
        if received is not None and last_received is not None:
            if received < float(last_received):
                return False
            if timestamp_ms is not None and last is not None and timestamp_ms < int(last):
                state['server_time_regressions'] = int(
                    state.get('server_time_regressions', 0)) + 1
                self._server_time_regressions += 1
                regression = int(last) - int(timestamp_ms)
                if regression > MAX_CAUSAL_SERVER_REGRESSION_MS:
                    self._large_server_time_regressions += 1
                    self._rejected_large_server_updates += 1
                # A REST snapshot and the live websocket can overlap.  A delta
                # older than the snapshot's server watermark is stale input,
                # not proof that the snapshot is corrupt.  Never apply it, but
                # keep the authoritative book usable and avoid a repair loop.
                return False
            return True
        return not (timestamp_ms is not None and last is not None
                    and timestamp_ms < int(last))

    def _apply_changes_to_state(self, state: dict[str, Any],
                                changes: list[dict[str, Any]], *,
                                timestamp_ms: int | None,
                                received_ts: float | None = None,
                                already_accepted: bool = False,
                                history_received_ts: float | None = None) -> int:
        if not already_accepted and not self._accepts_update(
                state, timestamp_ms=timestamp_ms, received_ts=received_ts):
            return 0
        applied = 0
        last_hash = None
        for change in changes:
            if change.get('hash'):
                last_hash = change['hash']
            levels = state['asks'] if change['side'] == 'SELL' else state['bids']
            price = change['price']
            size = change['size']
            if size == 0:
                levels.pop(price, None)
            else:
                levels[price] = size
            applied += 1
        if applied and last_hash:
            state['book_hash'] = last_hash
        if applied and timestamp_ms is not None:
            state['last_update_ts_ms'] = max(
                int(state.get('last_update_ts_ms') or 0), int(timestamp_ms))
            state['last_adjacent_server_ts_ms'] = int(timestamp_ms)
            state['last_applied_server_ts_ms'] = timestamp_ms
        if applied:
            if received_ts is not None:
                state['last_received_ts'] = float(received_ts)
                state['last_applied_received_ts'] = float(received_ts)
            state['version'] = int(state['version']) + 1
            self._record_delta_history(
                state, changes, timestamp_ms=timestamp_ms,
                received_ts=(
                    history_received_ts
                    if history_received_ts is not None else received_ts))
        return applied

    def apply_price_change(self, payload: dict[str, Any], *,
                           shard: int | None = None,
                           generation: int | None = None,
                           received_ts: float | None = None) -> int:
        """Apply replacement aggregate sizes; buffer before an initial book."""
        if not isinstance(payload, dict):
            raise ValueError('price_change payload must be an object')
        event_ts, grouped = self._parse_changes(payload)
        total = 0
        for token, changes in grouped.items():
            state = self._state_for(token, shard, generation)
            if state is None:
                continue
            if not state['ready']:
                buffer = self._buffers[token]
                if len(buffer) >= self._max_buffer:
                    seq = buffer.popleft()
                    self._buffer_order.pop(seq, None)
                    self._buffer_total -= 1
                    self._buffer_drops += 1
                    state['buffer_drops'] = int(state['buffer_drops']) + 1
                while self._buffer_total >= self._max_total_buffer:
                    self._drop_oldest_buffered()
                row = {
                    'timestamp_ms': event_ts,
                    'received_ts': float(received_ts) if received_ts is not None else None,
                    'generation': int(state['generation']),
                    'changes': changes,
                }
                self._buffer_seq += 1
                buffer.append(self._buffer_seq)
                self._buffer_order[self._buffer_seq] = (token, row)
                self._buffer_total += 1
                continue
            if _changes_are_idempotent(state, changes):
                # A delayed retransmission may repeat an aggregate level that
                # is already present with the same size.  It is not a state
                # change and must not poison an otherwise clean replay.
                if received_ts is not None:
                    state['last_received_ts'] = max(
                        float(state.get('last_received_ts') or 0.0),
                        float(received_ts))
                continue
            received_value = (
                None if received_ts is None else float(received_ts))
            last_received = state.get('last_received_ts')
            book_ts = state.get('book_timestamp_ms')
            if (event_ts is not None and book_ts is not None
                    and int(event_ts) <= int(book_ts)
                    and not (received_value is not None
                             and last_received is not None
                             and received_value < float(last_received))):
                # A full book at a later server timestamp already covers this
                # delta.  It arrived late in receive order but cannot advance
                # the aggregate; classify it as superseded evidence rather
                # than a stale mutation or a causal gap.
                self._superseded_deltas += 1
                if received_value is not None:
                    state['last_received_ts'] = max(
                        float(state.get('last_received_ts') or 0.0),
                        received_value)
                continue
            if not self._accepts_update(
                    state, timestamp_ms=event_ts, received_ts=received_ts):
                self._stale_changes += 1
                continue
            applied = self._apply_changes_to_state(
                state, changes, timestamp_ms=event_ts, received_ts=received_ts,
                already_accepted=True)
            total += applied
            if not applied:
                self._stale_changes += 1
        return total

    def apply_tick_size_change(
            self, payload: dict[str, Any], *, shard: int | None = None,
            generation: int | None = None,
            received_ts: float | None = None) -> bool:
        """Apply an authoritative tick-grid change to one token.

        The market-channel event uses ``old_tick_size``/``new_tick_size``, not
        the ``tick_size`` field carried by initial books.  Ignoring this event
        leaves subsequent quote pricing on the stale grid.  An older event is
        rejected without mutating the current state.
        """
        if not isinstance(payload, dict):
            raise ValueError('tick size change payload must be an object')
        token = _asset_id(payload)
        if token is None:
            raise ValueError('tick size change lacks asset_id')
        state = self._state_for(token, shard, generation)
        if state is None:
            return False
        new_tick = _decimal(payload.get('new_tick_size'), field='new_tick_size')
        if new_tick <= 0 or new_tick > 1:
            raise ValueError('new_tick_size must be within (0, 1]')
        old_raw = payload.get('old_tick_size')
        if old_raw not in (None, ''):
            old_tick = _decimal(old_raw, field='old_tick_size')
            if old_tick <= 0 or old_tick > 1:
                raise ValueError('old_tick_size must be within (0, 1]')
        event_ts = _timestamp_ms(payload.get('timestamp'))
        last = state.get('last_update_ts_ms')
        last_adjacent = state.get('last_adjacent_server_ts_ms')
        last_received = state.get('last_received_ts')
        received_value = None if received_ts is None else float(received_ts)
        if received_value is not None and last_received is not None:
            if received_value < float(last_received):
                self._stale_changes += 1
                return False
            if (last_adjacent is not None
                    and event_ts < int(last_adjacent)):
                state['server_time_regressions'] = int(
                    state.get('server_time_regressions', 0)) + 1
                self._server_time_regressions += 1
                if int(last_adjacent) - event_ts > MAX_CAUSAL_SERVER_REGRESSION_MS:
                    self._large_server_time_regressions += 1
                    self._rejected_large_server_updates += 1
                # Tick-grid changes can also be delivered late after a newer
                # REST snapshot.  Skip the stale event; the current grid is
                # still usable and must not trigger an unbounded repair loop.
                return False
        elif last is not None and event_ts < int(last):
            self._stale_changes += 1
            return False
        if last_adjacent is not None and event_ts < int(last_adjacent):
            self._stale_changes += 1
            return False
        changed = state['tick_size'] != new_tick
        if changed:
            state['tick_size'] = new_tick
            state['version'] = int(state['version']) + 1
        state['last_update_ts_ms'] = max(int(last or 0), event_ts)
        state['last_adjacent_server_ts_ms'] = event_ts
        state['last_applied_server_ts_ms'] = event_ts
        if received_value is not None:
            state['last_received_ts'] = received_value
            state['last_applied_received_ts'] = received_value
        return changed

    def snapshot(self, token: str, *, top_levels: int | None = 5) -> dict[str, Any] | None:
        state = self._states.get(str(token))
        if state is None:
            return None
        bids = state['bids'] if state['ready'] else {}
        asks = state['asks'] if state['ready'] else {}
        best_bid = max(bids) if bids else None
        best_ask = min(asks) if asks else None
        return {
            'asset_id': str(token),
            'condition_id': state.get('condition_id'),
            'shard': int(state['shard']),
            'generation': int(state['generation']),
            'version': int(state['version']),
            'ready': bool(state['ready']),
            'error_reason': state.get('error_reason'),
            'tick_size': _decimal_str(state['tick_size']),
            'min_order_size': _decimal_str(state['min_order_size']),
            'bids': _ordered_levels(bids, descending=True, limit=top_levels),
            'asks': _ordered_levels(asks, descending=False, limit=top_levels),
            'best_bid': _decimal_str(best_bid) if best_bid is not None else None,
            'best_ask': _decimal_str(best_ask) if best_ask is not None else None,
            'best_bid_size': (
                _decimal_str(bids[best_bid]) if best_bid is not None else None),
            'best_ask_size': (
                _decimal_str(asks[best_ask]) if best_ask is not None else None),
            'book_timestamp_ms': state.get('book_timestamp_ms'),
            'book_hash': state.get('book_hash'),
            'synthetic': bool(state.get('synthetic')),
            'proof': state.get('proof'),
            'fee_schedule': (
                dict(state['fee_schedule'])
                if isinstance(state.get('fee_schedule'), dict) else None),
            'fee_schedule_source': state.get('fee_schedule_source'),
            'last_update_ts_ms': state.get('last_update_ts_ms'),
            'last_applied_server_ts_ms': state.get('last_applied_server_ts_ms'),
            'received_ts': state.get('received_ts'),
            'last_received_ts': state.get('last_received_ts'),
            'last_applied_received_ts': state.get('last_applied_received_ts'),
            'buffered_pending': len(self._buffers.get(str(token), ())),
            'buffered_applied': int(state.get('buffered_applied', 0)),
            'buffered_skipped': int(state.get('buffered_skipped', 0)),
            'buffer_drops': int(state.get('buffer_drops', 0)),
            'buffer_total_cap_drops': int(state.get('buffer_total_cap_drops', 0)),
            'top_levels': ('all' if top_levels is None else int(top_levels)),
        }

    def snapshot_full_depth(self, token: str) -> dict[str, Any] | None:
        """Return every retained level for execution, not a display prefix.

        The L2 cache already stores the complete aggregated side maps.  A
        five-level display snapshot is sufficient for monitoring but cannot
        prove that a five-share FOK has no deeper executable liquidity, so the
        paper-copy path must request this explicit full-depth form.
        """
        return self.snapshot(token, top_levels=None)

    def ready_tokens(self, shard: int | None = None) -> list[str]:
        tokens = [
            token for token, state in self._states.items()
            if state['ready'] and (shard is None or int(state['shard']) == int(shard))
        ]
        return sorted(tokens)

    def stats(self) -> dict[str, Any]:
        return {
            'registered_tokens': len(self._states),
            'ready_tokens': len(self.ready_tokens()),
            'shards': len(self._shard_generation),
            'shard_generations': {
                str(shard): int(gen) for shard, gen in sorted(self._shard_generation.items())
            },
            'buffer_pending_total': self._buffer_total,
            'buffer_order_entries': len(self._buffer_order),
            'buffer_drops': self._buffer_drops + self._buffer_total_drops,
            'buffer_token_cap_drops': self._buffer_drops,
            'buffer_total_cap_drops': self._buffer_total_drops,
            'max_buffered_events_per_token': self._max_buffer,
            'max_buffered_events_total': self._max_total_buffer,
            'stale_changes': self._stale_changes,
            'superseded_deltas': self._superseded_deltas,
            'server_time_regressions': self._server_time_regressions,
            'large_server_time_regressions': self._large_server_time_regressions,
            'rejected_large_server_updates': self._rejected_large_server_updates,
            'repair_required_tokens': len(self.repair_required_tokens()),
            'invalidations': self._invalidations,
            'integrity_epoch': self._integrity_epoch,
            'reconciled_stale_snapshots': self._reconciled_stale_snapshots,
            'max_delta_history_per_token': self._max_delta_history,
            'delta_history_total': sum(
                len(history) for history in self._delta_history.values()),
        }


__all__ = ['BookApplyResult', 'BookCache', 'DEFAULT_TICK']
