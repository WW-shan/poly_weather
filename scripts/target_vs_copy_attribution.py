#!/usr/bin/env python3
"""Stage AC: separate target-selection loss from copy execution loss.

This is a post-hoc diagnostic.  It does not add a gate, search a parameter, or
authorize production.  See STAGE_AC_TARGET_VS_COPY_ATTRIBUTION_PROTOCOL.md.
"""
from __future__ import annotations

import collections
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_fill_copy_backtest as tfc


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _concentration(event_values: dict[str, float]) -> dict[str, Any]:
    values = [float(value) for value in event_values.values()]
    positive = sorted((max(0.0, value) for value in values), reverse=True)
    total = sum(values)
    positive_total = sum(positive)
    return {
        'events': len(values),
        'positive_events': sum(1 for value in values if value > 0),
        'negative_events': sum(1 for value in values if value < 0),
        'zero_events': sum(1 for value in values if value == 0),
        'top1_event_share': (
            positive[0] / positive_total if positive_total > 0 else None),
        'top5_event_share': (
            sum(positive[:5]) / positive_total if positive_total > 0 else None),
        'leave_top1_net': total - (positive[0] if positive else 0.0),
        'leave_top5_net': total - sum(positive[:5]),
    }


def _bootstrap_total_ci(
    values: Iterable[float], *, n: int = 2000, seed: int = 20261104
) -> list[float] | None:
    numbers = [float(value) for value in values if _finite(value) is not None]
    if not numbers:
        return None
    rng = random.Random(int(seed))
    totals = []
    for _ in range(int(n)):
        sample = [numbers[rng.randrange(len(numbers))] for _ in numbers]
        totals.append(sum(sample))
    totals.sort()
    return [tfc._pct(totals, 0.025), tfc._pct(totals, 0.975)]


def _event_net_values(rows: Sequence[dict[str, Any]], field: str) -> list[float]:
    by_event: dict[str, float] = collections.defaultdict(float)
    for row in rows:
        by_event[str(row.get('event') or '')] += float(row[field])
    return list(by_event.values())


def target_aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate actual target-order economics without double counting."""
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
    resolved_pnl = sum(float(row['pnl']) for row in resolved)
    event_net: dict[str, float] = collections.defaultdict(float)
    for row in rows:
        event_net[str(row['event'])] += float(row['net_worst'])
    concentration = _concentration(event_net)
    return {
        'orders': len(rows),
        'events': len(events),
        'conditions': len(conditions),
        'resolved_orders': len(resolved),
        'unresolved_orders': len(rows) - len(resolved),
        'resolved_events': len(resolved_events),
        'resolved_conditions': len(resolved_conditions),
        'coverage': (
            len(resolved_conditions) / len(conditions) if conditions else None),
        'shares': shares,
        'cost': cost,
        'fee': fee,
        'payout': payout,
        'net_worst': net,
        'net_best': net_best,
        'unit_edge_worst': net / shares if shares > 0 else None,
        'resolved_shares': resolved_shares,
        'resolved_pnl': resolved_pnl,
        'resolved_unit': resolved_pnl / resolved_shares if resolved_shares > 0 else None,
        'bootstrap_95_event_mean_net': tfc._bootstrap_ci(event_net.values()),
        'bootstrap_95_total_net_worst': _bootstrap_total_ci(event_net.values()),
        **concentration,
    }


def project_target_row(row: dict[str, Any]) -> dict[str, Any]:
    """Keep Stage AC fields; do not expose missing inventory as numeric zero."""
    fields = (
        'signal_index', 'event', 'cond', 'signal_date', 'event_date',
        'side', 'signal_price', 'target_size', 'target_shares',
        'target_cost', 'target_fee', 'target_vwap', 'payout', 'net_worst',
        'net_best', 'resolved', 'outcome_yes', 'pnl', 'source_role',
        'source_order_hashes', 'book_available', 'book_wait', 'yes_bid',
        'yes_ask', 'yes_mid', 'spread', 'yes_bid_sz', 'yes_ask_sz',
        'ask_depth_ratio', 'bid_depth_ratio', 'target_price_gap_to_ask',
        'target_price_gap_to_mid', 'target_price_gap_to_bid', 'ladder_idx',
        'ladder_size', 'ladder_position', 'distance_from_center',
        'days_to_event', 'signal_hour', 'signal_weekday', 'city',
    )
    return {key: row.get(key) for key in fields}


def classify_target_rows(
    target_rows: Sequence[dict[str, Any]],
    copy_fills: Sequence[dict[str, Any]],
    signals: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Partition target signals by causal book/fill availability."""
    if len(target_rows) != len(signals):
        raise ValueError('target_rows and signals must have equal length')
    by_index: dict[int, dict[str, Any]] = {}
    for row in target_rows:
        try:
            index = int(row['signal_index'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('target row missing signal_index') from exc
        if index < 0 or index >= len(signals):
            raise ValueError(f'target row signal_index out of range: {index}')
        if index in by_index:
            raise ValueError(f'duplicate target signal_index: {index}')
        by_index[index] = row

    filled_indices: set[int] = set()
    filled_conditions: set[str] = set()
    for fill in copy_fills:
        try:
            index = int(fill['signal_index'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('copy fill missing signal_index') from exc
        if index not in by_index:
            raise ValueError(f'copy fill signal_index has no target row: {index}')
        if not isinstance(signals[index].get('book'), dict):
            raise ValueError(f'copy fill signal_index has no causal book: {index}')
        cond = str(fill.get('cond') or '').lower()
        row_cond = str(by_index[index].get('cond') or '').lower()
        if not cond or cond != row_cond:
            raise ValueError(f'copy fill condition mismatch at signal_index {index}')
        filled_indices.add(index)
        filled_conditions.add(cond)

    matched_unfilled: list[dict[str, Any]] = []
    no_book: list[dict[str, Any]] = []
    for index, row in by_index.items():
        if isinstance(signals[index].get('book'), dict):
            if index not in filled_indices:
                matched_unfilled.append(row)
        else:
            no_book.append(row)
    filled_rows = [by_index[index] for index in sorted(filled_indices)]
    condition_rows = [
        row for row in target_rows
        if str(row.get('cond') or '').lower() in filled_conditions
    ]
    strata = {
        'FULL': target_aggregate(target_rows),
        'COPY_FILLED_REQUESTS': target_aggregate(filled_rows),
        'BOOK_MATCHED_UNFILLED': target_aggregate(matched_unfilled),
        'NO_BOOK': target_aggregate(no_book),
        'UNFILLED': target_aggregate(matched_unfilled + no_book),
        'COPY_FILLED_CONDITIONS': target_aggregate(condition_rows),
    }
    partition = filled_indices | {
        int(row['signal_index']) for row in matched_unfilled + no_book
    }
    disjoint = (
        not (filled_indices & {int(row['signal_index']) for row in matched_unfilled})
        and not (filled_indices & {int(row['signal_index']) for row in no_book})
        and not ({int(row['signal_index']) for row in matched_unfilled}
                 & {int(row['signal_index']) for row in no_book})
    )
    shares_reconcile = math.isclose(
        sum(strata[key]['shares'] for key in (
            'COPY_FILLED_REQUESTS', 'BOOK_MATCHED_UNFILLED', 'NO_BOOK')),
        strata['FULL']['shares'], rel_tol=1e-9, abs_tol=1e-7)
    net_reconcile = math.isclose(
        sum(strata[key]['net_worst'] for key in (
            'COPY_FILLED_REQUESTS', 'BOOK_MATCHED_UNFILLED', 'NO_BOOK')),
        strata['FULL']['net_worst'], rel_tol=1e-9, abs_tol=1e-7)
    return {
        'strata': strata,
        'copy_filled_request_indices': sorted(filled_indices),
        'copy_filled_conditions': sorted(filled_conditions),
        'partition_reconciles': (
            partition == set(range(len(signals))) and disjoint
            and shares_reconcile and net_reconcile),
    }


def decompose_target_copy_gap(
    *,
    target_full: dict[str, Any],
    target_copy_filled: dict[str, Any],
    counterfactual: dict[str, Any],
    copy_summary: dict[str, Any],
) -> dict[str, Any]:
    """Decompose copy-minus-full-target net into exact additive components."""
    full_net = float(target_full['net_worst'])
    filled_net = float(target_copy_filled['net_worst'])
    counterfactual_net = float(counterfactual['target_price_net_worst'])
    copy_net = float(copy_summary['net_worst'])
    selection_gap = filled_net - full_net
    share_composition_gap = counterfactual_net - filled_net
    execution_gap = copy_net - counterfactual_net
    total = copy_net - full_net
    return {
        'selection_gap': selection_gap,
        'share_composition_gap': share_composition_gap,
        'execution_gap': execution_gap,
        'copy_minus_target_full': total,
        'reconciliation_residual': total - (
            selection_gap + share_composition_gap + execution_gap),
    }


def build_copy_fills(
    signals: Sequence[dict[str, Any]],
    event_results: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Map event-local simulator fill indices back to global signal indices."""
    by_event: dict[str, list[tuple[int, dict[str, Any]]]] = collections.defaultdict(list)
    for index, signal in enumerate(signals):
        by_event[str(signal['event'])].append((index, signal))

    out: list[dict[str, Any]] = []
    for result in event_results:
        event = str(result.get('event'))
        event_signals = by_event.get(event)
        if not event_signals:
            if result.get('fills_detail'):
                raise ValueError(f'fills for unknown event: {event}')
            continue
        for fill in result.get('fills_detail') or []:
            try:
                request_index = int(fill['request_index'])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f'{event}: invalid request_index') from exc
            if request_index < 0 or request_index >= len(event_signals):
                raise ValueError(f'{event}: request_index out of range')
            global_index, signal = event_signals[request_index]
            cond = str(fill.get('cond') or '').lower()
            expected_cond = str(signal.get('cond') or '').lower()
            if not cond or cond != expected_cond:
                raise ValueError(f'{event}: copy fill condition mismatch')
            side = str(fill.get('side') or '').lower()
            if side != str(signal.get('side') or '').lower():
                raise ValueError(f'{event}: copy fill side mismatch')
            size = _finite(fill.get('size'))
            copy_price = _finite(fill.get('price'))
            fill_ts = _finite(fill.get('ts'))
            target_size = _finite(signal.get('target_size'))
            exec_ts = _finite(signal.get('exec_ts'))
            book_ts = _finite(signal.get('book_ts'))
            if size is None or size <= 0:
                raise ValueError(f'{event}: invalid copy fill size')
            if target_size is None or size > target_size + 1e-9:
                raise ValueError(f'{event}: copy fill exceeds target size')
            if copy_price is None or not 0 <= copy_price <= 1:
                raise ValueError(f'{event}: invalid copy fill price')
            if fill_ts is None or exec_ts is None or book_ts is None:
                raise ValueError(f'{event}: copy fill missing causal timestamps')
            if fill_ts < exec_ts - 1e-9 or fill_ts < book_ts - 1e-9:
                raise ValueError(f'{event}: copy fill is not causal')
            outcome_yes = fill.get('outcome_yes')
            payout_unit = fill.get('payout_unit')
            if (outcome_yes is None) != (payout_unit is None):
                raise ValueError(f'{event}: inconsistent fill resolution fields')
            resolved = payout_unit is not None
            if resolved and _finite(payout_unit) not in (0.0, 1.0):
                raise ValueError(f'{event}: invalid payout_unit')
            out.append({
                'signal_index': global_index,
                'request_index': request_index,
                'event': event,
                'cond': cond,
                'side': side,
                'signal_date': signal.get('_signal_date'),
                'event_date': signal.get('_event_date'),
                'signal_ts': _finite(signal.get('signal_ts')),
                'exec_ts': exec_ts,
                'book_ts': book_ts,
                'fill_ts': fill_ts,
                'size': size,
                'copy_price': copy_price,
                'copy_cost': size * copy_price,
                'target_size': target_size,
                'resolved': resolved,
                'outcome_yes': outcome_yes,
                'payout_unit': None if payout_unit is None else float(payout_unit),
                'copy_fee': 0.0,
            })
    out.sort(key=lambda row: (
        int(row['signal_index']), float(row['fill_ts']), float(row['copy_price'])))
    return out


def copy_fill_counterfactual(
    copy_fills: Sequence[dict[str, Any]],
    signals: Sequence[dict[str, Any]],
    economics: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Price each copy fill at its target signal VWAP and actual fee rate."""
    if len(signals) != len(economics):
        raise ValueError('signals and economics must have equal length')
    rows: list[dict[str, Any]] = []
    for fill in copy_fills:
        try:
            index = int(fill['signal_index'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('copy fill missing signal_index') from exc
        if index < 0 or index >= len(signals):
            raise ValueError(f'copy fill signal_index out of range: {index}')
        target_price = _finite(signals[index].get('signal_price'))
        target_shares = _finite(economics[index].get('target_shares'))
        target_fee = _finite(economics[index].get('target_fee'))
        if target_price is None or not 0 <= target_price <= 1:
            raise ValueError(f'invalid target signal price at signal_index {index}')
        if target_shares is None or target_shares <= 0:
            raise ValueError(f'invalid target shares at signal_index {index}')
        if target_fee is None or target_fee < 0:
            raise ValueError(f'invalid target fee at signal_index {index}')
        size = _finite(fill.get('size'))
        copy_price = _finite(fill.get('copy_price'))
        if size is None or size <= 0:
            raise ValueError(f'invalid copy fill size at signal_index {index}')
        if copy_price is None or not 0 <= copy_price <= 1:
            raise ValueError(f'invalid copy fill price at signal_index {index}')
        resolved = bool(fill.get('resolved'))
        raw_payout = fill.get('payout_unit')
        if resolved:
            payout_unit = _finite(raw_payout)
            if payout_unit not in (0.0, 1.0):
                raise ValueError(f'invalid payout_unit at signal_index {index}')
        else:
            if raw_payout is not None:
                raise ValueError(f'unresolved fill has payout at signal_index {index}')
            payout_unit = 0.0
        fee_per_share = target_fee / target_shares
        payout = size * payout_unit
        copy_net = payout - size * copy_price
        target_price_net = payout - size * target_price - size * fee_per_share
        price_gap_cost = size * (copy_price - target_price)
        fee_credit = size * fee_per_share
        execution_gap = copy_net - target_price_net
        reconciliation_error = execution_gap - (fee_credit - price_gap_cost)
        rows.append({
            **fill,
            'target_price': target_price,
            'target_fee_per_share': fee_per_share,
            'price_delta': copy_price - target_price,
            'payout_worst': payout,
            'copy_net_worst': copy_net,
            'target_price_net_worst': target_price_net,
            'price_gap_cost': price_gap_cost,
            'fee_credit': fee_credit,
            'execution_gap': execution_gap,
        })
    shares = sum(float(row['size']) for row in rows)
    copy_net = sum(float(row['copy_net_worst']) for row in rows)
    target_net = sum(float(row['target_price_net_worst']) for row in rows)
    price_gap = sum(float(row['price_gap_cost']) for row in rows)
    fee_credit = sum(float(row['fee_credit']) for row in rows)
    execution_gap = sum(float(row['execution_gap']) for row in rows)
    event_gap: dict[str, float] = collections.defaultdict(float)
    for row in rows:
        event_gap[str(row.get('event') or '')] += float(row['execution_gap'])
    return {
        'fills': len(rows),
        'resolved_fills': sum(bool(row.get('resolved')) for row in rows),
        'unresolved_fills': sum(not bool(row.get('resolved')) for row in rows),
        'shares': shares,
        'copy_net_worst': copy_net,
        'target_price_net_worst': target_net,
        'price_gap_cost': price_gap,
        'fee_credit': fee_credit,
        'execution_gap': execution_gap,
        'copy_unit': copy_net / shares if shares > 0 else None,
        'target_price_unit': target_net / shares if shares > 0 else None,
        'execution_gap_unit': execution_gap / shares if shares > 0 else None,
        'reconciliation_error': execution_gap - (fee_credit - price_gap),
        'bootstrap_95_event_mean_execution_gap': tfc._bootstrap_ci(event_gap.values()),
        'bootstrap_95_total_execution_gap': _bootstrap_total_ci(event_gap.values()),
        ** _concentration(event_gap),
        'fill_rows': rows,
    }


def _sha256(path: str | Path) -> str:
    import hashlib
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


def _write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def _close(left: Any, right: Any) -> bool:
    a, b = _finite(left), _finite(right)
    if a is None or b is None:
        return left == right
    return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7)


def _copy_fill_aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    converted = []
    for row in rows:
        size = float(row['size'])
        cost = float(row['copy_cost'])
        resolved = bool(row.get('resolved'))
        payout = float(row.get('payout_worst') or 0.0)
        net = float(row['copy_net_worst'])
        converted.append({
            'target_shares': size,
            'target_cost': cost,
            'target_fee': 0.0,
            'payout': payout,
            'net_worst': net,
            'net_best': net if resolved else size - cost,
            'resolved': resolved,
            'pnl': net if resolved else 0.0,
            'cond': str(row['cond']).lower(),
            'event': str(row['event']),
        })
    summary = target_aggregate(converted)
    summary['fills'] = summary['orders']
    return summary


def _by_signal_date(
    target_rows: Sequence[dict[str, Any]],
    copy_fill_rows: Sequence[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    dates = sorted({
        str(row.get('signal_date') or 'unknown')
        for row in list(target_rows) + list(copy_fill_rows)
    })
    out: dict[str, dict[str, Any]] = {}
    for date in dates:
        target = [
            row for row in target_rows
            if str(row.get('signal_date') or 'unknown') == date
        ]
        copy = [
            row for row in copy_fill_rows
            if str(row.get('signal_date') or 'unknown') == date
        ]
        if target:
            out[date] = {
                'target': target_aggregate(target),
                'copy': _copy_fill_aggregate(copy),
            }
    return out


def _compare_summary_fields(
    actual: dict[str, Any], expected: dict[str, Any], prefix: str
) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    for field in (
        'requests', 'matched_requests', 'request_coverage', 'fills',
        'buy_shares', 'buy_cost', 'net_worst', 'net_best', 'coverage',
        'unresolved_cost', 'merge_shares', 'conversion_count', 'unit_edge',
    ):
        if field in expected or field in actual:
            checks[f'{prefix}_{field}'] = _close(
                actual.get(field), expected.get(field))
    if 'verdict' in expected:
        checks[f'{prefix}_verdict'] = actual.get('verdict') == expected.get('verdict')
    return checks


def _load_sample(label: str, sample_dir: str | Path) -> dict[str, Any]:
    import target_selection_shift_diagnostics as tsd
    import target_taker_order_copy_oos as tco

    sample_dir = Path(sample_dir)
    result_path = sample_dir / 'result.json'
    audit_path = sample_dir / 'AUDIT_UNFILTERED.json'
    signals_path = sample_dir / 'selected_signals_unfiltered.jsonl'
    result_doc = json.loads(result_path.read_text(encoding='utf-8'))
    audit_doc = json.loads(audit_path.read_text(encoding='utf-8'))
    meta = result_doc.get('sample') or {}
    protocol = result_doc.get('protocol') or {}
    expected = ((result_doc.get('unfiltered') or {}).get('summary_by_fee') or {}).get('0.0000')
    expected_audit = ((audit_doc.get('recomputed') or {}).get('0.0000'))
    if not isinstance(expected, dict) or not isinstance(expected_audit, dict):
        raise ValueError(f'{label}: missing frozen fee=0 summaries')
    if not audit_doc.get('ok'):
        raise ValueError(f'{label}: Stage AA/AB audit is not ok')

    signals = _load_jsonl(signals_path)
    if not signals:
        raise ValueError(f'{label}: empty selected signal file')
    outcomes = tfc.load_outcomes(meta['settled_path'])
    attached = tfc.load_book_at_requests(
        signals,
        meta['books_path'],
        meta['empty_books_path'],
        max_age=float(protocol['max_book_age_seconds']),
        selection='first_after',
        max_wait=float(protocol['max_book_wait_seconds']),
    )
    if len(attached) != len(signals):
        raise ValueError(f'{label}: causal book join changed request count')
    summary, event_results = tco.evaluate_requests(
        attached,
        markets_by_event={},
        outcomes=outcomes,
        select_only=True,
        fee_per_share=0.0,
        extra_ticks=float(protocol['extra_ticks']),
        max_slippage=protocol.get('max_slippage'),
    )
    summary['bootstrap_95_event_mean_net'] = summary.pop(
        'bootstrap_95_net', None)
    raw_copy_fills = build_copy_fills(attached, event_results)
    economics = tsd.load_target_order_economics(
        signals, meta['orders_path'], meta['fills_path'])
    features = [tsd.extract_signal_features(signal) for signal in signals]
    target_rows = tsd.build_target_signal_rows(
        signals, economics, outcomes, features)
    for index, row in enumerate(target_rows):
        row['signal_index'] = index
        row['source_role'] = str(signals[index].get('source_role') or '')
        row['source_order_hashes'] = list(
            signals[index].get('source_order_hashes') or [])
        row['book_available'] = isinstance(attached[index].get('book'), dict)
        row['book_wait'] = _finite(attached[index].get('book_wait'))
    counterfactual = copy_fill_counterfactual(raw_copy_fills, attached, economics)
    copy_fill_rows = counterfactual.pop('fill_rows')
    summary['bootstrap_95_total_net_worst'] = _bootstrap_total_ci(
        _event_net_values(copy_fill_rows, 'copy_net_worst'))
    classification = classify_target_rows(target_rows, copy_fill_rows, attached)

    checks = {
        'result_kind': result_doc.get('kind') == (
            'target_taker_order_copy_oos_v4_signal_date'),
        'result_production_no_go': result_doc.get('production') == 'NO-GO',
        'stage_ab_audit_ok': bool(audit_doc.get('ok')),
        'selected_signals_sha256': (
            audit_doc.get('selected_signals_sha256') == _sha256(signals_path)),
        'orders_sha256': _sha256(meta['orders_path']) == meta.get('orders_sha256'),
        'fills_sha256': _sha256(meta['fills_path']) == meta.get('fills_sha256'),
        'settled_sha256': _sha256(meta['settled_path']) == meta.get('settled_sha256'),
        'selected_count_matches_result': int(expected.get('requests') or 0) == len(signals),
        'selected_count_matches_audit': int(
            audit_doc.get('selected_requests') or 0) == len(signals),
        'copy_fill_count_matches_summary': len(raw_copy_fills) == int(
            summary.get('fills') or 0),
        'copy_shares_match_fills': _close(
            sum(float(row['size']) for row in raw_copy_fills),
            summary.get('buy_shares')),
        'copy_cost_match_fills': _close(
            sum(float(row['copy_cost']) for row in raw_copy_fills),
            summary.get('buy_cost')),
        'counterfactual_copy_net_matches_summary': _close(
            counterfactual['copy_net_worst'], summary.get('net_worst')),
        'counterfactual_shares_match_summary': _close(
            counterfactual['shares'], summary.get('buy_shares')),
        'counterfactual_reconciles': _close(
            counterfactual['reconciliation_error'], 0.0),
        'no_merge_or_conversion': (
            _close(summary.get('merge_shares'), 0.0)
            and int(summary.get('conversion_count') or 0) == 0),
        'effective_outcomes_sha256': (
            tco.effective_outcomes_sha256(outcomes, event_results)
            == (result_doc.get('unfiltered') or {}).get('effective_outcomes_sha256')),
        'target_partition_reconciles': bool(
            classification['partition_reconciles']),
        'all_copy_fills_causal': all(
            row['fill_ts'] >= row['exec_ts'] - 1e-9
            and row['fill_ts'] >= row['book_ts'] - 1e-9
            for row in raw_copy_fills),
        'all_signals_frozen': all(
            str(row.get('source_role') or '').lower() == 'taker'
            and str(row.get('side') or '').lower() == 'yes'
            and (_finite(row.get('signal_price')) is not None)
            and 0 < float(row['signal_price']) < 0.30
            for row in signals),
    }
    checks.update(_compare_summary_fields(summary, expected, 'result'))
    checks.update(_compare_summary_fields(summary, expected_audit, 'audit'))
    checks['all_checks_pass'] = all(checks.values())
    if not checks['all_checks_pass']:
        raise RuntimeError(f'{label}: Stage AC source checks failed: {checks}')

    target_full = classification['strata']['FULL']
    target_filled = classification['strata']['COPY_FILLED_REQUESTS']
    decomposition = decompose_target_copy_gap(
        target_full=target_full,
        target_copy_filled=target_filled,
        counterfactual=counterfactual,
        copy_summary=summary,
    )
    dailies = _by_signal_date(target_rows, copy_fill_rows)
    source = {
        'sample_dir': str(sample_dir),
        'result': str(result_path),
        'result_sha256': _sha256(result_path),
        'audit': str(audit_path),
        'audit_sha256': _sha256(audit_path),
        'signals': str(signals_path),
        'signals_sha256': _sha256(signals_path),
        'orders': meta['orders_path'],
        'orders_sha256': meta['orders_sha256'],
        'fills': meta['fills_path'],
        'fills_sha256': meta['fills_sha256'],
        'outcomes': meta['settled_path'],
        'outcomes_sha256': meta['settled_sha256'],
    }
    return {
        'label': label,
        'start_date': meta['start_date'],
        'end_date': meta['end_date'],
        'signals': len(signals),
        'target_full': target_full,
        'target_strata': classification['strata'],
        'copy_filled_request_indices': classification['copy_filled_request_indices'],
        'copy_filled_conditions': classification['copy_filled_conditions'],
        'copy': summary,
        'copy_fill_counterfactual': counterfactual,
        'decomposition': decomposition,
        'copy_to_target_share_ratio': (
            float(summary.get('buy_shares') or 0.0) / target_full['shares']
            if target_full['shares'] > 0 else None),
        'by_signal_date': dailies,
        'checks': checks,
        'source': source,
        'target_rows': target_rows,
        'copy_fill_rows': copy_fill_rows,
    }


def _money(value: Any) -> str:
    return 'n/a' if value is None else f'{float(value):+.2f}'


def _pct(value: Any) -> str:
    return 'n/a' if value is None else f'{100 * float(value):.2f}%'


def _c_per_share(value: Any) -> str:
    return 'n/a' if value is None else f'{100 * float(value):+.2f}c'


def _render_readme(result: dict[str, Any]) -> str:
    early = result['samples']['early']
    late = result['samples']['late']
    lines = [
        '# Stage AC — Target-vs-Copy Attribution',
        '',
        '- **Status:** `POST_HOC_DIAGNOSTIC_ONLY`; production **NO-GO**.',
        '- **Promotion authority:** none. This is not a preregistered forward result.',
        '- **Protocol:** `STAGE_AC_TARGET_VS_COPY_ATTRIBUTION_PROTOCOL.md`.',
        '- **Reproducer:** `scripts/target_vs_copy_attribution.py`.',
        '- **Audit:** `scripts/audit_target_vs_copy_attribution.py`.',
        '',
        '## Exact decomposition',
        '',
        '| window | target full | target on copy-filled requests | same-fill target-price | copy | selection gap | share-composition gap | execution gap | copy-minus-target |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for sample in (early, late):
        full = sample['target_full']
        filled = sample['target_strata']['COPY_FILLED_REQUESTS']
        ctr = sample['copy_fill_counterfactual']
        copy = sample['copy']
        dec = sample['decomposition']
        lines.append(
            f"| {sample['label']} | {_money(full['net_worst'])} / {_c_per_share(full['unit_edge_worst'])} | "
            f"{_money(filled['net_worst'])} / {_c_per_share(filled['unit_edge_worst'])} | "
            f"{_money(ctr['target_price_net_worst'])} / {_c_per_share(ctr['target_price_unit'])} | "
            f"{_money(copy['net_worst'])} / {_c_per_share(copy['unit_edge'])} | "
            f"{_money(dec['selection_gap'])} | {_money(dec['share_composition_gap'])} | "
            f"{_money(dec['execution_gap'])} | {_money(dec['copy_minus_target_full'])} |")
    lines.extend([
        '',
        'The decomposition is exact:',
        '',
        '```text',
        'copy - target_full =',
        '  (target_on_copy_filled_requests - target_full)',
        '+ (same_fill_target_price - target_on_copy_filled_requests)',
        '+ (copy - same_fill_target_price)',
        '```',
        '',
        'The first term is target-selection/copyability selection. The second',
        'term is share/outcome composition within the copied requests. The third',
        'term is execution price plus target fee credit on the exact copy fills.',
        '',
        '## Target strata',
        '',
        '| window | stratum | orders | shares | net worst | unit | coverage |',
        '|---|---|---:|---:|---:|---:|---:|',
    ])
    for sample in (early, late):
        for name in (
            'FULL', 'COPY_FILLED_REQUESTS', 'BOOK_MATCHED_UNFILLED',
            'NO_BOOK', 'UNFILLED', 'COPY_FILLED_CONDITIONS',
        ):
            row = sample['target_strata'][name]
            lines.append(
                f"| {sample['label']} | `{name}` | {row['orders']} | "
                f"{row['shares']:.2f} | {_money(row['net_worst'])} | "
                f"{_c_per_share(row['unit_edge_worst'])} | {_pct(row['coverage'])} |")
    lines.extend([
        '',
        '## Copy coverage and execution',
        '',
        '| window | requests | matched requests | request coverage | fills | copy shares | copy / target shares | unresolved cost | copy coverage |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ])
    for sample in (early, late):
        row = sample['copy']
        lines.append(
            f"| {sample['label']} | {row['requests']} | {row['matched_requests']} | "
            f"{_pct(row['request_coverage'])} | {row['fills']} | {row['buy_shares']:.2f} | "
            f"{_pct(sample['copy_to_target_share_ratio'])} | {_money(row['unresolved_cost'])} | "
            f"{_pct(row['coverage'])} |")
    lines.extend([
        '',
        '## Daily decomposition',
        '',
        '| window | signal date | target net | copy net | target shares | copy shares |',
        '|---|---:|---:|---:|---:|---:|',
    ])
    for sample in (early, late):
        for date, row in sample['by_signal_date'].items():
            lines.append(
                f"| {sample['label']} | {date} | {_money(row['target']['net_worst'])} | "
                f"{_money(row['copy']['net_worst'])} | {row['target']['shares']:.2f} | "
                f"{row['copy']['shares']:.2f} |")
    lines.extend([
        '',
        '## Interpretation',
        '',
        '- The early window is not a target-loss window: target full economics are',
        '  positive, but the target signals that produce copy fills are negative',
        '  before copy execution. The dominant gap is copyability/selection.',
        '- The exact-fill execution gap is small and stable in both windows; it',
        '  does not explain the early sign reversal.',
        '- The late copyable subset is positive for both target and copy, so the',
        '  late result is not a stable every-window replication.',
        '- A strategy must predict or improve the target-owned fill/copyability',
        '  selection before execution research can be the next bottleneck.',
        '- No threshold, subset, or price bin is promoted. Production remains',
        '  **NO-GO / no real money / no leverage**.',
        '',
        '## Inputs and checks',
        '',
        f"- all source checks: **{result['checks']['all_checks_pass']}**",
        f"- early source checks: **{early['checks']['all_checks_pass']}**",
        f"- late source checks: **{late['checks']['all_checks_pass']}**",
        f"- early/late stratum partitions: **{early['target_strata']['FULL']['orders']} / "
        f"{late['target_strata']['FULL']['orders']}** target signals",
        '- MERGE/CONVERSION: disabled in copy; no merge or conversion evidence is',
        '  used as alpha.',
    ])
    return '\n'.join(lines) + '\n'


def _render_runbook() -> str:
    return '''# Stage AC runbook

```bash
python3 scripts/target_vs_copy_attribution.py \\
  --out data/research/target_behavior_replication_2026-11-04/stage_ac_target_vs_copy_attribution_2026-10-14_11-03 \\
  --early-dir data/research/target_behavior_replication_2026-11-04/stage_ab_unfiltered_taker_cheap_yes_delay5_2026-10-14_10-26 \\
  --late-dir data/research/target_behavior_replication_2026-11-04/stage_aa_unfiltered_taker_cheap_yes_delay5_2026-10-27_11-03
python3 scripts/audit_target_vs_copy_attribution.py \\
  --output data/research/target_behavior_replication_2026-11-04/stage_ac_target_vs_copy_attribution_2026-10-14_11-03/AUDIT.json \\
  data/research/target_behavior_replication_2026-11-04/stage_ac_target_vs_copy_attribution_2026-10-14_11-03
```

The runner re-runs the frozen Stage AA/AB 5s copy simulation. The audit
reconstructs output aggregates from `TARGET_SIGNALS.jsonl` and
`COPY_FILLS.jsonl` and checks the frozen source files.
'''


def run(
    *,
    out_dir: str | Path,
    early: str | Path,
    late: str | Path,
) -> dict[str, Any]:
    """Run the post-hoc Stage AC attribution for the frozen two windows."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    samples = {
        'early': _load_sample('early', early),
        'late': _load_sample('late', late),
    }
    checks: dict[str, bool] = {}
    for label, sample in samples.items():
        for key, value in sample['checks'].items():
            checks[f'{label}_{key}'] = bool(value)
        checks[f'{label}_decomposition_residual'] = _close(
            sample['decomposition']['reconciliation_residual'], 0.0)
    checks['all_checks_pass'] = all(checks.values())
    if not checks['all_checks_pass']:
        raise RuntimeError(f'Stage AC checks failed: {checks}')

    public_samples = {}
    for label, sample in samples.items():
        public_samples[label] = {
            key: value for key, value in sample.items()
            if key not in {'target_rows', 'copy_fill_rows'}
        }
    result = {
        'kind': 'target_vs_copy_attribution',
        'status': 'POST_HOC_DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'protocol': {
            'path': 'data/research/target_behavior_replication_2026-11-04/'
                    'STAGE_AC_TARGET_VS_COPY_ATTRIBUTION_PROTOCOL.md',
            'promotion_authority': False,
        },
        'samples': public_samples,
        'checks': checks,
        'limitations': [
            'Stage AC is post-hoc because target economics were briefly inspected before protocol freeze.',
            'It cannot promote a strategy or substitute for a forward test.',
            'Unresolved target and copy outcomes are zero payout in worst case.',
            'No MERGE/CONVERSION alpha is assumed.',
            'No threshold, subset, or parameter search is performed.',
            'Production remains NO-GO.',
        ],
    }
    _write_json(out_dir / 'RESULT.json', result)
    _write_json(out_dir / 'SOURCE_AUDIT.json', {
        'kind': 'target_vs_copy_source_audit',
        'status': 'POST_HOC_DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'samples': {
            label: sample['source'] for label, sample in samples.items()
        },
        'checks': {
            label: sample['checks'] for label, sample in samples.items()
        },
    })
    _write_jsonl(
        out_dir / 'TARGET_SIGNALS.jsonl',
        (
            {**project_target_row(row), 'sample': label}
            for label in ('early', 'late')
            for row in samples[label]['target_rows']
        ),
    )
    _write_jsonl(
        out_dir / 'COPY_FILLS.jsonl',
        (
            {**row, 'sample': label}
            for label in ('early', 'late')
            for row in samples[label]['copy_fill_rows']
        ),
    )
    (out_dir / 'README.md').write_text(_render_readme(result), encoding='utf-8')
    (out_dir / 'RUNBOOK.md').write_text(_render_runbook(), encoding='utf-8')
    files = [
        p for p in out_dir.iterdir()
        if p.is_file() and p.name != 'SHA256SUMS'
    ]
    (out_dir / 'SHA256SUMS').write_text(
        ''.join(f'{_sha256(path)}  {path.name}\n' for path in sorted(files)),
        encoding='utf-8',
    )
    return result


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--early-dir', required=True)
    parser.add_argument('--late-dir', required=True)
    args = parser.parse_args()
    result = run(out_dir=args.out, early=args.early_dir, late=args.late_dir)
    print(json.dumps({
        'status': result['status'],
        'production': result['production'],
        'all_checks_pass': result['checks']['all_checks_pass'],
        'samples': {
            label: {
                'target_full_net': row['target_full']['net_worst'],
                'target_copy_filled_net': row['target_strata']['COPY_FILLED_REQUESTS']['net_worst'],
                'copy_net': row['copy']['net_worst'],
                'execution_gap': row['decomposition']['execution_gap'],
            }
            for label, row in result['samples'].items()
        },
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
