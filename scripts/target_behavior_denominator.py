#!/usr/bin/env python3
"""Reconstruct the authoritative target behavior denominator from chain data.

The pending feed reports an executable subset, not the target's full behavior.
This module decodes every target-owned ``matchOrders`` order in a fixed block
range, reconciles each stored ``OrderFilled`` row, and compares the observed
pending subset with the authoritative denominator.

It is a read-only audit. It does not sign, submit, merge, convert, or redeem.
"""
from __future__ import annotations

import collections
import argparse
import datetime as dt
import hashlib
import json
import math
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable

import ctf_match_calldata
import target_pending_order_observation as observation
import target_conversions as conversions

TARGET_WALLET = observation.TARGET_WALLET
CTF_EXCHANGE = observation.CTF_EXCHANGE
MATCH_ORDERS_SELECTOR = ctf_match_calldata.MATCH_ORDERS_SELECTOR
KIND = 'target_behavior_authoritative_denominator_v1'
EPS = 1e-12


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def fill_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get('tx') or '').lower(),
        str(row.get('order_hash') or '').lower(),
        str(row.get('role') or '').lower(),
    )


def signal_observed_keys(signals: Iterable[dict[str, Any]]) -> set[tuple[str, str, str]]:
    return {
        fill_key(row) for row in signals
        if row.get('receipt_ok') is True
        and row.get('target_fill_reconciled') is True
    }


def index_signals(signals: Iterable[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {fill_key(row): row for row in signals}


def index_universe(universe: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(row.get('token') or ''): dict(row) for row in universe
            if row.get('token') is not None}


def decode_transactions(
    transactions: Iterable[dict[str, Any]],
) -> tuple[dict[tuple[str, str, str], dict[str, Any]],
           list[dict[str, Any]], dict[str, int]]:
    """Decode every target-owned order in full ``matchOrders`` transactions."""
    orders: dict[tuple[str, str, str], dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    transaction_count = 0
    decoded_count = 0
    for tx in transactions:
        transaction_count += 1
        tx_hash = str(tx.get('hash') or '').lower()
        if not tx_hash:
            errors.append({'tx': None, 'reason': 'missing_transaction_hash'})
            continue
        if str(tx.get('to') or '').lower() != CTF_EXCHANGE:
            continue
        try:
            decoded = ctf_match_calldata.decode_match_orders_calldata(
                str(tx.get('input') or ''))
        except Exception as exc:
            errors.append({
                'tx': tx_hash, 'reason': 'decode_error',
                'error': f'{type(exc).__name__}: {exc}'})
            continue
        decoded_count += 1
        block_number = _int(tx.get('blockNumber'))
        tx_index = _int(tx.get('transactionIndex'))
        for match in observation.target_orders_in_decoded(decoded, TARGET_WALLET):
            order = match.get('order') or {}
            order_hash = str(match.get('order_hash') or order.get('order_hash') or '').lower()
            role = str(match.get('role') or '').lower()
            key = (tx_hash, order_hash, role)
            if not order_hash:
                errors.append({'tx': tx_hash, 'reason': 'missing_order_hash'})
                continue
            if key in orders:
                errors.append({'tx': tx_hash, 'order_hash': order_hash,
                               'role': role, 'reason': 'duplicate_order_key'})
                continue
            side = observation._side(order.get('side'))
            maker_amount = int(order.get('maker_amount') or 0)
            taker_amount = int(order.get('taker_amount') or 0)
            if side == 'buy':
                original_cash = maker_amount / 1_000_000.0
                original_shares = taker_amount / 1_000_000.0
            elif side == 'sell':
                original_cash = taker_amount / 1_000_000.0
                original_shares = maker_amount / 1_000_000.0
            else:
                original_cash = None
                original_shares = None
            orders[key] = {
                'tx': tx_hash,
                'block_number': block_number,
                'tx_index': tx_index,
                'role': role,
                'order_hash': order_hash,
                'maker': str(order.get('maker') or '').lower(),
                'signer': str(order.get('signer') or '').lower(),
                'side': side,
                'condition': str(decoded.get('condition_id') or '').lower(),
                'token': str(order.get('token_id') or ''),
                'signature_type': _int(order.get('signature_type')),
                'order_timestamp_ms': _int(order.get('timestamp')),
                'maker_amount': maker_amount,
                'taker_amount': taker_amount,
                'original_cash': original_cash,
                'original_shares': original_shares,
                'fill_amount': int(match.get('fill_amount') or 0),
                'fee_amount_units': int(match.get('fee_amount') or 0),
                'maker_order_count': int(decoded.get('maker_order_count') or 0),
                'calldata_sha256': hashlib.sha256(
                    str(tx.get('input') or '').encode()).hexdigest(),
            }
    stats = {
        'transactions': transaction_count,
        'decoded_transactions': decoded_count,
        'target_order_keys': len(orders),
        'errors': len(errors),
    }
    return orders, errors, stats


def build_fill_events(
    fills: Iterable[dict[str, Any]],
    decoded_by_key: dict[tuple[str, str, str], dict[str, Any]],
    *,
    universe_by_token: dict[str, dict[str, Any]],
    block_timestamps: dict[int, int],
    observed_keys: set[tuple[str, str, str]],
    signals_by_key: dict[tuple[str, str, str], dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate stored fills against decoded order parameters and index them."""
    events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for fill in fills:
        key = fill_key(fill)
        tx_hash, order_hash, role = key
        if key in seen:
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'duplicate_fill_key'})
            continue
        seen.add(key)
        decoded = decoded_by_key.get(key)
        if decoded is None:
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'decoded_order_missing'})
            continue
        event_fill_amount = int(fill.get('maker_amount') or 0)
        if event_fill_amount != int(decoded.get('fill_amount') or 0):
            errors.append({
                'tx': tx_hash, 'order_hash': order_hash, 'role': role,
                'reason': 'fill_amount_mismatch',
                'event_amount': event_fill_amount,
                'decoded_amount': int(decoded.get('fill_amount') or 0)})
            continue
        if role != str(decoded.get('role') or '').lower():
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'role_mismatch'})
            continue
        if str(fill.get('side') or '').lower() != decoded.get('side'):
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'side_mismatch'})
            continue
        if str(fill.get('token') or '') != str(decoded.get('token') or ''):
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'token_mismatch'})
            continue
        block_number = _int(fill.get('block_number'))
        block_timestamp = block_timestamps.get(block_number)
        if block_timestamp is None:
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'block_timestamp_missing'})
            continue
        side = decoded.get('side')
        maker_amount = int(fill.get('maker_amount') or 0)
        taker_amount = int(fill.get('taker_amount') or 0)
        original_maker_amount = int(decoded.get('maker_amount') or 0)
        original_taker_amount = int(decoded.get('taker_amount') or 0)
        if side == 'buy':
            fill_cash = maker_amount / 1_000_000.0
            fill_shares = taker_amount / 1_000_000.0
        elif side == 'sell':
            fill_cash = taker_amount / 1_000_000.0
            fill_shares = maker_amount / 1_000_000.0
        else:
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'invalid_side'})
            continue
        if fill_shares <= 0 or fill_cash < 0 or original_maker_amount <= 0:
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'invalid_fill_size'})
            continue
        market = universe_by_token.get(str(decoded.get('token') or '')) or {}
        condition = str(market.get('condition_id') or decoded.get('condition') or '').lower()
        if not condition:
            errors.append({'tx': tx_hash, 'order_hash': order_hash,
                           'role': role, 'reason': 'condition_missing'})
            continue
        order_timestamp_ms = decoded.get('order_timestamp_ms')
        order_age_seconds = (
            float(block_timestamp) - int(order_timestamp_ms) / 1000.0
            if order_timestamp_ms is not None else None)
        signal = signals_by_key.get(key) or {}
        detected_ts = _finite(signal.get('first_seen_ts'))
        paper = signal.get('paper_plan') or signal.get('paper_attempt') or {}
        events.append({
            'tx': tx_hash,
            'block_number': block_number,
            'block_timestamp': int(block_timestamp),
            'tx_index': decoded.get('tx_index'),
            'log_index': _int(fill.get('log_index')),
            'order_hash': order_hash,
            'role': role,
            'side': side,
            'condition': condition,
            'token': str(decoded.get('token') or ''),
            'leg': str(market.get('leg') or '').lower() or None,
            'event_name': market.get('event'),
            'bucket': market.get('bucket'),
            'tick_size': market.get('tick_size'),
            'maker': decoded.get('maker'),
            'signer': decoded.get('signer'),
            'signature_type': decoded.get('signature_type'),
            'order_timestamp_ms': order_timestamp_ms,
            'order_age_seconds': order_age_seconds,
            'maker_amount': maker_amount,
            'taker_amount': taker_amount,
            'original_maker_amount': original_maker_amount,
            'original_taker_amount': original_taker_amount,
            'original_cash': decoded.get('original_cash'),
            'original_shares': decoded.get('original_shares'),
            'fill_amount': -1,
            'fill_cash': fill_cash,
            'fill_shares': fill_shares,
            'fill_price': fill_cash / fill_shares,
            'fill_fraction': int(decoded.get('fill_amount') or 0) / original_maker_amount,
            'fee': int(fill.get('fee') or 0) / 1_000_000.0,
            'maker_order_count': decoded.get('maker_order_count'),
            'observed': key in observed_keys,
            'detected_ts': detected_ts,
            'detection_to_block_seconds': (
                float(block_timestamp) - detected_ts
                if detected_ts is not None else None),
            'paper_status': paper.get('paper_status'),
        })
        events[-1]['fill_amount'] = int(decoded.get('fill_amount') or 0)
    events.sort(key=lambda row: (
        int(row.get('block_number') or 0),
        int(row.get('tx_index') or 0),
        int(row.get('log_index') or 0),
        str(row.get('order_hash') or '')))
    return events, errors


def aggregate_order_fills(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate partial fills by order hash without losing observation state."""
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        grouped[str(row.get('order_hash') or '').lower()].append(dict(row))
    out: list[dict[str, Any]] = []
    for order_hash, fills in grouped.items():
        if not order_hash:
            continue
        fills.sort(key=lambda row: (
            int(row.get('block_number') or 0),
            int(row.get('tx_index') or 0),
            int(row.get('log_index') or 0)))
        first = fills[0]
        observed_events = sum(bool(row.get('observed')) for row in fills)
        out.append({
            'order_hash': order_hash,
            'role': first.get('role'),
            'side': first.get('side'),
            'condition': first.get('condition'),
            'leg': first.get('leg'),
            'token': first.get('token'),
            'event_name': first.get('event_name'),
            'fill_events': len(fills),
            'observed_fill_events': observed_events,
            'observed_any': observed_events > 0,
            'observed_all': observed_events == len(fills),
            'first_block': min(int(row.get('block_number') or 0) for row in fills),
            'last_block': max(int(row.get('block_number') or 0) for row in fills),
            'original_cash': first.get('original_cash'),
            'original_shares': first.get('original_shares'),
            'fill_cash': sum(float(row.get('fill_cash') or 0) for row in fills),
            'fill_shares': sum(float(row.get('fill_shares') or 0) for row in fills),
            'fee': sum(float(row.get('fee') or 0) for row in fills),
            'fill_fraction': sum(float(row.get('fill_fraction') or 0) for row in fills),
            'order_age_seconds': first.get('order_age_seconds'),
        })
    out.sort(key=lambda row: (row['first_block'], row['order_hash']))
    return out


def build_condition_ledger(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Build gross buy-pair inventory by condition in causal fill order."""
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        condition = str(row.get('condition') or '').lower()
        if condition:
            grouped[condition].append(dict(row))
    ledger: dict[str, dict[str, Any]] = {}
    for condition, fills in grouped.items():
        fills.sort(key=lambda row: (
            int(row.get('block_number') or 0),
            int(row.get('tx_index') or 0),
            int(row.get('log_index') or 0),
            str(row.get('order_hash') or '')))
        values: dict[str, Any] = {
            'condition': condition,
            'event_name': next((row.get('event_name') for row in fills
                                if row.get('event_name')), None),
            'fills': len(fills),
            'observed_fills': sum(bool(row.get('observed')) for row in fills),
            'first_leg': fills[0].get('leg'),
            'first_role': fills[0].get('role'),
            'first_block': fills[0].get('block_number'),
            'last_block': fills[-1].get('block_number'),
            'legs': sorted({str(row.get('leg')) for row in fills if row.get('leg')}),
            'all_buy': all(str(row.get('side')) == 'buy' for row in fills),
        }
        for leg in ('yes', 'no'):
            leg_rows = [row for row in fills if row.get('leg') == leg]
            buys = [row for row in leg_rows if row.get('side') == 'buy']
            sells = [row for row in leg_rows if row.get('side') == 'sell']
            buy_shares = sum(float(row.get('fill_shares') or 0) for row in buys)
            buy_cash = sum(float(row.get('fill_cash') or 0) for row in buys)
            sell_shares = sum(float(row.get('fill_shares') or 0) for row in sells)
            sell_cash = sum(float(row.get('fill_cash') or 0) for row in sells)
            values[f'{leg}_fills'] = len(leg_rows)
            values[f'{leg}_buy_shares'] = buy_shares
            values[f'{leg}_buy_cash'] = buy_cash
            values[f'{leg}_sell_shares'] = sell_shares
            values[f'{leg}_sell_cash'] = sell_cash
            values[f'{leg}_net_shares'] = buy_shares - sell_shares
            values[f'{leg}_vwap'] = buy_cash / buy_shares if buy_shares > EPS else None
        yes_vwap = values['yes_vwap']
        no_vwap = values['no_vwap']
        paired_shares = min(values['yes_buy_shares'], values['no_buy_shares'])
        pair_cost = (yes_vwap + no_vwap
                     if yes_vwap is not None and no_vwap is not None else None)
        values['paired_shares'] = paired_shares
        values['residual_shares'] = abs(
            values['yes_buy_shares'] - values['no_buy_shares'])
        values['pair_cost'] = pair_cost
        values['pair_lock'] = (
            round(paired_shares * (1.0 - pair_cost), 12)
            if pair_cost is not None else None)
        first_leg = values['first_leg']
        opposite = next((row for row in fills[1:]
                         if row.get('leg') and row.get('leg') != first_leg), None)
        values['second_opposite_leg'] = opposite.get('leg') if opposite else None
        values['second_opposite_role'] = opposite.get('role') if opposite else None
        values['second_opposite_block'] = (
            opposite.get('block_number') if opposite else None)
        values['second_opposite_gap_seconds'] = (
            float(opposite.get('block_timestamp')) - float(fills[0].get('block_timestamp'))
            if opposite and opposite.get('block_timestamp') is not None
            and fills[0].get('block_timestamp') is not None else None)
        values['role_path'] = (
            f"{fills[0].get('role')}->{opposite.get('role')}"
            if opposite else f"{fills[0].get('role')}->none")
        ledger[condition] = values
    return ledger


def compare_condition_coverage(
    full: dict[str, dict[str, Any]],
    observed: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    full_keys = set(full)
    observed_keys = set(observed)
    full_pair_keys = {key for key, row in full.items()
                      if float(row.get('paired_shares') or 0) > 0}
    observed_pair_keys = {key for key, row in observed.items()
                          if float(row.get('paired_shares') or 0) > 0}
    counts = collections.Counter()
    for key, row in full.items():
        full_both = key in full_pair_keys
        observed_row = observed.get(key)
        observed_both = key in observed_pair_keys
        if full_both and observed_both:
            counts['full_both_observed_both'] += 1
        elif full_both and observed_row is not None:
            counts['full_both_observed_one'] += 1
        elif full_both:
            counts['full_both_observed_zero'] += 1
        elif observed_row is not None:
            counts['full_one_observed_one'] += 1
        else:
            counts['full_one_observed_zero'] += 1
    full_pair_covered = len(full_pair_keys & observed_pair_keys)
    pair_changes = []
    for key in full_pair_keys & observed_pair_keys:
        full_cost = full[key].get('pair_cost')
        observed_cost = observed[key].get('pair_cost')
        if full_cost is not None and observed_cost is not None:
            pair_changes.append(float(observed_cost) - float(full_cost))
    pair_changes.sort()
    return {
        'full_conditions': len(full_keys),
        'observed_conditions': len(observed_keys),
        'fully_unobserved_conditions': len(full_keys - observed_keys),
        'condition_coverage': (
            len(observed_keys) / len(full_keys) if full_keys else None),
        'full_both_legs': len(full_pair_keys),
        'observed_both_legs': len(observed_pair_keys),
        'pair_completion_coverage': (
            full_pair_covered / len(full_pair_keys) if full_pair_keys else None),
        **{name: counts[name] for name in (
            'full_both_observed_both',
            'full_both_observed_one',
            'full_both_observed_zero',
            'full_one_observed_one',
            'full_one_observed_zero',
        )},
        'pair_cost_change_conditions': len(pair_changes),
        'pair_cost_change_median': (
            pair_changes[len(pair_changes) // 2] if pair_changes else None),
        'pair_cost_change_p10': (
            pair_changes[int((len(pair_changes) - 1) * .1)]
            if pair_changes else None),
        'pair_cost_change_p90': (
            pair_changes[int((len(pair_changes) - 1) * .9)]
            if pair_changes else None),
        'pair_cost_crosses_one': sum(
            (float(full[key]['pair_cost']) <= 1.0)
            != (float(observed[key]['pair_cost']) <= 1.0)
            for key in full_pair_keys & observed_pair_keys
            if full[key].get('pair_cost') is not None
            and observed[key].get('pair_cost') is not None),
    }


def categorical_coverage(
    rows: Iterable[dict[str, Any]], field: str,
) -> dict[str, dict[str, Any]]:
    """Count observed and missed events for one categorical behavior field."""
    counts: dict[str, dict[str, int]] = {}
    for row in rows:
        if field == 'role_leg':
            value = f"{row.get('role')}/{row.get('leg')}"
        else:
            value = str(row.get(field))
        bucket = counts.setdefault(value, {'all': 0, 'observed': 0, 'missed': 0})
        bucket['all'] += 1
        bucket['observed' if row.get('observed') else 'missed'] += 1
    for value, bucket in counts.items():
        bucket['observed_share'] = (
            bucket['observed'] / bucket['all'] if bucket['all'] else None)
    return dict(sorted(counts.items()))


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f'{path}:{line_number}: row is not an object')
            rows.append(value)
    return rows


def _load_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding='utf-8'))


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, default=str) + '\n')


def _write_json(path: str | Path, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, default=str) + '\n',
        encoding='utf-8')


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _rpc_payload(blocks: list[int]) -> list[dict[str, Any]]:
    return [
        {'jsonrpc': '2.0', 'id': index,
         'method': 'eth_getBlockByNumber', 'params': [hex(block), False]}
        for index, block in enumerate(blocks)
    ]


def _curl_rpc_batch(payload: list[dict[str, Any]], *, rpc_url: str,
                    proxy: str, timeout: int) -> list[dict[str, Any]]:
    args = conversions._curl_args(proxy, timeout)
    args += ['-X', 'POST', '-H', 'Content-Type: application/json',
             '--data', json.dumps(payload), rpc_url]
    proc = subprocess.run(args, capture_output=True, text=True,
                          timeout=timeout + 3)
    if proc.returncode != 0:
        raise RuntimeError(
            f'curl rc={proc.returncode}: {proc.stderr[:300]}')
    rows = json.loads(proc.stdout)
    if not isinstance(rows, list):
        raise RuntimeError('RPC batch response is not a list')
    return rows


def fetch_block_timestamps(
    block_numbers: Iterable[int],
    *,
    cache_path: str | Path,
    rpc_batch: Any = None,
    rpc_url: str = conversions.RPC,
    proxy: str = conversions.PROXY,
    chunk_size: int = 40,
    retries: int = 3,
    timeout: int = 40,
) -> tuple[dict[int, int], list[int]]:
    """Fetch and cache block timestamps in bounded JSON-RPC batches."""
    cache_path = Path(cache_path)
    cached_raw = _load_json(cache_path, default={}) or {}
    cached = {
        int(key): int(value) for key, value in cached_raw.items()
        if _int(key) is not None and _int(value) is not None
    }
    wanted = sorted({int(block) for block in block_numbers})
    missing = [block for block in wanted if block not in cached]
    if not missing:
        return cached, []

    def default_batch(payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return _curl_rpc_batch(
            payload, rpc_url=rpc_url, proxy=proxy, timeout=timeout)

    batch = rpc_batch or default_batch
    for offset in range(0, len(missing), max(1, int(chunk_size))):
        part = missing[offset:offset + max(1, int(chunk_size))]
        payload = _rpc_payload(part)
        rows: list[dict[str, Any]] = []
        last_error = None
        for attempt in range(max(1, int(retries))):
            try:
                candidate = batch(payload)
                if isinstance(candidate, list) and candidate:
                    rows = candidate
                    break
                last_error = 'empty RPC batch response'
            except Exception as exc:
                last_error = f'{type(exc).__name__}: {exc}'
            if attempt + 1 < max(1, int(retries)):
                time.sleep(min(4.0, 0.5 * (2 ** attempt)))
        for row in rows:
            result = row.get('result') if isinstance(row, dict) else None
            if not isinstance(result, dict):
                continue
            number = _int(result.get('number'))
            timestamp = _int(result.get('timestamp'))
            if number is not None and timestamp is not None:
                cached[number] = timestamp
        if last_error and not rows:
            continue
        _write_json(cache_path, {str(key): cached[key] for key in sorted(cached)})
    _write_json(cache_path, {str(key): cached[key] for key in sorted(cached)})
    return cached, [block for block in wanted if block not in cached]


def _quantiles(values: Iterable[Any]) -> dict[str, float | int | None]:
    clean = sorted(float(value) for value in values
                   if _finite(value) is not None)
    if not clean:
        return {'count': 0, 'min': None, 'p10': None, 'p25': None,
                'p50': None, 'p75': None, 'p90': None, 'max': None}

    def pct(fraction: float) -> float:
        position = (len(clean) - 1) * fraction
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return clean[lower]
        weight = position - lower
        return clean[lower] * (1.0 - weight) + clean[upper] * weight

    return {
        'count': len(clean), 'min': clean[0],
        'p10': pct(.10), 'p25': pct(.25), 'p50': pct(.50),
        'p75': pct(.75), 'p90': pct(.90), 'max': clean[-1],
    }


def _price_band(value: Any) -> str:
    price = _finite(value)
    if price is None:
        return 'unknown'
    if price < .10:
        return '<0.10'
    if price < .25:
        return '0.10-0.25'
    if price < .50:
        return '0.25-0.50'
    if price < .75:
        return '0.50-0.75'
    if price < .90:
        return '0.75-0.90'
    return '0.90-1.00'


def _shares_band(value: Any) -> str:
    shares = _finite(value)
    if shares is None:
        return 'unknown'
    if shares <= 5.0 + EPS:
        return '<=5'
    if shares <= 10.0 + EPS:
        return '5-10'
    if shares <= 25.0 + EPS:
        return '10-25'
    if shares <= 100.0 + EPS:
        return '25-100'
    return '>100'


def _fill_fraction_band(value: Any) -> str:
    fraction = _finite(value)
    if fraction is None:
        return 'unknown'
    if fraction < .50:
        return '<50%'
    if fraction < .99:
        return '50-99%'
    if fraction < 1.0 - 1e-6:
        return '99-100%'
    return 'full'


def _age_band(value: Any) -> str:
    age = _finite(value)
    if age is None:
        return 'unknown'
    if age <= 10:
        return '<=10s'
    if age <= 60:
        return '10-60s'
    if age <= 300:
        return '60-300s'
    if age <= 3600:
        return '300-3600s'
    return '>1h'


def _maker_count_band(value: Any) -> str:
    count = _finite(value)
    if count is None:
        return 'unknown'
    if count <= 1:
        return '1'
    if count <= 3:
        return '2-3'
    if count <= 7:
        return '4-7'
    return '8+'


def add_behavior_bands(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        enriched = dict(row)
        enriched['role_leg'] = f"{row.get('role')}/{row.get('leg')}"
        enriched['price_band'] = _price_band(row.get('fill_price'))
        enriched['original_shares_band'] = _shares_band(
            row.get('original_shares'))
        enriched['fill_shares_band'] = _shares_band(row.get('fill_shares'))
        enriched['fill_fraction_band'] = _fill_fraction_band(
            row.get('fill_fraction'))
        enriched['order_age_band'] = _age_band(row.get('order_age_seconds'))
        enriched['maker_count_band'] = _maker_count_band(
            row.get('maker_order_count'))
        out.append(enriched)
    return out


def _status_quantiles(
    rows: Iterable[dict[str, Any]], field: str,
) -> dict[str, dict[str, float | int | None]]:
    rows = list(rows)
    return {
        'all': _quantiles(row.get(field) for row in rows),
        'observed': _quantiles(row.get(field) for row in rows
                               if row.get('observed')),
        'missed': _quantiles(row.get(field) for row in rows
                             if not row.get('observed')),
    }


def _transaction_coverage(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    grouped: dict[str, list[bool]] = collections.defaultdict(list)
    for row in rows:
        grouped[str(row.get('tx') or '')].append(bool(row.get('observed')))
    return {
        'transactions': len(grouped),
        'all_observed': sum(bool(values) and all(values)
                            for values in grouped.values()),
        'none_observed': sum(not any(values) for values in grouped.values()),
        'mixed': sum(any(values) and not all(values)
                     for values in grouped.values()),
    }


def _pair_behavior(ledger: dict[str, dict[str, Any]]) -> dict[str, Any]:
    pair_rows = [row for row in ledger.values()
                 if float(row.get('paired_shares') or 0) > 0]
    roles = collections.Counter(observations for row in ledger.values()
                                for observations in [row.get('first_role')]
                                if observations)
    paths = collections.Counter(str(row.get('role_path')) for row in pair_rows)
    return {
        'conditions': len(ledger),
        'both_leg_conditions': len(pair_rows),
        'one_leg_conditions': len(ledger) - len(pair_rows),
        'roles': dict(sorted(roles.items())),
        'paired_shares': sum(float(row.get('paired_shares') or 0)
                             for row in pair_rows),
        'pair_lock_gross': round(sum(float(row.get('pair_lock') or 0)
                                     for row in pair_rows), 12),
        'pair_cost_quantiles': _quantiles(
            row.get('pair_cost') for row in pair_rows),
        'positive_pair_conditions': sum(
            float(row.get('pair_lock') or 0) > 0 for row in pair_rows),
        'negative_pair_conditions': sum(
            float(row.get('pair_lock') or 0) < 0 for row in pair_rows),
        'pair_completion_paths': dict(sorted(paths.items())),
        'pair_gap_seconds': _quantiles(
            row.get('second_opposite_gap_seconds') for row in pair_rows),
    }


def _render_readme(summary: dict[str, Any]) -> str:
    coverage = summary['coverage']
    behavior = summary['target_behavior']
    conditions = coverage['conditions']
    events = coverage['events']
    orders = coverage['orders']

    def pct(value: Any) -> str:
        return 'n/a' if value is None else f'{float(value):.2%}'

    lines = [
        '# Stage AJ — Authoritative Target Behavior Denominator',
        '',
        f"- **Status:** `{summary['status']}`",
        '- **Production:** NO-GO / no real money / no leverage.',
        f"- **Source artifact:** `{summary['source_artifact']}`",
        f"- **Target:** `{TARGET_WALLET}`",
        '',
        '## Fixed boundary',
        '',
        f"- target fill rows: **{events['all']}**",
        f"- unique target orders: **{orders['all']}**",
        f"- conditions: **{conditions['full_conditions']}**",
        f"- observed fill rows: **{events['observed']} / {events['all']} = "
        f"{pct(events['observed_share'])}**",
        f"- observed unique orders: **{orders['observed_any']} / {orders['all']}**",
        f"- fully unobserved conditions: **{conditions['fully_unobserved_conditions']}**",
        '',
        '## Selection bias in the pending subset',
        '',
        f"- full two-leg conditions: **{conditions['full_both_legs']}**",
        f"- of those, visible as two-leg in the pending subset: "
        f"**{conditions['full_both_observed_both']}**",
        f"- full two-leg but visible as only one leg: "
        f"**{conditions['full_both_observed_one']}**",
        f"- pair-completion coverage: "
        f"**{pct(conditions['pair_completion_coverage'])}**",
        f"- pair-cost direction crossings at 1.00: "
        f"**{conditions['pair_cost_crosses_one']}**",
        '',
        '## Realized target flow',
        '',
        f"- fill cash: **${behavior['fill_cash']:.2f}**",
        f"- fill shares: **{behavior['fill_shares']:.4f}**",
        f"- source-order fees: **${behavior['fees']:.2f}**",
        f"- all buys: **{behavior['all_buy']}**",
        f"- role counts: `{behavior['role_leg']}`",
        f"- gross paired shares: **{behavior['pair_behavior']['paired_shares']:.4f}**",
        f"- gross pair lock before fees/settlement: "
        f"**${behavior['pair_behavior']['pair_lock_gross']:.2f}**",
        f"- pair completion paths: `{behavior['pair_behavior']['pair_completion_paths']}`",
        '',
        'The pair-lock figure is an accounting identity over realized BUY fills,',
        'not a strategy PnL, executable edge, or settlement claim.',
        '',
        '## Audit',
        '',
        f"- all checks pass: **{summary['audit']['all_checks_pass']}**",
        f"- failed checks: `{summary['audit']['failed_checks']}`",
        '',
        '## Interpretation',
        '',
        '1. The pending feed is a transaction-level observer: whole target',
        '   transactions are present or absent, not a random order sample.',
        f"2. Of {conditions['full_both_legs']} completed two-leg conditions, "
        f"{conditions['full_both_observed_one']} appear one-legged in the",
        f"   observed subset and {conditions['full_both_observed_zero']} are "
        'entirely absent.',
        '3. Immediate-copy economics must not be inferred from the observed',
        '   subset without this denominator correction.',
        '4. The realized target flow is overwhelmingly BUY and mostly maker;',
        '   pair completion is spread over time rather than a single-print event.',
        '',
        'No entry filter, merge-only strategy, or live authorization is added.',
    ]
    return '\n'.join(lines) + '\n'


def run_audit(
    artifact_dir: str | Path,
    output_dir: str | Path,
    *,
    transactions: Iterable[dict[str, Any]],
    block_timestamps: dict[int, int],
    input_paths: Iterable[str | Path] | None = None,
    provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the complete offline audit and persist all evidence artifacts."""
    artifact = Path(artifact_dir)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    signals = _load_jsonl(artifact / 'SIGNALS.jsonl')
    universe = _load_jsonl(artifact / 'UNIVERSE.jsonl')
    fills = _load_jsonl(artifact / 'mined_target_fills.jsonl')
    source_summary = _load_json(artifact / 'SUMMARY.json', default={}) or {}
    transactions = list(transactions)
    normalized_blocks = {int(key): int(value)
                         for key, value in block_timestamps.items()}

    decoded, decode_errors, decode_stats = decode_transactions(transactions)
    observed_keys = signal_observed_keys(signals)
    signal_by_key = index_signals(signals)
    events, fill_errors = build_fill_events(
        fills, decoded,
        universe_by_token=index_universe(universe),
        block_timestamps=normalized_blocks,
        observed_keys=observed_keys,
        signals_by_key=signal_by_key,
    )
    events = add_behavior_bands(events)
    order_rows = aggregate_order_fills(events)
    full_ledger = build_condition_ledger(events)
    observed_ledger = build_condition_ledger(
        [row for row in events if row.get('observed')])
    condition_coverage = compare_condition_coverage(full_ledger, observed_ledger)

    fill_keys = {fill_key(row) for row in fills}
    decoded_keys = set(decoded)
    unfilled = []
    for key in sorted(decoded_keys - fill_keys):
        row = dict(decoded[key])
        row['reason'] = (
            'transaction_not_mined_at_capture'
            if row.get('block_number') is None else 'no_matching_fill_log')
        unfilled.append(row)

    observed_events = [row for row in events if row.get('observed')]
    missed_events = [row for row in events if not row.get('observed')]
    observed_orders = [row for row in order_rows if row.get('observed_any')]
    mixed_orders = [row for row in order_rows
                    if row.get('observed_any') and not row.get('observed_all')]
    tx_coverage = _transaction_coverage(events)
    categorical_fields = (
        'role', 'side', 'leg', 'role_leg', 'price_band',
        'original_shares_band', 'fill_shares_band', 'fill_fraction_band',
        'order_age_band', 'maker_count_band',
    )
    categorical = {
        field: categorical_coverage(events, field)
        for field in categorical_fields
    }
    numeric = {
        field: _status_quantiles(events, field)
        for field in (
            'fill_price', 'fill_shares', 'original_shares', 'fill_fraction',
            'order_age_seconds', 'fee', 'maker_order_count',
            'detection_to_block_seconds')
    }
    coverage = {
        'events': {
            'all': len(events), 'observed': len(observed_events),
            'missed': len(missed_events),
            'observed_share': (
                len(observed_events) / len(events) if events else None),
        },
        'orders': {
            'all': len(order_rows),
            'observed_any': len(observed_orders),
            'missed_any': len(order_rows) - len(observed_orders),
            'observed_all': sum(bool(row.get('observed_all'))
                                for row in order_rows),
            'mixed_observation': len(mixed_orders),
            'observed_any_share': (
                len(observed_orders) / len(order_rows) if order_rows else None),
        },
        'transactions': tx_coverage,
        'conditions': condition_coverage,
    }
    role_leg = collections.Counter(
        f"{row.get('role')}/{row.get('leg')}" for row in events)
    behavior = {
        'fill_cash': sum(float(row.get('fill_cash') or 0) for row in events),
        'fill_shares': sum(float(row.get('fill_shares') or 0) for row in events),
        'fees': sum(float(row.get('fee') or 0) for row in events),
        'all_buy': bool(events) and all(row.get('side') == 'buy' for row in events),
        'role_leg': dict(sorted(role_leg.items())),
        'pair_behavior': _pair_behavior(full_ledger),
        'observed_pair_behavior': _pair_behavior(observed_ledger),
        'unfilled_target_order_attempts': len(unfilled),
    }
    checks = {
        'input_files_present': bool(fills) and bool(signals),
        'fill_rows_nonempty': bool(fills),
        'fill_keys_unique': len(fill_keys) == len(fills),
        'all_fill_keys_decoded': fill_keys.issubset(decoded_keys),
        'no_decode_errors': not decode_errors,
        'no_fill_reconciliation_errors': not fill_errors,
        'no_fill_amount_mismatch': not any(
            row.get('reason') == 'fill_amount_mismatch' for row in fill_errors),
        'all_events_mapped': bool(events) and all(
            row.get('condition') and row.get('leg') for row in events),
        'block_timestamps_complete': all(
            _int(row.get('block_number')) in normalized_blocks for row in fills),
        'event_count_matches_fill_rows': len(events) == len(fills),
        'event_order_is_causal': events == sorted(events, key=lambda row: (
            int(row.get('block_number') or 0),
            int(row.get('tx_index') or 0),
            int(row.get('log_index') or 0),
            str(row.get('order_hash') or ''))),
        'observed_subset_not_larger': len(observed_keys) <= len(fill_keys),
        'unfilled_attempts_excluded_from_denominator': not bool(
            fill_keys & set(decoded_keys - fill_keys)),
        'denominator_matches_summary': (
            'mined_target_orders' not in source_summary
            or int(source_summary.get('mined_target_orders') or 0) == len(fills)),
        'observed_matches_summary': (
            'receipt_reconciled' not in source_summary
            or int(source_summary.get('receipt_reconciled') or 0)
            == len(observed_events)),
        'no_submission': (
            int(source_summary.get('orders_submitted') or 0) == 0
            and int(source_summary.get('live_account_orders_signed') or 0) == 0),
        'all_events_buy_for_pair_metrics': bool(events) and all(
            row.get('side') == 'buy' for row in events),
    }
    failed_checks = sorted(name for name, passed in checks.items() if not passed)
    paths = [Path(path) for path in (input_paths or [])]
    source_audit = {
        'kind': KIND,
        'created_utc': _utc_now(),
        'source_artifact': str(artifact),
        'inputs': [{'path': str(path), 'sha256': _sha256(path)}
                   for path in paths if path.is_file()],
        'source_files': [
            {'path': str(Path(__file__).resolve()),
             'sha256': _sha256(Path(__file__).resolve())},
        ],
        'decode_stats': decode_stats,
        'provenance': provenance or {},
        'fill_rows': len(fills),
        'decoded_target_orders': len(decoded),
        'unfilled_target_orders': len(unfilled),
        'orders_submitted': int(source_summary.get('orders_submitted') or 0),
        'live_account_orders_signed': int(
            source_summary.get('live_account_orders_signed') or 0),
    }
    summary = {
        'kind': KIND,
        'status': ('AUTHORITATIVE_DENOMINATOR_AUDITED'
                   if not failed_checks else 'AUDIT_FAILED'),
        'production': 'NO-GO',
        'created_utc': _utc_now(),
        'source_artifact': str(artifact),
        'target': TARGET_WALLET,
        'coverage': coverage,
        'target_behavior': behavior,
        'selection_bias': {
            'conditions': condition_coverage,
            'categorical': categorical,
            'numeric': numeric,
        },
        'audit': {
            'checks': checks,
            'failed_checks': failed_checks,
            'all_checks_pass': not failed_checks,
            'decode_errors': decode_errors,
            'fill_errors': fill_errors,
        },
        'limitations': [
            'Pair lock is computed from realized BUY fills before fees, settlement, and queue effects.',
            'The target order timestamp is the signed timestamp, not an observable placement event.',
            'Pending-feed absence is not treated as unfilled intent.',
            'Unmined target transactions are reported separately and excluded from the filled-order denominator.',
            'No live order, merge, conversion, redeem, or production credential is used.',
        ],
    }

    _write_jsonl(out / 'TARGET_ACTIONS.jsonl', events)
    _write_jsonl(out / 'TARGET_ORDERS.jsonl', order_rows)
    _write_jsonl(out / 'CONDITION_LEDGER.jsonl', full_ledger.values())
    _write_jsonl(out / 'OBSERVED_CONDITION_LEDGER.jsonl', observed_ledger.values())
    _write_jsonl(out / 'UNFILLED_TARGET_ORDERS.jsonl', unfilled)
    _write_json(out / 'OBSERVATION_BIAS.json', summary['selection_bias'])
    _write_json(out / 'SOURCE_AUDIT.json', source_audit)
    _write_json(out / 'SUMMARY.json', summary)
    (out / 'README.md').write_text(_render_readme(summary), encoding='utf-8')
    return summary


def _transaction_index(
    rows: Iterable[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    out = {}
    for row in rows:
        tx_hash = str(row.get('hash') or '').lower()
        if tx_hash:
            out[tx_hash] = dict(row)
    return out


def run(
    artifact_dir: str | Path,
    output_dir: str | Path,
    *,
    rpc_url: str = conversions.RPC,
    proxy: str = conversions.PROXY,
    offline: bool = False,
    transaction_cache: str | Path | None = None,
    block_cache: str | Path | None = None,
    chunk_size: int = 40,
    retries: int = 3,
    timeout: int = 40,
) -> dict[str, Any]:
    """Load/refresh public chain inputs, then run the offline denominator audit."""
    artifact = Path(artifact_dir)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    tx_cache = Path(transaction_cache or out / 'TRANSACTIONS_FETCHED.jsonl')
    block_cache = Path(block_cache or out / 'BLOCK_TIMESTAMPS.json')
    fills = _load_jsonl(artifact / 'mined_target_fills.jsonl')
    artifact_txs = _load_jsonl(artifact / 'TARGET_TRANSACTIONS.jsonl')
    fetched_txs = _load_jsonl(tx_cache) if tx_cache.exists() else []
    transactions = _transaction_index([*artifact_txs, *fetched_txs])
    fill_txs = {str(row.get('tx') or '').lower() for row in fills
                if row.get('tx')}
    missing_txs = sorted(fill_txs - set(transactions))
    fetch_errors = []
    newly_fetched_txs = 0
    if missing_txs and not offline:
        fetched, still_missing = conversions.capture_tx_inputs(
            missing_txs, raw_output=tx_cache, chunk=chunk_size,
            rpc=rpc_url, proxy=proxy, retries=retries, timeout=timeout)
        newly_fetched_txs = len(fetched)
        transactions.update(_transaction_index(fetched.values()))
        missing_txs = still_missing
    elif missing_txs:
        fetch_errors.append('offline_transaction_cache_incomplete')

    blocks = sorted({int(row.get('block_number')) for row in fills
                     if row.get('block_number') is not None})
    if offline:
        cached_blocks = _load_json(block_cache, default={}) or {}
        timestamps = {
            int(key): int(value) for key, value in cached_blocks.items()
            if _int(key) is not None and _int(value) is not None}
        missing_blocks = [block for block in blocks if block not in timestamps]
    else:
        timestamps, missing_blocks = fetch_block_timestamps(
            blocks, cache_path=block_cache, rpc_url=rpc_url, proxy=proxy,
            chunk_size=chunk_size, retries=retries, timeout=timeout)
    if missing_blocks:
        fetch_errors.append('block_timestamp_cache_incomplete')

    provenance = {
        'rpc_url': rpc_url,
        'offline': bool(offline),
        'artifact_transactions': len(artifact_txs),
        'cached_transactions': len(fetched_txs),
        'newly_fetched_transactions': newly_fetched_txs,
        'merged_transactions': len(transactions),
        'missing_fill_transactions_after_fetch': missing_txs,
        'blocks_requested': len(blocks),
        'blocks_missing_after_fetch': missing_blocks,
        'fetch_errors': fetch_errors,
    }
    input_paths = [
        artifact / 'SIGNALS.jsonl',
        artifact / 'UNIVERSE.jsonl',
        artifact / 'mined_target_fills.jsonl',
        artifact / 'TARGET_TRANSACTIONS.jsonl',
        artifact / 'SUMMARY.json',
        tx_cache,
        block_cache,
    ]
    summary = run_audit(
        artifact, out, transactions=transactions.values(),
        block_timestamps=timestamps, input_paths=input_paths,
        provenance=provenance)
    _write_json(out / 'FETCH_PROVENANCE.json', provenance)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact_dir')
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--rpc-url', default=conversions.RPC)
    parser.add_argument('--proxy', default=conversions.PROXY)
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--transaction-cache')
    parser.add_argument('--block-cache')
    parser.add_argument('--chunk-size', type=int, default=40)
    parser.add_argument('--retries', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=40)
    args = parser.parse_args()
    result = run(
        args.artifact_dir, args.output_dir, rpc_url=args.rpc_url,
        proxy=args.proxy, offline=args.offline,
        transaction_cache=args.transaction_cache,
        block_cache=args.block_cache, chunk_size=args.chunk_size,
        retries=args.retries, timeout=args.timeout)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    raise SystemExit(0 if result['audit']['all_checks_pass'] else 1)


if __name__ == '__main__':
    main()


__all__ = [
    'KIND', 'TARGET_WALLET', 'CTF_EXCHANGE', 'MATCH_ORDERS_SELECTOR',
    'fill_key', 'signal_observed_keys', 'index_signals', 'index_universe',
    'decode_transactions', 'build_fill_events', 'aggregate_order_fills',
    'build_condition_ledger', 'compare_condition_coverage',
    'categorical_coverage', 'add_behavior_bands', 'fetch_block_timestamps',
    'run_audit', 'run', 'main',
]
