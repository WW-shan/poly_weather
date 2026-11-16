#!/usr/bin/env python3
"""Frozen, P&L-free evaluator for the H-073 forward behavior sample."""
from __future__ import annotations

import math
from typing import Any, Iterable

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _buy_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        if str(row.get('type') or '').upper() != 'TRADE':
            continue
        if str(row.get('side') or '').upper() != 'BUY':
            continue
        if _finite(row.get('timestamp')) is None:
            continue
        if not str(row.get('conditionId') or ''):
            continue
        out.append(row)
    return sorted(out, key=lambda row: (
        float(row['timestamp']),
        str(row.get('transactionHash') or ''),
        str(row.get('conditionId') or '').lower(),
        str(row.get('asset') or ''),
        str(row.get('size') or ''),
    ))


def _condition(row: dict[str, Any]) -> str:
    return str(row.get('conditionId') or '').lower()


def selection_metrics(rows: Iterable[dict[str, Any]], *, ladder: Iterable[str] | None,
                      first_window_seconds: float = 1_800.0) -> dict[str, Any]:
    buys = _buy_rows(rows)
    if not buys:
        raise ValueError('selection_metrics requires target BUY rows')
    first_ts = float(buys[0]['timestamp'])
    first_timestamp = {_condition(row) for row in buys
                       if float(row['timestamp']) == first_ts}
    first_30m = {_condition(row) for row in buys
                 if float(row['timestamp']) <= first_ts + float(first_window_seconds)}
    final = {_condition(row) for row in buys}
    first_seen: dict[str, float] = {}
    for row in buys:
        cond = _condition(row)
        first_seen.setdefault(cond, float(row['timestamp']))

    def set_metrics(candidate: set[str]) -> tuple[bool, float, float]:
        union = candidate | final
        overlap = candidate & final
        return (
            candidate == final,
            len(overlap) / len(union) if union else 1.0,
            len(overlap) / len(final) if final else 1.0,
        )

    exact30, iou30, coverage30 = set_metrics(first_30m)
    exact_first, iou_first, coverage_first = set_metrics(first_timestamp)
    ordered_ladder = [str(cond).lower() for cond in (ladder or [])]
    known_positions = [ordered_ladder.index(cond) for cond in final
                       if cond in ordered_ladder]
    contiguous = None
    if ordered_ladder and len(known_positions) == len(final) and known_positions:
        contiguous = max(known_positions) - min(known_positions) + 1 == len(final)
    post = [
        {
            'condition': cond,
            'first_ts': int(first_seen[cond]),
            'delay_seconds': int(first_seen[cond] - first_ts),
        }
        for cond in final - first_30m
    ]
    post.sort(key=lambda item: (item['first_ts'], item['condition']))
    return {
        'first_ts': int(first_ts),
        'final_buy_conditions': sorted(final),
        'first_30m_conditions': sorted(first_30m),
        'first_timestamp_conditions': sorted(first_timestamp),
        'exact_first30': exact30,
        'iou_first30': iou30,
        'target_coverage_first30': coverage30,
        'exact_first_timestamp': exact_first,
        'iou_first_timestamp': iou_first,
        'target_coverage_first_timestamp': coverage_first,
        'post_30m_additions': post,
        'final_k': len(final),
        'final_contiguous': contiguous,
    }


def first_leg_metrics(rows: Iterable[dict[str, Any]], *, event_end_ts: float) -> dict[str, Any]:
    buys = _buy_rows(rows)
    if not buys:
        raise ValueError('first_leg_metrics requires target BUY rows')
    first_ts = float(buys[0]['timestamp'])
    same = [row for row in buys if float(row['timestamp']) == first_ts]
    first = same[0]
    sizes = []
    for row in same:
        value = _finite(row.get('size'))
        if value is not None:
            sizes.append(value)
    timing_hours = (float(event_end_ts) - first_ts) / 3600.0
    return {
        'first_ts': int(first_ts),
        'first_condition': _condition(first),
        'first_row_size': _finite(first.get('size')),
        'same_timestamp_size': sum(sizes),
        'same_timestamp_rows': len(same),
        'timing_hours': timing_hours,
        'in_24_48h': 24.0 <= timing_hours <= 48.0,
        'observed_side': str(first.get('outcome') or '').upper() or None,
        'side_status': 'DATA_BLOCKED',
    }


def book_mid(book: dict[str, Any] | None) -> float | None:
    if not isinstance(book, dict) or book.get('empty') is True:
        return None
    bid = _finite(book.get('best_bid', book.get('yes_bid')))
    ask = _finite(book.get('best_ask', book.get('yes_ask')))
    if bid is None or ask is None:
        return None
    if not (0.0 <= bid <= ask <= 1.0):
        return None
    return (bid + ask) / 2.0


def score_adjacent_step(ladder: Iterable[str], *, selected: Iterable[str],
                        observed_new: str, mids: dict[str, float | None],
                        ) -> dict[str, Any]:
    ordered = [str(cond).lower() for cond in ladder]
    selected_set = {str(cond).lower() for cond in selected}
    observed = str(observed_new).lower()
    positions = {cond: i for i, cond in enumerate(ordered)}
    if observed not in positions or observed in selected_set:
        return {'correct': None, 'reason': 'OBSERVED_NOT_ADJACENT',
                'adjacent_candidates': [], 'predicted': None,
                'random_expected_accuracy': None}
    candidates = sorted({
        ordered[index]
        for cond in selected_set
        if cond in positions
        for index in (positions[cond] - 1, positions[cond] + 1)
        if 0 <= index < len(ordered) and ordered[index] not in selected_set
    }, key=lambda cond: positions[cond])
    if observed not in candidates:
        return {'correct': False, 'reason': 'OBSERVED_NOT_ADJACENT',
                'adjacent_candidates': candidates, 'predicted': None,
                'random_expected_accuracy': (1.0 / len(candidates)
                                             if candidates else None)}
    priced = [(mids.get(cond), positions[cond], cond) for cond in candidates]
    available = [(float(value), index, cond) for value, index, cond in priced
                 if value is not None and math.isfinite(float(value))]
    if not available:
        return {'correct': None, 'reason': 'BOOK_MISSING',
                'adjacent_candidates': candidates, 'predicted': None,
                'random_expected_accuracy': 1.0 / len(candidates)}
    _value, _index, predicted = max(available, key=lambda item: (item[0], -item[1]))
    return {
        'correct': predicted == observed,
        'reason': None,
        'adjacent_candidates': candidates,
        'predicted': predicted,
        'random_expected_accuracy': 1.0 / len(candidates),
    }

_EPS = 1e-8


def _action_key(row: dict[str, Any]) -> tuple:
    return (
        row.get('timestamp'), str(row.get('type') or '').upper(),
        str(row.get('transactionHash') or '').lower(),
        str(row.get('conditionId') or '').lower(),
        str(row.get('asset') or ''), str(row.get('side') or ''),
        row.get('size'), row.get('usdcSize'), row.get('eventSlug'),
        row.get('outcome'), row.get('outcomeIndex'),
    )


def _conversion_bit_set(value: Any) -> set[int]:
    """Parse conversion bits without silently truncating fractional values."""
    from decimal import Decimal, InvalidOperation

    bits: set[int] = set()
    for raw in value or []:
        if isinstance(raw, bool):
            raise ValueError('conversion bits must be integers')
        try:
            number = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError('conversion bits must be integers') from exc
        if not number.is_finite() or number != number.to_integral_value():
            raise ValueError('conversion bits must be integers')
        bits.add(int(number))
    return bits


def _dedupe_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[tuple, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict):
            unique.setdefault(_action_key(row), row)
    return sorted(unique.values(), key=lambda row: (
        _finite(row.get('timestamp')) or 0.0,
        str(row.get('transactionHash') or '').lower(),
        str(row.get('type') or '').upper(),
        str(row.get('conditionId') or '').lower(),
    ))


def inventory_path(rows: Iterable[dict[str, Any]], *, markets: Iterable[dict[str, Any]],
                   conversions: Iterable[dict[str, Any]],
                   event_slug: str | None = None,
                   neg_risk_market_id: str | None = None) -> dict[str, Any]:
    ordered = _dedupe_rows(rows)
    market_map: dict[int, str] = {}
    for index, market in enumerate(markets):
        try:
            idx = int(market.get('idx', index))
        except (TypeError, ValueError, OverflowError):
            idx = index
        cond = str(market.get('conditionId') or '').lower()
        if cond:
            market_map[idx] = cond
    conversion_map = {
        str(row.get('tx') or row.get('transactionHash') or '').lower(): row
        for row in conversions
        if str(row.get('tx') or row.get('transactionHash') or '')
    }

    redeem_ts = next((float(row['timestamp']) for row in ordered
                      if str(row.get('type') or '').upper() == 'REDEEM'
                      and _finite(row.get('timestamp')) is not None), None)
    truncated = [row for row in ordered
                 if redeem_ts is not None and float(row['timestamp']) < redeem_ts]
    same_second = [row for row in ordered
                   if redeem_ts is not None and float(row['timestamp']) == redeem_ts
                   and str(row.get('type') or '').upper() != 'REDEEM']
    post_terminal = []
    if redeem_ts is not None:
        for row in ordered:
            if float(row['timestamp']) <= redeem_ts:
                continue
            typ = str(row.get('type') or '').upper()
            side = str(row.get('side') or '').upper()
            if typ in {'MERGE', 'CONVERSION'} or (typ == 'TRADE' and side in {'BUY', 'SELL'}):
                post_terminal.append(row)
    boundary_clean = redeem_ts is None or (not same_second and not post_terminal)
    rows_to_apply = truncated if redeem_ts is not None else ordered

    yes: dict[str, float] = {}
    no: dict[str, float] = {}
    complete = boundary_clean
    missing_conversions: list[str] = []
    merge_residuals: list[dict[str, Any]] = []
    conversion_records: list[dict[str, Any]] = []

    def add(bucket: dict[str, float], cond: str, amount: float) -> None:
        bucket[cond] = bucket.get(cond, 0.0) + float(amount)

    for row in rows_to_apply:
        typ = str(row.get('type') or '').upper()
        cond = str(row.get('conditionId') or '').lower()
        size = _finite(row.get('size'))
        if typ == 'TRADE':
            side = str(row.get('side') or '').upper()
            outcome = str(row.get('outcome') or '').upper()
            if outcome not in {'YES', 'NO'} or not cond or size is None:
                complete = False
                continue
            bucket = yes if outcome == 'YES' else no
            if side == 'BUY':
                add(bucket, cond, size)
            elif side == 'SELL':
                add(bucket, cond, -size)
                if bucket[cond] < -_EPS:
                    complete = False
            else:
                complete = False
        elif typ == 'MERGE':
            if not cond or size is None:
                complete = False
                continue
            yes_before = yes.get(cond, 0.0)
            no_before = no.get(cond, 0.0)
            add(yes, cond, -size)
            add(no, cond, -size)
            if yes[cond] < -_EPS or no[cond] < -_EPS:
                complete = False
            merge_residuals.append({
                'condition': cond,
                'timestamp': int(float(row['timestamp'])),
                'size': size,
                'yes_before': yes_before,
                'no_before': no_before,
                'unmatched_yes': max(0.0, yes_before - size),
                'unmatched_no': max(0.0, no_before - size),
            })
        elif typ == 'CONVERSION':
            tx = str(row.get('transactionHash') or '').lower()
            decoded = conversion_map.get(tx)
            if not decoded:
                missing_conversions.append(tx or '<missing-tx>')
                complete = False
                continue
            # The decoder binds a transaction to one neg-risk market before
            # exposing bit indices.  Re-check that binding independently here:
            # bits are indices into *this* event's ladder, and a decoded row
            # from another event would silently invent inventory.
            decoded_event = str(decoded.get('event') or '').strip()
            if decoded_event and event_slug and decoded_event != event_slug:
                complete = False
                continue
            decoded_market = str(decoded.get('marketId') or '').lower()
            expected_market = str(neg_risk_market_id or '').lower()
            if expected_market and decoded_market != expected_market:
                complete = False
                continue
            try:
                bits = _conversion_bit_set(decoded.get('bits'))
                amount = float(decoded.get('amount'))
            except (TypeError, ValueError, OverflowError):
                complete = False
                continue
            if (len(bits) < 2 or not math.isfinite(amount) or amount <= 0
                    or any(bit not in market_map for bit in bits)):
                complete = False
                continue
            selected_conditions = {market_map[bit] for bit in bits}
            for selected in selected_conditions:
                add(no, selected, -amount)
                if no[selected] < -_EPS:
                    complete = False
            for idx, unselected in market_map.items():
                if idx not in bits:
                    add(yes, unselected, amount)
            conversion_records.append({
                'timestamp': int(float(row['timestamp'])),
                'tx': tx,
                'bits': sorted(bits),
                'amount': amount,
            })
        elif typ == 'REDEEM':
            continue

    positive_yes = {cond: value for cond, value in sorted(yes.items()) if value > _EPS}
    positive_no = {cond: value for cond, value in sorted(no.items()) if value > _EPS}
    net = {
        cond: yes.get(cond, 0.0) - no.get(cond, 0.0)
        for cond in sorted(set(yes) | set(no))
        if abs(yes.get(cond, 0.0) - no.get(cond, 0.0)) > _EPS
    }
    net_total = sum(net.values())
    final_net_side = None if not complete else (
        'YES' if net_total > _EPS else 'NO' if net_total < -_EPS else 'BALANCED')
    return {
        'first_redeem_ts': int(redeem_ts) if redeem_ts is not None else None,
        'truncated_row_count': len(truncated),
        'same_second_nonredeem_count': len(same_second),
        'post_terminal_endogenous_count': len(post_terminal),
        'boundary_clean': boundary_clean,
        'inventory_complete': complete,
        'missing_conversion_txs': sorted(set(missing_conversions)),
        'merge_count': len(merge_residuals),
        'conversion_count': len(conversion_records),
        'merge_residuals': merge_residuals,
        'conversions': conversion_records,
        'final_inventory': {'yes': positive_yes, 'no': positive_no},
        'net_by_condition': net,
        'net_total': net_total if complete else None,
        'final_net_side': final_net_side,
    }


def _receipt_ok(receipt: dict[str, Any], floor: int, end: int) -> bool:
    try:
        return (
            receipt.get('complete') is True
            and receipt.get('published') is True
            and receipt.get('cap_hit') is False
            and receipt.get('errors') == []
            and int(receipt.get('cross_page_duplicate_count', -1)) == 0
            and int(receipt.get('floor')) == int(floor)
            and int(receipt.get('end')) == int(end)
        )
    except (AttributeError, TypeError, ValueError):
        return False


def validate_forward_coverage(records: Iterable[dict[str, Any]], *,
                              start_ts: int, required_end_ts: int) -> dict[str, Any]:
    intervals: list[tuple[int, int]] = []
    invalid = 0
    out_of_range_complete = 0
    terminal_proofs: dict[str, int] = {}
    for row in records:
        try:
            floor = int(row.get('floor'))
            end = int(row.get('end'))
        except (TypeError, ValueError, OverflowError):
            invalid += 1
            continue
        if end <= floor:
            invalid += 1
            continue
        complete = (
            str(row.get('status') or '') == 'COMPLETE'
            and _receipt_ok(row.get('receipt') or {}, floor, end))
        if floor < int(start_ts) or end > int(required_end_ts):
            if complete:
                out_of_range_complete += 1
            else:
                invalid += 1
            continue
        if not complete:
            invalid += 1
            continue
        receipt = row.get('receipt') or {}
        proof = str(receipt.get('next_offset_proof') or 'MISSING')
        try:
            schema = int(receipt.get('schema_version'))
        except (TypeError, ValueError):
            schema = 0
        if proof == 'empty_confirmed' and schema < 6:
            proof = 'LEGACY_EMPTY_CONFIRMED_V5'
        terminal_proofs[proof] = terminal_proofs.get(proof, 0) + 1
        intervals.append((floor, end))
    intervals.sort()
    gaps: list[dict[str, int]] = []
    covered_end = int(start_ts)
    overlaps = 0
    for floor, end in intervals:
        if floor > covered_end:
            gaps.append({'start_ts': covered_end, 'end_ts': floor})
            covered_end = max(covered_end, end)
        elif floor < covered_end:
            overlaps += 1
            covered_end = max(covered_end, end)
        else:
            covered_end = end
    if covered_end < int(required_end_ts):
        gaps.append({'start_ts': covered_end, 'end_ts': int(required_end_ts)})
    return {
        'status': ('COMPLETE' if covered_end >= int(required_end_ts)
                   and not gaps and not overlaps
                   else 'DATA_INCOMPLETE'),
        'complete_windows': len(intervals),
        'failed_attempts_retained': invalid,
        'out_of_range_complete_windows': out_of_range_complete,
        'terminal_proof_counts': dict(sorted(terminal_proofs.items())),
        'legacy_empty_confirmed_windows': int(
            terminal_proofs.get('LEGACY_EMPTY_CONFIRMED_V5', 0)),
        'server_backed_empty_confirmed_windows': int(
            terminal_proofs.get('empty_confirmed', 0)),
        'terminal_proof_status': (
            'COMPLETE' if not terminal_proofs.get(
                'LEGACY_EMPTY_CONFIRMED_V5', 0) else
            'LEGACY_EMPTY_CONFIRMED_UNVERIFIED'),
        'overlap_count': overlaps,
        'covered_end_ts': covered_end,
        'gaps': gaps,
    }


def _parse_ts(value: Any) -> int | None:
    if value is None or value == '':
        return None
    text = str(value).strip()
    try:
        if text.endswith('Z'):
            text = text[:-1] + '+00:00'
        parsed = __import__('datetime').datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=__import__('datetime').timezone.utc)
        return int(parsed.timestamp())
    except (TypeError, ValueError, OverflowError):
        return None


def _token_pair(value: Any) -> tuple[str | None, str | None]:
    if isinstance(value, str):
        try:
            value = __import__('json').loads(value)
        except Exception:
            return None, None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None, None
    yes, no = str(value[0] or ''), str(value[1] or '')
    return (yes or None), (no or None)


def parse_event_metadata(events: Iterable[dict[str, Any]], *, snapshot_ts: int
                         ) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        slug = str(event.get('slug') or '')
        if not (slug.startswith('highest-temperature-in-')
                or slug.startswith('lowest-temperature-in-')):
            continue
        markets = []
        for ordinal, market in enumerate(event.get('markets') or []):
            if not isinstance(market, dict):
                continue
            cond = str(market.get('conditionId') or '').lower()
            if not cond:
                continue
            raw_idx = market.get('groupItemThreshold', ordinal)
            try:
                idx = int(raw_idx)
            except (TypeError, ValueError, OverflowError):
                idx = ordinal
            yes_token, no_token = _token_pair(market.get('clobTokenIds'))
            markets.append({
                'idx': idx,
                'conditionId': cond,
                'title': market.get('groupItemTitle') or market.get('question') or '',
                'yes_token': yes_token,
                'no_token': no_token,
            })
        markets.sort(key=lambda row: (row['idx'], row['conditionId']))
        if not markets:
            continue
        out[slug] = {
            'event': slug,
            'end_ts': _parse_ts(event.get('endDate')),
            'first_seen_ts': int(snapshot_ts),
            'neg_risk_market_id': str(
                event.get('negRiskMarketID')
                or event.get('neg_risk_market_id') or '').lower(),
            'markets': markets,
        }
    return out


def latest_mid_at(series: Iterable[tuple[float, float | None]], *, cutoff: float,
                  max_age: float) -> float | None:
    ordered = sorted((float(ts), float(mid)) for ts, mid in series
                     if mid is not None and math.isfinite(float(mid)))
    cutoff = float(cutoff)
    max_age = float(max_age)
    if max_age < 0:
        raise ValueError('max_age must be nonnegative')
    eligible = [(ts, mid) for ts, mid in ordered if ts <= cutoff]
    if not eligible:
        return None
    ts, mid = eligible[-1]
    return mid if cutoff - ts <= max_age + 1e-9 else None


def _median(values: Iterable[float]) -> float | None:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    return (ordered[middle] if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / 2.0)


def _mean(values: Iterable[float]) -> float | None:
    ordered = [float(value) for value in values]
    return sum(ordered) / len(ordered) if ordered else None


def summarize_selection(metrics: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [row for row in metrics if isinstance(row, dict)]
    k_values = [int(row['final_k']) for row in rows]
    continuous = [row['final_contiguous'] for row in rows
                  if row.get('final_contiguous') is not None]
    summary = {
        'events': len(rows),
        'final_k_distribution': {str(k): k_values.count(k) for k in sorted(set(k_values))},
        'final_k_quantiles': {
            'min': min(k_values) if k_values else None,
            'median': _median(k_values),
            'max': max(k_values) if k_values else None,
        },
        'constant_k4_k_accuracy': (_mean(int(k == 4) for k in k_values)
                                   if k_values else None),
        'constant_k4_k_mae': (_mean(abs(k - 4) for k in k_values)
                              if k_values else None),
        'first30_exact_rate': _mean(bool(row['exact_first30']) for row in rows),
        'first30_mean_iou': _mean(row['iou_first30'] for row in rows),
        'first30_mean_target_coverage': _mean(
            row['target_coverage_first30'] for row in rows),
        'first30_k_accuracy': _mean(
            len(row.get('first_30m_conditions') or []) == int(row['final_k'])
            for row in rows),
        'first_timestamp_exact_rate': _mean(
            bool(row['exact_first_timestamp']) for row in rows),
        'first_timestamp_mean_iou': _mean(
            row['iou_first_timestamp'] for row in rows),
        'first_timestamp_mean_target_coverage': _mean(
            row['target_coverage_first_timestamp'] for row in rows),
        'post_30m_addition_events': sum(bool(row.get('post_30m_additions')) for row in rows),
        'post_30m_additions': sum(len(row.get('post_30m_additions') or []) for row in rows),
        'post_30m_delay_seconds_median': _median(
            item['delay_seconds'] for row in rows
            for item in (row.get('post_30m_additions') or [])),
        'final_contiguous_rate': _mean(bool(value) for value in continuous),
        'final_contiguous_events': len(continuous),
    }
    summary['first30_draft_gate_pass'] = bool(
        summary['events'] >= 30
        and (summary['first30_exact_rate'] or 0.0) >= 0.50
        and (summary['first30_mean_iou'] or 0.0) >= 0.75
        and (summary['first30_mean_target_coverage'] or 0.0) >= 0.85
        and (summary['first30_k_accuracy'] or 0.0) >= 0.50)
    return summary


def summarize_first_leg(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    values = [row for row in rows if isinstance(row, dict)]
    side_counts: dict[str, int] = {}
    for row in values:
        side = str(row.get('observed_side') or 'UNKNOWN')
        side_counts[side] = side_counts.get(side, 0) + 1
    med_row = _median(row['first_row_size'] for row in values
                      if row.get('first_row_size') is not None)
    med_timestamp = _median(row['same_timestamp_size'] for row in values
                            if row.get('same_timestamp_size') is not None)
    med_timing = _median(row['timing_hours'] for row in values
                         if row.get('timing_hours') is not None)
    in_window = _mean(bool(row.get('in_24_48h')) for row in values)
    size_pass = med_row is not None and 3.0 <= med_row <= 7.0
    timing_pass = med_timing is not None and 29.0 <= med_timing <= 45.0
    window_pass = (in_window or 0.0) >= 0.70
    sample_pass = len(values) >= 30
    return {
        'events': len(values),
        'median_first_row_size': med_row,
        'median_same_timestamp_size': med_timestamp,
        'median_timing_hours': med_timing,
        'in_24_48h_rate': in_window,
        'observed_side_distribution': dict(sorted(side_counts.items())),
        'side_status': 'DATA_BLOCKED',
        'size_gate_passed': size_pass,
        'timing_gate_passed': timing_pass,
        'entry_window_gate_passed': window_pass,
        'sample_gate_passed': sample_pass,
        'first_leg_gates_passed': bool(sample_pass and size_pass and timing_pass and window_pass),
    }


def summarize_expansion(steps: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [row for row in steps if isinstance(row, dict)]
    scorable = [row for row in rows if row.get('correct') is not None]
    reasons: dict[str, int] = {}
    for row in rows:
        reason = row.get('reason')
        if reason:
            reasons[str(reason)] = reasons.get(str(reason), 0) + 1
    accuracy = _mean(bool(row['correct']) for row in scorable)
    random_accuracy = _mean(row['random_expected_accuracy'] for row in scorable
                            if row.get('random_expected_accuracy') is not None)
    sample = len(scorable) >= 100
    gate = bool(sample and (accuracy or 0.0) >= 0.50
                and random_accuracy is not None
                and (accuracy or 0.0) > random_accuracy)
    return {
        'attempted_steps': len(rows),
        'scorable_steps': len(scorable),
        'correct': sum(bool(row['correct']) for row in scorable),
        'accuracy': accuracy,
        'random_expected_accuracy': random_accuracy,
        'reasons': dict(sorted(reasons.items())),
        'sample_gate_passed': sample,
        'gate_pass': gate,
    }


def summarize_inventory(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    values = [row for row in rows if isinstance(row, dict)]
    clean = [row for row in values
             if row.get('inventory_complete') and row.get('boundary_clean')]
    side_counts: dict[str, int] = {}
    residual_condition_counts = []
    for row in clean:
        side = str(row.get('final_net_side') or 'UNKNOWN')
        side_counts[side] = side_counts.get(side, 0) + 1
        inventory = row.get('final_inventory') or {}
        residual_condition_counts.append(
            len(inventory.get('yes') or {}) + len(inventory.get('no') or {}))
    missing = sum(len(set(row.get('missing_conversion_txs') or [])) for row in values)
    yes_rate = ((side_counts.get('YES', 0) / len(clean)) if clean else None)
    sample = len(clean) >= 20
    gate = bool(sample and (yes_rate or 0.0) >= 0.95)
    return {
        'events': len(values),
        'terminal_redeem_events': sum(row.get('first_redeem_ts') is not None
                                      for row in values),
        'boundary_clean_events': sum(bool(row.get('boundary_clean')) for row in values),
        'inventory_complete_events': sum(bool(row.get('inventory_complete'))
                                         for row in values),
        'clean_complete_events': len(clean),
        'final_net_side_distribution': dict(sorted(side_counts.items())),
        'final_yes_rate': yes_rate,
        'median_residual_conditions': _median(residual_condition_counts),
        'missing_conversion_transactions': missing,
        'sample_gate_passed': sample,
        'pre_redeem_net_yes_gate_pass': gate,
        'gate_pass': gate,
    }


def best_contiguous_window(ladder: Iterable[str], mids: dict[str, float | None],
                           size: int) -> list[str] | None:
    ordered = [str(cond).lower() for cond in ladder]
    size = int(size)
    if size <= 0 or size > len(ordered):
        return None
    best = None
    for start in range(len(ordered) - size + 1):
        window = ordered[start:start + size]
        values = [mids.get(cond) for cond in window]
        if any(value is None for value in values):
            continue
        score = sum(float(value) for value in values)
        key = (score, -start)
        if best is None or key > best[0]:
            best = (key, window)
    return list(best[1]) if best else None


def _set_match(target: Iterable[str], candidate: Iterable[str] | None
               ) -> dict[str, Any]:
    target_set = {str(cond).lower() for cond in target}
    candidate_set = {str(cond).lower() for cond in (candidate or [])}
    union = target_set | candidate_set
    overlap = target_set & candidate_set
    return {
        'candidate': sorted(candidate_set),
        'exact': candidate_set == target_set,
        'iou': len(overlap) / len(union) if union else 1.0,
        'target_coverage': len(overlap) / len(target_set) if target_set else 1.0,
    }


def _book_series(book_rows: Iterable[dict[str, Any]],
                 yes_tokens: dict[str, str]) -> dict[str, list[tuple[float, float]]]:
    series: dict[str, list[tuple[float, float]]] = {}
    for row in book_rows:
        book = row.get('book') if isinstance(row, dict) else None
        if not isinstance(book, dict):
            continue
        token = str(book.get('asset_id') or book.get('token_id') or '')
        cond = yes_tokens.get(token)
        if not cond:
            continue
        mid = book_mid(book)
        if mid is None:
            continue
        try:
            available = float(row.get('received_ts', row.get('snapshot_ts')))
        except (TypeError, ValueError, OverflowError):
            continue
        series.setdefault(cond, []).append((available, mid))
    for values in series.values():
        values.sort()
    return series


def _expansion_steps(rows: Iterable[dict[str, Any]], *, ladder: list[str],
                     series: dict[str, list[tuple[float, float]]],
                     max_age: float, metadata_causal: bool) -> list[dict[str, Any]]:
    buys = _buy_rows(rows)
    if not buys:
        return []
    first_seen: dict[str, float] = {}
    for row in buys:
        first_seen.setdefault(_condition(row), float(row['timestamp']))
    by_time: dict[float, list[str]] = {}
    for cond, ts in first_seen.items():
        by_time.setdefault(ts, []).append(cond)
    times = sorted(by_time)
    selected = set(by_time[times[0]])
    steps = []
    for ts in times[1:]:
        additions = sorted(by_time[ts])
        if len(additions) != 1:
            steps.append({
                'first_ts': int(ts), 'new_conditions': additions,
                'correct': None, 'reason': 'MULTI_CONDITION_BATCH',
                'adjacent_candidates': [], 'predicted': None,
                'random_expected_accuracy': None,
            })
            selected.update(additions)
            continue
        observed = additions[0]
        if not metadata_causal:
            steps.append({
                'first_ts': int(ts), 'new_conditions': additions,
                'correct': None, 'reason': 'METADATA_AFTER_FIRST_BUY',
                'adjacent_candidates': [], 'predicted': None,
                'random_expected_accuracy': None,
            })
            selected.add(observed)
            continue
        candidates = set()
        positions = {cond: i for i, cond in enumerate(ladder)}
        for cond in selected:
            index = positions.get(cond)
            if index is None:
                continue
            for neighbor in (index - 1, index + 1):
                if 0 <= neighbor < len(ladder):
                    candidate = ladder[neighbor]
                    if candidate not in selected:
                        candidates.add(candidate)
        mids = {
            cond: latest_mid_at(series.get(cond, []), cutoff=ts, max_age=max_age)
            for cond in candidates
        }
        step = score_adjacent_step(ladder, selected=selected,
                                   observed_new=observed, mids=mids)
        step.update({'first_ts': int(ts), 'new_conditions': additions})
        steps.append(step)
        selected.add(observed)
    return steps


def evaluate_sample(*, forward_rows: Iterable[dict[str, Any]],
                    lookback_rows: Iterable[dict[str, Any]],
                    event_metadata: dict[str, dict[str, Any]],
                    book_rows: Iterable[dict[str, Any]],
                    conversions: Iterable[dict[str, Any]], start_ts: int,
                    end_ts: int, max_book_age_seconds: float,
                    first_window_seconds: float,
                    lookback_status: str = 'COMPLETE') -> dict[str, Any]:
    forward = _dedupe_rows(forward_rows)
    lookback = _dedupe_rows(lookback_rows)
    buy_rows = _buy_rows(forward)
    by_event: dict[str, list[dict[str, Any]]] = {}
    for row in buy_rows:
        event = str(row.get('eventSlug') or '')
        if start_ts <= float(row['timestamp']) < end_ts:
            by_event.setdefault(event, []).append(row)

    prior_event_rows: dict[str, list[dict[str, Any]]] = {}
    prior_conditions: dict[str, set[str]] = {}
    inventory_types = {'TRADE', 'MERGE', 'CONVERSION', 'REDEEM'}
    for row in lookback:
        event = str(row.get('eventSlug') or '')
        if not event:
            continue
        if str(row.get('type') or '').upper() in inventory_types:
            prior_event_rows.setdefault(event, []).append(row)
            cond = str(row.get('conditionId') or '').lower()
            if cond:
                prior_conditions.setdefault(event, set()).add(cond)

    yes_tokens: dict[str, str] = {}
    for meta in event_metadata.values():
        for market in meta.get('markets') or []:
            token = str(market.get('yes_token') or '')
            cond = str(market.get('conditionId') or '').lower()
            if token and cond:
                yes_tokens[token] = cond
    series = _book_series(book_rows, yes_tokens)
    conversion_rows = list(conversions)

    excluded: dict[str, int] = {}
    details = []
    for event, rows in sorted(by_event.items()):
        meta = event_metadata.get(event)
        if not meta or not meta.get('markets'):
            excluded['METADATA_MISSING'] = excluded.get('METADATA_MISSING', 0) + 1
            continue
        event_end = _finite(meta.get('end_ts'))
        if event_end is None or event_end > float(end_ts):
            excluded['EVENT_CENSORED_AT_FORWARD_END'] = (
                excluded.get('EVENT_CENSORED_AT_FORWARD_END', 0) + 1)
            continue
        event_buy_rows = [row for row in rows
                          if float(row['timestamp']) < event_end]
        if not event_buy_rows:
            excluded['NO_BUY_BEFORE_EVENT_END'] = excluded.get(
                'NO_BUY_BEFORE_EVENT_END', 0) + 1
            continue
        selection = selection_metrics(
            event_buy_rows, ladder=[m['conditionId'] for m in meta['markets']],
            first_window_seconds=first_window_seconds)
        final_conditions = set(selection['final_buy_conditions'])
        prior_overlap = sorted(final_conditions & prior_conditions.get(event, set()))
        prior_event = bool(prior_event_rows.get(event))
        clean_lookback = bool(
            lookback_status == 'COMPLETE' and not prior_event and not prior_overlap)
        leg = first_leg_metrics(event_buy_rows, event_end_ts=event_end)
        metadata_causal = int(meta.get('first_seen_ts') or 0) <= selection['first_ts']

        ladder = [m['conditionId'] for m in meta['markets']]
        ladder_mids = {
            cond: latest_mid_at(series.get(cond, []), cutoff=selection['first_ts'],
                                max_age=max_book_age_seconds)
            for cond in ladder
        } if metadata_causal else {}
        constant_candidate = best_contiguous_window(ladder, ladder_mids, 4)
        constant_match = _set_match(final_conditions, constant_candidate)

        steps = _expansion_steps(
            event_buy_rows, ladder=ladder, series=series, max_age=max_book_age_seconds,
            metadata_causal=metadata_causal)
        event_rows = [row for row in forward
                      if str(row.get('eventSlug') or '') == event]
        inventory = inventory_path(
            event_rows, markets=meta['markets'], conversions=conversion_rows,
            event_slug=event,
            neg_risk_market_id=meta.get('neg_risk_market_id'))
        details.append({
            'event': event,
            'clean_lookback': clean_lookback,
            'lookback_status': lookback_status,
            'prior_event_inventory_rows': len(prior_event_rows.get(event, [])),
            'prior_condition_overlap': prior_overlap,
            'metadata_first_seen_ts': meta.get('first_seen_ts'),
            'metadata_causal_at_first_buy': metadata_causal,
            'event_end_ts': int(event_end),
            'selection': selection,
            'first_leg': leg,
            'constant_k4_match': constant_match,
            'expansion_steps': steps,
            'inventory': inventory,
        })

    cohort = [row for row in details if row['clean_lookback']]
    exact_k = summarize_selection(row['selection'] for row in cohort)
    first_leg = summarize_first_leg(row['first_leg'] for row in cohort)
    expansion = summarize_expansion(
        step for row in cohort for step in row['expansion_steps'])
    inventory = summarize_inventory(row['inventory'] for row in cohort)
    constant_values = [row['constant_k4_match'] for row in cohort
                       if row['constant_k4_match']['candidate']]
    constant_summary = {
        'events': len(constant_values),
        'exact_rate': _mean(bool(row['exact']) for row in constant_values),
        'mean_iou': _mean(row['iou'] for row in constant_values),
        'mean_target_coverage': _mean(row['target_coverage']
                                      for row in constant_values),
    }
    return {
        'kind': 'target_h073_forward_behavior_evaluation_v1',
        'status': 'DESCRIPTIVE_ONLY',
        'production': 'NO-GO',
        'window': {'start_ts': int(start_ts), 'end_ts': int(end_ts)},
        'cohort': {
            'candidate_events': len(by_event),
            'evaluable_events': len(details),
            'clean_lookback_events': len(cohort),
            'prior_inventory_excluded_events': sum(
                bool(row['prior_event_inventory_rows'] or row['prior_condition_overlap'])
                for row in details),
            'excluded': dict(sorted(excluded.items())),
            'lookback_status': lookback_status,
        },
        'exact_k': exact_k,
        'first_leg': first_leg,
        'constant_k4_topmid_baseline': constant_summary,
        'expansion_order': expansion,
        'inventory': inventory,
        'side_status': 'DATA_BLOCKED',
        'maker_queue_status': 'DATA_BLOCKED',
        'events': details,
        'limitations': [
            'Public BUY fills are outcomes, not placement intent.',
            'Observed side is DATA_BLOCKED as a causal choice.',
            'Maker placement, cancel/replace and queue priority are DATA_BLOCKED.',
            'Lookback cleanliness is NOT_WALLET_ATTESTED and only covers collected activity.',
            'No settlement outcome, PnL, fee, slippage or live-readiness claim is made here.',
            'Expansion-order steps at multi-condition timestamps remain unscored.',
            'A stale or absent pre-decision book is reported as missing, never synthesized.',
        ],
    }


def _sha256(path: Any) -> str:
    import hashlib
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def validate_evaluator_code_freeze(prereg_path: Any) -> dict[str, Any]:
    """Verify the evaluator and decoder bytes against a pre-outcome PREREG.

    The forward sample is one-use.  A missing or mismatched code freeze must
    therefore remain an explicit blocked/incomplete state rather than a
    silently tolerated omission.
    """
    import json
    from pathlib import Path

    canonical = {
        'evaluator': Path(__file__).resolve(),
        'evaluator_test': Path(__file__).resolve().with_name(
            'test_target_h073_forward_evaluator.py'),
        'conversion_decoder': Path(__file__).resolve().with_name(
            'target_conversions.py'),
        'conversion_decoder_test': Path(__file__).resolve().with_name(
            'test_target_conversions.py'),
    }
    repo_root = Path(__file__).resolve().parent.parent
    result: dict[str, Any] = {
        'status': 'DATA_BLOCKED',
        'path': str(prereg_path) if prereg_path is not None else None,
        'prereg_sha256': None,
        'code_freeze_match': False,
        'reason': None,
        'expected': {},
        'observed': {},
        'mismatches': [],
    }
    if prereg_path is None:
        result['reason'] = 'EVALUATOR_PREREG_REQUIRED'
        return result

    path = Path(prereg_path)
    if not path.is_file():
        result['reason'] = 'EVALUATOR_PREREG_MISSING'
        return result
    result['prereg_sha256'] = _sha256(path)
    try:
        document = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError):
        result['status'] = 'DATA_INCOMPLETE'
        result['reason'] = 'EVALUATOR_PREREG_INVALID'
        return result
    frozen = document.get('frozen_code') if isinstance(document, dict) else None
    if not isinstance(frozen, dict):
        result['status'] = 'DATA_INCOMPLETE'
        result['reason'] = 'FROZEN_CODE_MISSING'
        return result

    all_match = True
    for role, absolute_expected_path in canonical.items():
        record = frozen.get(role)
        expected_path = None
        expected_sha = None
        observed_path = None
        observed_sha = None
        reason = None
        if not isinstance(record, dict):
            reason = 'ROLE_MISSING'
        else:
            raw_path = record.get('path')
            raw_sha = record.get('sha256')
            if isinstance(raw_path, str) and raw_path:
                expected_path = raw_path
                source_path = Path(raw_path)
                if source_path.is_absolute():
                    reason = 'PATH_NOT_RELATIVE'
                else:
                    resolved = (repo_root / source_path).resolve()
                    try:
                        resolved.relative_to(repo_root)
                    except ValueError:
                        reason = 'PATH_OUTSIDE_REPOSITORY'
                    else:
                        observed_path = str(resolved.relative_to(repo_root))
                        if resolved != absolute_expected_path.resolve():
                            reason = 'PATH_MISMATCH'
                        elif resolved.is_file():
                            observed_sha = _sha256(resolved)
                        else:
                            reason = 'FILE_MISSING'
            else:
                reason = 'PATH_MISSING'
            if (not isinstance(raw_sha, str) or len(raw_sha) != 64
                    or any(char not in '0123456789abcdefABCDEF' for char in raw_sha)):
                reason = reason or 'SHA256_INVALID'
            else:
                expected_sha = raw_sha.lower()
                if observed_sha is not None and observed_sha != expected_sha:
                    reason = reason or 'SHA256_MISMATCH'
        result['expected'][role] = {
            'path': expected_path,
            'sha256': expected_sha,
        }
        result['observed'][role] = {
            'path': observed_path,
            'sha256': observed_sha,
        }
        if reason is not None:
            all_match = False
            result['mismatches'].append({
                'role': role,
                'reason': reason,
                'expected_path': expected_path,
                'observed_path': observed_path,
                'expected_sha256': expected_sha,
                'observed_sha256': observed_sha,
            })

    if all_match:
        result['status'] = 'COMPLETE'
        result['code_freeze_match'] = True
    else:
        result['status'] = 'DATA_INCOMPLETE'
        result['reason'] = 'CODE_FREEZE_MISMATCH'
    return result


def _read_jsonl(path: Any) -> list[dict[str, Any]]:
    import json
    rows = []
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _safe_artifact_path(base_dir: Any, relative: Any) -> Any:
    """Resolve a recorded artifact-relative path without allowing escape."""
    from pathlib import Path

    raw = str(relative or '').strip()
    if not raw:
        raise ValueError('EMPTY_PATH')
    rel = Path(raw)
    if rel.is_absolute() or any(part == '..' for part in rel.parts):
        raise ValueError('PATH_TRAVERSAL')
    base = Path(base_dir).resolve()
    try:
        resolved = (base / rel).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError('PATH_RESOLUTION_FAILED') from exc
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise ValueError('PATH_ESCAPE') from exc
    return resolved


def _load_window_rows(records: Iterable[dict[str, Any]], *, base_dir: Any,
                      labels: set[str]) -> tuple[list[dict[str, Any]],
                                                 list[dict[str, Any]],
                                                 list[dict[str, Any]]]:
    import json
    from pathlib import Path
    base = Path(base_dir)
    rows: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for record in records:
        if str(record.get('label') or '') not in labels:
            continue
        try:
            floor = int(record.get('floor'))
            end = int(record.get('end'))
        except (TypeError, ValueError, OverflowError):
            failures.append({'record': record, 'reason': 'INVALID_WINDOW_BOUNDS'})
            continue
        if (str(record.get('status') or '') != 'COMPLETE'
                or not _receipt_ok(record.get('receipt') or {}, floor, end)):
            failures.append({'record': record, 'reason': 'INCOMPLETE_RECEIPT'})
            continue
        try:
            path = _safe_artifact_path(base, record.get('data_path'))
        except (TypeError, ValueError, OSError, RuntimeError):
            failures.append({'record': record, 'reason': 'DATA_PATH_UNSAFE'})
            continue
        if not path.is_file():
            failures.append({'record': record, 'reason': 'DATA_PATH_MISSING'})
            continue
        expected = record.get('data_sha256')
        if (not isinstance(expected, str) or len(expected) != 64
                or any(char not in '0123456789abcdefABCDEF'
                       for char in expected)):
            failures.append({'record': record, 'reason': 'DATA_HASH_INVALID'})
            continue
        if _sha256(path) != expected.lower():
            failures.append({'record': record, 'reason': 'DATA_HASH_MISMATCH'})
            continue
        parsed_rows: list[dict[str, Any]] = []
        try:
            with path.open(encoding='utf-8') as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if isinstance(row, dict):
                        parsed_rows.append(row)
        except (OSError, UnicodeError, json.JSONDecodeError):
            failures.append({'record': record, 'reason': 'DATA_JSON_INVALID'})
            continue
        rows.extend(parsed_rows)
        accepted.append(record)
    return _dedupe_rows(rows), accepted, failures


def load_universe_history(artifact_dir: Any) -> dict[str, list[dict[str, Any]]]:
    import json
    from pathlib import Path
    base = Path(artifact_dir)
    records = _read_jsonl(base / 'UNIVERSE_SNAPSHOTS.jsonl')
    history: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        if str(record.get('status') or '') != 'COMPLETE':
            continue
        try:
            snapshot_ts = int(record.get('snapshot_ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        events = []
        complete = True
        for page in record.get('pages') or []:
            try:
                path = _safe_artifact_path(base, page.get('raw_path'))
            except (TypeError, ValueError, OSError, RuntimeError, AttributeError):
                complete = False
                break
            if not path.is_file():
                complete = False
                break
            expected = page.get('raw_sha256')
            if expected and _sha256(path) != str(expected):
                complete = False
                break
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                complete = False
                break
            if not isinstance(payload, list):
                complete = False
                break
            events.extend(item for item in payload if isinstance(item, dict))
        if not complete:
            continue
        for event, meta in parse_event_metadata(events, snapshot_ts=snapshot_ts).items():
            history.setdefault(event, []).append(meta)
    for items in history.values():
        items.sort(key=lambda row: int(row['first_seen_ts']))
    return history


def choose_metadata_at(history: Iterable[dict[str, Any]], cutoff_ts: float
                       ) -> dict[str, Any] | None:
    items = list(history)
    if not items:
        return None
    before = [row for row in items if int(row['first_seen_ts']) <= float(cutoff_ts)]
    chosen = max(before, key=lambda row: int(row['first_seen_ts'])) if before else min(
        items, key=lambda row: int(row['first_seen_ts']))
    return dict(chosen)


def _load_book_rows(artifact_dir: Any, yes_tokens: set[str]
                    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    import json
    from pathlib import Path
    base = Path(artifact_dir)
    attempts_path = base / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl'
    attempts = _read_jsonl(attempts_path) if attempts_path.is_file() else []
    complete_ids = {str(row.get('snapshot_id')) for row in attempts
                    if str(row.get('status') or '') == 'COMPLETE'
                    and row.get('snapshot_id') is not None}
    rows = []
    path = base / 'BOOK_SNAPSHOTS.jsonl'
    if path.is_file():
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                book = row.get('book') if isinstance(row, dict) else None
                if not isinstance(book, dict):
                    continue
                token = str(book.get('asset_id') or book.get('token_id') or '')
                if token not in yes_tokens:
                    continue
                if complete_ids and row.get('snapshot_id') not in complete_ids:
                    continue
                rows.append(row)
    requested = sum(int(row.get('requested') or 0) for row in attempts)
    returned = sum(int(row.get('returned') or 0) for row in attempts)
    statuses: dict[str, int] = {}
    for row in attempts:
        status = str(row.get('status') or 'UNKNOWN')
        statuses[status] = statuses.get(status, 0) + 1
    status = ('NO_SNAPSHOTS' if not attempts
              else 'COMPLETE' if all(value == 'COMPLETE' for value in statuses)
              else 'PARTIAL')
    return rows, {
        'status': status,
        'snapshots': len(attempts),
        'status_counts': dict(sorted(statuses.items())),
        'requested': requested,
        'returned': returned,
        'returned_fraction': returned / requested if requested else None,
    }


def _load_conversions(path: Any) -> list[dict[str, Any]]:
    import json
    if path is None:
        return []
    from pathlib import Path
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if isinstance(doc, list):
        return [row for row in doc if isinstance(row, dict)]
    if isinstance(doc, dict):
        for key in ('decoded', 'conversions', 'rows'):
            if isinstance(doc.get(key), list):
                return [row for row in doc[key] if isinstance(row, dict)]
    raise ValueError('conversion file has no decoded row list')


def _render_readme(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def num(value: Any) -> str:
        return '—' if value is None else f'{float(value):.3f}'

    exact = result['exact_k']
    leg = result['first_leg']
    expansion = result['expansion_order']
    inventory = result['inventory']
    lines = [
        '# H-073 Forward Behavior Evaluation', '',
        '> Frozen behavioral evaluation only. No settlement, PnL, execution or live-readiness claim.',
        '',
        f"- sample status: **{result['sample_status']}**",
        f"- behavior verdict: **{result['behavior_verdict']}**",
        f"- production: **{result['production']}**",
        f"- clean-lookback cohort events: **{result['cohort']['clean_lookback_events']}**",
        f"- forward coverage: **{result['data_coverage']['forward']['status']}**",
        f"- lookback boot coverage: **{result['data_coverage']['lookback']['status']}**",
        f"- book coverage: **{result['data_coverage']['books']['status']}**",
        f"- evaluator code freeze: **{result['data_coverage']['evaluator_code']['status']}**",
        '',
        '## Exact-k / first-30-minute path', '',
        '| metric | value |', '|---|---:|',
        f"| events | {exact['events']} |",
        f"| first-30m exact set | {pct(exact['first30_exact_rate'])} |",
        f"| first-30m mean IoU | {num(exact['first30_mean_iou'])} |",
        f"| first-30m target coverage | {pct(exact['first30_mean_target_coverage'])} |",
        f"| constant k=4 accuracy | {pct(exact['constant_k4_k_accuracy'])} |",
        f"| final contiguous | {pct(exact['final_contiguous_rate'])} |",
        f"| post-30m additions | {exact['post_30m_additions']} |",
        '',
        '## First leg', '',
        f"- median row size: **{num(leg['median_first_row_size'])}** shares",
        f"- median same-timestamp size: **{num(leg['median_same_timestamp_size'])}** shares",
        f"- median timing: **{num(leg['median_timing_hours'])}h**",
        f"- 24–48h share: **{pct(leg['in_24_48h_rate'])}**",
        f"- observed side: `{leg['observed_side_distribution']}` — **DATA_BLOCKED** as causal state",
        '',
        '## Expansion order and inventory', '',
        f"- adjacent-highest accuracy: **{pct(expansion['accuracy'])}** on {expansion['scorable_steps']} steps",
        f"- pre-REDEEM final-net-YES: **{pct(inventory['final_yes_rate'])}** on {inventory['clean_complete_events']} clean events",
        f"- missing decoded conversion txs: **{inventory['missing_conversion_transactions']}**",
        '',
        '## Hard boundaries', '',
        '- Public fills are execution outcomes, not order intent.',
        '- Maker placement/cancel/queue is **DATA_BLOCKED**.',
        '- Lookback cleanliness is **NOT_WALLET_ATTESTED**.',
        '- No forward sample may be used for tuning; this evaluator is one-use.',
        '',
    ]
    return '\n'.join(lines)


def run(*, artifact_dir: Any, prior_activity_path: Any, output_dir: Any,
        conversions_path: Any = None, start_ts: int, end_ts: int,
        lookback_start_ts: int, max_book_age_seconds: float = 1_800.0,
        first_window_seconds: float = 1_800.0,
        evaluator_prereg_path: Any = None) -> dict[str, Any]:
    import json
    from pathlib import Path
    artifact = Path(artifact_dir)
    output = Path(output_dir)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f'output directory is not empty: {output}')
    output.mkdir(parents=True, exist_ok=True)
    records = _read_jsonl(artifact / 'ACTIVITY_WINDOWS.jsonl')
    forward_records = [row for row in records
                       if str(row.get('label') or '') in {'FORWARD', 'FINAL'}]
    forward_cov = validate_forward_coverage(
        forward_records, start_ts=start_ts, required_end_ts=end_ts)
    forward_rows, accepted_forward, forward_failures = _load_window_rows(
        records, base_dir=artifact, labels={'FORWARD', 'FINAL'})
    boot_cov = validate_forward_coverage(
        records, start_ts=lookback_start_ts, required_end_ts=start_ts)
    boot_rows, accepted_boot, boot_failures = _load_window_rows(
        records, base_dir=artifact, labels={'BOOT'})
    prior_path = Path(prior_activity_path)
    prior_rows = _read_jsonl(prior_path) if prior_path.is_file() else []
    lookback_rows = _dedupe_rows(prior_rows + boot_rows)
    prereg_path = artifact / 'PREREG.json'
    prereg_hash_match = False
    prereg_expected = None
    if prereg_path.is_file() and prior_path.is_file():
        try:
            prereg_doc = json.loads(prereg_path.read_text(encoding='utf-8'))
            prereg_expected = (
                prereg_doc.get('inputs', {})
                .get('stage_cj_activity', {})
                .get('sha256')
            )
            prereg_hash_match = (
                isinstance(prereg_expected, str)
                and _sha256(prior_path) == prereg_expected.lower())
        except (OSError, json.JSONDecodeError, AttributeError):
            prereg_hash_match = False
    lookback_status = ('COMPLETE' if boot_cov['status'] == 'COMPLETE'
                       and prereg_hash_match
                       else 'DATA_INCOMPLETE')
    history = load_universe_history(artifact)
    buy_rows = _buy_rows(forward_rows)
    first_buy_by_event: dict[str, float] = {}
    for row in buy_rows:
        event = str(row.get('eventSlug') or '')
        ts = float(row['timestamp'])
        if start_ts <= ts < end_ts:
            first_buy_by_event[event] = min(first_buy_by_event.get(event, ts), ts)
    metadata: dict[str, dict[str, Any]] = {}
    for event, cutoff in first_buy_by_event.items():
        chosen = choose_metadata_at(history.get(event, []), cutoff)
        if chosen is not None:
            metadata[event] = chosen
    yes_tokens = {
        str(market.get('yes_token'))
        for meta in metadata.values() for market in meta.get('markets') or []
        if market.get('yes_token')
    }
    books, book_coverage = _load_book_rows(artifact, yes_tokens)
    conversions = _load_conversions(conversions_path)
    result = evaluate_sample(
        forward_rows=forward_rows, lookback_rows=lookback_rows,
        event_metadata=metadata, book_rows=books, conversions=conversions,
        start_ts=start_ts, end_ts=end_ts,
        max_book_age_seconds=max_book_age_seconds,
        first_window_seconds=first_window_seconds,
        lookback_status=lookback_status)
    result['data_coverage'] = {
        'forward': {**forward_cov, 'accepted_windows': len(accepted_forward),
                    'failures': len(forward_failures),
                    'failed_attempts_retained': forward_cov.get(
                        'failed_attempts_retained', 0)},
        'lookback': {**boot_cov, 'coverage_status': boot_cov['status'],
                     'status': lookback_status,
                     'accepted_windows': len(accepted_boot),
                     'failures': len(boot_failures),
                     'failed_attempts_retained': boot_cov.get(
                         'failed_attempts_retained', 0),
                     'stage_cj_rows': len(prior_rows),
                     'prereg_hash_match': prereg_hash_match,
                     'prereg_expected_sha256': prereg_expected,
                     'stage_cj_observed_sha256': (
                         _sha256(prior_path) if prior_path.is_file() else None)},
        'universe': {'events_with_metadata_history': len(history),
                     'events_selected_at_first_buy': len(metadata)},
        'books': book_coverage,
        'evaluator_code': validate_evaluator_code_freeze(evaluator_prereg_path),
    }
    gates = {
        'exact_k_first30': result['exact_k']['first30_draft_gate_pass'],
        'first_leg': result['first_leg']['first_leg_gates_passed'],
        'expansion_order': result['expansion_order']['gate_pass'],
        'pre_redeem_net_yes': result['inventory']['gate_pass'],
    }
    data_complete = (
        forward_cov['status'] == 'COMPLETE'
        and forward_cov.get('terminal_proof_status') == 'COMPLETE'
        and lookback_status == 'COMPLETE'
        and result['data_coverage']['evaluator_code']['code_freeze_match'])
    result['sample_status'] = 'COMPLETE' if data_complete else 'DATA_INCOMPLETE'
    result['gates'] = gates
    if not data_complete:
        result['behavior_verdict'] = 'DATA_INCOMPLETE'
    elif all(gates.values()):
        result['behavior_verdict'] = 'BEHAVIOR_GATES_PASSED_PARTIAL_SIDE_QUEUE_BLOCKED'
    else:
        result['behavior_verdict'] = 'BEHAVIOR_GATES_NOT_MET'
    result['input_hashes'] = {
        'activity_windows': _sha256(artifact / 'ACTIVITY_WINDOWS.jsonl'),
        'stage_cj_prior_activity': _sha256(prior_path) if prior_path.is_file() else None,
        'conversions': _sha256(conversions_path) if conversions_path else None,
        'book_snapshots': (_sha256(artifact / 'BOOK_SNAPSHOTS.jsonl')
                           if (artifact / 'BOOK_SNAPSHOTS.jsonl').is_file() else None),
        'universe_snapshots': (
            _sha256(artifact / 'UNIVERSE_SNAPSHOTS.jsonl')
            if (artifact / 'UNIVERSE_SNAPSHOTS.jsonl').is_file() else None),
    }
    result['evaluator'] = {
        'path': str(Path(__file__).resolve()),
        'sha256': _sha256(Path(__file__).resolve()),
        'max_book_age_seconds': float(max_book_age_seconds),
        'first_window_seconds': float(first_window_seconds),
    }
    result['generated_utc'] = __import__('datetime').datetime.now(
        __import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    result_path = output / 'result.json'
    readme_path = output / 'README.md'
    result_path.write_text(
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False,
                   allow_nan=False) + '\n', encoding='utf-8')
    readme_path.write_text(_render_readme(result), encoding='utf-8')
    hashes = {
        'result.json': _sha256(result_path),
        'README.md': _sha256(readme_path),
    }
    (output / 'SHA256SUMS.txt').write_text(
        ''.join(f'{digest}  {name}\n' for name, digest in sorted(hashes.items())),
        encoding='utf-8')
    result['outputs'] = hashes
    return result


def main() -> None:
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--prior-activity', required=True)
    parser.add_argument('--conversions')
    parser.add_argument('--output', required=True)
    parser.add_argument('--start-ts', type=int, required=True)
    parser.add_argument('--end-ts', type=int, required=True)
    parser.add_argument('--lookback-start-ts', type=int, required=True)
    parser.add_argument('--max-book-age-seconds', type=float, default=1_800.0)
    parser.add_argument('--first-window-seconds', type=float, default=1_800.0)
    parser.add_argument('--evaluator-prereg')
    args = parser.parse_args()
    result = run(
        artifact_dir=args.artifact, prior_activity_path=args.prior_activity,
        conversions_path=args.conversions, output_dir=args.output,
        start_ts=args.start_ts, end_ts=args.end_ts,
        lookback_start_ts=args.lookback_start_ts,
        max_book_age_seconds=args.max_book_age_seconds,
        first_window_seconds=args.first_window_seconds,
        evaluator_prereg_path=args.evaluator_prereg)
    print(json.dumps({
        'sample_status': result['sample_status'],
        'behavior_verdict': result['behavior_verdict'],
        'cohort': result['cohort'],
        'gates': result['gates'],
        'exact_k': result['exact_k'],
        'first_leg': result['first_leg'],
        'expansion_order': result['expansion_order'],
        'inventory': result['inventory'],
        'outputs': result['outputs'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
