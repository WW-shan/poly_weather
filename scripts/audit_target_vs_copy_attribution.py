#!/usr/bin/env python3
"""Independent audit of Stage AC target-vs-copy attribution outputs."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as tco

KIND = 'audit_target_vs_copy_attribution_v1'
ROOT = Path(__file__).resolve().parent.parent


def _source_path(path: str | Path) -> Path:
    value = Path(path)
    return value if value.is_absolute() else ROOT / value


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


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{lineno}: invalid JSON') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            out.append(row)
    return out


def _quantile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _bootstrap(values: Iterable[float], *, total: bool) -> list[float] | None:
    numbers = [float(value) for value in values if _finite(value) is not None]
    if not numbers:
        return None
    rng = random.Random(20261104)
    stats = []
    for _ in range(2000):
        sample = [numbers[rng.randrange(len(numbers))] for _ in numbers]
        stats.append(sum(sample) if total else sum(sample) / len(sample))
    return [_quantile(stats, 0.025), _quantile(stats, 0.975)]


def _event_values(rows: Sequence[dict[str, Any]], field: str) -> list[float]:
    by_event: dict[str, float] = collections.defaultdict(float)
    for row in rows:
        by_event[str(row.get('event') or '')] += float(row[field])
    return list(by_event.values())


def _close_list(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left == right
    if len(left) != len(right):
        return False
    return all(_close(a, b) for a, b in zip(left, right))


def _aggregate_target(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    shares = sum(float(row['target_shares']) for row in rows)
    cost = sum(float(row['target_cost']) for row in rows)
    fee = sum(float(row['target_fee']) for row in rows)
    payout = sum(float(row['payout']) for row in rows)
    net = sum(float(row['net_worst']) for row in rows)
    net_best = sum(float(row['net_best']) for row in rows)
    resolved = [row for row in rows if bool(row.get('resolved'))]
    conditions = {str(row['cond']).lower() for row in rows}
    resolved_conditions = {str(row['cond']).lower() for row in resolved}
    events = {str(row['event']) for row in rows}
    resolved_events = {str(row['event']) for row in resolved}
    resolved_shares = sum(float(row['target_shares']) for row in resolved)
    return {
        'orders': len(rows),
        'events': len(events),
        'conditions': len(conditions),
        'resolved_orders': len(resolved),
        'unresolved_orders': len(rows) - len(resolved),
        'resolved_events': len(resolved_events),
        'resolved_conditions': len(resolved_conditions),
        'coverage': len(resolved_conditions) / len(conditions) if conditions else None,
        'shares': shares,
        'cost': cost,
        'fee': fee,
        'payout': payout,
        'net_worst': net,
        'net_best': net_best,
        'unit_edge_worst': net / shares if shares > 0 else None,
        'resolved_shares': resolved_shares,
        'resolved_pnl': sum(float(row['pnl']) for row in resolved),
        'resolved_unit': (
            sum(float(row['pnl']) for row in resolved) / resolved_shares
            if resolved_shares > 0 else None),
        'bootstrap_95_total_net_worst': _bootstrap(
            _event_values(rows, 'net_worst'), total=True),
    }


def _aggregate_copy_fills(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    shares = sum(float(row['size']) for row in rows)
    cost = sum(float(row['copy_cost']) for row in rows)
    payout = sum(float(row.get('payout_worst') or 0.0) for row in rows)
    copy_net = sum(float(row['copy_net_worst']) for row in rows)
    target_net = sum(float(row['target_price_net_worst']) for row in rows)
    price_gap = sum(float(row['price_gap_cost']) for row in rows)
    fee_credit = sum(float(row['fee_credit']) for row in rows)
    execution_gap = sum(float(row['execution_gap']) for row in rows)
    resolved = [row for row in rows if bool(row.get('resolved'))]
    conditions = {str(row['cond']).lower() for row in rows}
    resolved_conditions = {str(row['cond']).lower() for row in resolved}
    return {
        'fills': len(rows),
        'resolved_fills': len(resolved),
        'unresolved_fills': len(rows) - len(resolved),
        'shares': shares,
        'copy_cost': cost,
        'payout': payout,
        'copy_net_worst': copy_net,
        'target_price_net_worst': target_net,
        'price_gap_cost': price_gap,
        'fee_credit': fee_credit,
        'execution_gap': execution_gap,
        'copy_unit': copy_net / shares if shares > 0 else None,
        'target_price_unit': target_net / shares if shares > 0 else None,
        'execution_gap_unit': execution_gap / shares if shares > 0 else None,
        'coverage': (
            len(resolved_conditions) / len(conditions) if conditions else None),
        'conditions': len(conditions),
        'resolved_conditions': len(resolved_conditions),
        'bootstrap_95_total_net_worst': _bootstrap(
            _event_values(rows, 'copy_net_worst'), total=True),
        'bootstrap_95_total_execution_gap': _bootstrap(
            _event_values(rows, 'execution_gap'), total=True),
    }


def _compare_fields(
    actual: dict[str, Any], expected: dict[str, Any], fields: Iterable[str],
    prefix: str,
) -> dict[str, bool]:
    return {
        f'{prefix}_{field}': _close(actual.get(field), expected.get(field))
        for field in fields
    }


def _strata(
    rows: Sequence[dict[str, Any]], fills: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    by_index = {int(row['signal_index']): row for row in rows}
    if len(by_index) != len(rows):
        raise ValueError('duplicate target signal_index')
    filled_indices = {int(row['signal_index']) for row in fills}
    missing = filled_indices - set(by_index)
    if missing:
        raise ValueError(f'copy fill signal_index missing target row: {sorted(missing)}')
    filled_conditions = {
        str(row['cond']).lower() for row in fills
    }
    matched_unfilled = [
        row for index, row in by_index.items()
        if bool(row.get('book_available')) and index not in filled_indices
    ]
    no_book = [
        row for index, row in by_index.items()
        if not bool(row.get('book_available'))
    ]
    filled = [by_index[index] for index in sorted(filled_indices)]
    condition_rows = [
        row for row in rows
        if str(row['cond']).lower() in filled_conditions
    ]
    return {
        'FULL': _aggregate_target(rows),
        'COPY_FILLED_REQUESTS': _aggregate_target(filled),
        'BOOK_MATCHED_UNFILLED': _aggregate_target(matched_unfilled),
        'NO_BOOK': _aggregate_target(no_book),
        'UNFILLED': _aggregate_target(matched_unfilled + no_book),
        'COPY_FILLED_CONDITIONS': _aggregate_target(condition_rows),
    }


def _decompose(result_sample: dict[str, Any]) -> dict[str, float]:
    full = float(result_sample['target_full']['net_worst'])
    filled = float(result_sample['target_strata']['COPY_FILLED_REQUESTS']['net_worst'])
    ctr = float(result_sample['copy_fill_counterfactual']['target_price_net_worst'])
    copy = float(result_sample['copy']['net_worst'])
    selection = filled - full
    composition = ctr - filled
    execution = copy - ctr
    total = copy - full
    return {
        'selection_gap': selection,
        'share_composition_gap': composition,
        'execution_gap': execution,
        'copy_minus_target_full': total,
        'reconciliation_residual': total - (selection + composition + execution),
    }


def reconcile_output(
    result: dict[str, Any],
    target_rows: Sequence[dict[str, Any]],
    copy_fills: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Recompute all Stage AC aggregates from stored row-level documents."""
    by_target: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    by_copy: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in target_rows:
        by_target[str(row.get('sample') or '')].append(row)
    for row in copy_fills:
        by_copy[str(row.get('sample') or '')].append(row)

    samples = result.get('samples') or {}
    if set(samples) != set(by_target):
        raise ValueError('result samples and target row samples differ')
    checks: dict[str, bool] = {}
    recomputed: dict[str, Any] = {'samples': {}}
    for label, sample in samples.items():
        targets = by_target[label]
        fills = by_copy.get(label, [])
        summary = _strata(targets, fills)
        copy_summary = _aggregate_copy_fills(fills)
        target_fields = (
            'orders', 'events', 'conditions', 'resolved_orders',
            'unresolved_orders', 'coverage', 'shares', 'cost', 'fee',
            'payout', 'net_worst', 'net_best', 'unit_edge_worst',
            'resolved_pnl',
        )
        for name in (
            'FULL', 'COPY_FILLED_REQUESTS', 'BOOK_MATCHED_UNFILLED',
            'NO_BOOK', 'UNFILLED', 'COPY_FILLED_CONDITIONS',
        ):
            checks.update(_compare_fields(
                summary[name], sample['target_strata'][name],
                target_fields, f'{label}_{name.lower()}'))
            checks[f'{label}_{name.lower()}_total_net_ci'] = _close_list(
                summary[name].get('bootstrap_95_total_net_worst'),
                sample['target_strata'][name].get('bootstrap_95_total_net_worst'))
        checks[f'{label}_target_full_matches_stratum'] = all(
            _close(summary['FULL'][field], sample['target_full'][field])
            for field in target_fields)
        checks[f'{label}_partition_orders'] = (
            summary['COPY_FILLED_REQUESTS']['orders']
            + summary['BOOK_MATCHED_UNFILLED']['orders']
            + summary['NO_BOOK']['orders'] == summary['FULL']['orders'])
        checks[f'{label}_partition_shares'] = _close(
            summary['COPY_FILLED_REQUESTS']['shares']
            + summary['BOOK_MATCHED_UNFILLED']['shares']
            + summary['NO_BOOK']['shares'], summary['FULL']['shares'])
        checks[f'{label}_partition_net'] = _close(
            summary['COPY_FILLED_REQUESTS']['net_worst']
            + summary['BOOK_MATCHED_UNFILLED']['net_worst']
            + summary['NO_BOOK']['net_worst'], summary['FULL']['net_worst'])

        cf_fields = (
            'fills', 'resolved_fills', 'unresolved_fills', 'shares',
            'copy_net_worst', 'target_price_net_worst', 'price_gap_cost',
            'fee_credit', 'execution_gap', 'copy_unit', 'target_price_unit',
            'execution_gap_unit',
        )
        checks.update(_compare_fields(
            copy_summary, sample['copy_fill_counterfactual'], cf_fields,
            f'{label}_counterfactual'))
        checks[f'{label}_counterfactual_total_execution_ci'] = _close_list(
            copy_summary.get('bootstrap_95_total_execution_gap'),
            sample['copy_fill_counterfactual'].get(
                'bootstrap_95_total_execution_gap'))
        checks[f'{label}_copy_fills_match_copy_net'] = _close(
            copy_summary['copy_net_worst'], sample['copy']['net_worst'])
        checks[f'{label}_copy_fills_match_copy_shares'] = _close(
            copy_summary['shares'], sample['copy']['buy_shares'])
        checks[f'{label}_copy_fills_match_copy_cost'] = _close(
            copy_summary['copy_cost'], sample['copy']['buy_cost'])
        checks[f'{label}_copy_fill_count'] = (
            copy_summary['fills'] == int(sample['copy']['fills'] or 0))
        checks[f'{label}_copy_total_net_ci'] = _close_list(
            copy_summary.get('bootstrap_95_total_net_worst'),
            sample['copy'].get('bootstrap_95_total_net_worst'))
        checks[f'{label}_copy_counterfactual_reconciles'] = _close(
            copy_summary['execution_gap'],
            copy_summary['fee_credit'] - copy_summary['price_gap_cost'])

        target_economics_ok = True
        for row in targets:
            shares = float(row['target_shares'])
            cost = float(row['target_cost'])
            fee = float(row['target_fee'])
            payout = float(row['payout'])
            expected_net = payout - cost - fee
            resolved = bool(row.get('resolved'))
            expected_best = expected_net if resolved else shares - cost - fee
            expected_pnl = expected_net if resolved else 0.0
            if not (
                _close(row.get('net_worst'), expected_net)
                and _close(row.get('net_best'), expected_best)
                and _close(row.get('pnl'), expected_pnl)
                and _close(
                    row.get('outcome_yes') is not None,
                    resolved)
                and _close(row.get('payout'), shares if resolved and row.get('outcome_yes') is True else 0.0)
            ):
                target_economics_ok = False
                break
        checks[f'{label}_target_fill_row_reconciles'] = target_economics_ok

        row_checks: dict[str, bool] = {
            'no_copy_fee': all(_close(row.get('copy_fee'), 0.0) for row in fills),
            'all_fill_sizes_positive': all(float(row['size']) > 0 for row in fills),
            'all_target_shares_positive': all(
                float(row['target_shares']) > 0 for row in targets),
            'all_target_taker_yes_cheap': all(
                str(row.get('source_role') or '').lower() == 'taker'
                and str(row.get('side') or '').lower() == 'yes'
                and 0 < float(row['signal_price']) < 0.30
                for row in targets),
            'all_outcomes_are_binary_or_unresolved': all(
                (row.get('outcome_yes') in (True, False))
                if row.get('resolved') else row.get('outcome_yes') is None
                for row in targets),
        }
        for name, value in row_checks.items():
            checks[f'{label}_{name}'] = value

        for row in fills:
            derived_copy_net = (
                float(row['payout_worst']) - float(row['copy_cost']))
            derived_price_gap = float(row['size']) * (
                float(row['copy_price']) - float(row['target_price']))
            derived_fee_credit = float(row['size']) * float(row['target_fee_per_share'])
            derived_target_net = (
                float(row['payout_worst'])
                - float(row['size']) * float(row['target_price'])
                - derived_fee_credit)
            derived_execution_gap = derived_copy_net - derived_target_net
            if not (
                _close(derived_copy_net, row['copy_net_worst'])
                and _close(derived_price_gap, row['price_gap_cost'])
                and _close(derived_fee_credit, row['fee_credit'])
                and _close(derived_target_net, row['target_price_net_worst'])
                and _close(derived_execution_gap, row['execution_gap'])
            ):
                checks[f'{label}_fill_row_reconciles'] = False
                break
        else:
            checks[f'{label}_fill_row_reconciles'] = True

        decomposition = _decompose(sample)
        checks.update(_compare_fields(
            decomposition, sample['decomposition'],
            decomposition.keys(), f'{label}_decomposition'))
        checks[f'{label}_decomposition_residual'] = _close(
            decomposition['reconciliation_residual'], 0.0)
        recomputed['samples'][label] = {
            'target_strata': summary,
            'copy_fill_counterfactual': copy_summary,
            'decomposition': decomposition,
        }

    checks['all_checks_pass'] = all(checks.values())
    return {
        'kind': KIND,
        'ok': checks['all_checks_pass'],
        'checks': checks,
        'recomputed': recomputed,
    }


def _source_checks(
    result: dict[str, Any], copy_fills: Sequence[dict[str, Any]]
) -> dict[str, bool]:
    checks: dict[str, bool] = {
        'result_status': result.get('status') == 'POST_HOC_DIAGNOSTIC_ONLY',
        'production_no_go': result.get('production') == 'NO-GO',
        'embedded_source_checks': bool(
            (result.get('checks') or {}).get('all_checks_pass')),
        'promotion_authority_false': not bool(
            (result.get('protocol') or {}).get('promotion_authority', True)),
    }
    by_sample: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in copy_fills:
        by_sample[str(row.get('sample') or '')].append(row)
    for label, sample in (result.get('samples') or {}).items():
        source = sample['source']
        signals_path = _source_path(source['signals'])
        orders_path = _source_path(source['orders'])
        fills_path = _source_path(source['fills'])
        outcomes_path = _source_path(source['outcomes'])
        audit_path = _source_path(source['audit'])
        result_path = _source_path(source['result'])
        checks[f'{label}_signals_sha256'] = (
            _sha256(signals_path) == source.get('signals_sha256'))
        checks[f'{label}_orders_sha256'] = (
            _sha256(orders_path) == source.get('orders_sha256'))
        checks[f'{label}_fills_sha256'] = (
            _sha256(fills_path) == source.get('fills_sha256'))
        checks[f'{label}_outcomes_sha256'] = (
            _sha256(outcomes_path) == source.get('outcomes_sha256'))
        checks[f'{label}_stage_result_sha256'] = (
            _sha256(result_path) == source.get('result_sha256'))
        checks[f'{label}_stage_audit_sha256'] = (
            _sha256(audit_path) == source.get('audit_sha256'))
        audit = json.loads(audit_path.read_text(encoding='utf-8'))
        checks[f'{label}_stage_ab_audit_ok'] = bool(audit.get('ok'))
        stage_result = json.loads(result_path.read_text(encoding='utf-8'))
        expected_hash = (
            (stage_result.get('unfiltered') or {}).get('effective_outcomes_sha256'))
        rows = _load_jsonl(signals_path)
        checks[f'{label}_signal_count'] = len(rows) == int(sample['signals'])
        checks[f'{label}_no_merge_or_conversion'] = (
            _close(sample['copy'].get('merge_shares'), 0.0)
            and int(sample['copy'].get('conversion_count') or 0) == 0)
        outcomes = tfc.load_outcomes(outcomes_path)
        effective_events = [{
            'event': 'stage_ac_effective_outcomes',
            'fills_detail': [
                {'cond': row['cond']} for row in by_sample.get(label, [])
            ],
        }]
        checks[f'{label}_effective_outcomes_sha256'] = (
            tco.effective_outcomes_sha256(outcomes, effective_events)
            == expected_hash)
    return checks


def audit(out_dir: str | Path, output: str | Path | None = None) -> dict[str, Any]:
    out_dir = _source_path(out_dir)
    result = json.loads((out_dir / 'RESULT.json').read_text(encoding='utf-8'))
    targets = _load_jsonl(out_dir / 'TARGET_SIGNALS.jsonl')
    fills = _load_jsonl(out_dir / 'COPY_FILLS.jsonl')
    reconciled = reconcile_output(result, targets, fills)
    source = _source_checks(result, fills)
    checks = {**reconciled['checks'], **source}
    checks['all_checks_pass'] = all(checks.values())
    doc = {
        'kind': KIND,
        'ok': checks['all_checks_pass'],
        'result_dir': str(out_dir),
        'result_sha256': _sha256(out_dir / 'RESULT.json'),
        'target_signals_sha256': _sha256(out_dir / 'TARGET_SIGNALS.jsonl'),
        'copy_fills_sha256': _sha256(out_dir / 'COPY_FILLS.jsonl'),
        'checks': checks,
        'recomputed': reconciled['recomputed'],
    }
    target = Path(output) if output else out_dir / 'AUDIT.json'
    target.write_text(
        json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result_dir')
    parser.add_argument('--output')
    args = parser.parse_args()
    doc = audit(args.result_dir, output=args.output)
    print(json.dumps({
        'kind': doc['kind'],
        'ok': doc['ok'],
        'failed_checks': sorted(
            key for key, value in doc['checks'].items() if not value),
    }, indent=2, sort_keys=True))
    raise SystemExit(0 if doc['ok'] else 1)


if __name__ == '__main__':
    main()
