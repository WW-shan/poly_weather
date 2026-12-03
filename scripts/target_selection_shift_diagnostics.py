#!/usr/bin/env python3
"""Causal feature-shift diagnostics for target selection replication.

This module is descriptive.  It does not add a trading gate, change a frozen
protocol, or claim that any feature is a profitable signal.  Features are
derived only from information available at or before the signal's causal book
snapshot; settlement labels are attached later for evaluation.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Sequence

_CITY_RE = re.compile(r'^(?:highest|lowest)-temperature-in-(.+?)-on-', re.I)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _clean_count(value: Any) -> float | None:
    number = _finite(value)
    if number is None:
        return None
    return 0.0 if abs(number) < 1e-9 else number


def _parse_date(value: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _city_from_event(event: Any) -> str:
    match = _CITY_RE.match(str(event or ''))
    return match.group(1).strip().lower() if match else 'unknown'


def extract_signal_features(signal: dict[str, Any]) -> dict[str, Any]:
    """Extract decision-time features from one frozen Stage-T/U signal.

    The input signal already contains the target order and the first causal
    book snapshot after the 30s copy delay.  No settlement field is read.
    """
    book = signal.get('book')
    book = book if isinstance(book, dict) else {}
    target_size = _finite(signal.get('target_size'))
    signal_price = _finite(signal.get('signal_price'))
    yes_bid = _finite(book.get('yes_bid'))
    yes_ask = _finite(book.get('yes_ask'))
    yes_bid_sz = _finite(book.get('yes_bid_sz'))
    yes_ask_sz = _finite(book.get('yes_ask_sz'))

    spread = yes_ask - yes_bid if yes_ask is not None and yes_bid is not None else None
    yes_mid = ((yes_ask + yes_bid) / 2.0
               if yes_ask is not None and yes_bid is not None else None)
    ask_depth_ratio = (
        yes_ask_sz / target_size
        if yes_ask_sz is not None and target_size is not None and target_size > 0
        else None
    )
    bid_depth_ratio = (
        yes_bid_sz / target_size
        if yes_bid_sz is not None and target_size is not None and target_size > 0
        else None
    )

    prior_yes = _clean_count(signal.get('prior_yes')) or 0.0
    prior_no = _clean_count(signal.get('prior_no')) or 0.0
    prior_total = prior_yes + prior_no
    prior_yes_share = prior_yes / prior_total if prior_total > 0 else None

    markets = signal.get('markets')
    markets = markets if isinstance(markets, list) else []
    cond = str(signal.get('cond') or '').lower()
    ladder_idx = None
    for market in markets:
        if not isinstance(market, dict):
            continue
        if str(market.get('conditionId') or '').lower() == cond:
            try:
                ladder_idx = int(market.get('idx'))
            except (TypeError, ValueError):
                ladder_idx = None
            break
    ladder_size = len(markets) if markets else None
    ladder_position = None
    distance_from_center = None
    if ladder_idx is not None and ladder_size:
        ladder_position = (
            ladder_idx / (ladder_size - 1) if ladder_size > 1 else 0.5)
        distance_from_center = abs(ladder_idx - (ladder_size - 1) / 2.0)

    signal_date = _parse_date(signal.get('_signal_date'))
    event_date = _parse_date(signal.get('_event_date'))
    days_to_event = (
        (event_date - signal_date).days
        if signal_date is not None and event_date is not None else None)

    signal_ts = _finite(signal.get('signal_ts'))
    signal_hour = None
    signal_weekday = None
    if signal_ts is not None:
        moment = dt.datetime.fromtimestamp(signal_ts, tz=dt.timezone.utc)
        signal_hour = moment.hour
        signal_weekday = moment.weekday()

    return {
        'event': str(signal.get('event') or ''),
        'cond': cond,
        'signal_ts': signal_ts,
        'signal_date': signal.get('_signal_date'),
        'event_date': signal.get('_event_date'),
        'side': str(signal.get('side') or '').lower(),
        'signal_price': signal_price,
        'target_size': target_size,
        'book_available': isinstance(signal.get('book'), dict),
        'book_wait': _finite(signal.get('book_wait')),
        'yes_bid': yes_bid,
        'yes_ask': yes_ask,
        'yes_mid': yes_mid,
        'spread': spread,
        'yes_bid_sz': yes_bid_sz,
        'yes_ask_sz': yes_ask_sz,
        'ask_depth_ratio': ask_depth_ratio,
        'bid_depth_ratio': bid_depth_ratio,
        'target_price_gap_to_ask': (
            signal_price - yes_ask
            if signal_price is not None and yes_ask is not None else None),
        'target_price_gap_to_mid': (
            signal_price - yes_mid
            if signal_price is not None and yes_mid is not None else None),
        'target_price_gap_to_bid': (
            signal_price - yes_bid
            if signal_price is not None and yes_bid is not None else None),
        'prior_yes': prior_yes,
        'prior_no': prior_no,
        'prior_total': prior_total,
        'prior_yes_share': prior_yes_share,
        'prior_yes_buy_count': _clean_count(signal.get('prior_yes_buy_count')) or 0.0,
        'prior_no_buy_count': _clean_count(signal.get('prior_no_buy_count')) or 0.0,
        'prior_conversion_count': _clean_count(signal.get('prior_conversion_count')) or 0.0,
        'prior_merge_count': _clean_count(signal.get('prior_merge_count')) or 0.0,
        'inventory_context': str(signal.get('inventory_context') or ''),
        'prior_buy_context': str(signal.get('prior_buy_context') or ''),
        'prior_conversion_context': str(signal.get('prior_conversion_context') or ''),
        'prior_merge_context': str(signal.get('prior_merge_context') or ''),
        'ladder_idx': ladder_idx,
        'ladder_size': ladder_size,
        'ladder_position': ladder_position,
        'distance_from_center': distance_from_center,
        'days_to_event': days_to_event,
        'signal_hour': signal_hour,
        'signal_weekday': signal_weekday,
        'city': _city_from_event(signal.get('event')),
    }


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _variance(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    return sum((value - mean) ** 2 for value in values) / len(values)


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


def _distribution_summary(rows: Sequence[dict[str, Any]], feature: str) -> dict[str, Any]:
    values = [float(row[feature]) for row in rows if _finite(row.get(feature)) is not None]
    total = len(rows)
    missing = total - len(values)
    return {
        'count': len(values),
        'missing': missing,
        'missing_rate': missing / total if total else 0.0,
        'mean': _mean(values),
        'std': math.sqrt(_variance(values)) if _variance(values) is not None else None,
        'min': min(values) if values else None,
        'p10': _quantile(values, 0.10),
        'p50': _quantile(values, 0.50),
        'p90': _quantile(values, 0.90),
        'max': max(values) if values else None,
    }


def compare_feature_distributions(
    historical: Sequence[dict[str, Any]],
    forward: Sequence[dict[str, Any]],
    features: Iterable[str],
) -> dict[str, dict[str, Any]]:
    """Compare causal feature distributions without making a selection rule."""
    out: dict[str, dict[str, Any]] = {}
    for feature in features:
        hist = _distribution_summary(historical, feature)
        fwd = _distribution_summary(forward, feature)
        hist_values = [float(row[feature]) for row in historical
                       if _finite(row.get(feature)) is not None]
        fwd_values = [float(row[feature]) for row in forward
                      if _finite(row.get(feature)) is not None]
        hist_var = _variance(hist_values)
        fwd_var = _variance(fwd_values)
        smd = None
        if (hist['mean'] is not None and fwd['mean'] is not None
                and hist_var is not None and fwd_var is not None):
            pooled = (hist_var + fwd_var) / 2.0
            if pooled > 0:
                smd = (fwd['mean'] - hist['mean']) / math.sqrt(pooled)
        out[feature] = {
            'historical': hist,
            'forward': fwd,
            'missing_rate_historical': hist['missing_rate'],
            'missing_rate_forward': fwd['missing_rate'],
            'standardized_mean_difference': smd,
        }
    return out


def _bin_label(edges: Sequence[float], index: int) -> str:
    left = edges[index]
    right = edges[index + 1]
    closing = ']' if index == len(edges) - 2 else ')'
    return f'[{float(left)}, {float(right)}{closing}'


def _bin_index(edges: Sequence[float], value: float) -> int:
    if value < edges[0]:
        return 0
    if value >= edges[-1]:
        return len(edges) - 2
    return max(0, min(len(edges) - 2, bisect.bisect_right(edges, value) - 1))


def event_level_bin_stats(
    rows: Sequence[dict[str, Any]],
    *,
    feature: str,
    edges: Sequence[float],
) -> dict[str, Any]:
    """Aggregate fill rows into feature bins, keeping event clustering explicit."""
    edge_values = tuple(float(edge) for edge in edges)
    if len(edge_values) < 2 or any(
            edge_values[i] >= edge_values[i + 1]
            for i in range(len(edge_values) - 1)):
        raise ValueError('edges must be strictly increasing')
    buckets: list[dict[str, Any]] = []
    for index in range(len(edge_values) - 1):
        buckets.append({
            'label': _bin_label(edge_values, index),
            'fills': 0,
            'resolved_fills': 0,
            'unresolved_fills': 0,
            'buy_shares': 0.0,
            'resolved_buy_shares': 0.0,
            'events': 0,
            'event_net_worst': defaultdict(float),
            'event_resolved_pnl': defaultdict(float),
        })
    missing = {
        'fills': 0,
        'resolved_fills': 0,
        'unresolved_fills': 0,
        'buy_shares': 0.0,
        'resolved_buy_shares': 0.0,
        'events': 0,
        'event_net_worst': defaultdict(float),
        'event_resolved_pnl': defaultdict(float),
    }
    for row in rows:
        value = _finite(row.get(feature))
        target = missing if value is None else buckets[_bin_index(edge_values, value)]
        target['fills'] += 1
        target['buy_shares'] += float(row.get('size') or 0.0)
        if row.get('resolved'):
            target['resolved_fills'] += 1
            target['resolved_buy_shares'] += float(row.get('size') or 0.0)
        else:
            target['unresolved_fills'] += 1
        event = str(row.get('event') or '')
        target['event_net_worst'][event] += float(row.get('net_worst') or 0.0)
        target['event_resolved_pnl'][event] += float(row.get('pnl') or 0.0)

    def compact(bucket: dict[str, Any]) -> dict[str, Any]:
        event_net = dict(bucket['event_net_worst'])
        event_resolved = dict(bucket['event_resolved_pnl'])
        return {
            'label': bucket.get('label', 'missing'),
            'fills': bucket['fills'],
            'resolved_fills': bucket['resolved_fills'],
            'unresolved_fills': bucket['unresolved_fills'],
            'buy_shares': bucket['buy_shares'],
            'resolved_buy_shares': bucket['resolved_buy_shares'],
            'events': len(event_net),
            'event_net_worst_sum': sum(event_net.values()),
            'event_resolved_pnl_sum': sum(event_resolved.values()),
            'event_net_worst': event_net,
            'event_resolved_pnl': event_resolved,
        }

    return {
        'feature': feature,
        'edges': list(edge_values),
        'bins': [compact(bucket) for bucket in buckets],
        'missing': compact(missing),
    }


def _same_number(left: Any, right: Any, tolerance: float = 1e-9) -> bool:
    left_number = _finite(left)
    right_number = _finite(right)
    return (
        left_number is not None
        and right_number is not None
        and abs(left_number - right_number) <= tolerance
    )


def attach_features_to_fills(
    signals: Sequence[dict[str, Any]],
    fills: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Join simulated fills back to their signal's causal feature row."""
    by_event: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    event_counts: dict[str, int] = defaultdict(int)
    for signal in signals:
        event = str(signal.get('event') or '')
        index = event_counts[event]
        event_counts[event] += 1
        by_event[event].append((index, extract_signal_features(signal)))

    out: list[dict[str, Any]] = []
    for fill in fills:
        event = str(fill.get('event') or '')
        try:
            request_index = int(fill['request_index'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{event}: invalid fill request_index') from exc
        candidates = by_event.get(event) or []
        if request_index < 0 or request_index >= len(candidates):
            raise ValueError(f'{event}: fill request_index cannot be mapped')
        features = candidates[request_index][1]
        if str(fill.get('cond') or '').lower() != str(features['cond']):
            raise ValueError(f'{event}: fill cond does not match signal')
        if not _same_number(fill.get('signal_price'), features['signal_price']):
            raise ValueError(f'{event}: fill signal_price does not match signal')
        if not _same_number(fill.get('target_size'), features['target_size']):
            raise ValueError(f'{event}: fill target_size does not match signal')
        row = dict(fill)
        row['features'] = features
        for key, value in features.items():
            row.setdefault(key, value)
        out.append(row)
    return out


def historical_quantile_edges(
    values: Iterable[Any], *, n_bins: int = 4
) -> list[float] | None:
    """Return historical quantile cut points for descriptive binning."""
    if n_bins < 1:
        raise ValueError('n_bins must be positive')
    numbers = sorted(
        number for value in values
        if (number := _finite(value)) is not None
    )
    if len(set(numbers)) < 2:
        return None
    edges: list[float] = []
    for index in range(n_bins + 1):
        edge = _quantile(numbers, index / n_bins)
        assert edge is not None
        if not edges or abs(edge - edges[-1]) > 1e-12:
            edges.append(edge)
    return edges if len(edges) >= 2 else None


def categorical_shift(
    historical: Sequence[dict[str, Any]],
    forward: Sequence[dict[str, Any]],
    feature: str,
) -> dict[str, Any]:
    """Compare category shares in two samples without selecting a subset."""
    def counts(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
        out: dict[str, int] = defaultdict(int)
        for row in rows:
            out[str(row.get(feature) or '')] += 1
        return dict(out)

    hist_counts = counts(historical)
    fwd_counts = counts(forward)
    categories = sorted(set(hist_counts) | set(fwd_counts))
    hist_total = sum(hist_counts.values())
    fwd_total = sum(fwd_counts.values())
    hist_shares = {
        category: hist_counts.get(category, 0) / hist_total if hist_total else 0.0
        for category in categories
    }
    fwd_shares = {
        category: fwd_counts.get(category, 0) / fwd_total if fwd_total else 0.0
        for category in categories
    }
    return {
        'feature': feature,
        'historical_counts': {key: hist_counts.get(key, 0) for key in categories},
        'forward_counts': {key: fwd_counts.get(key, 0) for key in categories},
        'historical': hist_shares,
        'forward': fwd_shares,
        'difference_forward_minus_historical': {
            key: fwd_shares[key] - hist_shares[key] for key in categories
        },
    }


def _load_jsonl_rows(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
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
            rows.append(row)
    return rows


def load_target_order_economics(
    signals: Sequence[dict[str, Any]],
    orders_path: str | Path,
    fills_path: str | Path,
    *,
    fee_units_per_cash: float = 1_000_000.0,
) -> list[dict[str, Any]]:
    """Load actual target order shares, cost, and fee for every signal.

    The Stage-T signal's ``target_size`` is the source order's total shares.
    The source order and target fill fee are therefore reconciled against the
    signal rather than approximated from the copy simulation.
    """
    orders: dict[str, dict[str, Any]] = {}
    for row in _load_jsonl_rows(orders_path):
        order_hash = str(row.get('order_hash') or '').lower()
        if not order_hash:
            continue
        if order_hash in orders:
            raise ValueError(f'duplicate source order hash: {order_hash}')
        orders[order_hash] = row

    if fee_units_per_cash <= 0:
        raise ValueError('fee_units_per_cash must be positive')
    fees: dict[str, float] = defaultdict(float)
    for row in _load_jsonl_rows(fills_path):
        if not row.get('target_order'):
            continue
        order_hash = str(row.get('order_hash') or '').lower()
        fee = _finite(row.get('fee'))
        if order_hash and fee is not None:
            fees[order_hash] += fee / float(fee_units_per_cash)

    out: list[dict[str, Any]] = []
    owner: dict[str, int] = {}
    for signal_index, signal in enumerate(signals):
        raw_hashes = signal.get('source_order_hashes')
        if not raw_hashes:
            raw_hashes = [signal.get('source_order_hash')]
        hashes = [str(value).lower() for value in raw_hashes if value]
        if not hashes:
            raise ValueError(f'signal {signal_index}: missing source order hash')
        shares = cost = fee = 0.0
        for order_hash in dict.fromkeys(hashes):
            if order_hash in owner:
                raise ValueError(
                    f'duplicate target order {order_hash} across signals '
                    f'{owner[order_hash]} and {signal_index}')
            owner[order_hash] = signal_index
            order = orders.get(order_hash)
            if order is None:
                raise ValueError(f'signal {signal_index}: source order missing')
            if str(order.get('side') or '').lower() != 'buy':
                raise ValueError(f'signal {signal_index}: source order is not a buy')
            if str(order.get('role') or '').lower() != 'taker':
                raise ValueError(f'signal {signal_index}: source order is not a taker')
            condition = str(order.get('condition') or '').lower()
            if condition and condition != str(signal.get('cond') or '').lower():
                raise ValueError(f'signal {signal_index}: source order condition mismatch')
            order_shares = _finite(order.get('total_shares'))
            order_cost = _finite(order.get('total_cost'))
            if order_shares is None or order_cost is None or order_shares <= 0:
                raise ValueError(f'signal {signal_index}: invalid source order economics')
            shares += order_shares
            cost += order_cost
            fee += fees.get(order_hash, 0.0)
        if not _same_number(shares, signal.get('target_size')):
            raise ValueError(f'signal {signal_index}: target_size does not match source order')
        target_vwap = cost / shares if shares > 0 else None
        if not _same_number(target_vwap, signal.get('signal_price')):
            raise ValueError(f'signal {signal_index}: signal_price does not match source order')
        out.append({
            'target_shares': shares,
            'target_cost': cost,
            'target_fee': fee,
            'target_vwap': target_vwap,
        })
    return out


def build_target_signal_rows(
    signals: Sequence[dict[str, Any]],
    economics: Sequence[dict[str, Any]],
    outcomes: dict[str, bool],
    features: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Attach exact target-order economics and settlement state to signals."""
    if not (len(signals) == len(economics) == len(features)):
        raise ValueError('signals, economics, and features must have equal length')
    out: list[dict[str, Any]] = []
    for signal, economic, feature in zip(signals, economics, features):
        cond = str(signal.get('cond') or '').lower()
        outcome = outcomes.get(cond)
        resolved = cond in outcomes and outcome is not None
        shares = float(economic['target_shares'])
        cost = float(economic['target_cost'])
        fee = float(economic['target_fee'])
        payout = shares if outcome is True else 0.0
        net_worst = payout - cost - fee
        net_best = net_worst if resolved else shares - cost - fee
        row = dict(feature)
        row.update({
            'event': str(signal.get('event') or ''),
            'cond': cond,
            'signal_ts': _finite(signal.get('signal_ts')),
            'signal_date': signal.get('_signal_date'),
            'event_date': signal.get('_event_date'),
            'side': str(signal.get('side') or '').lower(),
            'size': shares,
            'price': float(economic['target_vwap']),
            'target_shares': shares,
            'target_cost': cost,
            'target_fee': fee,
            'target_vwap': float(economic['target_vwap']),
            'resolved': resolved,
            'outcome_yes': outcome,
            'payout': payout,
            'net_worst': net_worst,
            'net_best': net_best,
            'pnl': net_worst if resolved else 0.0,
        })
        out.append(row)
    return out


NUMERIC_FEATURES = (
    'signal_price', 'target_size', 'yes_mid', 'spread',
    'yes_bid_sz', 'yes_ask_sz', 'ask_depth_ratio', 'bid_depth_ratio',
    'target_price_gap_to_ask', 'target_price_gap_to_mid',
    'target_price_gap_to_bid', 'book_wait',
    'prior_yes', 'prior_no', 'prior_total', 'prior_yes_share',
    'prior_yes_buy_count', 'prior_no_buy_count',
    'prior_conversion_count', 'prior_merge_count',
    'ladder_idx', 'ladder_size', 'ladder_position',
    'distance_from_center', 'days_to_event', 'signal_hour',
)
CATEGORICAL_FEATURES = (
    'inventory_context', 'prior_buy_context',
    'prior_conversion_context', 'prior_merge_context', 'city',
)


def _sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _bootstrap_ci(values: Iterable[float], *, n: int = 2000,
                  seed: int = 20261104) -> list[float] | None:
    """Bootstrap the event-level mean with a fixed, reproducible seed.

    ``random.choices`` performs the same with-replacement resample as a
    per-element ``randrange`` loop, but it avoids allocating one Python list of
    indices for every replicate.  The latter made the full diagnostic spend
    almost all of its runtime in nested Python loops.
    """
    numbers = [float(value) for value in values if _finite(value) is not None]
    if not numbers:
        return None
    rng = random.Random(int(seed))
    means = []
    size = len(numbers)
    for _ in range(int(n)):
        means.append(sum(rng.choices(numbers, k=size)) / size)
    means.sort()
    return [_quantile(means, 0.025), _quantile(means, 0.975)]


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
        'top1_event_share': positive[0] / positive_total if positive_total > 0 else None,
        'top5_event_share': sum(positive[:5]) / positive_total if positive_total > 0 else None,
        'leave_top1_net': total - (positive[0] if positive else 0.0),
        'leave_top5_net': total - sum(positive[:5]),
    }


def _enrich_bin(bucket: dict[str, Any]) -> dict[str, Any]:
    event_net = {
        str(event): float(value)
        for event, value in (bucket.get('event_net_worst') or {}).items()
    }
    event_resolved = {
        str(event): float(value)
        for event, value in (bucket.get('event_resolved_pnl') or {}).items()
    }
    concentration = _concentration(event_net)
    resolved_concentration = _concentration(event_resolved)
    shares = float(bucket.get('buy_shares') or 0.0)
    resolved_shares = float(bucket.get('resolved_buy_shares') or 0.0)
    bucket = dict(bucket)
    bucket.update({
        'bootstrap_95_net_worst': _bootstrap_ci(event_net.values()),
        'bootstrap_95_resolved_pnl': _bootstrap_ci(event_resolved.values()),
        'unit_edge_worst': (
            float(bucket.get('event_net_worst_sum') or 0.0) / shares
            if shares > 0 else None),
        'resolved_unit': (
            float(bucket.get('event_resolved_pnl_sum') or 0.0) / resolved_shares
            if resolved_shares > 0 else None),
        'worst_concentration': concentration,
        'resolved_concentration': resolved_concentration,
    })
    return bucket


def _enrich_bin_stats(stats: dict[str, Any]) -> dict[str, Any]:
    out = dict(stats)
    out['bins'] = [_enrich_bin(bucket) for bucket in stats.get('bins', [])]
    out['missing'] = _enrich_bin(stats.get('missing', {}))
    return out


def _summarize_target_rows(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    resolved_rows = [row for row in rows if row.get('resolved')]
    shares = sum(float(row['size']) for row in rows)
    resolved_shares = sum(float(row['size']) for row in resolved_rows)
    conditions = {str(row['cond']) for row in rows}
    resolved_conditions = {str(row['cond']) for row in resolved_rows}
    events = {str(row['event']) for row in rows}
    resolved_events = {str(row['event']) for row in resolved_rows}
    net_worst = sum(float(row['net_worst']) for row in rows)
    net_best = sum(float(row['net_best']) for row in rows)
    resolved_pnl = sum(float(row['pnl']) for row in resolved_rows)
    return {
        'orders': len(rows),
        'events': len(events),
        'conditions': len(conditions),
        'resolved_orders': len(resolved_rows),
        'unresolved_orders': len(rows) - len(resolved_rows),
        'resolved_events': len(resolved_events),
        'resolved_conditions': len(resolved_conditions),
        'coverage': len(resolved_conditions) / len(conditions) if conditions else None,
        'shares': shares,
        'cost': sum(float(row['target_cost']) for row in rows),
        'fee': sum(float(row['target_fee']) for row in rows),
        'payout': sum(float(row['payout']) for row in rows),
        'net_worst': net_worst,
        'net_best': net_best,
        'unit_edge_worst': net_worst / shares if shares > 0 else None,
        'resolved_shares': resolved_shares,
        'resolved_pnl': resolved_pnl,
        'resolved_unit': resolved_pnl / resolved_shares if resolved_shares > 0 else None,
    }


def _summarize_copy_rows(
    rows: Sequence[dict[str, Any]], summary: dict[str, Any]
) -> dict[str, Any]:
    resolved_rows = [row for row in rows if row.get('resolved')]
    resolved_shares = sum(float(row['size']) for row in resolved_rows)
    resolved_pnl = sum(float(row['pnl']) for row in resolved_rows)
    return {
        'fills': int(summary.get('fills') or 0),
        'fill_details': len(rows),
        'events_with_fills': int(summary.get('events_with_fills') or 0),
        'shares': float(summary.get('buy_shares') or 0.0),
        'cost': float(summary.get('buy_cost') or 0.0),
        'net_worst': float(summary.get('net_worst') or 0.0),
        'net_best': float(summary.get('net_best') or 0.0),
        'unit_edge_worst': summary.get('unit_edge'),
        'coverage': summary.get('coverage'),
        'request_coverage': summary.get('request_coverage'),
        'resolved_fills': len(resolved_rows),
        'unresolved_fills': len(rows) - len(resolved_rows),
        'resolved_shares': resolved_shares,
        'resolved_pnl': resolved_pnl,
        'resolved_unit': resolved_pnl / resolved_shares if resolved_shares > 0 else None,
        'unresolved_cost': float(summary.get('unresolved_cost') or 0.0),
    }


def _calendar_counts(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    def counts(field: str) -> dict[str, int]:
        return dict(Counter(str(row.get(field)) for row in rows))

    return {
        'signal_dates': counts('signal_date'),
        'event_dates': counts('event_date'),
        'weekdays': counts('signal_weekday'),
    }


def _feature_summary(
    historical: dict[str, Any], forward: dict[str, Any]
) -> dict[str, Any]:
    signal_shift = compare_feature_distributions(
        historical['target_rows'], forward['target_rows'], NUMERIC_FEATURES)
    copy_shift = compare_feature_distributions(
        historical['copy_rows'], forward['copy_rows'], NUMERIC_FEATURES)
    resolved_copy_shift = compare_feature_distributions(
        [row for row in historical['copy_rows'] if row.get('resolved')],
        [row for row in forward['copy_rows'] if row.get('resolved')],
        NUMERIC_FEATURES,
    )
    top = sorted(
        (
            {
                'feature': feature,
                'standardized_mean_difference': values['standardized_mean_difference'],
                'historical_mean': values['historical']['mean'],
                'forward_mean': values['forward']['mean'],
            }
            for feature, values in signal_shift.items()
            if values['standardized_mean_difference'] is not None
        ),
        key=lambda row: abs(row['standardized_mean_difference']),
        reverse=True,
    )
    return {
        'signal_features': signal_shift,
        'copy_fill_features': copy_shift,
        'resolved_copy_fill_features': resolved_copy_shift,
        'categorical_signal': {
            feature: categorical_shift(
                historical['target_rows'], forward['target_rows'], feature)
            for feature in CATEGORICAL_FEATURES
        },
        'categorical_copy': {
            feature: categorical_shift(
                historical['copy_rows'], forward['copy_rows'], feature)
            for feature in CATEGORICAL_FEATURES
        },
        'calendar': {
            'historical': _calendar_counts(historical['target_rows']),
            'forward': _calendar_counts(forward['target_rows']),
        },
        'top_absolute_smd': top,
        'notes': [
            'SMD is descriptive and is not a gate or a candidate parameter.',
            'Calendar fields are sample-boundary metadata, not trading features.',
            'Feature bins use historical target-signal quantiles and are applied unchanged to forward.',
        ],
    }


def _binned_outcomes(
    historical: dict[str, Any], forward: dict[str, Any]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for feature in NUMERIC_FEATURES:
        edges = historical_quantile_edges(
            [row.get(feature) for row in historical['target_rows']], n_bins=4)
        if edges is None:
            continue
        entry = {
            'edges': edges,
            'edges_source': 'historical_target_signal_quantiles',
            'descriptive_only': True,
            'target': {},
            'copy': {},
        }
        for label, sample in (('historical', historical), ('forward', forward)):
            entry['target'][label] = _enrich_bin_stats(event_level_bin_stats(
                sample['target_rows'], feature=feature, edges=edges))
            entry['copy'][label] = _enrich_bin_stats(event_level_bin_stats(
                sample['copy_rows'], feature=feature, edges=edges))
        out[feature] = entry
    return out


def _load_sample(
    label: str,
    config: dict[str, Path],
    *,
    tic: Any,
    tfc: Any,
    tira: Any,
) -> dict[str, Any]:
    signals = list(tic._load_jsonl(config['signals']))
    outcomes = tfc.load_outcomes(config['outcomes'])
    result_doc = json.loads(Path(config['result']).read_text(encoding='utf-8'))
    audit_doc = json.loads(Path(config['audit']).read_text(encoding='utf-8'))
    expected = tira._load_expected_summary(config['result'])
    sample_meta = result_doc.get('sample') or {}
    orders_path = sample_meta.get('orders_path')
    fills_path = sample_meta.get('fills_path')
    if not orders_path or not fills_path:
        raise ValueError(f'{label}: result sample lacks orders/fills paths')

    summary, event_results, _ = tic.simulate_full_requests(
        signals, outcomes, fee_per_share=0.0)
    reproduction = tic._compare_summary(summary, expected)
    copy_rows_raw = tira.build_fill_rows(signals, event_results)
    copy_rows = attach_features_to_fills(signals, copy_rows_raw)
    economics = load_target_order_economics(signals, orders_path, fills_path)
    features = [extract_signal_features(signal) for signal in signals]
    target_rows = build_target_signal_rows(
        signals, economics, outcomes, features)
    target = _summarize_target_rows(target_rows)
    copy = _summarize_copy_rows(copy_rows, summary)
    copy['copy_to_target_share_ratio'] = (
        copy['shares'] / target['shares'] if target['shares'] > 0 else None)
    copy['target_minus_copy_net_worst'] = target['net_worst'] - copy['net_worst']

    audit_copy = audit_doc.get('copy') or {}
    audit_target = audit_doc.get('target_selected_orders') or {}
    book_causal = True
    delay_causal = True
    for signal in signals:
        signal_ts = _finite(signal.get('signal_ts'))
        exec_ts = _finite(signal.get('exec_ts'))
        if signal_ts is None or exec_ts is None or abs((exec_ts - signal_ts) - 30.0) > 1e-9:
            delay_causal = False
        book = signal.get('book')
        if isinstance(book, dict):
            book_ts = _finite(book.get('ts'))
            wait = _finite(signal.get('book_wait'))
            if book_ts is None or exec_ts is None or book_ts + 1e-9 < exec_ts:
                book_causal = False
            if wait is not None and wait < -1e-9:
                book_causal = False
    checks = {
        'copy_reproduction_matches': bool(reproduction.get('matches')),
        'copy_fill_count_matches_summary': len(copy_rows) == int(summary.get('fills') or 0),
        'copy_fills_match_audit': int(summary.get('fills') or 0) == int(audit_copy.get('fills') or 0),
        'copy_shares_match_audit': abs(
            float(summary.get('buy_shares') or 0.0) - float(audit_copy.get('shares') or 0.0)) <= 1e-6,
        'copy_net_matches_audit': abs(
            float(summary.get('net_worst') or 0.0) - float(audit_copy.get('net') or 0.0)) <= 1e-6,
        'target_shares_match_audit': abs(
            target['shares'] - float(audit_target.get('shares') or 0.0)) <= 1e-6,
        'target_cost_match_audit': abs(
            target['cost'] - float(audit_target.get('cost') or 0.0)) <= 1e-6,
        'target_fee_match_audit': abs(
            target['fee'] - float(audit_target.get('fee') or 0.0)) <= 1e-6,
        'target_net_matches_audit': abs(
            target['net_worst'] - float(audit_target.get('net') or 0.0)) <= 1e-6,
        'target_payout_match_audit': abs(
            target['payout'] - float(audit_target.get('payout') or 0.0)) <= 1e-6,
        'audit_ok': bool(audit_doc.get('ok')),
        'all_source_orders_taker': True,
        'all_book_timestamps_causal': book_causal,
        'all_exec_delays_are_30s': delay_causal,
        'features_exclude_resolution_fields': all(
            'outcome_yes' not in feature and 'payout_unit' not in feature
            for feature in features),
    }
    if not all(checks.values()):
        raise RuntimeError(f'{label}: data-accuracy checks failed: {checks}')
    return {
        'label': label,
        'status': (
            'DATA_BLOCKED'
            if (summary.get('coverage') is None or float(summary['coverage']) < 0.95
                or int(summary.get('fills') or 0) < 100)
            else 'EXPLORATORY'
        ),
        'signals': len(signals),
        'events': len({str(row['event']) for row in signals}),
        'conditions': len({str(row['cond']).lower() for row in signals}),
        'target': target,
        'copy': copy,
        'by_signal_date': summarize_by_signal_date(target_rows, copy_rows),
        'by_maturity': summarize_by_maturity(target_rows, copy_rows),
        'checks': checks,
        'source': {
            'signals': str(config['signals']),
            'signals_sha256': _sha256_file(config['signals']),
            'outcomes': str(config['outcomes']),
            'outcomes_sha256': _sha256_file(config['outcomes']),
            'result': str(config['result']),
            'result_sha256': _sha256_file(config['result']),
            'audit': str(config['audit']),
            'audit_sha256': _sha256_file(config['audit']),
            'orders': str(orders_path),
            'orders_sha256': _sha256_file(orders_path),
            'fills': str(fills_path),
            'fills_sha256': _sha256_file(fills_path),
        },
        'target_rows': target_rows,
        'copy_rows': copy_rows,
    }


def _write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def _write_readme(
    result: dict[str, Any], out_dir: Path, binned: dict[str, Any]
) -> None:
    hist = result['samples']['historical']
    fwd = result['samples']['forward']
    features = result['feature_summary']
    top = features['top_absolute_smd'][:8]
    zero_maturity = fwd['by_maturity'].get('0') or {}
    zero_target_resolved = (zero_maturity.get('target') or {}).get('resolved_orders', 0)
    zero_copy_resolved = (zero_maturity.get('copy') or {}).get('resolved_fills', 0)
    nonzero_target = sum(
        (row.get('target') or {}).get('orders', 0)
        for bucket, row in fwd['by_maturity'].items() if bucket != '0')
    nonzero_copy = sum(
        (row.get('copy') or {}).get('fills', 0)
        for bucket, row in fwd['by_maturity'].items() if bucket != '0')

    def pct(value: Any) -> str:
        return 'n/a' if value is None else f'{100 * float(value):.2f}%'

    def money(value: Any) -> str:
        return 'n/a' if value is None else f'{float(value):+.2f}'

    lines = [
        '# Target Selection-Shift Diagnostics — 2026-11-05',
        '',
        '- **Status:** `DIAGNOSTIC_ONLY`; production **NO-GO**.',
        '- This is a causal, descriptive audit. It adds no gate, parameter, or',
        '  production filter.',
        '',
        '## Frozen sample reconciliation',
        '',
        '| sample | target orders | target net worst | target resolved PnL | copy fills | copy net worst | copy coverage |',
        '|---|---:|---:|---:|---:|---:|---:|',
        f"| historical | {hist['target']['orders']} | {money(hist['target']['net_worst'])} | "
        f"{money(hist['target']['resolved_pnl'])} | {hist['copy']['fills']} | "
        f"{money(hist['copy']['net_worst'])} | {pct(hist['copy']['coverage'])} |",
        f"| forward | {fwd['target']['orders']} | {money(fwd['target']['net_worst'])} | "
        f"{money(fwd['target']['resolved_pnl'])} | {fwd['copy']['fills']} | "
        f"{money(fwd['copy']['net_worst'])} | {pct(fwd['copy']['coverage'])} |",
        '',
        'Target economics use actual source-order shares/cost/fees and exact',
        'settlement outcomes. Copy economics use the frozen Stage-T select-only',
        'simulation. The forward sample remains `DATA_BLOCKED`.',
        '',
        '## Target behavior vs copy coverage',
        '',
        '| sample | target shares | copy shares | copy / target shares | request coverage | book-wait missing |',
        '|---|---:|---:|---:|---:|---:|',
        f"| historical | {hist['target']['shares']:.2f} | {hist['copy']['shares']:.2f} | "
        f"{pct(hist['copy']['copy_to_target_share_ratio'])} | "
        f"{pct(hist['copy']['request_coverage'])} | "
        f"{pct(features['signal_features']['book_wait']['missing_rate_historical'])} |",
        f"| forward | {fwd['target']['shares']:.2f} | {fwd['copy']['shares']:.2f} | "
        f"{pct(fwd['copy']['copy_to_target_share_ratio'])} | "
        f"{pct(fwd['copy']['request_coverage'])} | "
        f"{pct(features['signal_features']['book_wait']['missing_rate_forward'])} |",
        '',
        'The copy branch is a small, book-availability-selected subset of the',
        'target behavior. Historical request coverage is materially lower than',
        'forward, so the historical copy result is more selected than the target',
        'order set itself.',
        f"Forward copy resolved PnL is {money(fwd['copy']['resolved_pnl'])} while "
        f"forward target resolved PnL is {money(fwd['target']['resolved_pnl'])}; "
        'this is a subset-selection difference, not copy alpha.',
        '',
        '## Signal-date stability',
        '',
        '| date | target net worst | target resolved PnL | copy net worst | copy resolved PnL | copy fills |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    dates = sorted(set(hist['by_signal_date']) | set(fwd['by_signal_date']))
    for date in dates:
        row = hist['by_signal_date'].get(date) or fwd['by_signal_date'].get(date)
        if row is None:
            continue
        target = row['target']
        copy = row['copy']
        lines.append(
            f"| {date} | {money(target['net_worst'])} | {money(target['resolved_pnl'])} | "
            f"{money(copy['net_worst'])} | {money(copy['resolved_pnl'])} | {copy['fills']} |")
    lines.extend([
        '',
        'Each series is positive on five of eight historical signal dates, but',
        'not the same dates. The last two historical dates (2026-11-02 and',
        '2026-11-03) are negative for the target on a net-worst basis, and the',
        '2026-11-04 forward date is negative for both target and copy on a',
        'net-worst basis. The positive historical total is therefore not a stable',
        'every-day edge.',
        '',
        '## Settlement maturity',
        '',
        '| sample | days to event | target resolved / orders | target net worst | target resolved PnL | copy resolved / fills | copy net worst | copy resolved PnL |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ])
    maturity_buckets = sorted(
        set(hist['by_maturity']) | set(fwd['by_maturity']),
        key=lambda value: (value == 'unknown', float(value) if value != 'unknown' else 0.0),
    )
    for bucket in maturity_buckets:
        for label, sample in (('historical', hist), ('forward', fwd)):
            row = sample['by_maturity'].get(bucket)
            if row is None:
                continue
            target = row['target']
            copy = row['copy']
            lines.append(
                f"| {label} | {bucket} | {target['resolved_orders']} / {target['orders']} | "
                f"{money(target['net_worst'])} | {money(target['resolved_pnl'])} | "
                f"{copy['resolved_fills']} / {copy['fills']} | "
                f"{money(copy['net_worst'])} | {money(copy['resolved_pnl'])} |")
    lines.extend([
        '',
        f'The forward resolved subset is maturity-selected: all {zero_target_resolved}',
        f'resolved target orders and all {zero_copy_resolved} resolved copy fills are',
        'at `days_to_event=0`. The non-zero-day buckets contain',
        f'{nonzero_target} target orders and {nonzero_copy} copy fills combined,',
        'with zero resolved target or copy rows. The resolved subset cannot',
        'represent the full forward sample.',
        '',
        '## Largest signal-feature shifts',
        '',
        '| feature | historical mean | forward mean | standardized mean difference |',
        '|---|---:|---:|---:|',
    ])
    for row in top:
        lines.append(
            f"| `{row['feature']}` | {row['historical_mean']!s} | "
            f"{row['forward_mean']!s} | {row['standardized_mean_difference']:+.3f} |")
    lines.extend([
        '',
        'These SMDs are descriptive. They do not justify a new gate, especially',
        f"with only {fwd['copy']['resolved_fills']} resolved forward copy fills.",
        '',
        '## Price-bin outcome check',
        '',
        '| signal-price bin | historical target net | forward target net | historical copy net | forward copy net |',
        '|---|---:|---:|---:|---:|',
    ])
    price_entry = binned.get('signal_price') or {}
    price_target = price_entry.get('target') or {}
    price_copy = price_entry.get('copy') or {}
    hist_bins = (price_target.get('historical') or {}).get('bins') or []
    fwd_bins = (price_target.get('forward') or {}).get('bins') or []
    hist_copy_bins = (price_copy.get('historical') or {}).get('bins') or []
    fwd_copy_bins = (price_copy.get('forward') or {}).get('bins') or []
    for index, hist_bin in enumerate(hist_bins):
        if index >= len(fwd_bins):
            break
        hist_copy = hist_copy_bins[index]['event_net_worst_sum'] if index < len(hist_copy_bins) else None
        fwd_copy = fwd_copy_bins[index]['event_net_worst_sum'] if index < len(fwd_copy_bins) else None
        lines.append(
            f"| {hist_bin['label']} | {money(hist_bin['event_net_worst_sum'])} | "
            f"{money(fwd_bins[index]['event_net_worst_sum'])} | "
            f"{money(hist_copy)} | {money(fwd_copy)} |")
    lines.extend([
        '',
        'The price-bin table is descriptive and uses historical target-signal',
        'quantiles. Every forward price bin is negative on a net-worst basis for',
        'both target and copy; no bin flips the sign. No bin was used as a gate or',
        'promotion rule.',
        '',
        '## Data-accuracy checks',
        '',
        f"- copy reproduction: **{result['checks']['historical_copy_reproduction_matches']}** / "
        f"**{result['checks']['forward_copy_reproduction_matches']}**",
        f"- target economics reconcile: **{result['checks']['historical_target_net_matches_audit'] and result['checks']['forward_target_net_matches_audit']}**",
        f"- copy economics reconcile: **{result['checks']['historical_copy_net_matches_audit'] and result['checks']['forward_copy_net_matches_audit']}**",
        f"- all source orders are taker buys: **{result['checks']['historical_all_source_orders_taker'] and result['checks']['forward_all_source_orders_taker']}**",
        f"- all copy delays are 30s: **{result['checks']['historical_all_exec_delays_are_30s'] and result['checks']['forward_all_exec_delays_are_30s']}**",
        '',
        '## Interpretation',
        '',
        '- The forward target-selected orders are negative even before copy',
        '  execution, so the early forward result is not explained by copy',
        '  slippage alone.',
        '- The copy branch captures only part of target size and is selected by',
        '  book availability; historical and forward coverage differ materially.',
        '- Each series is positive on five of eight historical dates, but not the',
        '  same dates; the last two historical dates and the forward date are',
        '  negative on a net-worst basis.',
        '- The historical positive target/copy result is tail-concentrated and',
        '  not reproduced in the early forward slice.',
        '- The forward sample has only partial settlement; unresolved cost remains',
        '  the dominant uncertainty.',
        '- No subset was promoted and no new strategy gate was added.',
        '',
        'Production remains **NO-GO / no real money / no leverage**.',
    ])
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

def run(
    *,
    out_dir: str | Path,
    historical: dict[str, str | Path],
    forward: dict[str, str | Path],
) -> dict[str, Any]:
    """Run the causal selection-shift diagnostic for two frozen samples."""
    import sys
    scripts_dir = Path(__file__).resolve().parent
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import target_fill_copy_backtest as tfc
    import target_inventory_context as tic
    import target_inventory_resolution_attribution as tira

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    configs = {'historical': historical, 'forward': forward}
    samples = {
        label: _load_sample(
            label, config, tic=tic, tfc=tfc, tira=tira)
        for label, config in configs.items()
    }
    for sample in samples.values():
        sample['target_net_worst'] = sample['target']['net_worst']
        sample['copy_net_worst'] = sample['copy']['net_worst']
        sample['copy_coverage'] = sample['copy']['coverage']
    feature_summary = _feature_summary(samples['historical'], samples['forward'])
    binned = _binned_outcomes(samples['historical'], samples['forward'])
    checks: dict[str, bool] = {}
    for label, sample in samples.items():
        for key, value in sample['checks'].items():
            checks[f'{label}_{key}'] = bool(value)
    checks['all_checks_pass'] = all(checks.values())

    result = {
        'kind': 'target_selection_shift_diagnostics',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'samples': {
            label: {key: value for key, value in sample.items()
                    if key not in {'target_rows', 'copy_rows'}}
            for label, sample in samples.items()
        },
        'feature_summary': feature_summary,
        'checks': checks,
        'limitations': [
            'This is descriptive, not a new strategy or gate.',
            'Feature bins use historical target-signal quantiles and are applied unchanged to forward.',
            'Forward settlement is incomplete; unresolved fills are marked at zero payout in worst case.',
            'Target economics include source-order fees; copy economics use the frozen fee=0 select-only simulation.',
            'No MERGE/CONVERSION alpha is assumed.',
            'Production remains NO-GO.',
        ],
    }
    if not checks['all_checks_pass']:
        raise RuntimeError(f'data-accuracy checks failed: {checks}')

    _write_json(out_dir / 'RESULT.json', result)
    _write_json(out_dir / 'FEATURE_SUMMARY.json', feature_summary)
    _write_json(out_dir / 'BINNED_OUTCOMES.json', {
        'kind': 'target_selection_shift_binned_outcomes',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'features': binned,
        'notes': [
            'Edges come from historical target-signal quantiles.',
            'Bins are descriptive and are not production gates.',
            'Event-level aggregation keeps repeated fills in one event clustered.',
        ],
    })
    _write_json(out_dir / 'SOURCE_AUDIT.json', {
        'kind': 'target_selection_shift_source_audit',
        'production': 'NO-GO',
        'samples': {
            label: sample['source'] for label, sample in samples.items()
        },
        'checks': checks,
    })
    _write_json(out_dir / 'DATE_STABILITY.json', {
        'kind': 'target_selection_date_stability',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'samples': {
            label: sample['by_signal_date'] for label, sample in samples.items()
        },
        'notes': [
            'Signal dates are UTC and are not independent observations.',
            'This is descriptive and not a new gate.',
        ],
    })
    _write_json(out_dir / 'MATURITY_AUDIT.json', {
        'kind': 'target_selection_settlement_maturity',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'samples': {
            label: sample['by_maturity'] for label, sample in samples.items()
        },
        'notes': [
            'days_to_event is the calendar-day gap between signal date and event date.',
            'This is a maturity diagnostic, not a gate or a promotion rule.',
        ],
    })
    _write_jsonl(
        out_dir / 'TARGET_SIGNALS_WITH_FEATURES.jsonl',
        (
            {**row, 'sample': label}
            for label in ('historical', 'forward')
            for row in samples[label]['target_rows']
        ),
    )
    _write_jsonl(
        out_dir / 'COPY_FILLS_WITH_FEATURES.jsonl',
        (
            {**row, 'sample': label}
            for label in ('historical', 'forward')
            for row in samples[label]['copy_rows']
        ),
    )
    _write_readme(result, out_dir, binned)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--historical-signals', required=True)
    parser.add_argument('--historical-outcomes', required=True)
    parser.add_argument('--historical-result', required=True)
    parser.add_argument('--historical-audit', required=True)
    parser.add_argument('--forward-signals', required=True)
    parser.add_argument('--forward-outcomes', required=True)
    parser.add_argument('--forward-result', required=True)
    parser.add_argument('--forward-audit', required=True)
    args = parser.parse_args()
    result = run(
        out_dir=args.out,
        historical={
            'signals': args.historical_signals,
            'outcomes': args.historical_outcomes,
            'result': args.historical_result,
            'audit': args.historical_audit,
        },
        forward={
            'signals': args.forward_signals,
            'outcomes': args.forward_outcomes,
            'result': args.forward_result,
            'audit': args.forward_audit,
        },
    )
    print(json.dumps({
        'status': result['status'],
        'production': result['production'],
        'samples': {
            label: {
                'target_net_worst': sample['target']['net_worst'],
                'copy_net_worst': sample['copy']['net_worst'],
                'copy_coverage': sample['copy']['coverage'],
            }
            for label, sample in result['samples'].items()
        },
        'all_checks_pass': result['checks']['all_checks_pass'],
    }, indent=2, sort_keys=True))



def summarize_by_signal_date(
    target_rows: Sequence[dict[str, Any]],
    copy_rows: Sequence[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate target and copy economics by signal date without pooling dates."""
    dates = sorted({
        str(row.get('signal_date') or 'unknown')
        for row in list(target_rows) + list(copy_rows)
    })
    out: dict[str, dict[str, Any]] = {}
    for date in dates:
        target = [row for row in target_rows
                  if str(row.get('signal_date') or 'unknown') == date]
        copy = [row for row in copy_rows
                if str(row.get('signal_date') or 'unknown') == date]
        target_resolved = [row for row in target if row.get('resolved')]
        copy_resolved = [row for row in copy if row.get('resolved')]
        target_shares = sum(float(row['size']) for row in target)
        copy_shares = sum(float(row['size']) for row in copy)
        target_conditions = {str(row['cond']) for row in target}
        copy_conditions = {str(row['cond']) for row in copy}
        target_resolved_conditions = {str(row['cond']) for row in target_resolved}
        copy_resolved_conditions = {str(row['cond']) for row in copy_resolved}
        target_net = sum(float(row['net_worst']) for row in target)
        copy_net = sum(float(row['net_worst']) for row in copy)
        out[date] = {
            'target': {
                'orders': len(target),
                'shares': target_shares,
                'net_worst': target_net,
                'net_best': sum(float(row.get('net_best', row.get('net_worst', 0.0))) for row in target),
                'unit_edge_worst': target_net / target_shares if target_shares else None,
                'resolved_orders': len(target_resolved),
                'resolved_pnl': sum(float(row['pnl']) for row in target_resolved),
                'coverage': (
                    len(target_resolved_conditions) / len(target_conditions)
                    if target_conditions else None),
            },
            'copy': {
                'fills': len(copy),
                'shares': copy_shares,
                'net_worst': copy_net,
                'net_best': sum(float(row.get('net_best', row.get('net_worst', 0.0))) for row in copy),
                'unit_edge_worst': copy_net / copy_shares if copy_shares else None,
                'resolved_fills': len(copy_resolved),
                'resolved_pnl': sum(float(row['pnl']) for row in copy_resolved),
                'coverage': (
                    len(copy_resolved_conditions) / len(copy_conditions)
                    if copy_conditions else None),
            },
        }
    return out


def summarize_by_maturity(
    target_rows: Sequence[dict[str, Any]],
    copy_rows: Sequence[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Split target and copy rows by days-to-event settlement maturity."""
    def key(row: dict[str, Any]) -> str:
        value = row.get('days_to_event')
        return 'unknown' if value is None else str(value)

    buckets = sorted({
        key(row) for row in list(target_rows) + list(copy_rows)
    }, key=lambda value: (value == 'unknown', value))
    out: dict[str, dict[str, Any]] = {}
    for bucket in buckets:
        target = [row for row in target_rows if key(row) == bucket]
        copy = [row for row in copy_rows if key(row) == bucket]
        target_resolved = [row for row in target if row.get('resolved')]
        copy_resolved = [row for row in copy if row.get('resolved')]
        target_conditions = {str(row['cond']) for row in target}
        copy_conditions = {str(row['cond']) for row in copy}
        target_resolved_conditions = {str(row['cond']) for row in target_resolved}
        copy_resolved_conditions = {str(row['cond']) for row in copy_resolved}
        out[bucket] = {
            'target': {
                'orders': len(target),
                'resolved_orders': len(target_resolved),
                'unresolved_orders': len(target) - len(target_resolved),
                'coverage': (
                    len(target_resolved_conditions) / len(target_conditions)
                    if target_conditions else None),
                'net_worst': sum(float(row['net_worst']) for row in target),
                'net_best': sum(
                    float(row.get('net_best', row.get('net_worst', 0.0)))
                    for row in target),
                'resolved_pnl': sum(float(row['pnl']) for row in target_resolved),
            },
            'copy': {
                'fills': len(copy),
                'resolved_fills': len(copy_resolved),
                'unresolved_fills': len(copy) - len(copy_resolved),
                'coverage': (
                    len(copy_resolved_conditions) / len(copy_conditions)
                    if copy_conditions else None),
                'net_worst': sum(float(row['net_worst']) for row in copy),
                'net_best': sum(
                    float(row.get('net_best', row.get('net_worst', 0.0)))
                    for row in copy),
                'resolved_pnl': sum(float(row['pnl']) for row in copy_resolved),
            },
        }
    return out

if __name__ == '__main__':
    main()
