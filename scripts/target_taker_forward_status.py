#!/usr/bin/env python3
"""Report whether a frozen Stage-T forward run has enough settlement coverage.

The tool recomputes the existing Stage-T evaluator from the frozen selected
signals and a supplied exact-outcome map.  It does not filter signals by
outcome, change any strategy parameter, or add new promotion gates.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import target_taker_order_copy_oos as audit
from target_taker_settlement_refresh import load_verified_outcomes

DEFAULT_MIN_COVERAGE = 0.95
DEFAULT_MIN_REQUEST_COVERAGE = 0.50
DEFAULT_MIN_FILLS = 100
EPS = 1e-9


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def _number(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if out == out and abs(out) != float('inf') else None


def _same_number(left: Any, right: Any) -> bool:
    a, b = _number(left), _number(right)
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 1e-7 * max(1.0, abs(a), abs(b))


def _normalise_unresolved(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for event in events:
        event_name = str(event.get('event') or '')
        for row in event.get('unresolved_conditions') or []:
            if not isinstance(row, dict):
                continue
            out.append({
                'condition': str(row.get('cond') or ''),
                'event': event_name,
                'yes_shares': _number(row.get('yes')),
                'no_shares': _number(row.get('no')),
                'spent': _number(row.get('spent')),
                'max_payout': _number(row.get('max_payout')),
            })
    return sorted(out, key=lambda row: (row['event'], row['condition']))


def build_status(
    *,
    result_dir: str,
    settled_path: str,
    settled_sha256: str,
    summary: dict[str, Any],
    events: Iterable[dict[str, Any]],
    stored_summary: dict[str, Any] | None,
    effective_outcomes_sha256: str | None = None,
    stored_effective_outcomes_sha256: str | None = None,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
    min_request_coverage: float = DEFAULT_MIN_REQUEST_COVERAGE,
    min_fills: int = DEFAULT_MIN_FILLS,
) -> dict[str, Any]:
    event_rows = list(events)
    unresolved = _normalise_unresolved(event_rows)
    resolved = sum(int(row.get('resolved_conditions') or 0) for row in event_rows)
    settlement = sum(int(row.get('settlement_conditions') or 0) for row in event_rows)
    if settlement == 0:
        settlement = int(summary.get('settlement_conditions') or 0)
    coverage = (resolved / settlement) if settlement else None
    request_coverage = _number(summary.get('request_coverage'))
    fills = int(summary.get('fills') or 0)

    checks = {
        'coverage_matches_events': _same_number(
            coverage, summary.get('coverage')),
    }
    if stored_summary is not None:
        for key in ('coverage', 'request_coverage', 'fills', 'net_worst'):
            checks[f'stored_{key}'] = _same_number(
                summary.get(key), stored_summary.get(key))
        if 'settlement_conditions' in stored_summary:
            checks['stored_settlement_conditions'] = (
                int(summary.get('settlement_conditions') or settlement)
                == int(stored_summary.get('settlement_conditions') or 0))
    checks['stored_effective_outcomes_sha256'] = (
        effective_outcomes_sha256 is not None
        and stored_effective_outcomes_sha256 is not None
        and str(effective_outcomes_sha256)
        == str(stored_effective_outcomes_sha256))
    result_matches = all(checks.values())
    gates = {
        'settlement_coverage_ge_0_95': (
            coverage is not None and coverage >= float(min_coverage)),
        'request_coverage_ge_0_50': (
            request_coverage is not None
            and request_coverage >= float(min_request_coverage)),
        'fills_ge_100': fills >= int(min_fills),
    }
    if not result_matches:
        status = 'INCONSISTENT'
    elif not all(gates.values()):
        status = 'DATA_BLOCKED'
    else:
        status = 'READY'
    return {
        'kind': 'target_taker_forward_status',
        'generated_utc': dt.datetime.now(dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        'result_dir': str(result_dir),
        'settled_path': str(settled_path),
        'settled_sha256': str(settled_sha256),
        'effective_outcomes_sha256': effective_outcomes_sha256,
        'stored_effective_outcomes_sha256': stored_effective_outcomes_sha256,
        'production': 'NO-GO',
        'status': status,
        'ready_for_frozen_rerun': status == 'READY',
        'result_matches': result_matches,
        'checks': checks,
        'protocol_gates': gates,
        'settlement_coverage_ready': gates['settlement_coverage_ge_0_95'],
        'requests': int(summary.get('requests') or 0),
        'fills': fills,
        'events_with_fills': int(summary.get('events_with_fills') or 0),
        'traded_conditions': settlement,
        'resolved_conditions': resolved,
        'unresolved_condition_count': len(unresolved),
        'unresolved_conditions': unresolved,
        'coverage': coverage,
        'request_coverage': request_coverage,
        'net_worst': _number(summary.get('net_worst')),
        'notes': (
            'Uses the existing Stage-T evaluator and its existing coverage, '
            'request-coverage, and minimum-fill gates. No outcome-based signal '
            'filtering or new promotion gate is applied.'
        ),
    }


def _markets_by_event(signals: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in signals:
        event = str(row.get('event') or '')
        markets = row.get('markets')
        if event and isinstance(markets, list) and markets:
            out.setdefault(event, markets)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', required=True)
    parser.add_argument('--settled', required=True)
    parser.add_argument('--output')
    args = parser.parse_args()

    result_dir = Path(args.result_dir)
    result = json.loads((result_dir / 'result.json').read_text(encoding='utf-8'))
    signals = _load_jsonl(result_dir / 'selected_signals.jsonl')
    stored = (result.get('primary', {}).get('summary_by_fee', {})
              .get('0.0000') or result.get('primary', {}).get('summary'))
    outcomes = load_verified_outcomes(args.settled)
    summary, events = audit.evaluate_requests(
        signals,
        markets_by_event=_markets_by_event(signals),
        outcomes=outcomes,
        select_only=True,
        fee_per_share=0.0,
        extra_ticks=1.0,
        max_slippage=0.01,
    )
    effective_outcomes_sha256 = audit.effective_outcomes_sha256(outcomes, events)
    stored_effective = (result.get('sample') or {}).get(
        'effective_outcomes_sha256')
    status = build_status(
        result_dir=str(result_dir),
        settled_path=str(args.settled),
        settled_sha256=_sha256(args.settled),
        summary=summary,
        events=events,
        stored_summary=stored,
        effective_outcomes_sha256=effective_outcomes_sha256,
        stored_effective_outcomes_sha256=stored_effective,
    )
    text = json.dumps(status, indent=2, sort_keys=True) + '\n'
    print(text, end='')
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding='utf-8')
    if status['status'] == 'INCONSISTENT':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
