#!/usr/bin/env python3
"""Independent audit of Stage AD pre-signal-book copyability outputs."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, Sequence

KIND = 'audit_target_prebook_copyability_v1'
ROOT = Path(__file__).resolve().parent.parent
FEATURES = (
    'pre_book_age', 'pre_yes_bid', 'pre_yes_ask', 'pre_yes_bid_sz',
    'pre_yes_ask_sz', 'pre_yes_mid', 'pre_spread', 'target_size',
    'target_notional', 'target_size_to_pre_ask_sz',
    'target_notional_to_pre_ask_notional', 'signal_price_gap_to_pre_ask',
    'signal_price_gap_to_pre_mid', 'signal_price_gap_to_pre_bid',
    'days_to_event', 'ladder_position',
)
STRATA = ('COPY_FILLED_REQUEST', 'BOOK_MATCHED_UNFILLED', 'NO_POST_BOOK')
PREBOOK_FEATURES = FEATURES[:7]


def _source_path(path: str | Path) -> Path:
    value = Path(path)
    return value if value.is_absolute() else ROOT / value


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _close(left: Any, right: Any) -> bool:
    a, b = _finite(left), _finite(right)
    if a is None or b is None:
        return left == right or (left is None and right is None)
    return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7)


def _equal(left: Any, right: Any) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(
            _equal(left[key], right[key]) for key in left)
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(
            _equal(a, b) for a, b in zip(left, right))
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if _finite(left) is not None and _finite(right) is not None:
        return _close(left, right)
    return left == right


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'{path}: expected JSON object')
    return value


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
    position = (len(ordered) - 1) * fraction
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _ranks(values: Sequence[float]) -> list[float]:
    ordered = sorted((float(value), index) for index, value in enumerate(values))
    ranks = [0.0] * len(values)
    cursor = 0
    while cursor < len(ordered):
        end = cursor + 1
        while end < len(ordered) and ordered[end][0] == ordered[cursor][0]:
            end += 1
        rank = ((cursor + 1) + end) / 2.0
        for _value, index in ordered[cursor:end]:
            ranks[index] = rank
        cursor = end
    return ranks


def _pearson(left: Sequence[float], right: Sequence[float]) -> float | None:
    if len(left) != len(right) or len(left) < 2:
        return None
    left_mean = sum(left) / len(left)
    right_mean = sum(right) / len(right)
    numerator = sum(
        (a - left_mean) * (b - right_mean) for a, b in zip(left, right))
    left_ss = sum((a - left_mean) ** 2 for a in left)
    right_ss = sum((b - right_mean) ** 2 for b in right)
    if left_ss <= 0 or right_ss <= 0:
        return None
    return numerator / math.sqrt(left_ss * right_ss)


def _distribution(values: Sequence[float]) -> dict[str, Any]:
    variance = _variance(values)
    return {
        'count': len(values),
        'mean': _mean(values),
        'std': math.sqrt(variance) if variance is not None else None,
        'p10': _quantile(values, 0.10),
        'p50': _quantile(values, 0.50),
        'p90': _quantile(values, 0.90),
        'min': min(values) if values else None,
        'max': max(values) if values else None,
    }


def _auc(rows: Sequence[dict[str, Any]], feature: str) -> float | None:
    pairs = [
        (float(row[feature]), bool(row.get('copy_filled')))
        for row in rows if _finite(row.get(feature)) is not None
    ]
    positives = [value for value, label in pairs if label]
    negatives = [value for value, label in pairs if not label]
    if not positives or not negatives:
        return None
    ranks = _ranks([value for value, _label in pairs])
    positive_rank_sum = sum(
        rank for rank, (_value, label) in zip(ranks, pairs) if label)
    return (
        positive_rank_sum - len(positives) * (len(positives) + 1) / 2.0
    ) / (len(positives) * len(negatives))


def _spearman(rows: Sequence[dict[str, Any]], feature: str) -> float | None:
    pairs = [
        (float(row[feature]), float(row['copy_fill_ratio']))
        for row in rows
        if _finite(row.get(feature)) is not None
        and _finite(row.get('copy_fill_ratio')) is not None
    ]
    if len(pairs) < 2:
        return None
    return _pearson(
        _ranks([value for value, _ratio in pairs]),
        _ranks([ratio for _value, ratio in pairs]),
    )


def _summarize_feature(
    rows: Sequence[dict[str, Any]], feature: str
) -> dict[str, Any]:
    values = [float(row[feature]) for row in rows
              if _finite(row.get(feature)) is not None]
    filled = [float(row[feature]) for row in rows
              if row.get('copy_filled') and _finite(row.get(feature)) is not None]
    unfilled = [float(row[feature]) for row in rows
                if not row.get('copy_filled')
                and _finite(row.get(feature)) is not None]
    filled_mean, unfilled_mean = _mean(filled), _mean(unfilled)
    filled_var, unfilled_var = _variance(filled), _variance(unfilled)
    smd = None
    if (filled_mean is not None and unfilled_mean is not None
            and filled_var is not None and unfilled_var is not None):
        pooled = (filled_var + unfilled_var) / 2.0
        if pooled > 0:
            smd = (filled_mean - unfilled_mean) / math.sqrt(pooled)
    return {
        'feature': feature,
        'total': len(rows),
        'count': len(values),
        'missing': len(rows) - len(values),
        'missing_rate': (len(rows) - len(values)) / len(rows) if rows else 0.0,
        'distribution': _distribution(values),
        'filled_distribution': _distribution(filled),
        'unfilled_distribution': _distribution(unfilled),
        'standardized_mean_difference': smd,
        'auc_copy_filled': _auc(rows, feature),
        'spearman_copy_fill_ratio': _spearman(rows, feature),
    }


def _describe_feature(
    rows: Sequence[dict[str, Any]], feature: str
) -> dict[str, Any]:
    values = [float(row[feature]) for row in rows
              if _finite(row.get(feature)) is not None]
    return {
        'feature': feature,
        'total': len(rows),
        'count': len(values),
        'missing': len(rows) - len(values),
        'missing_rate': (len(rows) - len(values)) / len(rows) if rows else 0.0,
        'distribution': _distribution(values),
    }


def _target_context(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {'ALL': list(rows)}
    groups['PREBOOK_AVAILABLE'] = [
        row for row in rows if row.get('pre_book_available')]
    groups['PREBOOK_MISSING'] = [
        row for row in rows if not row.get('pre_book_available')]
    for stratum in STRATA:
        groups[stratum] = [
            row for row in rows if row.get('target_stratum') == stratum]
        groups[f'PREBOOK_AVAILABLE/{stratum}'] = [
            row for row in groups['PREBOOK_AVAILABLE']
            if row.get('target_stratum') == stratum]
        groups[f'PREBOOK_MISSING/{stratum}'] = [
            row for row in groups['PREBOOK_MISSING']
            if row.get('target_stratum') == stratum]

    def aggregate(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
        shares = sum(float(row['target_shares']) for row in items)
        net = sum(float(row['target_net_worst']) for row in items)
        resolved = [row for row in items if bool(row.get('target_resolved'))]
        conditions = {str(row['cond']).lower() for row in items}
        resolved_conditions = {
            str(row['cond']).lower() for row in resolved}
        return {
            'orders': len(items),
            'shares': shares,
            'cost': sum(float(row['target_cost']) for row in items),
            'fee': sum(float(row['target_fee']) for row in items),
            'net_worst': net,
            'unit_edge_worst': net / shares if shares > 0 else None,
            'resolved_orders': len(resolved),
            'resolved_pnl': sum(
                float(row['target_pnl']) for row in resolved),
            'coverage': (
                len(resolved_conditions) / len(conditions)
                if conditions else None),
        }

    return {name: aggregate(items) for name, items in groups.items()}


def _replication(
    early: dict[str, dict[str, Any]], late: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    out = []
    for feature in FEATURES:
        e, l = early.get(feature) or {}, late.get(feature) or {}
        e_smd, l_smd = (
            _finite(e.get('standardized_mean_difference')),
            _finite(l.get('standardized_mean_difference')),
        )
        e_auc, l_auc = (
            _finite(e.get('auc_copy_filled')),
            _finite(l.get('auc_copy_filled')),
        )
        e_rho, l_rho = (
            _finite(e.get('spearman_copy_fill_ratio')),
            _finite(l.get('spearman_copy_fill_ratio')),
        )
        out.append({
            'feature': feature,
            'early_smd': e_smd,
            'late_smd': l_smd,
            'smd_same_direction': (
                e_smd is not None and l_smd is not None
                and (e_smd == 0) == (l_smd == 0)
                and (e_smd >= 0) == (l_smd >= 0)),
            'early_auc': e_auc,
            'late_auc': l_auc,
            'auc_same_direction_from_half': (
                e_auc is not None and l_auc is not None
                and (e_auc >= 0.5) == (l_auc >= 0.5)),
            'early_spearman': e_rho,
            'late_spearman': l_rho,
            'spearman_same_direction': (
                e_rho is not None and l_rho is not None
                and (e_rho == 0) == (l_rho == 0)
                and (e_rho >= 0) == (l_rho >= 0)),
            'mean_abs_smd': (
                (abs(e_smd) + abs(l_smd)) / 2.0
                if e_smd is not None and l_smd is not None else None),
        })
    out.sort(key=lambda row: (
        row['mean_abs_smd'] is None, -(row['mean_abs_smd'] or 0.0),
        row['feature']))
    return out


def _compare(checks: dict[str, bool], name: str, left: Any, right: Any) -> None:
    checks[name] = _equal(left, right)


def _feature_value_checks(
    checks: dict[str, bool], label: str, row: dict[str, Any], index: int
) -> None:
    prefix = f'{label}_row_{index}'
    size = _finite(row.get('target_size'))
    price = _finite(row.get('signal_price'))
    checks[f'{prefix}_target_size_positive'] = size is not None and size > 0
    checks[f'{prefix}_target_shares_positive'] = (
        _finite(row.get('target_shares')) is not None
        and float(row['target_shares']) > 0)
    checks[f'{prefix}_target_notional'] = _close(
        row.get('target_notional'), size * price
        if size is not None and price is not None else None)
    checks[f'{prefix}_target_net_worst_reconciles'] = _close(
        row.get('target_net_worst'),
        float(row['target_payout']) - float(row['target_cost'])
        - float(row['target_fee']))
    available = row.get('pre_book_available')
    checks[f'{prefix}_pre_book_available_boolean'] = (
        available is (row.get('pre_book') is not None))
    checks[f'{prefix}_pre_book_age_missingness'] = (
        (not available and row.get('pre_book_age') is None)
        or (available and _finite(row.get('pre_book_age')) is not None))
    checks[f'{prefix}_pre_book_timestamp_causal'] = (
        _finite(row.get('pre_book_ts')) is None
        or _finite(row.get('signal_ts')) is not None
        and float(row['pre_book_ts']) <= float(row['signal_ts']) + 1e-9)
    checks[f'{prefix}_available_pre_book_has_timestamp'] = (
        not available or _finite(row.get('pre_book_ts')) is not None)
    checks[f'{prefix}_pre_book_age_range'] = (
        not available or (
            _finite(row.get('pre_book_age')) is not None
            and 0 <= float(row['pre_book_age']) <= 300.0 + 1e-9))

    book = row.get('pre_book')
    if not isinstance(book, dict):
        checks[f'{prefix}_missing_book_features_are_null'] = all(
            row.get(feature) is None for feature in PREBOOK_FEATURES)
    else:
        bid = _finite(book.get('yes_bid'))
        ask = _finite(book.get('yes_ask'))
        bid_sz = _finite(book.get('yes_bid_sz'))
        ask_sz = _finite(book.get('yes_ask_sz'))
        mid = (bid + ask) / 2.0 if bid is not None and ask is not None else None
        spread = ask - bid if bid is not None and ask is not None else None
        expected = {
            'pre_yes_bid': bid,
            'pre_yes_ask': ask,
            'pre_yes_bid_sz': bid_sz,
            'pre_yes_ask_sz': ask_sz,
            'pre_yes_mid': mid,
            'pre_spread': spread,
            'target_size_to_pre_ask_sz': (
                size / ask_sz
                if size is not None and ask_sz is not None and ask_sz > 0
                else None),
            'target_notional_to_pre_ask_notional': (
                size * price / (ask_sz * ask)
                if size is not None and price is not None and ask_sz is not None
                and ask is not None and ask_sz > 0 and ask > 0 else None),
            'signal_price_gap_to_pre_ask': (
                price - ask if price is not None and ask is not None else None),
            'signal_price_gap_to_pre_mid': (
                price - mid if price is not None and mid is not None else None),
            'signal_price_gap_to_pre_bid': (
                price - bid if price is not None and bid is not None else None),
        }
        for feature, value in expected.items():
            checks[f'{prefix}_feature_{feature}_matches_book'] = _close(
                row.get(feature), value)

    copy_fills = row.get('copy_fills')
    copy_shares = _finite(row.get('copy_shares'))
    copy_ratio = _finite(row.get('copy_fill_ratio'))
    checks[f'{prefix}_copy_fill_count_integer'] = (
        isinstance(copy_fills, int) and copy_fills >= 0)
    checks[f'{prefix}_copy_shares_nonnegative'] = (
        copy_shares is not None and copy_shares >= 0)
    checks[f'{prefix}_copy_fill_ratio_reconciles'] = (
        _close(copy_ratio, copy_shares / size
               if copy_shares is not None and size is not None and size > 0
               else None))
    checks[f'{prefix}_copy_ratio_range'] = (
        copy_ratio is not None and 0 <= copy_ratio <= 1.0 + 1e-7)
    checks[f'{prefix}_copy_filled_label'] = (
        bool(row.get('copy_filled')) is bool(copy_fills))
    expected_stratum = (
        'COPY_FILLED_REQUEST' if bool(copy_fills)
        else 'BOOK_MATCHED_UNFILLED' if bool(row.get('post_book_available'))
        else 'NO_POST_BOOK')
    checks[f'{prefix}_stratum_reconciles'] = (
        row.get('target_stratum') == expected_stratum)


def reconcile_output(
    result: dict[str, Any], rows: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """Recompute Stage AD aggregates from the stored row-level documents."""
    by_sample: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        by_sample[str(row.get('sample') or '')].append(row)
    samples = result.get('samples') or {}
    checks: dict[str, bool] = {}
    checks['samples_match_row_labels'] = set(samples) == set(by_sample)
    checks['sample_labels_exact'] = set(samples) == {'early', 'late'}
    features: dict[str, Any] = {}
    strata: dict[str, Any] = {}
    coverages: dict[str, Any] = {}
    contexts: dict[str, Any] = {}
    row_check_counts: dict[str, Any] = {}
    for label, sample in samples.items():
        sample_rows = by_sample.get(label, [])
        checks[f'{label}_has_rows'] = bool(sample_rows)
        seen: set[int] = set()
        row_pass = row_fail = 0
        for index, row in enumerate(sample_rows):
            signal_index = row.get('signal_index')
            row_checks: dict[str, bool] = {
                f'{label}_row_{index}_signal_index_integer': (
                    isinstance(signal_index, int) and signal_index >= 0),
                f'{label}_row_{index}_signal_index_unique': (
                    isinstance(signal_index, int) and signal_index not in seen),
            }
            if isinstance(signal_index, int):
                seen.add(signal_index)
            _feature_value_checks(row_checks, label, row, index)
            for name, value in row_checks.items():
                if value:
                    row_pass += 1
                else:
                    row_fail += 1
                    checks[name] = False
        checks[f'{label}_row_checks_all_pass'] = row_fail == 0
        checks[f'{label}_signal_indices_contiguous'] = (
            seen == set(range(len(sample_rows))))
        row_check_counts[label] = {
            'passed': row_pass, 'failed': row_fail,
            'total': row_pass + row_fail,
        }

        feature_summary = {
            feature: _summarize_feature(sample_rows, feature)
            for feature in FEATURES
        }
        sample_strata = {}
        for stratum in STRATA:
            subset = [
                row for row in sample_rows
                if row.get('target_stratum') == stratum]
            sample_strata[stratum] = {
                'rows': len(subset),
                'features': {
                    feature: _describe_feature(subset, feature)
                    for feature in FEATURES
                },
            }
        coverage = {
            'signals': len(sample_rows),
            'pre_book_available': sum(
                bool(row.get('pre_book_available')) for row in sample_rows),
            'pre_book_missing': sum(
                not bool(row.get('pre_book_available')) for row in sample_rows),
            'pre_book_available_rate': (
                sum(bool(row.get('pre_book_available')) for row in sample_rows)
                / len(sample_rows) if sample_rows else None),
            'pre_book_age': _distribution([
                float(row['pre_book_age']) for row in sample_rows
                if row.get('pre_book_available')
                and _finite(row.get('pre_book_age')) is not None
            ]),
            'copy_filled_requests': sum(
                bool(row.get('copy_filled')) for row in sample_rows),
            'copy_fills': sum(int(row.get('copy_fills') or 0)
                              for row in sample_rows),
            'copy_shares': sum(float(row.get('copy_shares') or 0)
                               for row in sample_rows),
            'copy_fill_ratio': _distribution([
                float(row['copy_fill_ratio']) for row in sample_rows]),
        }
        context = _target_context(sample_rows)
        for feature, actual in feature_summary.items():
            _compare(
                checks, f'{label}_feature_{feature}_summary',
                actual, (sample.get('features') or {}).get(feature))
        for stratum, actual in sample_strata.items():
            expected = (sample.get('strata') or {}).get(stratum) or {}
            checks[f'{label}_stratum_{stratum}_rows'] = (
                actual['rows'] == expected.get('rows'))
            for feature, actual_feature in actual['features'].items():
                _compare(
                    checks,
                    f'{label}_stratum_{stratum}_feature_{feature}',
                    actual_feature,
                    (expected.get('features') or {}).get(feature),
                )
        _compare(checks, f'{label}_coverage', coverage,
                 sample.get('coverage'))
        _compare(checks, f'{label}_target_context', context,
                 sample.get('target_context'))
        checks[f'{label}_stratum_partition'] = (
            sum(value['rows'] for value in sample_strata.values())
            == len(sample_rows))
        checks[f'{label}_available_partition'] = (
            coverage['pre_book_available'] + coverage['pre_book_missing']
            == len(sample_rows))
        features[label] = feature_summary
        strata[label] = sample_strata
        coverages[label] = coverage
        contexts[label] = context

    replication = _replication(features.get('early', {}), features.get('late', {}))
    checks['feature_replication_matches_result'] = _equal(
        replication, result.get('feature_replication'))
    checks['kind'] = result.get('kind') == 'target_prebook_copyability'
    checks['status'] = result.get('status') == 'DESCRIPTIVE_DIAGNOSTIC_ONLY'
    checks['production_no_go'] = result.get('production') == 'NO-GO'
    checks['promotion_authority_false'] = not bool(
        (result.get('protocol') or {}).get('promotion_authority', True))
    checks['embedded_checks_all_true'] = all(
        bool(value) for value in (result.get('checks') or {}).values())
    return {
        'ok': all(checks.values()),
        'checks': checks,
        'recomputed': {
            'coverage': coverages,
            'features': features,
            'strata': strata,
            'target_context': contexts,
            'feature_replication': replication,
            'row_check_counts': row_check_counts,
        },
    }


def _source_checks(
    out_dir: Path, result: dict[str, Any], rows: Sequence[dict[str, Any]]
) -> tuple[dict[str, bool], dict[str, Any]]:
    checks: dict[str, bool] = {}
    source_audit = _load_json(out_dir / 'SOURCE_AUDIT.json')
    feature_summary = _load_json(out_dir / 'FEATURE_SUMMARY.json')
    target_context = _load_json(out_dir / 'TARGET_CONTEXT.json')
    checks['source_audit_checks_all_true'] = all(
        bool(value) for value in (source_audit.get('checks') or {}).values())
    checks['source_audit_checks_match_result'] = _equal(
        source_audit.get('checks'), result.get('checks'))
    checks['feature_summary_features_exact'] = (
        tuple(feature_summary.get('features') or ()) == FEATURES)
    checks['feature_summary_replication_matches_result'] = _equal(
        feature_summary.get('replication'), result.get('feature_replication'))
    checks['target_context_matches_result'] = _equal(
        target_context.get('samples'), {
            label: sample.get('target_context')
            for label, sample in (result.get('samples') or {}).items()
        })

    stage_ac_doc = source_audit.get('stage_ac') or {}
    stage_ac_dir = _source_path(stage_ac_doc.get('path') or '')
    stage_ac_result_path = stage_ac_dir / 'RESULT.json'
    stage_ac_audit_path = stage_ac_dir / 'AUDIT.json'
    checks['stage_ac_result_sha256'] = (
        stage_ac_result_path.exists()
        and _sha256(stage_ac_result_path) == stage_ac_doc.get('result_sha256'))
    checks['stage_ac_audit_sha256'] = (
        stage_ac_audit_path.exists()
        and _sha256(stage_ac_audit_path) == stage_ac_doc.get('audit_sha256'))
    stage_ac_audit = _load_json(stage_ac_audit_path)
    checks['stage_ac_audit_ok'] = bool(stage_ac_audit.get('ok'))

    target_rows = _load_jsonl(stage_ac_dir / 'TARGET_SIGNALS.jsonl')
    copy_fills = _load_jsonl(stage_ac_dir / 'COPY_FILLS.jsonl')
    targets_by_sample: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    fills_by_sample: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in target_rows:
        targets_by_sample[str(row.get('sample') or '')].append(row)
    for row in copy_fills:
        fills_by_sample[str(row.get('sample') or '')].append(row)
    rows_by_sample: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        rows_by_sample[str(row.get('sample') or '')].append(row)

    source_map: dict[str, Any] = {}
    for label, sample in (result.get('samples') or {}).items():
        source = sample.get('source') or {}
        source_map[label] = source
        checks[f'{label}_source_matches_source_audit'] = _equal(
            source, (source_audit.get('samples') or {}).get(label))
        for key, filename in (
            ('result_sha256', 'result.json'),
            ('audit_sha256', 'AUDIT_UNFILTERED.json'),
            ('signals_sha256', 'selected_signals_unfiltered.jsonl'),
        ):
            path = _source_path(source.get('sample_dir') or '') / filename
            checks[f'{label}_{key}_source_file'] = (
                path.exists() and _sha256(path) == source.get(key))
        checks[f'{label}_stage_ac_result_sha256'] = (
            source.get('stage_ac_result_sha256')
            == source_audit.get('stage_ac', {}).get('result_sha256'))
        checks[f'{label}_stage_ac_audit_sha256'] = (
            source.get('stage_ac_audit_sha256')
            == source_audit.get('stage_ac', {}).get('audit_sha256'))

        sample_rows = rows_by_sample.get(label, [])
        sample_targets = targets_by_sample.get(label, [])
        sample_fills = fills_by_sample.get(label, [])
        checks[f'{label}_stage_ac_target_count'] = (
            len(sample_rows) == len(sample_targets))
        targets_by_index = {
            int(row['signal_index']): row for row in sample_targets}
        creates_by_index: dict[int, list[dict[str, Any]]] = collections.defaultdict(list)
        for fill in sample_fills:
            creates_by_index[int(fill['signal_index'])].append(fill)
        checks[f'{label}_stage_ac_fill_mapping'] = all(
            int(row['signal_index']) in targets_by_index for row in sample_fills)
        target_mismatches = []
        fill_mismatches = []
        for row in sample_rows:
            index = int(row['signal_index'])
            target = targets_by_index.get(index)
            if target is None:
                target_mismatches.append(index)
                continue
            if (
                str(target.get('cond') or '').lower()
                != str(row.get('cond') or '').lower()
                or not _close(target.get('target_size'), row.get('target_size'))
                or bool(target.get('book_available'))
                != bool(row.get('post_book_available'))
            ):
                target_mismatches.append(index)
            signal_fills = creates_by_index.get(index, [])
            expected_shares = sum(float(fill['size']) for fill in signal_fills)
            if (
                len(signal_fills) != int(row.get('copy_fills') or 0)
                or not _close(expected_shares, row.get('copy_shares'))
                or bool(signal_fills) is not bool(row.get('copy_filled'))
            ):
                fill_mismatches.append(index)
        checks[f'{label}_stage_ac_target_identity'] = not target_mismatches
        checks[f'{label}_stage_ac_copy_fill_identity'] = not fill_mismatches
        checks[f'{label}_stage_ac_copy_fill_count'] = (
            len(sample_fills) == sum(
                int(row.get('copy_fills') or 0) for row in sample_rows))
        checks[f'{label}_stage_ac_copy_shares'] = _close(
            len(sample_fills) and sum(float(row['size']) for row in sample_fills),
            sum(float(row.get('copy_shares') or 0) for row in sample_rows))
        checks[f'{label}_stage_ac_stratum_partition'] = _equal(
            collections.Counter(
                str(row.get('target_stratum')) for row in sample_rows),
            collections.Counter({
                'COPY_FILLED_REQUEST': len({
                    int(fill['signal_index']) for fill in sample_fills}),
                'BOOK_MATCHED_UNFILLED': sum(
                    bool(target.get('book_available'))
                    for target in sample_targets
                    if int(target['signal_index']) not in creates_by_index),
                'NO_POST_BOOK': sum(
                    not bool(target.get('book_available'))
                    for target in sample_targets
                    if int(target['signal_index']) not in creates_by_index),
            }))
        checks[f'{label}_feature_summary_matches_result'] = _equal(
            (feature_summary.get('samples') or {}).get(label),
            {
                'features': sample.get('features'),
                'strata': sample.get('strata'),
            })

    checks['feature_summary_sample_labels'] = (
        set((feature_summary.get('samples') or {})) == set(result.get('samples') or {}))
    checks['target_context_sample_labels'] = (
        set((target_context.get('samples') or {})) == set(result.get('samples') or {}))
    return checks, {
        'stage_ac_dir': str(stage_ac_dir),
        'source_audit_sha256': _sha256(out_dir / 'SOURCE_AUDIT.json'),
        'feature_summary_sha256': _sha256(out_dir / 'FEATURE_SUMMARY.json'),
        'target_context_sha256': _sha256(out_dir / 'TARGET_CONTEXT.json'),
        'stage_ac_audit_ok': bool(stage_ac_audit.get('ok')),
        'stage_ac_targets': len(target_rows),
        'stage_ac_copy_fills': len(copy_fills),
        'samples': source_map,
    }


def audit(out_dir: str | Path, output: str | Path | None = None) -> dict[str, Any]:
    out_dir = _source_path(out_dir)
    result = _load_json(out_dir / 'RESULT.json')
    rows = _load_jsonl(out_dir / 'PREBOOK_SIGNALS.jsonl')
    reconciled = reconcile_output(result, rows)
    source, source_summary = _source_checks(out_dir, result, rows)
    checks = {**reconciled['checks'], **source}
    checks['all_checks_pass'] = all(checks.values())
    doc = {
        'kind': KIND,
        'ok': checks['all_checks_pass'],
        'result_dir': str(out_dir),
        'result_sha256': _sha256(out_dir / 'RESULT.json'),
        'prebook_signals_sha256': _sha256(out_dir / 'PREBOOK_SIGNALS.jsonl'),
        'checks': checks,
        'source': source_summary,
        'recomputed': reconciled['recomputed'],
    }
    target = Path(output) if output else out_dir / 'AUDIT.json'
    target.write_text(
        json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result_dir')
    parser.add_argument('--output')
    args = parser.parse_args()
    doc = audit(args.result_dir, output=args.output)
    print(json.dumps({
        'kind': doc['kind'],
        'ok': doc['ok'],
        'failed_checks': sorted(
            key for key, value in doc['checks'].items() if not value),
    }, indent=2, sort_keys=True))
    raise SystemExit(0 if doc['ok'] else 1)


if __name__ == '__main__':
    main()
