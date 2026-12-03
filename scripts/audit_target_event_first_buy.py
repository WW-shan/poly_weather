#!/usr/bin/env python3
"""Independent audit for event-first target BUY replication results."""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_event_first_buy_copy_oos as event_copy
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as tco
from target_taker_settlement_refresh import load_verified_outcomes

EPS = 1e-9


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _same(left: Any, right: Any) -> bool:
    a, b = _number(left), _number(right)
    if a is None or b is None:
        if a is None and b is None:
            return left == right
        return False
    return abs(a - b) <= 1e-7 * max(1.0, abs(a), abs(b))


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    return [
        row for row in (
            json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()
        ) if isinstance(row, dict)
    ]


def audit_scenario(result_dir: str | Path, *, output: str | Path | None = None) -> dict[str, Any]:
    result_dir = Path(result_dir)
    result = json.loads((result_dir / 'result.json').read_text(encoding='utf-8'))
    sample = result['sample']
    protocol = result['protocol']
    signals_path = Path(sample['selected_signals_path'])
    signals = _load_jsonl(signals_path)
    outcomes = load_verified_outcomes(sample['settled_path'])
    max_wait = float(protocol['max_book_wait_seconds'])
    max_age = float(protocol['max_book_age_seconds'])
    extra_ticks = float(protocol['extra_ticks'])
    max_slippage = protocol.get('max_slippage')
    fixed_size = float(protocol['fixed_size'])
    start_ts = float(sample['start_ts'])
    end_ts = float(sample['end_ts'])
    history_start_ts = float(sample['history_start_ts'])

    attached = tfc.load_book_at_requests(
        signals, sample['books_path'], sample['empty_books_path'],
        max_age=max_age, selection='first_after', max_wait=max_wait)
    recomputed, events = event_copy.evaluate_attached(
        attached, outcomes=outcomes, extra_ticks=extra_ticks,
        max_slippage=max_slippage, fee_per_share=0.0)

    checks: dict[str, bool] = {}
    checks['selected_signals_present'] = bool(signals)
    checks['selected_signals_sha256'] = (
        _sha256(signals_path) == sample.get('selected_signals_sha256'))
    checks['fixed_size'] = all(
        _same(row.get('target_size'), fixed_size) for row in signals)
    checks['one_signal_per_event'] = (
        len({str(row.get('event') or '') for row in signals}) == len(signals))
    checks['signal_window'] = all(
        start_ts - EPS <= float(row.get('signal_ts') or -1e30) <= end_ts + EPS
        for row in signals)
    checks['same_side_and_condition'] = all(
        str(row.get('side') or '') in {'yes', 'no'} and row.get('cond') and
        row.get('event') for row in signals)

    historical = event_copy.collect_event_first_buys(
        sample['activity_paths'], history_start_ts=history_start_ts,
        start_ts=start_ts, end_ts=end_ts)
    expected = {
        (str(row['event']), str(row['tx']), str(row['cond']),
         str(row['side']), float(row['signal_ts'])): row
        for row in historical
    }
    actual = {
        (str(row.get('event') or ''), str(row.get('tx') or ''),
         str(row.get('cond') or ''), str(row.get('side') or ''),
         float(row.get('signal_ts') or 0.0)): row
        for row in signals
    }
    checks['history_first_match'] = set(expected) == set(actual)

    stored = result['primary']['summary_by_fee']['0.0000']
    compare_keys = (
        'requests', 'matched_requests', 'request_coverage', 'fills',
        'buy_shares', 'buy_cost', 'net_worst', 'coverage', 'verdict',
    )
    checks['stored_summary_matches'] = all(
        _same(recomputed.get(key), stored.get(key)) for key in compare_keys)
    checks['verdict_matches'] = recomputed.get('verdict') == stored.get('verdict')
    checks['no_merge_or_conversion'] = (
        _same(recomputed.get('merge_shares'), 0.0)
        and int(recomputed.get('conversion_count') or 0) == 0)

    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in attached:
        by_event[str(row.get('event') or '')].append(row)

    causal = True
    price_ok = True
    slippage_ok = True
    depth_used: dict[tuple[str, str, float], float] = collections.defaultdict(float)
    depth_available: dict[tuple[str, str, float], float] = {}
    for event, request_rows in by_event.items():
        for row in request_rows:
            book = row.get('book')
            if not isinstance(book, dict):
                continue
            book_ts = _number(book.get('ts'))
            exec_ts = _number(row.get('exec_ts'))
            if (book_ts is None or exec_ts is None or book_ts < exec_ts - EPS
                    or book_ts > exec_ts + max_wait + EPS):
                causal = False
            side = str(row.get('side') or '').lower()
            key = (str(row.get('cond') or '').lower(), side, book_ts or 0.0)
            depth_available[key] = _number(book.get(f'{side}_ask_sz')) or 0.0

    for event_result in events:
        event = str(event_result.get('event') or '')
        request_rows = by_event.get(event, [])
        for fill in event_result.get('fills_detail') or []:
            try:
                request = request_rows[int(fill['request_index'])]
            except (IndexError, KeyError, TypeError, ValueError):
                price_ok = False
                causal = False
                continue
            book = request.get('book')
            if not isinstance(book, dict):
                price_ok = False
                continue
            side = str(request.get('side') or '').lower()
            ask = _number(book.get(f'{side}_ask'))
            tick = _number(book.get('tick'))
            tick = 0.001 if tick is None or tick <= 0 else tick
            expected_price = min(1.0, float(ask) + extra_ticks * tick) if ask is not None else None
            actual_price = _number(fill.get('price'))
            if expected_price is None or actual_price is None or not _same(expected_price, actual_price):
                price_ok = False
            signal_price = _number(request.get('signal_price'))
            if (max_slippage is not None and signal_price is not None
                    and actual_price is not None
                    and actual_price - signal_price > float(max_slippage) + EPS):
                slippage_ok = False
            fill_ts = _number(fill.get('ts'))
            exec_ts = _number(request.get('exec_ts'))
            if fill_ts is None or exec_ts is None or fill_ts < exec_ts - EPS:
                causal = False
            key = (str(request.get('cond') or '').lower(), side,
                   float(book.get('ts') or 0.0))
            depth_used[key] += float(fill.get('size') or 0.0)

    checks['book_timestamps_causal'] = causal
    checks['fill_prices_equal_ask_plus_tick'] = price_ok
    checks['fill_slippage_cap'] = slippage_ok
    checks['depth_not_reused'] = all(
        used <= depth_available.get(key, 0.0) + 1e-6
        for key, used in depth_used.items())
    effective_hash = tco.effective_outcomes_sha256(outcomes, events)
    checks['effective_outcomes_hash_matches'] = (
        effective_hash == sample.get('effective_outcomes_sha256'))
    gates = {
        'request_coverage_ge_0_50': (
            recomputed.get('request_coverage') is not None
            and float(recomputed['request_coverage']) >= 0.50),
        'settlement_coverage_ge_0_95': (
            recomputed.get('coverage') is not None
            and float(recomputed['coverage']) >= 0.95),
        'fills_ge_100': int(recomputed.get('fills') or 0) >= 100,
    }
    checks['gates_match_verdict'] = (
        (all(gates.values()) and stored.get('verdict') != 'DATA_BLOCKED')
        or (not all(gates.values()) and stored.get('verdict') == 'DATA_BLOCKED'))
    doc = {
        'kind': 'target_event_first_buy_independent_audit',
        'result_dir': str(result_dir),
        'ok': all(checks.values()),
        'checks': checks,
        'gates': gates,
        'effective_outcomes_sha256': effective_hash,
        'stored_effective_outcomes_sha256': sample.get('effective_outcomes_sha256'),
        'recomputed_summary': {
            key: recomputed.get(key) for key in (
                'requests', 'matched_requests', 'request_coverage', 'fills',
                'buy_shares', 'buy_cost', 'merge_shares', 'conversion_count',
                'net_worst', 'unit_edge', 'settlement_conditions',
                'resolved_conditions', 'coverage', 'verdict')
        },
        'selected_signals_sha256': _sha256(signals_path),
    }
    target = Path(output) if output else result_dir / 'AUDIT.json'
    target.write_text(json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', required=True)
    parser.add_argument('--output')
    args = parser.parse_args(argv)
    doc = audit_scenario(args.result_dir, output=args.output)
    print(json.dumps(doc, indent=2, sort_keys=True))
    return 0 if doc['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
