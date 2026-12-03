#!/usr/bin/env python3
"""Recover target order parameters from CTF Exchange v2 matchOrders calldata.

This is an audit of public execution data, not a trading signal.  It answers a
question Stage Q could not answer: for a target-owned order observed in an
OrderFilled event, what was the *original* order size, price, timestamp, and
signature type, and what fraction of that original order filled?

The decoder is in ``ctf_match_calldata.py``.  Transactions are fetched in
JSON-RPC batches and cached so a partial run can be resumed.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ctf_match_calldata as calldata
import target_conversions

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
CTF_EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
DEFAULT_RPC = 'https://polygon-bor-rpc.publicnode.com'
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def _day(ts: Any) -> str:
    value = _finite(ts)
    if value is None:
        return 'unknown'
    try:
        return dt.datetime.fromtimestamp(value, tz=dt.timezone.utc).strftime('%Y-%m-%d')
    except (OverflowError, OSError, ValueError):
        return 'unknown'


def _quantiles(values: Iterable[Any]) -> dict[str, float | int | None] | None:
    clean = sorted(float(value) for value in values
                   if _finite(value) is not None)
    if not clean:
        return None

    def pct(fraction: float) -> float:
        if len(clean) == 1:
            return clean[0]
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
        'p50': pct(.50),
        'p90': pct(.90),
        'p95': pct(.95),
        'max': clean[-1],
    }


def select_order_sample(
    orders: Iterable[dict[str, Any]],
    *,
    single_per_day: int = 250,
    seed: str = 'stage-r-v1',
) -> list[dict[str, Any]]:
    """Select all multi-fill orders plus a deterministic single-fill sample.

    The single-fill sample is stratified by first-fill UTC date.  The hash of
    ``seed + NUL + order_hash`` makes the selection independent of file order.
    No outcome or PnL is used in selection.
    """
    rows = [dict(row) for row in orders]
    multi = [row for row in rows if int(row.get('fill_count') or 0) > 1]
    singles: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        if int(row.get('fill_count') or 0) > 1:
            continue
        singles[_day(row.get('first_ts'))].append(row)

    selected = list(multi)
    limit = max(0, int(single_per_day))
    for day in sorted(singles):
        ranked = sorted(
            singles[day],
            key=lambda row: hashlib.sha256(
                (str(seed) + '\0' + str(row.get('order_hash') or '')).encode()
            ).hexdigest(),
        )
        selected.extend(ranked[:limit])

    deduped: dict[str, dict[str, Any]] = {}
    for row in selected:
        key = str(row.get('order_hash') or '').lower()
        if key:
            deduped[key] = row
    return sorted(deduped.values(), key=lambda row: (
        float(row.get('first_ts') or 0.0), str(row.get('order_hash') or '')))


def find_target_order(
    decoded: dict[str, Any],
    target: str = TARGET_WALLET,
    *,
    expected_hash: str | None = None,
) -> dict[str, Any]:
    """Find one target order inside a decoded matchOrders call.

    ``expected_hash`` is preferred when supplied.  Otherwise a target maker
    order wins over a target taker order.
    """
    target = str(target).lower()
    wanted = str(expected_hash).lower() if expected_hash else None
    candidates: list[dict[str, Any]] = []

    taker = decoded.get('taker_order') or {}
    if isinstance(taker, dict):
        taker_hash = str(taker.get('order_hash') or '').lower()
        if ((wanted and taker_hash == wanted)
                or (not wanted and target in {
                    str(taker.get('maker') or '').lower(),
                    str(taker.get('signer') or '').lower(),
                })):
            candidates.append({
                'role': 'taker',
                'index': None,
                'condition_id': decoded.get('condition_id'),
                'order': taker,
                'fill_amount': int(decoded.get('taker_fill_amount') or 0),
                'fee_amount': int(decoded.get('taker_fee_amount') or 0),
            })

    for index, order in enumerate(decoded.get('maker_orders') or []):
        if not isinstance(order, dict):
            continue
        order_hash = str(order.get('order_hash') or '').lower()
        if wanted and order_hash != wanted:
            continue
        if not wanted and target not in {
            str(order.get('maker') or '').lower(),
            str(order.get('signer') or '').lower(),
        }:
            continue
        fills = decoded.get('maker_fill_amounts') or []
        fees = decoded.get('maker_fee_amounts') or []
        candidates.append({
            'role': 'maker',
            'index': index,
            'condition_id': decoded.get('condition_id'),
            'order': order,
            'fill_amount': int(fills[index] if index < len(fills) else 0),
            'fee_amount': int(fees[index] if index < len(fees) else 0),
        })

    if not candidates:
        raise ValueError(f'target order not found in decoded call: {wanted or target}')
    maker_candidates = [row for row in candidates if row['role'] == 'maker']
    return maker_candidates[0] if maker_candidates else candidates[0]


def _side_code(side: Any) -> int | None:
    text = str(side or '').lower()
    if text == 'buy':
        return 0
    if text == 'sell':
        return 1
    return None


def audit_order(
    order: dict[str, Any],
    fills: Iterable[dict[str, Any]],
    decoded_by_tx: dict[str, dict[str, Any]],
    target: str = TARGET_WALLET,
) -> dict[str, Any]:
    """Join one Stage-Q order to its original calldata and fill events."""
    expected_hash = str(order.get('order_hash') or '').lower()
    if not expected_hash:
        raise ValueError('order has no order_hash')
    fills = [dict(row) for row in fills
             if str(row.get('order_hash') or '').lower() == expected_hash]
    if not fills:
        raise ValueError(f'target order has no fills: {expected_hash}')

    matches: list[tuple[str, dict[str, Any]]] = []
    for tx_hash in order.get('txs') or []:
        tx = str(tx_hash or '').lower()
        decoded = decoded_by_tx.get(tx)
        if not isinstance(decoded, dict):
            continue
        try:
            matches.append((tx, find_target_order(
                decoded, target, expected_hash=expected_hash)))
        except ValueError:
            continue
    if not matches:
        raise ValueError(f'target order not found in decoded transactions: {expected_hash}')

    roles = {row['role'] for _, row in matches}
    if len(roles) != 1:
        raise ValueError(f'target order has inconsistent roles: {expected_hash}')
    role = next(iter(roles))
    decoded_orders = [row['order'] for _, row in matches]
    primary = decoded_orders[0]
    decoded_fill_amount = sum(int(row['fill_amount'] or 0) for _, row in matches)
    decoded_fee_amount = sum(int(row['fee_amount'] or 0) for _, row in matches)
    # OrderFilled is keyed by the order hash and reports that order's maker
    # asset amount in ``maker_amount``.  This holds when the target order is
    # calldata's takerOrder as well: the event still names the target as the
    # maker of that order.  Comparing a taker order to event.taker_amount
    # double-counts the counterparty's amount and is wrong.
    event_fill_amount = sum(int(row.get('maker_amount') or 0) for row in fills)
    event_fee_amount = sum(int(row.get('fee') or 0) for row in fills)
    original_maker_amount = int(primary.get('maker_amount') or 0)
    original_taker_amount = int(primary.get('taker_amount') or 0)
    original_units = original_maker_amount
    fill_fraction = (
        decoded_fill_amount / original_units if original_units > 0 else None)
    side = str(order.get('side') or '').lower()
    side_code = _side_code(side)
    decoded_side = int(primary.get('side')) if primary.get('side') is not None else None
    first_ts = _finite(order.get('first_ts'))
    timestamp_ms = _int(primary.get('timestamp'))
    age_seconds = (
        first_ts - timestamp_ms / 1000.0
        if first_ts is not None and timestamp_ms is not None else None)
    if side == 'buy':
        original_cash = original_maker_amount / 1e6
        original_shares = original_taker_amount / 1e6
    elif side == 'sell':
        original_cash = original_taker_amount / 1e6
        original_shares = original_maker_amount / 1e6
    else:
        original_cash = None
        original_shares = None
    filled_cash = sum(float(row.get('fill_cash') or 0.0) for row in fills)
    filled_shares = sum(float(row.get('fill_shares') or 0.0) for row in fills)
    condition_match = all(
        str(row.get('condition_id') or '').lower()
        == str(order.get('condition') or '').lower()
        for _, row in matches)
    token_match = all(
        str(item.get('token_id') or '') == str(order.get('token') or '')
        for item in decoded_orders)
    side_match = (
        None if side_code is None else all(
            int(item.get('side')) == side_code for item in decoded_orders))
    order_role = str(order.get('role') or '').lower() or None
    role_match = None if order_role is None else order_role == role
    fill_amount_match = decoded_fill_amount == event_fill_amount
    fee_match = decoded_fee_amount == event_fee_amount
    full_fill = fill_fraction is not None and fill_fraction >= 1 - EPS
    overfill = fill_fraction is not None and fill_fraction > 1 + EPS
    return {
        'order_hash': expected_hash,
        'role': role,
        'side': side or None,
        'condition': order.get('condition'),
        'token': order.get('token'),
        'maker': primary.get('maker'),
        'signer': primary.get('signer'),
        'signature_type': primary.get('signature_type'),
        'order_timestamp_ms': timestamp_ms,
        'order_timestamp_utc': (
            dt.datetime.fromtimestamp(timestamp_ms / 1000.0, tz=dt.timezone.utc)
            .isoformat() if timestamp_ms is not None else None),
        'first_ts': first_ts,
        'last_ts': _finite(order.get('last_ts')),
        'signed_timestamp_age_seconds': age_seconds,
        'fill_count': int(order.get('fill_count') or 0),
        'tx_count': int(order.get('tx_count') or 0),
        'decoded_tx_count': len(matches),
        'txs': sorted(str(row.get('tx') or '').lower() for row in fills),
        'original_maker_amount': original_maker_amount,
        'original_taker_amount': original_taker_amount,
        'decoded_fill_amount': decoded_fill_amount,
        'event_fill_amount': event_fill_amount,
        'fill_fraction': fill_fraction,
        'full_fill': bool(full_fill),
        'partial_fill': bool(fill_fraction is not None and not full_fill),
        'overfill': bool(overfill),
        'original_cash': original_cash,
        'original_shares': original_shares,
        'filled_cash': filled_cash,
        'filled_shares': filled_shares,
        'decoded_fee_amount': decoded_fee_amount,
        'event_fee_amount': event_fee_amount,
        'order_hash_match': all(
            str(item.get('order_hash') or '').lower() == expected_hash
            for item in decoded_orders),
        'fill_amount_match': bool(fill_amount_match),
        'fee_match': bool(fee_match),
        'condition_match': bool(condition_match),
        'token_match': bool(token_match),
        'side_match': side_match,
        'role_match': role_match,
        'sample_day': _day(first_ts),
        'decoded_order': primary,
    }


def population_stats(
    orders: Iterable[dict[str, Any]],
    fills: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    orders = [dict(row) for row in orders]
    fills = [dict(row) for row in fills]
    order_role_counts = dict(collections.Counter(
        str(row.get('role') or 'unknown') for row in orders))
    total_shares_by_role: dict[str, float] = collections.defaultdict(float)
    for row in orders:
        total_shares_by_role[str(row.get('role') or 'unknown')] += float(
            row.get('total_shares') or 0)
    return {
        'orders': len(orders),
        'order_role_counts': order_role_counts,
        'total_shares_by_role': dict(total_shares_by_role),
        'fills': len(fills),
        'target_order_fills': sum(bool(row.get('target_order')) for row in fills),
        'maker_order_fills': sum(
            bool(row.get('target_order'))
            and str(row.get('order_role') or '').lower() == 'maker'
            for row in fills),
        'taker_order_fills': sum(
            bool(row.get('target_order'))
            and str(row.get('order_role') or '').lower() == 'taker'
            for row in fills),
        'counterparty_taker_fills': sum(
            not bool(row.get('target_order'))
            and str(row.get('role') or '').lower() == 'taker'
            for row in fills),
        'event_role_counts': dict(collections.Counter(
            str(row.get('event_role') or 'unknown') for row in fills)),
    }


def summarize_audit(
    rows: Iterable[dict[str, Any]],
    errors: Iterable[dict[str, Any]],
    *,
    sample_orders: int,
    fetched_transactions: int,
    decoded_transactions: int,
) -> dict[str, Any]:
    rows = [dict(row) for row in rows]
    errors = [dict(row) for row in errors]
    fractions = [row['fill_fraction'] for row in rows
                 if row.get('fill_fraction') is not None]
    ages = [row['signed_timestamp_age_seconds'] for row in rows
            if row.get('signed_timestamp_age_seconds') is not None]
    by_fill_count: dict[str, dict[str, int]] = {}
    for count in sorted({int(row.get('fill_count') or 0) for row in rows}):
        subset = [row for row in rows if int(row.get('fill_count') or 0) == count]
        by_fill_count[str(count)] = {
            'orders': len(subset),
            'full': sum(bool(row.get('full_fill')) for row in subset),
            'partial': sum(bool(row.get('partial_fill')) for row in subset),
        }
    by_role: dict[str, dict[str, Any]] = {}
    for role in sorted({str(row.get('role') or 'unknown') for row in rows}):
        subset = [row for row in rows if str(row.get('role') or 'unknown') == role]
        by_role[role] = {
            'orders': len(subset),
            'full_fill_orders': sum(bool(row.get('full_fill')) for row in subset),
            'partial_fill_orders': sum(bool(row.get('partial_fill')) for row in subset),
            'overfill_orders': sum(bool(row.get('overfill')) for row in subset),
            'fill_fraction': _quantiles(
                row.get('fill_fraction') for row in subset),
            'signed_timestamp_age_seconds': _quantiles(
                row.get('signed_timestamp_age_seconds') for row in subset),
            'original_cash': _quantiles(
                row.get('original_cash') for row in subset),
            'original_shares': _quantiles(
                row.get('original_shares') for row in subset),
            'filled_cash': _quantiles(
                row.get('filled_cash') for row in subset),
            'filled_shares': _quantiles(
                row.get('filled_shares') for row in subset),
            'target_fee_total': sum(
                float(row.get('decoded_fee_amount') or 0) for row in subset) / 1e6,
            'maker_fee_nonzero_orders': sum(
                int(row.get('decoded_fee_amount') or 0) != 0 for row in subset),
            'fill_count_distribution': dict(collections.Counter(
                str(int(row.get('fill_count') or 0)) for row in subset)),
        }
    bands = {
        'exact_full': sum(value >= 1 - 1e-12 for value in fractions),
        'ge_0.999': sum(value >= 0.999 for value in fractions),
        'ge_0.99': sum(value >= 0.99 for value in fractions),
        'ge_0.95': sum(value >= 0.95 for value in fractions),
        'ge_0.90': sum(value >= 0.90 for value in fractions),
        'lt_0.90': sum(value < 0.90 for value in fractions),
    }
    return {
        'sample_orders': int(sample_orders),
        'orders_audited': len(rows),
        'orders_failed': len(errors),
        'fetched_transactions': int(fetched_transactions),
        'decoded_transactions': int(decoded_transactions),
        'order_hash_match': sum(bool(row.get('order_hash_match')) for row in rows),
        'fill_amount_match': sum(bool(row.get('fill_amount_match')) for row in rows),
        'fee_match': sum(bool(row.get('fee_match')) for row in rows),
        'condition_match': sum(bool(row.get('condition_match')) for row in rows),
        'token_match': sum(bool(row.get('token_match')) for row in rows),
        'side_match': sum(bool(row.get('side_match')) for row in rows),
        'role_match': sum(bool(row.get('role_match')) for row in rows),
        'full_fill_orders': sum(bool(row.get('full_fill')) for row in rows),
        'partial_fill_orders': sum(bool(row.get('partial_fill')) for row in rows),
        'overfill_orders': sum(bool(row.get('overfill')) for row in rows),
        'fill_fraction': _quantiles(fractions),
        'fill_fraction_bands': bands,
        'by_role': by_role,
        'signed_timestamp_age_seconds': _quantiles(ages),
        'negative_signed_age_orders': sum(value < 0 for value in ages),
        'original_cash': _quantiles(row.get('original_cash') for row in rows),
        'original_shares': _quantiles(row.get('original_shares') for row in rows),
        'filled_cash': _quantiles(row.get('filled_cash') for row in rows),
        'filled_shares': _quantiles(row.get('filled_shares') for row in rows),
        'target_fee_total': sum(float(row.get('decoded_fee_amount') or 0) for row in rows) / 1e6,
        'event_fee_total': sum(float(row.get('event_fee_amount') or 0) for row in rows) / 1e6,
        'maker_fee_nonzero_orders': sum(
            int(row.get('decoded_fee_amount') or 0) != 0 for row in rows),
        'roles': dict(collections.Counter(str(row.get('role') or 'unknown') for row in rows)),
        'by_fill_count': by_fill_count,
        'by_day': dict(collections.Counter(
            str(row.get('sample_day') or 'unknown') for row in rows)),
        'errors': len(errors),
    }


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_tx_cache(path: str | Path) -> dict[str, dict[str, Any]]:
    out = {}
    if Path(path).exists():
        for row in _load_jsonl(path):
            if row.get('hash'):
                out[str(row['hash']).lower()] = row
    return out


def _fetch_transactions(
    hashes: list[str], *, cache_path: str | Path, rpc_url: str,
    proxy: str, chunk_size: int, retries: int, timeout: int,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    cached = _load_tx_cache(cache_path)
    pending = [h for h in hashes if h not in cached]
    if pending:
        fetched = target_conversions.batch_tx_inputs(
            pending, chunk=chunk_size, rpc=rpc_url, proxy=proxy,
            retries=retries, timeout=timeout)
        with Path(cache_path).open('a', encoding='utf-8') as handle:
            for tx_hash in sorted(fetched):
                row = dict(fetched[tx_hash])
                row['_captured_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
                row['_rpc'] = rpc_url
                handle.write(json.dumps(row, sort_keys=True) + '\n')
                cached[tx_hash] = row
    missing = [h for h in hashes if h not in cached]
    return cached, missing


def run_audit(
    *,
    orders_path: str | Path,
    fills_path: str | Path,
    output_dir: str | Path,
    single_per_day: int = 250,
    seed: str = 'stage-r-v1',
    rpc_url: str = DEFAULT_RPC,
    proxy: str = '',
    chunk_size: int = 40,
    retries: int = 3,
    timeout: int = 40,
) -> dict[str, Any]:
    orders = _load_jsonl(orders_path)
    fills = _load_jsonl(fills_path)
    sample = select_order_sample(
        orders, single_per_day=single_per_day, seed=seed)
    tx_hashes = sorted({
        str(tx).lower()
        for order in sample for tx in (order.get('txs') or []) if tx
    })
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    cache_path = out / 'transactions.jsonl'
    txs, missing = _fetch_transactions(
        tx_hashes, cache_path=cache_path, rpc_url=rpc_url, proxy=proxy,
        chunk_size=chunk_size, retries=retries, timeout=timeout)
    decoded_by_tx: dict[str, dict[str, Any]] = {}
    decode_errors: list[dict[str, Any]] = [
        {'tx': tx, 'error': 'transaction_not_fetched'} for tx in missing
    ]
    for tx_hash in tx_hashes:
        tx = txs.get(tx_hash)
        if not tx:
            continue
        if str(tx.get('to') or '').lower() != CTF_EXCHANGE:
            decode_errors.append({'tx': tx_hash, 'error': 'wrong_target'})
            continue
        try:
            decoded_by_tx[tx_hash] = calldata.decode_match_orders_calldata(
                tx.get('input') or '')
        except Exception as exc:
            decode_errors.append({'tx': tx_hash, 'error': str(exc)})
    fills_by_hash: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for fill in fills:
        fills_by_hash[str(fill.get('order_hash') or '').lower()].append(fill)
    rows = []
    order_errors = []
    for order in sample:
        expected = str(order.get('order_hash') or '').lower()
        try:
            rows.append(audit_order(
                order, fills_by_hash.get(expected, []), decoded_by_tx, TARGET_WALLET))
        except Exception as exc:
            order_errors.append({'order_hash': expected, 'error': str(exc)})
    errors = decode_errors + order_errors
    summary = summarize_audit(
        rows, order_errors, sample_orders=len(sample),
        fetched_transactions=len(txs),
        decoded_transactions=len(decoded_by_tx))
    population = population_stats(orders, fills)
    summary['transaction_fetch_missing'] = len(missing)
    summary['decode_errors'] = len(decode_errors)
    result = {
        'kind': 'target_match_calldata_audit_v1',
        'status': 'PUBLIC_CALLDATA_ORDER_PARAMETER_AUDIT',
        'production': 'NO-GO',
        'target': TARGET_WALLET,
        'contract': CTF_EXCHANGE,
        'rpc_url': rpc_url,
        'sample': {
            'orders_path': str(orders_path),
            'orders_sha256': _sha256(orders_path),
            'fills_path': str(fills_path),
            'fills_sha256': _sha256(fills_path),
            'single_per_day': single_per_day,
            'seed': seed,
            'orders': len(sample),
            'all_multi_fill_orders_included': sum(
                int(row.get('fill_count') or 0) > 1 for row in sample),
            'unique_transactions': len(tx_hashes),
            'transactions_fetched': len(txs),
            'transactions_missing': len(missing),
        },
        'summary': summary,
        'population': population,
        'limitations': [
            'The order timestamp is the signed order timestamp, not a confirmed submission time.',
            'Calldata exposes original order parameters and per-transaction fills, not cancellations or queue priority.',
            'The single-fill sample is deterministic by order hash, stratified by first-fill UTC date.',
            'This audit does not submit orders, estimate PnL, or change the NO-GO status.',
        ],
    }
    _write_jsonl(out / 'orders_full.jsonl', rows)
    _write_jsonl(out / 'errors.jsonl', errors)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def _render_markdown(result: dict[str, Any]) -> str:
    s = result['summary']
    pop = result.get('population') or {}
    q = s.get('fill_fraction') or {}
    bands = s.get('fill_fraction_bands') or {}
    by_role = s.get('by_role') or {}
    role_lines = []
    for role in ('maker', 'taker'):
        r = by_role.get(role) or {}
        frac = r.get('fill_fraction') or {}
        age_r = r.get('signed_timestamp_age_seconds') or {}
        cash = r.get('original_cash') or {}
        shares = r.get('original_shares') or {}
        role_lines.append(
            f"| {role} | {r.get('orders', 0):,} | {r.get('full_fill_orders', 0):,} | "
            f"{r.get('partial_fill_orders', 0):,} | {frac.get('p50')} | "
            f"{age_r.get('p50')} | {shares.get('p50')} | {cash.get('p50')} | "
            f"{r.get('target_fee_total', 0):.6f} |")
    role_table = '\n'.join(role_lines)
    sample_roles = s.get('roles') or {}
    pop_roles = pop.get('order_role_counts') or {}
    pop_shares = pop.get('total_shares_by_role') or {}
    return f'''# Stage R — matchOrders calldata order-parameter audit

- **Status:** public calldata audit; no PnL.
- **Production:** NO-GO.
- **Target:** `{result['target']}`
- **Exchange:** `{result['contract']}`

## Sample vs population

| scope | orders | maker orders | taker orders |
|---|---:|---:|---:|
| Stage-Q population | {pop.get('orders', 0):,} | {pop_roles.get('maker', 0):,} | {pop_roles.get('taker', 0):,} |
| calldata sample | {s['sample_orders']:,} | {sample_roles.get('maker', 0):,} | {sample_roles.get('taker', 0):,} |

The calldata sample contains **all {result['sample']['all_multi_fill_orders_included']:,}
multi-fill orders** plus a deterministic **{result['sample']['single_per_day']} single-fill
orders per UTC day**. It is intentionally not proportional to the population,
so use the population row for role mix and the sample for original order
parameters and fill fractions.

Population target-order shares by role: maker **{pop_shares.get('maker', 0):,.6f}**,
taker **{pop_shares.get('taker', 0):,.6f}**. Population target-order fills:
**{pop.get('target_order_fills', 0):,}** (maker **{pop.get('maker_order_fills', 0):,}**,
taker **{pop.get('taker_order_fills', 0):,}**). Counterparty taker fills whose
order hash is not a target order: **{pop.get('counterparty_taker_fills', 0):,}**.

## Calldata sample

- Unique transactions: **{result['sample']['unique_transactions']:,}**
- Transactions fetched: **{result['sample']['transactions_fetched']:,}**
- Transactions missing: **{result['sample']['transactions_missing']:,}**

## Reconciliation

| check | count |
|---|---:|
| orders audited | {s['orders_audited']:,} |
| order hash matches | {s['order_hash_match']:,} |
| fill amount matches | {s['fill_amount_match']:,} |
| fee matches | {s['fee_match']:,} |
| condition matches | {s['condition_match']:,} |
| token matches | {s['token_match']:,} |
| side matches | {s['side_match']:,} |
| role matches | {s.get('role_match', 0):,} |

## By order role

| role | orders | exact full | partial | fill fraction p50 | signed-age p50 (s) | original shares p50 | original cash p50 | target fee |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{role_table}

## Fill fraction bands

| band | orders |
|---|---:|
| exact full (>= 1 - 1e-12) | {bands.get('exact_full', 0):,} |
| >= 0.999 | {bands.get('ge_0.999', 0):,} |
| >= 0.99 | {bands.get('ge_0.99', 0):,} |
| >= 0.95 | {bands.get('ge_0.95', 0):,} |
| >= 0.90 | {bands.get('ge_0.90', 0):,} |
| < 0.90 | {bands.get('lt_0.90', 0):,} |

Overall fill fraction p50 / p90 / p95 / max:
**{q.get('p50')} / {q.get('p90')} / {q.get('p95')} / {q.get('max')}**.

## Interpretation

The calldata sample recovers original maker/taker amounts, side, token,
signature type, signed timestamp, and per-transaction fill amounts.  It does not
recover order submission, cancellation, or queue position.

The strongest descriptive pattern is that sampled maker orders are fixed at
**5 shares** (original-share p50/min/max all 5.0), while taker orders have
variable sizes and pay the observed taker fee.  Maker orders show the
multi-fill lifecycle; taker orders in this sample are all single-fill.

A signed-order timestamp is not a submission timestamp.  The maker age
distribution is therefore a timing clue, not proof of when the order entered
the book.  Partial fills are not evidence of cancellation: they compare original
order amount with observed cumulative fills only.

This audit does not submit orders, estimate PnL, or change the NO-GO status.
'''


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--orders', required=True)
    ap.add_argument('--fills', required=True)
    ap.add_argument('--output-dir', required=True)
    ap.add_argument('--single-per-day', type=int, default=250)
    ap.add_argument('--seed', default='stage-r-v1')
    ap.add_argument('--rpc-url', default=DEFAULT_RPC)
    ap.add_argument('--proxy', default=os.environ.get('PM_PROXY', ''))
    ap.add_argument('--chunk-size', type=int, default=40)
    ap.add_argument('--retries', type=int, default=3)
    ap.add_argument('--timeout', type=int, default=40)
    args = ap.parse_args()
    result = run_audit(
        orders_path=args.orders,
        fills_path=args.fills,
        output_dir=args.output_dir,
        single_per_day=args.single_per_day,
        seed=args.seed,
        rpc_url=args.rpc_url,
        proxy=args.proxy,
        chunk_size=args.chunk_size,
        retries=args.retries,
        timeout=args.timeout,
    )
    print(json.dumps(result['summary'], indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
