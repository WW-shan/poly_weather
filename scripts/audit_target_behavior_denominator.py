#!/usr/bin/env python3
"""Independent auditor for the Stage AJ target-behavior denominator.

This auditor deliberately does not import ``target_behavior_denominator``. It
re-decodes the source transactions, rejoins every stored fill, and recomputes
the observation coverage and condition-pair ledger from the exported actions.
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

import ctf_match_calldata
import target_pending_order_observation as observation

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
CTF_EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
KIND = 'audit_stage_aj_authoritative_denominator_v1'
EPS = 1e-9


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{line_number}: row is not an object')
            rows.append(row)
    return rows


def _load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get('tx') or '').lower(),
        str(row.get('order_hash') or '').lower(),
        str(row.get('role') or '').lower(),
    )


def _int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def _close(left: Any, right: Any, tolerance: float = 1e-7) -> bool:
    if left is None or right is None:
        return left is None and right is None
    try:
        return abs(float(left) - float(right)) <= tolerance
    except (TypeError, ValueError, OverflowError):
        return False


def _decode_source_orders(
    source_artifact: Path, artifact: Path,
) -> tuple[dict[tuple[str, str, str], dict[str, Any]], list[dict[str, Any]]]:
    transactions = _load_jsonl(source_artifact / 'TARGET_TRANSACTIONS.jsonl')
    fetched = artifact / 'TRANSACTIONS_FETCHED.jsonl'
    if fetched.exists():
        transactions.extend(_load_jsonl(fetched))
    decoded: dict[tuple[str, str, str], dict[str, Any]] = {}
    errors = []
    for tx in transactions:
        tx_hash = str(tx.get('hash') or '').lower()
        if not tx_hash or str(tx.get('to') or '').lower() != CTF_EXCHANGE:
            continue
        try:
            call = ctf_match_calldata.decode_match_orders_calldata(
                str(tx.get('input') or ''))
        except Exception as exc:
            errors.append({'tx': tx_hash, 'error': f'{type(exc).__name__}: {exc}'})
            continue
        for match in observation.target_orders_in_decoded(call, TARGET_WALLET):
            order = match.get('order') or {}
            order_hash = str(order.get('order_hash') or '').lower()
            key = (tx_hash, order_hash, str(match.get('role') or '').lower())
            if key in decoded:
                errors.append({'tx': tx_hash, 'order_hash': order_hash,
                               'error': 'duplicate_decoded_key'})
                continue
            decoded[key] = {
                'tx': tx_hash,
                'order_hash': order_hash,
                'role': str(match.get('role') or '').lower(),
                'token': str(order.get('token_id') or ''),
                'fill_amount': int(match.get('fill_amount') or 0),
            }
    return decoded, errors


def _recompute_ledger(actions: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in actions:
        grouped[str(row.get('condition') or '').lower()].append(dict(row))
    out = {}
    for condition, rows in grouped.items():
        row = {'condition': condition, 'fills': len(rows)}
        for leg in ('yes', 'no'):
            buys = [item for item in rows
                    if item.get('leg') == leg and item.get('side') == 'buy']
            shares = sum(float(item.get('fill_shares') or 0) for item in buys)
            cash = sum(float(item.get('fill_cash') or 0) for item in buys)
            row[f'{leg}_buy_shares'] = shares
            row[f'{leg}_buy_cash'] = cash
            row[f'{leg}_vwap'] = cash / shares if shares > EPS else None
        yes_vwap = row['yes_vwap']
        no_vwap = row['no_vwap']
        pair_shares = min(row['yes_buy_shares'], row['no_buy_shares'])
        pair_cost = (yes_vwap + no_vwap
                     if yes_vwap is not None and no_vwap is not None else None)
        row['paired_shares'] = pair_shares
        row['pair_cost'] = pair_cost
        row['pair_lock'] = (
            round(pair_shares * (1.0 - pair_cost), 12)
            if pair_cost is not None else None)
        out[condition] = row
    return out


def _coverage(
    actions: list[dict[str, Any]], *, source_fill_rows: int | None = None,
) -> dict[str, Any]:
    observed = [row for row in actions if row.get('observed')]
    order_hashes = {str(row.get('order_hash') or '').lower() for row in actions}
    observed_order_hashes = {
        str(row.get('order_hash') or '').lower() for row in observed}
    full_conditions = {str(row.get('condition') or '').lower() for row in actions}
    observed_conditions = {
        str(row.get('condition') or '').lower() for row in observed}
    full_ledger = _recompute_ledger(actions)
    observed_ledger = _recompute_ledger(observed)
    full_pair = {key for key, row in full_ledger.items()
                 if float(row.get('paired_shares') or 0) > 0}
    observed_pair = {key for key, row in observed_ledger.items()
                     if float(row.get('paired_shares') or 0) > 0}
    fully_unobserved_conditions = full_conditions - observed_conditions
    full_pair_observed_zero = full_pair & fully_unobserved_conditions
    return {
        'source_fill_rows': source_fill_rows,
        'action_rows': len(actions),
        'observed_fill_rows': len(observed),
        'missed_fill_rows': len(actions) - len(observed),
        'unique_orders': len(order_hashes),
        'observed_unique_orders': len(observed_order_hashes),
        'conditions': len(full_conditions),
        'observed_conditions': len(observed_conditions),
        'full_two_leg_conditions': len(full_pair),
        'observed_two_leg_conditions': len(observed_pair),
        'full_two_leg_observed_both': len(full_pair & observed_pair),
        'full_two_leg_observed_one': len(
            full_pair - observed_pair) - len(full_pair_observed_zero),
        'full_two_leg_observed_zero': len(full_pair_observed_zero),
        'fully_unobserved_conditions': len(fully_unobserved_conditions),
    }


def audit_artifact(
    artifact_dir: str | Path,
    *,
    output: str | Path | None = None,
) -> dict[str, Any]:
    artifact = Path(artifact_dir)
    summary = _load_json(artifact / 'SUMMARY.json')
    source_artifact = Path(summary['source_artifact'])
    actions = _load_jsonl(artifact / 'TARGET_ACTIONS.jsonl')
    orders = _load_jsonl(artifact / 'TARGET_ORDERS.jsonl')
    ledger_rows = _load_jsonl(artifact / 'CONDITION_LEDGER.jsonl')
    observed_ledger_rows = _load_jsonl(artifact / 'OBSERVED_CONDITION_LEDGER.jsonl')
    unfilled = _load_jsonl(artifact / 'UNFILLED_TARGET_ORDERS.jsonl')
    bias = _load_json(artifact / 'OBSERVATION_BIAS.json')
    source_audit = _load_json(artifact / 'SOURCE_AUDIT.json')
    fills = _load_jsonl(source_artifact / 'mined_target_fills.jsonl')
    signals = _load_jsonl(source_artifact / 'SIGNALS.jsonl')

    fill_keys = {_key(row) for row in fills}
    action_keys = {_key(row) for row in actions}
    observed_keys = {
        _key(row) for row in signals
        if row.get('receipt_ok') is True
        and row.get('target_fill_reconciled') is True
    }
    decoded, decode_errors = _decode_source_orders(source_artifact, artifact)
    decoded_keys = set(decoded)
    fill_by_key = {_key(row): row for row in fills}
    unfilled_keys = {_key(row) for row in unfilled}
    checks: dict[str, bool] = {}

    def check(name: str, condition: Any) -> None:
        checks[name] = checks.get(name, True) and bool(condition)

    check('source_fill_keys_unique', len(fill_keys) == len(fills))
    check('action_keys_unique', len(action_keys) == len(actions))
    check('action_keys_equal_source_fill_keys', action_keys == fill_keys)
    check('all_fill_keys_decoded', fill_keys.issubset(decoded_keys))
    check('no_decode_errors', not decode_errors)
    check('unfilled_attempts_excluded', not bool(fill_keys & unfilled_keys))
    check('unfilled_count_matches_export', len(unfilled) == len(unfilled_keys))

    action_causal_order = sorted(actions, key=lambda row: (
        int(row.get('block_number') or 0),
        int(row.get('tx_index') or 0),
        int(row.get('log_index') or 0),
        str(row.get('order_hash') or '')))
    check('actions_causal_order', actions == action_causal_order)
    for row in actions:
        key = _key(row)
        decoded_row = decoded.get(key) or {}
        fill = fill_by_key.get(key) or {}
        check('decoded_fill_amount_match', (
            int(fill.get('maker_amount') or 0)
            == int(decoded_row.get('fill_amount') or 0)
            == int(row.get('fill_amount') or 0)))
        check('decoded_identity_match', (
            str(row.get('token') or '') == str(decoded_row.get('token') or '')
            and str(row.get('role') or '') == str(decoded_row.get('role') or '')))
        check('observed_flag_match', bool(row.get('observed')) == (key in observed_keys))
        check('fill_size_positive', float(row.get('fill_shares') or 0) > 0)
        check('fill_cash_nonnegative', float(row.get('fill_cash') or 0) >= 0)
        check('block_timestamp_present', row.get('block_timestamp') is not None)

    check('order_export_unique', len(orders) == len({
        str(row.get('order_hash') or '').lower() for row in orders}))
    recomputed_coverage = _coverage(actions, source_fill_rows=len(fills))
    check('unique_order_count', len(orders) == recomputed_coverage['unique_orders'])
    check('summary_fill_rows', (
        int(summary['coverage']['events']['all'])
        == recomputed_coverage['action_rows']))
    check('summary_observed_rows', (
        int(summary['coverage']['events']['observed'])
        == recomputed_coverage['observed_fill_rows']))
    check('summary_order_count', (
        int(summary['coverage']['orders']['all'])
        == recomputed_coverage['unique_orders']))
    check('summary_condition_count', (
        int(summary['coverage']['conditions']['full_conditions'])
        == recomputed_coverage['conditions']))
    check('summary_pair_count', (
        int(summary['coverage']['conditions']['full_both_legs'])
        == recomputed_coverage['full_two_leg_conditions']))
    check('bias_pair_count', (
        int(bias['conditions']['full_both_observed_both'])
        == recomputed_coverage['full_two_leg_observed_both']))

    full_ledger = _recompute_ledger(actions)
    observed_ledger = _recompute_ledger(
        [row for row in actions if row.get('observed')])
    actual_ledger = {
        str(row.get('condition') or '').lower(): row for row in ledger_rows}
    actual_observed = {
        str(row.get('condition') or '').lower(): row for row in observed_ledger_rows}
    check('condition_ledger_keys', set(actual_ledger) == set(full_ledger))
    check('observed_ledger_keys', set(actual_observed) == set(observed_ledger))
    for key, expected in full_ledger.items():
        actual = actual_ledger.get(key) or {}
        check('condition_ledger_matches', (
            _close(actual.get('paired_shares'), expected.get('paired_shares'))
            and _close(actual.get('pair_cost'), expected.get('pair_cost'))
            and _close(actual.get('pair_lock'), expected.get('pair_lock'))
            and int(actual.get('fills') or 0) == int(expected.get('fills') or 0)))
    for key, expected in observed_ledger.items():
        actual = actual_observed.get(key) or {}
        check('observed_ledger_matches', (
            _close(actual.get('paired_shares'), expected.get('paired_shares'))
            and _close(actual.get('pair_cost'), expected.get('pair_cost'))
            and _close(actual.get('pair_lock'), expected.get('pair_lock'))))

    source_hash_failures = []
    for row in source_audit.get('source_files') or []:
        path = Path(row.get('path') or '')
        if not path.is_file() or _sha256(path) != row.get('sha256'):
            source_hash_failures.append(str(path))
    for row in source_audit.get('inputs') or []:
        path = Path(row.get('path') or '')
        if path.is_file() and _sha256(path) != row.get('sha256'):
            source_hash_failures.append(str(path))
    check('source_hashes_valid', not source_hash_failures)
    check('no_submission', (
        int(source_audit.get('orders_submitted') or 0) == 0
        and int(source_audit.get('live_account_orders_signed') or 0) == 0
        and int(summary.get('production') == 'NO-GO') == 1))

    failed = sorted(name for name, passed in checks.items() if not passed)
    result = {
        'kind': KIND,
        'audited_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'artifact_dir': str(artifact),
        'source_artifact': str(source_artifact),
        'ok': not failed,
        'failed_checks': failed,
        'checks': checks,
        'recomputed': recomputed_coverage,
        'source': {
            'decode_errors': decode_errors,
            'decoded_target_orders': len(decoded),
            'source_hash_failures': source_hash_failures,
            'unfilled_orders': len(unfilled),
        },
    }
    destination = Path(output) if output is not None else artifact / 'AUDIT.json'
    destination.write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return result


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
