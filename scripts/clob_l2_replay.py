#!/usr/bin/env python3
"""Deterministic, gap-aware replay of the public CLOB market channel.

The collector writes raw ``book``, ``price_change``, ``book_empty``,
``tick_size_change`` and session/status events.  This module reconstructs the
visible L2 book without reading the private CLOB cache.  It is intentionally
conservative:

* a delta before a full book is a gap, not an invented book;
* a session change invalidates prior books until a new full book arrives;
* a disconnect invalidates the affected shard;
* malformed or out-of-order events are counted rather than silently applied.

The replay is useful for checking depth and public fills.  It does not prove a
particular own order's queue position or maker/taker role; those require an
authenticated user stream.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict, deque
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

MAX_CAUSAL_SERVER_REGRESSION_MS = 1000


def _utc(value: float | int | None) -> str | None:
    if value is None:
        return None
    try:
        return dt.datetime.fromtimestamp(float(value), dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError, OverflowError, OSError):
        return None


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


def _levels(raw: Any) -> dict[Decimal, Decimal]:
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise ValueError('levels must be a list')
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


def _ordered(levels: dict[Decimal, Decimal], *, descending: bool,
             limit: int | None = None) -> list[dict[str, str]]:
    rows = sorted(levels.items(), key=lambda item: item[0], reverse=descending)
    if limit is not None:
        rows = rows[:max(0, int(limit))]
    return [{'price': _decimal_str(price), 'size': _decimal_str(size)}
            for price, size in rows]


def _changes_are_idempotent(
        state: dict[str, Any], changes: list[dict[str, Any]]) -> bool:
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


def _asset_id(payload: dict[str, Any]) -> str | None:
    value = payload.get('asset_id', payload.get('token_id'))
    if value is None:
        return None
    token = str(value)
    return token or None


class L2Replay:
    """Replay one or more raw L2 event files into visible book states."""

    def __init__(self, *, max_pending_per_token: int = 256,
                 max_total_pending: int = 100_000,
                 max_delta_history_per_token: int = 128,
                 manifest_root: str | Path | None = None) -> None:
        if int(max_pending_per_token) <= 0:
            raise ValueError('max_pending_per_token must be positive')
        if int(max_total_pending) <= 0:
            raise ValueError('max_total_pending must be positive')
        if int(max_delta_history_per_token) <= 0:
            raise ValueError('max_delta_history_per_token must be positive')
        self.max_pending_per_token = int(max_pending_per_token)
        self.max_total_pending = int(max_total_pending)
        self.max_delta_history_per_token = int(max_delta_history_per_token)
        self.manifest_root = (
            Path(manifest_root).resolve() if manifest_root is not None else None)
        self._pending_total = 0
        self.states: dict[str, dict[str, Any]] = {}
        self._pending: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
        self._delta_history: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
        self._delta_history_truncated: dict[str, bool] = defaultdict(bool)
        self._shard_session: dict[int, str | None] = {}
        self._shard_generation: dict[int, int | None] = {}
        self._sessions: set[str] = set()
        self._closed_sessions: set[str] = set()
        self._current_session: str | None = None
        self._counts: Counter[str] = Counter()
        self._bad_json = 0
        self._invalid_events = 0
        self._last_received_ts: float | None = None
        self._server_time_regressions = 0
        self._large_server_time_regressions = 0
        self._rejected_large_server_updates = 0
        self._manifest_order: list[str] = []
        self._manifest_verified: set[str] = set()
        self._manifest_snapshot_verified: set[str] = set()
        self._manifest_universe_fresh: dict[str, bool] = {}
        self._manifest_without: set[str] = set()
        self._manifest_invalid: set[str] = set()
        self._manifest_expected: dict[str, list[str]] = {}
        self._manifest_startup_shards: dict[str, list[list[str]]] = {}
        self._manifest_boundaries: dict[str, dict[str, Any]] = {}
        self._membership_tokens: dict[str, set[str]] = {}
        self._membership_shards: dict[str, list[list[str]]] = {}
        self._membership_token_shards: dict[str, dict[str, int]] = {}
        self._membership_events: dict[str, list[dict[str, Any]]] = {}
        self._membership_last_observed: dict[str, float] = {}
        self._membership_seen_event_shards: dict[str, set[int]] = {}
        self._final_manifest_verified: set[str] = set()
        self._membership_journal_verified: set[str] = set()
        self._started_sessions: set[str] = set()
        self._orphan_stops: set[str] = set()
        self._manifest_results: dict[str, dict[str, Any]] = {}
        self._manifest_errors: list[str] = []
        self._manifest_stop_disagreements = 0
        self._session_gaps: Counter[str] = Counter()
        self._session_gap_reasons: dict[str, list[str]] = {}
        self._session_anomalies: Counter[str] = Counter()
        self._session_anomaly_reasons: dict[str, list[str]] = {}
        self._session_server_time_regressions: Counter[str] = Counter()
        self._session_large_server_time_regressions: Counter[str] = Counter()
        self._session_events_after_stop: Counter[str] = Counter()

    def _mark_session_gap(self, reason: str, *, shard: int | None = None,
                          generation: int | None = None) -> None:
        session = self._current_session
        if not session:
            return
        self._session_gaps[session] += 1
        reasons = self._session_gap_reasons.setdefault(session, [])
        label = reason
        if shard is not None:
            label += f' shard={int(shard)}'
        if generation is not None:
            label += f' generation={int(generation)}'
        if label not in reasons and len(reasons) < 20:
            reasons.append(label)

    def _mark_session_anomaly(self, reason: str, *,
                              completeness_failure: bool = True) -> None:
        """Record an event-integrity observation scoped to the active session.

        A disconnect is a transport gap and is tracked separately.  Rejected or
        invalid events are completeness failures.  A small server timestamp
        regression delivered in causal receive order is an observed protocol
        anomaly, but not a lost event: it is retained for audit without making
        the reconstructed book incomplete.
        """
        session = self._current_session
        if not session:
            return
        if completeness_failure:
            self._session_anomalies[session] += 1
        reasons = self._session_anomaly_reasons.setdefault(session, [])
        if reason not in reasons and len(reasons) < 20:
            reasons.append(reason)

    def _invalidate_all(self, reason: str, *, shard: int | None = None) -> None:
        for token, state in self.states.items():
            if shard is not None and int(state.get('shard', -1)) != int(shard):
                continue
            state.update({
                'ready': False,
                'bids': {},
                'asks': {},
                'book_hash': None,
                'book_timestamp_ms': None,
                'last_update_ts_ms': None,
                'last_adjacent_server_ts_ms': None,
                'last_applied_server_ts_ms': None,
                'last_received_ts': None,
                'last_applied_received_ts': None,
                'received_ts': None,
                'error_reason': reason,
                'repair_required': False,
                'synthetic': False,
                'proof': None,
                # An invalidated book belongs to its new lifecycle.  Copying
                # the prior session id onto the empty state makes the next
                # session look as if it had already seen that token.
                'session_id': self._current_session,
            })
            self._pending_total -= len(self._pending[token])
            self._pending[token].clear()
            self._delta_history[token].clear()
            self._delta_history_truncated[token] = False

    def _record_delta_history(
            self, state: dict[str, Any], changes: list[dict[str, Any]], *,
            timestamp_ms: int, received_ts: Any) -> None:
        token = str(state['asset_id'])
        history = self._delta_history[token]
        if len(history) >= self.max_delta_history_per_token:
            history.popleft()
            self._delta_history_truncated[token] = True
        history.append({
            'timestamp_ms': int(timestamp_ms),
            'received_ts': received_ts,
            'changes': changes,
        })

    def _reconciles_stale_book(
            self, state: dict[str, Any], *, bids: dict[Decimal, Decimal],
            asks: dict[Decimal, Decimal], book_ts: int) -> bool:
        if not state.get('ready'):
            return False
        token = str(state['asset_id'])
        history = self._delta_history[token]
        if not history:
            return False
        rows = list(history)
        if (self._delta_history_truncated[token]
                and book_ts < int(rows[0]['timestamp_ms'])):
            return False
        newer = [
            row for row in rows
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

    def _state_for(self, token: str, *, shard: int, generation: int) -> dict[str, Any] | None:
        state = self.states.get(token)
        if state is not None:
            old_shard = state.get('shard', -1)
            if old_shard is not None and int(old_shard) >= 0 and int(old_shard) != int(shard):
                return None
            return state
        if state is None:
            state = {
                'asset_id': token,
                'condition_id': None,
                'shard': int(shard),
                'generation': int(generation),
                'bids': {},
                'asks': {},
                'ready': False,
                'book_hash': None,
                'book_timestamp_ms': None,
                'last_update_ts_ms': None,
                'last_adjacent_server_ts_ms': None,
                'last_applied_server_ts_ms': None,
                'last_received_ts': None,
                'last_applied_received_ts': None,
                'received_ts': None,
                'tick_size': '0.01',
                'min_order_size': '0',
                'error_reason': 'initial book not received',
                'repair_required': False,
                'session_id': self._current_session,
            }
            self.states[token] = state
        return state

    def _invalidate_token(self, token: str, *, reason: str) -> None:
        """Invalidate one token after an ambiguous causal gap."""
        state = self.states.get(str(token))
        if state is None:
            return
        state.update({
            'bids': {},
            'asks': {},
            'book_hash': None,
            'book_timestamp_ms': None,
            'last_update_ts_ms': None,
            'last_adjacent_server_ts_ms': None,
            'last_applied_server_ts_ms': None,
            'last_received_ts': None,
            'last_applied_received_ts': None,
            'received_ts': None,
            'ready': False,
            'error_reason': reason,
            'repair_required': True,
            'synthetic': False,
            'proof': None,
        })
        pending = self._pending.pop(str(token), deque())
        self._pending_total -= len(pending)

    def _note_session(self, session_id: str | None, *, boundary: bool) -> bool:
        if session_id is None:
            return True
        normalized = str(session_id)
        if normalized in self._closed_sessions and not boundary:
            self._counts['events_after_session_stop'] += 1
            self._session_events_after_stop[normalized] += 1
            # A closed session must not be revived by a buffered frame.  Drop
            # the cached result so summary() re-evaluates it with this explicit
            # boundary violation.
            self._manifest_results.pop(normalized, None)
            return False
        if self._current_session is not None and self._current_session != normalized:
            if not boundary:
                self._counts['implicit_session_boundaries'] += 1
            self._invalidate_all('session changed')
        if boundary and self._current_session != normalized:
            # Generations are scoped to a connection/session.  A new period
            # may legitimately restart at generation 1; retaining the prior
            # period's maximum made almost every new event look stale.
            self._shard_generation.clear()
        self._current_session = normalized
        # Invalidate/reset before attaching the new lifecycle to every state.
        # Otherwise an invalidated token would keep the previous session id
        # and look already observed in the new session.
        self._relabel_empty_states(normalized)
        self._sessions.add(normalized)
        return True

    def _relabel_empty_states(self, session: str) -> None:
        """Attach non-ready states to the active lifecycle only."""
        for state in self.states.values():
            if not state.get('ready'):
                state['session_id'] = session

    def _manifest_error(self, session: str, message: str) -> None:
        self._manifest_errors.append(f'{session}: {message}')

    def _verified_reference_payload(
            self, session: str, reference: Any, *, label: str) -> bytes | None:
        if not isinstance(reference, dict):
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'{label} reference is missing')
            return None
        relative_path = reference.get('path')
        expected_sha = reference.get('sha256')
        expected_size = reference.get('size')
        if (not isinstance(relative_path, str) or not relative_path
                or not isinstance(expected_sha, str) or not expected_sha
                or not isinstance(expected_size, int)
                or isinstance(expected_size, bool) or expected_size < 0):
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'{label} reference is invalid')
            return None
        try:
            relative = Path(relative_path)
            if relative.is_absolute():
                raise ValueError('path must be relative')
            manifest_root = self.manifest_root.resolve()
            target = (manifest_root / relative).resolve()
            target.relative_to(manifest_root)
            payload = target.read_bytes()
        except (OSError, ValueError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'{label} unavailable: {exc}')
            return None
        actual_sha = hashlib.sha256(payload).hexdigest()
        if len(payload) != expected_size:
            self._manifest_invalid.add(session)
            self._manifest_error(
                session,
                f'{label} size mismatch: expected {expected_size}, '
                f'got {len(payload)}')
            return None
        if actual_sha != expected_sha.lower():
            self._manifest_invalid.add(session)
            self._manifest_error(
                session,
                f'{label} sha256 mismatch: expected {expected_sha.lower()}, '
                f'got {actual_sha}')
            return None
        return payload

    def _register_manifest(self, envelope: dict[str, Any], session: str) -> None:
        if session not in self._manifest_order:
            self._manifest_order.append(session)
        manifest_path = envelope.get('manifest_path')
        manifest_sha = envelope.get('manifest_sha256')
        boundary = {
            'manifest_path': manifest_path,
            'manifest_sha256': manifest_sha,
            'registered_tokens': envelope.get('registered_tokens'),
            'shard_count': envelope.get('shard_count'),
        }
        self._manifest_boundaries[session] = boundary
        if manifest_path in (None, '') and manifest_sha in (None, ''):
            self._manifest_without.add(session)
            return
        if manifest_path in (None, '') or manifest_sha in (None, ''):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest path/digest pair is incomplete')
            return
        if self.manifest_root is None:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest root is unavailable')
            return
        try:
            relative = Path(str(manifest_path))
            if relative.is_absolute():
                raise ValueError('manifest path must be relative')
            manifest_root = self.manifest_root.resolve()
            target = (manifest_root / relative).resolve()
            target.relative_to(manifest_root)
        except (OSError, ValueError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'manifest unavailable: {exc}')
            return
        expected_sha = str(manifest_sha).lower()
        candidates = [target]
        content_copy = (
            manifest_root / 'session_manifests' / 'manifests' /
            f'{expected_sha}.json')
        if content_copy not in candidates:
            candidates.append(content_copy)
        payload = None
        read_errors: list[str] = []
        for candidate in candidates:
            try:
                candidate_payload = candidate.read_bytes()
            except OSError as exc:
                read_errors.append(f'{candidate}: {exc}')
                continue
            actual_sha = hashlib.sha256(candidate_payload).hexdigest()
            if actual_sha != expected_sha:
                read_errors.append(
                    f'{candidate}: sha256 mismatch '
                    f'(expected {expected_sha}, got {actual_sha})')
                continue
            payload = candidate_payload
            if candidate != target:
                boundary['manifest_resolved_from'] = str(
                    candidate.relative_to(manifest_root))
            break
        if payload is None:
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, 'manifest unavailable: ' + '; '.join(read_errors))
            return
        try:
            manifest = json.loads(payload.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'invalid manifest JSON: {exc}')
            return
        if not isinstance(manifest, dict):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest is not an object')
            return
        schema = manifest.get('schema')
        if schema not in {
                'poly_weather.clob_l2_session_manifest_v1',
                'poly_weather.clob_l2_session_manifest_v2',
                'poly_weather.clob_l2_session_manifest_v3'}:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest schema mismatch')
            return
        if str(manifest.get('session_id')) != session:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest session_id mismatch')
            return
        created_at = manifest.get('created_at_epoch')
        universe = manifest.get('universe')
        universe_mtime = (universe.get('mtime_epoch')
                          if isinstance(universe, dict) else None)
        declared_age = manifest.get('universe_age_seconds')
        max_age = manifest.get('universe_max_age_seconds')
        if max_age is None and schema in {
                'poly_weather.clob_l2_session_manifest_v2',
                'poly_weather.clob_l2_session_manifest_v3'}:
            max_age = 3600.0
        declared_fresh = manifest.get('universe_fresh')
        freshness_known = False
        universe_fresh = False
        computed_age: float | None = None
        if (isinstance(created_at, (int, float)) and not isinstance(created_at, bool)
                and isinstance(universe_mtime, (int, float))
                and not isinstance(universe_mtime, bool)
                and isinstance(max_age, (int, float))
                and not isinstance(max_age, bool) and max_age > 0):
            computed_age = round(float(created_at) - float(universe_mtime), 3)
            expected_fresh = -300.0 <= computed_age <= float(max_age)
            if (declared_age is not None
                    and (not isinstance(declared_age, (int, float))
                         or isinstance(declared_age, bool)
                         or abs(float(declared_age) - computed_age) > 0.01)):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'universe age disagrees with manifest timestamps')
                return
            if declared_fresh is not None and bool(declared_fresh) != expected_fresh:
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'universe freshness flag is inconsistent')
                return
            universe_fresh = expected_fresh
            freshness_known = True
        elif schema in {
                'poly_weather.clob_l2_session_manifest_v2',
                'poly_weather.clob_l2_session_manifest_v3'}:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'universe freshness metadata is missing')
            return
        self._manifest_universe_fresh[session] = universe_fresh
        boundary_fresh = envelope.get('universe_fresh')
        if boundary_fresh is not None:
            if (not isinstance(boundary_fresh, bool)
                    or boundary_fresh != universe_fresh):
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'start boundary universe freshness disagrees with manifest')
                return
        boundary_age = envelope.get('universe_age_seconds')
        if boundary_age is not None:
            if (computed_age is None
                    or not isinstance(boundary_age, (int, float))
                    or isinstance(boundary_age, bool)
                    or abs(float(boundary_age) - computed_age) > 0.01):
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'start boundary universe age disagrees with manifest')
                return
        boundary.update({
            'universe_fresh': universe_fresh,
            'universe_freshness_known': freshness_known,
        })
        if schema == 'poly_weather.clob_l2_session_manifest_v1':
            raw_tokens = manifest.get('tokens')
            if not isinstance(raw_tokens, list) or not raw_tokens:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'manifest tokens must be a non-empty list')
                return
            tokens = [str(token) for token in raw_tokens if token]
            if len(tokens) != len(raw_tokens) or len(set(tokens)) != len(tokens):
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'manifest tokens must be unique and non-empty')
                return
            raw_shards = manifest.get('shards')
            if not isinstance(raw_shards, list) or not raw_shards:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'manifest shards must be a non-empty list')
                return
            shards: list[list[str]] = []
            for raw_shard in raw_shards:
                if not isinstance(raw_shard, list) or not raw_shard:
                    self._manifest_invalid.add(session)
                    self._manifest_error(
                        session, 'manifest has an empty or invalid shard')
                    return
                shards.append([str(token) for token in raw_shard if token])
            flat = [token for shard in shards for token in shard]
            if len(flat) != len(set(flat)) or set(flat) != set(tokens):
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'manifest shards do not exactly cover tokens')
                return
        else:
            token_reference = manifest.get('token_universe')
            token_payload = self._verified_reference_payload(
                session, token_reference, label='token universe')
            if token_payload is None:
                return
            try:
                token_universe = json.loads(token_payload.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, f'invalid token universe JSON: {exc}')
                return
            if (not isinstance(token_universe, dict)
                    or token_universe.get('schema')
                    != 'poly_weather.clob_l2_token_universe_v1'):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'token universe schema mismatch')
                return
            raw_tokens = token_universe.get('tokens')
            if not isinstance(raw_tokens, list) or not raw_tokens:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'token universe must contain a non-empty list')
                return
            tokens = [str(token) for token in raw_tokens if token]
            if (len(tokens) != len(raw_tokens) or len(set(tokens)) != len(tokens)
                    or tokens != sorted(tokens)):
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, 'token universe must be unique, non-empty, and sorted')
                return
            reference_count = token_reference.get('token_count')
            if (not isinstance(reference_count, int)
                    or isinstance(reference_count, bool)
                    or reference_count != len(tokens)):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'token universe count mismatch')
                return
            max_assets = manifest.get('max_assets_per_shard')
            raw_ranges = manifest.get('shard_ranges')
            if (not isinstance(max_assets, int) or isinstance(max_assets, bool)
                    or max_assets <= 0 or not isinstance(raw_ranges, list)
                    or not raw_ranges):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'manifest shard ranges are invalid')
                return
            if schema == 'poly_weather.clob_l2_session_manifest_v3':
                membership_ref = manifest.get('shard_membership')
                membership_payload = self._verified_reference_payload(
                    session, membership_ref, label='shard membership')
                if membership_payload is None:
                    return
                try:
                    membership = json.loads(membership_payload.decode('utf-8'))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self._manifest_invalid.add(session)
                    self._manifest_error(
                        session, f'invalid shard membership JSON: {exc}')
                    return
                if (not isinstance(membership, dict)
                        or membership.get('schema')
                        != 'poly_weather.clob_l2_shard_membership_v1'):
                    self._manifest_invalid.add(session)
                    self._manifest_error(session, 'shard membership schema mismatch')
                    return
                raw_membership = membership.get('shards')
                if not isinstance(raw_membership, list) or not raw_membership:
                    self._manifest_invalid.add(session)
                    self._manifest_error(
                        session, 'shard membership must contain a non-empty list')
                    return
                shards = []
                for raw_shard in raw_membership:
                    if not isinstance(raw_shard, list) or not raw_shard:
                        self._manifest_invalid.add(session)
                        self._manifest_error(
                            session, 'shard membership contains an invalid shard')
                        return
                    shard = [str(token) for token in raw_shard if token]
                    if len(shard) != len(raw_shard) or shard != sorted(shard):
                        self._manifest_invalid.add(session)
                        self._manifest_error(
                            session, 'shard membership tokens must be non-empty and sorted')
                        return
                    if len(shard) > max_assets:
                        self._manifest_invalid.add(session)
                        self._manifest_error(
                            session, 'shard membership exceeds max_assets_per_shard')
                        return
                    shards.append(shard)
                flat = [token for shard in shards for token in shard]
                if len(flat) != len(set(flat)) or set(flat) != set(tokens):
                    self._manifest_invalid.add(session)
                    self._manifest_error(
                        session, 'shard membership does not exactly cover tokens')
                    return
                expected_ranges = []
                offset = 0
                for shard in shards:
                    expected_ranges.append([offset, offset + len(shard)])
                    offset += len(shard)
                if raw_ranges != expected_ranges:
                    self._manifest_invalid.add(session)
                    self._manifest_error(
                        session, 'shard ranges disagree with shard membership')
                    return
            else:
                expected_ranges = [
                    [offset, min(offset + max_assets, len(tokens))]
                    for offset in range(0, len(tokens), max_assets)
                ]
                if raw_ranges != expected_ranges:
                    self._manifest_invalid.add(session)
                    self._manifest_error(
                        session, 'manifest shard ranges do not cover exact token universe')
                    return
                shards = [
                    tokens[start:end] for start, end in expected_ranges]
        token_count = manifest.get('token_count')
        if (not isinstance(token_count, int) or isinstance(token_count, bool)
                or token_count != len(tokens)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest token_count mismatch')
            return
        shard_count = manifest.get('shard_count')
        if (not isinstance(shard_count, int) or isinstance(shard_count, bool)
                or shard_count != len(shards)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'manifest shard_count mismatch')
            return
        snapshot = manifest.get('universe_snapshot')
        if not isinstance(snapshot, dict):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'universe snapshot reference is missing')
            return
        snapshot_path = snapshot.get('path')
        snapshot_sha = snapshot.get('sha256')
        snapshot_size = snapshot.get('size')
        if (not isinstance(snapshot_path, str) or not snapshot_path
                or not isinstance(snapshot_sha, str) or not snapshot_sha
                or not isinstance(snapshot_size, int)
                or isinstance(snapshot_size, bool) or snapshot_size < 0):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'universe snapshot reference is invalid')
            return
        try:
            snapshot_relative = Path(snapshot_path)
            if snapshot_relative.is_absolute():
                raise ValueError('snapshot path must be relative')
            manifest_root = self.manifest_root.resolve()
            snapshot_target = (manifest_root / snapshot_relative).resolve()
            snapshot_target.relative_to(manifest_root)
            snapshot_payload = snapshot_target.read_bytes()
        except (OSError, ValueError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, f'universe snapshot unavailable: {exc}')
            return
        actual_snapshot_sha = hashlib.sha256(snapshot_payload).hexdigest()
        if len(snapshot_payload) != snapshot_size:
            self._manifest_invalid.add(session)
            self._manifest_error(
                session,
                'universe snapshot size mismatch: expected '
                f'{snapshot_size}, got {len(snapshot_payload)}')
            return
        if actual_snapshot_sha != snapshot_sha.lower():
            self._manifest_invalid.add(session)
            self._manifest_error(
                session,
                'universe snapshot sha256 mismatch: expected '
                f'{snapshot_sha.lower()}, got {actual_snapshot_sha}')
            return
        registered = envelope.get('registered_tokens')
        if (not isinstance(registered, int) or isinstance(registered, bool)
                or registered != len(tokens)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'start boundary registered_tokens mismatch')
            return
        boundary_shards = envelope.get('shard_count')
        if (not isinstance(boundary_shards, int) or isinstance(boundary_shards, bool)
                or boundary_shards != len(shards)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'start boundary shard_count mismatch')
            return
        self._manifest_verified.add(session)
        self._manifest_snapshot_verified.add(session)
        self._manifest_expected[session] = sorted(tokens)
        self._manifest_startup_shards[session] = [
            list(shard) for shard in shards]
        self._membership_tokens[session] = set(tokens)
        self._membership_shards[session] = [list(shard) for shard in shards]
        token_shards: dict[str, int] = {}
        for index, shard in enumerate(shards):
            for token in shard:
                token_shards[token] = index
        self._membership_token_shards[session] = token_shards
        self._membership_events.setdefault(session, [])
        self._membership_seen_event_shards.setdefault(session, set())
        boundary.update({
            'manifest_sha256': actual_sha,
            'verified': True,
        })

    def _validate_membership_epoch(
            self, session: str, raw: Any, *, append: bool,
    ) -> tuple[dict[str, Any], list[str], list[list[str]], list[str]] | None:
        """Validate one membership epoch against the active session union."""
        if not isinstance(raw, dict):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch is not an object')
            return None
        if raw.get('schema') != 'poly_weather.clob_l2_membership_epoch_v1':
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch schema mismatch')
            return None
        if str(raw.get('session_id')) != session:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch session_id mismatch')
            return None
        prior_events = self._membership_events.get(session, [])
        expected_epoch = len(prior_events) + 1
        epoch = raw.get('epoch')
        if (not isinstance(epoch, int) or isinstance(epoch, bool)
                or epoch != expected_epoch):
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, f'membership epoch ordering mismatch: expected {expected_epoch}')
            return None
        try:
            observed = float(raw.get('observed_ts'))
            if not math.isfinite(observed):
                raise ValueError('non-finite observed_ts')
            source_ts = raw.get('source_ts')
            if source_ts is not None:
                source_ts = float(source_ts)
                if not math.isfinite(source_ts) or source_ts > observed:
                    raise ValueError('source_ts exceeds observed_ts')
        except (TypeError, ValueError, OverflowError):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch observation time is invalid')
            return None
        previous_observed = self._membership_last_observed.get(session)
        if previous_observed is not None and observed < previous_observed:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership observed_ts is not monotonic')
            return None
        source_sha = raw.get('source_sha256')
        if source_sha is not None:
            source_sha = str(source_sha).lower()
            if len(source_sha) != 64 or any(
                    char not in '0123456789abcdef' for char in source_sha):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'membership source_sha256 is invalid')
                return None
        markets = raw.get('markets')
        if not isinstance(markets, list) or not markets:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch lacks markets')
            return None
        known_conditions = {
            str(row.get('conditionId') or '').lower()
            for previous in prior_events for row in previous.get('markets', [])
            if isinstance(row, dict)
        }
        # The startup epoch is represented by the start manifest, not by an
        # event.  Seed duplicate checks from its registered token union.
        known_tokens = set(self._membership_tokens.get(session, set()))
        conditions: list[str] = []
        tokens: list[str] = []
        for market in markets:
            if not isinstance(market, dict):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'membership market is not an object')
                return None
            condition = str(market.get('conditionId') or '').strip().lower()
            yes = str(market.get('yes') or '')
            no = str(market.get('no') or '')
            if not condition or not yes or not no or yes == no:
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'membership market lacks condition/tokens')
                return None
            if condition in known_conditions or condition in conditions:
                self._manifest_invalid.add(session)
                self._manifest_error(session, f'duplicate membership condition: {condition}')
                return None
            for token in (yes, no):
                if token in known_tokens or token in tokens:
                    self._manifest_invalid.add(session)
                    self._manifest_error(session, f'duplicate membership token: {token}')
                    return None
                tokens.append(token)
            conditions.append(condition)
        raw_shards = raw.get('shards')
        if not isinstance(raw_shards, list) or not raw_shards:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch lacks shards')
            return None
        shards: list[list[str]] = []
        for raw_shard in raw_shards:
            if not isinstance(raw_shard, list) or not raw_shard:
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'membership shard is invalid')
                return None
            shard = [str(token) for token in raw_shard if token]
            if len(shard) != len(raw_shard) or shard != sorted(shard):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'membership shard tokens are invalid')
                return None
            shards.append(shard)
        sorted_tokens = sorted(tokens)
        shard_tokens = [token for shard in shards for token in shard]
        if (shard_tokens != sorted_tokens
                or raw.get('tokens') != sorted_tokens):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership shards do not exactly cover tokens')
            return None
        if (raw.get('condition_count') != len(markets)
                or raw.get('token_count') != len(sorted_tokens)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch counts mismatch')
            return None
        base_shard = len(self._membership_shards.get(session, []))
        seen_shards = self._membership_seen_event_shards.get(session, set())
        if any(base_shard + offset in seen_shards
               for offset in range(len(shards))):
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, 'membership epoch was recorded after a late shard event')
            return None
        if append:
            self._membership_events.setdefault(session, []).append(
                json.loads(json.dumps(raw)))
            self._membership_last_observed[session] = observed
            existing_tokens = self._membership_tokens.setdefault(session, set())
            existing_tokens.update(sorted_tokens)
            existing_shards = self._membership_shards.setdefault(session, [])
            token_shards = self._membership_token_shards.setdefault(session, {})
            for offset, shard in enumerate(shards):
                target_shard = base_shard + offset
                existing_shards.append(list(shard))
                for token in shard:
                    token_shards[token] = target_shard
        return raw, conditions, shards, sorted_tokens

    def _process_membership_event(
            self, envelope: dict[str, Any], session: str,
    ) -> bool:
        if session not in self._manifest_expected:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership event without verified start manifest')
            self._invalid_events += 1
            return False
        validation = self._validate_membership_epoch(
            session, envelope.get('membership'), append=True)
        if validation is None:
            self._invalid_events += 1
            self._mark_session_anomaly('invalid membership epoch')
            return False
        epoch, _conditions, _shards, _tokens = validation
        received = envelope.get('received_ts')
        try:
            if received is not None and float(epoch['observed_ts']) > float(received):
                raise ValueError('membership observed after receipt')
        except (TypeError, ValueError, OverflowError):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership epoch receipt precedes observation')
            self._invalid_events += 1
            return False
        self._counts['event:membership'] += 1
        return True

    def _event_membership_tokens(
            self, event_type: str, event: dict[str, Any]) -> list[str]:
        if event_type in {'book', 'book_empty', 'tick_size_change',
                          'last_trade_price'}:
            token = _asset_id(event)
            return [token] if token else []
        if event_type == 'price_change':
            raw = event.get('price_changes')
            if not isinstance(raw, list):
                return []
            return [token for item in raw if isinstance(item, dict)
                    for token in [_asset_id(item)] if token]
        return []

    def _validate_live_event_membership(
            self, session: str, event_type: str, event: dict[str, Any],
            shard: int,
    ) -> bool:
        expected_tokens = self._membership_tokens.get(session)
        if expected_tokens is None:
            return True
        self._membership_seen_event_shards.setdefault(session, set()).add(int(shard))
        shards = self._membership_shards.get(session, [])
        if shard < 0 or shard >= len(shards):
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, f'late shard {shard} event observed before membership epoch')
            self._invalid_events += 1
            self._mark_session_anomaly('event on unadmitted shard')
            return False
        token_shards = self._membership_token_shards.get(session, {})
        for token in self._event_membership_tokens(event_type, event):
            if token not in expected_tokens:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, f'event token outside admitted membership: {token[:24]}')
                self._invalid_events += 1
                self._mark_session_anomaly('event token outside membership')
                return False
            if token_shards.get(token) != shard:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, f'event token attributed to wrong shard: {token[:24]}')
                self._invalid_events += 1
                self._mark_session_anomaly('event token shard mismatch')
                return False
        return True

    def _verify_final_membership_evidence(
            self, session: str, stop: dict[str, Any],
    ) -> bool:
        events = self._membership_events.get(session, [])
        final_path = stop.get('final_manifest_path')
        final_sha = stop.get('final_manifest_sha256')
        journal_ref = stop.get('membership_journal')
        if not events and not any((final_path, final_sha, journal_ref)):
            return True
        if (not isinstance(final_path, str) or not final_path
                or not isinstance(final_sha, str) or not final_sha
                or not isinstance(journal_ref, dict)):
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, 'dynamic membership stop evidence is incomplete')
            return False
        journal_payload = self._verified_reference_payload(
            session, journal_ref, label='membership journal')
        if journal_payload is None:
            return False
        try:
            journal = json.loads(journal_payload.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'invalid membership journal JSON: {exc}')
            return False
        if (not isinstance(journal, dict)
                or journal.get('schema') != 'poly_weather.clob_l2_membership_journal_v1'
                or str(journal.get('session_id')) != session):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership journal schema/session mismatch')
            return False
        epochs = journal.get('epochs')
        if (not isinstance(epochs, list) or not epochs
                or journal.get('epoch_count') != len(epochs)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership journal epoch count mismatch')
            return False
        startup = epochs[0]
        startup_tokens = sorted(
            token for shard in startup.get('shards', []) for token in shard)
        startup_shards = self._manifest_startup_shards.get(session, [])
        if (startup.get('epoch') != 0
                or startup.get('reason') != 'startup'
                or str(startup.get('session_id')) != session
                or startup_tokens != sorted(self._manifest_expected.get(session, []))
                or startup.get('tokens') != startup_tokens
                or startup.get('shards') != startup_shards):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership startup epoch disagrees with manifest')
            return False
        if epochs[1:] != events:
            self._manifest_invalid.add(session)
            self._manifest_error(
                session, 'membership events disagree with final journal')
            return False
        final_tokens = sorted(self._membership_tokens.get(session, set()))
        final_shards = self._membership_shards.get(session, [])
        if (journal_ref.get('token_count') != len(final_tokens)
                or journal_ref.get('epoch_count') != len(epochs)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'membership journal reference counts mismatch')
            return False
        self._membership_journal_verified.add(session)

        final_count = stop.get('final_token_count')
        final_shard_count = stop.get('final_shard_count')
        if (final_count != len(final_tokens)
                or final_shard_count != len(final_shards)
                or stop.get('registered_tokens') != len(final_tokens)
                or stop.get('membership_epochs') != len(epochs)):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'final membership boundary counts mismatch')
            return False
        # The exact final manifest size is not repeated at the stop boundary;
        # verify its digest and parse it directly.  The synthetic replay below
        # performs the complete reference/schema validation.
        try:
            final_relative = Path(final_path)
            if final_relative.is_absolute():
                raise ValueError('path must be relative')
            root = self.manifest_root.resolve()
            final_target = (root / final_relative).resolve()
            final_target.relative_to(root)
            final_payload = final_target.read_bytes()
        except (OSError, ValueError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'final manifest unavailable: {exc}')
            return False
        if hashlib.sha256(final_payload).hexdigest() != final_sha.lower():
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'final manifest sha256 mismatch')
            return False
        try:
            final_manifest = json.loads(final_payload.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'invalid final manifest JSON: {exc}')
            return False
        if not isinstance(final_manifest, dict):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'final manifest is not an object')
            return False
        if final_manifest.get('membership_journal') != journal_ref:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'final manifest journal reference mismatch')
            return False
        token_ref = final_manifest.get('token_universe')
        token_payload = self._verified_reference_payload(
            session, token_ref, label='final token universe')
        if token_payload is None:
            return False
        try:
            token_doc = json.loads(token_payload.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._manifest_invalid.add(session)
            self._manifest_error(session, f'invalid final token universe JSON: {exc}')
            return False
        if (not isinstance(token_doc, dict)
                or token_doc.get('tokens') != final_tokens):
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'final token universe disagrees with journal')
            return False
        if final_manifest.get('shard_membership') is not None:
            shard_payload = self._verified_reference_payload(
                session, final_manifest.get('shard_membership'),
                label='final shard membership')
            if shard_payload is None:
                return False
            try:
                shard_doc = json.loads(shard_payload.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._manifest_invalid.add(session)
                self._manifest_error(
                    session, f'invalid final shard membership JSON: {exc}')
                return False
            if (not isinstance(shard_doc, dict)
                    or shard_doc.get('shards') != final_shards):
                self._manifest_invalid.add(session)
                self._manifest_error(session, 'final shards disagree with journal')
                return False

        validator = L2Replay(manifest_root=self.manifest_root)
        validator.process({
            'schema': 'poly_weather.clob_l2_session_boundary_v1',
            'boundary': 'start', 'session_id': session, 'received_ts': 0.0,
            'registered_tokens': final_count,
            'shard_count': final_shard_count,
            'manifest_path': final_path,
            'manifest_sha256': final_sha,
        })
        validator_summary = validator.summary()['manifest']
        validator_result = validator_summary.get('last_session') or {}
        if validator_result.get('manifest_verified') is not True:
            self._manifest_invalid.add(session)
            self._manifest_error(session, 'final manifest full verification failed')
            for error in validator_summary.get('errors', [])[:10]:
                self._manifest_error(session, f'final manifest: {error}')
            return False
        self._final_manifest_verified.add(session)
        return True

    def _manifest_result(
            self, session: str, *, closed: bool) -> dict[str, Any]:
        startup_expected = self._manifest_expected.get(session)
        expected = (
            sorted(self._membership_tokens.get(session, set()))
            if startup_expected is not None else None)
        boundary = self._manifest_boundaries.get(session, {})
        if expected is None:
            return {
                'session_id': session,
                'manifest_verified': False,
                'closed': bool(closed),
                'registered_tokens': boundary.get('registered_tokens'),
                'seen_tokens': 0,
                'ready_tokens': 0,
                'missing_seen_tokens': None,
                'missing_ready_tokens': None,
                'missing_seen_sample': [],
                'missing_ready_sample': [],
                'session_complete': False,
                'boundary_disagreement': False,
                'boundary_claim_complete': None,
                'snapshot_verified': False,
                'universe_fresh': None,
                'large_server_time_regression_count': int(
                    self._session_large_server_time_regressions.get(session, 0)),
            }
        seen: set[str] = set()
        ready: set[str] = set()
        for token, state in self.states.items():
            if state.get('session_id') != session:
                continue
            seen.add(token)
            if state.get('ready'):
                ready.add(token)
        expected_set = set(expected)
        missing_seen = sorted(expected_set - seen)
        missing_ready = sorted(expected_set - ready)
        stop = self._manifest_boundaries.get(session, {}).get('stop', {})
        boundary_claim = stop.get('session_complete')
        boundary_clean = stop.get('session_clean')
        boundary_missing = stop.get('missing_tokens')
        boundary_missing_count = stop.get('missing_token_count')
        boundary_missing_sample = stop.get('missing_tokens_sample')
        boundary_universe_fresh = stop.get('universe_fresh')
        boundary_registered = stop.get('registered_tokens')
        boundary_final_count = stop.get('final_token_count')
        boundary_final_shards = stop.get('final_shard_count')
        boundary_membership_epochs = stop.get('membership_epochs')
        health = stop.get('health')
        cache_stats = stop.get('cache_stats')
        replay_gap_count = int(self._session_gaps.get(session, 0))
        replay_anomaly_count = int(self._session_anomalies.get(session, 0))
        server_time_regression_count = int(
            self._session_server_time_regressions.get(session, 0))
        large_server_time_regression_count = int(
            self._session_large_server_time_regressions.get(session, 0))
        events_after_stop = int(
            self._session_events_after_stop.get(session, 0))

        def _count(container: Any, key: str) -> tuple[int, bool]:
            if not isinstance(container, dict):
                return 0, False
            value = container.get(key)
            if (isinstance(value, int) and not isinstance(value, bool)
                    and value >= 0):
                return value, True
            return 0, False

        health_error_value = (
            health.get('errors') if isinstance(health, dict) else None)
        health_errors_valid = isinstance(health_error_value, list)
        boundary_health_error_count = (
            len(health_error_value) if health_errors_valid else 0)
        boundary_gap_count, boundary_gap_valid = _count(health, 'gaps')
        boundary_reconnect_count, boundary_reconnect_valid = _count(
            health, 'reconnects')
        boundary_buffer_drops, boundary_cache_valid = _count(
            cache_stats, 'buffer_drops')
        # Older tapes may omit the newer integrity counters.  Their absence
        # is itself incomplete evidence, not a clean zero.
        boundary_cache_valid = bool(
            boundary_cache_valid
            and isinstance(cache_stats, dict)
            and all(key in cache_stats for key in
                    ('stale_changes', 'server_time_regressions')))
        boundary_parse_errors, boundary_parse_valid = _count(
            health, 'parse_errors')
        boundary_cache_rejections, boundary_cache_rejections_valid = _count(
            health, 'cache_rejections')
        boundary_stale_cache_skips, boundary_stale_cache_skips_valid = _count(
            health, 'stale_cache_skips')
        boundary_cache_rejection_reasons = (
            health.get('cache_rejection_reasons')
            if isinstance(health, dict) else None)
        boundary_stale_cache_skip_reasons = (
            health.get('stale_cache_skip_reasons')
            if isinstance(health, dict) else None)
        boundary_persistence_errors, boundary_persistence_valid = _count(
            health, 'persistence_errors')
        boundary_stale_changes, boundary_stale_valid = _count(
            cache_stats, 'stale_changes')
        boundary_server_regressions, boundary_server_regressions_valid = _count(
            cache_stats, 'server_time_regressions')
        continuity_events_value = (
            health.get('continuity_events') if isinstance(health, dict) else None)
        continuity_events_valid = isinstance(continuity_events_value, list)
        continuity_event_count = (
            len(continuity_events_value) if continuity_events_valid else 0)
        covered_continuity_event_count = (
            sum(1 for row in continuity_events_value
                if isinstance(row, dict) and row.get('covered') is True)
            if continuity_events_valid else 0)
        uncovered_continuity_event_count = (
            sum(1 for row in continuity_events_value
                if isinstance(row, dict) and row.get('covered') is not True)
            if continuity_events_valid else 0)
        boundary_gap_evidence = bool(
            replay_gap_count
            or not health_errors_valid
            or boundary_health_error_count
            or not boundary_gap_valid or boundary_gap_count
            or not boundary_reconnect_valid or boundary_reconnect_count
            or not boundary_cache_valid or boundary_buffer_drops
            or not boundary_parse_valid or boundary_parse_errors
            or not boundary_cache_rejections_valid or boundary_cache_rejections
            or not boundary_persistence_valid or boundary_persistence_errors
            # stale_changes and timestamp regressions are audit evidence for
            # overlapping REST/WebSocket updates, not lost events.  Missing
            # counters remain incomplete; non-zero counters do not.
            or not boundary_stale_valid
            or not boundary_server_regressions_valid)
        disagreement = False
        if boundary_claim is not None:
            claim = bool(boundary_claim)
            disagreement = claim != (
                not missing_ready and not boundary_gap_evidence)
        if (boundary_missing_count is None) != (boundary_missing_sample is None):
            disagreement = True
        if boundary_missing_count is not None:
            if (not isinstance(boundary_missing_count, int)
                    or isinstance(boundary_missing_count, bool)
                    or boundary_missing_count != len(missing_ready)):
                disagreement = True
        if boundary_missing_sample is not None:
            if not isinstance(boundary_missing_sample, list):
                disagreement = True
            else:
                reported_sample = sorted({
                    str(token) for token in boundary_missing_sample if token})
                if reported_sample != missing_ready[:20]:
                    disagreement = True
        if boundary_universe_fresh is not None:
            manifest_fresh = bool(
                self._manifest_universe_fresh.get(session, False))
            if (not isinstance(boundary_universe_fresh, bool)
                    or boundary_universe_fresh != manifest_fresh):
                disagreement = True
        if (boundary_registered is not None
                and boundary_registered != len(expected)):
            disagreement = True
        if (boundary_final_count is not None
                and boundary_final_count != len(expected)):
            disagreement = True
        membership_events = len(self._membership_events.get(session, []))
        membership_expected = 1 + membership_events
        membership_required = bool(
            membership_events or boundary_final_count is not None
            or stop.get('final_manifest_path') is not None
            or stop.get('membership_journal') is not None)
        final_manifest_verified = session in self._final_manifest_verified
        membership_journal_verified = session in self._membership_journal_verified
        if (boundary_membership_epochs is not None
                and boundary_membership_epochs != membership_expected):
            disagreement = True
        if isinstance(boundary_missing, list):
            reported = sorted({str(token) for token in boundary_missing if token})
            if reported != missing_ready:
                disagreement = True
        # Server-time regressions are protocol anomalies that make a session
        # non-clean, but they do not make the recorder's token/readiness
        # boundary claim internally inconsistent.  Keep that distinction so a
        # valid book with a known timestamp anomaly is not mislabeled as a
        # boundary disagreement.
        if disagreement:
            self._manifest_stop_disagreements += 1
            self._manifest_error(session, 'stop boundary disagrees with replay state')
        membership_complete = bool(
            not membership_required
            or (final_manifest_verified and membership_journal_verified))
        complete = bool(closed and not missing_seen and not missing_ready
                        and not boundary_gap_evidence and not disagreement
                        and events_after_stop == 0 and membership_complete)
        # A complete session can still contain safely skipped stale updates.
        # Strict execution evidence requires an explicit recorder clean flag
        # and zero replay/status anomalies.
        strict_clean = bool(
            complete
            and boundary_clean is True
            and boundary_server_regressions == 0
            and server_time_regression_count == 0
            and boundary_stale_cache_skips_valid
            and boundary_stale_cache_skips == 0
            and boundary_stale_valid
            and boundary_stale_changes == 0
            and events_after_stop == 0
        )
        return {
            'session_id': session,
            'manifest_verified': True,
            'closed': bool(closed),
            'registered_tokens': len(expected),
            'startup_registered_tokens': len(startup_expected),
            'membership_added_tokens': max(0, len(expected) - len(startup_expected)),
            'membership_epochs': (
                membership_expected if membership_required else 0),
            'final_manifest_verified': final_manifest_verified,
            'membership_journal_verified': membership_journal_verified,
            'final_token_count': len(expected),
            'final_shard_count': len(self._membership_shards.get(session, [])),
            'seen_tokens': len(seen),
            'ready_tokens': len(ready),
            'missing_seen_tokens': len(missing_seen),
            'missing_ready_tokens': len(missing_ready),
            'missing_seen_sample': missing_seen[:20],
            'missing_ready_sample': missing_ready[:20],
            'session_complete': complete,
            'session_clean': strict_clean,
            'boundary_session_clean': boundary_clean,
            'boundary_disagreement': disagreement,
            'boundary_claim_complete': boundary_claim,
            'snapshot_verified': session in self._manifest_snapshot_verified,
            'universe_fresh': bool(
                self._manifest_universe_fresh.get(session, False)),
            'boundary_missing_token_count': boundary_missing_count,
            'boundary_missing_token_sample': (
                boundary_missing_sample if isinstance(boundary_missing_sample, list)
                else None),
            'replay_gap_count': replay_gap_count,
            'replay_gap_reasons': list(
                self._session_gap_reasons.get(session, [])),
            'replay_anomaly_count': replay_anomaly_count,
            'replay_anomaly_reasons': list(
                self._session_anomaly_reasons.get(session, [])),
            'server_time_regression_count': server_time_regression_count,
            'large_server_time_regression_count':
                large_server_time_regression_count,
            'events_after_session_stop': events_after_stop,
            'boundary_health_error_count': boundary_health_error_count,
            'boundary_gap_count': boundary_gap_count,
            'boundary_reconnect_count': boundary_reconnect_count,
            'boundary_cache_buffer_drops': boundary_buffer_drops,
            'boundary_parse_errors': boundary_parse_errors,
            'boundary_cache_rejections': boundary_cache_rejections,
            'boundary_cache_rejection_reasons': (
                boundary_cache_rejection_reasons
                if isinstance(boundary_cache_rejection_reasons, dict) else None),
            'boundary_stale_cache_skips': boundary_stale_cache_skips,
            'boundary_stale_cache_skips_valid': boundary_stale_cache_skips_valid,
            'boundary_stale_cache_skip_reasons': (
                boundary_stale_cache_skip_reasons
                if isinstance(boundary_stale_cache_skip_reasons, dict) else None),
            'boundary_persistence_errors': boundary_persistence_errors,
            'boundary_stale_changes': boundary_stale_changes,
            'boundary_server_time_regressions': boundary_server_regressions,
            'boundary_gap_evidence': boundary_gap_evidence,
            'boundary_continuity': {
                'physical_connections': (
                    health.get('physical_connections')
                    if isinstance(health, dict) else None),
                'physical_disconnects': (
                    health.get('physical_disconnects')
                    if isinstance(health, dict) else None),
                'recovered_transport_losses': (
                    health.get('recovered_transport_losses')
                    if isinstance(health, dict) else None),
                'uncovered_transport_losses': (
                    health.get('uncovered_transport_losses')
                    if isinstance(health, dict) else None),
                'redundancy_degraded_events': (
                    health.get('redundancy_degraded_events')
                    if isinstance(health, dict) else None),
                'replicas_per_shard': (
                    health.get('replicas_per_shard')
                    if isinstance(health, dict) else None),
                'redundancy_ready': (
                    health.get('redundancy_ready')
                    if isinstance(health, dict) else None),
                'lane_reconnects': (
                    health.get('lane_reconnects')
                    if isinstance(health, dict) else None),
                'replica_duplicates': (
                    health.get('replica_duplicates')
                    if isinstance(health, dict) else None),
                'replica_bootstrap_superseded': (
                    health.get('replica_bootstrap_superseded')
                    if isinstance(health, dict) else None),
                'replica_reorder_pending': (
                    health.get('replica_reorder_pending')
                    if isinstance(health, dict) else None),
                'continuity_events_valid': continuity_events_valid,
                'continuity_event_count': continuity_event_count,
                'covered_continuity_event_count':
                    covered_continuity_event_count,
                'uncovered_continuity_event_count':
                    uncovered_continuity_event_count,
            },
        }

    def _finalize_manifest(self, session: str, *, closed: bool) -> None:
        if not session or session in self._manifest_results:
            return
        self._manifest_results[session] = self._manifest_result(
            session, closed=closed)

    def process_line(self, raw: str | bytes) -> bool:
        try:
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8')
            envelope = json.loads(raw)
        except (UnicodeDecodeError, TypeError, json.JSONDecodeError):
            self._bad_json += 1
            return False
        if not isinstance(envelope, dict):
            self._invalid_events += 1
            return False
        return self.process(envelope)

    def process(self, envelope: dict[str, Any]) -> bool:
        if not isinstance(envelope, dict):
            self._invalid_events += 1
            return False
        received = envelope.get('received_ts')
        try:
            if received is not None:
                self._last_received_ts = max(
                    self._last_received_ts or float(received), float(received))
        except (TypeError, ValueError, OverflowError):
            self._invalid_events += 1
            return False

        boundary = envelope.get('boundary')
        if boundary is not None:
            self._counts[f'boundary_{boundary}'] += 1
            session = envelope.get('session_id')
            session_key = str(session) if session is not None else ''
            if boundary == 'start':
                if (self._current_session is not None
                        and self._current_session != session_key):
                    self._finalize_manifest(
                        self._current_session, closed=False)
                if session_key:
                    self._started_sessions.add(session_key)
                    self._register_manifest(envelope, session_key)
                self._note_session(session, boundary=True)
                if self._current_session:
                    self._closed_sessions.discard(self._current_session)
            elif boundary == 'stop':
                if session_key:
                    boundary_state = self._manifest_boundaries.setdefault(
                        session_key, {})
                    # A stop is evidence only for a session that was opened by
                    # a matching start.  Otherwise a failed/partial write would
                    # masquerade as a closed session.  Keep the orphan visible
                    # and make replay coverage fail closed.
                    if session_key not in self._started_sessions:
                        if session_key not in self._orphan_stops:
                            self._manifest_invalid.add(session_key)
                            self._manifest_error(
                                session_key,
                                'stop boundary without matching start')
                            self._orphan_stops.add(session_key)
                    boundary_state['stop'] = {
                        'session_complete': envelope.get('session_complete'),
                        'session_clean': envelope.get('session_clean'),
                        'missing_tokens': envelope.get('missing_tokens'),
                        'missing_token_count': envelope.get(
                            'missing_token_count'),
                        'missing_tokens_sample': envelope.get(
                            'missing_tokens_sample'),
                        'universe_fresh': envelope.get('universe_fresh'),
                        'ready_tokens': envelope.get('ready_tokens'),
                        'registered_tokens': envelope.get('registered_tokens'),
                        'health': envelope.get('health'),
                        'cache_stats': envelope.get('cache_stats'),
                        'final_manifest_path': envelope.get('final_manifest_path'),
                        'final_manifest_sha256': envelope.get('final_manifest_sha256'),
                        'membership_journal': envelope.get('membership_journal'),
                        'membership_epochs': envelope.get('membership_epochs'),
                        'final_token_count': envelope.get('final_token_count'),
                        'final_shard_count': envelope.get('final_shard_count'),
                    }
                    self._verify_final_membership_evidence(
                        session_key, boundary_state['stop'])
                    self._finalize_manifest(session_key, closed=True)
                if session is not None:
                    self._closed_sessions.add(str(session))
                self._invalidate_all('stream session stopped')
                self._shard_generation.clear()
                self._current_session = None
            else:
                self._invalid_events += 1
                self._mark_session_anomaly('invalid boundary')
            return True

        if not self._note_session(envelope.get('session_id'), boundary=False):
            return False

        if envelope.get('schema') == 'poly_weather.clob_l2_membership_event_v1':
            session = self._current_session
            if not session:
                self._invalid_events += 1
                return False
            return self._process_membership_event(envelope, session)

        status = envelope.get('status_event')
        if isinstance(status, dict):
            return self._process_status(status, envelope)
        event = envelope.get('event')
        if not isinstance(event, dict):
            self._invalid_events += 1
            self._mark_session_anomaly('missing event object')
            return False
        try:
            shard = int(envelope.get('shard'))
            generation = int(envelope.get('generation'))
        except (TypeError, ValueError, OverflowError):
            self._invalid_events += 1
            self._mark_session_anomaly('invalid shard or generation')
            return False
        expected_session = self._current_session
        if expected_session is not None and envelope.get('session_id') not in (None, expected_session):
            # ``_note_session`` already counted this; do not apply a stale event.
            self._counts['events_after_session_change'] += 1
            return False
        if self._shard_generation.get(shard) is None:
            self._shard_generation[shard] = generation
        elif generation > self._shard_generation[shard]:
            self._mark_session_gap(
                'generation advanced', shard=shard, generation=generation)
            self._shard_generation[shard] = generation
            self._invalidate_all('generation advanced', shard=shard)
        elif generation < self._shard_generation[shard]:
            self._counts['stale_generation_events'] += 1
            return False
        event_type = str(event.get('event_type') or event.get('type') or 'unknown')
        if not self._validate_live_event_membership(
                expected_session or '', event_type, event, shard):
            return False
        self._counts[f'event:{event_type}'] += 1
        try:
            if event_type == 'book':
                return self._apply_book(
                    event, shard=shard, generation=generation, received=received)
            if event_type == 'price_change':
                return self._apply_price_change(
                    event, shard=shard, generation=generation, received=received)
            if event_type == 'book_empty':
                return self._apply_book(
                    event, shard=shard, generation=generation, received=received,
                    synthetic=True)
            if event_type == 'tick_size_change':
                return self._apply_tick(event, shard=shard, generation=generation,
                                        received=received)
            if event_type == 'last_trade_price':
                # Prints do not mutate the visible aggregate book.  They are
                # retained by the raw tape and counted for replay consumers.
                return True
            self._counts[f'unknown:{event_type}'] += 1
            return True
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            self._invalid_events += 1
            self._counts[f'invalid:{event_type}'] += 1
            self._mark_session_anomaly(f'invalid event: {event_type}')
            return False

    def _process_status(self, status: dict[str, Any], envelope: dict[str, Any]) -> bool:
        kind = str(status.get('event') or status.get('type') or '').lower()
        self._counts[f'status:{kind}'] += 1
        try:
            shard = int(status.get('shard', envelope.get('shard')))
            generation = int(status.get('generation'))
        except (TypeError, ValueError, OverflowError):
            self._invalid_events += 1
            return False
        if kind in {'disconnected', 'error'}:
            self._mark_session_gap(
                f'status {kind}', shard=shard, generation=generation)
            self._shard_generation[shard] = generation
            self._invalidate_all('stream disconnected', shard=shard)
            self._counts['disconnects'] += 1
        elif kind == 'connected':
            # A connected status starts a fresh shard generation.  The first
            # full book after it is required before deltas can be applied.
            previous = self._shard_generation.get(shard)
            if previous is not None and generation > int(previous):
                self._mark_session_gap(
                    'status reconnected', shard=shard, generation=generation)
            self._shard_generation[shard] = generation
            self._invalidate_all('stream connected; snapshot required',
                                 shard=shard)
            self._counts['connects'] += 1
        return True

    def _apply_book(self, event: dict[str, Any], *, shard: int, generation: int,
                    received: Any, synthetic: bool = False) -> bool:
        token = _asset_id(event)
        if token is None:
            raise ValueError('book lacks asset_id')
        bids = _levels(event.get('bids'))
        asks = _levels(event.get('asks'))
        if bids and asks and max(bids) >= min(asks):
            self._counts['crossed_books'] += 1
            raise ValueError('crossed book')
        ts = _timestamp_ms(event.get('timestamp'))
        state = self._state_for(token, shard=shard, generation=generation)
        if state is None:
            return False
        if not state.get('ready') and int(state.get('shard', -1)) < 0:
            state['shard'] = int(shard)
            state['generation'] = int(generation)
        if (state.get('ready') and state.get('bids') == bids
                and state.get('asks') == asks
                and str(state.get('tick_size')) == str(event.get('tick_size') or state.get('tick_size') or '0.01')
                and str(state.get('min_order_size')) == str(event.get('min_order_size') or state.get('min_order_size') or '0')):
            # Identical levels are an idempotent refresh, but a newer server
            # timestamp must still advance the causal watermark used to
            # supersede older deltas.  Version remains unchanged because no
            # visible level changed.
            previous_book_ts = state.get('book_timestamp_ms')
            if previous_book_ts is None or ts >= int(previous_book_ts):
                state['book_timestamp_ms'] = ts
                state['last_update_ts_ms'] = max(
                    int(state.get('last_update_ts_ms') or 0), ts)
                state['last_adjacent_server_ts_ms'] = ts
                state['last_applied_server_ts_ms'] = ts
                if event.get('hash'):
                    state['book_hash'] = str(event.get('hash')).strip()
                state['synthetic'] = bool(synthetic or event.get('synthetic'))
                state['proof'] = event.get('proof')
            if received is not None:
                state['last_received_ts'] = float(received)
            return True
        old_last = state.get('last_adjacent_server_ts_ms')
        last_received = state.get('last_received_ts')
        received_value = float(received) if received is not None else None
        if (received_value is not None and last_received is not None
                and received_value < float(last_received)):
            self._counts['out_of_order_books'] += 1
            self._mark_session_anomaly('out-of-order book')
            return False
        if (old_last is not None and ts < int(old_last)
                and not (received_value is not None and last_received is not None)):
            self._counts['out_of_order_books'] += 1
            self._mark_session_anomaly('out-of-order book')
            return False
        if old_last is not None and ts < int(old_last):
            if self._reconciles_stale_book(
                    state, bids=bids, asks=asks, book_ts=ts):
                self._counts['reconciled_stale_snapshots'] += 1
                if received_value is not None:
                    state['last_received_ts'] = max(
                        float(state.get('last_received_ts') or 0.0),
                        received_value)
                    state['received_ts'] = received_value
                return True
            self._server_time_regressions += 1
            if self._current_session:
                self._session_server_time_regressions[
                    self._current_session] += 1
            if int(old_last) - ts > MAX_CAUSAL_SERVER_REGRESSION_MS:
                self._large_server_time_regressions += 1
                self._rejected_large_server_updates += 1
                if self._current_session:
                    self._session_large_server_time_regressions[
                        self._current_session] += 1
                self._mark_session_anomaly(
                    'stale snapshot overlap', completeness_failure=False)
            # REST bootstrap snapshots may be older than the last live delta.
            # They are stale, not proof that the current book is corrupt.
            return False
        if (state.get('ready')
                and state.get('book_hash') == (
                    str(event.get('hash')).strip() if event.get('hash') else None)
                and state.get('bids') == bids and state.get('asks') == asks
                and state.get('book_timestamp_ms') == ts):
            # Duplicate full-book bursts are idempotent; only receive
            # availability advances.
            state['last_received_ts'] = received_value
            return True
        state.update({
            'condition_id': event.get('market', event.get('condition_id')),
            'generation': int(generation),
            'bids': bids,
            'asks': asks,
            'ready': True,
            'repair_required': False,
            'book_hash': (str(event.get('hash')).strip()
                          if event.get('hash') else None),
            'book_timestamp_ms': ts,
            'last_update_ts_ms': max(int(old_last or 0), ts),
            'last_adjacent_server_ts_ms': ts,
            'last_applied_server_ts_ms': max(
                int(state.get('last_applied_server_ts_ms') or 0), ts),
            'last_received_ts': received_value,
            'last_applied_received_ts': received_value,
            'received_ts': received_value,
            'tick_size': str(event.get('tick_size') or state.get('tick_size') or '0.01'),
            'min_order_size': str(event.get('min_order_size') or
                                  state.get('min_order_size') or '0'),
            'error_reason': None,
            'synthetic': bool(synthetic or event.get('synthetic')),
            'proof': event.get('proof'),
            'session_id': self._current_session,
        })
        self._delta_history[str(token)].clear()
        self._delta_history_truncated[str(token)] = False
        # Apply deltas buffered while no full snapshot was available.  The
        # startup race can deliver a newer WS delta before a REST bootstrap
        # snapshot whose exchange timestamp is older.  Exchange time is
        # authoritative; receive time only orders deltas that share a server
        # timestamp.  Deltas older than the snapshot are already reflected in
        # it and must not roll the book backwards.
        pending = list(self._pending.pop(token, deque()))
        self._pending_total -= len(pending)
        ordered_pending = sorted(
            (row for row in pending
             if int(row.get('shard', shard)) == int(shard)),
            key=lambda row: (
                int(row.get('timestamp_ms') or 0),
                float(row.get('received_ts') or 0.0),
            ),
        )
        for row in ordered_pending:
            row_ts = int(row['timestamp_ms'])
            row_received = row.get('received_ts')
            if row_ts < int(state.get('last_adjacent_server_ts_ms') or 0):
                self._counts['buffered_deltas_stale'] += 1
                continue
            self._apply_delta_to_state(state, row['changes'], row_ts)
            state['last_adjacent_server_ts_ms'] = row_ts
            state['last_applied_server_ts_ms'] = max(
                int(state.get('last_applied_server_ts_ms') or 0), row_ts)
            state['last_applied_received_ts'] = row_received
            self._record_delta_history(
                state, row['changes'], timestamp_ms=row_ts,
                received_ts=row_received)
            if row_received is not None:
                state['last_received_ts'] = max(
                    float(state.get('last_received_ts') or row_received),
                    float(row_received))
            self._counts['buffered_deltas_applied'] += 1
        return True

    def _apply_delta_to_state(self, state: dict[str, Any], changes: list[dict[str, Any]],
                              timestamp_ms: int, *, advance_watermark: bool = True) -> int:
        applied = 0
        last_hash = None
        for change in changes:
            if change.get('hash'):
                last_hash = change['hash']
            levels = state['asks'] if change['side'] == 'SELL' else state['bids']
            if change['size'] == 0:
                levels.pop(change['price'], None)
            else:
                levels[change['price']] = change['size']
            applied += 1
        if applied:
            if advance_watermark:
                state['last_update_ts_ms'] = max(
                    int(state.get('last_update_ts_ms') or 0), int(timestamp_ms))
                state['last_applied_server_ts_ms'] = int(timestamp_ms)
            else:
                state['last_applied_server_ts_ms'] = max(
                    int(state.get('last_applied_server_ts_ms') or 0),
                    int(timestamp_ms))
            state['last_adjacent_server_ts_ms'] = int(timestamp_ms)
            if last_hash:
                state['book_hash'] = last_hash
        return applied

    def _parse_changes(self, event: dict[str, Any]) -> list[dict[str, Any]]:
        raw = event.get('price_changes')
        if not isinstance(raw, list) or not raw:
            raise ValueError('price_change lacks price_changes')
        event_ts = _timestamp_ms(event.get('timestamp'))
        out = []
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError('price change must be an object')
            token = _asset_id(item)
            if token is None:
                raise ValueError('price change lacks asset_id')
            side = str(item.get('side') or '').upper()
            if side not in {'BUY', 'SELL'}:
                raise ValueError('price change side must be BUY or SELL')
            out.append({
                'token': token, 'price': _price(item.get('price')),
                'size': _size(item.get('size')), 'side': side,
                'hash': str(item.get('hash')).strip() if item.get('hash') else None,
            })
        return [{**row, 'timestamp_ms': event_ts} for row in out]

    def _apply_price_change(self, event: dict[str, Any], *, shard: int,
                            generation: int, received: Any) -> bool:
        changes = self._parse_changes(event)
        by_token: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for change in changes:
            by_token[change['token']].append(change)
        applied_any = False
        for token, token_changes in by_token.items():
            existing = self.states.get(token)
            if (existing is not None
                    and int(existing.get('shard', -1)) >= 0
                    and int(existing.get('shard', -1)) != int(shard)):
                continue
            state = existing
            if state is None:
                # A pre-book delta does not prove shard ownership.  Keep a
                # pending-only placeholder until the authoritative full book
                # arrives; otherwise a duplicate delta from a sibling shard
                # can permanently misassign the token.
                state = {
                    'asset_id': token,
                    'condition_id': None,
                    'shard': -1,
                    'generation': int(generation),
                    'bids': {}, 'asks': {}, 'ready': False,
                    'repair_required': False,
                    'book_hash': None, 'book_timestamp_ms': None,
                    'last_update_ts_ms': None,
                    'last_adjacent_server_ts_ms': None,
                    'last_applied_server_ts_ms': None,
                    'last_received_ts': None,
                    'last_applied_received_ts': None,
                    'received_ts': None,
                    'tick_size': '0.01', 'min_order_size': '0',
                    'error_reason': 'initial book not received',
                    'session_id': self._current_session,
                }
                self.states[token] = state
            if not state.get('ready'):
                self._counts['deltas_without_book'] += 1
                pending = self._pending[token]
                if len(pending) >= self.max_pending_per_token:
                    dropped = pending.popleft()
                    self._pending_total -= 1
                    self._counts['pending_deltas_dropped'] += 1
                    if isinstance(dropped.get('changes'), list):
                        self._counts['pending_deltas_dropped_changes'] += len(
                            dropped['changes'])
                    if self._current_session:
                        self._mark_session_gap(
                            'pending delta capacity dropped',
                            shard=int(shard), generation=int(generation))
                if self._pending_total >= self.max_total_pending:
                    self._counts['pending_deltas_dropped'] += 1
                    self._counts['pending_total_cap_hits'] += 1
                    self._counts['pending_deltas_dropped_changes'] += len(
                        token_changes)
                    applied_any = True
                    continue
                pending.append({
                    'timestamp_ms': token_changes[0]['timestamp_ms'],
                    'received_ts': (float(received) if received is not None
                                     else None),
                    'shard': int(shard),
                    'generation': int(generation),
                    'changes': token_changes,
                })
                self._pending_total += 1
                applied_any = True
                continue
            if _changes_are_idempotent(state, token_changes):
                # Mirror the live cache: a duplicate aggregate update is a
                # no-op, not a causal gap or a server-time regression.
                if received is not None:
                    state['last_received_ts'] = max(
                        float(state.get('last_received_ts') or 0.0),
                        float(received))
                applied_any = True
                continue
            ts = token_changes[0]['timestamp_ms']
            received_value = float(received) if received is not None else None
            last_received = state.get('last_received_ts')
            book_ts = state.get('book_timestamp_ms')
            if (book_ts is not None and ts <= int(book_ts)
                    and not (received_value is not None
                             and last_received is not None
                             and received_value < float(last_received))):
                self._counts['superseded_deltas'] += 1
                if received_value is not None:
                    state['last_received_ts'] = max(
                        float(state.get('last_received_ts') or 0.0),
                        received_value)
                applied_any = True
                continue
            last = state.get('last_adjacent_server_ts_ms')
            last_received = state.get('last_received_ts')
            if (received_value is not None and last_received is not None
                    and received_value < float(last_received)):
                self._counts['out_of_order_deltas'] += 1
                self._mark_session_anomaly('out-of-order delta')
                continue
            if (last is not None and ts < int(last)
                    and not (received_value is not None
                             and last_received is not None)):
                self._counts['out_of_order_deltas'] += 1
                self._mark_session_anomaly('out-of-order delta')
                continue
            if (last is not None and ts < int(last)
                    and received_value is not None and last_received is not None):
                # The public websocket can emit updates whose millisecond
                # server timestamps regress slightly while receive order is
                # still causal, matching the live BookCache contract.  Apply
                # the received event without rolling the server-time watermark
                # backwards; retain the regression as session evidence.
                self._server_time_regressions += 1
                if self._current_session:
                    self._session_server_time_regressions[
                        self._current_session] += 1
                if int(last) - ts > MAX_CAUSAL_SERVER_REGRESSION_MS:
                    self._large_server_time_regressions += 1
                    self._rejected_large_server_updates += 1
                    if self._current_session:
                        self._session_large_server_time_regressions[
                            self._current_session] += 1
                    self._mark_session_anomaly(
                        'stale delta overlap', completeness_failure=False)
                # Older deltas are stale relative to the accepted snapshot.
                # They must not mutate the aggregate or request a repair.
                self._counts['stale_deltas'] += 1
                continue
            self._apply_delta_to_state(state, token_changes, ts)
            self._record_delta_history(
                state, token_changes, timestamp_ms=ts, received_ts=received)
            state['last_received_ts'] = received_value
            if received_value is not None:
                state['last_applied_received_ts'] = received_value
            state['received_ts'] = received_value
            state['session_id'] = self._current_session
            applied_any = True
        return applied_any

    def _apply_tick(self, event: dict[str, Any], *, shard: int,
                    generation: int, received: Any) -> bool:
        token = _asset_id(event)
        if token is None:
            raise ValueError('tick change lacks asset_id')
        new_tick = _price(event.get('new_tick_size'))
        if new_tick <= 0:
            raise ValueError('new tick must be positive')
        state = self.states.get(token)
        if (state is not None
                and int(state.get('shard', -1)) != int(shard)):
            return False
        if state is None or not state.get('ready'):
            self._counts['ticks_without_book'] += 1
            return False
        ts = _timestamp_ms(event.get('timestamp'))
        last = state.get('last_adjacent_server_ts_ms')
        last_update = state.get('last_update_ts_ms')
        last_received = state.get('last_received_ts')
        received_value = float(received) if received is not None else None
        if (received_value is not None and last_received is not None
                and received_value < float(last_received)):
            self._counts['out_of_order_ticks'] += 1
            self._mark_session_anomaly('out-of-order tick')
            return False
        if (last is not None and ts < int(last)
                and not (received_value is not None
                         and last_received is not None)):
            self._counts['out_of_order_ticks'] += 1
            self._mark_session_anomaly('out-of-order tick')
            return False
        if last is not None and ts < int(last):
            self._server_time_regressions += 1
            if self._current_session:
                self._session_server_time_regressions[
                    self._current_session] += 1
            if int(last) - ts > MAX_CAUSAL_SERVER_REGRESSION_MS:
                self._large_server_time_regressions += 1
                self._rejected_large_server_updates += 1
                if self._current_session:
                    self._session_large_server_time_regressions[
                        self._current_session] += 1
                self._mark_session_anomaly(
                    'stale tick overlap', completeness_failure=False)
            return False
        state['tick_size'] = _decimal_str(new_tick)
        state['last_update_ts_ms'] = max(int(last_update or 0), ts)
        state['last_adjacent_server_ts_ms'] = ts
        state['last_applied_server_ts_ms'] = ts
        state['last_received_ts'] = received_value
        state['last_applied_received_ts'] = received_value
        state['session_id'] = self._current_session
        state['received_ts'] = received_value
        return True

    def snapshot(self, token: str, *, top_levels: int | None = None) -> dict[str, Any] | None:
        state = self.states.get(str(token))
        if state is None:
            return None
        bids = state['bids'] if state.get('ready') else {}
        asks = state['asks'] if state.get('ready') else {}
        best_bid = max(bids) if bids else None
        best_ask = min(asks) if asks else None
        return {
            'asset_id': str(token),
            'condition_id': state.get('condition_id'),
            'shard': int(state.get('shard', -1)),
            'generation': int(state.get('generation', 0)),
            'session_id': state.get('session_id') or self._current_session,
            'ready': bool(state.get('ready')),
            'error_reason': state.get('error_reason'),
            'tick_size': state.get('tick_size'),
            'min_order_size': state.get('min_order_size'),
            'book_hash': state.get('book_hash'),
            'synthetic': bool(state.get('synthetic')),
            'proof': state.get('proof'),
            'book_timestamp_ms': state.get('book_timestamp_ms'),
            'last_update_ts_ms': state.get('last_update_ts_ms'),
            'last_applied_server_ts_ms': state.get('last_applied_server_ts_ms'),
            'received_ts': state.get('received_ts'),
            'last_received_ts': state.get('last_received_ts'),
            'last_applied_received_ts': state.get('last_applied_received_ts'),
            'best_bid': _decimal_str(best_bid) if best_bid is not None else None,
            'best_ask': _decimal_str(best_ask) if best_ask is not None else None,
            'best_bid_size': _decimal_str(bids[best_bid]) if best_bid is not None else None,
            'best_ask_size': _decimal_str(asks[best_ask]) if best_ask is not None else None,
            'bids': _ordered(bids, descending=True, limit=top_levels),
            'asks': _ordered(asks, descending=False, limit=top_levels),
        }

    def summary(self) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for session in self._manifest_order:
            if session in self._manifest_results:
                results.append(self._manifest_results[session])
            elif session == self._current_session:
                results.append(self._manifest_result(session, closed=False))
            else:
                results.append(self._manifest_result(session, closed=True))
        if (self._current_session is not None
                and self._current_session not in self._manifest_order):
            results.append(self._manifest_result(
                self._current_session, closed=False))
        verified = [r for r in results if r.get('manifest_verified')]
        snapshot_verified = [
            r for r in verified if r.get('snapshot_verified')]
        universe_fresh = [r for r in verified if r.get('universe_fresh')]
        complete = [r for r in verified if r.get('closed')
                    and r.get('session_complete')]
        incomplete = [r for r in verified if r.get('closed')
                      and not r.get('session_complete')]
        open_sessions = [r for r in verified if not r.get('closed')]
        without = len(self._manifest_without)
        invalid = len(self._manifest_invalid)
        coverage_complete = bool(
            results and verified and not without and not invalid
            and not incomplete and not open_sessions
            and len(snapshot_verified) == len(verified)
            and len(universe_fresh) == len(verified)
            and len(complete) == len(verified)
            and all(
                (not row.get('membership_epochs'))
                or (row.get('final_manifest_verified') is True
                    and row.get('membership_journal_verified') is True)
                for row in results)
        )
        manifest = {
            'sessions_with_manifest': len(verified),
            'sessions_with_verified_universe_snapshot': len(snapshot_verified),
            'sessions_with_fresh_universe': len(universe_fresh),
            'stale_universe_sessions': len(verified) - len(universe_fresh),
            'sessions_without_manifest': without,
            'verified_sessions': len(verified),
            'invalid_sessions': invalid,
            'complete_sessions': len(complete),
            'clean_sessions': sum(
                1 for row in results if row.get('session_clean') is True),
            'incomplete_sessions': len(incomplete),
            'open_sessions': len(open_sessions),
            'stop_boundary_disagreements': self._manifest_stop_disagreements,
            'coverage_complete': coverage_complete,
            'last_session': results[-1] if results else None,
            'sessions': results,
            'errors': self._manifest_errors[:20],
            'manifest_root': str(self.manifest_root) if self.manifest_root else None,
        }
        return {
            'schema': 'clob_l2_replay_summary_v1',
            'sessions': len(self._sessions),
            'boundaries': {
                'start': self._counts.get('boundary_start', 0),
                'stop': self._counts.get('boundary_stop', 0),
            },
            'implicit_session_boundaries': self._counts.get(
                'implicit_session_boundaries', 0),
            'events_after_session_change': self._counts.get(
                'events_after_session_change', 0),
            'events_after_session_stop': self._counts.get(
                'events_after_session_stop', 0),
            'connects': self._counts.get('connects', 0),
            'disconnects': self._counts.get('disconnects', 0),
            'bad_json': self._bad_json,
            'invalid_events': self._invalid_events,
            'event_counts': dict(sorted(
                (k, v) for k, v in self._counts.items()
                if k.startswith('event:') or k.startswith('unknown:'))),
            'deltas_without_book': self._counts.get('deltas_without_book', 0),
            'buffered_deltas_applied': self._counts.get('buffered_deltas_applied', 0),
            'buffered_deltas_stale': self._counts.get('buffered_deltas_stale', 0),
            'pending_deltas': self._pending_total,
            'pending_deltas_dropped': self._counts.get(
                'pending_deltas_dropped', 0),
            'pending_deltas_dropped_changes': self._counts.get(
                'pending_deltas_dropped_changes', 0),
            'pending_total_cap_hits': self._counts.get(
                'pending_total_cap_hits', 0),
            'max_pending_per_token': self.max_pending_per_token,
            'max_total_pending': self.max_total_pending,
            'out_of_order_books': self._counts.get('out_of_order_books', 0),
            'out_of_order_deltas': self._counts.get('out_of_order_deltas', 0),
            'out_of_order_ticks': self._counts.get('out_of_order_ticks', 0),
            'server_time_regressions': self._server_time_regressions,
            'superseded_deltas': self._counts.get('superseded_deltas', 0),
            'reconciled_stale_snapshots': self._counts.get(
                'reconciled_stale_snapshots', 0),
            'large_server_time_regressions': self._large_server_time_regressions,
            'rejected_large_server_updates': self._rejected_large_server_updates,
            'repair_required_tokens': sum(
                1 for state in self.states.values()
                if not state.get('ready')
                and state.get('repair_required') is True),
            'crossed_books': self._counts.get('crossed_books', 0),
            'stale_generation_events': self._counts.get(
                'stale_generation_events', 0),
            'tokens_seen': len(self.states),
            'ready_tokens': sum(1 for state in self.states.values()
                                if state.get('ready')),
            'last_received_ts': self._last_received_ts,
            'last_received_utc': _utc(self._last_received_ts),
            'manifest': manifest,
        }


def replay_files(paths: Iterable[str | Path], *, tokens: Iterable[str] | None = None,
                 session: str | None = None,
                 at: float | None = None, top_levels: int | None = None,
                 max_pending_per_token: int = 5000,
                 max_total_pending: int = 200000) -> tuple[L2Replay, dict[str, Any]]:
    replay = L2Replay(max_pending_per_token=max_pending_per_token,
                      max_total_pending=max_total_pending)
    selected = {str(t) for t in (tokens or []) if t}
    selected_session = str(session) if session not in (None, '') else None
    for raw_path in paths:
        path = Path(raw_path)
        replay.manifest_root = path.parent.resolve()
        with path.open('r', encoding='utf-8') as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    envelope = json.loads(line)
                except json.JSONDecodeError:
                    replay.process_line(line)
                    continue
                if (selected_session is not None
                        and str(envelope.get('session_id')) != selected_session):
                    continue
                if at is not None:
                    try:
                        if float(envelope.get('received_ts', 0)) > float(at):
                            continue
                    except (TypeError, ValueError, OverflowError):
                        replay.process_line(line)
                        continue
                replay.process(envelope)
    snapshots = {}
    for token in sorted(selected):
        snapshots[token] = replay.snapshot(token, top_levels=top_levels)
    return replay, snapshots


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--events', action='append', required=True,
                    help='raw L2 event file; repeat for multiple files')
    ap.add_argument('--token', action='append', default=[],
                    help='emit a final snapshot for this token; repeatable')
    ap.add_argument('--session', default=None,
                    help='process only envelopes from this session id')
    ap.add_argument('--at', type=float, default=None,
                    help='only process events with received_ts <= this epoch')
    ap.add_argument('--top-levels', type=int, default=None,
                    help='limit emitted levels; default emits all visible depth')
    ap.add_argument('--max-pending-per-token', type=int, default=5000,
                    help='pre-initial-book delta capacity per token')
    ap.add_argument('--max-total-pending', type=int, default=200000,
                    help='global pre-initial-book delta capacity')
    ap.add_argument('--out', default=None,
                    help='write JSON result atomically')
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    replay, snapshots = replay_files(
        args.events, tokens=args.token, at=args.at,
        session=args.session,
        top_levels=args.top_levels,
        max_pending_per_token=args.max_pending_per_token,
        max_total_pending=args.max_total_pending)
    result = {
        'schema': 'clob_l2_replay_v1',
        'files': [str(Path(p).resolve()) for p in args.events],
        'session': args.session,
        'at': args.at,
        'summary': replay.summary(),
        'snapshots': snapshots,
    }
    text = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + '.tmp')
        tmp.write_text(text)
        tmp.replace(target)
    sys.stdout.write(text)
    return 0 if not result['summary']['bad_json'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
