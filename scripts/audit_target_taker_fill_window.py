#!/usr/bin/env python3
"""Independent audit of a Stage-V taker fill-window result.

The audit re-evaluates the stored precomputed requests with the canonical
settlement engine and checks the fill-window invariants.  It does not rerun
signal selection and does not use future books.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_fill_copy_backtest as tfc
import target_taker_fill_window_oos as fw
import target_taker_order_copy_oos as target_audit


def _sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as fh:
        for line in fh:
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def _close(left: Any, right: Any, tol: float = 1e-7) -> bool:
    try:
        a, b = float(left), float(right)
    except (TypeError, ValueError, OverflowError):
        return left == right
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def audit(result_dir: str | Path, outcomes_path: str | Path,
          output_path: str | Path) -> dict[str, Any]:
    result_dir = Path(result_dir)
    result = json.loads((result_dir / 'result.json').read_text(encoding='utf-8'))
    requests_path = Path(result['sample']['fill_window_requests_path'])
    requests = _load_jsonl(requests_path)
    outcomes = tfc.load_outcomes(outcomes_path)
    max_slippage = float(result['protocol']['max_slippage'])
    max_wait = float(result['protocol']['fill_window_seconds'])
    recomputed, events = fw.evaluate_precomputed(
        requests,
        outcomes=outcomes,
        fee_per_share=0.0,
        request_count=int(result['summary']['requests']),
        matched_request_count=int(result['fill_window_audit']['book_matched_requests']),
    )
    checks: dict[str, bool] = {}
    checks['signals_hash_matches'] = (
        _sha256(result['sample']['signals_path'])
        == result['sample']['signals_sha256'])
    checks['outcomes_hash_matches'] = (
        _sha256(outcomes_path) == result['sample']['settled_sha256'])
    checks['requests_hash_matches'] = (
        _sha256(requests_path) == result['sample']['fill_window_requests_sha256'])
    checks['request_indices_unique'] = (
        len({row.get('signal_index') for row in requests}) == len(requests))
    checks['book_match_count_reconciles'] = (
        len(result['fill_window_audit']['book_matched_indices'])
        == int(result['summary']['matched_requests'])
        == int(result['fill_window_audit']['book_matched_requests']))
    checks['fill_index_count_reconciles'] = (
        len(result['fill_window_audit']['fill_request_indices'])
        == int(result['summary']['requests_with_fills'])
        == int(result['summary']['fills']))
    checks['request_coverage_reconciles'] = _close(
        result['summary']['request_coverage'],
        int(result['summary']['matched_requests'])
        / max(1, int(result['summary']['requests'])))

    fill_checks = {
        'fill_sizes_positive': True,
        'fill_event_sums_match': True,
        'fill_vwap_matches': True,
        'fill_prices_within_cap': True,
        'fill_times_within_window': True,
        'fill_events_have_valid_size': True,
    }
    for row in requests:
        size = float(row.get('fill_size') or 0.0)
        price = float(row.get('fill_price') or 0.0)
        signal_price = float(row.get('signal_price') or 0.0)
        exec_ts = float(row.get('exec_ts') or 0.0)
        fill_event_rows = row.get('fill_events') or []
        if size <= 0 or price <= 0 or price > 1.0 + 1e-9:
            fill_checks['fill_sizes_positive'] = False
        if abs(sum(float(event.get('size') or 0.0) for event in fill_event_rows) - size) > 1e-7:
            fill_checks['fill_event_sums_match'] = False
        if fill_event_rows:
            vwap = sum(
                float(event.get('size') or 0.0) * price
                for event in fill_event_rows) / max(1e-15, sum(
                    float(event.get('size') or 0.0) for event in fill_event_rows))
            if abs(vwap - price) > 1e-7:
                fill_checks['fill_vwap_matches'] = False
        if price - signal_price > max_slippage + 1e-9:
            fill_checks['fill_prices_within_cap'] = False
        for fill_event in fill_event_rows:
            ts = float(fill_event.get('ts') or 0.0)
            event_size = float(fill_event.get('size') or 0.0)
            if event_size <= 0:
                fill_checks['fill_events_have_valid_size'] = False
            if ts < exec_ts - 1e-9 or ts > exec_ts + max_wait + 1e-9:
                fill_checks['fill_times_within_window'] = False
    checks.update(fill_checks)

    for key in ('requests', 'matched_requests', 'request_coverage', 'fills',
                'buy_shares', 'buy_cost', 'net_worst', 'net_best', 'coverage',
                'settlement_conditions', 'unresolved_cost', 'merge_shares',
                'conversion_count'):
        checks[f'recomputed_{key}'] = _close(
            recomputed.get(key), result['summary'].get(key))
    checks['effective_outcomes_sha256_matches'] = (
        target_audit.effective_outcomes_sha256(outcomes, events)
        == result['sample'].get('effective_outcomes_sha256'))
    checks['no_merge_or_conversion'] = (
        _close(recomputed.get('merge_shares'), 0.0)
        and int(recomputed.get('conversion_count') or 0) == 0)
    doc = {
        'ok': all(checks.values()),
        'checks': checks,
        'result_dir': str(result_dir),
        'requests_path': str(requests_path),
        'outcomes_path': str(outcomes_path),
        'recomputed': {
            k: recomputed.get(k) for k in (
                'requests', 'matched_requests', 'request_coverage', 'fills',
                'buy_shares', 'buy_cost', 'net_worst', 'net_best', 'coverage',
                'settlement_conditions', 'unresolved_cost', 'merge_shares',
                'conversion_count')
        },
        'effective_outcomes_sha256': target_audit.effective_outcomes_sha256(
            outcomes, events),
    }
    output_path = Path(output_path)
    output_path.write_text(
        json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', required=True)
    parser.add_argument('--outcomes', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    doc = audit(args.result_dir, args.outcomes, args.output)
    print(json.dumps(doc, indent=2, sort_keys=True))
    if not doc['ok']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
