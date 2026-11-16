#!/usr/bin/env python3
"""Stage AI: robust read-only live-parity cached FOK paper copy probe."""
from __future__ import annotations

import argparse
import asyncio
import collections
import contextvars
import hashlib
import json
import math
import os
import statistics
import subprocess
import time
import weakref
from pathlib import Path
from typing import Any, Iterable

import httpx
import websockets
from eth_account import Account

import scan
import exchange_v2 as x2
import target_cached_book_copyability as ag
import target_pending_order_observation as ae
import target_ws_pending_order_observation as af
import paper_copy_execution as pce
import pending_hash_state
import rtt_sampler
from clob_book_cache import BookCache
from clob_market_cache_stream import ClobMarketCacheStream
from weather_token_universe import (
    assign_shards,
    build_active_weather_universe,
    universe_digest,
)

PAPER_SIZE = 5.0
MAX_SLIPPAGE = 0.01
MAX_RTT_AGE_SECONDS = 15.0
PENDING_WS_IDLE_TIMEOUT_SECONDS = 30.0
PAPER_ORDER_TYPE = 'FOK'
PROTOCOL_PATH = (
    'data/research/target_behavior_replication_2026-11-04/'
    'STAGE_AI_ROBUST_LIVE_PARITY_PAPER_COPY_PROTOCOL.md')
KIND = 'stage_ai_robust_live_parity_cached_paper_copy_v1'
PAPER_SOURCE_PATHS = (
    'scripts/paper_copy_execution.py',
    'scripts/target_cached_paper_copy.py',
    'scripts/target_cached_book_copyability.py',
    'scripts/target_pending_order_observation.py',
    'scripts/target_ws_pending_order_observation.py',
    'scripts/clob_book_cache.py',
    'scripts/clob_market_cache_stream.py',
    'scripts/weather_token_universe.py',
    'scripts/scan.py',
    'scripts/exchange_v2.py',
    'scripts/rtt_sampler.py',
    'scripts/pending_hash_state.py',
)
# Direct library callers can cancel run_probe_async without asyncio.run's
# task cancellation.  Track the stream in the caller context so the public
# wrapper always stops it, including on cancellation or an exception.
_ACTIVE_PROBE_STREAMS: contextvars.ContextVar[weakref.WeakSet | None] = (
    contextvars.ContextVar('active_probe_streams', default=None))


def _register_probe_stream(stream: Any) -> None:
    streams = _ACTIVE_PROBE_STREAMS.get()
    if streams is None:
        streams = weakref.WeakSet()
        _ACTIVE_PROBE_STREAMS.set(streams)
    streams.add(stream)


def _unregister_probe_stream(stream: Any) -> None:
    streams = _ACTIVE_PROBE_STREAMS.get()
    if streams is not None:
        streams.discard(stream)


NON_ATTEMPT_STATUSES = {
    'unsupported_sell_inventory',
    'missing_rtt_sample',
    'slippage_exceeds_limit_at_detection',
    'cache_not_ready_at_detection',
    'invalid_book_at_detection',
    'no_best_ask_at_detection',
    'invalid_target_price',
    'local_order_failed',
    'future_detection_snapshot',
    'detection_token_mismatch',
    'invalid_detection_snapshot',
    'stale_rtt_sample',
}


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _quantiles(values: Iterable[Any]) -> dict[str, Any]:
    clean = sorted(
        value for value in (_finite(item) for item in values)
        if value is not None)
    if not clean:
        return {'count': 0, 'min': None, 'p50': None, 'p90': None, 'max': None}
    def q(fraction: float) -> float:
        position = (len(clean) - 1) * fraction
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return clean[lower]
        weight = position - lower
        return clean[lower] * (1 - weight) + clean[upper] * weight
    return {
        'count': len(clean),
        'min': clean[0],
        'p50': statistics.median(clean),
        'p90': q(.9),
        'max': clean[-1],
    }


def summarize_signals(
    signals: Iterable[dict[str, Any]],
    *,
    stream_health: dict[str, Any] | None,
    run_meta: dict[str, Any] | None,
) -> dict[str, Any]:
    """Summarize every signal while counting fills only after reconciliation."""
    rows = [dict(row) for row in signals]
    reconciled = [
        row for row in rows
        if row.get('receipt_ok') is True
        and row.get('target_fill_reconciled') is True
    ]
    buy_reconciled = [row for row in reconciled if row.get('side') == 'buy']
    with_attempt = [
        row for row in buy_reconciled
        if isinstance(row.get('paper_attempt'), dict)
    ]
    prechecks = [
        row for row in with_attempt
        if row['paper_attempt'].get('paper_attempted') is False
        or row['paper_attempt'].get('paper_status') in NON_ATTEMPT_STATUSES
    ]
    precheck_ids = {id(row) for row in prechecks}
    attempts = [row for row in with_attempt if id(row) not in precheck_ids]
    fills = [
        row for row in attempts
        if row['paper_attempt'].get('filled') is True
    ]
    shares = sum(
        sum(float(level.get('size') or 0.0)
            for level in row['paper_attempt'].get('level_allocations') or [])
        for row in fills)
    notional = sum(
        float(row['paper_attempt'].get('notional') or 0.0) for row in fills)
    fees = sum(float(row['paper_attempt'].get('fee') or 0.0) for row in fills)
    reasons = collections.Counter(
        str(row['paper_attempt'].get('paper_status') or 'unknown')
        for row in attempts
        if row['paper_attempt'].get('filled') is not True)
    precheck_reasons = collections.Counter(
        str(row['paper_attempt'].get('paper_status') or 'unknown')
        for row in prechecks)
    if not reconciled:
        verdict = 'DATA_BLOCKED'
    elif fills:
        verdict = 'PAPER_FILL_PATH_OBSERVED'
    else:
        verdict = 'PAPER_FILL_PATH_NOT_OBSERVED'
    return {
        'kind': KIND,
        'status': verdict,
        'verdict': verdict,
        'production': 'NO-GO',
        'promotion_authority': False,
        'read_only': True,
        'orders_submitted': sum(
            int((row.get('local_order') or {}).get('orders_submitted') or 0)
            for row in rows),
        'live_account_orders_signed': sum(
            int((row.get('local_order') or {}).get(
                'live_account_orders_signed') or 0)
            for row in rows),
        'ephemeral_orders_signed': sum(
            int((row.get('local_order') or {}).get(
                'ephemeral_orders_signed') or 0)
            for row in rows),
        'events': len(rows),
        'cache_ready': sum(row.get('cache_ready') is True for row in rows),
        'receipt_reconciled': len(reconciled),
        'paper_attempts': len(attempts),
        'paper_fills': len(fills),
        'paper_fill_rate': len(fills) / len(attempts) if attempts else None,
        'paper_shares': shares,
        'paper_notional': notional,
        'paper_fees': fees,
        'paper_all_in_cost': notional + fees,
        'unsupported_sells': sum(
            row.get('side') != 'buy' for row in reconciled),
        'reason_counts': dict(sorted(reasons.items())),
        'precheck_reason_counts': dict(sorted(precheck_reasons.items())),
        'role_counts': dict(sorted(collections.Counter(
            str(row.get('role') or 'unknown') for row in rows).items())),
        'leg_counts': dict(sorted(collections.Counter(
            str(row.get('leg') or 'unknown') for row in rows).items())),
        'scheduler_lag_seconds': _quantiles(
            (row['paper_attempt'].get('scheduler_lag_seconds')
             for row in attempts)),
        'rtt_seconds': _quantiles(
            (row['paper_attempt'].get('rtt_seconds') for row in attempts)),
        'stream_health': dict(stream_health or {}),
        'errors': list((run_meta or {}).get('errors') or []),
        'limitations': [
            'Read-only paper execution; no order was submitted.',
            'Cache hit and fill simulation do not prove server acceptance.',
            'Visible-depth consumption is deterministic and does not model hidden liquidity.',
            'PnL is produced separately from verified settlement outcomes.',
            'Production remains NO-GO.',
        ],
    }


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROXY = ag.DEFAULT_PROXY
DEFAULT_PENDING_WS_URL = ag.DEFAULT_PENDING_WS_URL
DEFAULT_RPC = ae.DEFAULT_RPC
DEFAULT_ASSET_INDEX = ae.DEFAULT_ASSET_INDEX
SPEC_PATH = 'docs/superpowers/specs/2026-11-06-stage-ai-robust-live-parity-paper-copy-design.md'
PLAN_PATH = 'docs/superpowers/plans/2026-11-06-stage-ai-robust-live-parity-paper-copy.md'


def _write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True, default=str) + '\n',
        encoding='utf-8')


def _append_jsonl(path: str | Path, row: dict[str, Any]) -> None:
    with Path(path).open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, sort_keys=True, default=str) + '\n')


def measure_local_paper_order(
    event: dict[str, Any],
    *,
    account: Any,
    limit_price: Any,
    tick: Any,
    size: float = PAPER_SIZE,
) -> dict[str, Any]:
    """Build/sign/serialize the detection-fixed v2 FOK without submission."""
    if not isinstance(event, dict):
        raise ValueError('event must be an object')
    if str(event.get('side') or '').lower() != 'buy':
        raise ValueError('paper orders support BUY only')
    token = str(event.get('token') or '')
    if not token:
        raise ValueError('event lacks token')
    price = float(limit_price)
    tick_value = float(tick)
    if not (0 < price <= 1) or not (0 < tick_value <= 1):
        raise ValueError('invalid limit or tick')
    started_ns = time.perf_counter_ns()
    order = x2.build_order(
        token_id=token, side=x2.SIDE_BUY, size=float(size),
        price=price, maker=account.address, signer=account.address,
        private_key=account.key, signature_type=x2.SIG_EOA,
        tick=tick_value)
    payload = x2.order_to_api_json(
        order, 'ephemeral-benchmark', PAPER_ORDER_TYPE,
        post_only=False, defer_exec=False, expiration=0)
    encoded = json.dumps(payload, separators=(',', ':'), sort_keys=True)
    finished_ns = time.perf_counter_ns()
    signature = order.get('signature') or b''
    if isinstance(signature, str):
        signature = bytes.fromhex(signature.replace('0x', ''))
    return {
        'signed': True,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'ephemeral_orders_signed': 1,
        'order_type': PAPER_ORDER_TYPE,
        'post_only': False,
        'signature_type': x2.SIG_EOA,
        'build_sign_serialize_ns': finished_ns - started_ns,
        'build_sign_serialize_ms': (finished_ns - started_ns) / 1_000_000,
        'payload_bytes': len(encoded.encode('utf-8')),
        'benchmark_order_hash': '0x' + x2.order_hash(order).hex(),
        'signature_sha256': hashlib.sha256(bytes(signature)).hexdigest(),
        'limit': price,
        'tick': tick_value,
        'target_price': event.get('target_price'),
    }


def apply_local_order_result(
    plan: dict[str, Any], local_order: dict[str, Any]
) -> dict[str, Any]:
    """Suppress the arrival plan when local FOK construction/signing failed."""
    out = dict(plan)
    if out.get('paper_status') == 'planned' and local_order.get('signed') is not True:
        out.update({
            'paper_status': 'local_order_failed',
            'paper_attempted': False,
            'arrival_ts': None,
            'local_order_error': local_order.get('reason'),
        })
    return out


def no_signed_order(reason: str) -> dict[str, Any]:
    return {
        'signed': False,
        'reason': reason,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'ephemeral_orders_signed': 0,
    }


def _sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _chain_int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def store_resolved_event(
    events_by_key: dict[tuple[str, str, str], dict[str, Any]],
    resolved: dict[str, Any],
) -> None:
    """Replace the pre-resolution event used by the final summary."""
    events_by_key[ae.pending_event_key(resolved)] = resolved


def source_hashes(paths: Iterable[str | Path] = PAPER_SOURCE_PATHS) -> dict[str, str]:
    """Hash every source file whose behavior affects the probe."""
    return {
        str(Path(path)): _sha256_file(ROOT / path)
        for path in paths
        if (ROOT / path).is_file()
    }


def process_alive(pid: int) -> bool:
    """Return whether a PID is currently live without sending a signal."""
    try:
        pid = int(pid)
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (TypeError, ValueError, OSError):
        return False
    return True


def collector_liveness(pids: dict[str, int]) -> dict[str, dict[str, Any]]:
    return {
        str(name): {'pid': int(pid), 'alive': process_alive(int(pid))}
        for name, pid in sorted(pids.items())
    }


def source_integrity(
    start_hashes: dict[str, str],
    end_hashes: dict[str, str],
    start_pids: dict[str, int],
    end_pids: dict[str, int],
    *,
    start_liveness: dict[str, dict[str, Any]] | None = None,
    end_liveness: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fail closed when source, collector identity, or collector liveness changes."""
    changed_paths = sorted(
        path for path in set(start_hashes) | set(end_hashes)
        if start_hashes.get(path) != end_hashes.get(path))
    changed_pids = sorted(
        name for name in set(start_pids) | set(end_pids)
        if start_pids.get(name) != end_pids.get(name))
    source_stable = bool(start_hashes) and start_hashes == end_hashes
    pids_stable = bool(start_pids) and start_pids == end_pids
    if start_liveness is None and end_liveness is None:
        liveness_stable = True
    else:
        liveness_stable = (
            isinstance(start_liveness, dict)
            and isinstance(end_liveness, dict)
            and bool(start_liveness)
            and start_liveness == end_liveness
            and all(row.get('alive') is True
                    for row in start_liveness.values()))
    return {
        'ok': source_stable and pids_stable and liveness_stable,
        'source_hash_stable': source_stable,
        'collector_pids_stable': pids_stable,
        'collector_liveness_stable': liveness_stable,
        'source_changed_paths': changed_paths,
        'collector_pid_changes': changed_pids,
    }


def pending_ws_connect_kwargs(
    *, proxy: str, max_queue: int = 4096,
    ping_interval: float | None = None,
    ping_timeout: float | None = None,
) -> dict[str, Any]:
    """WebSocket options for the busy public pending feed.

    Client-generated keepalive pings were timing out through the local proxy
    on the long Stage AH run. The feed is continuously active, so rely on the
    peer's frames and reconnect handling instead of adding a client ping loop.
    """
    return {
        'proxy': proxy,
        'open_timeout': 20,
        'ping_interval': ping_interval,
        'ping_timeout': ping_timeout,
        'max_queue': int(max_queue),
        'max_size': None,
    }


def pending_ws_idle_expired(
    *, last_activity_ts: float, now: float, idle_timeout: float
) -> bool:
    if idle_timeout <= 0:
        raise ValueError('idle_timeout must be positive')
    return float(now) - float(last_activity_ts) >= float(idle_timeout)


def normalize_pending_ws_urls(value: Any) -> list[str]:
    values = [value] if isinstance(value, str) else list(value)
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        url = str(raw).strip()
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(url)
    if not out:
        raise ValueError('at least one pending WebSocket URL is required')
    return out


def aggregate_hash_stats(stats: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [dict(row) for row in stats]
    keys = (
        'messages', 'unique', 'duplicates', 'resolved', 'failed',
        'unresolved', 'accounted',
    )
    out = {
        key: sum(int(row.get(key, 0)) for row in rows)
        for key in keys
    }
    out['fully_accounted'] = (
        all(row.get('fully_accounted') is True for row in rows)
        and out['accounted'] == out['unique'])
    return out


def pending_frame_kind(
    message: Any, pending_rpc_ids: set[int]
) -> tuple[str, Any]:
    """Classify a pending-WS frame before full-transaction resolution."""
    if not isinstance(message, dict):
        raise ValueError('pending WebSocket frame must be an object')
    message_id = message.get('id')
    if isinstance(message_id, int) and message_id in pending_rpc_ids:
        return 'rpc_response', message
    if 'method' not in message and 'result' in message:
        return 'subscription', message
    result = (message.get('params') or {}).get('result')
    if isinstance(result, dict):
        return 'full_tx', result
    if isinstance(result, str) and result.startswith('0x'):
        return 'hash', result.lower()
    if result is None:
        return 'ignore', None
    raise ValueError('unexpected pending WebSocket notification')


def should_process_pending_kind(kind: str, subscription_id: str | None) -> bool:
    """Well-formed feed notifications are usable even before the ack frame."""
    return str(kind) in {'hash', 'full_tx', 'rpc_response'}


def pending_hash_request(request_id: int, tx_hash: str) -> dict[str, Any]:
    return {
        'jsonrpc': '2.0', 'id': int(request_id),
        'method': 'eth_getTransactionByHash', 'params': [str(tx_hash)],
    }


def task_error_messages(results: Iterable[Any]) -> list[str]:
    """Render exceptions returned by asyncio.gather(return_exceptions=True)."""
    return [
        f'{type(result).__name__}: {result}'
        for result in results
        if isinstance(result, BaseException)
    ]


def local_order_latency_row(
    event: dict[str, Any], local_order: dict[str, Any]
) -> dict[str, Any]:
    """Project the read-only local order timing into its own evidence row."""
    return {
        'tx': str(event.get('tx') or ''),
        'order_hash': str(event.get('order_hash') or ''),
        'role': str(event.get('role') or '').lower(),
        'token': str(event.get('token') or ''),
        'side': str(event.get('side') or '').lower(),
        'target_price': event.get('target_price'),
        'signed': local_order.get('signed') is True,
        'orders_submitted': local_order.get('orders_submitted'),
        'live_account_orders_signed': local_order.get(
            'live_account_orders_signed'),
        'ephemeral_orders_signed': local_order.get(
            'ephemeral_orders_signed'),
        'build_sign_serialize_ns': local_order.get('build_sign_serialize_ns'),
        'build_sign_serialize_ms': local_order.get('build_sign_serialize_ms'),
        'payload_bytes': local_order.get('payload_bytes'),
        'benchmark_order_hash': local_order.get('benchmark_order_hash'),
        'limit': local_order.get('limit'),
        'tick': local_order.get('tick'),
    }


def _validation_counts(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts = collections.Counter(str(row.get('status') or 'unknown') for row in rows)
    return {
        'match': counts['match'],
        'mismatch': counts['mismatch'],
        'mutated': counts['mutated'],
        'unavailable': counts['unavailable'],
    }


def _write_sha_manifest(out: Path) -> Path:
    path = out / 'SHA256SUMS'
    lines = []
    for child in sorted(out.rglob('*')):
        if child.is_file() and child.name != 'SHA256SUMS':
            lines.append(f'{_sha256_file(child)}  ./{child.relative_to(out).as_posix()}')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def _write_readme(out: Path, summary: dict[str, Any]) -> None:
    lines = [
        '# Stage AI — Robust Live-Parity Cached FOK Paper Copy',
        '',
        f"- Status: `{summary.get('verdict')}`",
        '- Read only: no order submitted; only ephemeral benchmark signatures.',
        '- Production: NO-GO.',
        f"- Target events: {summary.get('events')}",
        f"- Receipt-reconciled: {summary.get('receipt_reconciled')}",
        f"- Paper attempts: {summary.get('paper_attempts')}",
        f"- Paper fills: {summary.get('paper_fills')}",
        f"- Paper all-in cost: {summary.get('paper_all_in_cost')}",
        f"- Orders submitted: {summary.get('orders_submitted')}",
        '',
    ]
    (out / 'README.md').write_text('\n'.join(lines), encoding='utf-8')


def _prepare_probe_output_dir(output_dir: str | Path) -> Path:
    """Create a probe directory without overwriting prior evidence."""
    out = Path(output_dir)
    if out.exists():
        if not out.is_dir():
            raise FileExistsError(f'output path is not a directory: {out}')
        if any(out.iterdir()):
            raise FileExistsError(f'output directory is not empty: {out}')
    out.mkdir(parents=True, exist_ok=True)
    return out


async def _run_probe_async_impl(
    *,
    minutes: float,
    output_dir: str | Path,
    max_events: int = 1_000,
    proxy: str = DEFAULT_PROXY,
    pending_ws_url: Any = DEFAULT_PENDING_WS_URL,
    rpc_url: str = DEFAULT_RPC,
    asset_index: str | Path = DEFAULT_ASSET_INDEX,
    universe_pages: int = 50,
    ready_timeout: float = 90.0,
    receipt_poll_interval: float = .25,
    receipt_timeout: float = 180.0,
    ambient_validate_every: float = 60.0,
    ambient_sample: int = 25,
    rtt_interval: float = 2.0,
    max_rtt_age_seconds: float = MAX_RTT_AGE_SECONDS,
    pending_ping_interval: float | None = None,
    pending_ping_timeout: float | None = None,
) -> dict[str, Any]:
    """Run one read-only Stage AI probe and return its summary."""
    if minutes <= 0 or max_events <= 0:
        raise ValueError('minutes and max_events must be positive')
    if receipt_poll_interval <= 0 or receipt_timeout <= 0:
        raise ValueError('receipt polling values must be positive')
    if ambient_validate_every <= 0 or ambient_sample <= 0 or rtt_interval <= 0:
        raise ValueError('validation/RTT intervals must be positive')
    if max_rtt_age_seconds < 0:
        raise ValueError('max_rtt_age_seconds must be non-negative')
    if pending_ping_interval is not None and pending_ping_interval <= 0:
        raise ValueError('pending_ping_interval must be positive or None')
    if pending_ping_timeout is not None and pending_ping_timeout <= 0:
        raise ValueError('pending_ping_timeout must be positive or None')
    pending_ws_urls = normalize_pending_ws_urls(pending_ws_url)
    out = _prepare_probe_output_dir(output_dir)
    names = (
        'UNIVERSE.jsonl', 'CACHE_HEALTH.jsonl', 'NETWORK_RTT.jsonl',
        'BOOK_VALIDATIONS.jsonl', 'TARGET_TRANSACTIONS.jsonl',
        'SIGNAL_CACHE_SNAPSHOTS.jsonl', 'LOCAL_ORDER_LATENCY.jsonl',
        'PAPER_PLANS.jsonl', 'PAPER_ORDERS.jsonl', 'PAPER_FILLS.jsonl',
        'RECEIPTS.jsonl', 'RECEIPT_LINKS.jsonl', 'SIGNALS.jsonl',
        'mined_target_fills.jsonl',
    )
    paths = {name: out / name for name in names}
    for path in paths.values():
        path.write_text('', encoding='utf-8')
    ag._state_snapshot('pre', out)
    errors: list[str] = []
    started_ts = time.time()
    source_hashes_at_start = source_hashes()
    collector_pids_at_start = ag._collector_pids()
    collector_liveness_at_start = collector_liveness(collector_pids_at_start)
    protocol_sha256 = _sha256_file(ROOT / PROTOCOL_PATH)
    spec_sha256 = _sha256_file(ROOT / SPEC_PATH)
    plan_sha256 = _sha256_file(ROOT / PLAN_PATH)
    account = ag.load_benchmark_account()
    rpc = lambda method, params, **kwargs: ae.rpc_call(
        method, params, rpc_url=rpc_url, proxy=proxy, **kwargs)

    events_source = await asyncio.to_thread(
        scan.get_events, pages=universe_pages, force=True, strict=True)
    universe_rows = build_active_weather_universe(events_source)
    shards = assign_shards(universe_rows, max_assets=2_000)
    for shard_index, shard in enumerate(shards):
        for row in shard:
            row['shard'] = shard_index
    universe_hash = universe_digest(universe_rows)
    for row in universe_rows:
        _append_jsonl(paths['UNIVERSE.jsonl'], row)
    token_map = await asyncio.to_thread(ae.load_token_index, asset_index)
    for row in universe_rows:
        token_map[str(row['token'])] = (
            str(row['condition_id']).lower(), str(row['leg']).lower())
    _write_json(out / 'UNIVERSE_META.json', {
        'created_ts': time.time(),
        'source': 'gamma_active_weather_no_volume_gate',
        'events': len(events_source),
        'tokens': len(universe_rows),
        'shards': [len(shard) for shard in shards],
        'digest': universe_hash,
        'rows_sha256': _sha256_file(paths['UNIVERSE.jsonl']),
    })

    cache = BookCache(max_buffered_events_per_token=2_000)
    market_stream = ClobMarketCacheStream(
        cache,
        [[str(row['token']) for row in shard] for shard in shards],
        proxy=proxy, ready_timeout=ready_timeout, ready_poll=.25,
        start_stagger=1.0, reconnect_backoff=1.0, max_reconnect_backoff=20.0)
    _register_probe_stream(market_stream)
    prewarm_started = time.time()
    prewarm_health = await market_stream.start(wait_for_ready=True)
    prewarm_seconds = time.time() - prewarm_started
    _write_json(out / 'CACHE_PREWARM.json', {
        'started_ts': prewarm_started,
        'duration_seconds': prewarm_seconds,
        'health': prewarm_health,
    })
    _append_jsonl(paths['CACHE_HEALTH.jsonl'], {
        'ts': time.time(), 'phase': 'prewarm', **prewarm_health})
    if prewarm_health.get('ready_tokens', 0) < len(universe_rows):
        errors.append(
            f"prewarm incomplete: {prewarm_health.get('ready_tokens')}/{len(universe_rows)}")

    validation_client = httpx.AsyncClient(
        proxy=proxy, timeout=httpx.Timeout(25.0), trust_env=False,
        headers={'User-Agent': 'poly-weather-stage-ah-readonly/1'})
    validation_rows: list[dict[str, Any]] = []
    stop_background = asyncio.Event()
    background_tasks: list[asyncio.Task[Any]] = []
    rtt = rtt_sampler.RttSampler(
        client_factory=lambda: rtt_sampler.new_rtt_client(proxy),
        append_row=lambda row: _append_jsonl(
            paths['NETWORK_RTT.jsonl'], row),
        error_sink=errors.append,
    )

    async def rtt_loop() -> None:
        while not stop_background.is_set():
            await rtt.sample_once()
            try:
                await asyncio.wait_for(stop_background.wait(), timeout=rtt_interval)
            except asyncio.TimeoutError:
                pass

    async def run_validation(kind: str, tokens: list[str],
                             sample_id: int | None = None) -> None:
        if not tokens:
            return
        result = await market_stream.validate_tokens(tokens, validation_client)
        for row in result['rows']:
            row.update({'kind': kind, 'sample_id': sample_id,
                        'observed_ts': time.time()})
            validation_rows.append(row)
            _append_jsonl(paths['BOOK_VALIDATIONS.jsonl'], row)

    async def ambient_loop() -> None:
        iteration = 0
        while not stop_background.is_set():
            try:
                await asyncio.wait_for(
                    stop_background.wait(), timeout=ambient_validate_every)
                break
            except asyncio.TimeoutError:
                pass
            ready = cache.ready_tokens()
            if not ready:
                errors.append('ambient validation: no ready tokens')
                continue
            count = min(ambient_sample, len(ready))
            stride = max(1, len(ready) // count)
            start = (iteration * count * stride) % len(ready)
            tokens = [ready[(start + index * stride) % len(ready)]
                      for index in range(count)]
            try:
                await run_validation('ambient', tokens, sample_id=iteration)
            except Exception as exc:
                errors.append(
                    f'ambient validation: {type(exc).__name__}: {exc}')
            iteration += 1

    await rtt.sample_once()
    initial_ready = cache.ready_tokens()
    if initial_ready:
        count = min(ambient_sample, len(initial_ready))
        stride = max(1, len(initial_ready) // count)
        await run_validation(
            'ambient_initial',
            [initial_ready[(index * stride) % len(initial_ready)]
             for index in range(count)],
            sample_id=0)
    background_tasks.extend([
        asyncio.create_task(rtt_loop()),
        asyncio.create_task(ambient_loop()),
    ])

    pending_stop_ts = time.time() + float(minutes) * 60.0
    resolve_deadline = pending_stop_ts + float(receipt_timeout)
    events_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    raw_txs: dict[str, dict[str, Any]] = {}
    written_txs: set[str] = set()
    receipt_written: set[str] = set()
    receipt_tasks: dict[str, asyncio.Task[Any]] = {}
    resolve_tasks: list[asyncio.Task[Any]] = []
    shadow = pce.PaperShadowLedger()
    ws_messages = 0
    connections = 0
    reconnects = 0
    pending_available = False
    start_block: int | None = None
    end_block: int | None = None
    pending_tx_hashes: set[str] = set()
    match_txs: set[str] = set()
    provider_hash_states = {
        url: pending_hash_state.PendingHashState(
            max_attempts=3, max_inflight=128)
        for url in pending_ws_urls
    }
    provider_hash_requests: dict[str, dict[int, dict[str, Any]]] = {
        url: {} for url in pending_ws_urls}
    provider_next_rpc_ids = {url: 1000 for url in pending_ws_urls}
    provider_hash_latencies_ms: dict[str, list[float]] = {
        url: [] for url in pending_ws_urls}
    provider_metrics = {
        url: {
            'url': url, 'connections': 0, 'reconnects': 0,
            'ws_messages': 0,
        }
        for url in pending_ws_urls
    }

    async def watch_receipt(tx_hash: str) -> dict[str, Any]:
        while time.time() < resolve_deadline:
            try:
                receipt = await asyncio.to_thread(
                    rpc, 'eth_getTransactionReceipt', [tx_hash])
            except Exception as exc:
                errors.append(f'receipt {tx_hash}: {exc}')
                receipt = None
            if isinstance(receipt, dict):
                observed_ts = time.time()
                try:
                    mined_block = await asyncio.to_thread(
                        rpc, 'eth_getBlockByNumber',
                        [receipt.get('blockNumber'), False])
                    if not isinstance(mined_block, dict):
                        raise ValueError('mined block is not an object')
                except Exception as exc:
                    errors.append(f'mined block {tx_hash}: {exc}')
                    mined_block = None
                if tx_hash not in receipt_written:
                    receipt_written.add(tx_hash)
                    _append_jsonl(paths['RECEIPTS.jsonl'], {
                        'tx': tx_hash, 'observed_ts': observed_ts,
                        'receipt': receipt, 'block': mined_block})
                return {'receipt': receipt, 'block': mined_block,
                        'observed_ts': observed_ts}
            await asyncio.sleep(receipt_poll_interval)
        return {'receipt': None, 'block': None, 'observed_ts': None}

    def get_receipt_task(tx_hash: str) -> asyncio.Task[Any]:
        task = receipt_tasks.get(tx_hash)
        if task is None:
            task = asyncio.create_task(watch_receipt(tx_hash))
            receipt_tasks[tx_hash] = task
        return task

    async def execute_paper(plan: dict[str, Any]) -> dict[str, Any]:
        if plan.get('paper_status') == 'unsupported_sell_inventory':
            _append_jsonl(paths['PAPER_ORDERS.jsonl'], plan)
            return plan
        if plan.get('paper_status') != 'planned':
            _append_jsonl(paths['PAPER_ORDERS.jsonl'], plan)
            return plan
        try:
            delay = max(0.0, float(plan['arrival_ts']) - time.time())
            await asyncio.sleep(delay)
            arrival_snapshot = cache.snapshot(str(plan['token']))
            evaluated_ts = time.time()
            attempt = pce.evaluate_paper_attempt(
                plan, arrival_snapshot, shadow, evaluated_ts=evaluated_ts)
        except Exception as exc:
            errors.append(
                f'paper {plan.get("tx")}/{plan.get("order_hash")}: '
                f'{type(exc).__name__}: {exc}')
            attempt = {
                **plan, 'paper_status': 'paper_error', 'filled': False,
                'error': f'{type(exc).__name__}: {exc}',
            }
        _append_jsonl(paths['PAPER_ORDERS.jsonl'], attempt)
        if attempt.get('filled') is True:
            _append_jsonl(paths['PAPER_FILLS.jsonl'], attempt)
        return attempt

    async def resolve_signal(
        event: dict[str, Any],
        receipt_task: asyncio.Task[Any],
        paper_task: asyncio.Task[Any] | None,
    ) -> None:
        key = ae.pending_event_key(event)
        attempt = await paper_task if paper_task is not None else {
            **event.get('paper_plan', {}),
            'paper_status': event.get(
                'paper_plan', {}).get('paper_status', 'missing_rtt_sample'),
            'filled': False,
        }
        event['paper_attempt'] = attempt
        receipt_result = await receipt_task
        receipt = receipt_result.get('receipt')
        block = receipt_result.get('block')
        observed_ts = receipt_result.get('observed_ts')
        if not isinstance(receipt, dict) or not isinstance(block, dict) or observed_ts is None:
            event.update({
                'receipt_found': False, 'receipt_ok': False,
                'target_fill_reconciled': False,
                'receipt_observed_ts': observed_ts,
                'budget': None,
            })
            _append_jsonl(paths['RECEIPT_LINKS.jsonl'], {
                'key': list(key), 'tx': event['tx'],
                'order_hash': event['order_hash'], 'role': event['role'],
                'receipt_found': False, 'receipt_ok': False,
                'target_fill_reconciled': False,
                'receipt_observed_ts': observed_ts,
                'reason': 'receipt_or_block_unavailable',
                'received_ts': time.time()})
            _append_jsonl(paths['SIGNALS.jsonl'], event)
            return
        raw_tx = raw_txs.get(event['tx'])
        resolve_input = dict(event)
        resolve_input['pre_book_available'] = event.get('cache_ready') is True
        resolve_input['pre_book_fetched_ts'] = event.get('cache_decision_ts')
        resolve_input['copyable_pre'] = event.get('detection_fok', {}).get('filled')
        try:
            resolved = ae.resolve_mined_event(
                resolve_input, raw_tx, receipt, block,
                target=ae.TARGET_WALLET, exchange=ae.CTF_EXCHANGE,
                post_book={}, post_detected_ts=observed_ts)
        except Exception as exc:
            errors.append(f'resolve {event["tx"]}: {type(exc).__name__}: {exc}')
            event.update({
                'receipt_found': True,
                'receipt_ok': str(receipt.get('status')).lower() == '0x1',
                'target_fill_reconciled': False,
                'receipt_observed_ts': observed_ts,
                'budget': None,
            })
            _append_jsonl(paths['RECEIPT_LINKS.jsonl'], {
                'key': list(key), 'tx': event['tx'],
                'order_hash': event['order_hash'], 'role': event['role'],
                'receipt_found': True,
                'receipt_ok': event['receipt_ok'],
                'target_fill_reconciled': False,
                'receipt_observed_ts': observed_ts,
                'reason': f'resolve_error: {type(exc).__name__}: {exc}',
                'received_ts': time.time()})
            _append_jsonl(paths['SIGNALS.jsonl'], event)
            return
        rtt = float((event.get('rtt_sample') or {}).get('rtt_seconds') or 0)
        budget = ag.compute_time_budget(
            detected_ts=float(event['first_seen_ts']),
            local_ready_ts=float(event['local_ready_ts']),
            receipt_ts=float(observed_ts),
            rtt_seconds=rtt)
        resolved.update({
            'paper_attempt': attempt,
            'paper_before_receipt': bool(
                attempt.get('evaluated_ts') is not None
                and float(attempt['evaluated_ts']) < float(observed_ts)),
            'paper_before_mined': bool(
                attempt.get('evaluated_ts') is not None
                and resolved.get('mined_block_ts') is not None
                and float(attempt['evaluated_ts']) < float(resolved['mined_block_ts'])),
            'budget': budget,
        })
        store_resolved_event(events_by_key, resolved)
        _append_jsonl(paths['RECEIPT_LINKS.jsonl'], {
            'key': list(key), 'tx': event['tx'],
            'order_hash': event['order_hash'], 'role': event['role'],
            'receipt_found': True, 'receipt_ok': resolved.get('receipt_ok'),
            'target_fill_reconciled': resolved.get('target_fill_reconciled'),
            'receipt_observed_ts': observed_ts,
            'paper_status': attempt.get('paper_status'),
            'paper_filled': bool(attempt.get('filled')),
            'local_ready_ts': event.get('local_ready_ts'),
            'paper_arrival_ts': attempt.get('arrival_ts'),
            'paper_evaluated_ts': attempt.get('evaluated_ts'),
            'budget': budget,
            'received_ts': time.time()})
        _append_jsonl(paths['SIGNALS.jsonl'], resolved)

    async def process_pending_tx(
        tx: dict[str, Any], *, observed_ts: float, transport_mode: str,
        hash_seen_ts: float | None = None, provider_url: str,
    ) -> None:
        tx_hash = str(tx.get('hash') or '').lower()
        if tx_hash:
            pending_tx_hashes.add(tx_hash)
        if (str(tx.get('to') or '').lower() == ae.CTF_EXCHANGE.lower()
                and str(tx.get('input') or '').lower().startswith(
                    ae.ctf_match_calldata.MATCH_ORDERS_SELECTOR)):
            match_txs.add(tx_hash)
        for event in af.extract_ws_target_events(
                tx, token_map=token_map, observed_ts=observed_ts):
            event.update({
                'pending_source': provider_url,
                'pending_transport': transport_mode,
                'pending_hash_seen_ts': hash_seen_ts,
                'pending_resolve_ms': (
                    (observed_ts - hash_seen_ts) * 1000.0
                    if hash_seen_ts is not None else None),
            })
            if transport_mode == 'hash_resolved':
                event['detected_via'] = 'websocket_hash_resolved'
            await handle_target_event(event)
            if len(events_by_key) >= max_events:
                break

    async def handle_target_event(event: dict[str, Any]) -> None:
        key = ae.pending_event_key(event)
        if key in events_by_key:
            return
        raw_tx = event.pop('raw_tx')
        raw_txs[event['tx']] = raw_tx
        if event['tx'] not in written_txs:
            written_txs.add(event['tx'])
            _append_jsonl(paths['TARGET_TRANSACTIONS.jsonl'], raw_tx)
        receipt_task = get_receipt_task(event['tx'])
        snapshot = cache.snapshot(event['token'])
        cache_decision_ts = time.time()
        try:
            limit_info = pce.fixed_fok_limit(
                snapshot, target_price=event.get('target_price'),
                max_slippage=MAX_SLIPPAGE)
        except Exception as exc:
            errors.append(f'limit {event["tx"]}/{event["order_hash"]}: '
                          f'{type(exc).__name__}: {exc}')
            limit_info = {
                'submittable': False, 'reason': 'invalid_target_price',
                'target_price': event.get('target_price'),
                'max_slippage': MAX_SLIPPAGE, 'tick': None,
                'best_ask': None, 'limit': None,
                'slippage_vs_target': None,
            }
        if (str(event.get('side') or '').lower() == 'buy'
                and limit_info.get('submittable') is True):
            try:
                local_order = measure_local_paper_order(
                    event, account=account, limit_price=limit_info['limit'],
                    tick=limit_info['tick'], size=PAPER_SIZE)
            except Exception as exc:
                errors.append(f'local order {event["tx"]}/{event["order_hash"]}: '
                              f'{type(exc).__name__}: {exc}')
                local_order = no_signed_order(
                    f'local_order_error: {type(exc).__name__}: {exc}')
        else:
            local_order = no_signed_order(
                str(limit_info.get('reason') or 'not_submittable'))
        local_ready_ts = time.time()
        rtt_sample = pce.latest_causal_rtt(
            rtt.samples, at_ts=float(event['first_seen_ts']))
        plan = pce.build_paper_plan(
            event, detection_snapshot=snapshot,
            local_ready_ts=local_ready_ts, rtt_sample=rtt_sample,
            size=PAPER_SIZE, limit_info=limit_info,
            max_rtt_age_seconds=max_rtt_age_seconds)
        plan = apply_local_order_result(plan, local_order)
        paper_task = (
            asyncio.create_task(execute_paper(plan))
            if plan.get('paper_status') == 'planned' else None)
        if limit_info.get('limit') is not None:
            detection_fok = pce.sweep_fok_buy(
                snapshot, target_price=event.get('target_price'),
                size=PAPER_SIZE, max_slippage=MAX_SLIPPAGE,
                limit_price=limit_info['limit'])
        else:
            detection_fok = {
                'filled': False, 'reason': limit_info.get('reason'),
                'limit': None, 'level_allocations': [],
            }
        event.update({
            'cache_decision_ts': cache_decision_ts,
            'local_ready_ts': local_ready_ts,
            'cache_ready': bool(snapshot and snapshot.get('ready')),
            'cache_snapshot': snapshot,
            'cache_shard': snapshot.get('shard') if snapshot else None,
            'cache_generation': snapshot.get('generation') if snapshot else None,
            'cache_version': snapshot.get('version') if snapshot else None,
            'cache_last_received_ts': (
                snapshot.get('last_received_ts') if snapshot else None),
            'cache_last_received_age_seconds': (
                local_ready_ts - float(snapshot['last_received_ts'])
                if snapshot and snapshot.get('last_received_ts') is not None else None),
            'cache_book_timestamp_ms': (
                snapshot.get('book_timestamp_ms') if snapshot else None),
            'cache_last_update_ts_ms': (
                snapshot.get('last_update_ts_ms') if snapshot else None),
            'local_order': local_order,
            'rtt_sample': rtt_sample,
            'paper_plan': plan,
            'limit_info': limit_info,
            'detection_fok': detection_fok,
        })
        events_by_key[key] = event
        _append_jsonl(paths['SIGNAL_CACHE_SNAPSHOTS.jsonl'], event)
        _append_jsonl(
            paths['LOCAL_ORDER_LATENCY.jsonl'],
            local_order_latency_row(event, local_order))
        _append_jsonl(paths['PAPER_PLANS.jsonl'], plan)
        resolve_tasks.append(asyncio.create_task(
            resolve_signal(event, receipt_task, paper_task)))

    async def send_due_hash_requests(ws: Any, provider_url: str) -> None:
        state = provider_hash_states[provider_url]
        requests = provider_hash_requests[provider_url]
        while True:
            request = state.next_request()
            if request is None:
                return
            request_id = provider_next_rpc_ids[provider_url]
            provider_next_rpc_ids[provider_url] += 1
            requests[request_id] = request
            await ws.send(json.dumps(
                pending_hash_request(request_id, request['hash']),
                separators=(',', ':')))

    async def pending_provider_loop(provider_url: str, label: str) -> None:
        nonlocal pending_available, start_block
        state = provider_hash_states[provider_url]
        requests = provider_hash_requests[provider_url]
        metrics = provider_metrics[provider_url]
        subscription_id: str | None = None
        while time.time() < pending_stop_ts and len(events_by_key) < max_events:
            metrics['connections'] += 1
            if metrics['connections'] > 1:
                metrics['reconnects'] += 1
            subscription_id = None
            try:
                async with websockets.connect(
                    provider_url,
                    **pending_ws_connect_kwargs(
                        proxy=proxy, max_queue=4096,
                        ping_interval=pending_ping_interval,
                        ping_timeout=pending_ping_timeout),
                ) as ws:
                    await ws.send(json.dumps(af.ws_subscribe_request()))
                    last_ws_activity_ts = time.time()
                    while (time.time() < pending_stop_ts
                           and len(events_by_key) < max_events):
                        await send_due_hash_requests(ws, provider_url)
                        remaining = max(.01, pending_stop_ts - time.time())
                        retry_delay = state.next_retry_delay()
                        wait_seconds = min(
                            remaining, PENDING_WS_IDLE_TIMEOUT_SECONDS,
                            retry_delay if retry_delay is not None else remaining)
                        try:
                            raw_message = await asyncio.wait_for(
                                ws.recv(), timeout=max(.01, wait_seconds))
                        except asyncio.TimeoutError:
                            if time.time() >= pending_stop_ts:
                                break
                            if not pending_ws_idle_expired(
                                    last_activity_ts=last_ws_activity_ts,
                                    now=time.time(),
                                    idle_timeout=PENDING_WS_IDLE_TIMEOUT_SECONDS):
                                continue
                            raise TimeoutError('pending feed idle') from None
                        last_ws_activity_ts = time.time()
                        metrics['ws_messages'] += 1
                        try:
                            message = json.loads(raw_message)
                        except (TypeError, json.JSONDecodeError) as exc:
                            raise ValueError(
                                'pending WebSocket frame is not JSON') from exc
                        kind, payload = pending_frame_kind(
                            message, set(requests))
                        if kind == 'ignore':
                            metrics['ignored_frames'] = (
                                int(metrics.get('ignored_frames', 0)) + 1)
                            continue
                        if kind == 'subscription':
                            subscription_id = af.validate_ws_subscription_result(
                                payload)
                            pending_available = True
                            metrics['subscription_confirmed'] = True
                            if start_block is None:
                                start_block = _chain_int(await asyncio.to_thread(
                                    rpc, 'eth_blockNumber', []))
                            await send_due_hash_requests(ws, provider_url)
                            continue
                        if not should_process_pending_kind(kind, subscription_id):
                            raise ValueError(
                                'unusable pending WebSocket notification')
                        if subscription_id is None:
                            pending_available = True
                            metrics['pre_ack_notifications'] = (
                                int(metrics.get('pre_ack_notifications', 0)) + 1)
                            if start_block is None:
                                start_block = _chain_int(await asyncio.to_thread(
                                    rpc, 'eth_blockNumber', []))
                        if kind == 'rpc_response':
                            request_id = int(payload.get('id'))
                            request = requests.pop(request_id, None)
                            if request is None:
                                continue
                            tx_hash = str(request['hash']).lower()
                            result = payload.get('result')
                            if (payload.get('error') is not None
                                    or not isinstance(result, dict)):
                                outcome = state.mark_error(
                                    tx_hash,
                                    payload.get('error') or 'not found')
                                errors.append(
                                    f'{label} pending hash {outcome} {tx_hash}: '
                                    f'{payload.get("error") or "not found"}')
                                continue
                            observed_ts = time.time()
                            latency_ms = (
                                observed_ts - float(request['seen_ts'])) * 1000.0
                            state.mark_resolved(
                                tx_hash, latency_ms=latency_ms)
                            provider_hash_latencies_ms[provider_url].append(
                                latency_ms)
                            await process_pending_tx(
                                result, observed_ts=observed_ts,
                                transport_mode='hash_resolved',
                                hash_seen_ts=request['seen_ts'],
                                provider_url=provider_url)
                            continue
                        if kind == 'full_tx':
                            await process_pending_tx(
                                payload, observed_ts=time.time(),
                                transport_mode='full_tx',
                                provider_url=provider_url)
                            continue
                        if kind == 'hash':
                            pending_tx_hashes.add(payload)
                            if state.observe(payload, seen_ts=time.time()):
                                await send_due_hash_requests(ws, provider_url)
                            continue
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                error = f'{type(exc).__name__}: {exc}'
                metrics['last_error'] = error
                errors.append(f'{label} pending connection: {error}')
                state.mark_disconnect()
                requests.clear()
                if time.time() < pending_stop_ts:
                    await asyncio.sleep(1.0)

    provider_tasks = [
        asyncio.create_task(pending_provider_loop(url, f'pending[{index}]'))
        for index, url in enumerate(pending_ws_urls)
    ]
    provider_results = await asyncio.gather(
        *provider_tasks, return_exceptions=True)
    errors.extend(task_error_messages(provider_results))
    provider_hash_stats: dict[str, dict[str, Any]] = {}
    pending_hash_latencies_ms: list[float] = []
    for url in pending_ws_urls:
        provider_hash_states[url].finalize()
        provider_hash_stats[url] = provider_hash_states[url].stats()
        pending_hash_latencies_ms.extend(provider_hash_latencies_ms[url])
    hash_stats = aggregate_hash_stats(provider_hash_stats.values())
    connections = sum(row['connections'] for row in provider_metrics.values())
    reconnects = sum(row['reconnects'] for row in provider_metrics.values())
    ws_messages = sum(row['ws_messages'] for row in provider_metrics.values())
    provider_reports = [
        {
            **provider_metrics[url],
            **provider_hash_stats[url],
            'hash_resolve_ms': _quantiles(
                provider_hash_latencies_ms[url]),
        }
        for url in pending_ws_urls
    ]
    if resolve_tasks:
        resolve_results = await asyncio.gather(
            *resolve_tasks, return_exceptions=True)
        errors.extend(task_error_messages(resolve_results))
    stop_background.set()
    for task in background_tasks:
        task.cancel()
    if background_tasks:
        await asyncio.gather(*background_tasks, return_exceptions=True)
    await rtt.close()
    await validation_client.aclose()

    try:
        end_block = _chain_int(await asyncio.to_thread(
            rpc, 'eth_blockNumber', []))
    except Exception as exc:
        errors.append(f'end block: {exc}')
    mined_rows: list[dict[str, Any]] = []
    coverage: dict[str, Any] | None = None
    if start_block is not None and end_block is not None and start_block <= end_block:
        try:
            mined_rows = await asyncio.to_thread(
                ae.scan_target_order_fills, rpc, start_block + 1, end_block,
                target=ae.TARGET_WALLET, exchange=ae.CTF_EXCHANGE)
            coverage = ae.summarize_pending_coverage(
                mined_rows, events_by_key.values())
            with paths['mined_target_fills.jsonl'].open('a', encoding='utf-8') as handle:
                for row in mined_rows:
                    handle.write(json.dumps(row, sort_keys=True, default=str) + '\n')
        except Exception as exc:
            errors.append(f'completeness scan: {type(exc).__name__}: {exc}')
    for event in events_by_key.values():
        event.setdefault('receipt_ok', False)
        event.setdefault('target_fill_reconciled', False)
    stream_health = market_stream.health()
    _append_jsonl(paths['CACHE_HEALTH.jsonl'], {
        'ts': time.time(), 'phase': 'final', **stream_health})
    _write_json(out / 'CACHE_STREAM_SUMMARY.json', {
        'prewarm': prewarm_health, 'final': stream_health,
        'prewarm_seconds': prewarm_seconds, 'cache': cache.stats()})
    ended_ts = time.time()
    source_hashes_at_end = source_hashes()
    collector_pids_at_end = ag._collector_pids()
    collector_liveness_at_end = collector_liveness(collector_pids_at_end)
    integrity = source_integrity(
        source_hashes_at_start, source_hashes_at_end,
        collector_pids_at_start, collector_pids_at_end,
        start_liveness=collector_liveness_at_start,
        end_liveness=collector_liveness_at_end)
    if integrity['ok'] is not True:
        errors.append(f'source/collector integrity failure: {integrity}')
    summary = summarize_signals(
        events_by_key.values(), stream_health=stream_health,
        run_meta={'errors': errors})
    rtt_ages = [
        row['paper_attempt'].get('rtt_sample_age_seconds')
        for row in events_by_key.values()
        if isinstance(row.get('paper_attempt'), dict)
        and row['paper_attempt'].get('rtt_sample_age_seconds') is not None
    ]
    last_rtt_success_ts = (
        float(rtt.samples[-1]['observed_ts']) if rtt.samples else None)
    validation = _validation_counts(validation_rows)
    stable = validation['match'] + validation['mismatch']
    summary.update({
        'started_ts': started_ts,
        'ended_ts': ended_ts,
        'duration_seconds': ended_ts - started_ts,
        'start_block': start_block,
        'end_block': end_block,
        'universe_tokens': len(universe_rows),
        'universe_digest': universe_hash,
        'universe_shards': [len(shard) for shard in shards],
        'prewarm_ready_tokens': prewarm_health.get('ready_tokens'),
        'prewarm_seconds': prewarm_seconds,
        'pending_available': pending_available,
        'pending_ws_urls': list(pending_ws_urls),
        'pending_providers': provider_reports,
        'pending_transactions_seen': len(pending_tx_hashes),
        'match_orders_transactions_seen': len(match_txs),
        'pending_hash_messages': hash_stats['messages'],
        'pending_hash_unique': hash_stats['unique'],
        'pending_hash_duplicates': hash_stats['duplicates'],
        'pending_hash_resolved': hash_stats['resolved'],
        'pending_hash_failures': hash_stats['failed'],
        'pending_hash_unresolved': hash_stats['unresolved'],
        'pending_hash_fully_accounted': hash_stats['fully_accounted'],
        'pending_hash_resolve_ms': _quantiles(pending_hash_latencies_ms),
        'rtt_successes': len(rtt.samples),
        'rtt_failures': rtt.failures,
        'rtt_client_rotations': rtt.client_rotations,
        'rtt_recoveries': rtt.recoveries,
        'rtt_last_success_ts': last_rtt_success_ts,
        'rtt_last_success_age_seconds': (
            ended_ts - last_rtt_success_ts
            if last_rtt_success_ts is not None else None),
        'rtt_sample_age_seconds': _quantiles(rtt_ages),
        'max_rtt_age_seconds': float(max_rtt_age_seconds),
        'stale_rtt_signals': sum(
            isinstance(row.get('paper_attempt'), dict)
            and row['paper_attempt'].get('paper_status') == 'stale_rtt_sample'
            for row in events_by_key.values()),
        'ws_messages': ws_messages,
        'websocket_connections': connections,
        'websocket_reconnects': reconnects,
        'mined_target_orders': len(mined_rows),
        'pending_coverage': coverage,
        'validation_counts': validation,
        'validation': {
            **validation,
            'stable_compared': stable,
            'agreement_rate': validation['match'] / stable if stable else None,
        },
        'source_integrity': integrity,
        'source_hash_stable': integrity['source_hash_stable'],
        'collector_pids_stable': integrity['collector_pids_stable'],
        'collector_liveness_stable': integrity['collector_liveness_stable'],
        'local_order_latency_rows': len([
            line for line in paths['LOCAL_ORDER_LATENCY.jsonl'].read_text(
                encoding='utf-8').splitlines() if line.strip()]),
    })
    _write_json(out / 'SUMMARY.json', summary)
    _write_json(out / 'EXPERIMENT_MANIFEST.json', {
        'kind': KIND,
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'duration_minutes': float(minutes),
        'max_events': int(max_events),
        'paper_size': PAPER_SIZE,
        'max_slippage': MAX_SLIPPAGE,
        'order_type': PAPER_ORDER_TYPE,
        'pending_ws_url': pending_ws_urls[0],
        'pending_ws_urls': list(pending_ws_urls),
        'pending_ping_interval': pending_ping_interval,
        'pending_ping_timeout': pending_ping_timeout,
        'max_rtt_age_seconds': float(max_rtt_age_seconds),
        'read_only': True,
        'orders_submitted': 0,
        'production': 'NO-GO',
        'protocol': PROTOCOL_PATH,
        'protocol_sha256': protocol_sha256,
        'spec': SPEC_PATH,
        'spec_sha256': spec_sha256,
        'plan': PLAN_PATH,
        'plan_sha256': plan_sha256,
        'source_sha256_at_start': source_hashes_at_start,
        'source_sha256_at_end': source_hashes_at_end,
        'collector_pids_at_start': collector_pids_at_start,
        'collector_pids_at_end': collector_pids_at_end,
        'collector_liveness_at_start': collector_liveness_at_start,
        'collector_liveness_at_end': collector_liveness_at_end,
        'source_hash_stable': integrity['source_hash_stable'],
        'collector_pids_stable': integrity['collector_pids_stable'],
        'collector_liveness_stable': integrity['collector_liveness_stable'],
        'pids': collector_pids_at_end,
        'universe_digest': universe_hash,
        'universe_tokens': len(universe_rows),
        'universe_shards': [len(shard) for shard in shards],
        'started_ts': started_ts,
        'ended_ts': ended_ts,
    })
    source_audit = {
        'kind': KIND,
        'source_sha256': source_hashes_at_end,
        'source_sha256_at_start': source_hashes_at_start,
        'source_sha256_at_end': source_hashes_at_end,
        'protocol_sha256': protocol_sha256,
        'spec_sha256': spec_sha256,
        'plan_sha256': plan_sha256,
        'collector_pids': collector_pids_at_end,
        'collector_pids_at_start': collector_pids_at_start,
        'collector_pids_at_end': collector_pids_at_end,
        'collector_liveness_at_start': collector_liveness_at_start,
        'collector_liveness_at_end': collector_liveness_at_end,
        'source_hash_stable': integrity['source_hash_stable'],
        'collector_pids_stable': integrity['collector_pids_stable'],
        'collector_liveness_stable': integrity['collector_liveness_stable'],
        'read_only': True,
        'orders_submitted': 0,
        'live_account_orders_signed': summary['live_account_orders_signed'],
        'production_credentials_read': False,
        'universe_digest': universe_hash,
        'counts': {
            'events': summary['events'],
            'receipt_reconciled': summary['receipt_reconciled'],
            'paper_attempts': summary['paper_attempts'],
            'paper_fills': summary['paper_fills'],
            'mined_target_orders': len(mined_rows),
        },
    }
    _write_json(out / 'SOURCE_AUDIT.json', source_audit)
    _write_readme(out, summary)
    (out / 'SUMMARY.md').write_text(
        '# Stage AI Summary\n\n```json\n'
        + json.dumps(summary, indent=2, sort_keys=True, default=str)
        + '\n```\n', encoding='utf-8')
    (out / 'finished.txt').write_text(
        f"finished_utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} "
        f"verdict={summary['verdict']} orders_submitted=0\n", encoding='utf-8')
    ag._state_snapshot('post', out)
    await market_stream.stop()
    _unregister_probe_stream(market_stream)
    _write_sha_manifest(out)
    return summary


async def run_probe_async(**kwargs: Any) -> dict[str, Any]:
    """Run one read-only probe and always stop its market stream."""
    try:
        return await _run_probe_async_impl(**kwargs)
    finally:
        streams = _ACTIVE_PROBE_STREAMS.get()
        if streams:
            active = list(streams)
            streams.clear()
            for stream in active:
                try:
                    await stream.stop()
                except Exception:
                    # Cleanup must not hide the primary result/exception.
                    pass
        _ACTIVE_PROBE_STREAMS.set(None)


def run_probe(**kwargs: Any) -> dict[str, Any]:
    return asyncio.run(run_probe_async(**kwargs))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--max-events', type=int, default=1_000)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    parser.add_argument(
        '--pending-ws-url', action='append', default=None,
        help='repeat to subscribe multiple pending providers')
    parser.add_argument('--rpc-url', default=DEFAULT_RPC)
    parser.add_argument('--asset-index', default=DEFAULT_ASSET_INDEX)
    parser.add_argument('--universe-pages', type=int, default=50)
    parser.add_argument('--ready-timeout', type=float, default=90.0)
    parser.add_argument('--receipt-poll-interval', type=float, default=.25)
    parser.add_argument('--receipt-timeout', type=float, default=180.0)
    parser.add_argument('--ambient-validate-every', type=float, default=60.0)
    parser.add_argument('--ambient-sample', type=int, default=25)
    parser.add_argument('--rtt-interval', type=float, default=2.0)
    parser.add_argument(
        '--max-rtt-age', type=float, default=MAX_RTT_AGE_SECONDS)
    parser.add_argument('--pending-ping-interval', type=float, default=None)
    parser.add_argument('--pending-ping-timeout', type=float, default=None)
    args = parser.parse_args()
    summary = run_probe(
        minutes=args.minutes, output_dir=args.output_dir,
        max_events=args.max_events, proxy=args.proxy,
        pending_ws_url=(
            args.pending_ws_url
            if args.pending_ws_url is not None
            else [DEFAULT_PENDING_WS_URL]),
        rpc_url=args.rpc_url,
        asset_index=args.asset_index, universe_pages=args.universe_pages,
        ready_timeout=args.ready_timeout,
        receipt_poll_interval=args.receipt_poll_interval,
        receipt_timeout=args.receipt_timeout,
        ambient_validate_every=args.ambient_validate_every,
        ambient_sample=args.ambient_sample, rtt_interval=args.rtt_interval,
        max_rtt_age_seconds=args.max_rtt_age,
        pending_ping_interval=args.pending_ping_interval,
        pending_ping_timeout=args.pending_ping_timeout)
    print(json.dumps(summary, indent=2, sort_keys=True, default=str))


if __name__ == '__main__':
    main()


__all__ = [
    'PAPER_SIZE', 'MAX_SLIPPAGE', 'PAPER_ORDER_TYPE', 'PROTOCOL_PATH',
    'KIND', 'PAPER_SOURCE_PATHS', 'summarize_signals', 'store_resolved_event',
    'source_hashes', 'source_integrity', 'process_alive', 'collector_liveness',
    'pending_ws_connect_kwargs', 'pending_frame_kind',
    'pending_hash_request', 'task_error_messages',
    'local_order_latency_row',
    'measure_local_paper_order', 'apply_local_order_result',
    'no_signed_order', 'run_probe', 'run_probe_async',
]
