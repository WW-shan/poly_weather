#!/usr/bin/env python3
"""Audit authoritative per-market trade coverage without cutoff mixing.

The sweeper records one coverage receipt per market per cycle.  A valid
coverage baseline is a complete cycle whose receipts cover the exact current
universe and all share that cycle's cutoff.  Realtime rows are expected in the
authoritative tape only when both their execution time and recorder ingestion
time are no later than the corresponding market receipt's fetch completion.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Iterable

MARKET_RECEIPT = 'poly_weather.gt_market_coverage_v1'
CYCLE_RECEIPT = 'poly_weather.gt_cycle_coverage_v1'


def _canonical_json_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def _condition(value: Any) -> str:
    return str(value or '').strip().lower()


def _int_epoch(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number > 0 else None


def _nonnegative_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number >= 0 else None


def _finite(value: Any, *, lo: float | None = None,
            hi: float | None = None) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    if lo is not None and number < lo:
        return None
    if hi is not None and number > hi:
        return None
    return number


def _canonical_key(row: dict[str, Any]) -> tuple[Any, ...] | None:
    ts = _int_epoch(row.get('ts'))
    cond = _condition(row.get('cond') or row.get('condition_id')
                      or row.get('conditionId'))
    asset = str(row.get('asset') or row.get('token') or '')
    price = _finite(row.get('price'), lo=0.0, hi=1.0)
    size = _finite(row.get('size'), lo=0.0)
    side = str(row.get('side') or '').upper()
    wallet = str(row.get('wallet') or row.get('proxyWallet')
                 or row.get('proxy_wallet') or '').lower()
    if (ts is None or not cond or not asset or price is None
            or size is None or size <= 0.0 or side not in ('BUY', 'SELL')):
        return None
    tx = str(row.get('transactionHash') or row.get('transaction_hash')
             or '').lower()
    order = str(row.get('orderHash') or row.get('order_hash') or '').lower()
    log_index = row.get('logIndex', row.get('log_index'))
    return ts, cond, asset, price, size, side, wallet, tx, order, log_index


def _read_jsonl(path: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    with path.open('rb') as fh:
        for line_number, raw in enumerate(fh, 1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f'{path}:{line_number}: malformed JSON: {exc}') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{line_number}: row is not an object')
            yield line_number, row


def _load_universe(path: Path) -> tuple[list[str], list[str]]:
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, list):
        raise ValueError('universe must be a JSON list')
    conditions: list[str] = []
    issues: list[str] = []
    for index, row in enumerate(payload):
        if not isinstance(row, dict):
            issues.append(f'universe row {index} is not an object')
            continue
        cond = _condition(row.get('conditionId') or row.get('condition_id'))
        if not cond:
            issues.append(f'universe row {index} lacks conditionId')
            continue
        conditions.append(cond)
    counts = collections.Counter(conditions)
    duplicates = sorted(cond for cond, count in counts.items() if count > 1)
    if duplicates:
        issues.append(f'duplicate universe conditions: {duplicates[:20]}')
    return sorted(counts), issues


def _group_key(row: dict[str, Any]) -> tuple[str, int] | None:
    run_id = str(row.get('run_id') or '')
    cycle = _int_epoch(row.get('cycle'))
    if not run_id or cycle is None:
        return None
    return run_id, cycle


def _cycle_universe(summary: dict[str, Any],
                    fallback: set[str]) -> tuple[
                        set[str], bool, dict[str, Any] | None, list[str]]:
    """Resolve the universe frozen into a cycle instead of a later file."""
    path_value = summary.get('universe_snapshot_path')
    expected_sha = summary.get('universe_sha256')
    if path_value is None and expected_sha is None:
        return fallback, True, None, []
    issues: list[str] = []
    if not isinstance(path_value, str) or not path_value:
        issues.append('cycle universe snapshot path is missing')
    if not isinstance(expected_sha, str) or len(expected_sha) != 64:
        issues.append('cycle universe snapshot sha256 is invalid')
    if issues:
        return set(), False, None, issues
    path = Path(path_value)
    try:
        snapshot = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        return set(), False, None, [
            f'cycle universe snapshot unreadable: {path}: {exc}']
    rows = snapshot.get('rows') if isinstance(snapshot, dict) else None
    if (not isinstance(snapshot, dict)
            or snapshot.get('schema') != 'poly_weather.gt_universe_snapshot_v1'
            or not isinstance(rows, list)):
        return set(), False, None, [
            f'cycle universe snapshot schema invalid: {path}']
    actual_sha = _canonical_json_sha256(rows)
    declared_sha = snapshot.get('sha256')
    conditions = [_condition(row.get('conditionId'))
                  for row in rows if isinstance(row, dict)]
    expected = {cond for cond in conditions if cond}
    valid = (
        len(conditions) == len(rows)
        and len(expected) == len(rows)
        and actual_sha == expected_sha
        and declared_sha == expected_sha
        and summary.get('universe_conditions') == len(rows)
    )
    if not valid:
        issues.append('cycle universe snapshot identity/content mismatch')
    metadata = {
        'universe_sha256': expected_sha,
        'universe_snapshot_path': str(path),
        'universe_conditions': len(rows),
    }
    return expected, valid, metadata, issues


def _evaluate_cycle(summary: dict[str, Any],
                    receipts: list[dict[str, Any]],
                    universe: set[str]) -> dict[str, Any]:
    planned = _int_epoch(summary.get('markets_planned'))
    completed = _int_epoch(summary.get('markets_complete'))
    errors = summary.get('errors')
    receipt_conditions = [_condition(row.get('condition_id')) for row in receipts]
    receipt_set = set(receipt_conditions)
    cutoff_values = {_int_epoch(row.get('cutoff_epoch')) for row in receipts}
    summary_cutoff = _int_epoch(summary.get('cutoff_epoch'))
    cycle_universe, snapshot_valid, snapshot, snapshot_issues = _cycle_universe(
        summary, universe)
    summary_sha = summary.get('universe_sha256')
    receipt_sha_match = (
        summary_sha is None
        or all(row.get('universe_sha256') == summary_sha for row in receipts)
    )
    checks = {
        'summary_complete': summary.get('complete') is True,
        'summary_status_complete': summary.get('status') == 'complete',
        'summary_zero_errors': errors == 0,
        'summary_market_counts_match': (
            planned is not None and completed is not None and planned == completed),
        'receipt_count_matches_plan': planned is not None and len(receipts) == planned,
        'receipt_conditions_unique': len(receipt_set) == len(receipts),
        'cycle_universe_snapshot_valid': snapshot_valid,
        'receipt_universe_sha_matches_summary': receipt_sha_match,
        'receipt_universe_exact': receipt_set == cycle_universe,
        'all_receipts_complete': all(
            row.get('status') == 'complete' and row.get('error') is None
            for row in receipts),
        'all_receipts_role_classified': all(
            row.get('role_complete') is True
            and row.get('unclassified_prints') == 0
            and isinstance(row.get('taker_prints'), int)
            and not isinstance(row.get('taker_prints'), bool)
            and row.get('taker_prints') >= 0
            and isinstance(row.get('maker_prints'), int)
            and not isinstance(row.get('maker_prints'), bool)
            and row.get('maker_prints') >= 0
            for row in receipts),
        'single_cutoff': len(cutoff_values) == 1 and None not in cutoff_values,
        'receipt_cutoff_matches_summary': (
            summary_cutoff is not None and cutoff_values == {summary_cutoff}),
    }
    return {
        'summary': summary,
        'receipts': receipts,
        'checks': checks,
        'valid': bool(receipts) and all(checks.values()),
        'universe_snapshot': snapshot,
        'universe_snapshot_issues': snapshot_issues,
        'missing_conditions': sorted(cycle_universe - receipt_set),
        'extra_conditions': sorted(receipt_set - cycle_universe),
        'duplicate_receipt_conditions': sorted(
            cond for cond, count in collections.Counter(receipt_conditions).items()
            if count > 1),
    }


def _latest_summary(evaluations: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not evaluations:
        return None

    def order(item: dict[str, Any]) -> tuple[int, int]:
        summary = item['summary']
        return (_int_epoch(summary.get('finished_at_epoch')) or 0,
                _int_epoch(summary.get('cycle')) or 0)

    return max(evaluations, key=order)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f'.tmp.{os.getpid()}')
    temporary.write_text(
        json.dumps(payload, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def audit_trade_tape_coverage(*, coverage_path: str | Path,
                              gt_path: str | Path,
                              trades_path: str | Path,
                              universe_path: str | Path,
                              participants_path: str | Path | None = None,
                              allow_universe_superset: bool = False,
                              ) -> dict[str, Any]:
    coverage_path = Path(coverage_path)
    gt_path = Path(gt_path)
    trades_path = Path(trades_path)
    universe_path = Path(universe_path)
    participants_path = (Path(participants_path) if participants_path is not None
                         else gt_path)

    universe, universe_issues = _load_universe(universe_path)
    universe_set = set(universe)
    groups: dict[tuple[str, int], list[dict[str, Any]]] = collections.defaultdict(list)
    summaries: list[dict[str, Any]] = []
    coverage_issues: list[str] = []
    coverage_rows = 0
    for line_number, row in _read_jsonl(coverage_path):
        coverage_rows += 1
        schema = row.get('schema')
        if schema == CYCLE_RECEIPT:
            summaries.append(row)
        elif schema == MARKET_RECEIPT:
            key = _group_key(row)
            if key is None:
                coverage_issues.append(
                    f'coverage line {line_number} lacks run_id/cycle')
                continue
            groups[key].append(row)
        else:
            coverage_issues.append(
                f'coverage line {line_number} has unknown schema {schema!r}')

    evaluations = [
        _evaluate_cycle(summary, groups.get(_group_key(summary), []), universe_set)
        for summary in summaries
        if _group_key(summary) is not None
    ]
    valid = [item for item in evaluations if item['valid']]
    if allow_universe_superset:
        # A cycle may legitimately include conditions that were added to the
        # current universe after an L2 session froze its snapshot.  The cycle
        # is still valid for the requested subset, but the extra conditions
        # must never be counted as expected rows for this audit.
        compatible = [
            item for item in valid
            if universe_set <= {
                _condition(row.get('condition_id'))
                for row in item['receipts']
                if _condition(row.get('condition_id'))
            }
        ]
    else:
        # A complete cycle is only a valid baseline when its receipts cover
        # the exact requested universe.  Filter before selecting the newest
        # cycle: a later cycle over a narrowed universe must not mask an
        # earlier exact cycle for a frozen L2-session universe.
        compatible = [
            item for item in valid
            if universe_set == {
                _condition(row.get('condition_id'))
                for row in item['receipts']
                if _condition(row.get('condition_id'))
            }
        ]
    selected = max(
        compatible,
        key=lambda item: (
            _int_epoch(item['summary'].get('finished_at_epoch')) or 0,
            _int_epoch(item['summary'].get('cycle')) or 0,
        ),
    ) if compatible else None
    latest = _latest_summary(evaluations)

    base_checks = dict(
        universe_valid=not universe_issues,
        coverage_rows_valid=not coverage_issues,
        selected_cycle_valid=selected is not None,
        realtime_rows_valid=True,
        gt_rows_valid=True,
    )
    if selected is None:
        checks = dict(base_checks)
        if latest is not None:
            checks.update(latest['checks'])
        result = {
            'schema': 'poly_weather.trade_tape_coverage_audit_v1',
            'status': 'INCOMPLETE',
            'checks': checks,
            'universe': {
                'conditions': len(universe_set),
                'issues': universe_issues,
                'missing_conditions': (
                    latest['missing_conditions'] if latest is not None else universe),
                'extra_conditions': (
                    latest['extra_conditions'] if latest is not None else []),
                'duplicate_receipt_conditions': (
                    latest['duplicate_receipt_conditions'] if latest is not None else []),
            },
            'selected_cycle': None,
            'latest_summary': latest['summary'] if latest is not None else None,
            'coverage': {
                'coverage_rows': coverage_rows,
                'valid_complete_cycles': len(valid),
                'realtime_expected_rows': 0,
                'matched_realtime_rows': 0,
                'missing_now': 0,
                'pending_after_fetch': 0,
                'gt_rows_in_selected_scope': 0,
            },
            'missing_samples': [],
            'issues': coverage_issues,
            'generated_at_epoch': int(time.time()),
        }
        return result

    summary = selected['summary']
    receipts = selected['receipts']
    selected_receipt_set = {
        _condition(row.get('condition_id')) for row in receipts
    }
    selected_cycle_matches_current_universe = selected_receipt_set == universe_set
    selected_cycle_covers_current_universe = (
        universe_set <= selected_receipt_set)
    selected_scope_valid = bool(
        selected_cycle_matches_current_universe
        or (allow_universe_superset and selected_cycle_covers_current_universe)
    )
    scope_receipts = [
        row for row in receipts
        if _condition(row.get('condition_id')) in universe_set
    ] if allow_universe_superset and not selected_cycle_matches_current_universe else receipts
    cutoff = _int_epoch(summary.get('cutoff_epoch'))
    assert cutoff is not None
    fetched_by_condition: dict[str, int] = {}
    receipt_issues: list[str] = []
    for row in scope_receipts:
        cond = _condition(row.get('condition_id'))
        fetched = _int_epoch(row.get('fetched_at_epoch'))
        if fetched is None:
            receipt_issues.append(f'{cond}: invalid fetched_at_epoch')
            continue
        fetched_by_condition[cond] = fetched
    window_end = _int_epoch(summary.get('window_end_epoch'))
    if window_end is None:
        window_end = max(fetched_by_condition.values(), default=cutoff)
    fetched_before_window_end = sorted(
        cond for cond, fetched in fetched_by_condition.items()
        if fetched < window_end)
    role_view_full_missing_taker = sum(
        _nonnegative_int(row.get('role_view_full_missing_taker')) or 0
        for row in scope_receipts)
    role_view_full_only_makers = sum(
        _nonnegative_int(row.get('role_view_full_only_makers')) or 0
        for row in scope_receipts)

    expected: dict[tuple[Any, ...], dict[str, Any]] = {}
    expected_rows = 0
    pending_after_fetch = 0
    before_cutoff = 0
    after_market_fetch = 0
    invalid_realtime_rows = 0
    realtime_scope_rows = 0
    for _line_number, row in _read_jsonl(trades_path):
        cond = _condition(row.get('cond') or row.get('condition_id')
                          or row.get('conditionId'))
        if cond not in fetched_by_condition:
            continue
        ts = _int_epoch(row.get('ts'))
        ingest = _int_epoch(row.get('ingest_ts'))
        key = _canonical_key(row)
        if ts is None or ingest is None or key is None:
            invalid_realtime_rows += 1
            continue
        realtime_scope_rows += 1
        fetched = fetched_by_condition[cond]
        if ts < cutoff:
            before_cutoff += 1
            continue
        if ts > window_end:
            after_market_fetch += 1
            continue
        if ingest > fetched:
            pending_after_fetch += 1
            continue
        expected[key] = dict(row)
        expected_rows += 1

    participant_keys_in_scope: set[tuple[Any, ...]] = set()
    participant_role_by_key: dict[tuple[Any, ...], str] = {}
    participant_rows_in_scope = 0
    participant_maker_rows = 0
    participant_taker_rows = 0
    participant_unclassified_role_rows = 0
    participant_duplicate_expected_keys = 0
    invalid_participant_rows = 0
    expected_role_missing = 0
    for _line_number, row in _read_jsonl(participants_path):
        cond = _condition(row.get('cond') or row.get('condition_id')
                          or row.get('conditionId'))
        if cond not in fetched_by_condition:
            continue
        ts = _int_epoch(row.get('ts'))
        key = _canonical_key(row)
        if ts is None or key is None:
            invalid_participant_rows += 1
            continue
        if not (cutoff <= ts <= window_end):
            continue
        participant_rows_in_scope += 1
        already_in_scope = key in participant_keys_in_scope
        participant_keys_in_scope.add(key)
        role = row.get('marketRole')
        role_source = row.get('marketRoleSource')
        role_valid = (
            role in ('maker', 'taker')
            and role_source == 'api_taker_only_comparison')
        if role_valid:
            participant_role_by_key[key] = role
            if role == 'maker':
                participant_maker_rows += 1
            else:
                participant_taker_rows += 1
        else:
            participant_unclassified_role_rows += 1
        if key in expected:
            if already_in_scope:
                participant_duplicate_expected_keys += 1
            if not role_valid:
                expected_role_missing += 1

    missing_keys = set(expected) - participant_keys_in_scope
    missing_rows = [expected[key] for key in sorted(missing_keys, key=lambda k: (
        k[0], k[1], k[2], k[3], k[4], k[5], k[6], k[7], k[8], str(k[9])))]
    matched_expected_rows = sum(
        1 for key in expected if key in participant_keys_in_scope)

    gt_keys_in_scope: set[tuple[Any, ...]] = set()
    gt_rows_in_scope = 0
    gt_duplicate_expected_keys = 0
    invalid_gt_rows = 0
    for _line_number, row in _read_jsonl(gt_path):
        cond = _condition(row.get('cond') or row.get('condition_id')
                          or row.get('conditionId'))
        if cond not in fetched_by_condition:
            continue
        ts = _int_epoch(row.get('ts'))
        key = _canonical_key(row)
        if ts is None or key is None:
            invalid_gt_rows += 1
            continue
        if cutoff <= ts <= window_end:
            gt_rows_in_scope += 1
            if key in gt_keys_in_scope:
                gt_duplicate_expected_keys += 1
            gt_keys_in_scope.add(key)

    expected_taker_keys = {
        key for key in expected
        if participant_role_by_key.get(key) == 'taker'
    }
    missing_taker_keys = expected_taker_keys - gt_keys_in_scope

    checks = dict(base_checks)
    checks.update(selected['checks'])
    checks.update({
        'selected_cycle_matches_current_universe': (
            selected_scope_valid),
        'selected_cycle_covers_current_universe': (
            selected_cycle_covers_current_universe),
        'receipts_have_fetch_completion_time': not receipt_issues,
        'all_receipts_fetched_after_window_end': not fetched_before_window_end,
        'all_expected_realtime_rows_present': not missing_rows,
        'expected_gt_rows_role_classified': expected_role_missing == 0,
        'all_taker_rows_present_in_canonical_gt': not missing_taker_keys,
        'realtime_rows_valid': invalid_realtime_rows == 0,
        'participant_rows_valid': invalid_participant_rows == 0,
        'gt_rows_valid': invalid_gt_rows == 0,
        'no_duplicate_expected_participant_keys': (
            participant_duplicate_expected_keys == 0),
    })
    issues = list(universe_issues) + list(coverage_issues) + receipt_issues
    if allow_universe_superset and not selected_cycle_matches_current_universe:
        issues.append(
            'selected cycle is a verified superset; extra conditions are excluded')
    evidence_failure = bool(
        missing_rows or expected_role_missing or missing_taker_keys)
    status = 'PASS' if all(checks.values()) else (
        'FAIL' if evidence_failure else 'INCOMPLETE')
    return {
        'schema': 'poly_weather.trade_tape_coverage_audit_v1',
        'status': status,
        'checks': checks,
        'universe': {
            'conditions': len(universe_set),
            'issues': universe_issues,
            'missing_conditions': [],
            'extra_conditions': (
                sorted(selected_receipt_set - universe_set)
                if allow_universe_superset and not selected_cycle_matches_current_universe
                else []),
            'duplicate_receipt_conditions': [],
        },
        'selected_cycle': {
            'run_id': summary.get('run_id'),
            'cycle': summary.get('cycle'),
            'cutoff_epoch': cutoff,
            'window_end_epoch': window_end,
            'finished_at_epoch': _int_epoch(summary.get('finished_at_epoch')),
            'markets_planned': summary.get('markets_planned'),
            'markets_complete': summary.get('markets_complete'),
            'errors': summary.get('errors'),
            'universe_sha256': summary.get('universe_sha256'),
            'universe_snapshot_path': summary.get('universe_snapshot_path'),
            'universe_conditions': summary.get('universe_conditions'),
            'role_view_full_missing_taker': role_view_full_missing_taker,
            'role_view_full_only_makers': role_view_full_only_makers,
        },
        'latest_summary': latest['summary'] if latest is not None else summary,
        'coverage': {
            'coverage_rows': coverage_rows,
            'valid_complete_cycles': len(valid),
            'selected_cycle_universe_sha256': summary.get('universe_sha256'),
            'selected_cycle_matches_current_universe': (
                selected_scope_valid),
            'selected_cycle_exactly_matches_current_universe': (
                selected_cycle_matches_current_universe),
            'selected_cycle_covers_current_universe': (
                selected_cycle_covers_current_universe),
            'realtime_scope_rows': realtime_scope_rows,
            'realtime_expected_rows': expected_rows,
            'matched_realtime_rows': matched_expected_rows,
            'missing_now': len(missing_rows),
            'pending_after_fetch': pending_after_fetch,
            'realtime_after_market_fetch': after_market_fetch,
            'realtime_before_cutoff': before_cutoff,
            'realtime_invalid_rows': invalid_realtime_rows,
            'role_view_full_missing_taker': role_view_full_missing_taker,
            'role_view_full_only_makers': role_view_full_only_makers,
            'participant_rows_in_selected_scope': participant_rows_in_scope,
            'participant_unique_keys_in_selected_scope': len(
                participant_keys_in_scope),
            'participant_maker_rows': participant_maker_rows,
            'participant_taker_rows': participant_taker_rows,
            'participant_unclassified_role_rows': (
                participant_unclassified_role_rows),
            'participant_expected_role_missing': expected_role_missing,
            'gt_rows_in_selected_scope': gt_rows_in_scope,
            'gt_unique_keys_in_selected_scope': len(gt_keys_in_scope),
            'gt_taker_rows_expected': len(expected_taker_keys),
            'gt_taker_rows_missing': len(missing_taker_keys),
            'gt_duplicate_expected_keys': gt_duplicate_expected_keys,
            'gt_invalid_rows': invalid_gt_rows,
            # Backward-compatible aliases used by earlier audit receipts.
            'gt_maker_rows': participant_maker_rows,
            'gt_taker_rows': participant_taker_rows,
            'gt_unclassified_role_rows': participant_unclassified_role_rows,
            'gt_expected_role_missing': expected_role_missing,
        },
        'missing_samples': missing_rows[:100],
        'issues': issues,
        'generated_at_epoch': int(time.time()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--coverage', default='data/tape/gt_coverage.jsonl')
    parser.add_argument('--gt', default='data/tape/gt.jsonl')
    parser.add_argument('--trades', default='data/tape/trades.jsonl')
    parser.add_argument('--participants',
                        default='data/tape/gt_participants.jsonl')
    parser.add_argument('--universe', default='data/tape/universe.json')
    parser.add_argument('--allow-universe-superset', action='store_true')
    parser.add_argument('--json')
    args = parser.parse_args()
    result = audit_trade_tape_coverage(
        coverage_path=args.coverage,
        gt_path=args.gt,
        trades_path=args.trades,
        universe_path=args.universe,
        participants_path=args.participants,
        allow_universe_superset=args.allow_universe_superset,
    )
    if args.json:
        _atomic_write_json(Path(args.json), result)
    print(json.dumps({
        'status': result['status'],
        'selected_cycle': result['selected_cycle'],
        'coverage': result['coverage'],
        'checks': result['checks'],
        'missing_samples': result['missing_samples'][:10],
    }, sort_keys=True, indent=2))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
