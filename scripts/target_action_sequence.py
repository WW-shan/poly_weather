#!/usr/bin/env python3
"""Conditional replay of the target wallet's inventory-management actions.

This is not a PnL backtest and it does not predict BUY fills.  It treats the
target's observed BUYs and REDEEMs as exogenous events, then asks whether the
endogenous MERGE/CONVERSION actions can be reproduced from the causal
inventory vector alone.

The central distinction is deliberate:

* a BUY fill is an execution outcome, not a directional decision;
* MERGE is an inventory cleanup primitive;
* CONVERSION is a value-neutral NegRisk inventory reshape;
* neither primitive is alpha by itself.
"""
from __future__ import annotations

import collections
import json
import math
import random
from typing import Any, Iterable

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
EPS = 1e-8


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _lower(value: Any) -> str:
    return str(value or '').lower()


def _chain_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 10**18


def _raw_order_key(row: dict[str, Any]) -> tuple:
    return (
        _finite(row.get('timestamp')) or 0.0,
        _chain_int(row.get('_chainBlockNumber')),
        _chain_int(row.get('_chainTransactionIndex')),
        _lower(row.get('transactionHash')),
        str(row.get('type') or '').upper(),
        _condition(row),
        str(row.get('asset') or ''),
        str(row.get('side') or ''),
    )


def _normalized_order_key(action: dict[str, Any]) -> tuple:
    return (
        float(action.get('ts') or 0.0),
        _chain_int(action.get('chain_block')),
        _chain_int(action.get('chain_tx_index')),
        str(action.get('tx') or ''),
        str(action.get('action') or ''),
        str(action.get('condition') or ''),
    )


def _condition(row: dict[str, Any]) -> str:
    return _lower(row.get('conditionId'))


def action_key(row: dict[str, Any]) -> tuple:
    """Stable identity for an API activity row, matching the ledger dedupe."""
    return (
        row.get('timestamp'), str(row.get('type') or '').upper(),
        _lower(row.get('transactionHash')), _condition(row),
        str(row.get('asset') or ''), str(row.get('side') or ''),
        row.get('size'), row.get('usdcSize'), row.get('eventSlug'),
        row.get('outcome'), row.get('outcomeIndex'),
    )


def dedupe_actions(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """De-duplicate overlapping activity windows without changing row order."""
    out: dict[tuple, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict):
            out.setdefault(action_key(row), row)
    return sorted(out.values(), key=_raw_order_key)


def _state() -> dict[str, dict[str, float]]:
    return {'yes': collections.defaultdict(float),
            'no': collections.defaultdict(float)}


def _copy_state(state: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    return {
        'yes': collections.defaultdict(float, state.get('yes', {})),
        'no': collections.defaultdict(float, state.get('no', {})),
    }


def _market_map(markets: Iterable[dict[str, Any]]) -> dict[int, str]:
    out = {}
    for market in markets:
        try:
            idx = int(market.get('idx'))
        except (TypeError, ValueError, OverflowError):
            continue
        cond = _lower(market.get('conditionId'))
        if cond:
            out[idx] = cond
    return out


def select_merge(state: dict[str, dict[str, float]], *,
                 min_size: float = 1.0) -> dict[str, Any] | None:
    """Choose the condition with the largest matched YES/NO inventory.

    The target's observed MERGE size equals the matched inventory in almost all
    clean events.  This function therefore sweeps the full matched amount; it
    does not invent a smaller lot.
    """
    yes = state.get('yes', {})
    no = state.get('no', {})
    conditions = sorted(set(yes) | set(no))
    if not conditions:
        return None
    matched = {
        cond: min(float(yes.get(cond, 0.0)), float(no.get(cond, 0.0)))
        for cond in conditions
    }
    cond = max(conditions, key=lambda item: (matched[item], item))
    size = matched[cond]
    if size + EPS < float(min_size):
        return None
    return {'action': 'MERGE', 'condition': cond, 'size': size}


def _post_conversion_mergeable(state: dict[str, dict[str, float]],
                               markets: dict[int, str],
                               bits: tuple[int, ...],
                               amount: float) -> float:
    yes = state.get('yes', {})
    no = state.get('no', {})
    selected = set(bits)
    total = 0.0
    for idx, cond in markets.items():
        next_yes = float(yes.get(cond, 0.0)) + (
            0.0 if idx in selected else amount)
        next_no = float(no.get(cond, 0.0)) - (
            amount if idx in selected else 0.0)
        total += max(0.0, min(next_yes, next_no))
    return total


def select_conversion(state: dict[str, dict[str, float]],
                      markets: Iterable[dict[str, Any]], *,
                      max_bits: int | None = None) -> dict[str, Any] | None:
    """Choose a NO-amount threshold and convert every eligible bit.

    The decoded target conversions have a striking structure: conditional on
    the chosen amount, the index set is almost always *all* conditions whose NO
    inventory is at least that amount.  The amount is the minimum NO balance in
    the selected set.  We therefore search over the observed NO balances as
    candidate thresholds and choose the one that creates the most immediately
    mergeable inventory.

    ``max_bits`` is an optional diagnostic cap; the production-research default
    is ``None`` so the rule can reproduce the observed k=2, 3, and 4 actions.
    """
    market_map = _market_map(markets)
    if len(market_map) < 2:
        return None
    no = state.get('no', {})
    thresholds = sorted({
        round(float(value), 9) for value in no.values()
        if float(value) > EPS
    })
    best = None
    for threshold in thresholds:
        bits = tuple(sorted(
            idx for idx, cond in market_map.items()
            if float(no.get(cond, 0.0)) + EPS >= threshold
        ))
        if len(bits) < 2:
            continue
        if max_bits is not None and len(bits) > int(max_bits):
            continue
        amount = min(float(no.get(market_map[bit], 0.0)) for bit in bits)
        mergeable = _post_conversion_mergeable(
            state, market_map, bits, amount)
        total_no = sum(float(no.get(market_map[bit], 0.0)) for bit in bits)
        key = (mergeable, amount, total_no, tuple(-bit for bit in bits))
        if best is None or key > best[0]:
            best = (key, bits, amount, mergeable)
    if best is None:
        return None
    _key, bits, amount, mergeable = best
    return {
        'action': 'CONVERSION',
        'bits': tuple(sorted(bits)),
        'amount': amount,
        'mergeable_shares': mergeable,
    }


def classify_endogenous(state: dict[str, dict[str, float]],
                        markets: Iterable[dict[str, Any]], *,
                        merge_threshold: float = 1.0,
                        conversion_k: int | None = None) -> dict[str, Any] | None:
    """Predict the next *conditional* inventory action.

    The caller must only invoke this at a timestamp where the target actually
    performed an endogenous action.  The function does not claim to predict
    when a fill or a merge will occur.
    """
    merge = select_merge(state, min_size=merge_threshold)
    if merge is not None:
        return merge
    return select_conversion(state, markets, max_bits=conversion_k)


def apply_action(state: dict[str, dict[str, float]],
                 action: dict[str, Any],
                 markets: Iterable[dict[str, Any]]) -> None:
    """Apply one normalized action to an inventory state in place."""
    act = str(action.get('action') or '').upper()
    yes = state.setdefault('yes', collections.defaultdict(float))
    no = state.setdefault('no', collections.defaultdict(float))
    if act.startswith('BUY_') or act.startswith('SELL_'):
        side = act.split('_', 1)[1].lower()
        cond = str(action.get('condition') or '').lower()
        size = _finite(action.get('size'))
        if not cond or size is None or size <= 0:
            raise ValueError(f'invalid trade action: {action!r}')
        target = yes if side == 'yes' else no
        target[cond] += size if act.startswith('BUY_') else -size
        return
    if act.startswith('REDEEM_'):
        side = act.split('_', 1)[1].lower()
        cond = str(action.get('condition') or '').lower()
        size = _finite(action.get('size'))
        if not cond or size is None or size <= 0:
            raise ValueError(f'invalid redeem action: {action!r}')
        target = yes if side == 'yes' else no
        target[cond] -= size
        return
    if act == 'MERGE':
        cond = str(action.get('condition') or '').lower()
        size = _finite(action.get('size'))
        if not cond or size is None or size <= 0:
            raise ValueError(f'invalid merge action: {action!r}')
        yes[cond] -= size
        no[cond] -= size
        return
    if act == 'CONVERSION':
        market_map = _market_map(markets)
        bits = action.get('bits')
        amount = _finite(action.get('amount'))
        if not isinstance(bits, (list, tuple)) or len(bits) < 2:
            raise ValueError(f'invalid conversion bits: {action!r}')
        if amount is None or amount <= 0:
            raise ValueError(f'invalid conversion amount: {action!r}')
        selected = set(int(bit) for bit in bits)
        if any(bit not in market_map for bit in selected):
            raise ValueError(f'conversion bit outside ladder: {action!r}')
        for bit in selected:
            no[market_map[bit]] -= amount
        for idx, cond in market_map.items():
            if idx not in selected:
                yes[cond] += amount
        return
    raise ValueError(f'unsupported action: {action!r}')


def normalize_action(row: dict[str, Any],
                     conversion: dict[str, Any] | None = None
                     ) -> dict[str, Any] | None:
    """Normalize one activity row into a compact action record."""
    if not isinstance(row, dict):
        return None
    typ = str(row.get('type') or '').upper()
    ts = _finite(row.get('timestamp'))
    if ts is None:
        return None
    tx = _lower(row.get('transactionHash'))
    chain_block = _chain_int(row.get('_chainBlockNumber'))
    chain_tx_index = _chain_int(row.get('_chainTransactionIndex'))
    common = {
        'ts': ts,
        'tx': tx,
        'type': typ,
        'chain_block': chain_block,
        'chain_tx_index': chain_tx_index,
    }
    if typ == 'TRADE':
        side = str(row.get('side') or '').upper()
        outcome = str(row.get('outcome') or '').lower()
        size = _finite(row.get('size'))
        if side not in {'BUY', 'SELL'} or outcome not in {'yes', 'no'}:
            return None
        if size is None or size <= 0:
            return None
        return {
            'action': f'{side}_{outcome.upper()}',
            'condition': _condition(row),
            'size': size,
            'price': _finite(row.get('price')),
            **common,
        }
    if typ == 'MERGE':
        size = _finite(row.get('size'))
        cond = _condition(row)
        if not cond or size is None or size <= 0:
            return None
        return {'action': 'MERGE', 'condition': cond, 'size': size,
                **common}
    if typ == 'CONVERSION':
        if not isinstance(conversion, dict):
            return None
        bits = conversion.get('bits')
        amount = _finite(conversion.get('amount'))
        if not isinstance(bits, (list, tuple)) or len(bits) < 2:
            return None
        try:
            bits = tuple(sorted({int(bit) for bit in bits}))
        except (TypeError, ValueError, OverflowError):
            return None
        if amount is None or amount <= 0:
            return None
        return {'action': 'CONVERSION', 'bits': bits, 'amount': amount,
                **common}
    if typ == 'REDEEM':
        outcome = str(row.get('outcome') or '').lower()
        size = _finite(row.get('size'))
        cond = _condition(row)
        if outcome not in {'yes', 'no'} or not cond or size is None or size <= 0:
            return None
        return {'action': f'REDEEM_{outcome.upper()}', 'condition': cond,
                'size': size, **common}
    return None


def inventory_vector(state: dict[str, dict[str, float]],
                     markets: Iterable[dict[str, Any]]) -> list[float]:
    """Return a stable YES/NO vector in event-ladder index order."""
    out = []
    for idx, cond in sorted(_market_map(markets).items()):
        out.extend([
            float(state.get('yes', {}).get(cond, 0.0)),
            float(state.get('no', {}).get(cond, 0.0)),
        ])
    return out


def cosine_similarity(left: Iterable[float], right: Iterable[float]) -> float:
    left = [float(value) for value in left]
    right = [float(value) for value in right]
    if len(left) != len(right):
        raise ValueError('vectors must have the same length')
    dot = sum(a * b for a, b in zip(left, right))
    na = math.sqrt(sum(a * a for a in left))
    nb = math.sqrt(sum(b * b for b in right))
    if na <= EPS and nb <= EPS:
        return 1.0
    if na <= EPS or nb <= EPS:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def normalized_l1(left: Iterable[float], right: Iterable[float]) -> float:
    left = [float(value) for value in left]
    right = [float(value) for value in right]
    numerator = sum(abs(a - b) for a, b in zip(left, right))
    denominator = sum(abs(a) for a in left) + sum(abs(b) for b in right)
    return numerator / denominator if denominator > EPS else 0.0


def _matches_ledger(state: dict[str, dict[str, float]],
                    ledger_event: dict[str, Any] | None,
                    tolerance: float = 1e-4) -> bool:
    if not ledger_event:
        return True
    expected_yes = {str(k).lower(): float(v) for k, v in
                    (ledger_event.get('balances') or {}).get('yes', {}).items()}
    expected_no = {str(k).lower(): float(v) for k, v in
                   (ledger_event.get('balances') or {}).get('no', {}).items()}
    actual_yes = state.get('yes', {})
    actual_no = state.get('no', {})
    conditions = set(expected_yes) | set(expected_no) | set(actual_yes) | set(actual_no)
    return all(
        max(abs(float(actual_yes.get(cond, 0.0)) - expected_yes.get(cond, 0.0)),
            abs(float(actual_no.get(cond, 0.0)) - expected_no.get(cond, 0.0)))
        <= tolerance
        for cond in conditions
    )


def _median(values: Iterable[float]) -> float | None:
    values = sorted(float(value) for value in values)
    if not values:
        return None
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2.0


def analyze_event(event: str,
                  actions: Iterable[dict[str, Any]],
                  markets: Iterable[dict[str, Any]],
                  *,
                  ledger_event: dict[str, Any] | None = None,
                  split: str = '',
                  merge_threshold: float = 1.0,
                  conversion_k: int | None = None,
                  post_conversion_hours: float = 6.0) -> dict[str, Any]:
    """Evaluate conditional endogenous actions and inventory-path similarity."""
    markets = list(markets)
    normalized = [action for action in actions if isinstance(action, dict)]
    normalized.sort(key=_normalized_order_key)
    actual = _state()
    try:
        for action in normalized:
            apply_action(actual, action, markets)
    except (ValueError, KeyError):
        return {
            'event': event, 'split': split, 'actions': len(normalized),
            'inventory_reconciled': False, 'evaluable': False,
            'error': 'actual action replay failed',
        }

    selected = {str(action.get('condition') or '')
                for action in normalized if str(action.get('action') or '').startswith('BUY_')}
    selected.discard('')
    buy_shares = sum(float(action.get('size') or 0.0) for action in normalized
                     if str(action.get('action') or '').startswith('BUY_'))
    merge_shares = sum(float(action.get('size') or 0.0) for action in normalized
                       if action.get('action') == 'MERGE')
    by_condition: dict[str, dict[str, list[float]]] = collections.defaultdict(
        lambda: {'yes': [], 'no': []})
    for action in normalized:
        if str(action.get('action') or '').startswith('BUY_'):
            side = str(action['action']).split('_', 1)[1].lower()
            by_condition[str(action.get('condition') or '')][side].append(
                float(action.get('ts') or 0.0))
    both_sides = 0
    opposite_delays = []
    for times in by_condition.values():
        if times['yes'] and times['no']:
            both_sides += 1
            first_side = 'yes' if min(times['yes']) <= min(times['no']) else 'no'
            first_ts = min(times[first_side])
            opposite = 'no' if first_side == 'yes' else 'yes'
            later = [ts for ts in times[opposite] if ts >= first_ts]
            if later:
                opposite_delays.append((min(later) - first_ts) / 3600.0)

    merge_actions = merge_condition_matches = merge_size_matches = merge_exact = 0
    conversion_actions = conversion_bits_matches = conversion_amount_matches = conversion_exact = 0
    conversion_k_matches = 0
    predicted_conversion_k_counts: collections.Counter[int] = collections.Counter()
    endogenous_actions = endogenous_type_matches = 0
    conversion_k_counts: collections.Counter[int] = collections.Counter()
    state = _state()
    for action in normalized:
        act = str(action.get('action') or '')
        if act in {'MERGE', 'CONVERSION'}:
            endogenous_actions += 1
            predicted = classify_endogenous(
                state, markets, merge_threshold=merge_threshold,
                conversion_k=conversion_k)
            if predicted is not None and predicted.get('action') == act:
                endogenous_type_matches += 1
            if act == 'MERGE':
                merge_actions += 1
                if predicted is not None and predicted.get('action') == 'MERGE':
                    merge_condition_matches += int(
                        predicted.get('condition') == action.get('condition'))
                    merge_size_matches += int(
                        abs(float(predicted.get('size') or 0.0) -
                            float(action.get('size') or 0.0)) <= 1e-4)
                    merge_exact += int(
                        predicted.get('condition') == action.get('condition') and
                        abs(float(predicted.get('size') or 0.0) -
                            float(action.get('size') or 0.0)) <= 1e-4)
            elif act == 'CONVERSION':
                conversion_actions += 1
                bits = tuple(action.get('bits') or ())
                conversion_k_counts[len(bits)] += 1
                if predicted is not None and predicted.get('action') == 'CONVERSION':
                    predicted_bits = tuple(predicted.get('bits') or ())
                    predicted_conversion_k_counts[len(predicted_bits)] += 1
                    conversion_k_matches += int(len(predicted_bits) == len(bits))
                    conversion_bits_matches += int(
                        predicted_bits == bits)
                    conversion_amount_matches += int(
                        abs(float(predicted.get('amount') or 0.0) -
                            float(action.get('amount') or 0.0)) <= 1e-4)
                    conversion_exact += int(
                        tuple(predicted.get('bits') or ()) == bits and
                        abs(float(predicted.get('amount') or 0.0) -
                            float(action.get('amount') or 0.0)) <= 1e-4)
        apply_action(state, action, markets)

    selected_merge_shares = 0.0
    all_merge_shares = 0.0
    horizon = float(post_conversion_hours) * 3600.0
    for index, action in enumerate(normalized):
        if action.get('action') != 'CONVERSION':
            continue
        start = float(action.get('ts') or 0.0)
        for later in normalized[index + 1:]:
            if float(later.get('ts') or 0.0) - start > horizon:
                break
            if later.get('action') != 'MERGE':
                continue
            size = float(later.get('size') or 0.0)
            all_merge_shares += size
            if str(later.get('condition') or '') in selected:
                selected_merge_shares += size

    # Counterfactual path: keep exogenous fills/redeems from the target, replace
    # endogenous actions with the causal rule at the same observed timestamps.
    actual_path = _state()
    predicted_path = _state()
    cosines = []
    l1s = []
    for action in normalized:
        act = str(action.get('action') or '')
        try:
            apply_action(actual_path, action, markets)
            if act.startswith('BUY_') or act.startswith('SELL_') or act.startswith('REDEEM_'):
                apply_action(predicted_path, action, markets)
            elif act == 'MERGE':
                predicted = select_merge(predicted_path, min_size=merge_threshold)
                if predicted is not None:
                    apply_action(predicted_path, predicted, markets)
            elif act == 'CONVERSION':
                predicted = select_conversion(predicted_path, markets, max_bits=conversion_k)
                if predicted is not None:
                    apply_action(predicted_path, predicted, markets)
        except (ValueError, KeyError):
            break
        av = inventory_vector(actual_path, markets)
        pv = inventory_vector(predicted_path, markets)
        cosines.append(cosine_similarity(av, pv))
        l1s.append(normalized_l1(av, pv))

    return {
        'event': event,
        'split': split,
        'actions': len(normalized),
        'inventory_reconciled': _matches_ledger(actual, ledger_event),
        'evaluable': True,
        'selected_conditions': len(selected),
        'both_sides_conditions': both_sides,
        'pair_completion': both_sides / len(selected) if selected else None,
        'buy_shares': buy_shares,
        'merge_shares': merge_shares,
        'merge_buy_ratio': merge_shares / buy_shares if buy_shares > 0 else None,
        'median_opposite_delay_hours': _median(opposite_delays),
        'merge_actions': merge_actions,
        'merge_condition_matches': merge_condition_matches,
        'merge_size_matches': merge_size_matches,
        'merge_exact': merge_exact,
        'conversion_actions': conversion_actions,
        'conversion_bits_matches': conversion_bits_matches,
        'conversion_amount_matches': conversion_amount_matches,
        'conversion_exact': conversion_exact,
        'conversion_k_counts': dict(sorted(conversion_k_counts.items())),
        'predicted_conversion_k_counts': dict(sorted(predicted_conversion_k_counts.items())),
        'conversion_k_matches': conversion_k_matches,
        'endogenous_actions': endogenous_actions,
        'endogenous_type_matches': endogenous_type_matches,
        'endogenous_action_accuracy': (
            endogenous_type_matches / endogenous_actions
            if endogenous_actions else None),
        'post_conversion_selected_merge_share': (
            selected_merge_shares / all_merge_shares
            if all_merge_shares > 0 else None),
        'inventory_path_cosine': _mean(cosines),
        'inventory_path_l1': _mean(l1s),
        'final_inventory_cosine': (
            cosine_similarity(inventory_vector(actual_path, markets),
                              inventory_vector(predicted_path, markets))
            if normalized else 1.0),
        'final_inventory_l1': (
            normalized_l1(inventory_vector(actual_path, markets),
                          inventory_vector(predicted_path, markets))
            if normalized else 0.0),
    }


def _mean(values: Iterable[float]) -> float | None:
    values = list(values)
    return sum(values) / len(values) if values else None


_MONTHS = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4,
    'may': 5, 'june': 6, 'july': 7, 'august': 8,
    'september': 9, 'october': 10, 'november': 11, 'december': 12,
}


def event_date(event: str) -> str | None:
    import re
    match = re.search(r'-on-([a-z]+)-(\d{1,2})-(\d{4})$', str(event or ''))
    if not match:
        return None
    month = _MONTHS.get(match.group(1).lower())
    if not month:
        return None
    return f'{int(match.group(3)):04d}-{month:02d}-{int(match.group(2)):02d}'


def _iter_json_rows(path: str | Path) -> Iterable[dict[str, Any]]:
    path = str(path)
    if path.endswith('.jsonl'):
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row
        return
    with open(path, encoding='utf-8') as handle:
        doc = json.load(handle)
    if isinstance(doc, list):
        rows = doc
    elif isinstance(doc, dict) and isinstance(doc.get('data'), list):
        rows = doc['data']
    else:
        rows = []
    for row in rows:
        if isinstance(row, dict):
            yield row


def load_ledger_events(path: str | Path) -> dict[str, dict[str, Any]]:
    out = {}
    for row in _iter_json_rows(path):
        event = str(row.get('event') or '')
        if event:
            out[event] = row
    return out


def load_decoded_conversions(path: str | Path
                             ) -> dict[tuple[str, str], dict[str, Any]]:
    out = {}
    for row in _iter_json_rows(path):
        event = str(row.get('event') or '')
        tx = _lower(row.get('tx'))
        if event and tx:
            out[(event, tx)] = row
    return out


def _expand_paths(paths: Iterable[str | Path]) -> list[str]:
    import glob
    out = []
    for raw in paths:
        text = str(raw)
        matches = sorted(glob.glob(text))
        if matches:
            out.extend(matches)
        elif Path(text).is_file():
            out.append(text)
    return list(dict.fromkeys(out))


def load_actions(activity_paths: Iterable[str | Path],
                 events: Iterable[str],
                 conversions: dict[tuple[str, str], dict[str, Any]],
                 *,
                 wallet: str = TARGET_WALLET) -> dict[str, list[dict[str, Any]]]:
    """Stream activity windows, retain target rows, and normalize actions."""
    wanted = set(events)
    wallet = wallet.lower()
    raw = []
    for path in _expand_paths(activity_paths):
        for row in _iter_json_rows(path):
            if _lower(row.get('proxyWallet')) != wallet:
                continue
            event = str(row.get('eventSlug') or row.get('event') or '')
            if event not in wanted:
                continue
            raw.append(row)
    deduped = dedupe_actions(raw)
    out: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in deduped:
        event = str(row.get('eventSlug') or row.get('event') or '')
        conversion = None
        if str(row.get('type') or '').upper() == 'CONVERSION':
            conversion = conversions.get((event, _lower(row.get('transactionHash'))))
        action = normalize_action(row, conversion)
        if action is not None:
            out[event].append(action)
    for event in out:
        out[event].sort(key=_normalized_order_key)
    return dict(out)


def _accuracy(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _aggregate(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [row for row in rows if row.get('evaluable')]
    selected = sum(int(row.get('selected_conditions') or 0) for row in rows)
    both = sum(int(row.get('both_sides_conditions') or 0) for row in rows)
    buy = sum(float(row.get('buy_shares') or 0.0) for row in rows)
    merge = sum(float(row.get('merge_shares') or 0.0) for row in rows)
    merge_actions = sum(int(row.get('merge_actions') or 0) for row in rows)
    merge_condition = sum(int(row.get('merge_condition_matches') or 0) for row in rows)
    merge_size = sum(int(row.get('merge_size_matches') or 0) for row in rows)
    merge_exact = sum(int(row.get('merge_exact') or 0) for row in rows)
    conversion_actions = sum(int(row.get('conversion_actions') or 0) for row in rows)
    conv_bits = sum(int(row.get('conversion_bits_matches') or 0) for row in rows)
    conv_amount = sum(int(row.get('conversion_amount_matches') or 0) for row in rows)
    conv_exact = sum(int(row.get('conversion_exact') or 0) for row in rows)
    conv_k_matches = sum(int(row.get('conversion_k_matches') or 0) for row in rows)
    endogenous = sum(int(row.get('endogenous_actions') or 0) for row in rows)
    endogenous_match = sum(int(row.get('endogenous_type_matches') or 0) for row in rows)
    post_selected = sum(float(row.get('post_conversion_selected_merge_shares') or 0.0)
                        for row in rows)
    post_all = sum(float(row.get('post_conversion_all_merge_shares') or 0.0)
                   for row in rows)
    conversion_k: collections.Counter[int] = collections.Counter()
    predicted_conversion_k: collections.Counter[int] = collections.Counter()
    for row in rows:
        for key, value in (row.get('conversion_k_counts') or {}).items():
            conversion_k[int(key)] += int(value)
        for key, value in (row.get('predicted_conversion_k_counts') or {}).items():
            predicted_conversion_k[int(key)] += int(value)
    cosines = [float(row['inventory_path_cosine']) for row in rows
               if row.get('inventory_path_cosine') is not None]
    l1s = [float(row['inventory_path_l1']) for row in rows
           if row.get('inventory_path_l1') is not None]
    final_cosines = [float(row['final_inventory_cosine']) for row in rows
                     if row.get('final_inventory_cosine') is not None]
    final_l1s = [float(row['final_inventory_l1']) for row in rows
                 if row.get('final_inventory_l1') is not None]
    delays = [float(value) for row in rows
              for value in (row.get('opposite_delays') or [])]
    return {
        'events': len(rows),
        'selected_conditions': selected,
        'both_sides_conditions': both,
        'pair_completion': both / selected if selected else None,
        'buy_shares': buy,
        'merge_shares': merge,
        'merge_buy_ratio': merge / buy if buy > 0 else None,
        'median_opposite_delay_hours': _median(delays),
        'merge_actions': merge_actions,
        'merge_condition_accuracy': _accuracy(merge_condition, merge_actions),
        'merge_size_accuracy': _accuracy(merge_size, merge_actions),
        'merge_exact_accuracy': _accuracy(merge_exact, merge_actions),
        'conversion_actions': conversion_actions,
        'conversion_bits_accuracy': _accuracy(conv_bits, conversion_actions),
        'conversion_amount_accuracy': _accuracy(conv_amount, conversion_actions),
        'conversion_exact_accuracy': _accuracy(conv_exact, conversion_actions),
        'conversion_k_accuracy': _accuracy(conv_k_matches, conversion_actions),
        'conversion_k_counts': dict(sorted(conversion_k.items())),
        'predicted_conversion_k_counts': dict(sorted(predicted_conversion_k.items())),
        'endogenous_actions': endogenous,
        'endogenous_action_accuracy': _accuracy(endogenous_match, endogenous),
        'post_conversion_selected_merge_share': (
            post_selected / post_all if post_all > 0 else None),
        'inventory_path_cosine': _mean(cosines),
        'inventory_path_l1': _mean(l1s),
        'final_inventory_cosine': _mean(final_cosines),
        'final_inventory_l1': _mean(final_l1s),
    }


def _percentile(values: Iterable[float], fraction: float) -> float:
    values = sorted(float(value) for value in values)
    if not values:
        raise ValueError('percentile of empty values')
    position = (len(values) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return values[lower]
    weight = position - lower
    return values[lower] * (1.0 - weight) + values[upper] * weight


def bootstrap_ci(values: Iterable[float], *,
                 n: int = 2000, seed: int = 20261104) -> list[float]:
    """Deterministic event-level percentile bootstrap interval."""
    values = [float(value) for value in values if value is not None]
    if not values:
        raise ValueError('bootstrap requires at least one value')
    rng = random.Random(int(seed))
    means = []
    for _ in range(int(n)):
        sample = [values[rng.randrange(len(values))] for _ in range(len(values))]
        means.append(sum(sample) / len(sample))
    return [_percentile(means, 0.025), _percentile(means, 0.975)]


def _event_metric_values(rows: Iterable[dict[str, Any]],
                         key: str) -> list[float]:
    values = []
    for row in rows:
        value = None
        if key == 'merge_exact_accuracy':
            actions = int(row.get('merge_actions') or 0)
            value = (int(row.get('merge_exact') or 0) / actions) if actions else None
        elif key == 'conversion_bits_accuracy':
            actions = int(row.get('conversion_actions') or 0)
            value = (int(row.get('conversion_bits_matches') or 0) / actions) if actions else None
        elif key == 'conversion_k_accuracy':
            actions = int(row.get('conversion_actions') or 0)
            value = (int(row.get('conversion_k_matches') or 0) / actions) if actions else None
        elif key == 'endogenous_action_accuracy':
            actions = int(row.get('endogenous_actions') or 0)
            value = (int(row.get('endogenous_type_matches') or 0) / actions) if actions else None
        else:
            value = row.get(key)
        if value is not None:
            values.append(float(value))
    return values


def _bootstrap_metrics(rows: Iterable[dict[str, Any]]) -> dict[str, list[float] | None]:
    rows = list(rows)
    out = {}
    for key in (
        'pair_completion', 'merge_buy_ratio', 'merge_exact_accuracy',
        'conversion_bits_accuracy', 'conversion_k_accuracy',
        'endogenous_action_accuracy', 'post_conversion_selected_merge_share',
        'inventory_path_cosine',
    ):
        values = _event_metric_values(rows, key)
        out[key] = bootstrap_ci(values) if values else None
    return out


def _render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def num(value: Any) -> str:
        return '—' if value is None else f'{float(value):.4f}'

    def money(value: Any) -> str:
        return '—' if value is None else f'{float(value):,.2f}'

    lines = [
        '# Target Action-Sequence Conditional Replay',
        '',
        '> Research-only behavioral replay. No settlement, fees, or PnL are read.',
        '',
        f"- status: `{result['status']}`",
        f"- verdict: `{result['verdict']}`",
        f"- sample: {result['sample']['start_date']}..{result['sample']['end_date']}",
        f"- target events selected from the ledger: **{result['events']['selected']}**",
        f"- events with actions: **{result['events']['with_actions']}**",
        f"- events with reconciled final inventory: **{result['events']['inventory_reconciled']}**",
        f"- evaluable events: **{result['events']['evaluable']}**",
        '',
        '## Conditional action rules',
        '',
        'The target BUYs and REDEEMs are treated as exogenous fills. At each',
        'observed MERGE/CONVERSION timestamp, the replay predicts the action from',
        'the current inventory only:',
        '',
        '- MERGE when the largest matched YES/NO inventory is at least 1 share;',
        '- otherwise CONVERT the pair of NO positions that maximizes immediate',
        '  mergeable shares;',
        '- conversion amount equals the smaller NO balance in the selected pair;',
        '- MERGE sweeps the full matched inventory on the chosen condition.',
        '',
        'This is a conditional action replay. It does **not** predict when a BUY',
        'fill will arrive, and it is not a PnL result.',
        '',
        '## Gate-style diagnostics',
        '',
        '| metric | development | validation | all |',
        '|---|---:|---:|---:|',
    ]
    for key, label in (
        ('pair_completion', 'pair completion'),
        ('merge_buy_ratio', 'merge / buy shares'),
        ('conversion_bits_accuracy', 'conversion bit exact'),
        ('conversion_k_accuracy', 'conversion k exact'),
        ('post_conversion_selected_merge_share', 'post-conversion selected merge'),
        ('inventory_path_cosine', 'inventory path cosine'),
    ):
        lines.append(
            f"| {label} | {pct(result['splits']['development'].get(key))} | "
            f"{pct(result['splits']['validation'].get(key))} | "
            f"{pct(result['all'].get(key))} |")
    lines += [
        '',
        '## Event bootstrap',
        '',
        '| metric | observed | event bootstrap 95% |',
        '|---|---:|---:|',
    ]
    for key, label in (
        ('pair_completion', 'pair completion'),
        ('merge_exact_accuracy', 'MERGE exact'),
        ('conversion_bits_accuracy', 'conversion bit exact'),
        ('conversion_k_accuracy', 'conversion k exact'),
        ('inventory_path_cosine', 'inventory path cosine'),
    ):
        interval = result['bootstrap_95'].get(key)
        interval_text = '—' if not interval else f"{pct(interval[0])}..{pct(interval[1])}"
        lines.append(f"| {label} | {pct(result['all'].get(key))} | {interval_text} |")
    lines += [
        '',
        '## Endogenous action accuracy',
        '',
        '| split | MERGE type | MERGE condition | MERGE size | MERGE exact | CONVERSION bits | CONVERSION amount | CONVERSION exact |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for split in ('development', 'validation', 'all'):
        row = result['splits'][split] if split != 'all' else result['all']
        lines.append(
            f"| {split} | {pct(row.get('endogenous_action_accuracy'))} | "
            f"{pct(row.get('merge_condition_accuracy'))} | "
            f"{pct(row.get('merge_size_accuracy'))} | "
            f"{pct(row.get('merge_exact_accuracy'))} | "
            f"{pct(row.get('conversion_bits_accuracy'))} | "
            f"{pct(row.get('conversion_amount_accuracy'))} | "
            f"{pct(row.get('conversion_exact_accuracy'))} |")
    lines += [
        '',
        '## Action counts',
        '',
        '| split | events | MERGE actions | CONVERSION actions | actual k | predicted k |',
        '|---|---:|---:|---:|---|---|',
    ]
    for split in ('development', 'validation', 'all'):
        row = result['splits'][split] if split != 'all' else result['all']
        lines.append(
            f"| {split} | {row.get('events', 0)} | {row.get('merge_actions', 0)} | "
            f"{row.get('conversion_actions', 0)} | "
            f"{row.get('conversion_k_counts', {})} | "
            f"{row.get('predicted_conversion_k_counts', {})} |")
    lines += [
        '',
        '## Date stability',
        '',
        '| date | events | pair completion | conversion bit exact | inventory cosine |',
        '|---|---:|---:|---:|---:|',
    ]
    for row in result.get('by_date', []):
        lines.append(
            f"| {row['date']} | {row.get('events', 0)} | "
            f"{pct(row.get('pair_completion'))} | "
            f"{pct(row.get('conversion_bits_accuracy'))} | "
            f"{pct(row.get('inventory_path_cosine'))} |")
    lines += [
        '',
        '## Draft gate evaluation',
        '',
        '| gate | threshold | observed | result |',
        '|---|---:|---:|---|',
    ]
    for gate in result['gates']:
        observed = gate.get('observed')
        threshold = gate.get('threshold')
        lines.append(
            f"| {gate['name']} | {threshold} | {observed} | "
            f"{'PASS' if gate['passed'] else 'FAIL/DATA_BLOCKED'} |")
    lines += [
        '',
        '## Interpretation boundary',
        '',
    ]
    for limitation in result['limitations']:
        lines.append(f'- {limitation}')
    lines.append('')
    return '\n'.join(lines)


def run(*,
        activity_paths: Iterable[str | Path],
        ledger_path: str | Path,
        conversions_path: str | Path,
        start_date: str,
        end_date: str,
        output_dir: str | Path,
        train_end: str | None = None,
        wallet: str = TARGET_WALLET,
        merge_threshold: float = 1.0,
        conversion_k: int | None = None,
        post_conversion_hours: float = 6.0,
        minimum_events: int = 30) -> dict[str, Any]:
    import json as _json
    from pathlib import Path

    ledger = load_ledger_events(ledger_path)
    conversions = load_decoded_conversions(conversions_path)
    selected = {
        event: row for event, row in ledger.items()
        if row.get('inventoryComplete') is True
        and event_date(event) is not None
        and str(start_date) <= str(event_date(event)) <= str(end_date)
    }
    actions_by_event = load_actions(
        activity_paths, selected, conversions, wallet=wallet)
    details = []
    for event, ledger_event in sorted(selected.items()):
        actions = actions_by_event.get(event, [])
        day = event_date(event)
        split = 'development' if train_end is None or day <= train_end else 'validation'
        row = analyze_event(
            event, actions, ledger_event.get('markets') or [],
            ledger_event=ledger_event, split=split,
            merge_threshold=merge_threshold, conversion_k=conversion_k,
            post_conversion_hours=post_conversion_hours)
        details.append(row)

    # Keep the raw delay lists out of the public JSON while retaining them for
    # aggregate medians.  Recompute them from the normalized action stream.
    for row in details:
        if not row.get('evaluable'):
            continue
        actions = actions_by_event.get(row['event'], [])
        by_cond: dict[str, dict[str, list[float]]] = collections.defaultdict(
            lambda: {'yes': [], 'no': []})
        for action in actions:
            if str(action.get('action') or '').startswith('BUY_'):
                side = str(action['action']).split('_', 1)[1].lower()
                by_cond[str(action.get('condition') or '')][side].append(
                    float(action.get('ts') or 0.0))
        delays = []
        for times in by_cond.values():
            if not (times['yes'] and times['no']):
                continue
            first_side = 'yes' if min(times['yes']) <= min(times['no']) else 'no'
            first_ts = min(times[first_side])
            opposite = 'no' if first_side == 'yes' else 'yes'
            later = [ts for ts in times[opposite] if ts >= first_ts]
            if later:
                delays.append((min(later) - first_ts) / 3600.0)
        row['opposite_delays'] = delays
        selected_conditions = {
            str(action.get('condition') or '') for action in actions
            if str(action.get('action') or '').startswith('BUY_')}
        selected_conditions.discard('')
        selected_merge = 0.0
        all_merge = 0.0
        horizon = float(post_conversion_hours) * 3600.0
        for index, action in enumerate(actions):
            if action.get('action') != 'CONVERSION':
                continue
            start = float(action.get('ts') or 0.0)
            for later in actions[index + 1:]:
                if float(later.get('ts') or 0.0) - start > horizon:
                    break
                if later.get('action') != 'MERGE':
                    continue
                size = float(later.get('size') or 0.0)
                all_merge += size
                if str(later.get('condition') or '') in selected_conditions:
                    selected_merge += size
        row['post_conversion_selected_merge_shares'] = selected_merge
        row['post_conversion_all_merge_shares'] = all_merge

    evaluable = [row for row in details
                 if row.get('evaluable') and row.get('inventory_reconciled')]
    development = [row for row in evaluable if row.get('split') == 'development']
    validation = [row for row in evaluable if row.get('split') == 'validation']
    all_summary = _aggregate(evaluable)
    bootstrap_95 = _bootstrap_metrics(evaluable)
    by_date = []
    grouped_by_date: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in evaluable:
        grouped_by_date[event_date(row['event'])].append(row)
    for day in sorted(grouped_by_date):
        item = _aggregate(grouped_by_date[day])
        item['date'] = day
        by_date.append(item)
    gates = []
    gates.append({
        'name': 'clean evaluable events',
        'key': 'evaluable_events',
        'threshold': int(minimum_events),
        'observed': len(evaluable),
        'passed': len(evaluable) >= int(minimum_events),
    })
    for name, key, threshold, direction in (
        ('pair completion', 'pair_completion', 0.60, 'min'),
        ('merge / buy shares', 'merge_buy_ratio', 0.15, 'min'),
        ('conversion bit exact', 'conversion_bits_accuracy', 0.50, 'min'),
        ('post-conversion selected merge', 'post_conversion_selected_merge_share', 0.95, 'min'),
        ('inventory path cosine', 'inventory_path_cosine', 0.75, 'min'),
    ):
        observed = all_summary.get(key)
        passed = observed is not None and (
            float(observed) >= threshold if direction == 'min' else float(observed) <= threshold)
        gates.append({'name': name, 'key': key, 'threshold': threshold,
                      'observed': observed, 'passed': passed})

    result = {
        'kind': 'target_action_sequence_conditional_replay',
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'verdict': (
            'DATA_BLOCKED_INSUFFICIENT_CLEAN_EVENTS'
            if len(evaluable) < int(minimum_events)
            else 'EXPLORATORY_RULES_SUPPORTED_NOT_PROMOTABLE'
            if all(gate['passed'] for gate in gates)
            else 'EXPLORATORY_RULES_NOT_SUPPORTED'),
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date, 'end_date': end_date,
            'train_end': train_end,
            'activity_paths': list(map(str, _expand_paths(activity_paths))),
            'ledger_path': str(ledger_path),
            'conversions_path': str(conversions_path),
            'wallet': wallet.lower(),
        },
        'rules': {
            'merge_threshold_shares': float(merge_threshold),
            'conversion_max_bits': None if conversion_k is None else int(conversion_k),
            'conversion_amount': 'minimum NO balance among selected bits',
            'conversion_bit_objective': 'maximize immediate mergeable shares',
            'post_conversion_hours': float(post_conversion_hours),
            'minimum_evaluable_events': int(minimum_events),
        },
        'events': {
            'selected': len(selected),
            'with_actions': sum(bool(actions_by_event.get(event)) for event in selected),
            'inventory_reconciled': sum(bool(row.get('inventory_reconciled'))
                                        for row in details),
            'evaluable': len(evaluable),
            'excluded_not_reconciled': sum(
                row.get('evaluable') and not row.get('inventory_reconciled')
                for row in details),
            'excluded_replay_error': sum(not row.get('evaluable') for row in details),
            'minimum_required': int(minimum_events),
            'sample_gate_passed': len(evaluable) >= int(minimum_events),
        },
        'splits': {
            'development': _aggregate(development),
            'validation': _aggregate(validation),
        },
        'all': all_summary,
        'bootstrap_95': bootstrap_95,
        'by_date': by_date,
        'merge': {
            'actions': all_summary['merge_actions'],
            'condition_accuracy': all_summary['merge_condition_accuracy'],
            'size_accuracy': all_summary['merge_size_accuracy'],
            'exact_accuracy': all_summary['merge_exact_accuracy'],
        },
        'conversion': {
            'actions': all_summary['conversion_actions'],
            'bits_accuracy': all_summary['conversion_bits_accuracy'],
            'amount_accuracy': all_summary['conversion_amount_accuracy'],
            'exact_accuracy': all_summary['conversion_exact_accuracy'],
            'k_accuracy': all_summary['conversion_k_accuracy'],
            'k_counts': all_summary['conversion_k_counts'],
            'predicted_k_counts': all_summary['predicted_conversion_k_counts'],
        },
        'inventory': {
            'path_cosine': all_summary['inventory_path_cosine'],
            'path_l1': all_summary['inventory_path_l1'],
            'final_cosine': all_summary['final_inventory_cosine'],
            'final_l1': all_summary['final_inventory_l1'],
        },
        'gates': gates,
        'details': details,
        'limitations': [
            'The replay is conditional on observed target action timestamps; it does not predict fill arrival.',
            'BUYs and REDEEMs are treated as exogenous target fills, not as a causal strategy.',
            'Public fills do not contain order submissions, cancels, replaces, or queue position.',
            'The development/validation split is post-hoc and exploratory, not a pristine holdout.',
            'The sample overlaps prior target research and is not a PnL holdout.',
            'No settlement outcome, fee, markout, or PnL is read.',
            'CONVERSION is value-neutral inventory reshaping; it is not alpha.',
            'MERGE is capital recycling; it is not alpha.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        _json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True,
                        help='activity JSON/JSONL path or glob; repeatable')
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--conversions', required=True)
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--train-end', default=None)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--wallet', default=TARGET_WALLET)
    parser.add_argument('--merge-threshold', type=float, default=1.0)
    parser.add_argument('--conversion-k', type=int, default=None,
                        help='optional maximum number of conversion bits; default: all eligible bits')
    parser.add_argument('--post-conversion-hours', type=float, default=6.0)
    parser.add_argument('--minimum-events', type=int, default=30)
    args = parser.parse_args()
    result = run(
        activity_paths=args.activity, ledger_path=args.ledger,
        conversions_path=args.conversions, start_date=args.start_date,
        end_date=args.end_date, output_dir=args.output_dir,
        train_end=args.train_end, wallet=args.wallet,
        merge_threshold=args.merge_threshold, conversion_k=args.conversion_k,
        post_conversion_hours=args.post_conversion_hours,
        minimum_events=args.minimum_events)
    print(json.dumps({
        'status': result['status'], 'verdict': result['verdict'],
        'events': result['events'], 'all': result['all'],
        'gates': result['gates'],
    }, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
