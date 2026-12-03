#!/usr/bin/env python3
"""Read-only Stage AE probe of target orders visible in Polygon's pending block.

The probe decodes CTFExchange ``matchOrders`` calldata before inclusion,
records the target order and CLOB book at first observation, then verifies the
mined receipt and compares the same five-share copyability rule after inclusion.
It never signs or submits an order.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import statistics
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable

import ctf_match_calldata
from ctf_match_calldata import decode_match_orders_calldata

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
CTF_EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
DEFAULT_RPC = 'https://polygon-bor-rpc.publicnode.com'
DEFAULT_PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
DEFAULT_ASSET_INDEX = 'data/tape/asset_index.sqlite'
KIND = 'target_pending_order_observation_v1'
ROOT = Path(__file__).resolve().parent.parent
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _chain_int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def _side(code: Any) -> str | None:
    try:
        value = int(code)
    except (TypeError, ValueError, OverflowError):
        return None
    return 'buy' if value == 0 else 'sell' if value == 1 else None


def target_orders_in_decoded(
    decoded: dict[str, Any], target: str = TARGET_WALLET
) -> list[dict[str, Any]]:
    """Return every target-owned taker/maker order in one decoded call."""
    target = str(target).lower()
    out: list[dict[str, Any]] = []
    taker = decoded.get('taker_order') or {}
    if isinstance(taker, dict) and target in {
            str(taker.get('maker') or '').lower(),
            str(taker.get('signer') or '').lower()}:
        out.append({
            'role': 'taker',
            'index': None,
            'fill_amount': int(decoded.get('taker_fill_amount') or 0),
            'fee_amount': int(decoded.get('taker_fee_amount') or 0),
            'order': taker,
            'order_hash': str(taker.get('order_hash') or '').lower(),
        })
    fills = decoded.get('maker_fill_amounts') or []
    fees = decoded.get('maker_fee_amounts') or []
    for index, order in enumerate(decoded.get('maker_orders') or []):
        if not isinstance(order, dict):
            continue
        if target not in {
                str(order.get('maker') or '').lower(),
                str(order.get('signer') or '').lower()}:
            continue
        out.append({
            'role': 'maker',
            'index': index,
            'fill_amount': int(fills[index] if index < len(fills) else 0),
            'fee_amount': int(fees[index] if index < len(fees) else 0),
            'order': order,
            'order_hash': str(order.get('order_hash') or '').lower(),
        })
    return out


def pending_event_key(event: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(event.get('tx') or '').lower(),
        str(event.get('order_hash') or '').lower(),
        str(event.get('role') or '').lower(),
    )


def _best_level(book: Any, *, side: str) -> tuple[float, float] | None:
    if not isinstance(book, dict):
        return None
    key = 'asks' if side == 'buy' else 'bids'
    levels = book.get(key)
    if not isinstance(levels, list):
        return None
    clean = []
    for row in levels:
        if not isinstance(row, dict):
            continue
        price = _finite(row.get('price'))
        size = _finite(row.get('size'))
        if price is not None and size is not None and price > 0 and size > 0:
            clean.append((price, size))
    if not clean:
        return None
    price = min(value for value, _size in clean) if side == 'buy' else max(
        value for value, _size in clean)
    size = sum(value for price_value, value in clean
               if abs(price_value - price) <= EPS)
    return price, size


def book_execution(
    book: Any,
    *,
    side: str,
    target_price: float,
    size: float = 5.0,
    max_slippage: float = 0.01,
    detected_ts: float | None = None,
) -> dict[str, Any]:
    """Apply the fixed best-level, one-tick, five-share copyability rule."""
    side = str(side).lower()
    if side not in {'buy', 'sell'}:
        raise ValueError('side must be buy or sell')
    target_price = float(target_price)
    size = float(size)
    if not math.isfinite(target_price) or not math.isfinite(size) or size <= 0:
        raise ValueError('target_price and size must be finite and positive')
    tick = _finite(book.get('tick_size') if isinstance(book, dict) else None)
    tick = 0.01 if tick is None or tick <= 0 else tick
    ask = _best_level(book, side='buy')
    bid = _best_level(book, side='sell')
    executable = None
    if side == 'buy' and ask is not None:
        executable = min(1.0, ask[0] + tick)
    elif side == 'sell' and bid is not None:
        executable = max(0.0, bid[0] - tick)
    slippage = (
        executable - target_price if side == 'buy' and executable is not None
        else target_price - executable if side == 'sell' and executable is not None
        else None)
    level = ask if side == 'buy' else bid
    depth = level[1] if level is not None else None
    copyable = bool(
        executable is not None and depth is not None and depth + EPS >= size
        and slippage is not None and slippage <= float(max_slippage) + EPS)
    raw_ts = _finite(book.get('timestamp') if isinstance(book, dict) else None)
    book_ts = (
        raw_ts / 1000.0 if raw_ts is not None and raw_ts > 10_000_000_000
        else raw_ts)
    return {
        'best_bid': bid[0] if bid else None,
        'best_bid_size': bid[1] if bid else None,
        'best_ask': ask[0] if ask else None,
        'best_ask_size': ask[1] if ask else None,
        'tick': tick,
        'executable_price': executable,
        'slippage_vs_target': slippage,
        'copyable': copyable,
        'depth_at_best': depth,
        'book_timestamp': book_ts,
        'book_age_at_detection_seconds': (
            float(detected_ts) - book_ts
            if detected_ts is not None and book_ts is not None else None),
    }


def _normalise_match(
    *,
    decoded: dict[str, Any],
    match: dict[str, Any],
    tx: dict[str, Any],
    block: dict[str, Any],
    detected_ts: float,
    token_map: dict[str, tuple[str, str]],
) -> dict[str, Any]:
    order = match['order']
    role = match['role']
    side = _side(order.get('side'))
    maker_amount = int(order.get('maker_amount') or 0)
    taker_amount = int(order.get('taker_amount') or 0)
    fill_amount = int(match.get('fill_amount') or 0)
    price = None
    original_shares = None
    filled_shares = None
    if side == 'buy' and maker_amount > 0 and taker_amount > 0:
        price = maker_amount / taker_amount
        original_shares = taker_amount / 1e6
        filled_shares = fill_amount * taker_amount / maker_amount / 1e6
    elif side == 'sell' and maker_amount > 0 and taker_amount > 0:
        price = taker_amount / maker_amount
        original_shares = maker_amount / 1e6
        filled_shares = fill_amount / 1e6
    token = str(order.get('token_id') or '')
    mapped = token_map.get(token)
    cond, leg = mapped if mapped is not None else (None, None)
    if cond is None:
        cond = str(decoded.get('condition_id') or '').lower() or None
    order_ts_ms = _chain_int(order.get('timestamp'))
    calldata = str(tx.get('input') or '')
    return {
        'kind': KIND,
        'first_seen_ts': float(detected_ts),
        'pending_block_number': _chain_int(block.get('number')),
        'pending_block_ts': _chain_int(block.get('timestamp')),
        'tx': str(tx.get('hash') or '').lower(),
        'tx_from': str(tx.get('from') or '').lower() or None,
        'condition': str(decoded.get('condition_id') or '').lower(),
        'cond': cond,
        'token': token,
        'leg': leg,
        'role': role,
        'order_hash': str(order.get('order_hash') or '').lower(),
        'maker': str(order.get('maker') or '').lower(),
        'signer': str(order.get('signer') or '').lower(),
        'signature_type': int(order.get('signature_type') or 0),
        'side': side,
        'maker_amount': maker_amount,
        'taker_amount': taker_amount,
        'fill_amount': fill_amount,
        'fee_amount': int(match.get('fee_amount') or 0),
        'order_ts_ms': order_ts_ms,
        'signed_age_seconds': (
            float(detected_ts) - order_ts_ms / 1000.0
            if order_ts_ms is not None else None),
        'target_price': price,
        'original_shares': original_shares,
        'filled_shares': filled_shares,
        'calldata_sha256': hashlib.sha256(calldata.encode()).hexdigest(),
        'raw_tx': tx,
    }


def extract_pending_target_events(
    block: dict[str, Any],
    *,
    target: str = TARGET_WALLET,
    exchange: str = CTF_EXCHANGE,
    token_map: dict[str, tuple[str, str]],
    detected_ts: float,
) -> list[dict[str, Any]]:
    """Decode target orders from a pending block with full transactions."""
    txs = block.get('transactions') or []
    if any(not isinstance(tx, dict) for tx in txs):
        raise ValueError('pending block must contain full transaction objects')
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for tx in txs:
        if str(tx.get('to') or '').lower() != exchange.lower():
            continue
        calldata = str(tx.get('input') or '')
        if not calldata.lower().startswith(
                ctf_match_calldata.MATCH_ORDERS_SELECTOR):
            continue
        try:
            decoded = decode_match_orders_calldata(calldata)
        except (TypeError, ValueError):
            continue
        for match in target_orders_in_decoded(decoded, target):
            event = _normalise_match(
                decoded=decoded, match=match, tx=tx, block=block,
                detected_ts=detected_ts, token_map=token_map)
            out.setdefault(pending_event_key(event), event)
    return sorted(out.values(), key=lambda row: (
        row['pending_block_number'] or 0, row['tx'], row['order_hash']))


def _quantiles(values: Iterable[Any]) -> dict[str, Any]:
    clean = sorted(float(value) for value in values
                   if _finite(value) is not None)
    if not clean:
        return {'count': 0, 'p50': None, 'p90': None, 'max': None}
    def q(fraction: float) -> float:
        position = (len(clean) - 1) * fraction
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return clean[lower]
        weight = position - lower
        return clean[lower] * (1.0 - weight) + clean[upper] * weight
    return {
        'count': len(clean), 'p50': q(.5), 'p90': q(.9), 'max': clean[-1]}


def resolve_mined_event(
    event: dict[str, Any],
    raw_tx: dict[str, Any],
    receipt: dict[str, Any],
    block: dict[str, Any],
    *,
    target: str = TARGET_WALLET,
    exchange: str = CTF_EXCHANGE,
    post_book: Any,
    post_detected_ts: float,
) -> dict[str, Any]:
    """Verify one pending event after inclusion and attach the post-book rule."""
    import target_order_lifecycle_audit as life
    out = dict(event)
    out['receipt_found'] = True
    receipt_ok = str(receipt.get('status') or '').lower() == '0x1'
    out['receipt_ok'] = receipt_ok
    out['receipt_block_number'] = _chain_int(receipt.get('blockNumber'))
    out['receipt_tx_index'] = _chain_int(receipt.get('transactionIndex'))
    block_ts = _chain_int(block.get('timestamp'))
    out['mined_block_ts'] = block_ts
    out['pending_to_block_seconds'] = (
        block_ts - float(event['first_seen_ts'])
        if block_ts is not None else None)
    order_ts_ms = _chain_int(event.get('order_ts_ms'))
    out['signed_to_block_seconds'] = (
        block_ts - order_ts_ms / 1000.0
        if block_ts is not None and order_ts_ms is not None else None)
    out['raw_tx_sha256'] = hashlib.sha256(
        json.dumps(raw_tx, sort_keys=True).encode()).hexdigest()
    out['receipt_sha256'] = hashlib.sha256(
        json.dumps(receipt, sort_keys=True).encode()).hexdigest()

    order_reconciled = False
    if receipt_ok:
        try:
            decoded = decode_match_orders_calldata(str(raw_tx.get('input') or ''))
            matches = target_orders_in_decoded(decoded, target)
            order_reconciled = any(
                row['order_hash'] == str(event['order_hash']).lower()
                and row['role'] == str(event['role']).lower()
                for row in matches)
        except (TypeError, ValueError):
            order_reconciled = False
    out['mined_order_reconciled'] = order_reconciled

    fill_logs = []
    if receipt_ok:
        for log in receipt.get('logs') or []:
            fill = life.decode_order_filled(log)
            if (isinstance(fill, dict) and fill.get('target_order')
                    and fill.get('order_hash') == str(event['order_hash']).lower()
                    and str(fill.get('order_role') or '').lower()
                    == str(event['role']).lower()):
                fill_logs.append(fill)
    filled_cash = 0.0
    filled_shares = 0.0
    for fill in fill_logs:
        cash, shares = life._target_cash_shares(fill)
        filled_cash += cash
        filled_shares += shares
    target_fill_reconciled = bool(
        receipt_ok and order_reconciled and fill_logs)
    out['target_fill_reconciled'] = target_fill_reconciled
    out['target_fill_logs'] = len(fill_logs)
    out['target_filled_cash'] = filled_cash if fill_logs else None
    out['target_filled_shares'] = filled_shares if fill_logs else None
    pre_fetched_ts = _finite(event.get('pre_book_fetched_ts'))
    receipt_observed_ts = float(post_detected_ts)
    pre_book_before_mined = bool(
        event.get('pre_book_available')
        and pre_fetched_ts is not None and block_ts is not None
        and pre_fetched_ts < block_ts)
    pre_book_before_receipt = bool(
        event.get('pre_book_available')
        and pre_fetched_ts is not None
        and pre_fetched_ts < receipt_observed_ts)
    out['pre_book_before_mined'] = pre_book_before_mined
    out['pre_book_before_receipt'] = pre_book_before_receipt
    out['pending_to_receipt_seconds'] = (
        receipt_observed_ts - float(event['first_seen_ts']))
    out['receipt_lag_after_block_seconds'] = (
        receipt_observed_ts - block_ts if block_ts is not None else None)
    out['post_book_detected_ts'] = receipt_observed_ts
    out['first_seen_to_post_book_seconds'] = (
        float(post_detected_ts) - float(event['first_seen_ts']))
    post_execution = None
    if target_fill_reconciled and event.get('side') in {'buy', 'sell'}:
        target_price = _finite(event.get('target_price'))
        if target_price is not None:
            post_execution = book_execution(
                post_book, side=str(event['side']), target_price=target_price,
                detected_ts=float(post_detected_ts))
    out['post_book'] = post_book if target_fill_reconciled else None
    out['post_execution'] = post_execution
    out['copyable_post'] = (
        bool(post_execution['copyable']) if post_execution is not None else None)
    if not target_fill_reconciled:
        transition = 'unresolved'
    elif not event.get('pre_book_available') or pre_fetched_ts is None:
        transition = 'pre_book_unavailable'
    elif not pre_book_before_receipt:
        transition = 'pre_book_after_inclusion'
    else:
        pre = bool(event.get('copyable_pre'))
        post = bool(out.get('copyable_post'))
        transition = (
            'both' if pre and post else 'pre_only' if pre
            else 'post_only' if post else 'neither')
    out['paired_transition'] = transition
    return out


def summarize_events(
    events: Iterable[dict[str, Any]], *, run_meta: dict[str, Any]
) -> dict[str, Any]:
    rows = [dict(row) for row in events]
    role_counts = collections.Counter(
        str(row.get('role') or 'unknown') for row in rows)
    leg_counts = collections.Counter(
        str(row.get('leg') or 'unknown') for row in rows)
    transitions = collections.Counter(
        str(row.get('paired_transition') or 'unresolved') for row in rows)
    paired = [
        row for row in rows
        if row.get('paired_transition') in {
            'both', 'pre_only', 'post_only', 'neither'}]
    pre_copyable_detected = sum(bool(row.get('copyable_pre')) for row in rows)
    def pre_verified(row: dict[str, Any]) -> bool:
        return row.get('pre_book_before_receipt') is True

    pre_book_verified = sum(pre_verified(row) for row in rows)
    pre_copyable = sum(
        pre_verified(row) and bool(row.get('copyable_pre')) for row in rows)
    post_copyable = sum(
        row.get('target_fill_reconciled') is True
        and row.get('post_book_available') is True
        and bool(row.get('copyable_post')) for row in rows)
    taker_cheap_yes = [
        row for row in rows
        if row.get('role') == 'taker' and row.get('side') == 'buy'
        and row.get('leg') == 'yes'
        and (_finite(row.get('target_price')) is not None)
        and float(row['target_price']) < .30]
    pending_available = bool(run_meta.get('pending_available'))
    if not pending_available:
        verdict = 'DATA_BLOCKED_PENDING_UNAVAILABLE'
    elif not rows:
        verdict = 'DATA_BLOCKED_NO_TARGET_EVENTS'
    else:
        verdict = 'DESCRIPTIVE_LIVE_PROBE'
    return {
        'kind': KIND,
        'status': verdict,
        'verdict': verdict,
        'production': 'NO-GO',
        'promotion_authority': False,
        'read_only': True,
        'orders_submitted': 0,
        'started_ts': run_meta.get('started_ts'),
        'ended_ts': run_meta.get('ended_ts'),
        'duration_seconds': (
            float(run_meta['ended_ts']) - float(run_meta['started_ts'])
            if run_meta.get('started_ts') is not None
            and run_meta.get('ended_ts') is not None else None),
        'polls': int(run_meta.get('polls') or 0),
        'errors': list(run_meta.get('errors') or []),
        'pending_available': pending_available,
        'events': len(rows),
        'unique_transactions': len({row.get('tx') for row in rows}),
        'unique_orders': len({
            (row.get('tx'), row.get('order_hash'), row.get('role'))
            for row in rows}),
        'by_role': {
            role: int(role_counts.get(role, 0))
            for role in ('maker', 'taker', 'unknown')},
        'by_leg': {
            leg: int(leg_counts.get(leg, 0))
            for leg in ('yes', 'no', 'unknown')},
        'by_side': {
            side: sum(row.get('side') == side for row in rows)
            for side in ('buy', 'sell')},
        'receipt_ok': sum(bool(row.get('receipt_ok')) for row in rows),
        'mined_order_reconciled': sum(
            bool(row.get('mined_order_reconciled')) for row in rows),
        'target_fill_reconciled': sum(
            bool(row.get('target_fill_reconciled')) for row in rows),
        'pre_copyable_detected': pre_copyable_detected,
        'pre_book_verified': pre_book_verified,
        'pre_copyable': pre_copyable,
        'post_copyable': post_copyable,
        'pre_copyable_rate': (
            pre_copyable / pre_book_verified if pre_book_verified else None),
        'post_copyable_rate': (
            post_copyable / sum(bool(row.get('target_fill_reconciled'))
                                for row in rows)
            if any(row.get('target_fill_reconciled') for row in rows)
            else None),
        'paired_events': len(paired),
        'paired_transitions': dict(transitions),
        'taker_cheap_yes_events': len(taker_cheap_yes),
        'taker_cheap_yes_pre_copyable': sum(
            pre_verified(row) and bool(row.get('copyable_pre'))
            for row in taker_cheap_yes),
        'taker_cheap_yes_post_copyable': sum(
            bool(row.get('copyable_post')) for row in taker_cheap_yes),
        'signed_age_seconds': _quantiles(
            row.get('signed_age_seconds') for row in rows),
        'pending_to_block_seconds': _quantiles(
            row.get('pending_to_block_seconds') for row in rows),
        'pending_to_receipt_seconds': _quantiles(
            row.get('pending_to_receipt_seconds') for row in rows),
        'signed_to_block_seconds': _quantiles(
            row.get('signed_to_block_seconds') for row in rows),
        'book_fetch_duration_seconds': _quantiles(
            row.get('pre_book_fetch_duration_seconds') for row in rows),
        'post_book_fetch_duration_seconds': _quantiles(
            row.get('post_book_fetch_duration_seconds') for row in rows),
        'missing_pre_book': sum(not row.get('pre_book_available') for row in rows),
        'missing_post_book': sum(
            row.get('target_fill_reconciled') is True
            and not row.get('post_book_available') for row in rows),
        'limitations': [
            'Read-only pending-block observability; no order was submitted.',
            'A pending matchOrders call is already matched and does not prove copy fills.',
            'Public pending visibility may differ by RPC region/provider.',
            'No PnL or MERGE/CONVERSION alpha is estimated.',
            'Production remains NO-GO.',
        ],
    }


def _curl_json(
    url: str, payload: dict[str, Any] | None, *, proxy: str,
    timeout: float, attempts: int = 3,
) -> Any:
    body = json.dumps(payload) if payload is not None else None
    last = ''
    for attempt in range(max(1, int(attempts))):
        command = [
            'curl', '-sS', '-f', '--max-time', str(timeout),
            '--proxy', proxy, url,
        ]
        if body is not None:
            command[1:1] = ['-X', 'POST', '-H', 'content-type: application/json',
                            '--data', body]
        proc = subprocess.run(command, capture_output=True, text=True,
                              timeout=timeout + 3.0)
        if proc.returncode == 0:
            try:
                return json.loads(proc.stdout)
            except json.JSONDecodeError as exc:
                last = f'invalid JSON: {proc.stdout[:300]}'
                if attempt + 1 < attempts:
                    continue
                raise RuntimeError(last) from exc
        last = f'curl rc={proc.returncode}: {proc.stderr[:300]}'
        if attempt + 1 < attempts:
            time.sleep(.3 * (attempt + 1))
    raise RuntimeError(last)


def rpc_call(
    method: str, params: list[Any], *, rpc_url: str = DEFAULT_RPC,
    proxy: str = DEFAULT_PROXY, timeout: float = 20.0,
    attempts: int = 3,
) -> Any:
    payload = {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}
    response = _curl_json(
        rpc_url, payload, proxy=proxy, timeout=timeout, attempts=attempts)
    if isinstance(response, dict) and 'result' in response:
        return response['result']
    error = response.get('error') if isinstance(response, dict) else response
    raise RuntimeError(f'RPC {method} failed: {error}')


def load_token_index(path: str | Path = DEFAULT_ASSET_INDEX) -> dict[str, tuple[str, str]]:
    import sqlite3
    uri = f'file:{Path(path).resolve()}?mode=ro'
    with sqlite3.connect(uri, uri=True) as connection:
        rows = connection.execute('SELECT token, cond, leg FROM tokens').fetchall()
    return {str(token): (str(cond).lower(), str(leg).lower())
            for token, cond, leg in rows}


def fetch_clob_book(token: str, *, proxy: str = DEFAULT_PROXY,
                    timeout: float = 12.0) -> dict[str, Any]:
    from urllib.parse import quote
    payload = _curl_json(
        f'https://clob.polymarket.com/book?token_id={quote(str(token))}',
        None, proxy=proxy, timeout=timeout)
    if not isinstance(payload, dict):
        raise ValueError('CLOB book is not an object')
    return payload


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


def _write_probe_readme(out: Path, summary: dict[str, Any]) -> None:
    lines = [
        '# Stage AE — Pending Target-Order Observability',
        '',
        '- **Read only:** no order was signed or submitted.',
        '- **Production:** NO-GO.',
        f"- **Status:** `{summary['verdict']}`.",
        f"- duration: **{summary.get('duration_seconds')}s**",
        f"- pending polls: **{summary['polls']}**",
        f"- target events: **{summary['events']}**",
        f"- receipt-verified target fills: **{summary['target_fill_reconciled']}**",
        f"- pre-inclusion copyable: **{summary['pre_copyable']}**",
        f"- post-inclusion copyable: **{summary['post_copyable']}**",
        f"- pending-to-block: **{summary['pending_to_block_seconds']}**",
        f"- paired transitions: **{summary['paired_transitions']}**",
        '',
        'A pending `matchOrders` transaction is already matched. Seeing it does',
        'not prove that a copy order can be accepted or filled.',
    ]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run_probe(
    *,
    minutes: float,
    interval: float,
    output_dir: str | Path,
    rpc_url: str = DEFAULT_RPC,
    proxy: str = DEFAULT_PROXY,
    max_events: int = 500,
    asset_index: str | Path = DEFAULT_ASSET_INDEX,
    rpc_call_fn: Any = None,
    fetch_book_fn: Any = None,
    load_token_index_fn: Any = None,
    sleep_fn: Any = None,
    clock_fn: Any = None,
    max_polls: int | None = None,
    min_polls: int = 0,
    final_resolve: bool = True,
    completeness_scan: bool = True,
) -> dict[str, Any]:
    if minutes <= 0 or interval < 0 or max_events <= 0:
        raise ValueError('minutes/max_events must be positive and interval nonnegative')
    clock = clock_fn or time.time
    sleeper = sleep_fn or time.sleep
    rpc = rpc_call_fn or (
        lambda method, params, **kwargs: rpc_call(
            method, params, rpc_url=rpc_url, proxy=proxy, **kwargs))
    fetch_book = fetch_book_fn or (
        lambda token: fetch_clob_book(token, proxy=proxy))
    load_index = load_token_index_fn or load_token_index
    asset_path = Path(asset_index)
    if not asset_path.is_absolute() and not asset_path.exists():
        asset_path = ROOT / asset_path
    asset_index_sha256_at_start = (
        _sha256(asset_path) if asset_path.is_file() else None)
    token_map = load_index(asset_path)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        name: out / name for name in (
            'detected.jsonl', 'raw_transactions.jsonl', 'books.jsonl',
            'receipts.jsonl', 'signals.jsonl',
        )
    }
    for path in paths.values():
        path.write_text('', encoding='utf-8')

    started_ts = float(clock())
    stop_ts = started_ts + float(minutes) * 60.0
    seen: set[tuple[str, str, str]] = set()
    events: dict[tuple[str, str, str], dict[str, Any]] = {}
    raw_txs: dict[str, dict[str, Any]] = {}
    raw_tx_written: set[str] = set()
    receipts: dict[str, dict[str, Any]] = {}
    pending_tx_hashes: set[str] = set()
    match_txs: set[str] = set()
    errors: list[str] = []
    polls = 0
    pending_available: bool | None = None
    start_block: int | None = None
    if completeness_scan:
        try:
            start_block = _chain_int(rpc('eth_blockNumber', []))
        except Exception as exc:
            errors.append(f'start block: {exc}')

    def record_book(event: dict[str, Any], phase: str, fetched_ts: float,
                    duration: float, book: Any, error: str | None = None) -> None:
        _append_jsonl(paths['books.jsonl'], {
            'tx': event['tx'], 'order_hash': event['order_hash'],
            'role': event['role'], 'token': event['token'], 'phase': phase,
            'fetched_ts': fetched_ts, 'duration_seconds': duration,
            'available': isinstance(book, dict), 'error': error,
            'book': book if isinstance(book, dict) else None,
        })

    def fetch_for_event(event: dict[str, Any], phase: str) -> Any:
        t0 = float(clock())
        try:
            book = fetch_book(event['token'])
            error = None
        except Exception as exc:
            book, error = None, str(exc)
        t1 = float(clock())
        event[f'{phase}_book_available'] = isinstance(book, dict)
        event[f'{phase}_book_fetched_ts'] = t1
        event[f'{phase}_book_fetch_duration_seconds'] = t1 - t0
        if error:
            errors.append(f'{phase} book {event["tx"]}: {error}')
        record_book(event, phase, t1, t1 - t0, book, error)
        return book

    def try_resolve(pending_event: dict[str, Any]) -> dict[str, Any] | None:
        tx_hash = pending_event['tx']
        try:
            receipt = rpc('eth_getTransactionReceipt', [tx_hash])
        except Exception as exc:
            errors.append(f'receipt {tx_hash}: {exc}')
            return None
        if not isinstance(receipt, dict):
            return None
        receipt_observed_ts = float(clock())
        try:
            block_number = receipt.get('blockNumber')
            mined_block = rpc('eth_getBlockByNumber', [block_number, False])
            if not isinstance(mined_block, dict):
                raise ValueError('mined block is not an object')
        except Exception as exc:
            errors.append(f'mined block {tx_hash}: {exc}')
            return None
        post_book = fetch_for_event(pending_event, 'post')
        resolved = resolve_mined_event(
            pending_event, raw_txs[tx_hash], receipt, mined_block,
            target=TARGET_WALLET, exchange=CTF_EXCHANGE,
            post_book=post_book if isinstance(post_book, dict) else {},
            post_detected_ts=receipt_observed_ts)
        resolved['receipt_observed_ts'] = receipt_observed_ts
        resolved['post_book_available'] = isinstance(post_book, dict)
        resolved.pop('post_book', None)
        if tx_hash not in receipts:
            receipts[tx_hash] = receipt
            _append_jsonl(paths['receipts.jsonl'], {
                'tx': tx_hash, 'observed_ts': receipt_observed_ts,
                'receipt': receipt,
            })
        return resolved

    while polls < (max_polls if max_polls is not None else 10**9):
        if polls >= min_polls and float(clock()) >= stop_ts:
            break
        if len(events) >= max_events:
            break
        polls += 1
        try:
            block = rpc('eth_getBlockByNumber', ['pending', True])
        except Exception as exc:
            errors.append(f'pending poll {polls}: {exc}')
            sleeper(interval)
            continue
        if not isinstance(block, dict):
            errors.append(f'pending poll {polls}: block is not an object')
            pending_available = False
            break
        txs = block.get('transactions') or []
        if any(not isinstance(tx, dict) for tx in txs):
            errors.append(
                f'pending poll {polls}: RPC returned hashes, not full transactions')
            pending_available = False
            break
        pending_available = True
        detected_ts = float(clock())
        for tx in txs:
            tx_hash = str(tx.get('hash') or '').lower()
            if tx_hash:
                pending_tx_hashes.add(tx_hash)
            if (str(tx.get('to') or '').lower() == CTF_EXCHANGE
                    and str(tx.get('input') or '').lower().startswith(
                        ctf_match_calldata.MATCH_ORDERS_SELECTOR)):
                match_txs.add(tx_hash)
        pending_rows = extract_pending_target_events(
            block, target=TARGET_WALLET, exchange=CTF_EXCHANGE,
            token_map=token_map, detected_ts=detected_ts)
        for pending_event in pending_rows:
            key = pending_event_key(pending_event)
            if key in seen:
                continue
            seen.add(key)
            raw_tx = pending_event.pop('raw_tx')
            raw_txs[pending_event['tx']] = raw_tx
            if pending_event['tx'] not in raw_tx_written:
                raw_tx_written.add(pending_event['tx'])
                _append_jsonl(paths['raw_transactions.jsonl'], raw_tx)
            pre_book = fetch_for_event(pending_event, 'pre')
            pre_execution = None
            if (isinstance(pre_book, dict)
                    and pending_event.get('side') in {'buy', 'sell'}
                    and _finite(pending_event.get('target_price')) is not None):
                pre_execution = book_execution(
                    pre_book, side=pending_event['side'],
                    target_price=float(pending_event['target_price']),
                    detected_ts=float(pending_event['pre_book_fetched_ts']))
            pending_event['pre_execution'] = pre_execution
            pending_event['copyable_pre'] = (
                bool(pre_execution['copyable'])
                if pre_execution is not None else None)
            events[key] = pending_event
            _append_jsonl(paths['detected.jsonl'], pending_event)
            if len(events) >= max_events:
                break

        for key, pending_event in list(events.items()):
            if (pending_event.get('receipt_found') is not None
                    or pending_event.get('paired_transition') is not None):
                continue
            resolved = try_resolve(pending_event)
            if resolved is not None:
                events[key] = resolved
        sleeper(interval)

    if final_resolve:
        for key, pending_event in list(events.items()):
            if (pending_event.get('receipt_found') is not None
                    or pending_event.get('paired_transition') is not None):
                continue
            resolved = try_resolve(pending_event)
            if resolved is not None:
                events[key] = resolved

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
    if completeness_scan and start_block is not None:
        try:
            end_block = _chain_int(rpc('eth_blockNumber', []))
            if end_block is None:
                raise ValueError('end block is not an integer')
            mined_rows = scan_target_order_fills(
                rpc, start_block + 1, end_block,
                target=TARGET_WALLET, exchange=CTF_EXCHANGE)
            coverage = summarize_pending_coverage(mined_rows, events.values())
            with (out / 'mined_target_fills.jsonl').open('w', encoding='utf-8') as handle:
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
    summary = summarize_events(events.values(), run_meta={
        'started_ts': started_ts, 'ended_ts': ended_ts, 'polls': polls,
        'errors': errors, 'pending_available': bool(pending_available),
    })
    summary.update({
        'pending_transactions_seen': len(pending_tx_hashes),
        'match_orders_transactions_seen': len(match_txs),
        'decoded_match_orders': len(match_txs),
        'completeness_scan_attempted': bool(completeness_scan),
        'completeness_scan_ok': coverage is not None,
        'start_block': start_block,
        'end_block': end_block if completeness_scan and start_block is not None else None,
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
    })
    _write_json(out / 'SUMMARY.json', summary)
    (out / 'SUMMARY.md').write_text(
        '# Stage AE Summary\n\n```json\n'
        + json.dumps(summary, indent=2, sort_keys=True) + '\n```\n',
        encoding='utf-8')
    _write_probe_readme(out, summary)
    source = {
        'kind': KIND,
        'target': TARGET_WALLET,
        'exchange': CTF_EXCHANGE,
        'rpc_url': rpc_url,
        'read_only': True,
        'orders_submitted': 0,
        'protocol': 'data/research/target_behavior_replication_2026-11-04/'
                    'STAGE_AE_PENDING_ORDER_OBSERVABILITY_PROTOCOL.md',
        'asset_index': str(asset_path),
        'asset_index_sha256': asset_index_sha256_at_start,
        'token_map_used_sha256': _sha256(out / 'token_map_used.json'),
        'token_map_entries': len(token_map_used),
        'pending_available': bool(pending_available),
        'errors': errors,
        'counts': {
            'events': summary['events'],
            'raw_transactions': len(raw_txs),
            'receipts': len(receipts),
            'pending_transactions_seen': len(pending_tx_hashes),
            'match_orders_transactions_seen': len(match_txs),
            'mined_target_orders': summary['mined_target_orders'],
            'pending_observed_target_orders': summary['pending_observed_target_orders'],
            'pending_missed_target_orders': summary['pending_missed_target_orders'],
        },
    }
    _write_json(out / 'SOURCE_AUDIT.json', source)
    (out / 'RUNBOOK.md').write_text(
        '# Stage AE runbook\n\n```bash\n'
        'python3 scripts/target_pending_order_observation.py \\\n'
        '  --minutes 60 --interval 0.25 \\\n'
        '  --output-dir data/research/target_behavior_replication_2026-11-04/'
        'stage_ae_pending_order_observability_<UTCstamp>\n'
        'python3 scripts/audit_target_pending_order_observation.py \\\n'
        '  data/research/target_behavior_replication_2026-11-04/'
        'stage_ae_pending_order_observability_<UTCstamp>\n'
        '```\n', encoding='utf-8')
    files = [p for p in out.iterdir() if p.is_file() and p.name != 'SHA256SUMS']
    (out / 'SHA256SUMS').write_text(
        ''.join(f'{_sha256(path)}  ./{path.name}\n' for path in sorted(files)),
        encoding='utf-8')
    return summary


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=60.0)
    parser.add_argument('--interval', type=float, default=.25)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--rpc-url', default=DEFAULT_RPC)
    parser.add_argument('--proxy', default=DEFAULT_PROXY)
    parser.add_argument('--max-events', type=int, default=500)
    parser.add_argument('--asset-index', default=DEFAULT_ASSET_INDEX)
    args = parser.parse_args()
    summary = run_probe(
        minutes=args.minutes, interval=args.interval,
        output_dir=args.output_dir, rpc_url=args.rpc_url,
        proxy=args.proxy, max_events=args.max_events,
        asset_index=args.asset_index)
    print(json.dumps(summary, indent=2, sort_keys=True))



def scan_target_order_fills(
    rpc_call_fn: Any,
    start_block: int,
    end_block: int,
    *,
    target: str = TARGET_WALLET,
    exchange: str = CTF_EXCHANGE,
    chunk_blocks: int = 100,
) -> list[dict[str, Any]]:
    """Decode target-owned OrderFilled logs over a mined block range."""
    import target_order_lifecycle_audit as life
    if int(start_block) > int(end_block):
        raise ValueError('start_block must not exceed end_block')
    maker_topic = '0x' + '0' * 24 + str(target).lower()[2:]
    out: dict[tuple[str, str], dict[str, Any]] = {}
    chunk = max(1, int(chunk_blocks))
    cursor = int(start_block)
    while cursor <= int(end_block):
        stop = min(int(end_block), cursor + chunk - 1)
        logs = rpc_call_fn('eth_getLogs', [{
            'address': exchange,
            'fromBlock': hex(cursor),
            'toBlock': hex(stop),
            'topics': [life.ORDER_FILLED_TOPIC, None, maker_topic, None],
        }])
        if not isinstance(logs, list):
            raise ValueError('eth_getLogs result is not a list')
        for fill in life.decode_logs(logs):
            if not fill.get('target_order'):
                continue
            key = (str(fill.get('tx') or '').lower(),
                   str(fill.get('order_hash') or '').lower())
            out.setdefault(key, fill)
        cursor = stop + 1
    return sorted(out.values(), key=lambda row: (
        int(row.get('block_number') or 0),
        int(row.get('log_index') or 0), row['tx'], row['order_hash']))


def summarize_pending_coverage(
    mined_fills: Iterable[dict[str, Any]],
    events: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    mined: dict[tuple[str, str], str | None] = {}
    for fill in mined_fills:
        key = (str(fill.get('tx') or '').lower(),
               str(fill.get('order_hash') or '').lower())
        mined.setdefault(key, str(fill.get('order_role') or '').lower() or None)
    observed_keys = {
        (str(row.get('tx') or '').lower(),
         str(row.get('order_hash') or '').lower())
        for row in events}
    by_role: dict[str, dict[str, int]] = {}
    for key, role in mined.items():
        label = role or 'unknown'
        bucket = by_role.setdefault(label, {'mined': 0, 'observed': 0, 'missed': 0})
        bucket['mined'] += 1
        if key in observed_keys:
            bucket['observed'] += 1
        else:
            bucket['missed'] += 1
    total = len(mined)
    observed = sum(key in observed_keys for key in mined)
    return {
        'mined_target_orders': total,
        'pending_observed': observed,
        'pending_missed': total - observed,
        'pending_coverage_rate': observed / total if total else None,
        'by_role': dict(sorted(by_role.items())),
        'missed': [
            {'tx': tx, 'order_hash': order_hash, 'role': role or 'unknown'}
            for (tx, order_hash), role in sorted(mined.items())
            if (tx, order_hash) not in observed_keys],
    }

if __name__ == '__main__':
    main()
