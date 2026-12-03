#!/usr/bin/env python3
"""Stage AG: read-only copyability from a pre-subscribed CLOB book cache."""
from __future__ import annotations

import hashlib
import json
import math
import time
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from eth_account import Account

import exchange_v2 as x2
import target_pending_order_observation as ae

EPS = 1e-9
BENCHMARK_ORDER_TYPE = 'FOK'


def load_benchmark_account() -> Any:
    """Create an in-memory signing identity; never read production keys."""
    return Account.create()


def _decimal(value: Any, *, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid {field}')
    return number


def _float(value: Any, *, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not math.isfinite(number):
        raise ValueError(f'invalid {field}')
    return number


def cached_execution(
    snapshot: dict[str, Any] | None,
    *,
    side: str,
    target_price: float,
    size: float = 5.0,
    max_slippage: float = .01,
) -> dict[str, Any]:
    """Apply the unchanged Stage AE/AF rule to a cache snapshot."""
    side = str(side).lower()
    if side not in {'buy', 'sell'}:
        raise ValueError('side must be buy or sell')
    target = _float(target_price, field='target_price')
    size_value = _float(size, field='size')
    max_slip = _float(max_slippage, field='max_slippage')
    if target < 0 or target > 1 or size_value <= 0 or max_slip < 0:
        raise ValueError('invalid copyability inputs')
    if not isinstance(snapshot, dict) or snapshot.get('ready') is not True:
        return {
            'copyable': False, 'reason': 'cache_not_ready',
            'best_bid': None, 'best_bid_size': None,
            'best_ask': None, 'best_ask_size': None,
            'tick': None, 'executable_price': None,
            'slippage_vs_target': None, 'depth_at_best': None,
        }
    tick = _decimal(snapshot.get('tick_size', '0.01'), field='tick_size')
    if tick <= 0 or tick > 1:
        raise ValueError('tick_size must be within (0, 1]')
    best_bid = snapshot.get('best_bid')
    best_bid_size = snapshot.get('best_bid_size')
    best_ask = snapshot.get('best_ask')
    best_ask_size = snapshot.get('best_ask_size')
    if (best_bid is None or best_bid_size is None) and snapshot.get('bids'):
        level = snapshot['bids'][0]
        best_bid, best_bid_size = level.get('price'), level.get('size')
    if (best_ask is None or best_ask_size is None) and snapshot.get('asks'):
        level = snapshot['asks'][0]
        best_ask, best_ask_size = level.get('price'), level.get('size')
    executable = None
    slippage = None
    depth = None
    if side == 'buy' and best_ask is not None and best_ask_size is not None:
        ask = _decimal(best_ask, field='best_ask')
        depth_value = _decimal(best_ask_size, field='best_ask_size')
        executable = min(Decimal('1'), ask + tick)
        slippage = executable - Decimal(str(target))
        depth = depth_value
    elif side == 'sell' and best_bid is not None and best_bid_size is not None:
        bid = _decimal(best_bid, field='best_bid')
        depth_value = _decimal(best_bid_size, field='best_bid_size')
        executable = max(Decimal('0'), bid - tick)
        slippage = Decimal(str(target)) - executable
        depth = depth_value
    if executable is None or depth is None or slippage is None:
        reason = 'no_best_level'
    elif float(depth) + EPS < size_value:
        reason = 'insufficient_best_level_depth'
    elif float(slippage) > max_slip + EPS:
        reason = 'slippage_exceeds_limit'
    else:
        reason = None
    return {
        'copyable': reason is None,
        'reason': reason,
        'best_bid': None if best_bid is None else str(best_bid),
        'best_bid_size': None if best_bid_size is None else str(best_bid_size),
        'best_ask': None if best_ask is None else str(best_ask),
        'best_ask_size': None if best_ask_size is None else str(best_ask_size),
        'tick': float(tick),
        'executable_price': None if executable is None else float(executable),
        'slippage_vs_target': None if slippage is None else float(slippage),
        'depth_at_best': None if depth is None else float(depth),
        'target_price': target,
        'size': size_value,
        'max_slippage': max_slip,
    }


def compute_time_budget(
    *,
    detected_ts: float,
    local_ready_ts: float,
    receipt_ts: float,
    rtt_seconds: float | None,
) -> dict[str, Any]:
    detected = _float(detected_ts, field='detected_ts')
    local_ready = _float(local_ready_ts, field='local_ready_ts')
    receipt = _float(receipt_ts, field='receipt_ts')
    if local_ready < detected:
        raise ValueError('local_ready_ts precedes detected_ts')
    if receipt < detected:
        raise ValueError('receipt_ts precedes detected_ts')
    remaining = receipt - local_ready
    rtt = None if rtt_seconds is None else _float(rtt_seconds, field='rtt_seconds')
    if rtt is not None and rtt < 0:
        raise ValueError('rtt_seconds must be non-negative')
    one_way = None if rtt is None else rtt / 2.0
    one_way_budget = None if one_way is None else remaining - one_way
    full_budget = None if rtt is None else remaining - rtt
    return {
        'detected_to_receipt_seconds': receipt - detected,
        'detected_to_local_ready_seconds': local_ready - detected,
        'remaining_after_local_ready_seconds': remaining,
        'rtt_seconds': rtt,
        'one_way_network_seconds': one_way,
        'one_way_arrival_budget_seconds': one_way_budget,
        'full_rtt_budget_seconds': full_budget,
        'local_ready_before_receipt': remaining >= 0,
        'one_way_fit': None if one_way_budget is None else one_way_budget >= 0,
        'full_rtt_fit': None if full_budget is None else full_budget >= 0,
    }


def measure_local_order(
    event: dict[str, Any],
    snapshot: dict[str, Any],
    *,
    account: Any,
    size: float = 5.0,
    max_slippage: float = .01,
) -> dict[str, Any]:
    """Build/sign/serialize a v2 FOK benchmark order without any submission."""
    execution = cached_execution(
        snapshot, side=str(event.get('side') or ''),
        target_price=float(event.get('target_price')), size=size,
        max_slippage=max_slippage)
    if not execution['copyable']:
        return {
            'copyable': False, 'signed': False,
            'orders_submitted': 0, 'live_account_orders_signed': 0,
            'ephemeral_orders_signed': 0,
            'execution': execution,
        }
    token = str(event.get('token') or '')
    if not token:
        raise ValueError('event lacks token')
    side = x2.SIDE_BUY if str(event['side']).lower() == 'buy' else x2.SIDE_SELL
    started_ns = time.perf_counter_ns()
    order = x2.build_order(
        token_id=token, side=side, size=float(size),
        price=float(execution['executable_price']),
        maker=account.address, signer=account.address,
        private_key=account.key, signature_type=x2.SIG_EOA,
        tick=float(execution['tick']))
    payload = x2.order_to_api_json(
        order, 'ephemeral-benchmark', BENCHMARK_ORDER_TYPE,
        post_only=False, defer_exec=False, expiration=0)
    encoded = json.dumps(payload, separators=(',', ':'), sort_keys=True)
    finished_ns = time.perf_counter_ns()
    signature = order.get('signature') or b''
    if isinstance(signature, str):
        signature = bytes.fromhex(signature.replace('0x', ''))
    return {
        'copyable': True,
        'signed': True,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'ephemeral_orders_signed': 1,
        'order_type': BENCHMARK_ORDER_TYPE,
        'post_only': False,
        'signature_type': x2.SIG_EOA,
        'build_sign_serialize_ns': finished_ns - started_ns,
        'build_sign_serialize_ms': (finished_ns - started_ns) / 1_000_000,
        'payload_bytes': len(encoded.encode('utf-8')),
        'benchmark_order_hash': '0x' + x2.order_hash(order).hex(),
        'signature_sha256': hashlib.sha256(bytes(signature)).hexdigest(),
        'execution': execution,
    }


def make_latency_row(event: dict[str, Any], local_order: dict[str, Any]) -> dict[str, Any]:
    """Keep the target order key distinct from the ephemeral benchmark order."""
    return {
        'tx': event.get('tx'),
        'order_hash': event.get('order_hash'),
        'target_order_hash': event.get('order_hash'),
        'role': event.get('role'),
        'side': event.get('side'),
        'token': event.get('token'),
        'target_price': event.get('target_price'),
        'detected_ts': event.get('first_seen_ts'),
        'cache_ready': event.get('cache_ready'),
        'cache_version': event.get('cache_version'),
        **local_order,
    }


def _validation_counts(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts = {'match': 0, 'mismatch': 0, 'mutated': 0, 'unavailable': 0}
    for row in rows:
        status = str(row.get('status') or '')
        if status in counts:
            counts[status] += 1
    return counts


def summarize_signals(
    signals: Iterable[dict[str, Any]],
    *,
    stream_health: dict[str, Any],
    validation_rows: Iterable[dict[str, Any]],
    run_meta: dict[str, Any],
) -> dict[str, Any]:
    rows = [dict(row) for row in signals]
    validation = _validation_counts(validation_rows)
    reconciled = [
        row for row in rows
        if row.get('receipt_ok') is True
        and row.get('target_fill_reconciled') is True
    ]
    copyable = [
        row for row in reconciled if row.get('copyable') is True
    ]
    budgets = [row.get('budget') or {} for row in copyable]
    cache_ready = sum(row.get('cache_ready') is True for row in rows)
    one_way_fit = sum(budget.get('one_way_fit') is True for budget in budgets)
    full_rtt_fit = sum(budget.get('full_rtt_fit') is True for budget in budgets)
    local_ready_before_receipt = sum(
        budget.get('local_ready_before_receipt') is True for budget in budgets)
    stable_validation = validation['match'] + validation['mismatch']
    if not reconciled or stable_validation == 0:
        verdict = 'DATA_BLOCKED'
    elif not copyable or one_way_fit == 0:
        verdict = 'CACHE_PATH_NOT_FEASIBLE'
    else:
        verdict = 'CACHE_PATH_FEASIBLE_DESCRIPTIVE'
    return {
        'kind': 'stage_ag_cached_clob_copyability_v1',
        'status': verdict,
        'verdict': verdict,
        'production': 'NO-GO',
        'promotion_authority': False,
        'read_only': True,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'ephemeral_orders_signed': sum(
            int((row.get('local_order') or {}).get('ephemeral_orders_signed') or 0)
            for row in rows),
        'events': len(rows),
        'cache_ready': cache_ready,
        'cache_unavailable': len(rows) - cache_ready,
        'cache_coverage_rate': cache_ready / len(rows) if rows else None,
        'receipt_reconciled': len(reconciled),
        'copyable': len(copyable),
        'copyable_rate': len(copyable) / len(reconciled) if reconciled else None,
        'local_ready_before_receipt': local_ready_before_receipt,
        'one_way_fit': one_way_fit,
        'full_rtt_fit': full_rtt_fit,
        'one_way_fit_rate': one_way_fit / len(copyable) if copyable else None,
        'full_rtt_fit_rate': full_rtt_fit / len(copyable) if copyable else None,
        'remaining_after_local_ready': ae._quantiles(
            budget.get('remaining_after_local_ready_seconds') for budget in budgets),
        'one_way_arrival_budget': ae._quantiles(
            budget.get('one_way_arrival_budget_seconds') for budget in budgets),
        'full_rtt_budget': ae._quantiles(
            budget.get('full_rtt_budget_seconds') for budget in budgets),
        'local_build_sign_serialize_ms': ae._quantiles(
            (row.get('local_order') or {}).get('build_sign_serialize_ms')
            for row in copyable),
        'validation': {
            **validation,
            'stable_compared': stable_validation,
            'agreement_rate': (
                validation['match'] / stable_validation if stable_validation else None),
        },
        'stream_health': dict(stream_health),
        'errors': list(run_meta.get('errors') or []),
        'limitations': [
            'Read-only pre-inclusion diagnostic; no order was submitted.',
            'A cache hit and positive time budget do not prove server acceptance or a fill.',
            'RTT is measured with a read-only /time request, not a live order POST.',
            'No PnL, queue, fill, or production promotion is inferred.',
            'Production remains NO-GO.',
        ],
    }


__all__ = [
    'load_benchmark_account', 'cached_execution', 'compute_time_budget',
    'measure_local_order', 'make_latency_row', 'summarize_signals',
]


def nearest_rtt(
    samples: Iterable[dict[str, Any]], *, at_ts: float,
    max_age_seconds: float = 30.0,
) -> dict[str, Any] | None:
    """Latest causal RTT sample at or before the signal timestamp."""
    eligible: list[dict[str, Any]] = []
    for row in samples:
        try:
            observed = float(row.get('observed_ts'))
            rtt = float(row.get('rtt_seconds'))
        except (TypeError, ValueError, OverflowError):
            continue
        age = float(at_ts) - observed
        if 0 <= age <= float(max_age_seconds) and rtt >= 0:
            eligible.append({**row, 'sample_age_seconds': age})
    if not eligible:
        return None
    return max(eligible, key=lambda row: float(row['observed_ts']))


# ------------------------------------------------------------------ orchestration
import asyncio
import os
import subprocess
from collections import Counter

import httpx
import websockets
from eth_account import Account

import scan
import target_ws_pending_order_observation as af
from clob_book_cache import BookCache
from clob_market_cache_stream import ClobMarketCacheStream
from weather_token_universe import (
    assign_shards,
    build_active_weather_universe,
    universe_digest,
)

ROOT = __import__('pathlib').Path(__file__).resolve().parent.parent
DEFAULT_PROXY = 'http://127.0.0.1:10808'
DEFAULT_PENDING_WS_URL = 'wss://polygon-bor-rpc.publicnode.com'
CLOB_TIME_URL = 'https://clob.polymarket.com/time'
PROTOCOL_PATH = (
    'data/research/target_behavior_replication_2026-11-04/'
    'STAGE_AG_CACHED_CLOB_COPYABILITY_PROTOCOL.md')
PLAN_PATH = 'docs/superpowers/plans/2026-11-05-stage-ag-cached-clob-copyability.md'
SPEC_PATH = 'docs/superpowers/specs/2026-11-05-stage-ag-cached-clob-copyability-design.md'
KIND = 'stage_ag_cached_clob_copyability_v1'


def _write_json(path: Any, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, default=str) + '\n',
                    encoding='utf-8')


def _append_jsonl(path: Any, row: dict[str, Any]) -> None:
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, sort_keys=True, default=str) + '\n')


def _sha256_file(path: str | Any) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _optional_sha256(path: str | Any) -> str | None:
    from pathlib import Path
    p = Path(path)
    return _sha256_file(p) if p.is_file() else None


def _chain_int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return None


def _pending_tx(message: Any) -> dict[str, Any] | None:
    if not isinstance(message, dict):
        raise ValueError('pending WebSocket frame must be an object')
    if 'error' in message:
        raise RuntimeError(f'pending WebSocket error: {message["error"]}')
    if message.get('method') != 'eth_subscription':
        return None
    result = (message.get('params') or {}).get('result')
    if not isinstance(result, dict):
        raise af.HashOnlyPendingError(
            'pending subscription returned hashes instead of full transactions')
    return result


def _collector_pids() -> dict[str, int]:
    out: dict[str, int] = {}
    pid_file = ROOT / '.pids'
    if pid_file.is_file():
        for line in pid_file.read_text(encoding='utf-8').splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                out[parts[0]] = int(parts[1])
    return out


def _state_snapshot(label: str, out: Any) -> None:
    commands = [
        ('disk', ['df', '-h', str(ROOT)]),
        ('usage', ['du', '-sh', str(ROOT), str(ROOT / 'data'), str(ROOT / 'data/tape')]),
        ('memory', ['vm_stat']),
        ('swap', ['sysctl', 'vm.swapusage']),
        ('processes', ['ps', '-p', ','.join(str(pid) for pid in _collector_pids().values()),
                       '-o', 'pid,ppid,%cpu,%mem,rss,etime,state,command']),
        ('tape', ['stat', '-f', '%Sm %z %N', '-t', '%Y-%m-%dT%H:%M:%S%z',
                  str(ROOT / 'data/tape/books.jsonl'),
                  str(ROOT / 'data/tape/gt.jsonl'),
                  str(ROOT / 'data/tape/trades.jsonl')]),
    ]
    chunks = [f'{label} captured_utc={time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}']
    for name, command in commands:
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=30)
            chunks.append(f'--- {name} ---\n{result.stdout.strip()}\n{result.stderr.strip()}')
        except Exception as exc:
            chunks.append(f'--- {name} ERROR ---\n{exc}')
    (out / f'{label}_state.txt').write_text('\n'.join(chunks) + '\n', encoding='utf-8')


def _quantile(values: Iterable[Any]) -> dict[str, Any]:
    return ae._quantiles(values)


async def _run_probe_async(
    *,
    minutes: float,
    output_dir: str | Any,
    proxy: str = DEFAULT_PROXY,
    pending_ws_url: str = DEFAULT_PENDING_WS_URL,
    rpc_url: str = ae.DEFAULT_RPC,
    max_events: int = 500,
    asset_index: str | Any = ae.DEFAULT_ASSET_INDEX,
    universe_pages: int = 50,
    ready_timeout: float = 90.0,
    receipt_poll_interval: float = 0.25,
    receipt_timeout: float = 180.0,
    ambient_validate_every: float = 60.0,
    ambient_sample: int = 25,
    rtt_interval: float = 2.0,
    wait_for_cache_ready: bool = True,
) -> dict[str, Any]:
    from pathlib import Path
    if minutes <= 0 or max_events <= 0:
        raise ValueError('minutes and max_events must be positive')
    if receipt_poll_interval <= 0 or receipt_timeout <= 0:
        raise ValueError('receipt polling values must be positive')
    if ambient_validate_every <= 0 or ambient_sample <= 0 or rtt_interval <= 0:
        raise ValueError('background validation intervals must be positive')
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    names = [
        'UNIVERSE.jsonl', 'CACHE_HEALTH.jsonl', 'SIGNAL_CACHE_SNAPSHOTS.jsonl',
        'LOCAL_ORDER_LATENCY.jsonl', 'RECEIPT_LINKS.jsonl',
        'BOOK_VALIDATIONS.jsonl', 'NETWORK_RTT.jsonl', 'TARGET_TRANSACTIONS.jsonl',
        'RECEIPTS.jsonl', 'SIGNALS.jsonl', 'mined_target_fills.jsonl',
    ]
    paths = {name: out / name for name in names}
    for path in paths.values():
        path.write_text('', encoding='utf-8')
    _state_snapshot('pre', out)

    started_ts = time.time()
    errors: list[str] = []
    account = load_benchmark_account()
    rpc = lambda method, params, **kwargs: ae.rpc_call(
        method, params, rpc_url=rpc_url, proxy=proxy, **kwargs)

    # Full active-weather universe, no volume/spread gate.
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
        proxy=proxy, ready_timeout=ready_timeout, ready_poll=0.25,
        start_stagger=1.0, reconnect_backoff=1.0, max_reconnect_backoff=20.0)
    prewarm_started_ts = time.time()
    prewarm_health = await market_stream.start(wait_for_ready=wait_for_cache_ready)
    prewarm_seconds = time.time() - prewarm_started_ts
    _write_json(out / 'CACHE_PREWARM.json', {
        'started_ts': prewarm_started_ts,
        'duration_seconds': prewarm_seconds,
        'health': prewarm_health,
    })
    _append_jsonl(paths['CACHE_HEALTH.jsonl'], {
        'ts': time.time(), 'phase': 'prewarm', **prewarm_health,
    })
    if prewarm_health.get('ready_tokens', 0) < len(universe_rows):
        errors.append(
            f"prewarm incomplete: {prewarm_health.get('ready_tokens')}/{len(universe_rows)}")

    rtt_client = httpx.AsyncClient(
        proxy=proxy, timeout=httpx.Timeout(8.0), trust_env=False,
        headers={'User-Agent': 'poly-weather-stage-ag-readonly/1'})
    validation_client = httpx.AsyncClient(
        proxy=proxy, timeout=httpx.Timeout(25.0), trust_env=False,
        headers={'User-Agent': 'poly-weather-stage-ag-readonly/1'})
    validation_rows: list[dict[str, Any]] = []
    rtt_samples: list[dict[str, Any]] = []
    background_stop = asyncio.Event()
    background_tasks: list[asyncio.Task[Any]] = []

    async def sample_rtt() -> dict[str, Any] | None:
        request_ts = time.time()
        started = time.perf_counter()
        error = None
        try:
            response = await rtt_client.get(CLOB_TIME_URL)
            response.raise_for_status()
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'
        rtt = time.perf_counter() - started
        row = {
            'observed_ts': request_ts,
            'rtt_seconds': rtt if error is None else None,
            'http_ok': error is None,
            'error': error,
        }
        _append_jsonl(paths['NETWORK_RTT.jsonl'], row)
        if error is None:
            rtt_samples.append(row)
        else:
            errors.append(f'RTT: {error}')
        return row if error is None else None

    async def rtt_loop() -> None:
        while not background_stop.is_set():
            await sample_rtt()
            try:
                await asyncio.wait_for(background_stop.wait(), timeout=rtt_interval)
            except asyncio.TimeoutError:
                pass

    async def run_validation(kind: str, tokens: list[str],
                             sample_id: int | None = None) -> None:
        if not tokens:
            return
        result = await market_stream.validate_tokens(tokens, validation_client)
        for row in result['rows']:
            row.update({
                'kind': kind, 'sample_id': sample_id,
                'observed_ts': time.time(),
            })
            validation_rows.append(row)
            _append_jsonl(paths['BOOK_VALIDATIONS.jsonl'], row)

    validation_queue: asyncio.Queue[str] = asyncio.Queue()
    queued_tokens: set[str] = set()

    def enqueue_validation(token: str) -> None:
        token = str(token)
        if token and token not in queued_tokens:
            queued_tokens.add(token)
            validation_queue.put_nowait(token)

    async def validation_worker() -> None:
        while not background_stop.is_set():
            token = await validation_queue.get()
            batch = [token]
            queued_tokens.discard(token)
            cutoff = asyncio.get_running_loop().time() + .5
            while len(batch) < 50:
                remaining = cutoff - asyncio.get_running_loop().time()
                if remaining <= 0:
                    break
                try:
                    next_token = await asyncio.wait_for(
                        validation_queue.get(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                queued_tokens.discard(next_token)
                batch.append(next_token)
            try:
                await run_validation('signal', batch)
            except Exception as exc:
                errors.append(f'signal validation: {type(exc).__name__}: {exc}')

    async def ambient_loop() -> None:
        iteration = 0
        while not background_stop.is_set():
            try:
                await asyncio.wait_for(
                    background_stop.wait(), timeout=ambient_validate_every)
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
                errors.append(f'ambient validation: {type(exc).__name__}: {exc}')
            iteration += 1

    # Establish a causal RTT baseline and an initial cache/REST sample before
    # starting the target signal clock.
    await sample_rtt()
    initial_ready = cache.ready_tokens()
    if initial_ready:
        sample_count = min(ambient_sample, len(initial_ready))
        stride = max(1, len(initial_ready) // sample_count)
        await run_validation(
            'ambient_initial',
            [initial_ready[(index * stride) % len(initial_ready)]
             for index in range(sample_count)],
            sample_id=0)
    background_tasks.extend([
        asyncio.create_task(rtt_loop()),
        asyncio.create_task(validation_worker()),
        asyncio.create_task(ambient_loop()),
    ])

    pending_stop_ts = time.time() + minutes * 60.0
    resolve_deadline = pending_stop_ts + receipt_timeout
    events_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    raw_txs: dict[str, dict[str, Any]] = {}
    written_txs: set[str] = set()
    receipt_written: set[str] = set()
    pending_tx_hashes: set[str] = set()
    match_txs: set[str] = set()
    receipt_tasks: dict[str, asyncio.Task[Any]] = {}
    resolve_tasks: list[asyncio.Task[Any]] = []
    ws_messages = 0
    connections = 0
    reconnects = 0
    subscription_id: str | None = None
    pending_available = False
    start_block: int | None = None
    end_block: int | None = None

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
                        'receipt': receipt, 'block': mined_block,
                    })
                return {
                    'receipt': receipt, 'block': mined_block,
                    'observed_ts': observed_ts,
                }
            await asyncio.sleep(receipt_poll_interval)
        return {'receipt': None, 'block': None, 'observed_ts': None}

    def get_receipt_task(tx_hash: str) -> asyncio.Task[Any]:
        task = receipt_tasks.get(tx_hash)
        if task is None:
            task = asyncio.create_task(watch_receipt(tx_hash))
            receipt_tasks[tx_hash] = task
        return task

    async def resolve_signal(event: dict[str, Any],
                             receipt_task: asyncio.Task[Any]) -> None:
        key = ae.pending_event_key(event)
        raw_tx = raw_txs.get(event['tx'])
        receipt_result = await receipt_task
        receipt = receipt_result.get('receipt')
        block = receipt_result.get('block')
        observed_ts = receipt_result.get('observed_ts')
        if not isinstance(receipt, dict) or not isinstance(block, dict) or observed_ts is None:
            link = {
                'key': list(key), 'tx': event['tx'],
                'order_hash': event['order_hash'], 'role': event['role'],
                'receipt_found': False, 'receipt_ok': False,
                'target_fill_reconciled': False,
                'receipt_observed_ts': observed_ts,
                'reason': 'receipt_or_block_unavailable',
                'received_ts': time.time(),
            }
            event.update({
                'receipt_found': False, 'receipt_ok': False,
                'target_fill_reconciled': False, 'receipt_observed_ts': observed_ts,
            })
            event['budget'] = None
            _append_jsonl(paths['RECEIPT_LINKS.jsonl'], link)
            _append_jsonl(paths['SIGNALS.jsonl'], event)
            return
        resolve_input = dict(event)
        resolve_input['pre_book_available'] = event.get('cache_ready') is True
        resolve_input['pre_book_fetched_ts'] = event.get('cache_decision_ts')
        resolve_input['copyable_pre'] = event.get('copyable')
        try:
            resolved = ae.resolve_mined_event(
                resolve_input, raw_tx, receipt, block,
                target=ae.TARGET_WALLET, exchange=ae.CTF_EXCHANGE,
                post_book={}, post_detected_ts=observed_ts)
        except Exception as exc:
            errors.append(f'resolve {event["tx"]}: {type(exc).__name__}: {exc}')
            event.update({
                'receipt_found': True, 'receipt_ok': str(receipt.get('status')).lower() == '0x1',
                'target_fill_reconciled': False, 'receipt_observed_ts': observed_ts,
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
                'received_ts': time.time(),
            })
            _append_jsonl(paths['SIGNALS.jsonl'], event)
            return
        resolved.update({
            'post_book': None, 'post_execution': None,
            'copyable_post': None, 'post_book_available': False,
            'paired_transition': None,
            'detected_via': 'websocket_full_tx',
            'receipt_observed_ts': observed_ts,
        })
        rtt_sample = nearest_rtt(rtt_samples, at_ts=event['first_seen_ts'])
        budget = compute_time_budget(
            detected_ts=float(event['first_seen_ts']),
            local_ready_ts=float(event['local_ready_ts']),
            receipt_ts=float(observed_ts),
            rtt_seconds=(
                float(rtt_sample['rtt_seconds']) if rtt_sample is not None else None))
        resolved['rtt_sample'] = rtt_sample
        resolved['budget'] = budget
        events_by_key[key] = resolved
        link = {
            'key': list(key), 'tx': event['tx'],
            'order_hash': event['order_hash'], 'role': event['role'],
            'receipt_found': True,
            'receipt_ok': bool(resolved.get('receipt_ok')),
            'mined_order_reconciled': bool(resolved.get('mined_order_reconciled')),
            'target_fill_reconciled': bool(resolved.get('target_fill_reconciled')),
            'receipt_observed_ts': observed_ts,
            'cache_ready': bool(event.get('cache_ready')),
            'copyable': bool(event.get('copyable')),
            'local_ready_ts': event.get('local_ready_ts'),
            'budget': budget,
            'rtt_sample': rtt_sample,
            'received_ts': time.time(),
        }
        _append_jsonl(paths['RECEIPT_LINKS.jsonl'], link)
        _append_jsonl(paths['SIGNALS.jsonl'], resolved)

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
        decision_started = time.perf_counter()
        snapshot = cache.snapshot(event['token'])
        cache_finished = time.perf_counter()
        execution = cached_execution(
            snapshot, side=event.get('side'),
            target_price=float(event.get('target_price') or 0), size=5.0,
            max_slippage=.01)
        local_order = measure_local_order(
            event, snapshot, account=account, size=5.0, max_slippage=.01)
        local_ready_ts = time.time()
        cache_received = snapshot.get('last_received_ts') if snapshot else None
        cache_update_ms = snapshot.get('last_update_ts_ms') if snapshot else None
        event.update({
            'cache_decision_ts': local_ready_ts,
            'local_ready_ts': local_ready_ts,
            'cache_query_ms': (cache_finished - decision_started) * 1000.0,
            'cache_ready': bool(snapshot and snapshot.get('ready')),
            'cache_snapshot': snapshot,
            'execution': execution,
            'copyable': bool(execution.get('copyable')),
            'local_order': local_order,
            'cache_shard': snapshot.get('shard') if snapshot else None,
            'cache_generation': snapshot.get('generation') if snapshot else None,
            'cache_version': snapshot.get('version') if snapshot else None,
            'cache_last_received_ts': cache_received,
            'cache_last_received_age_seconds': (
                local_ready_ts - float(cache_received)
                if cache_received is not None else None),
            'cache_book_timestamp_ms': snapshot.get('book_timestamp_ms') if snapshot else None,
            'cache_last_update_ts_ms': cache_update_ms,
            'cache_update_age_seconds': (
                local_ready_ts - float(cache_update_ms) / 1000.0
                if cache_update_ms is not None else None),
        })
        events_by_key[key] = event
        _append_jsonl(paths['SIGNAL_CACHE_SNAPSHOTS.jsonl'], event)
        _append_jsonl(paths['LOCAL_ORDER_LATENCY.jsonl'],
                      make_latency_row(event, local_order))
        enqueue_validation(event['token'])
        resolve_tasks.append(asyncio.create_task(resolve_signal(event, receipt_task)))

    while time.time() < pending_stop_ts and len(events_by_key) < max_events:
        connections += 1
        if connections > 1:
            reconnects += 1
        try:
            async with websockets.connect(
                pending_ws_url, proxy=proxy, open_timeout=20,
                ping_interval=20, ping_timeout=20, max_queue=4096,
                max_size=None,
            ) as ws:
                await ws.send(json.dumps(af.ws_subscribe_request()))
                while time.time() < pending_stop_ts and len(events_by_key) < max_events:
                    remaining = max(.01, pending_stop_ts - time.time())
                    try:
                        raw_message = await asyncio.wait_for(ws.recv(), timeout=remaining)
                    except asyncio.TimeoutError:
                        break
                    ws_messages += 1
                    try:
                        message = json.loads(raw_message)
                    except (TypeError, json.JSONDecodeError) as exc:
                        raise ValueError('pending WebSocket frame is not JSON') from exc
                    if isinstance(message, dict) and 'result' in message:
                        subscription_id = af.validate_ws_subscription_result(message)
                        pending_available = True
                        if start_block is None:
                            start_block = _chain_int(await asyncio.to_thread(
                                rpc, 'eth_blockNumber', []))
                        continue
                    if subscription_id is None:
                        raise ValueError('pending notification before subscription confirmation')
                    tx = _pending_tx(message)
                    if tx is None:
                        continue
                    observed_ts = time.time()
                    tx_hash = str(tx.get('hash') or '').lower()
                    if tx_hash:
                        pending_tx_hashes.add(tx_hash)
                    if (str(tx.get('to') or '').lower() == ae.CTF_EXCHANGE.lower()
                            and str(tx.get('input') or '').lower().startswith(
                                ae.ctf_match_calldata.MATCH_ORDERS_SELECTOR)):
                        match_txs.add(tx_hash)
                    for event in af.extract_ws_target_events(
                            tx, token_map=token_map, observed_ts=observed_ts):
                        await handle_target_event(event)
                        if len(events_by_key) >= max_events:
                            break
        except asyncio.CancelledError:
            raise
        except af.HashOnlyPendingError as exc:
            errors.append(f'pending protocol: {exc}')
            pending_available = False
            break
        except Exception as exc:
            errors.append(f'pending connection: {type(exc).__name__}: {exc}')
            if time.time() < pending_stop_ts:
                await asyncio.sleep(1.0)

    if resolve_tasks:
        await asyncio.gather(*resolve_tasks, return_exceptions=True)
    background_stop.set()
    for task in background_tasks:
        task.cancel()
    if background_tasks:
        await asyncio.gather(*background_tasks, return_exceptions=True)

    try:
        end_block = _chain_int(await asyncio.to_thread(rpc, 'eth_blockNumber', []))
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

    # Any event not resolved by a receipt task remains in the denominator.
    for event in events_by_key.values():
        event.setdefault('receipt_ok', False)
        event.setdefault('target_fill_reconciled', False)
        event.setdefault('budget', None)
    stream_health = market_stream.health()
    _append_jsonl(paths['CACHE_HEALTH.jsonl'], {
        'ts': time.time(), 'phase': 'final', **stream_health,
    })
    _write_json(out / 'CACHE_STREAM_SUMMARY.json', {
        'prewarm': prewarm_health,
        'final': stream_health,
        'prewarm_seconds': prewarm_seconds,
        'cache': cache.stats(),
    })

    ended_ts = time.time()
    summary = summarize_signals(
        events_by_key.values(), stream_health=stream_health,
        validation_rows=validation_rows,
        run_meta={'errors': errors})
    summary.update({
        'started_ts': started_ts,
        'ended_ts': ended_ts,
        'duration_seconds': ended_ts - started_ts,
        'universe_tokens': len(universe_rows),
        'universe_shards': [len(shard) for shard in shards],
        'universe_digest': universe_hash,
        'prewarm_seconds': prewarm_seconds,
        'prewarm_ready_tokens': prewarm_health.get('ready_tokens'),
        'ws_messages': ws_messages,
        'pending_transactions_seen': len(pending_tx_hashes),
        'match_orders_transactions_seen': len(match_txs),
        'websocket_connections': connections,
        'websocket_reconnects': reconnects,
        'subscription_id': subscription_id,
        'pending_available': pending_available,
        'start_block': start_block,
        'end_block': end_block,
        'mined_rows': len(mined_rows),
        'completeness_scan_ok': coverage is not None,
        'mined_target_orders': coverage.get('mined_target_orders') if coverage else None,
        'pending_observed_target_orders': coverage.get('pending_observed') if coverage else None,
        'pending_missed_target_orders': coverage.get('pending_missed') if coverage else None,
        'pending_coverage_rate': coverage.get('pending_coverage_rate') if coverage else None,
        'pending_coverage_by_role': coverage.get('by_role') if coverage else None,
        'cache': cache.stats(),
        'validation_counts': _validation_counts(validation_rows),
        'network_rtt': _quantile(
            row.get('rtt_seconds') for row in rtt_samples),
        'universe_page_events': len(events_source),
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'ephemeral_benchmark_address': account.address,
        'signature_type': x2.SIG_EOA,
        'order_type': BENCHMARK_ORDER_TYPE,
    })
    _write_json(out / 'SUMMARY.json', summary)
    (out / 'SUMMARY.md').write_text(
        '# Stage AG Summary\n\n```json\n'
        + json.dumps(summary, indent=2, sort_keys=True, default=str)
        + '\n```\n', encoding='utf-8')

    collector_pids = _collector_pids()
    source = {
        'kind': KIND,
        'read_only': True,
        'production': 'NO-GO',
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'ephemeral_orders_signed': summary.get('ephemeral_orders_signed', 0),
        'production_credentials_read': False,
        'ephemeral_benchmark_address': account.address,
        'target': ae.TARGET_WALLET,
        'exchange': ae.CTF_EXCHANGE,
        'pending_ws_url': pending_ws_url,
        'proxy': proxy,
        'protocol': PROTOCOL_PATH,
        'plan': PLAN_PATH,
        'spec': SPEC_PATH,
        'protocol_sha256': _optional_sha256(ROOT / PROTOCOL_PATH),
        'plan_sha256': _optional_sha256(ROOT / PLAN_PATH),
        'spec_sha256': _optional_sha256(ROOT / SPEC_PATH),
        'probe_script_sha256': _sha256_file(__file__),
        'collector_pids': collector_pids,
        'git_head': subprocess.run(
            ['git', 'rev-parse', 'HEAD'], text=True, capture_output=True,
            cwd=ROOT).stdout.strip() or None,
        'universe_digest': universe_hash,
        'token_map_entries': len(token_map),
        'cache_stream': stream_health,
        'errors': errors,
        'counts': {
            'events': summary['events'],
            'cache_ready': summary['cache_ready'],
            'copyable': summary['copyable'],
            'receipt_reconciled': summary['receipt_reconciled'],
            'mined_target_orders': summary['mined_target_orders'],
            'pending_observed_target_orders': summary['pending_observed_target_orders'],
        },
    }
    _write_json(out / 'SOURCE_AUDIT.json', source)
    _write_json(out / 'EXPERIMENT_MANIFEST.json', {
        'kind': KIND,
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'started_ts': started_ts,
        'ended_ts': ended_ts,
        'duration_minutes': minutes,
        'read_only': True,
        'orders_submitted': 0,
        'pids': collector_pids,
        'git_head': source['git_head'],
        'protocol': PROTOCOL_PATH,
        'protocol_sha256': source['protocol_sha256'],
        'plan': PLAN_PATH,
        'plan_sha256': source['plan_sha256'],
        'spec': SPEC_PATH,
        'spec_sha256': source['spec_sha256'],
        'source_sha256': {
            'probe': source['probe_script_sha256'],
            'book_cache': _sha256_file(ROOT / 'scripts/clob_book_cache.py'),
            'universe': _sha256_file(ROOT / 'scripts/weather_token_universe.py'),
            'market_stream': _sha256_file(ROOT / 'scripts/clob_market_cache_stream.py'),
            'stage_af_probe': _sha256_file(ROOT / 'scripts/target_ws_pending_order_observation.py'),
            'stage_ae_probe': _sha256_file(ROOT / 'scripts/target_pending_order_observation.py'),
            'exchange_v2': _sha256_file(ROOT / 'scripts/exchange_v2.py'),
        },
        'universe_digest': universe_hash,
        'universe_tokens': len(universe_rows),
        'universe_shards': [len(shard) for shard in shards],
        'prewarm_seconds': prewarm_seconds,
        'max_events': max_events,
        'receipt_poll_interval': receipt_poll_interval,
        'receipt_timeout': receipt_timeout,
        'ambient_validate_every': ambient_validate_every,
        'ambient_sample': ambient_sample,
        'rtt_interval': rtt_interval,
        'production': 'NO-GO',
    })
    (out / 'RUNBOOK.md').write_text(
        '# Stage AG runbook\n\n```bash\n'
        'python3 -B scripts/target_cached_book_copyability.py \\\n'
        '  --minutes 60 --output-dir data/research/'
        'target_behavior_replication_2026-11-04/'
        'stage_ag_cached_clob_copyability_<UTCstamp>\n'
        'python3 -B scripts/audit_cached_book_copyability.py \\\n'
        '  data/research/target_behavior_replication_2026-11-04/'
        'stage_ag_cached_clob_copyability_<UTCstamp>\n'
        '```\n', encoding='utf-8')
    (out / 'README.md').write_text(
        '# Stage AG — Cached CLOB Copyability\n\n'
        f"- Status: `{summary['verdict']}`\n"
        '- Read only: no order submitted; only ephemeral benchmark signatures.\n'
        '- Production: NO-GO.\n'
        f"- Target events: {summary['events']}\n"
        f"- Receipt-reconciled: {summary['receipt_reconciled']}\n"
        f"- Cache ready: {summary['cache_ready']}/{summary['events']}\n"
        f"- Copyable: {summary['copyable']}\n"
        f"- One-way arrival fit: {summary['one_way_fit']}\n"
        f"- Full-RTT fit: {summary['full_rtt_fit']}\n"
        f"- Cache/REST stable agreement: {summary['validation']['agreement_rate']}\n",
        encoding='utf-8')
    _state_snapshot('post', out)
    finished_utc = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    (out / 'finished.txt').write_text(
        f'finished_utc={finished_utc} verdict={summary["verdict"]} '
        f'orders_submitted=0\n', encoding='utf-8')

    await market_stream.stop()
    await rtt_client.aclose()
    await validation_client.aclose()
    files = [p for p in out.iterdir() if p.is_file() and p.name != 'SHA256SUMS']
    (out / 'SHA256SUMS').write_text(
        ''.join(f'{_sha256_file(path)}  ./{path.name}\n' for path in sorted(files)),
        encoding='utf-8')
    return summary


def run_probe(
    *,
    minutes: float,
    output_dir: str | Any,
    proxy: str = DEFAULT_PROXY,
    pending_ws_url: str = DEFAULT_PENDING_WS_URL,
    rpc_url: str = ae.DEFAULT_RPC,
    max_events: int = 500,
    asset_index: str | Any = ae.DEFAULT_ASSET_INDEX,
    universe_pages: int = 50,
    ready_timeout: float = 90.0,
    receipt_poll_interval: float = .25,
    receipt_timeout: float = 180.0,
    ambient_validate_every: float = 60.0,
    ambient_sample: int = 25,
    rtt_interval: float = 2.0,
    wait_for_cache_ready: bool = True,
) -> dict[str, Any]:
    return asyncio.run(_run_probe_async(
        minutes=minutes, output_dir=output_dir, proxy=proxy,
        pending_ws_url=pending_ws_url, rpc_url=rpc_url,
        max_events=max_events, asset_index=asset_index,
        universe_pages=universe_pages, ready_timeout=ready_timeout,
        receipt_poll_interval=receipt_poll_interval,
        receipt_timeout=receipt_timeout,
        ambient_validate_every=ambient_validate_every,
        ambient_sample=ambient_sample, rtt_interval=rtt_interval,
        wait_for_cache_ready=wait_for_cache_ready))


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=60.0)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    parser.add_argument('--pending-ws-url', default=DEFAULT_PENDING_WS_URL)
    parser.add_argument('--rpc-url', default=ae.DEFAULT_RPC)
    parser.add_argument('--max-events', type=int, default=500)
    parser.add_argument('--asset-index', default=ae.DEFAULT_ASSET_INDEX)
    parser.add_argument('--universe-pages', type=int, default=50)
    parser.add_argument('--ready-timeout', type=float, default=90.0)
    parser.add_argument('--receipt-poll-interval', type=float, default=.25)
    parser.add_argument('--receipt-timeout', type=float, default=180.0)
    parser.add_argument('--ambient-validate-every', type=float, default=60.0)
    parser.add_argument('--ambient-sample', type=int, default=25)
    parser.add_argument('--rtt-interval', type=float, default=2.0)
    parser.add_argument('--no-wait-cache-ready', action='store_true')
    args = parser.parse_args()
    summary = run_probe(
        minutes=args.minutes, output_dir=args.output_dir, proxy=args.proxy,
        pending_ws_url=args.pending_ws_url, rpc_url=args.rpc_url,
        max_events=args.max_events, asset_index=args.asset_index,
        universe_pages=args.universe_pages, ready_timeout=args.ready_timeout,
        receipt_poll_interval=args.receipt_poll_interval,
        receipt_timeout=args.receipt_timeout,
        ambient_validate_every=args.ambient_validate_every,
        ambient_sample=args.ambient_sample, rtt_interval=args.rtt_interval,
        wait_for_cache_ready=not args.no_wait_cache_ready)
    print(json.dumps(summary, indent=2, sort_keys=True, default=str))


if __name__ == '__main__':
    main()
