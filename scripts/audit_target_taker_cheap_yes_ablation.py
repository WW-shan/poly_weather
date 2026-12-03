#!/usr/bin/env python3
"""Independent audit of the unfiltered target-taker cheap-YES ablation."""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_model as fm
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as tco

TARGET = tco.TARGET
KIND = 'audit_target_taker_cheap_yes_ablation_v1'
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _close(left: Any, right: Any) -> bool:
    a, b = _finite(left), _finite(right)
    if a is None or b is None:
        return left == right
    return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7)


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _paths(patterns: Iterable[str | Path]) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for pattern in patterns:
        text = str(pattern)
        matches = sorted(glob.glob(text))
        if not matches and Path(text).is_file():
            matches = [text]
        for match in matches:
            path = Path(match)
            key = str(path.resolve())
            if path.is_file() and key not in seen:
                seen.add(key)
                out.append(path)
    return out


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _load_condition_events(activity_paths: Iterable[str | Path]) -> dict[str, str]:
    out: dict[str, str] = {}
    target = TARGET.lower()
    for path in _paths(activity_paths):
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('proxyWallet') or '').lower() != target:
                    continue
                cond = str(row.get('conditionId') or '').lower()
                event = str(row.get('eventSlug') or row.get('event') or '')
                if cond and event:
                    out.setdefault(cond, event)
    return out


def _signal_date(ts: float | None) -> str | None:
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).date().isoformat()


def _independent_requests(
    orders: Iterable[dict[str, Any]],
    *,
    condition_events: dict[str, str],
    asset_map: dict[str, tuple[str, str]],
    start_date: str,
    end_date: str,
    max_price: float = .30,
) -> list[dict[str, Any]]:
    """Rebuild the unfiltered taker YES branch without using freshness."""
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for raw in orders:
        if str(raw.get('role') or '').lower() != 'taker':
            continue
        if str(raw.get('side') or 'buy').lower() != 'buy':
            continue
        cond = str(raw.get('condition') or '').lower()
        if not cond or cond not in condition_events:
            continue
        token = str(raw.get('token') or '')
        mapped = asset_map.get(token)
        if (mapped is None or str(mapped[0]).lower() != cond
                or str(mapped[1]).lower() != 'yes'):
            continue
        price = _finite(raw.get('vwap'))
        size = _finite(raw.get('total_shares'))
        signal_ts = _finite(raw.get('first_ts'))
        if (price is None or size is None or signal_ts is None
                or size <= EPS or not (0 < price < float(max_price))):
            continue
        day = _signal_date(signal_ts)
        if day is None or not (start_date <= day <= end_date):
            continue
        order_hash = str(raw.get('order_hash') or '').lower()
        txs = raw.get('txs') if isinstance(raw.get('txs'), list) else []
        tx = str(txs[0] if txs else '') or order_hash
        key = (cond, 'yes', tx)
        item = grouped.get(key)
        if item is None:
            item = {
                'event': condition_events[cond],
                'cond': cond,
                'side': 'yes',
                'tx': str(txs[0] if txs else ''),
                'source_order_hash': order_hash,
                'source_order_hashes': [],
                'source_role': 'taker',
                '_leg': 'yes',
                '_signal_date': day,
                'signal_ts': signal_ts,
                'target_size': 0.0,
                'signal_price': 0.0,
                '_vwap': 0.0,
                '_price_size': 0.0,
            }
            grouped[key] = item
        item['target_size'] += size
        item['_price_size'] += price * size
        item['signal_ts'] = min(item['signal_ts'], signal_ts)
        item['_signal_date'] = min(item['_signal_date'], day)
        item['source_order_hashes'].append(order_hash)
    out: list[dict[str, Any]] = []
    for item in grouped.values():
        total = float(item['target_size'])
        if total <= EPS:
            continue
        item['signal_price'] = item['_price_size'] / total
        item['_vwap'] = item['signal_price']
        item['source_order_hashes'].sort()
        item['source_order_hash'] = item['source_order_hashes'][0]
        out.append(item)
    out.sort(key=lambda row: (
        row['signal_ts'], row['event'], row['cond'], row['tx']))
    return out


def _request_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get('cond') or '').lower(),
        str(row.get('side') or '').lower(),
        str(row.get('tx') or '') or str(row.get('source_order_hash') or ''),
    )


def _same_request(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return (
        _request_key(left) == _request_key(right)
        and str(left.get('event') or '') == str(right.get('event') or '')
        and _close(left.get('target_size'), right.get('target_size'))
        and _close(left.get('signal_price'), right.get('signal_price'))
        and _close(left.get('signal_ts'), right.get('signal_ts'))
        and sorted(map(str, left.get('source_order_hashes') or []))
        == sorted(map(str, right.get('source_order_hashes') or [])))


def _event_economics(
    event: dict[str, Any], outcomes: dict[str, bool],
) -> dict[str, Any]:
    shares: dict[str, list[float]] = collections.defaultdict(lambda: [0.0, 0.0])
    cost = 0.0
    shares_total = 0.0
    for fill in event.get('fills_detail') or []:
        cond = str(fill.get('cond') or '').lower()
        side = str(fill.get('side') or '').lower()
        size = _finite(fill.get('size'))
        price = _finite(fill.get('price'))
        if (not cond or side not in {'yes', 'no'} or size is None
                or size <= EPS or price is None or price <= 0):
            continue
        shares[cond][0 if side == 'yes' else 1] += size
        shares_total += size
        cost += size * price
    payout = 0.0
    resolved = 0
    for cond, (yes, no) in shares.items():
        if cond not in outcomes:
            continue
        resolved += 1
        payout += yes if bool(outcomes[cond]) else no
    return {
        'buy_shares': shares_total,
        'buy_cost': cost,
        'net_worst': payout - cost,
        'settlement_conditions': len(shares),
        'resolved_conditions': resolved,
        'coverage': resolved / len(shares) if shares else None,
    }


def _expected_verdict(summary: dict[str, Any]) -> str:
    coverage = _finite(summary.get('coverage'))
    request_coverage = _finite(summary.get('request_coverage'))
    fills = int(summary.get('fills') or 0)
    net = _finite(summary.get('net_worst'))
    if coverage is None or coverage < .95:
        return 'DATA_BLOCKED'
    if request_coverage is None or request_coverage < .50:
        return 'DATA_BLOCKED'
    if fills < 100:
        return 'DATA_BLOCKED'
    if net is None or net <= 0:
        return 'REJECTED'
    ci = summary.get('bootstrap_95_net')
    if (isinstance(ci, list) and len(ci) == 2
            and ci[0] is not None and float(ci[0]) > 0):
        return 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    return 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'


def _evaluate(
    attached: list[dict[str, Any]],
    *,
    outcomes: dict[str, bool],
    fee: float,
    extra_ticks: float,
    max_slippage: float | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in attached:
        by_event[str(row.get('event') or '')].append(row)
    events = [
        tfc.simulate_event(
            event, by_event[event], [], outcomes,
            copy_fraction=1.0, extra_ticks=extra_ticks,
            fee_per_share=float(fee), min_conversion_amount=.01,
            max_slippage=max_slippage, require_precomputed_fill=False,
            merge_threshold=float('inf'), max_inventory_loops=0)
        for event in sorted(by_event)
    ]
    summary = tfc.aggregate(events)
    matched = sum(row.get('book') is not None for row in attached)
    summary['requests'] = len(attached)
    summary['matched_requests'] = matched
    summary['request_coverage'] = matched / len(attached) if attached else None
    summary['select_only'] = True
    summary['verdict'] = _expected_verdict(summary)
    return summary, events


def audit_scenario(
    result_dir: str | Path,
    *,
    output: str | Path | None = None,
) -> dict[str, Any]:
    result_dir = Path(result_dir)
    result_path = result_dir / 'result.json'
    signals_path = result_dir / 'selected_signals_unfiltered.jsonl'
    result = json.loads(result_path.read_text(encoding='utf-8'))
    sample = result['sample']
    protocol = result['protocol']
    expected_result = result['unfiltered']
    selected = _load_jsonl(signals_path)

    condition_events = _load_condition_events(sample['activity_paths'])
    asset_map = fm.asset_map(
        [*sample['universe_paths'], sample['universe_hist']], strict=True)
    orders = _load_jsonl(sample['orders_path'])
    expected = _independent_requests(
        orders, condition_events=condition_events, asset_map=asset_map,
        start_date=sample['start_date'], end_date=sample['end_date'],
        max_price=float(protocol['primary_price']))
    expected_by_key = {_request_key(row): row for row in expected}
    selected_by_key = {_request_key(row): row for row in selected}
    orders_by_hash = {
        str(row.get('order_hash') or '').lower(): row for row in orders}
    source_hashes = {
        str(order_hash).lower()
        for row in selected for order_hash in (row.get('source_order_hashes') or [])}

    checks: dict[str, bool] = {}
    checks['result_kind'] = result.get('kind') == 'target_taker_order_copy_oos_v4_signal_date'
    checks['read_only'] = result.get('production') == 'NO-GO'
    checks['orders_hash_matches'] = (
        _sha256(sample['orders_path']) == sample.get('orders_sha256'))
    checks['fills_hash_matches'] = (
        _sha256(sample['fills_path']) == sample.get('fills_sha256'))
    checks['outcomes_hash_matches'] = (
        _sha256(sample['settled_path']) == sample.get('settled_sha256'))
    checks['selected_signals_present'] = signals_path.is_file() and bool(selected)
    checks['selected_count_matches_result'] = (
        len(selected) == int(expected_result['summary'].get('requests') or 0))
    checks['source_request_keys_unique'] = (
        len(expected_by_key) == len(expected)
        and len(selected_by_key) == len(selected))
    checks['source_requests_match'] = (
        set(expected_by_key) == set(selected_by_key)
        and all(_same_request(expected_by_key[key], selected_by_key[key])
                for key in expected_by_key))
    checks['all_source_orders_single_fill'] = bool(source_hashes) and all(
        order_hash in orders_by_hash
        and int(orders_by_hash[order_hash].get('fill_count') or 0) == 1
        for order_hash in source_hashes)
    checks['all_selected_are_target_taker_yes_cheap'] = all(
        str(row.get('source_role') or '').lower() == 'taker'
        and str(row.get('side') or '').lower() == 'yes'
        and str(row.get('_leg') or '').lower() == 'yes'
        and (price := _finite(row.get('signal_price'))) is not None
        and 0 < price < float(protocol['primary_price'])
        for row in selected)
    checks['unfiltered_not_tied_to_freshness'] = checks['source_requests_match']
    checks['signal_dates_in_window'] = all(
        sample['start_date'] <= str(row.get('_signal_date') or '') <= sample['end_date']
        for row in selected)
    checks['delay_applied_to_every_request'] = all(
        _close(row.get('exec_ts'),
               float(row.get('signal_ts') or 0) + float(protocol['delay_seconds']))
        for row in selected)

    max_wait = float(protocol['max_book_wait_seconds'])
    max_age = float(protocol['max_book_age_seconds'])
    attached = tfc.load_book_at_requests(
        selected, sample['books_path'], sample['empty_books_path'],
        max_age=max_age, selection='first_after', max_wait=max_wait)
    checks['causal_book_rows_preserved'] = (
        len(attached) == len(selected)
        and all(
            (a.get('book') is None) == (b.get('book') is None)
            and _close(a.get('book_ts'), b.get('book_ts'))
            for a, b in zip(attached, selected)))

    outcomes = tfc.load_outcomes(sample['settled_path'])
    fee_results: dict[str, dict[str, Any]] = {}
    fee_events: dict[str, list[dict[str, Any]]] = {}
    for fee in protocol['fees']:
        summary, events = _evaluate(
            attached, outcomes=outcomes, fee=float(fee),
            extra_ticks=float(protocol['extra_ticks']),
            max_slippage=protocol.get('max_slippage'))
        key = f'{float(fee):.4f}'
        fee_results[key] = summary
        fee_events[key] = events
        stored = expected_result['summary_by_fee'].get(key, {})
        for field in (
                'requests', 'matched_requests', 'request_coverage', 'fills',
                'fill_events', 'buy_shares', 'buy_cost', 'net_worst',
                'net_best', 'coverage', 'settlement_conditions',
                'unresolved_cost', 'merge_shares', 'conversion_count',
                'unit_edge', 'top1_event_share', 'top5_event_share',
                'verdict'):
            checks[f'fee_{key}_{field}'] = _close(
                summary.get(field), stored.get(field))
        left_ci, right_ci = summary.get('bootstrap_95_net'), stored.get('bootstrap_95_net')
        checks[f'fee_{key}_bootstrap_95_net'] = (
            isinstance(left_ci, list) and isinstance(right_ci, list)
            and len(left_ci) == len(right_ci)
            and all(_close(a, b) for a, b in zip(left_ci, right_ci)))

    by_date: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in attached:
        date = str(row.get('_signal_date') or '')
        if date:
            by_date[date].append(row)
    split = [
        (str(row['label']), str(row['start']), str(row['end']))
        for row in (protocol.get('temporal_split') or [])
    ] or list(tco.temporal_split(sample['start_date'], sample['end_date']))
    for label, lo, hi in split:
        rows = [
            row for date, items in by_date.items()
            if lo <= date <= hi for row in items
        ]
        summary, _ = _evaluate(
            rows, outcomes=outcomes, fee=0.0,
            extra_ticks=float(protocol['extra_ticks']),
            max_slippage=protocol.get('max_slippage'))
        stored = expected_result['temporal_halves'].get(label, {})
        for field in (
                'requests', 'fills', 'buy_shares', 'net_worst', 'coverage',
                'request_coverage', 'unit_edge', 'verdict'):
            checks[f'halves_{label}_{field}'] = _close(
                summary.get(field), stored.get(field))

    events = fee_events['0.0000']
    checks['effective_outcomes_sha256_matches'] = (
        tco.effective_outcomes_sha256(outcomes, events)
        == expected_result.get('effective_outcomes_sha256'))
    checks['no_merge_or_conversion'] = (
        all(_close(event.get('merge_shares'), 0.0) for event in events)
        and all(int(event.get('conversion_count') or 0) == 0 for event in events))

    fill_price_ok = True
    fill_time_ok = True
    fill_size_ok = True
    slippage_ok = True
    depth_used: dict[tuple[str, str, float], float] = collections.defaultdict(float)
    depth_available: dict[tuple[str, str, float], float] = {}
    for row in attached:
        book = row.get('book')
        if not isinstance(book, dict):
            continue
        exec_ts = _finite(row.get('exec_ts'))
        book_ts = _finite(row.get('book_ts'))
        if (exec_ts is None or book_ts is None or book_ts < exec_ts - EPS
                or book_ts > exec_ts + max_wait + EPS):
            fill_time_ok = False
        side = str(row.get('side') or '').lower()
        depth = _finite(book.get(f'{side}_ask_sz'))
        if depth is None or depth <= 0:
            fill_price_ok = False
            continue
        key = (str(row.get('cond') or '').lower(), side, book_ts)
        depth_available[key] = depth

    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in attached:
        by_event[str(row.get('event') or '')].append(row)
    for event in events:
        event_rows = by_event.get(str(event.get('event') or ''), [])
        for fill in event.get('fills_detail') or []:
            try:
                request = event_rows[int(fill.get('request_index'))]
            except (IndexError, KeyError, TypeError, ValueError):
                fill_price_ok = fill_time_ok = fill_size_ok = False
                continue
            book = request.get('book')
            if not isinstance(book, dict):
                fill_price_ok = False
                continue
            side = str(request.get('side') or '').lower()
            ask = _finite(book.get(f'{side}_ask'))
            tick = _finite(book.get('tick'))
            tick = .001 if tick is None or tick <= 0 else tick
            expected_price = min(
                1.0, ask + float(protocol['extra_ticks']) * tick
            ) if ask is not None else None
            actual_price = _finite(fill.get('price'))
            if expected_price is None or actual_price is None or not _close(
                    expected_price, actual_price):
                fill_price_ok = False
            signal_price = _finite(request.get('signal_price'))
            if (protocol.get('max_slippage') is not None
                    and signal_price is not None and actual_price is not None
                    and actual_price - signal_price
                    > float(protocol['max_slippage']) + EPS):
                slippage_ok = False
            fill_ts = _finite(fill.get('ts'))
            exec_ts = _finite(request.get('exec_ts'))
            book_ts = _finite(request.get('book_ts'))
            if (fill_ts is None or exec_ts is None or book_ts is None
                    or fill_ts < exec_ts - EPS
                    or fill_ts > exec_ts + max_wait + EPS
                    or not _close(fill_ts, max(exec_ts, book_ts))):
                fill_time_ok = False
            size = _finite(fill.get('size'))
            target_size = _finite(request.get('target_size'))
            if (size is None or size <= EPS or target_size is None
                    or size > target_size + EPS):
                fill_size_ok = False
            key = (str(request.get('cond') or '').lower(), side, book_ts or 0.0)
            depth_used[key] += size or 0.0

    checks['fill_prices_equal_ask_plus_tick'] = fill_price_ok
    checks['fill_times_causal'] = fill_time_ok
    checks['fill_sizes_preserve_target_cap'] = fill_size_ok
    checks['fill_slippage_cap'] = slippage_ok
    checks['depth_not_reused'] = all(
        used <= depth_available.get(key, 0.0) + 1e-6
        for key, used in depth_used.items())

    event_econ_ok = True
    total_net = total_cost = total_shares = 0.0
    for event in events:
        econ = _event_economics(event, outcomes)
        total_net += econ['net_worst']
        total_cost += econ['buy_cost']
        total_shares += econ['buy_shares']
        for field in (
                'buy_shares', 'buy_cost', 'net_worst',
                'settlement_conditions', 'resolved_conditions', 'coverage'):
            if not _close(event.get(field), econ.get(field)):
                event_econ_ok = False
    fee0 = fee_results['0.0000']
    checks['event_economics_reconcile_from_fills'] = event_econ_ok
    checks['total_net_reconciles_from_fills'] = _close(
        total_net, fee0.get('net_worst'))
    checks['total_cost_reconciles_from_fills'] = _close(
        total_cost, fee0.get('buy_cost'))
    checks['total_shares_reconcile_from_fills'] = _close(
        total_shares, fee0.get('buy_shares'))

    doc = {
        'kind': KIND,
        'ok': all(checks.values()),
        'result_dir': str(result_dir),
        'result_sha256': _sha256(result_path),
        'selected_signals_sha256': _sha256(signals_path),
        'checks': checks,
        'source_requests': len(expected),
        'selected_requests': len(selected),
        'unfresh_selected_requests': sum(
            not bool(row.get('_fresh_any')) for row in selected),
        'recomputed': {
            key: {
                field: summary.get(field) for field in (
                    'requests', 'matched_requests', 'request_coverage',
                    'fills', 'buy_shares', 'buy_cost', 'net_worst',
                    'net_best', 'coverage', 'unresolved_cost',
                    'merge_shares', 'conversion_count', 'unit_edge',
                    'bootstrap_95_net', 'verdict')
            }
            for key, summary in fee_results.items()
        },
    }
    target = Path(output) if output else result_dir / 'AUDIT_UNFILTERED.json'
    target.write_text(
        json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', required=True)
    parser.add_argument('--output')
    args = parser.parse_args(argv)
    doc = audit_scenario(args.result_dir, output=args.output)
    print(json.dumps(doc, indent=2, sort_keys=True))
    return 0 if doc['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
