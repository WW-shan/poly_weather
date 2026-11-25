#!/usr/bin/env python3
"""Attach public L2 depth to the REST touch tape at its observation times.

The REST tape is a coarse touch stream.  This bridge keeps the existing touch
rows and adds the complete visible levels from the public market-channel replay
when both YES and NO legs are ready and no session gap has invalidated them.
It is deliberately a derived artifact: the source tape is never rewritten.
"""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable, Iterator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import book_tape
from clob_l2_replay import L2Replay


def _row_ts(row: dict[str, Any]) -> float:
    if row.get('observed_ts_ms') is not None:
        return float(row['observed_ts_ms']) / 1000.0
    return float(row['ts'])


def load_universe(path: str | Path) -> dict[str, tuple[str, str]]:
    """Read condition -> (yes_token, no_token) from a list or hist snapshots."""
    out: dict[str, tuple[str, str]] = {}
    with open(path, encoding='utf-8') as fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{lineno}: invalid JSON') from exc
            rows = payload.get('rows') if isinstance(payload, dict) else payload
            if not isinstance(rows, list):
                raise ValueError(f'{path}:{lineno}: universe rows are not a list')
            for row in rows:
                if not isinstance(row, dict):
                    continue
                cond = str(row.get('conditionId') or row.get('condition_id') or '').lower()
                yes = row.get('yes') or row.get('yes_token')
                no = row.get('no') or row.get('no_token')
                if cond and yes and no:
                    out[cond] = (str(yes), str(no))
    return out


def _raw_may_match_session(line: str, session: str | None) -> bool:
    """Cheap prefilter before JSON parsing one line from a large L2 tape.

    The full tape can be tens of gigabytes.  Most rows belong to other
    sessions.  Searching for the exact JSON value is conservative: a match
    still goes through strict parsing and the parsed value is checked again,
    while a non-match is skipped without constructing an object.
    """
    if session is None:
        return True
    return f'"session_id":"{session}"' in line or f'"session_id": "{session}"' in line


def _l2_lines(path: Path, *, session: str | None = None,
              min_received_ts: float | None = None,
              max_received_ts: float | None = None) -> Iterator[dict[str, Any]]:
    with path.open('r', encoding='utf-8') as fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            if not _raw_may_match_session(line, session):
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{lineno}: invalid L2 JSON') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: L2 row is not an object')
            if session is not None and str(row.get('session_id')) != session:
                continue
            if min_received_ts is not None or max_received_ts is not None:
                if not row.get('boundary'):
                    try:
                        received = float(row.get('received_ts'))
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if min_received_ts is not None and received < float(min_received_ts):
                        continue
                    if max_received_ts is not None and received > float(max_received_ts):
                        continue
            yield {'_source': str(path), '_lineno': lineno, 'envelope': row}


def iter_l2(paths: Iterable[str | Path], *, session: str | None = None,
           min_received_ts: float | None = None,
           max_received_ts: float | None = None) -> Iterator[dict[str, Any]]:
    streams = [_l2_lines(Path(path), session=session,
                         min_received_ts=min_received_ts,
                         max_received_ts=max_received_ts) for path in paths]
    if not streams:
        return
    if len(streams) == 1:
        yield from streams[0]
        return
    yield from heapq.merge(*streams, key=lambda item: float(
        item['envelope'].get('received_ts') or 0.0))


REST_SAME_RESPONSE = 'rest_same_response'


def _rest_depth(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Return complete same-response REST depth or a precise rejection reason.

    The REST recorder now persists the four sides returned by one ``/books``
    response.  That is a full snapshot at the response completion instant and
    is stronger than a later WS reconstruction for decision-time replay.  The
    legacy touch-only tape must still fall back to the L2 replay; it must never
    be promoted to full depth merely because a levels field is absent.

    Session identity is attached later by :func:`_bind_rest_depth_session`.
    Keeping the raw validator independent lets callers separate malformed REST
    data from a missing or inapplicable L2 manifest.
    """
    if row.get('book_depth_source') != REST_SAME_RESPONSE:
        return None, None
    missing = []
    for leg in ('yes', 'no'):
        for side in ('bid', 'ask'):
            key = f'{leg}_{side}_levels'
            if row.get(key) is None:
                missing.append(key)
    if missing:
        return None, 'incomplete REST depth: ' + ','.join(missing)
    for leg in ('yes', 'no'):
        for key in (f'{leg}_book_ts_ms', f'{leg}_book_hash'):
            if row.get(key) in (None, ''):
                return None, f'incomplete REST depth: {key}'
    try:
        observed = int(row.get('observed_ts_ms'))
    except (TypeError, ValueError, OverflowError):
        observed = None
    if observed is None or observed <= 0:
        return None, 'incomplete REST depth: observed_ts_ms'
    result: dict[str, Any] = {
        'depth_available': True,
        'depth_source': REST_SAME_RESPONSE,
        'depth_decision_ts_ms': observed,
        'depth_session_ids': [],
        'depth_last_update_ts_ms': observed,
        'depth_last_applied_server_ts_ms': observed,
        'depth_last_received_ts': float(row.get('ts') or 0.0),
        'depth_last_applied_received_ts': float(row.get('ts') or 0.0),
        'depth_causal_complete': True,
        'depth_synthetic': False,
        'depth_proof': 'same_response',
        'bids': [],
        'asks': [],
    }
    for leg in ('yes', 'no'):
        result[f'{leg}_bids'] = row[f'{leg}_bid_levels']
        result[f'{leg}_asks'] = row[f'{leg}_ask_levels']
        result[f'{leg}_depth_book_hash'] = row[f'{leg}_book_hash']
        result[f'{leg}_depth_book_timestamp_ms'] = int(row[f'{leg}_book_ts_ms'])
    return result, None


def _manifest_token_set(replay: L2Replay, session: str) -> set[str]:
    """Read the verified content-addressed token set for one replay session.

    ``L2Replay._register_manifest`` has already checked the manifest digest,
    schema, session identity, shard coverage and token-set digest when the
    start boundary was processed.  This helper only materializes that verified
    membership for a REST row.  Any failure is an explicit rejection, never an
    empty set that could make a membership check accidentally pass.
    """
    if replay.manifest_root is None:
        raise ValueError('manifest root unavailable')
    manifest_path = replay.manifest_root / 'session_manifests' / f'{session}.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if str(manifest.get('session_id')) != session:
        raise ValueError('manifest session id mismatch')
    token_ref = manifest.get('token_universe')
    if not isinstance(token_ref, dict):
        raise ValueError('manifest token universe missing')
    ref_path = token_ref.get('path')
    ref_sha = token_ref.get('sha256')
    if not isinstance(ref_path, str) or not ref_path or not isinstance(ref_sha, str):
        raise ValueError('manifest token universe reference invalid')
    root = replay.manifest_root.resolve()
    # Manifest references may be relative to the artifact root (the real
    # collector format) or to the session_manifests directory (legacy/test
    # fixtures).  Accept only paths that stay inside the manifest root.
    raw_ref = Path(ref_path)
    candidates = (
        (root / raw_ref).resolve(),
        (root / 'session_manifests' / raw_ref).resolve(),
    )
    target = next((path for path in candidates if path.is_file()), None)
    if target is None:
        raise ValueError(f'manifest token universe unavailable: {ref_path}')
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError('manifest token universe escapes root') from exc
    payload = target.read_bytes()
    if hashlib.sha256(payload).hexdigest() != ref_sha.lower():
        raise ValueError('manifest token universe digest mismatch')
    token_doc = json.loads(payload.decode('utf-8'))
    if (not isinstance(token_doc, dict)
            or token_doc.get('schema') != 'poly_weather.clob_l2_token_universe_v1'):
        raise ValueError('manifest token universe schema mismatch')
    # v2/v3 manifests use the content-addressed token set; v1 manifests use
    # inline `tokens`.  A REST row cannot prove session membership from a v1
    # manifest with this helper, so reject it explicitly rather than silently
    # treating an empty/invalid set as membership.
    if session not in replay._manifest_verified:
        raise ValueError('session manifest is not verified')
    tokens = token_doc.get('tokens')
    if not isinstance(tokens, list) or not tokens:
        raise ValueError('manifest token universe is empty')
    normalized = {str(token) for token in tokens if token}
    if len(normalized) != len(tokens):
        raise ValueError('manifest token universe contains invalid tokens')
    if token_ref.get('token_count') is not None and token_ref['token_count'] != len(tokens):
        raise ValueError('manifest token universe count mismatch')
    return normalized


def _session_bounds(paths: Iterable[str | Path],
                    session: str | None
                    ) -> tuple[float | None, float | None, str | None,
                               int | None]:
    """Return the selected session's verified boundary interval and digest."""
    if not session:
        return None, None, None, None
    start: float | None = None
    stop: float | None = None
    manifest_sha: str | None = None
    registered_tokens: int | None = None
    for path in paths:
        with Path(path).open(encoding='utf-8') as fh:
            for line in fh:
                if '"boundary"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(row, dict) or row.get('session_id') != session:
                    continue
                boundary = row.get('boundary')
                if boundary not in {'start', 'stop'}:
                    continue
                try:
                    received = float(row.get('received_ts'))
                except (TypeError, ValueError, OverflowError):
                    continue
                if boundary == 'start':
                    start = received if start is None else min(start, received)
                    raw_registered = row.get('registered_tokens')
                    if isinstance(raw_registered, int) and not isinstance(raw_registered, bool):
                        if registered_tokens is not None and raw_registered != registered_tokens:
                            raise ValueError('conflicting start-boundary registered token counts')
                        registered_tokens = raw_registered
                    declared = row.get('manifest_sha256')
                    if isinstance(declared, str) and declared:
                        if manifest_sha is not None and declared.lower() != manifest_sha.lower():
                            raise ValueError(
                                'conflicting start-boundary manifest digests')
                        manifest_sha = declared.lower()
                else:
                    stop = received if stop is None else max(stop, received)
    return start, stop, manifest_sha, registered_tokens


def _bind_rest_depth_session(
        depth: dict[str, Any], *, row: dict[str, Any], replay: L2Replay,
        session: str | None, tokens: tuple[str, str],
        session_start_ts: float | None = None,
        session_stop_ts: float | None = None,
        session_manifest_sha: str | None = None,
        session_registered_tokens: int | None = None) -> str | None:
    """Bind a same-response REST snapshot to one verified L2 session.

    A REST response is complete independently of the WS feed, but a fill gate
    also requires two matching session identities.  The identity is usable only
    when the requested session has a verified manifest, both YES/NO tokens are
    members of that manifest, and the REST observation lies inside the
    session's start/stop window.  The manifest itself is created locally just
    before the start boundary, so ``created_at_epoch`` is a conservative lower
    bound for rows that could have been observed under that session.
    """
    if not session:
        return 'session manifest unavailable: --session is required for REST depth'
    if session_start_ts is None:
        return 'session manifest unavailable: start boundary is missing'
    if not session_manifest_sha:
        return 'session manifest unavailable: start boundary does not commit a manifest digest'
    # The manifest is content-addressed and authenticated independently of
    # whether the start envelope carried its reference.  The builder must not
    # accept a bare session id: the file itself, its token set and the
    # session's active interval are all part of the evidence.
    manifest_path = replay.manifest_root / 'session_manifests' / f'{session}.json'
    try:
        payload = manifest_path.read_bytes()
        actual_sha = hashlib.sha256(payload).hexdigest()
        if actual_sha != session_manifest_sha.lower():
            return 'session manifest unavailable: start-boundary digest mismatch'
        manifest = json.loads(payload.decode('utf-8'))
        if str(manifest.get('session_id')) != session:
            return f'session manifest unavailable: session id mismatch'
        expected = _manifest_token_set(replay, session)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return f'session manifest unavailable: {exc}'
    try:
        created = float(manifest.get('created_at_epoch'))
    except (TypeError, ValueError, OverflowError):
        return 'session manifest unavailable: created_at_epoch is invalid'
    if created <= 0:
        return 'session manifest unavailable: created_at_epoch is invalid'
    if session_registered_tokens is not None and session_registered_tokens != len(expected):
        return ('session manifest unavailable: start boundary registered token '
                'count disagrees with manifest')
    missing = [token for token in tokens if token not in expected]
    if missing:
        return f'session manifest omits token(s): {missing[0]}'
    try:
        observed = float(row.get('observed_ts_ms')) / 1000.0
    except (TypeError, ValueError, OverflowError):
        return 'incomplete REST depth: observed_ts_ms'
    if session_start_ts is not None and observed < session_start_ts - 1e-9:
        return 'REST observation precedes verified session start boundary'
    if observed < created - 1e-9:
        return 'REST observation precedes verified session manifest'
    if session_stop_ts is not None and observed > session_stop_ts + 1e-9:
        return 'REST observation follows verified session window'
    depth['depth_session_ids'] = [session, session]
    depth['depth_session_manifest_sha256'] = hashlib.sha256(
        manifest_path.read_bytes()).hexdigest()
    return None


def _depth(snapshot: dict[str, Any] | None, *,
           source_error: str | None = None) -> dict[str, Any]:
    if source_error:
        return {
            'depth_available': False,
            'depth_missing_reason': f'incomplete provenance: {source_error}',
        }
    if not snapshot or not snapshot.get('ready'):
        return {'depth_available': False,
                'depth_missing_reason': (
                    snapshot.get('error_reason') if snapshot else 'token not seen')}
    missing = []
    if not isinstance(snapshot.get('session_id'), str) or not snapshot.get('session_id'):
        missing.append('session_id')
    if not isinstance(snapshot.get('book_hash'), str) or not snapshot.get('book_hash'):
        missing.append('book_hash')
    for key in ('book_timestamp_ms', 'last_update_ts_ms',
                'last_applied_server_ts_ms'):
        value = snapshot.get(key)
        if (not isinstance(value, int) or isinstance(value, bool)
                or value <= 0):
            missing.append(key)
    for key in ('last_received_ts', 'last_applied_received_ts'):
        value = snapshot.get(key)
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            number = float('nan')
        if not math.isfinite(number) or number <= 0:
            missing.append(key)
    if missing:
        return {
            'depth_available': False,
            'depth_missing_reason': 'incomplete provenance: ' + ','.join(missing),
        }
    return {
        'depth_available': True,
        'depth_session_id': snapshot.get('session_id'),
        'depth_last_update_ts_ms': snapshot.get('last_update_ts_ms'),
        'depth_last_applied_server_ts_ms': snapshot.get(
            'last_applied_server_ts_ms'),
        'depth_last_received_ts': snapshot.get('last_received_ts'),
        'depth_last_applied_received_ts': snapshot.get(
            'last_applied_received_ts'),
        'depth_book_timestamp_ms': snapshot.get('book_timestamp_ms'),
        'depth_book_hash': snapshot.get('book_hash'),
        'depth_synthetic': bool(snapshot.get('synthetic')),
        'depth_proof': snapshot.get('proof'),
        'bids': snapshot.get('bids') or [],
        'asks': snapshot.get('asks') or [],
    }


def _receive_ts(envelope: dict[str, Any]) -> float | None:
    try:
        value = float(envelope.get('received_ts'))
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _server_ts_ms(envelope: dict[str, Any]) -> int | None:
    """Return the exchange state clock for one stream envelope, if present.

    Boundaries and status rows have no book clock.  Book and delta events carry
    the exchange timestamp used by the replay; this is distinct from the local
    receive clock and must be the sole watermark in server-time mode.
    """
    event = envelope.get('event')
    if not isinstance(event, dict):
        return None
    raw = event.get('timestamp')
    try:
        value = int(str(raw))
    except (TypeError, ValueError, OverflowError):
        return None
    if value < 100_000_000_000:
        return None
    return value


def _is_control_event(envelope: dict[str, Any]) -> bool:
    """Return whether a row changes stream lifecycle rather than book data."""
    return envelope.get('boundary') is not None or envelope.get('event') is None


def _has_server_clock(envelope: dict[str, Any]) -> bool:
    """Return whether a data event carries a valid exchange clock."""
    return _server_ts_ms(envelope) is not None


def _event_tokens(envelope: dict[str, Any]) -> set[str]:
    event = envelope.get('event')
    if not isinstance(event, dict):
        return set()
    event_type = str(event.get('event_type') or event.get('type') or '')
    if event_type == 'price_change':
        raw = event.get('price_changes')
        if not isinstance(raw, list):
            return set()
        return {
            str(item.get('asset_id') or item.get('token_id'))
            for item in raw
            if isinstance(item, dict)
            and (item.get('asset_id') is not None
                 or item.get('token_id') is not None)
        }
    value = event.get('asset_id', event.get('token_id'))
    if value is None:
        return set()
    token = str(value)
    return {token} if token else set()


def _requires_book_state(envelope: dict[str, Any]) -> bool:
    event = envelope.get('event')
    if not isinstance(event, dict):
        return True
    event_type = str(event.get('event_type') or event.get('type') or '')
    return event_type in {'book', 'book_empty', 'price_change', 'tick_size_change'}




def _top(levels: list[dict[str, Any]], *, descending: bool) -> tuple[float | None, float | None]:
    if not levels:
        return None, None
    try:
        row = sorted(levels, key=lambda item: float(item['price']),
                     reverse=descending)[0]
        return float(row['price']), float(row['size'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None, None


def _both_max(values: list[Any]) -> Any:
    """Return max(optional values) only when every leg has the field."""
    if any(value is None for value in values):
        return None
    return max(values)


def _both_max_ms(values: list[Any]) -> int | None:
    parsed = []
    for value in values:
        if value is None:
            return None
        try:
            parsed.append(int(value))
        except (TypeError, ValueError, OverflowError):
            return None
    return max(parsed)


def _all_levels_match(row: dict[str, Any], leg: str, suffix: str,
                     levels: list[dict[str, Any]]) -> bool:
    """Check every REST level against the complete L2 side when present.

    The REST tape stores a complete depth side under ``<leg>_<suffix>_levels``
    in the richer schema.  When that field is absent, only the touch fields
    are observable; the caller must treat the row as touch-only rather than
    invent a full-depth claim.  When the list exists, every price and size
    must agree, preserving order and rejecting extra/missing L2 levels.
    """
    expected = row.get(f'{leg}_{suffix}_levels')
    if expected is None:
        # Walk every observed L2 level against any per-level sidecar on the
        # REST row.  The legacy touch tape has no deeper expected values, so
        # only a complete-list assertion can reject an L2 side whose levels
        # do not correspond to the snapshot.  A scalar touch alone is handled
        # by the caller's touch check and is never promoted to full depth.
        return True
    if not isinstance(expected, list):
        return False
    try:
        exp_rows = sorted(
            ((float(item['price']), float(item['size']))
             for item in expected if isinstance(item, dict) and float(item['size']) > 0),
            key=lambda item: item[0],
            reverse=(suffix == 'bid'))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    try:
        got_rows = sorted(
            ((float(item['price']), float(item['size']))
             for item in levels if isinstance(item, dict) and float(item['size']) > 0),
            key=lambda item: item[0],
            reverse=(suffix == 'bid'))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    if len(exp_rows) != len(got_rows):
        return False
    return all(abs(px - gx) <= 1e-9 and abs(sz - gz) <= 1e-9
               for (px, sz), (gx, gz) in zip(exp_rows, got_rows))


def _touch_mismatch(row: dict[str, Any], dy: dict[str, Any],
                    dn: dict[str, Any]) -> list[str]:
    out = []
    for leg, depth in (('yes', dy), ('no', dn)):
        bid_px, bid_sz = _top(depth.get('bids') or [], descending=True)
        ask_px, ask_sz = _top(depth.get('asks') or [], descending=False)
        for suffix, px, size in (('bid', bid_px, bid_sz),
                                 ('ask', ask_px, ask_sz)):
            try:
                expected_px = float(row[f'{leg}_{suffix}'])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if px is None or abs(px - expected_px) > 1e-9:
                out.append(f'{leg}_{suffix}_price')
                continue
            if row.get(f'{leg}_{suffix}_sz') is not None:
                try:
                    expected_sz = float(row[f'{leg}_{suffix}_sz'])
                except (TypeError, ValueError, OverflowError):
                    out.append(f'{leg}_{suffix}_size')
                    continue
                if size is None or abs(size - expected_sz) > 1e-9:
                    out.append(f'{leg}_{suffix}_size')
        for suffix in ('bid', 'ask'):
            if row.get(f'{leg}_{suffix}_levels') is not None:
                levels = depth.get('bids' if suffix == 'bid' else 'asks') or []
                if not _all_levels_match(row, leg, suffix, levels):
                    out.append(f'{leg}_{suffix}_levels')
    return out


def build_depth_tape(*, books: str | Path, empty_books: str | Path | None,
                     universe: str | Path, l2_events: Iterable[str | Path],
                     out: str | Path, session: str | None = None,
                     min_received_ts: float | None = None,
                     max_received_ts: float | None = None,
                     books_min_ts: float | None = None,
                     books_max_ts: float | None = None,
                     match_server_time: bool = False,
                     manifest_root: str | Path | None = None) -> dict[str, Any]:
    event_paths = [str(p) for p in l2_events]
    mapping = load_universe(universe)
    # Server-time mode consumes a bounded receive window separately from the
    # causal replay.  The raw receive filter is local-clock based and would
    # otherwise drop rows whose exchange clock is still usable at a REST
    # observation.  Keep the complete selected session for this mode; the
    # output row window remains independently bounded by books_*_ts.
    stream_min_received = None if match_server_time else min_received_ts
    stream_max_received = None if match_server_time else max_received_ts
    l2_iter = iter(iter_l2(
        event_paths, session=session, min_received_ts=stream_min_received,
        max_received_ts=stream_max_received))
    pending = next(l2_iter, None)
    replay = L2Replay(max_pending_per_token=5000,
                      max_total_pending=200000)
    replay.manifest_root = (Path(manifest_root).resolve() if manifest_root
                            else Path(event_paths[0]).resolve().parent)
    session_start_ts, session_stop_ts, session_manifest_sha, session_registered_tokens = _session_bounds(
        event_paths, session)
    # A session selector is an observation-window selector when the session
    # has an authentic manifest.  Historical/no-manifest fixtures are still
    # processed so the normal fail-closed REST provenance checks can explain
    # why their rows are unavailable.  The manifest is created just before the
    # start boundary, so it is a conservative lower bound.
    if session is not None:
        manifest_path = replay.manifest_root / 'session_manifests' / f'{session}.json'
        manifest_created = None
        if manifest_path.exists():
            try:
                manifest_payload = json.loads(manifest_path.read_text())
                manifest_created = float(manifest_payload.get('created_at_epoch'))
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f'cannot derive session REST window from manifest: {exc}') from exc
            if manifest_created <= 0:
                raise ValueError('session manifest created_at_epoch is invalid')
        if manifest_created is not None:
            session_window_start = max(
                manifest_created,
                session_start_ts if session_start_ts is not None else manifest_created)
            # The session start bounds the output.  The manifest creation is
            # only the lower bound used by the per-row binder.  Rows between
            # these two instants must remain visible so that binder can reject
            # them with its precise reason.
            session_output_start = (session_start_ts
                                    if session_start_ts is not None
                                    else manifest_created)
            if books_min_ts is not None:
                session_output_start = max(
                    session_output_start, float(books_min_ts))
            books_min_ts = session_output_start
            if session_stop_ts is not None:
                books_max_ts = (session_stop_ts if books_max_ts is None
                                else min(float(books_max_ts), session_stop_ts))
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)

    # A builder run is a bounded observation, not a complete stream replay:
    # rows after the requested REST window must not be applied while building
    # an earlier row.  The final drain below is only for terminal provenance.
    def row_server_ms(row: dict[str, Any], ts: float) -> int:
        raw = row.get('observed_ts_ms')
        if raw is not None:
            try:
                value = int(raw)
                if value > 0:
                    return value
            except (TypeError, ValueError, OverflowError):
                pass
        return int(float(ts) * 1000)
    tmp = target.with_name(target.name + f'.{os.getpid()}.tmp')
    rows = available = empty_rows = top_mismatches = 0
    out_of_scope_empty_rows = 0
    unordered_events = 0
    unordered_tokens: set[str] = set()
    source_errors: dict[str, str] = {}
    global_source_error: str | None = None
    pending_drop_seen = 0
    missing_conditions: set[str] = set()
    def advance_to(ts: float, *, server_ms: int | None = None) -> None:
        nonlocal pending, unordered_events, global_source_error, pending_drop_seen
        while pending is not None:
            envelope = pending['envelope']
            event_ts = _receive_ts(envelope)
            if event_ts is None:
                unordered_events += 1
                tokens = _event_tokens(envelope)
                unordered_tokens.update(tokens)
                reason = 'last_received_ts missing or invalid'
                if _requires_book_state(envelope) and tokens:
                    for token in tokens:
                        source_errors[token] = reason
                else:
                    global_source_error = reason
                pending = next(l2_iter, None)
                continue
            if match_server_time:
                # Select book/delta rows by exchange clock.  A late-logged WS
                # row is still usable when its exchange clock is <= the REST
                # observation clock; local receive latency alone is not a
                # reason to discard it.  A genuinely future exchange event
                # (watermark > observation) is deferred.
                #
                # Lifecycle rows have no exchange clock and remain ordered by
                # local receive time.  The builder emits its depth row at the
                # REST observation point and never consumes a later stop
                # boundary, which preserves the state visible at that point.
                if _is_control_event(envelope):
                    if server_ms is None and event_ts > ts:
                        break
                else:
                    watermark = _server_ts_ms(envelope)
                    if watermark is None:
                        # Malformed data is an integrity failure, not future
                        # server state.  Mark affected tokens and continue.
                        unordered_events += 1
                        tokens = _event_tokens(envelope)
                        unordered_tokens.update(tokens)
                        reason = 'server timestamp missing or invalid'
                        if _requires_book_state(envelope) and tokens:
                            for token in tokens:
                                source_errors[token] = reason
                        else:
                            global_source_error = reason
                        pending = next(l2_iter, None)
                        continue
                    # ``server_ms`` is the REST observation watermark.  A
                    # data event at the exact same exchange millisecond is
                    # causally included; a strictly newer one is deferred.
                    if int(watermark) > int(server_ms):
                        break
            elif event_ts > ts:
                break
            applied = replay.process(envelope)
            event = envelope.get('event')
            event_type = (str(event.get('event_type') or event.get('type') or '')
                          if isinstance(event, dict) else '')
            if applied and event_type in {'book', 'book_empty'}:
                for token in _event_tokens(envelope):
                    source_errors.pop(token, None)
            # summary() walks every token/session to build the public report.
            # Calling it per event turns depth construction into
            # O(events * tokens); the counter itself is already maintained by
            # the replay engine.
            dropped_now = int(
                replay._counts.get('pending_deltas_dropped_changes', 0))
            if dropped_now > pending_drop_seen:
                # A compact token-level feed can drop pre-book deltas before a
                # snapshot arrives.  Those dropped rows are not recoverable
                # from the retained tape, so every later depth claim for this
                # token is unknown until a fresh full book replaces it.
                for token in _event_tokens(envelope):
                    state = replay.states.get(token)
                    if state is not None and not state.get('ready'):
                        source_errors[token] = 'pending delta capacity dropped'
                pending_drop_seen = dropped_now
            if (not applied and event_type in {
                    'book', 'book_empty', 'price_change', 'tick_size_change'}):
                reason = 'event rejected by replay integrity check'
                tokens = _event_tokens(envelope)
                for token in tokens:
                    state = replay.states.get(token)
                    if state is not None and state.get('repair_required') is True:
                        source_errors[token] = reason
            if envelope.get('boundary') in {'start', 'stop'}:
                source_errors.clear()
                global_source_error = None
            pending = next(l2_iter, None)

    try:
        with tmp.open('w', encoding='utf-8') as fh:
            for _src, _lineno, row in book_tape.iter_rows(
                    str(books), str(empty_books) if empty_books else None,
                    strict=True):
                ts = _row_ts(row)
                if books_min_ts is not None and ts < float(books_min_ts):
                    continue
                if books_max_ts is not None and ts > float(books_max_ts):
                    continue
                rows += 1
                if row.get('empty') is True:
                    advance_to(ts, server_ms=(row_server_ms(row, ts)
                                              if match_server_time else None))
                    empty_rows += 1
                    if str(row.get('cond') or '').lower() not in mapping:
                        out_of_scope_empty_rows += 1
                    fh.write(json.dumps(dict(row, depth_available=False,
                                             depth_missing_reason='empty row'),
                                        sort_keys=True, separators=(',', ':')) + '\n')
                    continue
                # REST snapshots are completed at ``observed_ts_ms``.  In
                # server-time mode this is the watermark for exchange state,
                # not the local receive clock.  Legacy rows fall back to ``ts``.
                advance_to(ts, server_ms=row_server_ms(row, ts)
                           if match_server_time else None)
                cond = str(row.get('cond') or '').lower()
                pair = mapping.get(cond)
                outrow = dict(row)
                if not pair:
                    outrow.update(depth_available=False,
                                  depth_missing_reason='condition absent from universe')
                    missing_conditions.add(cond)
                else:
                    yes, no = pair
                    rest_depth, rest_error = _rest_depth(row)
                    sy = replay.snapshot(yes)
                    sn = replay.snapshot(no)
                    dy = _depth(sy, source_error=(
                        global_source_error or source_errors.get(yes)))
                    dn = _depth(sn, source_error=(
                        global_source_error or source_errors.get(no)))
                    if match_server_time:
                        # Server-time mode advances before every REST row, not
                        # only when a preliminary depth happens to exist.  The
                        # second advance previously used the local clock and
                        # could either include future exchange state or leave
                        # the snapshot behind.  Re-advance by the same server
                        # watermark and then re-evaluate both legs.
                        advance_to(ts, server_ms=row_server_ms(row, ts))
                        # REST ``ts`` records when the response became fully
                        # readable; L2 server timestamps record exchange state
                        # time.  Comparing those clocks directly creates false
                        # top mismatches across network latency.  When the
                        # caller opts in, replay only through the exchange
                        # timestamp and compare like with like.
                        dy = _depth(replay.snapshot(yes), source_error=(
                            global_source_error or source_errors.get(yes)))
                        dn = _depth(replay.snapshot(no), source_error=(
                            global_source_error or source_errors.get(no)))
                    if rest_error:
                        outrow.update({
                            'depth_available': False,
                            'depth_missing_reason': rest_error,
                        })
                        missing_conditions.add(cond)
                    elif rest_depth is not None:
                        yes_depth = {
                            'bids': rest_depth['yes_bids'],
                            'asks': rest_depth['yes_asks'],
                        }
                        no_depth = {
                            'bids': rest_depth['no_bids'],
                            'asks': rest_depth['no_asks'],
                        }
                        mismatch = _touch_mismatch(row, yes_depth, no_depth)
                        if mismatch:
                            top_mismatches += 1
                            outrow.update({
                                'depth_available': False,
                                'depth_missing_reason':
                                    'top mismatch: ' + ','.join(mismatch),
                            })
                            missing_conditions.add(cond)
                        else:
                            bind_error = _bind_rest_depth_session(
                                rest_depth, row=row, replay=replay,
                                session=session, tokens=(yes, no),
                                session_start_ts=session_start_ts,
                                session_stop_ts=session_stop_ts,
                                session_manifest_sha=session_manifest_sha,
                                session_registered_tokens=session_registered_tokens)
                            if bind_error:
                                outrow.update({
                                    'depth_available': False,
                                    'depth_missing_reason': bind_error,
                                })
                                missing_conditions.add(cond)
                                fh.write(json.dumps(outrow, sort_keys=True,
                                                    separators=(',', ':')) + '\n')
                                continue
                            available += 1
                            outrow.update({
                                'depth_available': True,
                                'depth_source': REST_SAME_RESPONSE,
                                'depth_session_ids': rest_depth[
                                    'depth_session_ids'],
                                'depth_session_manifest_sha256': rest_depth[
                                    'depth_session_manifest_sha256'],
                                'depth_last_update_ts_ms':
                                    rest_depth['depth_last_update_ts_ms'],
                                # Explicit snapshot locator for external
                                # verification and point-in-time replay.
                                'depth_locator': {
                                    'source': REST_SAME_RESPONSE,
                                    'session_id': session,
                                    'manifest_sha256': rest_depth[
                                        'depth_session_manifest_sha256'],
                                    'observed_ts_ms': rest_depth[
                                        'depth_decision_ts_ms'],
                                    'yes_book_hash': rest_depth[
                                        'yes_depth_book_hash'],
                                    'no_book_hash': rest_depth[
                                        'no_depth_book_hash'],
                                    'yes_book_ts_ms': rest_depth[
                                        'yes_depth_book_timestamp_ms'],
                                    'no_book_ts_ms': rest_depth[
                                        'no_depth_book_timestamp_ms'],
                                },
                                'depth_last_applied_server_ts_ms':
                                    rest_depth['depth_decision_ts_ms'],
                                'depth_last_received_ts':
                                    rest_depth['depth_last_received_ts'],
                                'depth_last_applied_received_ts':
                                    rest_depth['depth_last_applied_received_ts'],
                                # Replay consumers intentionally read
                                # leg-level clock provenance.  A REST
                                # response is one decision snapshot, so both
                                # legs share the observation clock.
                                'yes_depth_last_update_ts_ms':
                                    rest_depth['depth_decision_ts_ms'],
                                'no_depth_last_update_ts_ms':
                                    rest_depth['depth_decision_ts_ms'],
                                'yes_depth_last_applied_server_ts_ms':
                                    rest_depth['depth_decision_ts_ms'],
                                'no_depth_last_applied_server_ts_ms':
                                    rest_depth['depth_decision_ts_ms'],
                                'yes_depth_last_received_ts':
                                    rest_depth['depth_last_received_ts'],
                                'no_depth_last_received_ts':
                                    rest_depth['depth_last_received_ts'],
                                'yes_depth_last_applied_received_ts':
                                    rest_depth['depth_last_applied_received_ts'],
                                'no_depth_last_applied_received_ts':
                                    rest_depth['depth_last_applied_received_ts'],
                                'depth_causal_complete': True,
                                'depth_decision_ts_ms':
                                    rest_depth['depth_decision_ts_ms'],
                                'yes_bid_levels': rest_depth['yes_bids'],
                                'yes_ask_levels': rest_depth['yes_asks'],
                                'no_bid_levels': rest_depth['no_bids'],
                                'no_ask_levels': rest_depth['no_asks'],
                                'yes_book_hash': rest_depth[
                                    'yes_depth_book_hash'],
                                'no_book_hash': rest_depth[
                                    'no_depth_book_hash'],
                                'yes_book_ts_ms': rest_depth[
                                    'yes_depth_book_timestamp_ms'],
                                'no_book_ts_ms': rest_depth[
                                    'no_depth_book_timestamp_ms'],
                                'yes_depth_synthetic': False,
                                'no_depth_synthetic': False,
                                'depth_synthetic': False,
                                'yes_depth_proof': 'same_response',
                                'no_depth_proof': 'same_response',
                                'depth_proofs': [
                                    'same_response', 'same_response'],
                            })
                    elif dy.get('depth_available') and dn.get('depth_available'):
                        mismatch = _touch_mismatch(row, dy, dn)
                        if mismatch:
                            top_mismatches += 1
                            outrow.update({
                                'depth_available': False,
                                'depth_missing_reason':
                                    'top mismatch: ' + ','.join(mismatch),
                            })
                            missing_conditions.add(cond)
                        else:
                            available += 1
                            outrow.update({
                                'depth_available': True,
                                'depth_session_ids': [
                                    dy['depth_session_id'], dn['depth_session_id']],
                                'depth_last_update_ts_ms': max(
                                    int(dy['depth_last_update_ts_ms'] or 0),
                                    int(dn['depth_last_update_ts_ms'] or 0)),
                                'yes_depth_last_update_ts_ms': dy[
                                    'depth_last_update_ts_ms'],
                                'no_depth_last_update_ts_ms': dn[
                                    'depth_last_update_ts_ms'],
                                'depth_last_applied_server_ts_ms': (
                                    _both_max_ms([
                                        dy['depth_last_applied_server_ts_ms'],
                                        dn['depth_last_applied_server_ts_ms'],
                                    ])),
                                'depth_last_received_ts': _both_max([
                                    dy['depth_last_received_ts'],
                                    dn['depth_last_received_ts'],
                                ]),
                                'depth_last_applied_received_ts': _both_max([
                                    dy['depth_last_applied_received_ts'],
                                    dn['depth_last_applied_received_ts'],
                                ]),
                                'yes_depth_last_received_ts': dy[
                                    'depth_last_received_ts'],
                                'no_depth_last_received_ts': dn[
                                    'depth_last_received_ts'],
                                'yes_depth_last_applied_server_ts_ms': dy[
                                    'depth_last_applied_server_ts_ms'],
                                'no_depth_last_applied_server_ts_ms': dn[
                                    'depth_last_applied_server_ts_ms'],
                                'yes_depth_last_applied_received_ts': dy[
                                    'depth_last_applied_received_ts'],
                                'no_depth_last_applied_received_ts': dn[
                                    'depth_last_applied_received_ts'],
                                'depth_causal_complete': all(value is not None for value in (
                                    dy['depth_last_received_ts'],
                                    dn['depth_last_received_ts'],
                                    dy['depth_last_applied_server_ts_ms'],
                                    dn['depth_last_applied_server_ts_ms'],
                                )),
                                'yes_bid_levels': dy['bids'],
                                'yes_ask_levels': dy['asks'],
                                'no_bid_levels': dn['bids'],
                                'no_ask_levels': dn['asks'],
                                'yes_book_hash': dy['depth_book_hash'],
                                'no_book_hash': dn['depth_book_hash'],
                                'yes_book_ts_ms': dy['depth_book_timestamp_ms'],
                                'no_book_ts_ms': dn['depth_book_timestamp_ms'],
                                'yes_depth_synthetic': dy['depth_synthetic'],
                                'no_depth_synthetic': dn['depth_synthetic'],
                                'yes_depth_proof': dy['depth_proof'],
                                'no_depth_proof': dn['depth_proof'],
                                'depth_synthetic': bool(
                                    dy['depth_synthetic'] or dn['depth_synthetic']),
                                'depth_proofs': [
                                    dy['depth_proof'], dn['depth_proof']],
                            })
                    else:
                        outrow.update({
                            'depth_available': False,
                            'depth_missing_reason': (
                                f'yes:{dy.get("depth_missing_reason")};'
                                f'no:{dn.get("depth_missing_reason")}'),
                        })
                        missing_conditions.add(cond)
                fh.write(json.dumps(outrow, sort_keys=True,
                                    separators=(',', ':')) + '\n')
            # A bounded receive window must still expose the target session's
            # terminal boundary.  Ordinary events after the last touch row are
            # irrelevant to the derived depth, but a stop boundary is replay
            # provenance and must not be silently lost.
            # Drain every remaining row in causal receive order.  Ordinary
            # events after the last REST touch can change the final book and
            # therefore the session manifest, so silently skipping them would
            # make coverage look complete over a different terminal state.
            while pending is not None:
                replay.process(pending['envelope'])
                pending = next(l2_iter, None)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    scoped = {
        'in_scope_rows': 0,
        'in_scope_empty_rows': 0,
        'in_scope_nonempty_rows': 0,
        'in_scope_depth_available': 0,
        'in_scope_depth_missing': 0,
        'in_scope_top_mismatches': 0,
        'out_of_scope_nonempty_rows': 0,
    }
    scoped_missing_conditions: set[str] = set()
    out_of_scope_nonempty_conditions: set[str] = set()
    with target.open(encoding='utf-8') as fh:
        for line in fh:
            row = json.loads(line)
            cond = str(row.get('cond') or '').lower()
            if cond not in mapping:
                if row.get('empty') is not True:
                    scoped['out_of_scope_nonempty_rows'] += 1
                    out_of_scope_nonempty_conditions.add(cond)
                continue
            scoped['in_scope_rows'] += 1
            if row.get('empty') is True:
                scoped['in_scope_empty_rows'] += 1
                continue
            scoped['in_scope_nonempty_rows'] += 1
            if row.get('depth_available') is True:
                scoped['in_scope_depth_available'] += 1
            else:
                scoped['in_scope_depth_missing'] += 1
                scoped_missing_conditions.add(cond)
                reason = str(row.get('depth_missing_reason') or '')
                if reason.startswith('top mismatch:'):
                    scoped['in_scope_top_mismatches'] += 1
    scoped['in_scope_depth_coverage'] = (
        scoped['in_scope_depth_available'] / scoped['in_scope_nonempty_rows']
        if scoped['in_scope_nonempty_rows'] else None)
    summary = {
        'schema': 'poly_weather_l2_depth_tape_summary_v1',
        'books': str(Path(books).resolve()),
        'l2_events': [str(Path(p).resolve()) for p in event_paths],
        'session': session,
        'min_received_ts': min_received_ts,
        'max_received_ts': max_received_ts,
        'books_min_ts': books_min_ts,
        'books_max_ts': books_max_ts,
        'match_server_time': bool(match_server_time),
        'manifest_root': str(replay.manifest_root),
        'out': str(target.resolve()),
        'rows': rows,
        'empty_rows': empty_rows,
        'out_of_scope_empty_rows': out_of_scope_empty_rows,
        'depth_available': available,
        'depth_missing': scoped['in_scope_depth_missing'],
        'depth_top_mismatches': scoped['in_scope_top_mismatches'],
        'raw_depth_missing_candidates': rows - empty_rows - available,
        **scoped,
        'l2_unordered_events': unordered_events,
        'l2_unordered_tokens': len(unordered_tokens),
        'missing_conditions': sorted(scoped_missing_conditions),
        'out_of_scope_nonempty_conditions': sorted(
            out_of_scope_nonempty_conditions),
        'replay': replay.summary(),
        'identity_validation': {
            'available_rows': available,
            'required_session_id': session,
            'manifest_sha256': session_manifest_sha,
            'missing_identity_rows': None,
        },
    }
    summary_path = target.with_suffix('.summary.json')
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    return summary


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--books', required=True)
    ap.add_argument('--empty-books', default=None)
    ap.add_argument('--universe', required=True)
    ap.add_argument('--l2-events', action='append', required=True)
    ap.add_argument('--session', default=None)
    ap.add_argument('--min-received-ts', type=float, default=None)
    ap.add_argument('--max-received-ts', type=float, default=None)
    ap.add_argument('--books-min-ts', type=float, default=None)
    ap.add_argument('--books-max-ts', type=float, default=None)
    ap.add_argument('--match-server-time', action='store_true')
    ap.add_argument('--manifest-root', default=None,
                    help='L2 manifest root; defaults to the first event file parent')
    ap.add_argument('--out', required=True)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    summary = build_depth_tape(
        books=args.books, empty_books=args.empty_books,
        universe=args.universe, l2_events=args.l2_events, out=args.out,
        session=args.session, min_received_ts=args.min_received_ts,
        max_received_ts=args.max_received_ts,
        books_min_ts=args.books_min_ts, books_max_ts=args.books_max_ts,
        match_server_time=args.match_server_time,
        manifest_root=args.manifest_root)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
