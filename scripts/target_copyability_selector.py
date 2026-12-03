#!/usr/bin/env python3
"""H-079: frozen decision-time copyability/economic selection test.

This is a historical development/validation analysis only.  It uses the
already-frozen Stage AD request table and Stage AC 5-second copy fills, applies
the official weather taker fee to each copy fill, and tests a small number of
pre-registered baselines.  It never submits, signs, or reads a live account.

The late historical window is validation.  The H-073 forward window is an
untouched confirmation sample and is not read by this script.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

ROOT = Path('/Users/ww/Project/poly_weather')
DEFAULT_PREBOOK = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ad_prebook_copyability_2026-10-14_11-03/PREBOOK_SIGNALS.jsonl'
)
DEFAULT_COPY_FILLS = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ac_target_vs_copy_attribution_2026-10-14_11-03/COPY_FILLS.jsonl'
)
DEFAULT_TARGET_SIGNALS = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ac_target_vs_copy_attribution_2026-10-14_11-03/TARGET_SIGNALS.jsonl'
)
DEFAULT_STAGE_AD_RESULT = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ad_prebook_copyability_2026-10-14_11-03/RESULT.json'
)
DEFAULT_STAGE_AD_AUDIT = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ad_prebook_copyability_2026-10-14_11-03/AUDIT.json'
)
DEFAULT_STAGE_AC_RESULT = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ac_target_vs_copy_attribution_2026-10-14_11-03/RESULT.json'
)
DEFAULT_STAGE_AC_AUDIT = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ac_target_vs_copy_attribution_2026-10-14_11-03/AUDIT.json'
)

FEE_RATE = 0.05
FEE_ROUND_DIGITS = 5
BOOTSTRAP_N = 2000
BOOTSTRAP_SEED = 20261116
MODEL_BUDGET_FRACTION = 0.20
MODEL_L2 = 1.0
MODEL_FEATURES = (
    'pre_book_available',
    'pre_book_age',
    'pre_yes_ask',
    'pre_spread',
    'pre_yes_ask_sz',
    'target_size',
    'signal_price_gap_to_pre_ask',
    'target_size_to_pre_ask_sz',
    'target_notional_to_pre_ask_notional',
    'days_to_event',
    'ladder_position',
)
# Outcome and post-signal fields are deliberately absent from MODEL_FEATURES.
PROHIBITED_MODEL_FIELDS = {
    'copy_filled', 'copy_fill_ratio', 'copy_shares', 'copy_cost',
    'copy_fee', 'copy_net_worst', 'target_pnl', 'target_net_worst',
    'target_payout', 'target_fee', 'post_book_available', 'target_stratum',
    'outcome_yes', 'resolved', 'payout_worst',
}


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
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


def _write_json(path: str | Path, value: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n')


def _quantile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def exact_copy_fee(size: float, price: float) -> float:
    """Official Polymarket weather taker fee for one copied fill."""
    raw = float(size) * FEE_RATE * float(price) * (1.0 - float(price))
    return round(raw, FEE_ROUND_DIGITS)


def _event_bootstrap(values: Sequence[float]) -> dict[str, Any]:
    numbers = [float(value) for value in values]
    if not numbers:
        return {
            'events': 0,
            'bootstrap_95_total_net': None,
            'bootstrap_95_event_mean_net': None,
        }
    rng = random.Random(BOOTSTRAP_SEED)
    totals: list[float] = []
    means: list[float] = []
    n = len(numbers)
    for _ in range(BOOTSTRAP_N):
        sample = [numbers[rng.randrange(n)] for _ in range(n)]
        total = sum(sample)
        totals.append(total)
        means.append(total / n)
    return {
        'events': n,
        'bootstrap_95_total_net': [
            _quantile(totals, 0.025), _quantile(totals, 0.975)],
        'bootstrap_95_event_mean_net': [
            _quantile(means, 0.025), _quantile(means, 0.975)],
    }


def _concentration(event_net: dict[str, float]) -> dict[str, Any]:
    values = [float(value) for value in event_net.values()]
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


def _copy_summary(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            'requests': 0,
            'events': 0,
            'fills': 0,
            'fill_rate': None,
            'buy_shares': 0.0,
            'buy_cost': 0.0,
            'fee_total': 0.0,
            'payout_worst': 0.0,
            'net_worst': 0.0,
            'unit_edge': None,
            'resolved_fills': 0,
            'fill_resolution_coverage': None,
            'target_resolved_requests': 0,
            'target_resolution_coverage': None,
            'event_net_worst': {},
            **_event_bootstrap([]),
            **_concentration({}),
        }
    event_net: dict[str, float] = collections.defaultdict(float)
    for row in rows:
        event_net[str(row['event'])] += float(row['copy_net_worst'])
    fills = [row for row in rows if row.get('copy_filled')]
    shares = sum(float(row['copy_shares']) for row in rows)
    cost = sum(float(row['copy_cost']) for row in rows)
    fee = sum(float(row['copy_fee']) for row in rows)
    payout = sum(float(row['copy_payout_worst']) for row in rows)
    net = sum(float(row['copy_net_worst']) for row in rows)
    resolved_fills = sum(1 for row in fills if row.get('copy_resolved'))
    target_resolved = sum(1 for row in rows if row.get('target_resolved'))
    return {
        'requests': len(rows),
        'events': len(event_net),
        'fills': len(fills),
        'fill_rate': len(fills) / len(rows),
        'buy_shares': shares,
        'buy_cost': cost,
        'fee_total': fee,
        'payout_worst': payout,
        'net_worst': net,
        'unit_edge': net / shares if shares > 0 else None,
        'resolved_fills': resolved_fills,
        'fill_resolution_coverage': resolved_fills / len(fills) if fills else None,
        'target_resolved_requests': target_resolved,
        'target_resolution_coverage': target_resolved / len(rows),
        'event_net_worst': dict(event_net),
        **_event_bootstrap(list(event_net.values())),
        **_concentration(event_net),
    }


def _target_summary(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    shares = sum(float(row['target_shares']) for row in rows)
    cost = sum(float(row['target_cost']) for row in rows)
    fee = sum(float(row['target_fee']) for row in rows)
    payout = sum(float(row['target_payout']) for row in rows)
    net = sum(float(row['target_net_worst']) for row in rows)
    resolved = sum(1 for row in rows if row.get('target_resolved'))
    return {
        'requests': len(rows),
        'events': len({str(row['event']) for row in rows}),
        'shares': shares,
        'cost': cost,
        'fee_total': fee,
        'payout_worst': payout,
        'net_worst': net,
        'unit_edge': net / shares if shares > 0 else None,
        'resolved_requests': resolved,
        'resolution_coverage': resolved / len(rows) if rows else None,
    }


def _lift(selected: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    selected_unit = selected.get('unit_edge')
    baseline_unit = baseline.get('unit_edge')
    selected_fill_rate = selected.get('fill_rate')
    baseline_fill_rate = baseline.get('fill_rate')
    return {
        'net_worst_delta': (
            float(selected.get('net_worst') or 0.0)
            - float(baseline.get('net_worst') or 0.0)),
        'unit_edge_delta': (
            float(selected_unit) - float(baseline_unit)
            if selected_unit is not None and baseline_unit is not None else None),
        'fills_delta': int(selected.get('fills') or 0) - int(baseline.get('fills') or 0),
        'fill_rate_delta': (
            float(selected_fill_rate) - float(baseline_fill_rate)
            if selected_fill_rate is not None and baseline_fill_rate is not None else None),
        'selected_requests_delta': (
            int(selected.get('requests') or 0) - int(baseline.get('requests') or 0)),
    }


def _by_date(rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        grouped[str(row.get('signal_date') or '?')].append(row)
    return {date: _copy_summary(grouped[date]) for date in sorted(grouped)}


def _sample_rows(
    prebook_rows: Sequence[dict[str, Any]],
    copy_fills: Sequence[dict[str, Any]],
    sample: str,
) -> list[dict[str, Any]]:
    fills_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for fill in copy_fills:
        if str(fill.get('sample')) != sample:
            continue
        try:
            key = (sample, int(fill['signal_index']))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{sample}: invalid copy fill signal_index') from exc
        if key in fills_by_key:
            raise ValueError(f'{sample}: duplicate copy fill for {key}')
        fills_by_key[key] = fill

    out: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for raw in prebook_rows:
        if str(raw.get('sample')) != sample:
            continue
        try:
            index = int(raw['signal_index'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{sample}: invalid request signal_index') from exc
        key = (sample, index)
        if key in seen:
            raise ValueError(f'{sample}: duplicate request signal_index {index}')
        seen.add(key)
        fill = fills_by_key.get(key)
        copy_filled = bool(raw.get('copy_filled'))
        if fill is None:
            if copy_filled or int(raw.get('copy_fills') or 0) != 0:
                raise ValueError(f'{sample}:{index}: missing mapped copy fill')
            copy_shares = 0.0
            copy_price = None
            copy_cost = 0.0
            copy_fee = 0.0
            copy_payout = 0.0
            copy_net = 0.0
            copy_resolved = None
        else:
            if not copy_filled:
                raise ValueError(f'{sample}:{index}: fill exists but copy_filled is false')
            size = _finite(fill.get('size'))
            price = _finite(fill.get('copy_price'))
            payout = _finite(fill.get('payout_worst'))
            if size is None or price is None or payout is None:
                raise ValueError(f'{sample}:{index}: invalid copy fill fields')
            if size < 0 or not 0 <= price <= 1:
                raise ValueError(f'{sample}:{index}: invalid copy size/price')
            copy_shares = size
            copy_price = price
            copy_cost = size * price
            copy_fee = exact_copy_fee(size, price)
            copy_payout = payout
            copy_net = payout - copy_cost - copy_fee
            copy_resolved = bool(fill.get('resolved'))
            if not math.isclose(
                copy_net,
                float(fill.get('copy_net_worst') or 0.0) - copy_fee,
                rel_tol=1e-9, abs_tol=1e-7,
            ):
                raise ValueError(f'{sample}:{index}: copy net reconciliation failed')

        feature_values = {feature: raw.get(feature) for feature in MODEL_FEATURES}
        if PROHIBITED_MODEL_FIELDS & set(feature_values):
            raise AssertionError('prohibited field leaked into model features')
        target_net = _finite(raw.get('target_net_worst'))
        target_shares = _finite(raw.get('target_shares'))
        target_cost = _finite(raw.get('target_cost'))
        target_fee = _finite(raw.get('target_fee'))
        target_payout = _finite(raw.get('target_payout'))
        if None in (target_net, target_shares, target_cost, target_fee, target_payout):
            raise ValueError(f'{sample}:{index}: incomplete target economics')
        out.append({
            **raw,
            'sample': sample,
            'signal_index': index,
            'copy_filled': copy_filled,
            'copy_shares': copy_shares,
            'copy_price': copy_price,
            'copy_cost': copy_cost,
            'copy_fee': copy_fee,
            'copy_payout_worst': copy_payout,
            'copy_net_worst': copy_net,
            'copy_resolved': copy_resolved,
            'target_net_worst': float(target_net),
            'target_shares': float(target_shares),
            'target_cost': float(target_cost),
            'target_fee': float(target_fee),
            'target_payout': float(target_payout),
            'model_features': feature_values,
        })
    if not set(fills_by_key).issubset(seen):
        missing = sorted(set(fills_by_key) - seen)[:5]
        raise ValueError(f'{sample}: copy fills without requests: {missing}')
    return out


def _model_matrix(
    rows: Sequence[dict[str, Any]],
    *,
    medians: dict[str, float],
    means: dict[str, float] | None = None,
    stds: dict[str, float] | None = None,
) -> tuple[np.ndarray, dict[str, float], dict[str, float]]:
    if means is None or stds is None:
        filled: dict[str, list[float]] = {feature: [] for feature in MODEL_FEATURES}
        for row in rows:
            for feature in MODEL_FEATURES:
                value = _finite(row['model_features'].get(feature))
                if value is not None:
                    filled[feature].append(value)
        means = {
            feature: statistics.fmean(values) if values else 0.0
            for feature, values in filled.items()
        }
        stds = {
            feature: statistics.pstdev(values) if len(values) > 1 else 0.0
            for feature, values in filled.items()
        }
    matrix: list[list[float]] = []
    for row in rows:
        vector = []
        for feature in MODEL_FEATURES:
            value = _finite(row['model_features'].get(feature))
            if value is None:
                value = medians[feature]
            std = stds[feature]
            vector.append((value - means[feature]) / std if std > 0 else 0.0)
        matrix.append(vector)
    return np.asarray(matrix, dtype=float), means, stds


def _fit_logistic(x: np.ndarray, y: np.ndarray, l2: float = MODEL_L2) -> np.ndarray:
    if x.ndim != 2 or y.shape[0] != x.shape[0]:
        raise ValueError('invalid logistic training matrix')
    design = np.column_stack([np.ones(x.shape[0]), x])
    beta = np.zeros(design.shape[1], dtype=float)
    penalty = np.eye(design.shape[1], dtype=float) * float(l2)
    penalty[0, 0] = 0.0
    for _ in range(100):
        eta = np.clip(design @ beta, -35.0, 35.0)
        p = 1.0 / (1.0 + np.exp(-eta))
        weight = np.clip(p * (1.0 - p), 1e-8, None)
        z = eta + (y - p) / weight
        lhs = design.T @ (design * weight[:, None]) + penalty
        rhs = design.T @ (weight * z)
        try:
            updated = np.linalg.solve(lhs, rhs)
        except np.linalg.LinAlgError:
            updated = np.linalg.pinv(lhs) @ rhs
        if np.max(np.abs(updated - beta)) < 1e-9:
            beta = updated
            break
        beta = updated
    return beta


def _score_rows(rows: Sequence[dict[str, Any]], beta: np.ndarray,
                medians: dict[str, float], means: dict[str, float],
                stds: dict[str, float]) -> list[dict[str, Any]]:
    x, _, _ = _model_matrix(
        rows, medians=medians, means=means, stds=stds)
    design = np.column_stack([np.ones(x.shape[0]), x])
    scores = 1.0 / (1.0 + np.exp(-np.clip(design @ beta, -35.0, 35.0)))
    out = []
    for row, score in zip(rows, scores):
        out.append({
            'sample': row['sample'],
            'signal_index': row['signal_index'],
            'event': row['event'],
            'cond': row['cond'],
            'signal_date': row['signal_date'],
            'model_score': float(score),
            'copy_filled': bool(row['copy_filled']),
            'copy_net_worst': float(row['copy_net_worst']),
            'selected': False,
        })
    return out


def _select_top_fraction(
    scored: Sequence[dict[str, Any]], fraction: float
) -> set[tuple[str, int]]:
    if not scored:
        return set()
    count = max(1, int(math.ceil(len(scored) * float(fraction))))
    ordered = sorted(
        scored,
        key=lambda row: (-float(row['model_score']),
                          str(row['signal_date']), int(row['signal_index'])),
    )
    return {(str(row['sample']), int(row['signal_index']))
            for row in ordered[:count]}


def _select_rows(
    rows: Sequence[dict[str, Any]], selected: set[tuple[str, int]]
) -> list[dict[str, Any]]:
    return [row for row in rows
            if (str(row['sample']), int(row['signal_index'])) in selected]


def _fit_and_validate(
    early: Sequence[dict[str, Any]],
    late: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    medians: dict[str, float] = {}
    for feature in MODEL_FEATURES:
        values = [
            float(value) for row in early
            if (value := _finite(row['model_features'].get(feature))) is not None
        ]
        medians[feature] = statistics.median(values) if values else 0.0
    x_train, means, stds = _model_matrix(
        early, medians=medians)
    y_train = np.asarray(
        [1.0 if float(row['copy_net_worst']) > 0.0 else 0.0 for row in early],
        dtype=float,
    )
    beta = _fit_logistic(x_train, y_train)
    scored_late = _score_rows(
        late, beta, medians, means, stds)
    selected_keys = _select_top_fraction(scored_late, MODEL_BUDGET_FRACTION)
    selected_rows = _select_rows(late, selected_keys)
    for row in scored_late:
        row['selected'] = (
            str(row['sample']), int(row['signal_index'])) in selected_keys
    summary = _copy_summary(selected_rows)
    return {
        'status': 'RUN',
        'train_sample': 'early',
        'validation_sample': 'late',
        'train_requests': len(early),
        'train_positive_label_count': int(y_train.sum()),
        'train_positive_label_rate': float(y_train.mean()) if len(y_train) else None,
        'selection_budget_fraction': MODEL_BUDGET_FRACTION,
        'selection_count': len(selected_rows),
        'feature_names': list(MODEL_FEATURES),
        'medians': medians,
        'means': means,
        'stds': stds,
        'coefficients': {
            'intercept': float(beta[0]),
            **{feature: float(value) for feature, value in zip(MODEL_FEATURES, beta[1:])},
        },
        'validation_summary': summary,
        'scored_late': scored_late,
    }


def _validate_source_identity(prereg: dict[str, Any]) -> dict[str, Any]:
    checks: dict[str, bool] = {}
    resolved: dict[str, str] = {}
    for name, item in sorted((prereg.get('inputs') or {}).items()):
        if not isinstance(item, dict) or 'path' not in item or 'sha256' not in item:
            raise ValueError(f'invalid prereg input: {name}')
        path = Path(item['path'])
        if not path.is_absolute():
            path = ROOT / path
        if not path.is_file():
            raise FileNotFoundError(path)
        actual = _sha256(path)
        checks[f'{name}_sha256_matches'] = actual == item['sha256']
        resolved[name] = str(path)
    implementation = prereg.get('implementation') or {}
    if implementation:
        path = Path(implementation['path'])
        if not path.is_absolute():
            path = ROOT / path
        checks['implementation_sha256_matches'] = (
            path.is_file() and _sha256(path) == implementation['sha256'])
    return {'checks': checks, 'paths': resolved}


def _decision(
    *,
    baseline_gate: dict[str, Any],
    model: dict[str, Any],
) -> tuple[str, str, str]:
    if not baseline_gate.get('all_checks_pass'):
        return (
            'REJECTED_NO_DECISION_TIME_SELECTION_LIFT',
            'REJECTED',
            'DATA_BLOCKED_PENDING_H073',
        )
    if model.get('status') != 'RUN':
        return (
            'DATA_BLOCKED_MODEL_NOT_RUN',
            'DATA_INCOMPLETE',
            'DATA_BLOCKED_PENDING_H073',
        )
    summary = model['validation_summary']
    ci = summary.get('bootstrap_95_total_net') or [None, None]
    lifts = model.get('lift_vs_baselines') or {}
    positive = float(summary.get('net_worst') or 0.0) > 0.0
    ci_positive = ci[0] is not None and float(ci[0]) > 0.0
    enough_fills = int(summary.get('fills') or 0) >= 100
    coverage = summary.get('fill_resolution_coverage')
    coverage_ok = coverage is not None and float(coverage) >= 0.95
    lift_copy = (lifts.get('copy_all') or {}).get('net_worst_delta')
    lift_prebook = (lifts.get('prebook_available_only') or {}).get('net_worst_delta')
    lift_ok = (
        lift_copy is not None and float(lift_copy) > 0.0
        and lift_prebook is not None and float(lift_prebook) > 0.0)
    if positive and ci_positive and enough_fills and coverage_ok and lift_ok:
        return (
            'EXPLORATORY_SELECTION_LIFT_PENDING_FORWARD',
            'DESCRIPTIVE',
            'DATA_BLOCKED_PENDING_H073',
        )
    if positive:
        return (
            'EXPLORATORY_SELECTION_LIFT_NOT_PROMOTABLE',
            'DESCRIPTIVE',
            'DATA_BLOCKED_PENDING_H073',
        )
    return (
        'REJECTED_SELECTION_MODEL',
        'REJECTED',
        'DATA_BLOCKED_PENDING_H073',
    )


def run(
    *,
    out_dir: str | Path,
    prebook_signals: str | Path = DEFAULT_PREBOOK,
    copy_fills: str | Path = DEFAULT_COPY_FILLS,
    target_signals: str | Path = DEFAULT_TARGET_SIGNALS,
    stage_ad_result: str | Path = DEFAULT_STAGE_AD_RESULT,
    stage_ad_audit: str | Path = DEFAULT_STAGE_AD_AUDIT,
    stage_ac_result: str | Path = DEFAULT_STAGE_AC_RESULT,
    stage_ac_audit: str | Path = DEFAULT_STAGE_AC_AUDIT,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if (out_dir / 'RESULT.json').exists() or (out_dir / 'RUN_STATUS.json').exists():
        raise FileExistsError(f'{out_dir} already contains a completed run')
    prereg_path = out_dir / 'PREREG.json'
    if not prereg_path.is_file():
        raise FileNotFoundError(
            f'{prereg_path} must exist and be frozen before execution')
    prereg = json.loads(prereg_path.read_text(encoding='utf-8'))
    if prereg.get('status') != 'FROZEN_BEFORE_EXECUTION':
        raise ValueError('PREREG status is not FROZEN_BEFORE_EXECUTION')
    source_identity = _validate_source_identity(prereg)

    prebook_rows = _load_jsonl(prebook_signals)
    copy_fill_rows = _load_jsonl(copy_fills)
    target_rows = _load_jsonl(target_signals)
    ad_result = json.loads(Path(stage_ad_result).read_text(encoding='utf-8'))
    ad_audit = json.loads(Path(stage_ad_audit).read_text(encoding='utf-8'))
    ac_result = json.loads(Path(stage_ac_result).read_text(encoding='utf-8'))
    ac_audit = json.loads(Path(stage_ac_audit).read_text(encoding='utf-8'))
    if not ad_audit.get('ok') or not ac_audit.get('ok'):
        raise ValueError('source audit is not ok')
    if ad_result.get('status') != 'DESCRIPTIVE_DIAGNOSTIC_ONLY':
        raise ValueError('unexpected Stage AD status')
    if ac_result.get('status') != 'POST_HOC_DIAGNOSTIC_ONLY':
        raise ValueError('unexpected Stage AC status')

    early = _sample_rows(prebook_rows, copy_fill_rows, 'early')
    late = _sample_rows(prebook_rows, copy_fill_rows, 'late')
    if len(early) != 4649 or len(late) != 3548:
        raise ValueError(f'unexpected sample counts: early={len(early)} late={len(late)}')
    if len(target_rows) != len(prebook_rows):
        raise ValueError('target signals and prebook request counts differ')

    # The target signals are used only as a consistency source.  The request
    # table's target economics are copied from the frozen Stage AD rows.
    target_by_key = {
        (str(row.get('sample')), int(row['signal_index'])): row
        for row in target_rows
        if row.get('signal_index') is not None
    }
    if len(target_by_key) != len(target_rows):
        raise ValueError('target signal indices are not unique')
    for label, rows in (('early', early), ('late', late)):
        for row in rows:
            key = (label, int(row['signal_index']))
            target = target_by_key.get(key)
            if target is None:
                raise ValueError(f'{label}:{row["signal_index"]}: missing target signal')
            target_fields = {
                'target_net_worst': 'net_worst',
                'target_payout': 'payout',
                'target_shares': 'target_shares',
                'target_cost': 'target_cost',
                'target_fee': 'target_fee',
            }
            for local_field, source_field in target_fields.items():
                source_value = target.get(source_field)
                if source_value is None:
                    raise ValueError(
                        f'{label}:{row["signal_index"]}: target lacks {source_field}')
                if not math.isclose(
                    float(row[local_field]), float(source_value),
                    rel_tol=1e-9, abs_tol=1e-7,
                ):
                    raise ValueError(
                        f'{label}:{row["signal_index"]}: {local_field} mismatch')

    copy_all = _copy_summary(early + late)
    prebook_all = _copy_summary(
        [row for row in early + late if row.get('pre_book_available')])
    postbook_all = _copy_summary(
        [row for row in early + late if row.get('post_book_available')])
    early_size_median = statistics.median(
        float(row['target_size']) for row in early)
    size_selected = [
        row for row in early + late
        if float(row['target_size']) >= early_size_median
    ]
    size_all = _copy_summary(size_selected)
    target_full = _target_summary(early + late)
    oracle = _copy_summary(
        [row for row in early + late if float(row['copy_net_worst']) > 0.0])
    constant_no_signal = _copy_summary([])

    early_copy_all = _copy_summary(early)
    early_prebook = _copy_summary(
        [row for row in early if row.get('pre_book_available')])
    early_size = _copy_summary([
        row for row in early if float(row['target_size']) >= early_size_median])
    late_copy_all = _copy_summary(late)
    late_prebook = _copy_summary(
        [row for row in late if row.get('pre_book_available')])
    late_postbook = _copy_summary(
        [row for row in late if row.get('post_book_available')])
    late_size = _copy_summary([
        row for row in late if float(row['target_size']) >= early_size_median])

    baseline_gate_checks = {
        'late_size_net_positive': float(late_size.get('net_worst') or 0.0) > 0.0,
        'late_size_unit_positive': float(late_size.get('unit_edge') or 0.0) > 0.0,
        'late_size_bootstrap_lower_positive': bool(
            (late_size.get('bootstrap_95_total_net') or [None])[0] is not None
            and float((late_size.get('bootstrap_95_total_net') or [None])[0]) > 0.0),
        'late_size_fills_ge_100': int(late_size.get('fills') or 0) >= 100,
        'late_size_resolution_coverage_ge_095': bool(
            late_size.get('fill_resolution_coverage') is not None
            and float(late_size['fill_resolution_coverage']) >= 0.95),
        'late_size_lift_vs_copy_all_positive': float(
            _lift(late_size, late_copy_all)['net_worst_delta'] or 0.0) > 0.0,
        'late_size_lift_vs_prebook_positive': float(
            _lift(late_size, late_prebook)['net_worst_delta'] or 0.0) > 0.0,
    }
    baseline_gate = {
        'name': 'target_size_ge_early_median',
        'early_median_target_size': early_size_median,
        'checks': baseline_gate_checks,
        'all_checks_pass': all(baseline_gate_checks.values()),
    }

    model: dict[str, Any] = {
        'status': 'NOT_RUN',
        'reason': 'baseline_gate_failed' if not baseline_gate['all_checks_pass'] else '',
        'feature_names': list(MODEL_FEATURES),
        'prohibited_fields': sorted(PROHIBITED_MODEL_FIELDS),
    }
    if baseline_gate['all_checks_pass']:
        model = _fit_and_validate(early, late)
        model['lift_vs_baselines'] = {
            'copy_all': _lift(model['validation_summary'], late_copy_all),
            'prebook_available_only': _lift(model['validation_summary'], late_prebook),
            'postbook_matched_only': _lift(model['validation_summary'], late_postbook),
        }
        model['baseline_gate'] = baseline_gate
    verdict, evidence_state, confirmation_status = _decision(
        baseline_gate=baseline_gate, model=model)

    checks = {
        **source_identity['checks'],
        'stage_ad_audit_ok': bool(ad_audit.get('ok')),
        'stage_ac_audit_ok': bool(ac_audit.get('ok')),
        'stage_ad_status_expected': ad_result.get('status') == 'DESCRIPTIVE_DIAGNOSTIC_ONLY',
        'stage_ac_status_expected': ac_result.get('status') == 'POST_HOC_DIAGNOSTIC_ONLY',
        'early_count_4649': len(early) == 4649,
        'late_count_3548': len(late) == 3548,
        'all_copy_fills_mapped': sum(row['copy_filled'] for row in early + late)
        == len(copy_fill_rows),
        'no_model_outcome_fields': not (set(MODEL_FEATURES) & PROHIBITED_MODEL_FIELDS),
        'target_arithmetic_reconciles': all(
            math.isclose(
                float(row['target_payout']) - float(row['target_cost'])
                - float(row['target_fee']), float(row['target_net_worst']),
                rel_tol=1e-9, abs_tol=1e-7)
            for row in early + late),
        'copy_arithmetic_reconciles': all(
            math.isclose(
                float(row['copy_payout_worst']) - float(row['copy_cost'])
                - float(row['copy_fee']), float(row['copy_net_worst']),
                rel_tol=1e-9, abs_tol=1e-7)
            for row in early + late),
    }
    checks['all_checks_pass'] = all(checks.values())
    if not checks['all_checks_pass']:
        raise RuntimeError(f'data-accuracy checks failed: {checks}')

    result = {
        'schema': 'poly_weather.h079_copyability_selector.result.v1',
        'hypothesis': 'H-079',
        'trial': 'T-133',
        'status': 'COMPLETE',
        'production': 'NO-GO',
        'evidence_state': evidence_state,
        'verdict': verdict,
        'confirmation_status': confirmation_status,
        'created_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'prereg_sha256': _sha256(prereg_path),
        'samples': {
            'early': {
                'requests': len(early),
                'dates': [min(row['signal_date'] for row in early),
                          max(row['signal_date'] for row in early)],
                'copy_all': early_copy_all,
                'prebook_available_only': early_prebook,
                'target_size_ge_early_median': early_size,
            },
            'late': {
                'requests': len(late),
                'dates': [min(row['signal_date'] for row in late),
                          max(row['signal_date'] for row in late)],
                'copy_all': late_copy_all,
                'prebook_available_only': late_prebook,
                'postbook_matched_only': late_postbook,
                'target_size_ge_early_median': late_size,
            },
        },
        'pooled': {
            'copy_all': copy_all,
            'prebook_available_only': prebook_all,
            'postbook_matched_only': postbook_all,
            'target_size_ge_early_median': size_all,
            'target_full': target_full,
            'oracle_positive_copy': oracle,
            'constant_no_signal': constant_no_signal,
        },
        'selection_lifts_late': {
            'target_size_vs_copy_all': _lift(late_size, late_copy_all),
            'target_size_vs_prebook_available_only': _lift(late_size, late_prebook),
            'prebook_vs_copy_all': _lift(late_prebook, late_copy_all),
        },
        'baseline_gate': baseline_gate,
        'model': model,
        'checks': checks,
        'limitations': [
            'Stage AD is the frozen candidate population; it is unfiltered cheap-YES target requests, not every target action in the wallet.',
            'Pre-book features are latest observed at or before signal_ts and may be stale; post-signal book and settlement fields are not model features.',
            'Stage AC copy fills were simulated over all candidate requests; selected subsets do not free shared displayed depth, a conservative attribution boundary.',
            'The 5-second execution model uses public books and displayed depth; queue position, hidden liquidity, cancels, and live account effects remain unknown.',
            'Exact weather taker fees are applied per copied fill; maker rebates are not credited.',
            'The late window is validation, but Stage AD feature selection was descriptive and informed by late outcomes; H-073 is the only untouched confirmation sample.',
            'H-073 outcomes were not inspected and no H-073 confirmation is claimed here.',
            'No live order, signature, credential read, merge, conversion, or production action occurred.',
        ],
        'no_orders': {
            'orders_submitted': 0,
            'signatures': 0,
            'credentials_read': 0,
        },
    }
    _write_json(out_dir / 'RESULT.json', result)
    _write_json(out_dir / 'BASELINES.json', {
        'schema': 'poly_weather.h079_copyability_selector.baselines.v1',
        'hypothesis': 'H-079',
        'trial': 'T-133',
        'early_size_median': early_size_median,
        'samples': result['samples'],
        'pooled': result['pooled'],
        'selection_lifts_late': result['selection_lifts_late'],
        'baseline_gate': baseline_gate,
    })
    _write_json(out_dir / 'SUMMARY.json', {
        'schema': 'poly_weather.h079_copyability_selector.summary.v1',
        'hypothesis': 'H-079',
        'trial': 'T-133',
        'status': 'COMPLETE',
        'production': 'NO-GO',
        'evidence_state': evidence_state,
        'verdict': verdict,
        'confirmation_status': confirmation_status,
        'baseline_gate': baseline_gate,
        'late_copy_all': late_copy_all,
        'late_prebook_available_only': late_prebook,
        'late_target_size_ge_early_median': late_size,
        'model': {
            key: value for key, value in model.items()
            if key != 'scored_late'
        },
        'checks': checks,
    })
    _write_json(out_dir / 'SOURCE_AUDIT.json', {
        'schema': 'poly_weather.h079_copyability_selector.source_audit.v1',
        'checks': source_identity['checks'],
        'paths': source_identity['paths'],
    })
    _write_jsonl(out_dir / 'REQUESTS_WITH_LABELS.jsonl', early + late)
    if model.get('status') == 'RUN':
        _write_jsonl(out_dir / 'MODEL_SELECTION.jsonl', model['scored_late'])
        _write_json(out_dir / 'MODEL.json', {
            key: value for key, value in model.items() if key != 'scored_late'
        })
    _write_json(out_dir / 'RUN_STATUS.json', {
        'schema': 'poly_weather.h079_copyability_selector.run_status.v1',
        'status': 'COMPLETE',
        'production': 'NO-GO',
        'verdict': verdict,
        'evidence_state': evidence_state,
        'confirmation_status': confirmation_status,
        'checks': checks,
        'orders_submitted': 0,
        'signatures': 0,
        'credentials_read': 0,
        'network_used': False,
    })
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--prebook-signals', default=str(DEFAULT_PREBOOK))
    parser.add_argument('--copy-fills', default=str(DEFAULT_COPY_FILLS))
    parser.add_argument('--target-signals', default=str(DEFAULT_TARGET_SIGNALS))
    parser.add_argument('--stage-ad-result', default=str(DEFAULT_STAGE_AD_RESULT))
    parser.add_argument('--stage-ad-audit', default=str(DEFAULT_STAGE_AD_AUDIT))
    parser.add_argument('--stage-ac-result', default=str(DEFAULT_STAGE_AC_RESULT))
    parser.add_argument('--stage-ac-audit', default=str(DEFAULT_STAGE_AC_AUDIT))
    args = parser.parse_args()
    result = run(
        out_dir=args.out,
        prebook_signals=args.prebook_signals,
        copy_fills=args.copy_fills,
        target_signals=args.target_signals,
        stage_ad_result=args.stage_ad_result,
        stage_ad_audit=args.stage_ad_audit,
        stage_ac_result=args.stage_ac_result,
        stage_ac_audit=args.stage_ac_audit,
    )
    print(json.dumps({
        'status': result['status'],
        'verdict': result['verdict'],
        'evidence_state': result['evidence_state'],
        'confirmation_status': result['confirmation_status'],
        'baseline_gate': result['baseline_gate'],
        'model_status': result['model'].get('status'),
        'late_copy_all': result['samples']['late']['copy_all'],
        'late_prebook_available_only': result['samples']['late']['prebook_available_only'],
        'late_target_size_ge_early_median': result['samples']['late']['target_size_ge_early_median'],
        'model_validation': result['model'].get('validation_summary'),
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
