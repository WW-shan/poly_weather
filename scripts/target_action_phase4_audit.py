#!/usr/bin/env python3
"""Independent raw-artifact recomputation for the frozen Phase 4 economics run."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence

SCHEMA = 'target_action_phase4_independent_audit_v1'


def _d(value: Any) -> Decimal:
    return Decimal(str(value))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load(path: Path) -> Any:
    return json.loads(path.read_text())


def _close(value: Any, expected: Decimal | float, tol: Decimal = Decimal('1e-9')) -> bool:
    try:
        return abs(_d(value) - _d(expected)) <= tol
    except Exception:
        return False


def _outcome(value: Any) -> bool | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {'yes', 'no'}:
        raise ValueError('invalid official outcome object')
    yes, no = value['yes'], value['no']
    if type(yes) is not bool or type(no) is not bool or yes == no:
        raise ValueError('invalid official outcome booleans')
    return yes


def _fill_bounds(row: dict[str, Any], outcome: bool | None) -> tuple:
    shares = _d(row['filled_shares'])
    notional = _d(row['notional'])
    fee = _d(row['fee'])
    if outcome is None:
        return -notional - fee, shares - notional - fee
    net = (shares if outcome else Decimal(0)) - notional - fee
    return net, net


def _concentration(raw: Sequence[dict[str, Any]], outcomes: dict[str, bool | None],
                   key: str) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in raw:
        group = str(row['_universe'][key])
        grouped.setdefault(group, []).append(row)
    summaries = []
    for group, rows in grouped.items():
        cost = sum((_d(row['notional']) + _d(row['fee']) for row in rows), Decimal(0))
        shares = sum((_d(row['filled_shares']) for row in rows), Decimal(0))
        worst = Decimal(0)
        best = Decimal(0)
        for row in rows:
            row_worst, row_best = _fill_bounds(
                row, outcomes[str(row['condition']).lower()])
            worst += row_worst
            best += row_best
        summaries.append({
            'group': group, 'cost': cost, 'shares': shares,
            'worst': worst, 'best': best, 'fills': len(rows),
        })
    summaries.sort(key=lambda item: (-item['cost'], item['group']))
    total_cost = sum((item['cost'] for item in summaries), Decimal(0))
    total_worst = sum((item['worst'] for item in summaries), Decimal(0))
    total_best = sum((item['best'] for item in summaries), Decimal(0))
    top1 = summaries[0] if summaries else None
    top5 = summaries[:5]
    return {
        'groups': len(summaries),
        'top1_group': top1['group'] if top1 else None,
        'top1_cost_share': float(top1['cost'] / total_cost) if top1 and total_cost else None,
        'top5_cost_share': (
            float(sum((item['cost'] for item in top5), Decimal(0)) / total_cost)
            if total_cost else None),
        'leave_top1_worst': float(total_worst - top1['worst']) if top1 else float(total_worst),
        'leave_top1_best': float(total_best - top1['best']) if top1 else float(total_best),
        'ordered_groups': [item['group'] for item in summaries],
    }


def audit_run(*, run_dir: str | Path, phase2_dir: str | Path,
              settled_path: str | Path, universe_path: str | Path,
              now_utc: str) -> dict[str, Any]:
    run_dir = Path(run_dir)
    phase2_dir = Path(phase2_dir)
    settled_path = Path(settled_path)
    universe_path = Path(universe_path)
    summary = _load(run_dir / 'SUMMARY.json')
    result = _load(run_dir / 'PHASE4_RESULT.json')
    settlement_audit = _load(run_dir / 'SETTLEMENT_AUDIT.json')
    source_audit = _load(run_dir / 'SOURCE_AUDIT.json')
    phase2_result = _load(phase2_dir / 'PHASE2_RESULT.json')
    phase1_path = Path(next(
        row['path'] for row in source_audit['sources']
        if row['name'] == 'phase1_result'))
    phase1_result = _load(phase1_path)
    settled = _load(settled_path).get('settled')
    universe = _load(universe_path)
    if not isinstance(settled, dict) or not isinstance(universe, list):
        raise ValueError('settlement map or universe source has invalid shape')
    universe_by_condition = {
        str(row.get('conditionId') or '').lower(): row for row in universe}

    raw = [
        json.loads(line) for line in
        (phase2_dir / 'EXECUTION_RESULTS_DELAY_30.jsonl').read_text().splitlines()
        if line.strip()]
    fills = [dict(row) for row in raw if row.get('filled') is True]
    for row in fills:
        condition = str(row.get('condition') or '').lower()
        row['_universe'] = universe_by_condition[condition]
    outcomes = {
        str(row.get('condition') or '').lower():
            _outcome(settled.get(str(row.get('condition') or '').lower()))
        for row in fills
    }

    shares = sum((_d(row['filled_shares']) for row in fills), Decimal(0))
    notional = sum((_d(row['notional']) for row in fills), Decimal(0))
    fee = sum((_d(row['fee']) for row in fills), Decimal(0))
    worst = Decimal(0)
    best = Decimal(0)
    for row in fills:
        row_worst, row_best = _fill_bounds(
            row, outcomes[str(row['condition']).lower()])
        worst += row_worst
        best += row_best
    one_cent_fee = shares * Decimal('0.01')
    one_cent_slippage = shares * Decimal('0.01')
    conditions = sorted(outcomes)
    settled_conditions = sum(1 for condition in conditions if outcomes[condition] is not None)
    settlement_coverage = (
        settled_conditions / len(conditions) if conditions else 0.0)
    condition_conc = _concentration(fills, outcomes, 'conditionId')
    event_conc = _concentration(fills, outcomes, 'event')

    checks: list[dict[str, Any]] = []
    failed: list[str] = []

    def check(name: str, passed: bool, observed: Any, expected: Any) -> None:
        checks.append({
            'name': name, 'passed': bool(passed),
            'observed': observed, 'expected': expected,
        })
        if not passed:
            failed.append(name)

    phase2_summary = phase2_result['execution_summary']['30']
    check('raw_fill_count_matches_phase2', len(fills) == int(phase2_summary['fills']),
          len(fills), phase2_summary['fills'])
    check('raw_share_sum_matches_phase2',
          _close(shares, phase2_summary['filled_shares']),
          float(shares), phase2_summary['filled_shares'])
    check('raw_notional_sum_matches_phase2',
          _close(notional, phase2_summary['buy_notional']),
          float(notional), phase2_summary['buy_notional'])
    check('raw_public_fee_sum_matches_phase2',
          _close(fee, phase2_summary['public_fee']),
          float(fee), phase2_summary['public_fee'])
    check('settlement_row_count_matches_filled_conditions',
          settlement_audit['total_conditions'] == len(conditions),
          settlement_audit['total_conditions'], len(conditions))
    check('settled_condition_count_matches_raw',
          settlement_audit['settled_conditions'] == settled_conditions,
          settlement_audit['settled_conditions'], settled_conditions)
    check('settlement_coverage_matches_raw',
          _close(settlement_audit['settlement_coverage'], settlement_coverage),
          settlement_audit['settlement_coverage'], settlement_coverage)
    check('summary_zero_payout_bound_matches_raw',
          _close(summary['unresolved_bounds']['zero_payout_net'], worst),
          summary['unresolved_bounds']['zero_payout_net'], float(worst))
    check('summary_full_payout_bound_matches_raw',
          _close(summary['unresolved_bounds']['full_payout_net'], best),
          summary['unresolved_bounds']['full_payout_net'], float(best))
    check('summary_public_fee_matches_raw',
          _close(summary['population']['public_fee'], fee),
          summary['population']['public_fee'], float(fee))
    check('summary_one_cent_fee_cost_matches_raw',
          _close(summary['cost_stress']['one_cent_fee_per_share']['fee_cost'],
                 one_cent_fee),
          summary['cost_stress']['one_cent_fee_per_share']['fee_cost'],
          float(one_cent_fee))
    check('summary_one_cent_slippage_cost_matches_raw',
          _close(summary['cost_stress']['one_cent_adverse_slippage_per_share']['cost'],
                 one_cent_slippage),
          summary['cost_stress']['one_cent_adverse_slippage_per_share']['cost'],
          float(one_cent_slippage))
    check('condition_concentration_matches_raw',
          summary['concentration']['condition']['ordered_groups'] ==
          condition_conc['ordered_groups'] and
          _close(summary['concentration']['condition']['top1_cost_share'],
                 condition_conc['top1_cost_share']),
          summary['concentration']['condition'], condition_conc)
    check('event_concentration_matches_raw',
          summary['concentration']['event']['ordered_groups'] ==
          event_conc['ordered_groups'] and
          _close(summary['concentration']['event']['top1_cost_share'],
                 event_conc['top1_cost_share']),
          summary['concentration']['event'], event_conc)
    check('minimum_fill_gate_is_fail_closed',
          summary['gate']['observed_fills'] < summary['gate']['minimum_fills'] and
          not summary['gate']['minimum_fills_passed'] and
          not summary['gate']['economics_promoted'],
          summary['gate'], 'underpowered samples never promote')
    check('settlement_gate_is_fail_closed',
          settlement_coverage < summary['gate']['minimum_reporting_settlement_coverage'] and
          not summary['gate']['settlement_reporting_gate_passed'],
          settlement_coverage,
          summary['gate']['minimum_reporting_settlement_coverage'])
    expected_blockers = []
    if len(fills) < int(summary['gate']['minimum_fills']):
        expected_blockers.append('minimum_fills_not_met')
    if settlement_coverage < float(summary['gate']['minimum_reporting_settlement_coverage']):
        expected_blockers.append('settlement_coverage_below_reporting_gate')
    if len(conditions) == 0 or settled_conditions != len(conditions):
        expected_blockers.append('not_all_conditions_officially_settled')
    check('promotion_blockers_match_frozen_rules',
          summary['gate']['promotion_blockers'] == expected_blockers,
          summary['gate']['promotion_blockers'], expected_blockers)
    check('result_verdicts_fail_closed',
          result['verdicts']['economics'] == 'ECONOMICS_DATA_INCOMPLETE' and
          result['verdicts']['execution'] == 'EXECUTION_DATA_INCOMPLETE_SAMPLE' and
          result['verdicts']['pnl'] == 'PNL_PENDING' and
          result['verdicts']['production'] == 'NO-GO',
          result['verdicts'], 'economic promotion blocked')
    check('behavior_holdout_source_is_passed_once',
          phase1_result.get('status') == 'PHASE1_COMPLETE_BEHAVIOR_GATE_PASSED' and
          phase1_result.get('behavior_gate', {}).get('status') == 'BEHAVIOR_GATE_PASSED' and
          phase1_result.get('independent_audit', {}).get('status') == 'PASS',
          phase1_result.get('status'), 'PHASE1_COMPLETE_BEHAVIOR_GATE_PASSED')
    check('blocked_boundaries_preserved',
          all(summary['boundaries'][name] == 'DATA_BLOCKED' for name in (
              'exact_own_order_lifecycle', 'cancel_replace',
              'exact_own_queue_position', 'partial_maker_priority',
              'private_fee_receipts')),
          summary['boundaries'], 'all DATA_BLOCKED')
    check('no_live_order_or_credential_action',
          summary['safety']['orders_submitted'] == 0 and
          summary['safety']['live_account_orders_signed'] == 0 and
          summary['safety']['credentials_read'] is False,
          summary['safety'], '0 submissions, 0 signatures, no credentials')
    check('unresolved_outcomes_are_not_inferred',
          all(row['resolved'] is True or row['reason'] in {
              'condition_end_after_audit_time',
              'condition_ended_but_absent_from_strict_verified_source'}
              for row in settlement_audit['conditions']),
          [row['reason'] for row in settlement_audit['conditions']],
          'explicit unresolved reasons')

    manifest_ok = True
    manifest_checked = 0
    manifest_path = run_dir / 'SHA256SUMS'
    for line in manifest_path.read_text().splitlines():
        expected, rel = line.split('  ./', 1)
        path = run_dir / rel
        manifest_checked += 1
        if not path.is_file() or _sha256(path) != expected:
            manifest_ok = False
    check('primary_artifact_manifest_matches',
          manifest_ok, {'files_checked': manifest_checked}, 'all digests match')

    audit = {
        'schema': SCHEMA,
        'status': 'PASS' if not failed else 'FAIL',
        'failed_checks': failed,
        'checked_utc': now_utc,
        'metrics': {
            'fills': len(fills),
            'conditions': len(conditions),
            'events': len({str(row['_universe']['event']) for row in fills}),
            'filled_shares': float(shares),
            'buy_notional': float(notional),
            'public_fee': float(fee),
            'settled_conditions': settled_conditions,
            'settlement_coverage': settlement_coverage,
            'net_worst': float(worst),
            'net_best': float(best),
            'condition_top1_group': condition_conc['top1_group'],
            'condition_top1_cost_share': condition_conc['top1_cost_share'],
            'event_top1_group': event_conc['top1_group'],
            'event_top1_cost_share': event_conc['top1_cost_share'],
            'manifest_files_checked': manifest_checked,
        },
        'checks': checks,
        'safety': {
            'orders_submitted': 0,
            'live_account_orders_signed': 0,
            'credentials_read': False,
        },
    }
    (run_dir / 'PHASE4_INDEPENDENT_AUDIT.json').write_text(
        json.dumps(audit, indent=2, sort_keys=True) + '\n')
    return audit


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-dir', required=True)
    parser.add_argument('--phase2-dir', required=True)
    parser.add_argument('--settled-path', required=True)
    parser.add_argument('--universe-path', required=True)
    parser.add_argument('--now-utc', required=True)
    args = parser.parse_args(argv)
    audit = audit_run(
        run_dir=args.run_dir,
        phase2_dir=args.phase2_dir,
        settled_path=args.settled_path,
        universe_path=args.universe_path,
        now_utc=args.now_utc,
    )
    print(json.dumps(audit, indent=2, sort_keys=True))
    return 0 if audit['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
