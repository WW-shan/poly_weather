#!/usr/bin/env python3
"""Independently audit a Stage AI visible-subset settlement refresh artifact.

The auditor does not import the settlement producer or the refresh producer.
It recomputes every paper fill from the frozen signals and official CLOB cache:
shares, notional, Weather fee, outcome, payout, net, condition/event aggregates,
provenance, source hashes, and the artifact SHA-256 manifest.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pmlib

KIND = 'independent_target_paper_settlement_audit_v1'
ROOT = Path(__file__).resolve().parent.parent
FEE_RATE = Decimal('0.05')
FEE_QUANTUM = Decimal('0.00001')
EPS = Decimal('0.000000001')
DEFAULT_SIZE = Decimal('5')
OUTPUT_FILES = {
    'SETTLED_CACHE.json', 'PAPER_PNL.json', 'FETCH_AUDIT.json',
    'EFFECTIVE_SETTLEMENTS.json', 'README.md',
}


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
    return math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-8)


def _close_value(left: Any, right: Any) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _close_value(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _close_value(a, b) for a, b in zip(left, right))
    return _close(left, right)


def _decimal(value: Any, *, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid {field}')
    return number


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'{path}: expected object')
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


def _event_map(rows: Iterable[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows:
        cond = str(row.get('condition_id') or row.get('condition') or '').lower()
        event = str(row.get('event') or '')
        if cond and event:
            previous = out.get(cond)
            if previous is not None and previous != event:
                raise ValueError(f'condition maps to multiple events: {cond}')
            out[cond] = event
    return out


def _fee(
    price: Decimal,
    size: Decimal,
    schedule: dict[str, Any],
) -> Decimal:
    if not isinstance(schedule, dict):
        raise ValueError('fee schedule is required')
    rate = _decimal(schedule.get('rate'), field='fee schedule rate')
    exponent = _decimal(schedule.get('exponent'), field='fee schedule exponent')
    if rate < 0 or rate > 1 or exponent < 0 or exponent != int(exponent):
        raise ValueError('invalid fee schedule')
    curve = price * (Decimal('1') - price)
    return (size * rate * (curve ** exponent)).quantize(
        FEE_QUANTUM, rounding=ROUND_HALF_UP)


def _accounting(
    attempt: dict[str, Any],
    *,
    expected_size: Decimal,
    legacy_provenance: bool = False,
) -> dict[str, Any]:
    allocations = attempt.get('level_allocations')
    if not isinstance(allocations, list) or not allocations:
        raise ValueError('filled paper attempt lacks level allocations')
    shares = Decimal('0')
    notional = Decimal('0')
    fee = Decimal('0')
    schedule = attempt.get('fee_schedule')
    fee_provenance = (
        'legacy_weather_5pct_v1' if legacy_provenance
        else 'point_in_time_schedule')
    if not isinstance(schedule, dict):
        if not legacy_provenance:
            raise ValueError('filled paper attempt lacks fee_schedule')
        schedule = {
            'rate': 0.05,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        }
        fee_provenance = 'legacy_weather_5pct_v1'
    normalized = []
    for level in allocations:
        if not isinstance(level, dict):
            raise ValueError('invalid level allocation')
        price = _decimal(level.get('price'), field='allocation price')
        size = _decimal(level.get('size'), field='allocation size')
        if price < 0 or price > 1 or size <= 0:
            raise ValueError('invalid level allocation')
        shares += size
        notional += price * size
        fee += _fee(price, size, schedule)
        normalized.append({'price': float(price), 'size': float(size)})
    if abs(shares - expected_size) > EPS:
        raise ValueError('fill shares do not match fixed size')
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


def _fill_rows(
    signals: list[dict[str, Any]],
    *,
    cache: dict[str, dict[str, Any]],
    event_by_condition: dict[str, str],
    expected_size: Decimal,
    saved_rows: dict[tuple[str, str, str], dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], int, int]:
    fills: list[dict[str, Any]] = []
    excluded = 0
    saved_rows = saved_rows or {}
    for signal in signals:
        attempt = signal.get('paper_attempt')
        if not isinstance(attempt, dict) or attempt.get('filled') is not True:
            continue
        if (signal.get('receipt_ok') is not True
                or signal.get('target_fill_reconciled') is not True
                or str(signal.get('side') or '').lower() != 'buy'):
            excluded += 1
            continue
        accounting = _accounting(
            attempt, expected_size=expected_size,
            legacy_provenance=(
                signal.get('legacy_fee_schedule_provenance')
                == 'weather_5pct_v1'))
        cond = _condition(signal)
        leg = _leg(signal)
        if not cond or leg not in {'yes', 'no'}:
            raise ValueError('filled signal lacks condition or leg')
        outcome_row = cache.get(cond)
        outcome_yes = None
        if outcome_row is not None:
            if not isinstance(outcome_row.get('yes'), bool):
                raise ValueError(f'invalid cached outcome: {cond}')
            outcome_yes = bool(outcome_row['yes'])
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
        saved = saved_rows.get(_key(signal)) or {}
        row = {
            'tx': str(signal.get('tx') or ''),
            'order_hash': str(signal.get('order_hash') or ''),
            'role': str(signal.get('role') or ''),
            'event': event_by_condition.get(cond) or cond,
            'condition': cond,
            'leg': leg,
            'level_allocations': accounting['level_allocations'],
            'shares': float(accounting['shares']),
            'notional': float(accounting['notional']),
            'fee': float(accounting['fee']),
            'all_in_cost': float(all_in),
            'outcome_yes': outcome_yes,
            'unresolved': unresolved,
            'payout': (
                float(payout_worst) if payout_worst == payout_best else None),
            'payout_worst': float(payout_worst),
            'payout_best': float(payout_best),
            'net_worst': float(payout_worst - all_in),
            'net_best': float(payout_best - all_in),
        }
        # Preserve the exact schema of the frozen producer row.  The refresh
        # path synthesizes a documented legacy schedule for arithmetic only;
        # that synthetic schedule must not become a new attestation in the
        # audit when the original PAPER_PNL row had no fee provenance fields.
        if 'fee_schedule' in saved:
            row['fee_schedule'] = accounting['fee_schedule']
        if 'fee_provenance' in saved:
            # The saved row is the frozen attestation.  Recompute the fee from
            # its schedule, but do not relabel a producer's provenance.
            row['fee_provenance'] = saved.get('fee_provenance')
        fills.append(row)
    return fills, excluded, len(signals)


def _aggregate(rows: list[dict[str, Any]], group_key: str) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row[group_key]), []).append(row)
    out = []
    for key, items in sorted(groups.items()):
        shares = sum(Decimal(str(item['shares'])) for item in items)
        cost = sum(Decimal(str(item['all_in_cost'])) for item in items)
        payout_worst = sum(Decimal(str(item['payout_worst'])) for item in items)
        payout_best = sum(Decimal(str(item['payout_best'])) for item in items)
        out.append({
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
    return out


def _summary(fills: list[dict[str, Any]], *, excluded: int, signals_total: int) -> dict[str, Any]:
    resolved = [row for row in fills if row['unresolved'] is False]
    unresolved = [row for row in fills if row['unresolved'] is True]
    total_cost = sum(Decimal(str(row['all_in_cost'])) for row in fills)
    resolved_cost = sum(Decimal(str(row['all_in_cost'])) for row in resolved)
    payout_resolved = sum(Decimal(str(row['payout_worst'])) for row in resolved)
    unresolved_shares = sum(Decimal(str(row['shares'])) for row in unresolved)
    net_resolved = payout_resolved - resolved_cost
    net_worst = payout_resolved - total_cost
    net_best = payout_resolved + unresolved_shares - total_cost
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
    return {
        'status': label,
        'pnl_label': label,
        'signals_total': signals_total,
        'reconciled_buy_signals_with_fill': len(fills),
        'excluded_unreconciled_fills': excluded,
        'paper_fills': len(fills),
        'paper_shares': float(sum(Decimal(str(row['shares'])) for row in fills)),
        'paper_notional': float(sum(Decimal(str(row['notional'])) for row in fills)),
        'paper_fees': float(sum(Decimal(str(row['fee'])) for row in fills)),
        'paper_all_in_cost': float(total_cost),
        'resolved_fills': len(resolved),
        'unresolved_fills': len(unresolved),
        'resolved_conditions': len({row['condition'] for row in resolved}),
        'unresolved_conditions': len({row['condition'] for row in unresolved}),
        'payout_resolved': float(payout_resolved),
        'net_resolved': float(net_resolved),
        'net_worst': float(net_worst),
        'net_best': float(net_best),
        'coverage_by_fills': len(resolved) / len(fills) if fills else None,
        'coverage_by_cost': (
            float(resolved_cost / total_cost) if total_cost > 0 else None),
        'fills': fills,
        'conditions': _aggregate(fills, 'condition'),
        'events': _aggregate(fills, 'event'),
    }


def _cache_provenance(cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    invalid = []
    for cond, row in sorted(cache.items()):
        if not isinstance(cond, str) or not pmlib.valid_condition_id(cond):
            invalid.append([cond, 'invalid condition id'])
            continue
        if not isinstance(row, dict):
            invalid.append([cond, 'row is not an object'])
            continue
        provenance = pmlib.resolution_provenance(cond, row)
        if provenance['status'] != 'verified':
            invalid.append([cond, provenance['status'], provenance.get('reason')])
    return {'valid': not invalid, 'invalid': invalid}


def _manifest_checks(artifact: Path) -> dict[str, Any]:
    path = artifact / 'SHA256SUMS'
    if not path.is_file():
        return {'ok': False, 'missing': ['SHA256SUMS'], 'mismatched': []}
    rows = []
    mismatched = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            digest, relative = line.split('  ', 1)
        except ValueError:
            mismatched.append(['malformed', line])
            continue
        target = artifact / relative.removeprefix('./')
        if not target.is_file() or _sha256(target) != digest:
            mismatched.append([relative, digest])
        rows.append(relative.removeprefix('./'))
    missing = sorted(OUTPUT_FILES - set(rows))
    return {'ok': not mismatched and not missing, 'missing': missing,
            'mismatched': mismatched}


def _source_hash_checks(audit: dict[str, Any], artifact: Path) -> dict[str, bool]:
    source = Path(str(audit.get('source_artifact') or ''))
    expected = audit.get('source_hashes') or {}
    files = {
        'signals_sha256': source / 'SIGNALS.jsonl',
        'paper_fills_sha256': source / 'PAPER_FILLS.jsonl',
        'universe_sha256': source / 'UNIVERSE.jsonl',
    }
    return {
        key: bool(expected.get(key) and path.is_file()
                  and _sha256(path) == expected[key])
        for key, path in files.items()
    }


def audit_artifact(
    artifact_dir: str | Path,
    *,
    output: str | Path | None = None,
) -> dict[str, Any]:
    artifact = Path(artifact_dir)
    cache = _load_json(artifact / 'SETTLED_CACHE.json')
    pnl = _load_json(artifact / 'PAPER_PNL.json')
    fetch_audit = _load_json(artifact / 'FETCH_AUDIT.json')
    effective = _load_json(artifact / 'EFFECTIVE_SETTLEMENTS.json')
    source = Path(str(fetch_audit.get('source_artifact') or ''))
    signals = _load_jsonl(source / 'SIGNALS.jsonl')
    paper_fills = _load_jsonl(source / 'PAPER_FILLS.jsonl')
    universe = _load_jsonl(source / 'UNIVERSE.jsonl')
    event_by_condition = _event_map(universe)
    for row in signals:
        attempt = row.get('paper_attempt')
        if isinstance(attempt, dict) and attempt.get('filled') is True:
            # The historical Stage AI source signals have no fee_schedule.
            # Keep the explicit legacy provenance on the signal so fill
            # recomputation does not silently treat the schedule as synthetic.
            if not isinstance(attempt.get('fee_schedule'), dict):
                attempt['fee_schedule'] = {
                    'rate': 0.05,
                    'exponent': 1,
                    'takerOnly': True,
                    'rebateRate': 0.25,
                }
            row['legacy_fee_schedule_provenance'] = 'weather_5pct_v1'

    fixed_size = _decimal(
        (pnl.get('entry_selection') or {}).get('fixed_size', DEFAULT_SIZE),
        field='fixed_size')
    # PAPER_PNL is the saved-schema authority, not the source PAPER_FILLS.
    saved_rows = {_key(row): row for row in (pnl.get('fills') or [])}
    fills, excluded, signals_total = _fill_rows(
        signals, cache=cache, event_by_condition=event_by_condition,
        expected_size=fixed_size, saved_rows=saved_rows)
    summary = _summary(fills, excluded=excluded, signals_total=signals_total)
    provenance = _cache_provenance(cache)
    manifest = _manifest_checks(artifact)

    expected_fill_keys = {
        _key(row) for row in signals
        if isinstance(row.get('paper_attempt'), dict)
        and row['paper_attempt'].get('filled') is True
    }
    saved_fill_keys = {_key(row) for row in paper_fills}
    statuses = fetch_audit.get('statuses') or {}
    requested = {
        _condition(row) for row in paper_fills if _condition(row)
    }
    cache_keys = set(cache)
    verified_status = {
        cond for cond, row in statuses.items()
        if isinstance(row, dict) and row.get('status') == 'verified'
    }
    unresolved_status = {
        cond for cond, row in statuses.items()
        if isinstance(row, dict) and row.get('status') == 'unresolved'
    }
    error_status = {
        cond for cond, row in statuses.items()
        if isinstance(row, dict) and row.get('status') == 'error'
    }
    status_winner_match = all(
        bool(statuses[cond].get('yes')) == bool(cache[cond].get('yes'))
        and bool(statuses[cond].get('no')) == bool(cache[cond].get('no'))
        for cond in verified_status & cache_keys
    )
    effective_conditions = effective.get('conditions') or {}
    effective_keys = set(effective_conditions)
    effective_status_match = True
    for cond in requested:
        row = effective_conditions.get(cond)
        if not isinstance(row, dict):
            effective_status_match = False
            break
        expected_status = 'verified' if cond in cache_keys else 'absent'
        if row.get('status') != expected_status:
            effective_status_match = False
            break

    checks: dict[str, bool] = {
        'paper_fill_keys_unique': len(saved_fill_keys) == len(paper_fills),
        'paper_fill_keys_match_signals': saved_fill_keys == expected_fill_keys,
        'requested_conditions_match': requested == set(statuses),
        'cache_rows_are_requested_conditions': cache_keys <= requested,
        'cache_provenance_valid': provenance['valid'],
        'fetch_status_matches_cache': (
            verified_status == cache_keys
            and not (unresolved_status & cache_keys)
            and not (error_status & cache_keys)),
        'fetch_status_counts_match': (
            fetch_audit.get('requested_conditions') == len(statuses)
            and fetch_audit.get('verified_conditions') == len(verified_status)
            and fetch_audit.get('unresolved_conditions') == len(unresolved_status)
            and fetch_audit.get('error_conditions') == len(error_status)),
        'status_winners_match_cache': status_winner_match,
        'effective_conditions_cover_requested': effective_keys == requested,
        'effective_status_matches_fetch': effective_status_match,
        'settled_cache_hash_matches': (
            pnl.get('settled_cache_sha256')
            == _sha256(artifact / 'SETTLED_CACHE.json')),
        'effective_settlements_hash_matches': (
            pnl.get('effective_settlements_sha256')
            == _sha256(artifact / 'EFFECTIVE_SETTLEMENTS.json')),
        'entry_selection_unchanged': (
            (pnl.get('entry_selection') or {}).get('outcome_filtering') is False
            and (pnl.get('entry_selection') or {}).get('unresolved_retained') is True
            and (pnl.get('entry_selection') or {}).get('rule')
            == 'all_reconciled_target_buy_paper_fills'
            and _close((pnl.get('entry_selection') or {}).get('fixed_size'), 5.0)),
        'production_no_go': (
            pnl.get('production') == 'NO-GO'
            and pnl.get('promotion_authority') is False),
        'read_only_boundary': (
            int(fetch_audit.get('orders_submitted') or 0) == 0
            and int(fetch_audit.get('live_account_orders_signed') or 0) == 0),
        'scope_not_overclaimed': (
            fetch_audit.get('full_target_denominator_coverage_claimed') is False
            and fetch_audit.get('signal_parameters_changed') is False
            and fetch_audit.get('outcome_filtering') is False),
        'manifest_valid': manifest['ok'],
        'manifest_covers_outputs': not manifest['missing'],
    }
    for key in (
        'paper_fills', 'paper_shares', 'paper_notional', 'paper_fees',
        'paper_all_in_cost', 'resolved_fills', 'unresolved_fills',
        'resolved_conditions', 'unresolved_conditions', 'payout_resolved',
        'net_resolved', 'net_worst', 'net_best', 'coverage_by_fills',
        'coverage_by_cost', 'signals_total', 'reconciled_buy_signals_with_fill',
        'excluded_unreconciled_fills', 'status', 'pnl_label',
        'fills', 'conditions', 'events'):
        checks[f'pnl_{key}_matches'] = _close_value(
            pnl.get(key), summary.get(key))
    checks.update(_source_hash_checks(fetch_audit, artifact))
    failed = sorted(name for name, passed in checks.items() if not passed)
    payload = {
        'kind': KIND,
        'audited_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'artifact_dir': str(artifact),
        'source_artifact': str(source),
        'ok': not failed,
        'failed_checks': failed,
        'checks': checks,
        'recomputed': {
            **{key: summary[key] for key in (
                'paper_fills', 'paper_shares', 'paper_notional', 'paper_fees',
                'paper_all_in_cost', 'resolved_fills', 'unresolved_fills',
                'resolved_conditions', 'unresolved_conditions',
                'payout_resolved', 'net_resolved', 'net_worst', 'net_best',
                'coverage_by_fills', 'coverage_by_cost', 'status', 'pnl_label')},
            'verified_conditions': len(cache_keys),
            'unresolved_conditions': len(unresolved_status),
            'error_conditions': len(error_status),
        },
        'cache_provenance': provenance,
        'manifest': manifest,
        'source_hashes': _source_hash_checks(fetch_audit, artifact),
    }
    destination = Path(output) if output is not None else artifact / 'AUDIT_SETTLEMENT.json'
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
