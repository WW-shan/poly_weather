#!/usr/bin/env python3
"""Compare Stage AE HTTP and Stage AF WebSocket target-order observability."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable

import target_order_lifecycle_audit as life
import target_pending_order_observation as ae

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
KIND = 'pending_channel_comparison_v1'


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'{path}: expected object')
    return value


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()]


def _chain_int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def _row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get('tx') or '').lower(),
        str(row.get('order_hash') or '').lower(),
        str(row.get('role') or row.get('order_role') or 'unknown').lower(),
    )


def _key_text(key: tuple[str, str, str]) -> str:
    return ':'.join(key)


def _quantiles(values: Iterable[Any]) -> dict[str, Any]:
    clean = sorted(float(value) for value in values
                   if value is not None and math.isfinite(float(value)))
    if not clean:
        return {'count': 0, 'p50': None, 'p90': None, 'max': None}
    def q(fraction: float) -> float:
        pos = (len(clean) - 1) * fraction
        lo, hi = math.floor(pos), math.ceil(pos)
        return clean[lo] if lo == hi else (
            clean[lo] * (hi - pos) + clean[hi] * (pos - lo))
    return {'count': len(clean), 'p50': q(.5), 'p90': q(.9), 'max': clean[-1]}


def _index_mined(
    rows: Iterable[dict[str, Any]], start: int, end: int,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        block = _chain_int(row.get('block_number'))
        if block is None or block < start or block > end:
            continue
        key = _row_key(row)
        if key in out and _row_key(out[key]) != key:
            raise ValueError(f'duplicate denominator key: {key}')
        out.setdefault(key, row)
    return out


def _pre_copyable(row: dict[str, Any] | None) -> bool:
    return bool(
        row is not None
        and row.get('pre_book_before_receipt') is True
        and row.get('copyable_pre') is True)


def _coverage(
    denominator: dict[tuple[str, str, str], dict[str, Any]],
    observed: set[tuple[str, str, str]],
) -> dict[str, Any]:
    by_role: dict[str, dict[str, int]] = {}
    for key, row in denominator.items():
        role = key[2]
        bucket = by_role.setdefault(role, {'mined': 0, 'observed': 0, 'missed': 0})
        bucket['mined'] += 1
        bucket['observed'] += key in observed
        bucket['missed'] += key not in observed
    count = len(denominator)
    hit = sum(key in observed for key in denominator)
    return {
        'observed': hit,
        'missed': count - hit,
        'rate': hit / count if count else None,
        'by_role': dict(sorted(by_role.items())),
    }


def common_denominator(
    http_result: dict[str, Any],
    ws_result: dict[str, Any],
    *,
    onchain_mined: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Align both channels to one common mined block range and compare coverage."""
    http_summary = http_result['summary']
    ws_summary = ws_result['summary']
    http_start = _chain_int(http_summary.get('start_block'))
    ws_start = _chain_int(ws_summary.get('start_block'))
    http_end = _chain_int(http_summary.get('end_block'))
    ws_end = _chain_int(ws_summary.get('end_block'))
    if None in {http_start, ws_start, http_end, ws_end}:
        return {'ok': False, 'reason': 'DATA_BLOCKED_MISSING_BLOCK_RANGE'}
    start = max(int(http_start), int(ws_start)) + 1
    end = min(int(http_end), int(ws_end))
    if start > end:
        return {'ok': False, 'reason': 'DATA_BLOCKED_EMPTY_COMMON_RANGE'}

    http_idx = _index_mined(http_result['mined'], start, end)
    ws_idx = _index_mined(ws_result['mined'], start, end)
    if onchain_mined is None:
        expected_idx = dict(http_idx)
        onchain_reverified = False
    else:
        expected_idx = _index_mined(onchain_mined, start, end)
        onchain_reverified = True

    http_keys, ws_keys, expected_keys = set(http_idx), set(ws_idx), set(expected_idx)
    missing_in_http = sorted(expected_keys - http_keys)
    extra_in_http = sorted(http_keys - expected_keys)
    missing_in_ws = sorted(expected_keys - ws_keys)
    extra_in_ws = sorted(ws_keys - expected_keys)
    if missing_in_http or extra_in_http or missing_in_ws or extra_in_ws:
        return {
            'ok': False,
            'reason': 'DATA_BLOCKED_DENOMINATOR_MISMATCH',
            'start_block': start, 'end_block': end,
            'onchain_reverified': onchain_reverified,
            'http_mined_count': len(http_idx), 'ws_mined_count': len(ws_idx),
            'onchain_mined_count': len(expected_idx),
            'missing_in_http': [_key_text(key) for key in missing_in_http],
            'extra_in_http': [_key_text(key) for key in extra_in_http],
            'missing_in_ws': [_key_text(key) for key in missing_in_ws],
            'extra_in_ws': [_key_text(key) for key in extra_in_ws],
        }

    http_events = {_row_key(row): row for row in http_result.get('events') or []}
    ws_events = {_row_key(row): row for row in ws_result.get('events') or []}
    http_observed = set(http_events) & expected_keys
    ws_observed = set(ws_events) & expected_keys
    both = http_observed & ws_observed
    http_only = http_observed - ws_observed
    ws_only = ws_observed - http_observed
    missed = expected_keys - (http_observed | ws_observed)
    role_counts: dict[str, int] = {}
    for key in expected_keys:
        role_counts[key[2]] = role_counts.get(key[2], 0) + 1
    deltas = []
    for key in both:
        http_ts = http_events.get(key, {}).get('first_seen_ts')
        ws_ts = ws_events.get(key, {}).get('first_seen_ts')
        try:
            deltas.append(float(http_ts) - float(ws_ts))
        except (TypeError, ValueError):
            continue
    ws_pre_only_advantage = {
        key for key in both
        if _pre_copyable(ws_events[key]) and not _pre_copyable(http_events[key])}
    http_pre_only = {
        key for key in expected_keys
        if _pre_copyable(http_events.get(key)) and not _pre_copyable(ws_events.get(key))}
    ws_pre_only = {
        key for key in expected_keys
        if _pre_copyable(ws_events.get(key)) and not _pre_copyable(http_events.get(key))}
    return {
        'ok': True,
        'reason': None,
        'start_block': start,
        'end_block': end,
        'onchain_reverified': onchain_reverified,
        'mined_target_orders': len(expected_idx),
        'role_counts': dict(sorted(role_counts.items())),
        'http_mined_count': len(http_idx),
        'ws_mined_count': len(ws_idx),
        'onchain_mined_count': len(expected_idx),
        'http_coverage': _coverage(expected_idx, http_observed),
        'ws_coverage': _coverage(expected_idx, ws_observed),
        'both': sorted(_key_text(key) for key in both),
        'http_only': sorted(_key_text(key) for key in http_only),
        'ws_only': sorted(_key_text(key) for key in ws_only),
        'missed': sorted(_key_text(key) for key in missed),
        'first_seen_http_minus_ws_seconds': _quantiles(deltas)['p50'],
        'first_seen_delta_quantiles_seconds': _quantiles(deltas),
        'http_pre_copyable': sum(
            _pre_copyable(http_events.get(key)) for key in expected_keys),
        'ws_pre_copyable': sum(
            _pre_copyable(ws_events.get(key)) for key in expected_keys),
        'http_pre_only': sorted(_key_text(key) for key in http_pre_only),
        'ws_pre_only': sorted(_key_text(key) for key in ws_pre_only),
        'ws_pre_only_advantage': len(ws_pre_only_advantage),
        'ws_only_pre_copyable': sum(
            _pre_copyable(ws_events.get(key)) for key in ws_only),
        'http_only_pre_copyable': sum(
            _pre_copyable(http_events.get(key)) for key in http_only),
    }


def recompute_onchain_denominator(
    rpc_call: Any, start_block: int, end_block: int, *, chunk_blocks: int = 100,
) -> list[dict[str, Any]]:
    """Independently re-decode target OrderFilled logs for the common range."""
    maker_topic = '0x' + '0' * 24 + TARGET[2:]
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    cursor = int(start_block)
    while cursor <= int(end_block):
        stop = min(int(end_block), cursor + int(chunk_blocks) - 1)
        logs = rpc_call('eth_getLogs', [{
            'address': EXCHANGE,
            'fromBlock': hex(cursor), 'toBlock': hex(stop),
            'topics': [life.ORDER_FILLED_TOPIC, None, maker_topic, None],
        }])
        if not isinstance(logs, list):
            raise ValueError('eth_getLogs result is not a list')
        for fill in life.decode_logs(logs):
            if not fill.get('target_order'):
                continue
            key = (str(fill.get('tx') or '').lower(),
                   str(fill.get('order_hash') or '').lower(),
                   str(fill.get('order_role') or 'unknown').lower())
            out.setdefault(key, fill)
        cursor = stop + 1
    return sorted(out.values(), key=lambda row: (
        _chain_int(row.get('block_number')) or 0,
        _chain_int(row.get('log_index')) or 0,
        str(row.get('tx') or ''), str(row.get('order_hash') or '')))


def _load_result(path: Path) -> dict[str, Any]:
    return {
        'summary': _load_json(path / 'SUMMARY.json'),
        'events': _load_jsonl(path / 'signals.jsonl'),
        'mined': _load_jsonl(path / 'mined_target_fills.jsonl'),
        'audit': _load_json(path / 'AUDIT.json'),
    }


def _verdict(doc: dict[str, Any]) -> str:
    if not doc.get('ok'):
        return str(doc.get('reason') or 'DATA_BLOCKED_COMPARISON')
    if int(doc.get('mined_target_orders') or 0) < 100:
        return 'DATA_BLOCKED_SAMPLE'
    ws_rate = (doc.get('ws_coverage') or {}).get('rate')
    http_rate = (doc.get('http_coverage') or {}).get('rate')
    if ws_rate is None or ws_rate < .5:
        return 'WEBSOCKET_COVERAGE_STILL_INCOMPLETE'
    if http_rate is not None and ws_rate <= http_rate:
        return 'WEBSOCKET_COVERAGE_NOT_MATERIALLY_BETTER'
    return 'WEBSOCKET_COVERAGE_IMPROVED'


def compare_results(
    http_dir: str | Path,
    ws_dir: str | Path,
    *,
    output: str | Path | None = None,
    rpc_call_fn: Any = None,
    rpc_url: str = ae.DEFAULT_RPC,
    proxy: str = ae.DEFAULT_PROXY,
) -> dict[str, Any]:
    http_path, ws_path = Path(http_dir), Path(ws_dir)
    http = _load_result(http_path)
    ws = _load_result(ws_path)
    http_ok = http['audit'].get('ok') is True
    ws_ok = ws['audit'].get('ok') is True
    http_summary, ws_summary = http['summary'], ws['summary']
    http_transport = http_summary.get('transport', 'http_pending_block')
    ws_transport = ws_summary.get('transport')
    transport_ok = (
        http_transport == 'http_pending_block'
        and ws_transport == 'websocket_full_tx')
    http_start = _chain_int(http_summary.get('start_block'))
    ws_start = _chain_int(ws_summary.get('start_block'))
    http_end = _chain_int(http_summary.get('end_block'))
    ws_end = _chain_int(ws_summary.get('end_block'))
    onchain: list[dict[str, Any]] | None = None
    if all(value is not None for value in (http_start, ws_start, http_end, ws_end)):
        start = max(int(http_start), int(ws_start)) + 1
        end = min(int(http_end), int(ws_end))
        if start <= end:
            rpc = rpc_call_fn or (
                lambda method, params, **kwargs: ae.rpc_call(
                    method, params, rpc_url=rpc_url, proxy=proxy, **kwargs))
            onchain = recompute_onchain_denominator(rpc, start, end)
    doc = common_denominator(http, ws, onchain_mined=onchain)
    doc.update({
        'kind': KIND,
        'http_dir': str(http_path),
        'ws_dir': str(ws_path),
        'http_audit_ok': http_ok,
        'ws_audit_ok': ws_ok,
        'http_transport': http_transport,
        'ws_transport': ws_transport,
        'onchain_reverified': onchain is not None,
        'production': 'NO-GO',
        'promotion_authority': False,
        'read_only': True,
    })
    if not http_ok or not ws_ok:
        doc['ok'] = False
        doc['reason'] = 'DATA_BLOCKED_CHANNEL_AUDIT_FAILED'
    elif not transport_ok:
        doc['ok'] = False
        doc['reason'] = 'DATA_BLOCKED_TRANSPORT_MISMATCH'
    doc['verdict'] = _verdict(doc)
    doc['status'] = doc['verdict']
    if onchain is not None:
        onchain_path = (
            Path(output).parent if output else ws_path) / 'onchain_denominator.jsonl'
        with onchain_path.open('w', encoding='utf-8') as handle:
            for row in onchain:
                handle.write(json.dumps(row, sort_keys=True) + '\n')
        doc['onchain_denominator_path'] = str(onchain_path)
        doc['onchain_denominator_sha256'] = hashlib.sha256(
            onchain_path.read_bytes()).hexdigest()
    if output is not None:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, indent=2, sort_keys=True) + '\n',
                          encoding='utf-8')
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('http_dir')
    parser.add_argument('ws_dir')
    parser.add_argument('--output', required=True)
    parser.add_argument('--rpc-url', default=ae.DEFAULT_RPC)
    parser.add_argument('--proxy', default=ae.DEFAULT_PROXY)
    args = parser.parse_args()
    doc = compare_results(
        args.http_dir, args.ws_dir, output=args.output,
        rpc_url=args.rpc_url, proxy=args.proxy)
    print(json.dumps(doc, indent=2, sort_keys=True))
    raise SystemExit(0 if doc.get('ok') else 1)


if __name__ == '__main__':
    main()
