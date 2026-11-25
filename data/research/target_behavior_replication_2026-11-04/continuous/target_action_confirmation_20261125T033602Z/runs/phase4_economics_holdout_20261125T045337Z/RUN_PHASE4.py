#!/usr/bin/env python3
"""Fail-closed Phase 4 economics and holdout audit for selected taker fills."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

SCHEMA = 'target_action_phase4_economics_v1'
MINIMUM_FILLS = 100
MINIMUM_REPORTING_SETTLEMENT_COVERAGE = 0.95
FEE_STRESS_PER_SHARE = 0.01
SLIPPAGE_STRESS_PER_SHARE = 0.01


def _finite(value: Any, *, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{name} is not finite') from exc
    if not math.isfinite(number):
        raise ValueError(f'{name} is not finite')
    return number


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _json_dump(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _jsonl_dump(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.write_text(''.join(
        json.dumps(row, sort_keys=True) + '\n' for row in rows))


def _iso_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError(f'timestamp lacks timezone: {value!r}')
    return parsed.astimezone(timezone.utc)


def official_outcome_yes(value: Any) -> bool | None:
    """Return YES outcome only from the strict verified YES/NO boolean pair."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {'yes', 'no'}:
        raise ValueError('official outcome must be an exact yes/no object')
    yes = value['yes']
    no = value['no']
    if type(yes) is not bool or type(no) is not bool or yes == no:
        raise ValueError('official outcome must contain opposite booleans')
    return yes


def _bounds(*, shares: float, notional: float, fee: float,
            slippage_cost: float, outcome_yes: bool | None) -> tuple:
    if outcome_yes is None:
        return -notional - fee - slippage_cost, shares - notional - fee - slippage_cost
    payout = shares if outcome_yes else 0.0
    net = payout - notional - fee - slippage_cost
    return net, net


def fill_economics(fill: dict[str, Any], outcome_yes: bool | None) -> dict[str, Any]:
    """Attach exact public-fee economics and unresolved settlement bounds."""
    if fill.get('filled') is not True:
        raise ValueError('fill economics requires filled=true')
    if outcome_yes is not None and type(outcome_yes) is not bool:
        raise ValueError('outcome_yes must be bool or None')
    shares = _finite(fill.get('filled_shares'), name='filled_shares')
    notional = _finite(fill.get('notional'), name='notional')
    fee = _finite(fill.get('fee'), name='fee')
    if shares <= 0 or notional < 0 or fee < 0:
        raise ValueError('fill shares/cost/fee must be nonnegative with shares > 0')

    one_cent_fee = FEE_STRESS_PER_SHARE * shares
    one_cent_slippage = SLIPPAGE_STRESS_PER_SHARE * shares
    worst, best = _bounds(
        shares=shares, notional=notional, fee=fee,
        slippage_cost=0.0, outcome_yes=outcome_yes)
    zero_fee_worst, zero_fee_best = _bounds(
        shares=shares, notional=notional, fee=0.0,
        slippage_cost=0.0, outcome_yes=outcome_yes)
    one_cent_fee_worst, one_cent_fee_best = _bounds(
        shares=shares, notional=notional, fee=one_cent_fee,
        slippage_cost=0.0, outcome_yes=outcome_yes)
    one_cent_slippage_worst, one_cent_slippage_best = _bounds(
        shares=shares, notional=notional, fee=fee,
        slippage_cost=one_cent_slippage, outcome_yes=outcome_yes)

    resolved = outcome_yes is not None
    payout = (shares if outcome_yes else 0.0) if resolved else None
    net = (payout - notional - fee) if resolved else None
    zero_fee_net = (payout - notional) if resolved else None
    one_cent_fee_net = (payout - notional - one_cent_fee) if resolved else None
    one_cent_slippage_net = (
        payout - notional - fee - one_cent_slippage) if resolved else None

    return {
        'schema': 'target_action_phase4_fill_v1',
        'condition': str(fill.get('condition') or '').lower(),
        'event': str(fill.get('event') or ''),
        'bucket': str(fill.get('bucket') or ''),
        'order_hash': str(fill.get('order_hash') or '').lower(),
        'decision_ts': _finite(fill.get('decision_ts'), name='decision_ts'),
        'target_shares': _finite(fill.get('target_shares'), name='target_shares'),
        'target_vwap': _finite(fill.get('target_vwap'), name='target_vwap'),
        'filled_shares': shares,
        'notional': notional,
        'public_fee': fee,
        'fill_vwap': _finite(fill.get('vwap'), name='vwap'),
        'slippage_vs_target': _finite(
            fill.get('slippage_vs_target'), name='slippage_vs_target'),
        'resolved': resolved,
        'outcome_yes': outcome_yes,
        'payout': payout,
        'net': net,
        'net_worst': worst,
        'net_best': best,
        'zero_fee_net': zero_fee_net,
        'zero_fee_net_worst': zero_fee_worst,
        'zero_fee_net_best': zero_fee_best,
        'one_cent_fee_cost': one_cent_fee,
        'one_cent_fee_net': one_cent_fee_net,
        'one_cent_fee_net_worst': one_cent_fee_worst,
        'one_cent_fee_net_best': one_cent_fee_best,
        'one_cent_slippage_cost': one_cent_slippage,
        'one_cent_slippage_net': one_cent_slippage_net,
        'one_cent_slippage_net_worst': one_cent_slippage_worst,
        'one_cent_slippage_net_best': one_cent_slippage_best,
    }


def aggregate_economics(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate additive fill economics without treating unresolved as realized."""
    resolved_rows = [row for row in rows if row['resolved'] is True]
    unresolved_rows = [row for row in rows if row['resolved'] is not True]
    shares = sum(float(row['filled_shares']) for row in rows)
    notional = sum(float(row['notional']) for row in rows)
    fee = sum(float(row['public_fee']) for row in rows)
    net_worst = sum(float(row['net_worst']) for row in rows)
    net_best = sum(float(row['net_best']) for row in rows)
    resolved_net = (
        sum(float(row['net']) for row in resolved_rows) if resolved_rows else None)
    return {
        'fills': len(rows),
        'conditions': len({row['condition'] for row in rows}),
        'events': len({row['event'] for row in rows}),
        'filled_shares': shares,
        'buy_notional': notional,
        'public_fee': fee,
        'total_cash_cost': notional + fee,
        'resolved_fills': len(resolved_rows),
        'unresolved_fills': len(unresolved_rows),
        'resolved_payout': sum(float(row['payout']) for row in resolved_rows),
        'resolved_net': resolved_net,
        'winning_resolved_fills': sum(1 for row in resolved_rows if row['net'] > 0),
        'losing_resolved_fills': sum(1 for row in resolved_rows if row['net'] < 0),
        'flat_resolved_fills': sum(1 for row in resolved_rows if row['net'] == 0),
        'unresolved_cash_cost': sum(
            float(row['notional']) + float(row['public_fee'])
            for row in unresolved_rows),
        'unresolved_share_tail': sum(
            float(row['filled_shares']) for row in unresolved_rows),
        'net_worst': net_worst,
        'net_best': net_best,
        'zero_fee_net_worst': sum(float(row['zero_fee_net_worst']) for row in rows),
        'zero_fee_net_best': sum(float(row['zero_fee_net_best']) for row in rows),
        'one_cent_fee_cost': sum(float(row['one_cent_fee_cost']) for row in rows),
        'one_cent_fee_net_worst': sum(
            float(row['one_cent_fee_net_worst']) for row in rows),
        'one_cent_fee_net_best': sum(
            float(row['one_cent_fee_net_best']) for row in rows),
        'one_cent_slippage_cost': sum(
            float(row['one_cent_slippage_cost']) for row in rows),
        'one_cent_slippage_net_worst': sum(
            float(row['one_cent_slippage_net_worst']) for row in rows),
        'one_cent_slippage_net_best': sum(
            float(row['one_cent_slippage_net_best']) for row in rows),
    }


def concentration(rows: Sequence[dict[str, Any]], key: str) -> dict[str, Any]:
    """Report additive cost concentration and leave-top-N bound diagnostics."""
    if key not in {'condition', 'event'}:
        raise ValueError('concentration key must be condition or event')
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        group = str(row.get(key) or '')
        if not group:
            raise ValueError(f'missing {key} in fill economics')
        grouped.setdefault(group, []).append(row)
    total = aggregate_economics(rows)
    groups = []
    for group, members in grouped.items():
        aggregate = aggregate_economics(members)
        aggregate['group'] = group
        aggregate['cost_share'] = (
            aggregate['total_cash_cost'] / total['total_cash_cost']
            if total['total_cash_cost'] > 0 else None)
        aggregate['share_share'] = (
            aggregate['filled_shares'] / total['filled_shares']
            if total['filled_shares'] > 0 else None)
        groups.append(aggregate)
    groups.sort(key=lambda row: (-row['total_cash_cost'], row['group']))
    total_cost = total['total_cash_cost']
    top1 = groups[0] if groups else None
    top5 = groups[:5]
    result = {
        'key': key,
        'groups': len(groups),
        'total_cost': total_cost,
        'top1_group': top1['group'] if top1 else None,
        'top1_cost_share': (
            top1['total_cash_cost'] / total_cost if top1 and total_cost > 0 else None),
        'top5_cost_share': (
            sum(row['total_cash_cost'] for row in top5) / total_cost
            if total_cost > 0 else None),
        'leave_top1_worst': (
            total['net_worst'] - top1['net_worst'] if top1 else total['net_worst']),
        'leave_top1_best': (
            total['net_best'] - top1['net_best'] if top1 else total['net_best']),
        'leave_top5': None,
        'ordered_groups': [row['group'] for row in groups],
        'group_economics': groups,
    }
    if len(groups) > 5:
        removed_worst = sum(row['net_worst'] for row in top5)
        removed_best = sum(row['net_best'] for row in top5)
        result['leave_top5'] = {
            'groups_remaining': len(groups) - 5,
            'net_worst': total['net_worst'] - removed_worst,
            'net_best': total['net_best'] - removed_best,
        }
    return result


def promotion_blockers(*, fills: int, minimum_fills: int,
                       settled_conditions: int, total_conditions: int,
                       settlement_coverage: float,
                       minimum_reporting_settlement_coverage: float) -> list[str]:
    """Return deterministic blockers; an incomplete audit can never promote."""
    blockers = []
    if fills < minimum_fills:
        blockers.append('minimum_fills_not_met')
    if settlement_coverage < minimum_reporting_settlement_coverage:
        blockers.append('settlement_coverage_below_reporting_gate')
    if total_conditions <= 0 or settled_conditions != total_conditions:
        blockers.append('not_all_conditions_officially_settled')
    return blockers


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text())


def _write_sums(output_dir: Path) -> None:
    rows = []
    for path in sorted(
            (p for p in output_dir.rglob('*') if p.is_file()
             and p.name != 'SHA256SUMS'),
            key=lambda p: p.relative_to(output_dir).as_posix()):
        rel = path.relative_to(output_dir).as_posix()
        rows.append(f'{_sha256(path)}  ./{rel}')
    (output_dir / 'SHA256SUMS').write_text('\n'.join(rows) + '\n')


def _protocol_text() -> str:
    return '''# Phase 4 — Event-Level Economics And Holdout Audit

## Frozen question

Using only the 11 authoritative 30-second selected-branch fills from Phase 2,
what event-level public-fee economics can be computed from exact official
settlements, and what remains under zero/full-payout bounds?

## Rules

- Every filled request must be `BUY YES` at the Phase 2 recorded fill VWAP.
- Official outcomes come only from the strict verified union map's exact
  opposite-boolean `{yes, no}` object.
- Missing outcomes are not inferred from prices, Gamma status or future tape.
- Unresolved economics reports zero-payout (`net_worst`) and full-payout
  (`net_best`) bounds only.
- Cost diagnostics cover exact public Weather fee, zero fee, 1 cent/share fee
  and 1 cent/share adverse slippage.
- Event and condition concentration use cash cost, with leave-top-N bounds.
- The 100-fill and 95% settlement figures are reporting gates, never tuning
  inputs. Full settlement is required before any economic promotion.
- No live order, credential, signing or submission is permitted.

## Scope boundary

Exact own-order lifecycle, cancel/replace, queue priority, partial maker
priority and private fee receipts remain `DATA_BLOCKED`. Production remains
`NO-GO`.
'''


def run(*, phase2_dir: str | Path, settled_path: str | Path,
        universe_path: str | Path, phase1_result_path: str | Path,
        output_dir: str | Path, now_utc: str, command: str) -> dict[str, Any]:
    """Run the frozen audit and write one non-overwriting evidence directory."""
    phase2_dir = Path(phase2_dir)
    settled_path = Path(settled_path)
    universe_path = Path(universe_path)
    phase1_result_path = Path(phase1_result_path)
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f'output directory already exists: {output_dir}')
    output_dir.mkdir(parents=True)

    started = _iso_utc(now_utc)
    phase2_result_path = phase2_dir / 'PHASE2_RESULT.json'
    execution_path = phase2_dir / 'EXECUTION_RESULTS_DELAY_30.jsonl'
    phase2_result = _load_json(phase2_result_path)
    phase1_result = _load_json(phase1_result_path)
    settled_doc = _load_json(settled_path)
    universe = _load_json(universe_path)
    if not isinstance(universe, list):
        raise ValueError('universe snapshot must be a list')
    universe_by_condition = {
        str(row.get('conditionId') or '').lower(): row for row in universe}
    settled = settled_doc.get('settled')
    if not isinstance(settled, dict):
        raise ValueError('settled source lacks object .settled')

    execution_rows = [
        json.loads(line) for line in execution_path.read_text().splitlines()
        if line.strip()]
    fills = [row for row in execution_rows if row.get('filled') is True]
    summary = phase2_result.get('execution_summary', {}).get('30', {})
    if not isinstance(summary, dict):
        raise ValueError('Phase 2 lacks 30-second execution summary')
    for field, expected in (
            ('fills', summary.get('fills')),
            ('filled_shares', summary.get('filled_shares')),
            ('buy_notional', summary.get('buy_notional')),
            ('public_fee', summary.get('public_fee'))):
        observed = len(fills) if field == 'fills' else (
            sum(float(row['filled_shares']) for row in fills)
            if field == 'filled_shares' else
            sum(float(row['notional']) for row in fills)
            if field == 'buy_notional' else
            sum(float(row['fee']) for row in fills))
        if expected is None or not math.isclose(
                float(observed), float(expected), rel_tol=0, abs_tol=1e-9):
            raise ValueError(f'Phase 2 30-second {field} mismatch')

    settlement_rows = []
    condition_outcomes: dict[str, bool | None] = {}
    for condition in sorted({str(row.get('condition') or '').lower()
                             for row in fills}):
        condition_row = universe_by_condition.get(condition)
        if condition_row is None:
            raise ValueError(f'filled condition absent from universe: {condition}')
        outcome = official_outcome_yes(settled.get(condition))
        condition_outcomes[condition] = outcome
        end = _iso_utc(str(condition_row['end']))
        reason = 'resolved_in_strict_verified_source' if outcome is not None else (
            'condition_end_after_audit_time' if started < end else
            'condition_ended_but_absent_from_strict_verified_source')
        settlement_rows.append({
            'condition': condition,
            'event': condition_row.get('event'),
            'bucket': condition_row.get('bucket'),
            'end_utc': end.isoformat().replace('+00:00', 'Z'),
            'source_present': condition in settled,
            'outcome_yes': outcome,
            'resolved': outcome is not None,
            'reason': reason,
        })

    economics_rows = []
    for fill in fills:
        condition = str(fill.get('condition') or '').lower()
        condition_row = universe_by_condition[condition]
        enriched = dict(fill)
        enriched['event'] = condition_row.get('event')
        enriched['bucket'] = condition_row.get('bucket')
        economics_rows.append(fill_economics(
            enriched, condition_outcomes[condition]))
    economics_rows.sort(key=lambda row: (
        row['decision_ts'], row['order_hash']))

    total = aggregate_economics(economics_rows)
    condition_conc = concentration(economics_rows, 'condition')
    event_conc = concentration(economics_rows, 'event')
    total_conditions = len(settlement_rows)
    settled_conditions = sum(1 for row in settlement_rows if row['resolved'])
    settlement_coverage = (
        settled_conditions / total_conditions if total_conditions else 0.0)
    fill_coverage = (
        total['resolved_fills'] / total['fills'] if total['fills'] else 0.0)
    minimum_fills = int(phase2_result.get('gate', {}).get(
        'minimum_fills', MINIMUM_FILLS))
    blockers = promotion_blockers(
        fills=total['fills'], minimum_fills=minimum_fills,
        settled_conditions=settled_conditions,
        total_conditions=total_conditions,
        settlement_coverage=settlement_coverage,
        minimum_reporting_settlement_coverage=(
            MINIMUM_REPORTING_SETTLEMENT_COVERAGE))
    unresolved = total['unresolved_fills'] > 0
    status = 'PHASE4_COMPLETE_ECONOMICS_PNL_PENDING' if unresolved else (
        'PHASE4_COMPLETE_ECONOMICS_EVALUATED' if not blockers else
        'PHASE4_COMPLETE_ECONOMICS_DATA_INCOMPLETE')
    pnl_status = 'PNL_PENDING' if unresolved else 'PNL_AVAILABLE'
    economics_status = (
        'ECONOMICS_DATA_INCOMPLETE' if blockers else
        'ECONOMICS_AVAILABLE_NOT_PROMOTED')

    input_paths = {
        'phase1_result': phase1_result_path,
        'phase2_result': phase2_result_path,
        'phase2_execution_30s': execution_path,
        'settled_map': settled_path,
        'universe_snapshot': universe_path,
        'executable': Path(__file__),
    }
    source_audit = {
        'schema': SCHEMA,
        'checked_utc': started.isoformat().replace('+00:00', 'Z'),
        'sources': [{
            'name': name,
            'path': str(path),
            'sha256': _sha256(path),
            'bytes': path.stat().st_size,
        } for name, path in input_paths.items()],
    }
    prereg = {
        'schema': SCHEMA,
        'phase': 4,
        'frozen_utc': started.isoformat().replace('+00:00', 'Z'),
        'status': 'FROZEN_BY_COMMITTED_IMPLEMENTATION',
        'population': 'authoritative_phase2_30_second_selected_taker_fills',
        'decision_rules': {
            'settlement_authority': 'strict_verified_union_exact_yes_no_booleans',
            'unresolved_bounds': ['zero_payout', 'full_payout'],
            'minimum_fills': minimum_fills,
            'minimum_reporting_settlement_coverage': (
                MINIMUM_REPORTING_SETTLEMENT_COVERAGE),
            'economic_promotion_requires_all_conditions_settled': True,
            'cost_stress_per_share': {
                'one_cent_fee': FEE_STRESS_PER_SHARE,
                'one_cent_adverse_slippage': SLIPPAGE_STRESS_PER_SHARE,
            },
            'no_threshold_tuning': True,
            'no_network_outcome_substitution': True,
        },
        'holdout': {
            'behavior': 'already_evaluated_once_in_phase1',
            'new_untouched_confirmation_available': False,
        },
        'prohibitions': {
            'live_orders_signed': True,
            'live_orders_submitted': True,
            'credentials_read': True,
        },
        'source_hashes': {
            row['name']: row['sha256'] for row in source_audit['sources']},
    }
    launch = {
        'schema': SCHEMA,
        'started_utc': started.isoformat().replace('+00:00', 'Z'),
        'pid': os.getpid(),
        'command': command,
        'source_hashes': prereg['source_hashes'],
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': False,
    }
    settlement_audit = {
        'schema': SCHEMA,
        'checked_utc': started.isoformat().replace('+00:00', 'Z'),
        'source': str(settled_path),
        'source_sha256': _sha256(settled_path),
        'conditions': settlement_rows,
        'total_conditions': total_conditions,
        'settled_conditions': settled_conditions,
        'settlement_coverage': settlement_coverage,
        'resolved_fill_coverage': fill_coverage,
        'unresolved_conditions': [
            row['condition'] for row in settlement_rows if not row['resolved']],
    }
    resolved_only = {
        'available': total['resolved_fills'] > 0,
        'resolved_fills': total['resolved_fills'],
        'resolved_net': total['resolved_net'],
        'reason': None if total['resolved_fills'] else (
            'no_filled_condition_has_an_exact_official_outcome'),
    }
    gate = {
        'minimum_fills': minimum_fills,
        'observed_fills': total['fills'],
        'minimum_fills_passed': total['fills'] >= minimum_fills,
        'minimum_reporting_settlement_coverage': (
            MINIMUM_REPORTING_SETTLEMENT_COVERAGE),
        'observed_settlement_coverage': settlement_coverage,
        'settlement_reporting_gate_passed': (
            settlement_coverage >= MINIMUM_REPORTING_SETTLEMENT_COVERAGE),
        'all_conditions_officially_settled': (
            total_conditions > 0 and settled_conditions == total_conditions),
        'promotion_blockers': blockers,
        'economics_promoted': False,
    }
    summary = {
        'schema': f'{SCHEMA}_summary',
        'status': status,
        'production': 'NO-GO',
        'population': {
            'fills': total['fills'],
            'conditions': total_conditions,
            'events': total['events'],
            'filled_shares': total['filled_shares'],
            'buy_notional': total['buy_notional'],
            'public_fee': total['public_fee'],
            'total_cash_cost': total['total_cash_cost'],
        },
        'settlement': settlement_audit,
        'resolved_only_pnl': resolved_only,
        'unresolved_bounds': {
            'zero_payout_net': total['net_worst'],
            'full_payout_net': total['net_best'],
            'unresolved_cash_cost': total['unresolved_cash_cost'],
            'unresolved_share_tail': total['unresolved_share_tail'],
        },
        'cost_stress': {
            'public_fee': total['public_fee'],
            'zero_fee': {
                'net_worst': total['zero_fee_net_worst'],
                'net_best': total['zero_fee_net_best'],
            },
            'one_cent_fee_per_share': {
                'fee_cost': total['one_cent_fee_cost'],
                'net_worst': total['one_cent_fee_net_worst'],
                'net_best': total['one_cent_fee_net_best'],
            },
            'one_cent_adverse_slippage_per_share': {
                'cost': total['one_cent_slippage_cost'],
                'net_worst': total['one_cent_slippage_net_worst'],
                'net_best': total['one_cent_slippage_net_best'],
            },
        },
        'concentration': {
            'condition': {
                key: value for key, value in condition_conc.items()
                if key != 'group_economics'},
            'event': {
                key: value for key, value in event_conc.items()
                if key != 'group_economics'},
        },
        'event_cluster_interval': {
            'available': False,
            'reason': 'no_settled_event_outcomes',
        },
        'gate': gate,
        'holdout': {
            'behavior_status': 'BEHAVIOR_HOLDOUT_PASSED_ONCE',
            'behavior_source': str(phase1_result_path),
            'behavior_audit': phase1_result.get('independent_audit'),
            'economic_status': (
                'ECONOMIC_HOLDOUT_NOT_EVALUABLE_PNL_PENDING'
                if unresolved else 'ECONOMIC_HOLDOUT_EVALUATED'),
            'new_untouched_confirmation_available': False,
            'reason': 'the frozen behavior confirmation was evaluated once; pending official outcomes leave no economic holdout verdict',
        },
        'boundaries': {
            'exact_own_order_lifecycle': 'DATA_BLOCKED',
            'cancel_replace': 'DATA_BLOCKED',
            'exact_own_queue_position': 'DATA_BLOCKED',
            'partial_maker_priority': 'DATA_BLOCKED',
            'private_fee_receipts': 'DATA_BLOCKED',
        },
        'safety': {
            'orders_submitted': 0,
            'live_account_orders_signed': 0,
            'credentials_read': False,
        },
    }
    result = {
        'schema': SCHEMA,
        'status': status,
        'verdicts': {
            'behavior_holdout': 'BEHAVIOR_HOLDOUT_PASSED_ONCE',
            'execution': 'EXECUTION_DATA_INCOMPLETE_SAMPLE',
            'economics': economics_status,
            'pnl': pnl_status,
            'production': 'NO-GO',
        },
        'settlement_coverage': settlement_coverage,
        'economics': total,
        'gate': gate,
        'boundaries': summary['boundaries'],
        'safety': summary['safety'],
        'completed_utc': started.isoformat().replace('+00:00', 'Z'),
    }
    run_status = {
        'schema': SCHEMA,
        'status': 'PNL_PENDING',
        'phase_status': status,
        'started_utc': launch['started_utc'],
        'completed_utc': result['completed_utc'],
        'terminal': True,
        'production': 'NO-GO',
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': False,
    }

    (output_dir / 'PROTOCOL.md').write_text(_protocol_text())
    _json_dump(output_dir / 'PREREG.json', prereg)
    _json_dump(output_dir / 'LAUNCH.json', launch)
    _json_dump(output_dir / 'SOURCE_AUDIT.json', source_audit)
    _json_dump(output_dir / 'SETTLEMENT_AUDIT.json', settlement_audit)
    _jsonl_dump(output_dir / 'FILL_ECONOMICS.jsonl', economics_rows)
    _json_dump(output_dir / 'CONDITION_ECONOMICS.json', {
        'schema': f'{SCHEMA}_conditions',
        'total': total,
        'concentration': condition_conc,
    })
    _json_dump(output_dir / 'EVENT_ECONOMICS.json', {
        'schema': f'{SCHEMA}_events',
        'total': total,
        'concentration': event_conc,
    })
    _json_dump(output_dir / 'SUMMARY.json', summary)
    _json_dump(output_dir / 'PHASE4_RESULT.json', result)
    _json_dump(output_dir / 'RUN_STATUS.json', run_status)
    resolved_text = (
        f"${resolved_only['resolved_net']:.6f}" if resolved_only['available']
        else 'unavailable')
    readme = f'''# Phase 4 — Economics And Holdout Audit

- **Status:** `{status}`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Execution sample:** {total['fills']} fills / {total_conditions} conditions / {total['events']} events

## Settlement boundary

- Official settled conditions: **{settled_conditions}/{total_conditions} ({settlement_coverage:.2%})**
- Settled fills: **{total['resolved_fills']}/{total['fills']} ({fill_coverage:.2%})**
- Resolved-only net PnL: **{resolved_text}**
- Unresolved zero-payout / full-payout bounds:
  **${total['net_worst']:.6f} / ${total['net_best']:.6f}**

## Public costs and stress

| scenario | net worst | net best |
|---|---:|---:|
| exact public Weather fee | ${total['net_worst']:.6f} | ${total['net_best']:.6f} |
| zero fee | ${total['zero_fee_net_worst']:.6f} | ${total['zero_fee_net_best']:.6f} |
| 1c/share fee | ${total['one_cent_fee_net_worst']:.6f} | ${total['one_cent_fee_net_best']:.6f} |
| 1c/share adverse slippage | ${total['one_cent_slippage_net_worst']:.6f} | ${total['one_cent_slippage_net_best']:.6f} |

## Gate and holdout

The frozen minimum is {minimum_fills} fills; the observed sample is {total['fills']}.
Settlement is {settlement_coverage:.2%}. Blockers: {", ".join(blockers) or "none"}.
No economic promotion is possible from this run. Behavior was confirmed once in
Phase 1, but no untouched economic confirmation remains; PnL is **{pnl_status}**.

Exact own-order lifecycle, cancel/replace, queue priority, partial maker
priority and private fee receipts remain **DATA_BLOCKED**. Production remains
**NO-GO**.
'''
    (output_dir / 'README.md').write_text(readme)
    _write_sums(output_dir)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase2-dir', required=True)
    parser.add_argument('--settled-path', required=True)
    parser.add_argument('--universe-path', required=True)
    parser.add_argument('--phase1-result-path', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--now-utc', required=True)
    parser.add_argument('--command', required=True)
    args = parser.parse_args(argv)
    result = run(
        phase2_dir=args.phase2_dir,
        settled_path=args.settled_path,
        universe_path=args.universe_path,
        phase1_result_path=args.phase1_result_path,
        output_dir=args.output_dir,
        now_utc=args.now_utc,
        command=args.command,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
