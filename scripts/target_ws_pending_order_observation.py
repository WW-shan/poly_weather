#!/usr/bin/env python3
"""Read-only Stage AF WebSocket pending target-order observation probe."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any

import websockets

import target_pending_order_observation as ae

TARGET_WALLET = ae.TARGET_WALLET
CTF_EXCHANGE = ae.CTF_EXCHANGE
DEFAULT_RPC = ae.DEFAULT_RPC
DEFAULT_WS_URL = 'wss://polygon-bor-rpc.publicnode.com'
DEFAULT_PROXY = ae.DEFAULT_PROXY
DEFAULT_ASSET_INDEX = ae.DEFAULT_ASSET_INDEX
KIND = ae.KIND
ROOT = Path(__file__).resolve().parent.parent
EPS = 1e-9


class HashOnlyPendingError(ValueError):
    """Raised when public RPC ignores the full-transaction subscription flag."""


def ws_subscribe_request(request_id: int = 1) -> dict[str, Any]:
    """Request full transaction objects, not transaction hashes."""
    return {
        'jsonrpc': '2.0',
        'id': int(request_id),
        'method': 'eth_subscribe',
        'params': ['newPendingTransactions', True],
    }


def validate_ws_subscription_result(message: Any) -> str:
    """Return the subscription id or fail closed on a malformed/error reply."""
    if not isinstance(message, dict):
        raise ValueError('WebSocket subscription response must be an object')
    if 'error' in message:
        raise RuntimeError(f'WebSocket subscription failed: {message["error"]}')
    subscription = message.get('result')
    if not isinstance(subscription, str) or not subscription:
        raise ValueError('WebSocket subscription id is missing')
    return subscription


def extract_ws_target_events(
    tx: Any,
    *,
    token_map: dict[str, tuple[str, str]],
    observed_ts: float,
    target: str = TARGET_WALLET,
    exchange: str = CTF_EXCHANGE,
) -> list[dict[str, Any]]:
    """Decode target-owned orders from one full pending transaction object."""
    if not isinstance(tx, dict):
        raise ValueError('WebSocket message must contain a full transaction object')
    block = {
        'number': tx.get('blockNumber'),
        'timestamp': None,
        'transactions': [tx],
    }
    events = ae.extract_pending_target_events(
        block, target=target, exchange=exchange, token_map=token_map,
        detected_ts=observed_ts)
    for event in events:
        event['detected_via'] = 'websocket_full_tx'
        event['ws_received_ts'] = float(observed_ts)
    return events


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, sort_keys=True) + '\n')


def _subscription_tx(message: Any) -> dict[str, Any] | None:
    if not isinstance(message, dict):
        raise ValueError('WebSocket frame must be a JSON object')
    if 'error' in message:
        raise RuntimeError(f'WebSocket subscription error: {message["error"]}')
    if message.get('method') != 'eth_subscription':
        return None
    params = message.get('params') or {}
    result = params.get('result')
    if not isinstance(result, dict):
        raise HashOnlyPendingError(
            'WebSocket subscription returned a hash, not a full transaction object')
    return result


def _quantiles(values: Any) -> dict[str, Any]:
    return ae._quantiles(values)


async def _run_probe_async(
    *,
    minutes: float,
    output_dir: str | Path,
    ws_url: str = DEFAULT_WS_URL,
    rpc_url: str = DEFAULT_RPC,
    proxy: str = DEFAULT_PROXY,
    max_events: int = 500,
    asset_index: str | Path = DEFAULT_ASSET_INDEX,
    websocket_connect_fn: Any = None,
    rpc_call_fn: Any = None,
    fetch_book_fn: Any = None,
    load_token_index_fn: Any = None,
    clock_fn: Any = None,
    max_ws_messages: int | None = None,
    receipt_poll_interval: float = 1.0,
    receipt_timeout: float = 180.0,
) -> dict[str, Any]:
    if minutes <= 0 or max_events <= 0:
        raise ValueError('minutes and max_events must be positive')
    if receipt_poll_interval < 0 or receipt_timeout <= 0:
        raise ValueError('receipt polling values are invalid')
    clock = clock_fn or time.time
    rpc = rpc_call_fn or (
        lambda method, params, **kwargs: ae.rpc_call(
            method, params, rpc_url=rpc_url, proxy=proxy, **kwargs))
    fetch_book = fetch_book_fn or (
        lambda token: ae.fetch_clob_book(token, proxy=proxy))
    load_index = load_token_index_fn or ae.load_token_index
    connector = websocket_connect_fn or websockets.connect

    asset_path = Path(asset_index)
    if not asset_path.is_absolute() and not asset_path.exists():
        asset_path = ROOT / asset_path
    asset_hash = _sha256(asset_path) if asset_path.is_file() else None
    token_map = load_index(asset_path)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        name: out / name for name in (
            'detected.jsonl', 'raw_transactions.jsonl', 'books.jsonl',
            'receipts.jsonl', 'signals.jsonl', 'ws_match_orders.jsonl',
        )
    }
    for path in paths.values():
        path.write_text('', encoding='utf-8')

    started_ts = float(clock())
    stop_ts = started_ts + float(minutes) * 60.0
    resolve_deadline = stop_ts + float(receipt_timeout)
    seen: set[tuple[str, str, str]] = set()
    events: dict[tuple[str, str, str], dict[str, Any]] = {}
    raw_txs: dict[str, dict[str, Any]] = {}
    raw_written: set[str] = set()
    receipts: dict[str, dict[str, Any]] = {}
    receipt_written: set[str] = set()
    pending_tx_hashes: set[str] = set()
    match_txs: set[str] = set()
    errors: list[str] = []
    tasks: list[asyncio.Task[Any]] = []
    subscription_id: str | None = None
    pending_available: bool | None = None
    ws_messages_seen = 0
    connection_count = 0
    reconnect_count = 0
    start_block: int | None = None
    end_block: int | None = None

    async def call_rpc(method: str, params: list[Any], **kwargs: Any) -> Any:
        return await asyncio.to_thread(rpc, method, params, **kwargs)

    async def record_book(event: dict[str, Any], phase: str) -> Any:
        t0 = float(clock())
        try:
            book = await asyncio.to_thread(fetch_book, event['token'])
            error = None
        except Exception as exc:
            book, error = None, str(exc)
        t1 = float(clock())
        event[f'{phase}_book_available'] = isinstance(book, dict)
        event[f'{phase}_book_fetched_ts'] = t1
        event[f'{phase}_book_fetch_duration_seconds'] = t1 - t0
        if error:
            errors.append(f'{phase} book {event["tx"]}: {error}')
        _append_jsonl(paths['books.jsonl'], {
            'tx': event['tx'], 'order_hash': event['order_hash'],
            'role': event['role'], 'token': event['token'], 'phase': phase,
            'fetched_ts': t1, 'duration_seconds': t1 - t0,
            'available': isinstance(book, dict), 'error': error,
            'book': book if isinstance(book, dict) else None,
        })
        return book

    async def prepare_event(event: dict[str, Any]) -> None:
        pre_book = await record_book(event, 'pre')
        pre_execution = None
        if (isinstance(pre_book, dict)
                and event.get('side') in {'buy', 'sell'}
                and ae._finite(event.get('target_price')) is not None):
            pre_execution = ae.book_execution(
                pre_book, side=event['side'],
                target_price=float(event['target_price']),
                detected_ts=float(event['pre_book_fetched_ts']))
        event['pre_execution'] = pre_execution
        event['copyable_pre'] = (
            bool(pre_execution['copyable']) if pre_execution is not None else None)
        _append_jsonl(paths['detected.jsonl'], event)

    async def watch_receipt(
        event: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, float | None]:
        tx_hash = event['tx']
        while float(clock()) < resolve_deadline:
            try:
                receipt = await call_rpc(
                    'eth_getTransactionReceipt', [tx_hash])
            except Exception as exc:
                errors.append(f'receipt {tx_hash}: {exc}')
                receipt = None
            if isinstance(receipt, dict):
                return receipt, float(clock())
            await asyncio.sleep(receipt_poll_interval)
        return None, None

    async def resolve_event(
        event: dict[str, Any],
        pre_task: asyncio.Task[Any],
        receipt_task: asyncio.Task[Any],
    ) -> None:
        key = ae.pending_event_key(event)
        tx_hash = event['tx']
        receipt, receipt_observed_ts = await receipt_task
        if not isinstance(receipt, dict) or receipt_observed_ts is None:
            return
        try:
            block_number = receipt.get('blockNumber')
            mined_block = await call_rpc(
                'eth_getBlockByNumber', [block_number, False])
            if not isinstance(mined_block, dict):
                raise ValueError('mined block is not an object')
        except Exception as exc:
            errors.append(f'mined block {tx_hash}: {exc}')
            return
        post_book = await record_book(event, 'post')
        await pre_task
        resolved = ae.resolve_mined_event(
            event, raw_txs[tx_hash], receipt, mined_block,
            target=TARGET_WALLET, exchange=CTF_EXCHANGE,
            post_book=post_book if isinstance(post_book, dict) else {},
            post_detected_ts=receipt_observed_ts)
        resolved['receipt_observed_ts'] = receipt_observed_ts
        resolved['post_book_available'] = isinstance(post_book, dict)
        resolved['detected_via'] = 'websocket_full_tx'
        resolved.pop('post_book', None)
        if tx_hash not in receipt_written:
            receipt_written.add(tx_hash)
            _append_jsonl(paths['receipts.jsonl'], {
                'tx': tx_hash, 'observed_ts': receipt_observed_ts,
                'receipt': receipt,
            })
        receipts[tx_hash] = receipt
        events[key] = resolved

    while float(clock()) < stop_ts and len(events) < max_events:
        if max_ws_messages is not None and ws_messages_seen >= max_ws_messages:
            break
        connection_count += 1
        if connection_count > 1:
            reconnect_count += 1
        try:
            async with connector(
                uri=ws_url, proxy=None, open_timeout=15,
                ping_interval=None, max_queue=4096, max_size=None,
            ) as ws:
                await ws.send(json.dumps(ws_subscribe_request()))
                while (float(clock()) < stop_ts
                       and len(events) < max_events
                       and (max_ws_messages is None
                            or ws_messages_seen < max_ws_messages)):
                    remaining = max(.01, stop_ts - float(clock()))
                    try:
                        raw_message = await asyncio.wait_for(
                            ws.recv(), timeout=remaining)
                    except asyncio.TimeoutError:
                        break
                    ws_messages_seen += 1
                    try:
                        message = json.loads(raw_message)
                    except (TypeError, json.JSONDecodeError) as exc:
                        raise ValueError('WebSocket message is not valid JSON') from exc
                    if isinstance(message, dict) and 'result' in message:
                        subscription_id = validate_ws_subscription_result(message)
                        pending_available = True
                        if start_block is None:
                            try:
                                start_block = ae._chain_int(await call_rpc(
                                    'eth_blockNumber', []))
                            except Exception as exc:
                                errors.append(f'start block: {exc}')
                        continue
                    if subscription_id is None:
                        raise ValueError(
                            'WebSocket notification arrived before subscription confirmation')
                    tx = _subscription_tx(message)
                    if tx is None:
                        continue
                    observed_ts = float(clock())
                    tx_hash = str(tx.get('hash') or '').lower()
                    if tx_hash:
                        pending_tx_hashes.add(tx_hash)
                    if (str(tx.get('to') or '').lower() == CTF_EXCHANGE
                            and str(tx.get('input') or '').lower().startswith(
                                ae.ctf_match_calldata.MATCH_ORDERS_SELECTOR)):
                        if tx_hash and tx_hash not in match_txs:
                            _append_jsonl(paths['ws_match_orders.jsonl'], {
                                'received_ts': observed_ts,
                                'tx_hash': tx_hash,
                                'subscription_id': subscription_id,
                                'tx': tx,
                            })
                        match_txs.add(tx_hash)
                    target_events = extract_ws_target_events(
                        tx, token_map=token_map, observed_ts=observed_ts)
                    for event in target_events:
                        key = ae.pending_event_key(event)
                        if key in seen:
                            continue
                        seen.add(key)
                        raw_tx = event.pop('raw_tx')
                        raw_txs[event['tx']] = raw_tx
                        if event['tx'] not in raw_written:
                            raw_written.add(event['tx'])
                            _append_jsonl(paths['raw_transactions.jsonl'], raw_tx)
                        events[key] = event
                        pre_task = asyncio.create_task(prepare_event(event))
                        tasks.append(pre_task)
                        receipt_task = asyncio.create_task(watch_receipt(event))
                        tasks.append(receipt_task)
                        tasks.append(asyncio.create_task(resolve_event(
                            event, pre_task, receipt_task)))
                        if len(events) >= max_events:
                            break
        except asyncio.CancelledError:
            raise
        except HashOnlyPendingError as exc:
            errors.append(f'websocket protocol: {exc}')
            pending_available = False
            break
        except Exception as exc:
            errors.append(f'websocket connection: {type(exc).__name__}: {exc}')
            pending_available = False if subscription_id is None else pending_available
            await asyncio.sleep(.5)
            continue
        if max_ws_messages is not None and ws_messages_seen >= max_ws_messages:
            break

    if tasks:
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                errors.append(
                    f'event task: {type(result).__name__}: {result}')
    for event in events.values():
        event.setdefault('receipt_ok', False)
        if event.get('paired_transition') is None:
            event['receipt_found'] = False
            event['target_fill_reconciled'] = False
            event['copyable_post'] = None
            event['post_execution'] = None
            event['paired_transition'] = 'unresolved'
        _append_jsonl(paths['signals.jsonl'], event)

    mined_rows: list[dict[str, Any]] = []
    coverage: dict[str, Any] | None = None
    try:
        end_block = ae._chain_int(await call_rpc('eth_blockNumber', []))
        if end_block is None:
            raise ValueError('end block is not an integer')
        if start_block is not None and start_block <= end_block:
            mined_rows = await asyncio.to_thread(
                lambda: ae.scan_target_order_fills(
                    rpc, start_block + 1, end_block,
                    target=TARGET_WALLET, exchange=CTF_EXCHANGE))
            coverage = ae.summarize_pending_coverage(mined_rows, events.values())
            with (out / 'mined_target_fills.jsonl').open(
                    'w', encoding='utf-8') as handle:
                for row in mined_rows:
                    handle.write(json.dumps(row, sort_keys=True) + '\n')
    except Exception as exc:
        errors.append(f'completeness scan: {exc}')

    token_map_used: dict[str, Any] = {}
    for event in events.values():
        token = str(event.get('token') or '')
        if token and token not in token_map_used:
            token_map_used[token] = {
                'cond': event.get('cond'), 'leg': event.get('leg')}
    _write_json(out / 'token_map_used.json', token_map_used)
    ended_ts = float(clock())
    summary = ae.summarize_events(events.values(), run_meta={
        'started_ts': started_ts, 'ended_ts': ended_ts, 'polls': 0,
        'errors': errors, 'pending_available': bool(pending_available),
    })
    summary.update({
        'transport': 'websocket_full_tx',
        'ws_url': ws_url,
        'ws_messages_seen': ws_messages_seen,
        'ws_unique_pending_transactions': len(pending_tx_hashes),
        'ws_match_orders_transactions': len(match_txs),
        'websocket_connections': connection_count,
        'websocket_reconnects': reconnect_count,
        'subscription_id': subscription_id,
        'receipt_poll_interval_seconds': receipt_poll_interval,
        'receipt_timeout_seconds': receipt_timeout,
        'pending_transactions_seen': len(pending_tx_hashes),
        'match_orders_transactions_seen': len(match_txs),
        'decoded_match_orders': len(match_txs),
        'completeness_scan_attempted': start_block is not None,
        'completeness_scan_ok': coverage is not None,
        'start_block': start_block,
        'end_block': end_block,
        'mined_target_orders': (
            coverage['mined_target_orders'] if coverage is not None else None),
        'pending_observed_target_orders': (
            coverage['pending_observed'] if coverage is not None else None),
        'pending_missed_target_orders': (
            coverage['pending_missed'] if coverage is not None else None),
        'pending_coverage_rate': (
            coverage['pending_coverage_rate'] if coverage is not None else None),
        'pending_coverage_by_role': (
            coverage['by_role'] if coverage is not None else None),
        'limitations': [
            'Read-only WebSocket full-transaction pending observability; no order was submitted.',
            'A pending matchOrders call is already matched and does not prove copy fills.',
            'Public pending visibility may differ by RPC region/provider.',
            'No PnL or MERGE/CONVERSION alpha is estimated.',
            'Production remains NO-GO.',
        ],
    })
    _write_json(out / 'SUMMARY.json', summary)
    (out / 'SUMMARY.md').write_text(
        '# Stage AF WebSocket Pending Summary\n\n```json\n'
        + json.dumps(summary, indent=2, sort_keys=True) + '\n```\n',
        encoding='utf-8')
    lines = [
        '# Stage AF — WebSocket Pending Target-Order Observability',
        '', '- **Read only:** no order was signed or submitted.',
        '- **Production:** NO-GO.',
        f"- **Status:** `{summary['verdict']}`.",
        f"- WebSocket messages: **{ws_messages_seen}**",
        f"- unique pending transactions: **{len(pending_tx_hashes)}**",
        f"- target events: **{summary['events']}**",
        f"- receipt-verified target fills: **{summary['target_fill_reconciled']}**",
        f"- pre-inclusion copyable: **{summary['pre_copyable']}**",
        f"- post-inclusion copyable: **{summary['post_copyable']}**",
        f"- mined target orders: **{summary['mined_target_orders']}**",
        f"- pending coverage: **{summary['pending_coverage_rate']}**",
        '', 'A pending matchOrders transaction is already matched. Seeing it',
        'does not prove that a copy order can be accepted or filled.',
    ]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    source = {
        'kind': KIND,
        'transport': 'websocket_full_tx',
        'target': TARGET_WALLET,
        'exchange': CTF_EXCHANGE,
        'rpc_url': rpc_url,
        'ws_url': ws_url,
        'read_only': True,
        'orders_submitted': 0,
        'protocol': 'data/research/target_behavior_replication_2026-11-04/'
                    'STAGE_AF_WEBSOCKET_PENDING_OBSERVABILITY_PROTOCOL.md',
        'probe_script': str(Path(__file__).resolve()),
        'probe_script_sha256': _sha256(Path(__file__).resolve()),
        'asset_index': str(asset_path),
        'asset_index_sha256': asset_hash,
        'token_map_used_sha256': _sha256(out / 'token_map_used.json'),
        'token_map_entries': len(token_map_used),
        'pending_available': bool(pending_available),
        'errors': errors,
        'subscription_id': subscription_id,
        'ws_messages_seen': ws_messages_seen,
        'counts': {
            'events': summary['events'],
            'raw_transactions': len(raw_txs),
            'receipts': len(receipts),
            'pending_transactions_seen': len(pending_tx_hashes),
            'match_orders_transactions_seen': len(match_txs),
            'ws_match_orders_recorded': len(match_txs),
            'mined_target_orders': summary['mined_target_orders'],
            'pending_observed_target_orders': summary['pending_observed_target_orders'],
            'pending_missed_target_orders': summary['pending_missed_target_orders'],
        },
    }
    _write_json(out / 'SOURCE_AUDIT.json', source)
    (out / 'RUNBOOK.md').write_text(
        '# Stage AF runbook\n\n```bash\n'
        'python3 scripts/target_ws_pending_order_observation.py \\\n'
        '  --minutes 60 --output-dir data/research/target_behavior_replication_2026-11-04/'
        'stage_af_ws_pending_order_observability_<UTCstamp>\n'
        'python3 scripts/audit_target_pending_order_observation.py \\\n'
        '  data/research/target_behavior_replication_2026-11-04/'
        'stage_af_ws_pending_order_observability_<UTCstamp>\n'
        '```\n', encoding='utf-8')
    files = [p for p in out.iterdir() if p.is_file() and p.name != 'SHA256SUMS']
    (out / 'SHA256SUMS').write_text(
        ''.join(f'{_sha256(path)}  ./{path.name}\n' for path in sorted(files)),
        encoding='utf-8')
    return summary


def run_probe(
    *,
    minutes: float,
    output_dir: str | Path,
    ws_url: str = DEFAULT_WS_URL,
    rpc_url: str = DEFAULT_RPC,
    proxy: str = DEFAULT_PROXY,
    max_events: int = 500,
    asset_index: str | Path = DEFAULT_ASSET_INDEX,
    websocket_connect_fn: Any = None,
    rpc_call_fn: Any = None,
    fetch_book_fn: Any = None,
    load_token_index_fn: Any = None,
    clock_fn: Any = None,
    max_ws_messages: int | None = None,
    receipt_poll_interval: float = 1.0,
    receipt_timeout: float = 180.0,
) -> dict[str, Any]:
    """Synchronous entry point used by tests and the CLI."""
    return asyncio.run(_run_probe_async(
        minutes=minutes, output_dir=output_dir, ws_url=ws_url,
        rpc_url=rpc_url, proxy=proxy, max_events=max_events,
        asset_index=asset_index,
        websocket_connect_fn=websocket_connect_fn,
        rpc_call_fn=rpc_call_fn, fetch_book_fn=fetch_book_fn,
        load_token_index_fn=load_token_index_fn, clock_fn=clock_fn,
        max_ws_messages=max_ws_messages,
        receipt_poll_interval=receipt_poll_interval,
        receipt_timeout=receipt_timeout,
    ))


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=60.0)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--ws-url', default=DEFAULT_WS_URL)
    parser.add_argument('--rpc-url', default=DEFAULT_RPC)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    parser.add_argument('--max-events', type=int, default=500)
    parser.add_argument('--asset-index', default=DEFAULT_ASSET_INDEX)
    parser.add_argument('--receipt-poll-interval', type=float, default=1.0)
    parser.add_argument('--receipt-timeout', type=float, default=180.0)
    args = parser.parse_args()
    summary = run_probe(
        minutes=args.minutes, output_dir=args.output_dir,
        ws_url=args.ws_url, rpc_url=args.rpc_url, proxy=args.proxy,
        max_events=args.max_events, asset_index=args.asset_index,
        receipt_poll_interval=args.receipt_poll_interval,
        receipt_timeout=args.receipt_timeout)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
