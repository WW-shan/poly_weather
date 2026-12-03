#!/usr/bin/env python3
"""Settlement-only PnL accounting for Stage AI paper-copy fills.

Entry selection is never conditioned on settlement.  Every reconciled paper
fill remains in the denominator; missing/invalid outcomes are retained with
worst-case zero payout and best-case full payout bounds.  Only CLOB-committed
outcomes that pass ``pmlib.resolution_provenance`` are treated as resolved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable

import pmlib
import paper_copy_execution as pce

KIND = 'stage_ai_paper_copy_settlement_v1'
FEE_QUANTUM = Decimal('0.00001')
EPS = Decimal('0.000000001')
DEFAULT_SIZE = Decimal('5')


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _decimal(value: Any, *, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid {field}')
    return number


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f'{path}:{line_number}: row is not an object')
            rows.append(value)
    return rows


def _write_json(path: str | Path, value: Any) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + '.tmp')
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True, default=str) + '\n',
        encoding='utf-8')
    temporary.replace(destination)


def _refresh_sha_manifest(artifact_dir: Path) -> None:
    manifest = artifact_dir / 'SHA256SUMS'
    lines = []
    for path in sorted(artifact_dir.rglob('*')):
        if path.is_file() and path.name != 'SHA256SUMS':
            lines.append(
                f'{_sha256(path)}  ./{path.relative_to(artifact_dir).as_posix()}')
    manifest.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get('tx') or '').lower(),
        str(row.get('order_hash') or '').lower(),
        str(row.get('role') or '').lower(),
    )


def _condition(row: dict[str, Any]) -> str:
    return str(row.get('condition') or row.get('cond') or '').lower()


def _leg(row: dict[str, Any]) -> str:
    return str(row.get('leg') or '').lower()


def _verified_conditions(
    doc: dict[str, Any], conditions: Iterable[str]
) -> tuple[dict[str, bool], dict[str, dict[str, Any]]]:
    outcomes: dict[str, bool] = {}
    provenance: dict[str, dict[str, Any]] = {}
    for raw_condition in sorted({str(value).lower() for value in conditions if value}):
        row = doc.get(raw_condition)
        if not isinstance(row, dict):
            provenance[raw_condition] = {
                'status': 'absent',
                'reason': 'condition absent from settlement cache',
                'yes': None,
                'no': None,
            }
            continue
        result = pmlib.resolution_provenance(raw_condition, row)
        status = str(result.get('status') or 'invalid')
        entry = {
            'status': status,
            'reason': result.get('reason'),
            'yes': None,
            'no': None,
            'row': row,
        }
        if status == 'verified':
            outcomes[raw_condition] = bool(row['yes'])
            entry['yes'] = bool(row['yes'])
            entry['no'] = bool(row['no'])
        provenance[raw_condition] = entry
    return outcomes, provenance


def load_verified_outcomes(
    path: str | Path, *, conditions: Iterable[str] | None = None
) -> dict[str, bool]:
    """Load only CLOB-committed, provenance-verified YES/NO outcomes."""
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(doc, dict):
        raise ValueError('settlement cache is not an object')
    selected = doc.keys() if conditions is None else conditions
    outcomes, _ = _verified_conditions(doc, selected)
    return outcomes


def _fill_accounting(
    signal: dict[str, Any], *, expected_size: Decimal = DEFAULT_SIZE
) -> dict[str, Any]:
    attempt = signal.get('paper_attempt')
    if not isinstance(attempt, dict):
        raise ValueError('filled signal lacks paper_attempt')
    allocations = attempt.get('level_allocations')
    if not isinstance(allocations, list) or not allocations:
        raise ValueError('filled paper attempt lacks level allocations')
    shares = Decimal('0')
    notional = Decimal('0')
    fee = Decimal('0')
    schedule = attempt.get('fee_schedule')
    fee_provenance = 'point_in_time_schedule'
    if not isinstance(schedule, dict):
        # Frozen Stage AI artifacts predate fee-schedule capture.  They used
        # the documented weather 5%/exponent-1 curve; admit them only through
        # an explicit provenance label, never as an untagged fallback.
        if signal.get('legacy_fee_schedule_provenance') != 'weather_5pct_v1':
            raise ValueError('filled paper attempt lacks fee_schedule')
        schedule = {
            'rate': 0.05,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        }
        fee_provenance = 'legacy_weather_5pct_v1'
    normalized: list[dict[str, float]] = []
    for level in allocations:
        if not isinstance(level, dict):
            raise ValueError('invalid level allocation')
        price = _decimal(level.get('price'), field='allocation price')
        size = _decimal(level.get('size'), field='allocation size')
        if price < 0 or price > 1 or size <= 0:
            raise ValueError('invalid level allocation')
        shares += size
        notional += price * size
        fee += Decimal(str(pce.weather_taker_fee(
            price, size, fee_schedule=schedule)))
        normalized.append({'price': float(price), 'size': float(size)})
    if abs(shares - expected_size) > EPS:
        raise ValueError(
            f'fill shares {shares} do not equal fixed size {expected_size}')
    stored_notional = _decimal(attempt.get('notional'), field='notional')
    stored_fee = _decimal(attempt.get('fee'), field='fee')
    if abs(stored_notional - notional) > Decimal('0.0000001'):
        raise ValueError('stored notional does not recompute')
    if abs(stored_fee - fee) > Decimal('0.0000001'):
        raise ValueError('stored fee does not recompute')
    return {
        'level_allocations': normalized,
        'shares': shares,
        'notional': notional,
        'fee': fee,
        'all_in_cost': notional + fee,
        'fee_schedule': dict(schedule),
        'fee_provenance': fee_provenance,
    }


def _fill_row(signal: dict[str, Any], *, event_by_condition: dict[str, str],
              outcomes: dict[str, bool]) -> dict[str, Any]:
    accounting = _fill_accounting(signal)
    condition = _condition(signal)
    leg = _leg(signal)
    if not condition or leg not in {'yes', 'no'}:
        raise ValueError('filled signal lacks condition or leg')
    outcome_yes = outcomes.get(condition)
    unresolved = outcome_yes is None
    if unresolved:
        payout_worst = Decimal('0')
        payout_best = accounting['shares']
    else:
        won = (leg == 'yes' and outcome_yes is True) or (
            leg == 'no' and outcome_yes is False)
        payout_worst = accounting['shares'] if won else Decimal('0')
        payout_best = payout_worst
    all_in = accounting['all_in_cost']
    event = event_by_condition.get(condition) or condition
    return {
        'tx': str(signal.get('tx') or ''),
        'order_hash': str(signal.get('order_hash') or ''),
        'role': str(signal.get('role') or ''),
        'event': event,
        'condition': condition,
        'leg': leg,
        'level_allocations': [
            {'price': float(level['price']), 'size': float(level['size'])}
            for level in accounting['level_allocations']],
        'shares': float(accounting['shares']),
        'notional': float(accounting['notional']),
        'fee': float(accounting['fee']),
        'all_in_cost': float(all_in),
        'fee_schedule': accounting['fee_schedule'],
        'fee_provenance': accounting['fee_provenance'],
        'outcome_yes': outcome_yes,
        'unresolved': unresolved,
        'payout': (
            float(payout_worst) if payout_worst == payout_best else None),
        'payout_worst': float(payout_worst),
        'payout_best': float(payout_best),
        'net_worst': float(payout_worst - all_in),
        'net_best': float(payout_best - all_in),
    }


def _aggregate_rows(rows: list[dict[str, Any]], group_key: str) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row[group_key]), []).append(row)
    output = []
    for key, items in sorted(groups.items()):
        shares = sum(Decimal(str(item['shares'])) for item in items)
        cost = sum(Decimal(str(item['all_in_cost'])) for item in items)
        payout_worst = sum(Decimal(str(item['payout_worst'])) for item in items)
        payout_best = sum(Decimal(str(item['payout_best'])) for item in items)
        output.append({
            'event' if group_key == 'event' else 'condition': key,
            'legs': sorted({str(item['leg']) for item in items}),
            'conditions': sorted({str(item['condition']) for item in items}),
            'fills': len(items),
            'shares': float(shares),
            'notional': float(sum(Decimal(str(item['notional'])) for item in items)),
            'fees': float(sum(Decimal(str(item['fee'])) for item in items)),
            'all_in_cost': float(cost),
            'resolved_fills': sum(item['unresolved'] is False for item in items),
            'unresolved_fills': sum(item['unresolved'] is True for item in items),
            'payout_worst': float(payout_worst),
            'payout_best': float(payout_best),
            'net_worst': float(payout_worst - cost),
            'net_best': float(payout_best - cost),
        })
    return output


def evaluate_paper_pnl(
    signals: Iterable[dict[str, Any]],
    *,
    outcomes: dict[str, bool],
    event_by_condition: dict[str, str] | None = None,
    expected_size: Any = DEFAULT_SIZE,
) -> dict[str, Any]:
    """Recompute fee-aware PnL for every reconciled BUY paper fill."""
    size = _decimal(expected_size, field='expected_size')
    event_map = {
        str(condition).lower(): str(event)
        for condition, event in (event_by_condition or {}).items()
        if condition and event
    }
    normalized_outcomes = {
        str(condition).lower(): bool(value)
        for condition, value in outcomes.items()
    }
    fills: list[dict[str, Any]] = []
    excluded = 0
    signals_total = 0
    reconciled_buy = 0
    for signal in signals:
        if not isinstance(signal, dict):
            continue
        signals_total += 1
        attempt = signal.get('paper_attempt')
        if not isinstance(attempt, dict) or attempt.get('filled') is not True:
            continue
        if (signal.get('receipt_ok') is not True
                or signal.get('target_fill_reconciled') is not True
                or str(signal.get('side') or '').lower() != 'buy'):
            excluded += 1
            continue
        reconciled_buy += 1
        fills.append(_fill_row(
            signal, event_by_condition=event_map,
            outcomes=normalized_outcomes))
    # Recompute fixed size during row extraction; this catches accidental
    # non-Stage-AH sizes even if a caller supplied another expected size.
    for row in fills:
        if abs(Decimal(str(row['shares'])) - size) > EPS:
            raise ValueError('filled paper row does not match expected size')
    total_shares = sum(Decimal(str(row['shares'])) for row in fills)
    total_notional = sum(Decimal(str(row['notional'])) for row in fills)
    total_fees = sum(Decimal(str(row['fee'])) for row in fills)
    total_cost = sum(Decimal(str(row['all_in_cost'])) for row in fills)
    resolved = [row for row in fills if row['unresolved'] is False]
    unresolved = [row for row in fills if row['unresolved'] is True]
    resolved_cost = sum(Decimal(str(row['all_in_cost'])) for row in resolved)
    resolved_payout = sum(Decimal(str(row['payout_worst'])) for row in resolved)
    unresolved_cost = sum(Decimal(str(row['all_in_cost'])) for row in unresolved)
    unresolved_shares = sum(Decimal(str(row['shares'])) for row in unresolved)
    net_worst = resolved_payout - total_cost
    net_best = resolved_payout + unresolved_shares - total_cost
    net_resolved = resolved_payout - resolved_cost
    if not fills:
        label = 'PNL_NO_FILLS'
    elif unresolved:
        label = 'PNL_PENDING'
    elif net_worst > 0:
        label = 'PNL_POSITIVE_EXPLORATORY'
    elif net_worst < 0:
        label = 'PNL_NEGATIVE'
    else:
        label = 'PNL_FLAT'
    event_rows = _aggregate_rows(fills, 'event')
    condition_rows = _aggregate_rows(fills, 'condition')
    return {
        'kind': KIND,
        'status': label,
        'pnl_label': label,
        'production': 'NO-GO',
        'promotion_authority': False,
        'entry_selection': {
            'rule': 'all_reconciled_target_buy_paper_fills',
            'outcome_filtering': False,
            'unresolved_retained': True,
            'fixed_size': float(size),
        },
        'signals_total': signals_total,
        'reconciled_buy_signals_with_fill': reconciled_buy,
        'excluded_unreconciled_fills': excluded,
        'paper_fills': len(fills),
        'paper_shares': float(total_shares),
        'paper_notional': float(total_notional),
        'paper_fees': float(total_fees),
        'paper_all_in_cost': float(total_cost),
        'resolved_fills': len(resolved),
        'unresolved_fills': len(unresolved),
        'resolved_conditions': len({
            row['condition'] for row in resolved}),
        'unresolved_conditions': len({
            row['condition'] for row in unresolved}),
        'payout_resolved': float(resolved_payout),
        'net_resolved': float(net_resolved),
        'net_worst': float(net_worst),
        'net_best': float(net_best),
        'coverage_by_fills': len(resolved) / len(fills) if fills else None,
        'coverage_by_cost': (
            float(resolved_cost / total_cost) if total_cost else None),
        'fills': fills,
        'conditions': condition_rows,
        'events': event_rows,
        'limitations': [
            'Unresolved conditions are retained at zero payout in net_worst '
            'and full five-share payout in net_best.',
            'net_best is an optimistic upper envelope, not a realized result.',
            'Visible-depth paper fills do not prove server acceptance.',
            'Production remains NO-GO.',
        ],
    }


def _universe_event_map(rows: Iterable[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cond = str(row.get('condition_id') or row.get('condition') or '').lower()
        event = str(row.get('event') or '')
        if cond and event:
            previous = out.get(cond)
            if previous is not None and previous != event:
                raise ValueError(f'condition maps to multiple events: {cond}')
            out[cond] = event
    return out


def settle_paper_copy(
    artifact_dir: str | Path,
    *,
    settled_cache: str | Path,
    output: str | Path | None = None,
    generated_utc: str | None = None,
) -> dict[str, Any]:
    """Join a completed Stage AI artifact to verified settlement outcomes."""
    artifact = Path(artifact_dir)
    signals = _load_jsonl(artifact / 'SIGNALS.jsonl')
    paper_fills = _load_jsonl(artifact / 'PAPER_FILLS.jsonl')
    universe = _load_jsonl(artifact / 'UNIVERSE.jsonl')
    for row in signals:
        attempt = row.get('paper_attempt')
        if (isinstance(attempt, dict)
                and attempt.get('filled') is True
                and not isinstance(attempt.get('fee_schedule'), dict)):
            # Frozen Stage AI artifacts predate feeSchedule capture.  Their
            # stored fees used the documented weather 5%/exp-1 curve.
            attempt['fee_schedule'] = {
                'rate': 0.05,
                'exponent': 1,
                'takerOnly': True,
                'rebateRate': 0.25,
            }
            row['legacy_fee_schedule_provenance'] = 'weather_5pct_v1'

    expected_fill_keys = {
        _key(row) for row in signals
        if isinstance(row.get('paper_attempt'), dict)
        and row['paper_attempt'].get('filled') is True
    }
    saved_fill_keys = {_key(row) for row in paper_fills}
    if len(saved_fill_keys) != len(paper_fills):
        raise ValueError('PAPER_FILLS contains duplicate fill keys')
    if saved_fill_keys != expected_fill_keys:
        raise ValueError('PAPER_FILLS does not match SIGNALS paper fills')

    fill_conditions = {
        _condition(row) for row in signals
        if isinstance(row.get('paper_attempt'), dict)
        and row['paper_attempt'].get('filled') is True
        and row.get('receipt_ok') is True
        and row.get('target_fill_reconciled') is True
        and str(row.get('side') or '').lower() == 'buy'
    }
    settlement_doc = json.loads(Path(settled_cache).read_text(encoding='utf-8'))
    if not isinstance(settlement_doc, dict):
        raise ValueError('settlement cache is not an object')
    outcomes, provenance = _verified_conditions(settlement_doc, fill_conditions)
    result = evaluate_paper_pnl(
        signals, outcomes=outcomes,
        event_by_condition=_universe_event_map(universe))
    effective = {
        'kind': 'stage_ai_effective_settlements_v1',
        'generated_utc': generated_utc or time.strftime(
            '%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source_settled_cache': str(settled_cache),
        'source_settled_cache_sha256': _sha256(settled_cache),
        'outcome_provenance': 'verified_only',
        'conditions': provenance,
    }
    effective_path = (
        Path(output).with_name('EFFECTIVE_SETTLEMENTS.json')
        if output is not None else artifact / 'EFFECTIVE_SETTLEMENTS.json')
    _write_json(effective_path, effective)
    effective_sha = _sha256(effective_path)

    result.update({
        'generated_utc': effective['generated_utc'],
        'settled_cache': str(settled_cache),
        'settled_cache_sha256': effective['source_settled_cache_sha256'],
        'effective_settlements': str(effective_path),
        'effective_settlements_sha256': effective_sha,
        'verified_outcome_count': len(outcomes),
        'unresolved_conditions': result['unresolved_conditions'],
    })
    output_path = Path(output) if output is not None else artifact / 'PAPER_PNL.json'
    _write_json(output_path, result)
    if output_path.parent.resolve() == artifact.resolve():
        _refresh_sha_manifest(artifact)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact_dir')
    parser.add_argument('--settled-cache', required=True)
    parser.add_argument('--output')
    args = parser.parse_args()
    result = settle_paper_copy(
        args.artifact_dir, settled_cache=args.settled_cache,
        output=args.output)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))


if __name__ == '__main__':
    main()


__all__ = [
    'KIND', 'load_verified_outcomes', 'evaluate_paper_pnl',
    'settle_paper_copy',
]
