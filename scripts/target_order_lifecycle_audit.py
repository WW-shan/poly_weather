#!/usr/bin/env python3
"""Audit on-chain order lifecycle for the target's maker fills.

The CTFExchange ``OrderFilled`` event exposes an order hash and the cumulative
amounts filled by that order.  Grouping those events by order hash gives a
public partial-fill lifecycle: multiple fills, multiple transactions, duration,
and price evolution.  It does not reveal order submission, cancellation, or
queue priority, but it is materially stronger than treating each activity row
as an independent trade.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Iterable

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_first_buy_copy_oos as fb
import target_order_role_audit as role_audit

TARGET_WALLET = fb.TARGET_WALLET
CTF_EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
ORDER_FILLED_TOPIC = role_audit.ORDER_FILLED_TOPIC
DEFAULT_RPC = role_audit.DEFAULT_RPC
DEFAULT_PROXY = role_audit.DEFAULT_PROXY
EPS = 1e-9
PRICE_MATCH_TOL = 0.01
PRICE_MATCH_EPS = 1e-12


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return None


def _address_topic(address: str) -> str:
    return '0x' + '0' * 24 + str(address).lower()[2:]


def _topic_address(topic: str) -> str:
    return '0x' + str(topic).lower()[-40:]


def _asset_id(value: Any) -> str:
    text = str(value or '')
    if text.startswith('0x'):
        return str(int(text, 16))
    return text


def _quantiles(values: Iterable[float]) -> dict[str, float | int | None] | None:
    clean = sorted(float(value) for value in values
                   if value is not None and math.isfinite(float(value)))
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
        'p50': pct(.50),
        'p90': pct(.90),
        'p95': pct(.95),
        'max': clean[-1],
    }


def decode_order_filled(log: dict[str, Any]) -> dict[str, Any] | None:
    """Decode one OrderFilled log and identify the target's role."""
    if not isinstance(log, dict):
        return None
    if str(log.get('address') or '').lower() != CTF_EXCHANGE:
        return None
    topics = [str(item).lower() for item in (log.get('topics') or [])]
    if len(topics) < 4 or topics[0] != ORDER_FILLED_TOPIC:
        return None
    raw = str(log.get('data') or '')
    if not raw.startswith('0x'):
        return None
    body = raw[2:]
    words = [body[index:index + 64] for index in range(0, len(body), 64)]
    if len(words) < 5:
        return None
    try:
        side_code = int(words[0], 16)
        token = str(int(words[1], 16))
        maker_amount = int(words[2], 16)
        taker_amount = int(words[3], 16)
        fee = int(words[4], 16)
    except ValueError:
        return None
    maker = _topic_address(topics[2])
    taker = _topic_address(topics[3])
    target = TARGET_WALLET.lower()
    maker_is_target = maker == target
    taker_is_target = taker == target
    if not maker_is_target and not taker_is_target:
        return None
    if maker_is_target and taker_is_target:
        event_role = 'both'
    elif maker_is_target:
        event_role = 'maker'
    else:
        event_role = 'taker'
    # OrderFilled's maker topic is the owner of the order being filled.  A
    # target-signed takerOrder is still emitted with maker=target and
    # taker=exchange, so event topics alone cannot identify the calldata role.
    # The exchange-as-taker marker identifies a target takerOrder; the target
    # as taker against another maker is not a target order.
    target_order = maker_is_target
    if target_order:
        order_role = 'taker' if taker == CTF_EXCHANGE else 'maker'
        role = 'both' if taker_is_target else order_role
    else:
        order_role = None
        role = 'taker'
    # side_code is the maker order's side.  For a target order (maker or
    # takerOrder) that is also the target's side; for a counterparty maker
    # order the target's side is the opposite.
    maker_side = 'buy' if side_code == 0 else 'sell' if side_code == 1 else None
    target_side = (
        maker_side if target_order
        else 'sell' if maker_side == 'buy'
        else 'buy' if maker_side == 'sell'
        else None)
    implied_price = None
    if maker_amount > 0 and taker_amount > 0:
        implied_price = (
            maker_amount / taker_amount if side_code == 0
            else taker_amount / maker_amount)
    block = _int(log.get('blockNumber'))
    log_index = _int(log.get('logIndex'))
    return {
        'order_hash': topics[1],
        'role': role,
        'event_role': event_role,
        'order_role': order_role,
        'target_order': target_order,
        'side': target_side,
        'side_code': side_code,
        'maker_side': maker_side,
        'token': token,
        'maker': maker,
        'taker': taker,
        'maker_amount': maker_amount,
        'taker_amount': taker_amount,
        'fee': fee,
        'implied_price': implied_price,
        'block_number': block,
        'tx': str(log.get('transactionHash') or '').lower(),
        'log_index': log_index,
        'contract': str(log.get('address') or '').lower(),
    }


def _target_cash_shares(fill: dict[str, Any]) -> tuple[float, float]:
    side = str(fill.get('side') or '').lower()
    target_order = bool(fill.get('target_order'))
    maker_amount = float(fill.get('maker_amount') or 0) / 1_000_000
    taker_amount = float(fill.get('taker_amount') or 0) / 1_000_000
    if target_order:
        if side == 'buy':
            return maker_amount, taker_amount
        if side == 'sell':
            return taker_amount, maker_amount
        return 0.0, 0.0
    # The event describes a counterparty maker order.  The target is its
    # taker, so the target's cash/share legs are the opposite assignment.
    if side == 'buy':
        return taker_amount, maker_amount
    if side == 'sell':
        return maker_amount, taker_amount
    return 0.0, 0.0


def enrich_fills(fills: Iterable[dict[str, Any]],
                 activity_rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join decoded fills to activity and reconcile tx/side VWAP.

    Activity may aggregate several on-chain fills in one transaction.  Comparing
    each fill with the activity price is therefore invalid.  We compare the
    activity price with the target-side VWAP of all fills sharing
    ``(tx, token, side)``.
    """
    by_tx_token_side: dict[tuple[str, str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for row in activity_rows:
        tx = str(row.get('tx') or row.get('transactionHash') or '').lower()
        token = _asset_id(row.get('asset'))
        side = str(row.get('side') or '').lower()
        if tx and token and side in {'buy', 'sell'}:
            by_tx_token_side[(tx, token, side)].append(dict(row))
    for rows in by_tx_token_side.values():
        rows.sort(key=lambda row: (
            int(row.get('signal_ts') or 0), str(row.get('cond') or '')))
    out = []
    for raw in fills:
        row = dict(raw)
        role = str(row.get('role') or '').lower()
        side = str(row.get('side') or '').lower()
        token = _asset_id(row.get('token'))
        tx = str(row.get('tx') or '').lower()
        cash, shares = _target_cash_shares(row)
        row['fill_price'] = cash / shares if shares > EPS else None
        row['fill_cash'] = cash if cash > 0 else None
        row['fill_shares'] = shares if shares > 0 else None
        candidates = by_tx_token_side.get((tx, token, side)) or []
        activity = None
        if candidates:
            fill_price = row.get('fill_price')
            activity = min(
                candidates,
                key=lambda candidate: (
                    abs(float(candidate.get('signal_price') or 0) - float(fill_price or 0)),
                    abs(float(candidate.get('size') or 0) - shares),
                    int(candidate.get('signal_ts') or 0)))
        if activity:
            row.update({
                'event': activity.get('event'),
                'condition': activity.get('cond'),
                'activity_price': _finite(activity.get('signal_price')),
                'activity_ts': _finite(activity.get('signal_ts')),
                'target_size': _finite(activity.get('target_size')),
                'activity_side': side,
            })
        else:
            row.update({
                'event': None,
                'condition': None,
                'activity_price': None,
                'activity_ts': None,
                'target_size': None,
                'activity_side': None,
            })
        activity_price = _finite(row.get('activity_price'))
        fill_price = _finite(row.get('fill_price'))
        row['activity_price_delta'] = (
            fill_price - activity_price
            if fill_price is not None and activity_price is not None else None)
        out.append(row)

    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for row in out:
        groups[(str(row.get('tx') or '').lower(), _asset_id(row.get('token')),
                str(row.get('side') or '').lower())].append(row)
    for (tx, token, side), rows in groups.items():
        cash = sum(float(row.get('fill_cash') or 0) for row in rows)
        shares = sum(float(row.get('fill_shares') or 0) for row in rows)
        vwap = cash / shares if shares > EPS else None
        activity_prices = [
            float(row['activity_price']) for row in rows
            if row.get('activity_price') is not None]
        activity_price = (
            min(activity_prices, key=lambda value: abs(value - vwap))
            if activity_prices and vwap is not None else None)
        group_delta = (vwap - activity_price
                       if vwap is not None and activity_price is not None else None)
        group_match = (
            abs(group_delta) <= PRICE_MATCH_TOL + PRICE_MATCH_EPS
            if group_delta is not None else None)
        for row in rows:
            row['tx_side_vwap'] = vwap
            row['tx_side_vwap_delta'] = group_delta
            per_fill_delta = row.get('activity_price_delta')
            per_fill_match = (
                abs(float(per_fill_delta)) <= PRICE_MATCH_TOL + PRICE_MATCH_EPS
                if per_fill_delta is not None else None)
            row['price_match'] = (
                bool(per_fill_match or group_match)
                if per_fill_match is not None or group_match is not None else None)
    out.sort(key=lambda row: (
        int(row.get('block_number') or 0),
        int(row.get('log_index') or 0),
        str(row.get('order_hash') or '')))
    return out


def _fill_shares(fill: dict[str, Any]) -> float:
    if fill.get('fill_shares') is not None:
        return float(fill.get('fill_shares') or 0)
    return 0.0


def aggregate_orders(fills: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate target-owned fills by order hash.

    A target-signed takerOrder is included. A target-as-taker fill against a
    counterparty maker is excluded because that order hash is not target-owned.
    """
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for fill in fills:
        # Keep target-owned orders, including target-signed takerOrders.  A
        # target-as-taker fill against another maker's order is not a target
        # order and must not enter this lifecycle aggregation.
        if not fill.get('target_order'):
            continue
        order_hash = str(fill.get('order_hash') or '').lower()
        if order_hash:
            grouped[order_hash].append(dict(fill))
    out = []
    for order_hash, rows in grouped.items():
        rows.sort(key=lambda row: (
            float(row.get('activity_ts') or 0.0),
            int(row.get('block_number') or 0),
            int(row.get('log_index') or 0)))
        txs = {str(row.get('tx') or '').lower() for row in rows if row.get('tx')}
        tokens = {str(row.get('token') or '') for row in rows if row.get('token')}
        conditions = {str(row.get('condition') or '') for row in rows
                      if row.get('condition')}
        sides = {str(row.get('side') or '').lower() for row in rows
                 if row.get('side')}
        timestamps = [float(row['activity_ts']) for row in rows
                      if row.get('activity_ts') is not None]
        prices = [float(row['implied_price']) for row in rows
                  if row.get('implied_price') is not None]
        shares = sum(_fill_shares(row) for row in rows)
        cost = sum(float(row.get('fill_cash') or 0) for row in rows)
        vwap = cost / shares if shares > EPS and cost > 0 else None
        roles = {str(row.get('order_role') or '').lower() for row in rows
                 if row.get('order_role')}
        order_role = next(iter(roles)) if len(roles) == 1 else 'both'
        out.append({
            'order_hash': order_hash,
            'role': order_role,
            'side': next(iter(sides)) if len(sides) == 1 else None,
            'token': next(iter(tokens)) if len(tokens) == 1 else None,
            'condition': next(iter(conditions)) if len(conditions) == 1 else None,
            'fill_count': len(rows),
            'tx_count': len(txs),
            'token_count': len(tokens),
            'condition_count': len(conditions),
            'first_ts': min(timestamps) if timestamps else None,
            'last_ts': max(timestamps) if timestamps else None,
            'duration_seconds': (max(timestamps) - min(timestamps)
                                 if timestamps else None),
            'total_shares': shares,
            'total_cost': cost if cost > 0 else None,
            'vwap': vwap,
            'price_change': (max(prices) - min(prices) if prices else None),
            'constant_price': (
                abs(max(prices) - min(prices)) <= EPS if prices else None),
            'fill_prices': prices,
            'txs': sorted(txs),
        })
    out.sort(key=lambda row: (
        float(row.get('first_ts') or 0.0), row['order_hash']))
    return out


def summarize(fills: Iterable[dict[str, Any]],
              orders: Iterable[dict[str, Any]]) -> dict[str, Any]:
    fills = [dict(row) for row in fills]
    orders = [dict(row) for row in orders]
    multi = [row for row in orders if int(row.get('fill_count') or 0) > 1]
    multi_tx = [row for row in orders if int(row.get('tx_count') or 0) > 1]
    fill_dist = collections.Counter(str(min(int(row.get('fill_count') or 0), 10))
                                    for row in orders)
    groups = {}
    for row in fills:
        key = (str(row.get('tx') or '').lower(), _asset_id(row.get('token')),
               str(row.get('side') or '').lower())
        groups[key] = row
    group_rows = list(groups.values())
    mapped_fills = [row for row in fills if row.get('price_match') is not None]
    price_deltas = [
        abs(float(row['activity_price_delta'])) for row in mapped_fills
        if row.get('activity_price_delta') is not None]
    per_fill_matched = sum(
        abs(float(row['activity_price_delta'])) <= PRICE_MATCH_TOL + PRICE_MATCH_EPS
        for row in mapped_fills if row.get('activity_price_delta') is not None)
    per_fill_mismatched = sum(
        abs(float(row['activity_price_delta'])) > PRICE_MATCH_TOL + PRICE_MATCH_EPS
        for row in mapped_fills if row.get('activity_price_delta') is not None)
    resolved_by_vwap = sum(
        abs(float(row['activity_price_delta'])) > PRICE_MATCH_TOL + PRICE_MATCH_EPS
        and row.get('tx_side_vwap_delta') is not None
        and abs(float(row['tx_side_vwap_delta'])) <= PRICE_MATCH_TOL + PRICE_MATCH_EPS
        for row in mapped_fills if row.get('activity_price_delta') is not None)
    group_vwap_matched = sum(
        abs(float(row.get('tx_side_vwap_delta'))) <= PRICE_MATCH_TOL + PRICE_MATCH_EPS
        for row in group_rows if row.get('tx_side_vwap_delta') is not None)
    group_vwap_mismatched = sum(
        abs(float(row.get('tx_side_vwap_delta'))) > PRICE_MATCH_TOL + PRICE_MATCH_EPS
        for row in group_rows if row.get('tx_side_vwap_delta') is not None)
    by_side: dict[str, Any] = {}
    for side in ('buy', 'sell', 'unknown'):
        subset = [row for row in orders
                  if (str(row.get('side') or 'unknown') == side)]
        if not subset:
            continue
        by_side[side] = {
            'orders': len(subset),
            'fills': sum(int(row.get('fill_count') or 0) for row in subset),
            'multi_fill_orders': sum(
                int(row.get('fill_count') or 0) > 1 for row in subset),
            'multi_tx_orders': sum(
                int(row.get('tx_count') or 0) > 1 for row in subset),
            'total_shares': sum(float(row.get('total_shares') or 0) for row in subset),
            'price_change': _quantiles(
                row.get('price_change') for row in subset
                if row.get('price_change') is not None),
        }
    target_order_fills = sum(bool(row.get('target_order')) for row in fills)
    counterparty_taker_fills = sum(
        not bool(row.get('target_order'))
        and str(row.get('role') or '').lower() == 'taker'
        for row in fills)
    maker_fills = sum(
        bool(row.get('target_order'))
        and str(row.get('order_role') or '').lower() == 'maker'
        for row in fills)
    taker_fills = sum(
        bool(row.get('target_order'))
        and str(row.get('order_role') or '').lower() == 'taker'
        for row in fills)
    event_role_counts = dict(collections.Counter(
        str(row.get('event_role') or 'unknown') for row in fills))
    order_role_counts = dict(collections.Counter(
        str(row.get('role') or 'unknown') for row in orders))
    by_order_role: dict[str, Any] = {}
    for role in ('maker', 'taker', 'both', 'unknown'):
        subset = [row for row in orders if str(row.get('role') or 'unknown') == role]
        if not subset:
            continue
        by_order_role[role] = {
            'orders': len(subset),
            'fills': sum(int(row.get('fill_count') or 0) for row in subset),
            'multi_fill_orders': sum(
                int(row.get('fill_count') or 0) > 1 for row in subset),
            'multi_tx_orders': sum(
                int(row.get('tx_count') or 0) > 1 for row in subset),
            'total_shares': sum(float(row.get('total_shares') or 0) for row in subset),
        }
    return {
        'fills': len(fills),
        'orders': len(orders),
        'target_order_fills': target_order_fills,
        'counterparty_taker_fills': counterparty_taker_fills,
        'maker_fills': maker_fills,
        'taker_fills': taker_fills,
        'event_role_counts': event_role_counts,
        'order_role_counts': order_role_counts,
        'role_counts': order_role_counts,
        'by_order_role': by_order_role,
        'side_counts': dict(collections.Counter(
            str(row.get('side') or 'unknown') for row in fills)),
        'multi_fill_orders': len(multi),
        'multi_tx_orders': len(multi_tx),
        'same_price_multi_fill_orders': sum(
            row.get('constant_price') is True for row in multi),
        'fill_count_distribution': dict(sorted(fill_dist.items())),
        'multi_fill_duration_seconds': _quantiles(
            row.get('duration_seconds') for row in multi
            if row.get('duration_seconds') is not None),
        'multi_fill_price_change': _quantiles(
            row.get('price_change') for row in multi
            if row.get('price_change') is not None),
        'by_side': by_side,
        'price_integrity': {
            'fills': len(mapped_fills),
            'groups': len(group_rows),
            'per_fill_matched': per_fill_matched,
            'per_fill_mismatched': per_fill_mismatched,
            'resolved_by_vwap': resolved_by_vwap,
            'unresolved': per_fill_mismatched - resolved_by_vwap,
            'unmapped': sum(row.get('activity_price') is None for row in fills),
            'group_vwap_matched': group_vwap_matched,
            'group_vwap_mismatched': group_vwap_mismatched,
            'max_abs_delta': max(price_deltas) if price_deltas else None,
            'p50_abs_delta': _quantiles(price_deltas),
        },
    }


class RpcError(RuntimeError):
    pass


def _rpc(url: str, method: str, params: list[Any], *,
         proxy: str = DEFAULT_PROXY, timeout: float = 60.0,
         retries: int = 3) -> Any:
    proxy_url = role_audit.requests_proxy(proxy)
    proxies = ({'http': proxy_url, 'https': proxy_url}
               if proxy_url else None)
    last = None
    for attempt in range(max(1, int(retries))):
        try:
            response = requests.post(
                url,
                json={'jsonrpc': '2.0', 'id': 1, 'method': method,
                      'params': params},
                proxies=proxies,
                timeout=float(timeout))
            response.raise_for_status()
            payload = response.json()
            if payload.get('error'):
                raise RpcError(str(payload['error']))
            return payload.get('result')
        except Exception as exc:
            last = exc
            if attempt + 1 < int(retries):
                time.sleep(1.0 + attempt)
    raise RpcError(f'{method} failed: {last}')


def _log_filter(*, maker: bool) -> list[Any]:
    target_topic = _address_topic(TARGET_WALLET)
    if maker:
        return [ORDER_FILLED_TOPIC, None, target_topic, None]
    return [ORDER_FILLED_TOPIC, None, None, target_topic]


def _fetch_logs_range(*, rpc_url: str, proxy: str,
                      from_block: int, to_block: int,
                      maker: bool, chunk_size: int) -> list[dict[str, Any]]:
    if to_block < from_block:
        return []
    chunk_size = max(1, int(chunk_size))
    out: list[dict[str, Any]] = []
    start = int(from_block)
    while start <= int(to_block):
        end = min(int(to_block), start + chunk_size - 1)
        try:
            logs = _rpc(
                rpc_url, 'eth_getLogs',
                [{
                    'address': CTF_EXCHANGE,
                    'fromBlock': hex(start),
                    'toBlock': hex(end),
                    'topics': _log_filter(maker=maker),
                }],
                proxy=proxy)
        except RpcError:
            if start == end:
                raise
            mid = (start + end) // 2
            out.extend(_fetch_logs_range(
                rpc_url=rpc_url, proxy=proxy,
                from_block=start, to_block=mid,
                maker=maker, chunk_size=max(1, (mid - start + 1) // 2)))
            out.extend(_fetch_logs_range(
                rpc_url=rpc_url, proxy=proxy,
                from_block=mid + 1, to_block=end,
                maker=maker, chunk_size=max(1, (end - mid) // 2)))
        else:
            if not isinstance(logs, list):
                raise RpcError('eth_getLogs result was not a list')
            out.extend(logs)
        start = end + 1
    return out


def decode_logs(logs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decode and dedupe logs returned by maker and taker topic filters."""
    out = []
    seen = set()
    for log in logs:
        decoded = decode_order_filled(log)
        if not decoded:
            continue
        key = (
            str(decoded.get('tx') or '').lower(),
            decoded.get('log_index'),
            str(decoded.get('order_hash') or '').lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(decoded)
    out.sort(key=lambda row: (
        int(row.get('block_number') or 0),
        int(row.get('log_index') or 0),
        str(row.get('order_hash') or '')))
    return out


def fetch_target_logs(*, rpc_url: str, proxy: str,
                      from_block: int, to_block: int,
                      chunk_size: int = 5000) -> list[dict[str, Any]]:
    maker_logs = _fetch_logs_range(
        rpc_url=rpc_url, proxy=proxy,
        from_block=from_block, to_block=to_block,
        maker=True, chunk_size=chunk_size)
    taker_logs = _fetch_logs_range(
        rpc_url=rpc_url, proxy=proxy,
        from_block=from_block, to_block=to_block,
        maker=False, chunk_size=chunk_size)
    return decode_logs([*maker_logs, *taker_logs])


def _receipt_block(receipt: Any) -> int:
    if not isinstance(receipt, dict):
        raise RpcError('transaction receipt missing')
    block = _int(receipt.get('blockNumber'))
    if block is None:
        raise RpcError('transaction receipt has no block number')
    return block


def _render_markdown(result: dict[str, Any]) -> str:
    summary = result['summary']
    sample = result['sample']
    lines = [
        '# Target Order Lifecycle Audit — Public On-Chain Fills',
        '',
        f"- target: `{TARGET_WALLET}`",
        f"- sample: {sample['start_date']}..{sample['end_date']}",
        f"- block range: {result['block_range']['from']}..{result['block_range']['to']}",
        f"- activity rows: {sample['activity_rows']}",
        f"- sample-mapped fills: {summary['fills']}",
        f"- discarded unmapped logs: {summary['raw_unmapped_fills']}",
        f"- target-owned orders: {summary['orders']}",
        f"- target maker / taker orders: {summary['order_role_counts'].get('maker', 0)} / {summary['order_role_counts'].get('taker', 0)}",
        '- production: **NO-GO**',
        '',
        '## Lifecycle',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| fills | {summary['fills']} |",
        f"| target-order fills | {summary['target_order_fills']} |",
        f"| maker-order fills | {summary['maker_fills']} |",
        f"| taker-order fills | {summary['taker_fills']} |",
        f"| counterparty taker fills (not target order hashes) | {summary['counterparty_taker_fills']} |",
        f"| target-owned orders | {summary['orders']} |",
        f"| multi-fill orders | {summary['multi_fill_orders']} |",
        f"| multi-transaction orders | {summary['multi_tx_orders']} |",
        f"| same-price multi-fill orders | {summary['same_price_multi_fill_orders']} |",
        f"| unmapped fills | {summary['unmapped_fills']} |",
        '',
        '## Price integrity',
        '',
        '| mapped fills | per-fill matched | per-fill mismatch | VWAP-resolved | unresolved | tx/side VWAP groups matched | max abs delta |',
        '|---:|---:|---:|---:|---:|---:|---:|',
        f"| {summary['price_integrity']['fills']} | "
        f"{summary['price_integrity']['per_fill_matched']} | "
        f"{summary['price_integrity']['per_fill_mismatched']} | "
        f"{summary['price_integrity']['resolved_by_vwap']} | "
        f"{summary['price_integrity']['unresolved']} | "
        f"{summary['price_integrity']['group_vwap_matched']} | "
        f"{summary['price_integrity']['max_abs_delta']} |",
        '',
        '## Timing and price evolution of multi-fill orders',
        '',
        f"- duration seconds: {summary['multi_fill_duration_seconds']}",
        f"- absolute price change: {summary['multi_fill_price_change']}",
        '',
        '## Interpretation limits',
        '',
        '- The public event stream reveals partial fills by order hash, but not order submission, cancellation, or queue position.',
        '- A target-signed takerOrder is included in target order aggregation; a target taking against another maker is not a target order hash.',
        '- Event maker/taker topics alone overstate maker orders: exchange-as-taker identifies a target takerOrder.',
        '- Price integrity compares the on-chain amount ratio with the target activity fill price.',
        '- This audit is descriptive and does not estimate PnL or change production from NO-GO.',
    ]
    return '\n'.join(lines) + '\n'



def collect_target_activity(paths: Iterable[str | Path], *, start_date: str,
                            end_date: str) -> list[dict[str, Any]]:
    """Collect target BUY and SELL activity rows for lifecycle mapping."""
    out = []
    seen = set()
    signal_start, signal_end = fb._signal_window(start_date, end_date)
    for path in paths:
        with Path(path).open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('proxyWallet') or '').lower() != TARGET_WALLET.lower():
                    continue
                if str(row.get('type') or '').upper() != 'TRADE':
                    continue
                side = str(row.get('side') or '').lower()
                if side not in {'buy', 'sell'}:
                    continue
                event = str(row.get('eventSlug') or row.get('event') or '')
                cond = str(row.get('conditionId') or '').lower()
                asset = _asset_id(row.get('asset'))
                ts = _finite(row.get('timestamp'))
                price = _finite(row.get('price'))
                size = _finite(row.get('size'))
                if not cond or not asset or ts is None or price is None or size is None:
                    continue
                if not (signal_start <= float(ts) < signal_end):
                    continue
                tx = str(row.get('transactionHash') or '').lower()
                key = (tx, cond, int(ts), side, price, size, asset)
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    'event': event,
                    'cond': cond,
                    'asset': asset,
                    'side': side,
                    'signal_price': price,
                    'signal_ts': int(ts),
                    'target_size': size,
                    'tx': tx,
                })
    out.sort(key=lambda row: (
        row['signal_ts'], row['event'], row['cond'], row['tx'], row['side']))
    return out

def run_audit(*, activity_patterns: list[str], start_date: str,
              end_date: str, rpc_url: str = DEFAULT_RPC,
              proxy: str = DEFAULT_PROXY, chunk_size: int = 5000,
              output_dir: str | Path) -> dict[str, Any]:
    paths = role_audit._activity_paths(activity_patterns)
    if not paths:
        raise ValueError('no activity files matched')
    activity = collect_target_activity(
        paths, start_date=start_date, end_date=end_date)
    signal_start, signal_end = fb._signal_window(start_date, end_date)
    activity = [
        row for row in activity
        if signal_start <= float(row['signal_ts']) < signal_end
    ]
    activity.sort(key=lambda row: (
        int(row['signal_ts']), row['event'], row['cond'], row['tx']))
    if not activity:
        raise ValueError('no target BUY activity in signal window')
    first = activity[0]
    last = activity[-1]
    first_receipt = _rpc(
        rpc_url, 'eth_getTransactionReceipt', [first['tx']], proxy=proxy)
    last_receipt = _rpc(
        rpc_url, 'eth_getTransactionReceipt', [last['tx']], proxy=proxy)
    first_block = _receipt_block(first_receipt)
    last_block = _receipt_block(last_receipt)
    from_block = max(0, min(first_block, last_block) - 100)
    to_block = max(first_block, last_block) + 100
    logs = fetch_target_logs(
        rpc_url=rpc_url, proxy=proxy,
        from_block=from_block, to_block=to_block,
        chunk_size=chunk_size)
    all_fills = enrich_fills(logs, activity)
    fills = [row for row in all_fills if row.get('activity_price') is not None]
    orders = aggregate_orders(fills)
    summary = summarize(fills, orders)
    summary['unmapped_fills'] = 0
    summary['raw_unmapped_fills'] = len(all_fills) - len(fills)
    summary['activity_rows'] = len(activity)
    result = {
        'kind': 'target_order_lifecycle_audit_v1',
        'status': 'PUBLIC_ONCHAIN_LIFECYCLE_AUDIT',
        'production': 'NO-GO',
        'target': TARGET_WALLET,
        'contract': CTF_EXCHANGE,
        'orderfilled_topic': ORDER_FILLED_TOPIC,
        'rpc_url': rpc_url,
        'block_range': {'from': from_block, 'to': to_block},
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'activity_paths': [
                {'path': path.as_posix(), 'sha256': role_audit._sha256(path)}
                for path in paths
            ],
            'activity_rows': len(activity),
            'first_tx': first['tx'],
            'last_tx': last['tx'],
        },
        'summary': summary,
        'limitations': [
            'Order submission, cancellation, and queue priority are not public.',
            'Target-taker order hashes belong to counterparties and are excluded from target order aggregation.',
            'The block range is anchored to the first and last target BUY transactions with a 100-block margin.',
            'This audit does not estimate PnL and keeps production at NO-GO.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'fills.jsonl').open('w', encoding='utf-8') as handle:
        for row in fills:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    with (out / 'orders.jsonl').open('w', encoding='utf-8') as handle:
        for row in orders:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', required=True)
    ap.add_argument('--start-date', required=True)
    ap.add_argument('--end-date', required=True)
    ap.add_argument('--rpc-url', default=DEFAULT_RPC)
    ap.add_argument('--proxy', default=DEFAULT_PROXY)
    ap.add_argument('--chunk-size', type=int, default=5000)
    ap.add_argument('--output-dir', required=True)
    args = ap.parse_args()
    result = run_audit(
        activity_patterns=args.activity,
        start_date=args.start_date,
        end_date=args.end_date,
        rpc_url=args.rpc_url,
        proxy=args.proxy,
        chunk_size=args.chunk_size,
        output_dir=args.output_dir)
    summary = result['summary']
    print(json.dumps({
        'fills': summary['fills'],
        'target_order_fills': summary['target_order_fills'],
        'maker_fills': summary['maker_fills'],
        'taker_fills': summary['taker_fills'],
        'counterparty_taker_fills': summary['counterparty_taker_fills'],
        'orders': summary['orders'],
        'order_role_counts': summary['order_role_counts'],
        'multi_fill_orders': summary['multi_fill_orders'],
        'multi_tx_orders': summary['multi_tx_orders'],
        'unmapped_fills': summary['unmapped_fills'],
        'price_integrity': summary['price_integrity'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
