#!/usr/bin/env python3
"""Causal public-L2 replay helpers for the selected target-taker gate."""
from __future__ import annotations

import os
import sys
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paper_copy_execution as pce


def build_requests(signals: Iterable[dict[str, Any]],
                   delays: Iterable[float]) -> list[dict[str, Any]]:
    out = []
    for signal in signals:
        for delay in delays:
            row = dict(signal)
            row['delay_seconds'] = float(delay)
            row['decision_ts'] = float(signal['signal_ts']) + float(delay)
            row['request_id'] = (
                f"{signal.get('order_hash') or float(signal['signal_ts']):}:"
                f"{float(delay):g}")
            out.append(row)
    out.sort(key=lambda row: (row['decision_ts'], str(row.get('order_hash') or '')))
    return out


def causal_snapshot_ok(snapshot: dict[str, Any] | None, decision_ts: float,
                       session_id: str) -> tuple[bool, str | None]:
    if not isinstance(snapshot, dict):
        return False, 'book_not_found'
    if snapshot.get('ready') is not True:
        return False, 'book_not_ready'
    if snapshot.get('synthetic') is True:
        return False, 'synthetic_book'
    if snapshot.get('error_reason') is not None:
        return False, 'book_error'
    if str(snapshot.get('session_id') or '') != str(session_id):
        return False, 'session_mismatch'
    try:
        received = float(snapshot.get('last_applied_received_ts'))
        server_ms = float(snapshot.get('last_applied_server_ts_ms'))
        book_ms = float(snapshot.get('book_timestamp_ms'))
    except (TypeError, ValueError, OverflowError):
        return False, 'timestamp_missing'
    cutoff_ms = float(decision_ts) * 1000.0
    if received > float(decision_ts) + 1e-9:
        return False, 'future_received_clock'
    if server_ms > cutoff_ms + 1e-6:
        return False, 'future_server_clock'
    if book_ms > cutoff_ms + 1e-6:
        return False, 'future_book_clock'
    return True, None


def _snapshot_key(row: dict[str, Any]) -> tuple:
    snapshot = row['snapshot']
    return (
        str(row.get('condition') or ''),
        str(row.get('token') or ''),
        str(snapshot.get('book_hash') or ''),
        snapshot.get('book_timestamp_ms'),
        snapshot.get('last_applied_received_ts'),
    )


def _subtract_allocations(asks: list[dict[str, Any]],
                          allocations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    remaining = {float(level['price']): float(level['size']) for level in asks}
    for allocation in allocations:
        price = float(allocation['price'])
        remaining[price] = max(0.0, remaining.get(price, 0.0) - float(allocation['size']))
    return [
        {'price': str(price), 'size': str(size)}
        for price, size in sorted(remaining.items()) if size > 0
    ]


def simulate_requests(requests: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run FOK requests while sharing depth per exact public book snapshot."""
    ordered = sorted(requests, key=lambda row: (
        float(row.get('decision_ts') or 0.0), str(row.get('request_id') or '')))
    asks_by_snapshot: dict[tuple, list[dict[str, Any]]] = {}
    out = []
    for request in ordered:
        snapshot = request['snapshot']
        key = _snapshot_key(request)
        if key not in asks_by_snapshot:
            asks_by_snapshot[key] = [dict(level) for level in snapshot['asks']]
        working = dict(snapshot)
        working['asks'] = asks_by_snapshot[key]
        result = pce.sweep_fok_buy(
            working,
            target_price=request['target_price'],
            size=request['target_shares'],
            max_slippage=request.get('max_slippage', .01),
        )
        if result.get('filled'):
            asks_by_snapshot[key] = _subtract_allocations(
                asks_by_snapshot[key], result.get('level_allocations') or [])
        row = dict(request)
        row.update(result)
        row['filled_shares'] = float(result.get('size') or 0.0) if result.get('filled') else 0.0
        row['rejection_reason'] = result.get('reason')
        row.pop('snapshot', None)
        out.append(row)
    return out

