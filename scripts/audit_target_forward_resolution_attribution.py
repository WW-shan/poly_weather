#!/usr/bin/env python3
"""Independently audit a resolved-vs-unresolved forward attribution artifact.

The auditor does not import the attribution producer. It recomputes all totals
from row-level FILLS.jsonl, verifies the frozen source result and hashes, and
checks that resolved/unresolved classification and concentration accounting
close exactly.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable

KIND = 'independent_target_forward_resolution_attribution_audit_v1'
ROOT = Path(__file__).resolve().parent.parent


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
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def _close_value(left: Any, right: Any) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _close_value(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _close_value(a, b) for a, b in zip(left, right))
    return _close(left, right)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _source_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'{path}: expected a JSON object')
    return value


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding='utf-8') as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{lineno}: invalid JSON') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            rows.append(row)
    return rows


def _source_summary(result: dict[str, Any]) -> dict[str, Any]:
    primary = result.get('primary') or {}
    by_fee = primary.get('summary_by_fee') or {}
    summary = by_fee.get('0.0000') or by_fee.get('0.0')
    if isinstance(summary, dict):
        return summary
    if isinstance(primary.get('summary'), dict):
        return primary['summary']
    if isinstance(result.get('summary'), dict):
        return result['summary']
    raise ValueError('source result has no zero-fee summary')


def _concentration(event_pnl: dict[str, float]) -> dict[str, Any]:
    values = [float(value) for value in event_pnl.values()]
    positive = sorted((max(0.0, value) for value in values), reverse=True)
    positive_total = sum(positive)
    return {
        'event_count': len(values),
        'positive_events': sum(value > 0 for value in values),
        'negative_events': sum(value < 0 for value in values),
        'zero_events': sum(value == 0 for value in values),
        'top1_event_share': (
            positive[0] / positive_total if positive_total > 0 else None),
        'top5_event_share': (
            sum(positive[:5]) / positive_total if positive_total > 0 else None),
        'leave_top1_net': sum(values) - (positive[0] if positive else 0.0),
        'leave_top5_net': sum(values) - sum(positive[:5]),
    }


def _aggregate_fills(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    fills = list(rows)
    condition_states: dict[str, set[str]] = collections.defaultdict(set)
    condition_payouts: dict[str, set[float]] = collections.defaultdict(set)
    event_resolved_pnl: dict[str, float] = collections.defaultdict(float)
    row_checks = {
        'fill_cost_identity': True,
        'fill_net_identities': True,
        'fill_outcome_fields_consistent': True,
        'fill_event_condition_present': True,
    }

    for index, row in enumerate(fills, 1):
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        if not event or not cond:
            row_checks['fill_event_condition_present'] = False

        size = _finite(row.get('size'))
        price = _finite(row.get('price'))
        cost = _finite(row.get('cost'))
        if (
            size is None or size <= 0
            or price is None or not 0 <= price <= 1
            or cost is None or cost < 0
        ):
            raise ValueError(f'fill row {index}: invalid size, price, or cost')
        if not _close(cost, size * price):
            row_checks['fill_cost_identity'] = False

        resolved = row.get('resolved')
        payout_raw = row.get('payout_unit')
        pnl = _finite(row.get('pnl'))
        unresolved_cost = _finite(row.get('unresolved_cost'))
        unresolved_max = _finite(row.get('unresolved_max_payout'))
        net_worst = _finite(row.get('net_worst'))
        net_best = _finite(row.get('net_best'))

        if not isinstance(resolved, bool):
            row_checks['fill_outcome_fields_consistent'] = False
            resolved = payout_raw is not None
        if resolved:
            payout = _finite(payout_raw)
            if payout not in (0.0, 1.0):
                row_checks['fill_outcome_fields_consistent'] = False
                payout = 0.0
            expected_pnl = payout * size - cost
            condition_states[cond].add('resolved')
            condition_payouts[cond].add(payout)
            event_resolved_pnl[event] += expected_pnl
            if (
                pnl is None or not _close(pnl, expected_pnl)
                or unresolved_cost != 0.0
                or unresolved_max != 0.0
                or net_worst is None or not _close(net_worst, expected_pnl)
                or net_best is None or not _close(net_best, expected_pnl)
            ):
                row_checks['fill_outcome_fields_consistent'] = False
        else:
            if (
                payout_raw is not None
                or pnl is not None
                or unresolved_cost is None or not _close(unresolved_cost, cost)
                or unresolved_max is None or not _close(unresolved_max, size)
                or net_worst is None or not _close(net_worst, -cost)
                or net_best is None or not _close(net_best, size - cost)
            ):
                row_checks['fill_outcome_fields_consistent'] = False
            condition_states[cond].add('unresolved')

    resolved_fills = [row for row in fills if row.get('resolved') is True]
    unresolved_fills = [row for row in fills if row.get('resolved') is not True]
    buy_shares = sum(float(row['size']) for row in fills)
    buy_cost = sum(float(row['cost']) for row in fills)
    resolved_shares = sum(float(row['size']) for row in resolved_fills)
    resolved_cost = sum(float(row['cost']) for row in resolved_fills)
    resolved_pnl = sum(float(row['pnl']) for row in resolved_fills)
    unresolved_shares = sum(float(row['size']) for row in unresolved_fills)
    unresolved_cost = sum(
        float(row['unresolved_cost']) for row in unresolved_fills)
    unresolved_max = sum(
        float(row['unresolved_max_payout']) for row in unresolved_fills)
    all_conditions = {
        str(row.get('cond') or '').lower() for row in fills
        if str(row.get('cond') or '')
    }
    resolved_conditions = {
        str(row.get('cond') or '').lower() for row in resolved_fills
        if str(row.get('cond') or '')
    }
    overall = {
        'fills': len(fills),
        'buy_shares': buy_shares,
        'buy_cost': buy_cost,
        'resolved_fills': len(resolved_fills),
        'resolved_shares': resolved_shares,
        'resolved_cost': resolved_cost,
        'resolved_pnl': resolved_pnl,
        'resolved_only_unit': (
            resolved_pnl / resolved_shares if resolved_shares > 0 else None),
        'unresolved_fills': len(unresolved_fills),
        'unresolved_shares': unresolved_shares,
        'unresolved_cost': unresolved_cost,
        'unresolved_max_payout': unresolved_max,
        'unresolved_cost_fraction': (
            unresolved_cost / buy_cost if buy_cost > 0 else None),
        'net_worst': resolved_pnl - unresolved_cost,
        'net_best': resolved_pnl + unresolved_max - unresolved_cost,
        'resolved_conditions': len(resolved_conditions),
        'winning_fills': sum(
            row.get('payout_unit') == 1.0 for row in resolved_fills),
        'losing_fills': sum(
            row.get('payout_unit') == 0.0 for row in resolved_fills),
        'winning_conditions': sum(
            outcomes == {1.0} for outcomes in condition_payouts.values()),
        'losing_conditions': sum(
            outcomes == {0.0} for outcomes in condition_payouts.values()),
        'mixed_outcome_conditions': sum(
            len(outcomes) > 1 for outcomes in condition_payouts.values()),
    }
    condition_outcomes_consistent = all(
        states == {'resolved'} and len(condition_payouts.get(cond, set())) == 1
        or states == {'unresolved'} and not condition_payouts.get(cond)
        for cond, states in condition_states.items()
    )
    return {
        'overall': overall,
        'event_concentration': _concentration(dict(sorted(event_resolved_pnl.items()))),
        'traded_conditions': len(all_conditions),
        'settlement_coverage': (
            len(resolved_conditions) / len(all_conditions)
            if all_conditions else 0.0),
        'row_checks': row_checks,
        'condition_outcomes_consistent': condition_outcomes_consistent,
    }


def _compare_overall(actual: dict[str, Any], expected: dict[str, Any]) -> dict[str, bool]:
    keys = sorted(set(actual) | set(expected))
    return {
        f'overall_{key}_matches': _close_value(actual.get(key), expected.get(key))
        for key in keys
    }


def _source_hash_checks(source_audit: dict[str, Any]) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    result_dir_value = source_audit.get('result_dir')
    result_dir = _source_path(result_dir_value) if result_dir_value else None
    for key in ('result_sha256', 'signals_sha256', 'outcomes_sha256'):
        expected = source_audit.get(key)
        if result_dir is None:
            checks[key] = False
            continue
        path_value = {
            'result_sha256': source_audit.get('result_path'),
            'signals_sha256': source_audit.get('signals_path'),
            'outcomes_sha256': source_audit.get('outcomes_path'),
        }[key]
        if path_value:
            path = _source_path(path_value)
        else:
            default_name = {
                'result_sha256': 'result.json',
                'signals_sha256': 'selected_signals.jsonl',
                'outcomes_sha256': 'VERIFIED_OUTCOMES.json',
            }[key]
            path = result_dir / default_name
        checks[key] = bool(
            path.is_file() and expected and _sha256(path) == expected)
    return checks


def audit_artifact(
    artifact_dir: str | Path,
    *,
    output: str | Path | None = None,
) -> dict[str, Any]:
    artifact = Path(artifact_dir)
    result = _load_json(artifact / 'RESULT.json')
    fills = _load_jsonl(artifact / 'FILLS.jsonl')
    recomputed = _aggregate_fills(fills)

    source_audit = result.get('source_audit') or {}
    source_result_error = None
    source_summary: dict[str, Any] = {}
    try:
        result_dir_value = source_audit.get('result_dir')
        if not result_dir_value:
            raise ValueError('missing source_audit.result_dir')
        source_result = _load_json(_source_path(result_dir_value) / 'result.json')
        source_summary = _source_summary(source_result)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        source_result_error = f'{type(exc).__name__}: {exc}'
    source_expected = {
        'requests': source_summary.get('requests'),
        'matched_requests': source_summary.get('matched_requests'),
        'request_coverage': source_summary.get('request_coverage'),
        'fills': source_summary.get('fills'),
        'buy_shares': source_summary.get('buy_shares'),
        'buy_cost': source_summary.get('buy_cost'),
        'net_worst': source_summary.get('net_worst'),
        'net_best': source_summary.get('net_best'),
        'coverage': source_summary.get('coverage'),
        'unit_edge': source_summary.get('unit_edge'),
        'traded_conditions': source_summary.get('traded_conditions'),
    }
    actual_source = {
        'requests': (result.get('sample') or {}).get('requests'),
        'matched_requests': (result.get('sample') or {}).get('matched_requests'),
        'request_coverage': (result.get('sample') or {}).get('request_coverage'),
        'fills': recomputed['overall']['fills'],
        'buy_shares': recomputed['overall']['buy_shares'],
        'buy_cost': recomputed['overall']['buy_cost'],
        'net_worst': recomputed['overall']['net_worst'],
        'net_best': recomputed['overall']['net_best'],
        'coverage': recomputed['settlement_coverage'],
        'unit_edge': (
            recomputed['overall']['net_worst']
            / recomputed['overall']['buy_shares']
            if recomputed['overall']['buy_shares'] > 0 else None),
        'traded_conditions': recomputed['traded_conditions'],
    }
    source_differences = {
        key: [actual_source.get(key), source_expected.get(key)]
        for key in source_expected
        if not _close_value(actual_source.get(key), source_expected.get(key))
    }

    checks: dict[str, bool] = {}
    checks.update(recomputed['row_checks'])
    checks['condition_outcomes_consistent'] = recomputed['condition_outcomes_consistent']
    checks['classification_closes_fills'] = (
        recomputed['overall']['resolved_fills']
        + recomputed['overall']['unresolved_fills']
        == recomputed['overall']['fills'])
    checks['classification_closes_shares'] = _close(
        recomputed['overall']['resolved_shares']
        + recomputed['overall']['unresolved_shares'],
        recomputed['overall']['buy_shares'])
    checks['classification_closes_cost'] = _close(
        recomputed['overall']['resolved_cost']
        + recomputed['overall']['unresolved_cost'],
        recomputed['overall']['buy_cost'])
    checks.update(_compare_overall(
        recomputed['overall'], result.get('overall') or {}))
    checks['event_concentration_matches'] = _close_value(
        recomputed['event_concentration'], result.get('event_concentration') or {})
    checks['sample_fill_count_matches'] = (
        int((result.get('sample') or {}).get('fills') or 0)
        == recomputed['overall']['fills'])
    checks['sample_settlement_coverage_matches'] = _close(
        (result.get('sample') or {}).get('settlement_coverage'),
        recomputed['settlement_coverage'])
    checks['conditions_total_matches_source'] = (
        source_summary.get('traded_conditions') is not None
        and int(source_summary['traded_conditions'])
        == recomputed['traded_conditions'])
    checks['source_summary_reproduced'] = not source_differences
    checks.update(_source_hash_checks(source_audit))
    checks['source_hashes_valid'] = all(
        checks[key] for key in
        ('result_sha256', 'signals_sha256', 'outcomes_sha256'))
    fills_gate = recomputed['overall']['fills'] >= 100
    coverage_gate = recomputed['settlement_coverage'] >= 0.95
    expected_gates = {
        'settlement_coverage_ge_0_95': coverage_gate,
        'fills_ge_100': fills_gate,
    }
    checks['gates_consistent'] = _close_value(
        result.get('gates') or {}, expected_gates)
    checks['status_consistent'] = (
        result.get('status')
        == ('DATA_BLOCKED' if not all(expected_gates.values()) else 'EXPLORATORY'))
    checks['production_no_go'] = result.get('production') == 'NO-GO'
    checks['producer_checks_pass'] = bool(
        (result.get('checks') or {}).get('all_checks_pass'))

    failed = sorted(name for name, passed in checks.items() if not passed)
    payload = {
        'kind': KIND,
        'audited_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'artifact_dir': str(artifact),
        'source_result_dir': str(source_audit.get('result_dir')),
        'ok': not failed,
        'failed_checks': failed,
        'checks': checks,
        'recomputed': {
            **recomputed['overall'],
            'traded_conditions': recomputed['traded_conditions'],
            'settlement_coverage': recomputed['settlement_coverage'],
            'event_concentration': recomputed['event_concentration'],
        },
        'source_result_checks': {
            'source_summary_reproduced': not source_differences,
            'error': source_result_error,
            'differences': source_differences,
        },
        'source_result_error': source_result_error,
        'source_hashes': {
            key: checks[key]
            for key in ('result_sha256', 'signals_sha256', 'outcomes_sha256')
        },
    }
    destination = Path(output) if output is not None else artifact / 'AUDIT_ATTRIBUTION.json'
    destination.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact_dir')
    parser.add_argument('--output')
    args = parser.parse_args()
    result = audit_artifact(args.artifact_dir, output=args.output)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result['ok'] else 1)


if __name__ == '__main__':
    main()


__all__ = ['audit_artifact', 'main']
