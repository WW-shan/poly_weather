#!/usr/bin/env python3
"""Stage AD: causal pre-signal-book copyability diagnostic."""
from __future__ import annotations

import collections
import math
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_fill_copy_backtest as tfc

FEATURES = (
    'pre_book_age', 'pre_yes_bid', 'pre_yes_ask', 'pre_yes_bid_sz',
    'pre_yes_ask_sz', 'pre_yes_mid', 'pre_spread', 'target_size',
    'target_notional', 'target_size_to_pre_ask_sz',
    'target_notional_to_pre_ask_notional', 'signal_price_gap_to_pre_ask',
    'signal_price_gap_to_pre_mid', 'signal_price_gap_to_pre_bid',
    'days_to_event', 'ladder_position',
)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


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


def _average_ranks(values: Sequence[float]) -> list[float]:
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


def load_prebook_signals(
    signals: Iterable[dict[str, Any]],
    books_path: str | Path,
    empty_path: str | Path,
    *,
    max_age: float = 300.0,
) -> list[dict[str, Any]]:
    """Attach the latest observed book at or before each target signal time."""
    originals = [dict(row) for row in signals]
    pre_requests = []
    for index, signal in enumerate(originals):
        signal_ts = _finite(signal.get('signal_ts'))
        if signal_ts is None or signal_ts <= 0:
            raise ValueError(f'signal {index}: invalid signal_ts')
        row = dict(signal)
        row['exec_ts'] = signal_ts
        pre_requests.append(row)
    attached = tfc.load_book_at_requests(
        pre_requests,
        books_path,
        empty_path,
        max_age=float(max_age),
        selection='latest_before',
    )
    out = []
    for original, pre in zip(originals, attached):
        out.append({
            **original,
            'pre_book': pre.get('book'),
            'pre_book_ts': pre.get('book_ts'),
            'pre_book_age': pre.get('book_age'),
            'pre_book_selection': 'latest_before',
            'pre_book_max_age': float(max_age),
        })
    return out


def extract_prebook_features(
    signal: dict[str, Any], target_row: dict[str, Any]
) -> dict[str, Any]:
    """Compute the fixed Stage AD features without using post-signal fields."""
    size = _finite(target_row.get('target_size'))
    if size is None:
        size = _finite(signal.get('target_size'))
    price = _finite(target_row.get('signal_price'))
    if price is None:
        price = _finite(signal.get('signal_price'))
    features = {feature: None for feature in FEATURES}
    features['target_size'] = size
    features['days_to_event'] = _finite(target_row.get('days_to_event'))
    features['ladder_position'] = _finite(target_row.get('ladder_position'))
    if size is not None and price is not None:
        features['target_notional'] = size * price

    book = signal.get('pre_book')
    if not isinstance(book, dict):
        return features
    features['pre_book_age'] = _finite(signal.get('pre_book_age'))
    bid = _finite(book.get('yes_bid'))
    ask = _finite(book.get('yes_ask'))
    bid_sz = _finite(book.get('yes_bid_sz'))
    ask_sz = _finite(book.get('yes_ask_sz'))
    features.update({
        'pre_yes_bid': bid,
        'pre_yes_ask': ask,
        'pre_yes_bid_sz': bid_sz,
        'pre_yes_ask_sz': ask_sz,
    })
    mid = (bid + ask) / 2.0 if bid is not None and ask is not None else None
    spread = ask - bid if bid is not None and ask is not None else None
    features['pre_yes_mid'] = mid
    features['pre_spread'] = spread
    if size is not None and ask_sz is not None and ask_sz > 0:
        features['target_size_to_pre_ask_sz'] = size / ask_sz
    if (size is not None and price is not None and ask_sz is not None
            and ask is not None and ask_sz > 0 and ask > 0):
        features['target_notional_to_pre_ask_notional'] = (
            size * price / (ask_sz * ask))
    if price is not None and ask is not None:
        features['signal_price_gap_to_pre_ask'] = price - ask
    if price is not None and mid is not None:
        features['signal_price_gap_to_pre_mid'] = price - mid
    if price is not None and bid is not None:
        features['signal_price_gap_to_pre_bid'] = price - bid
    return features


def auc_copy_filled(
    rows: Sequence[dict[str, Any]], feature: str
) -> float | None:
    pairs = [
        (float(row[feature]), bool(row.get('copy_filled')))
        for row in rows
        if _finite(row.get(feature)) is not None
    ]
    positives = [value for value, label in pairs if label]
    negatives = [value for value, label in pairs if not label]
    if not positives or not negatives:
        return None
    values = [value for value, _label in pairs]
    ranks = _average_ranks(values)
    positive_rank_sum = sum(
        rank for rank, (_value, label) in zip(ranks, pairs) if label)
    auc = (
        positive_rank_sum - len(positives) * (len(positives) + 1) / 2.0
    ) / (len(positives) * len(negatives))
    return auc


def spearman_copy_fill_ratio(
    rows: Sequence[dict[str, Any]], feature: str
) -> float | None:
    pairs = [
        (float(row[feature]), float(row['copy_fill_ratio']))
        for row in rows
        if _finite(row.get(feature)) is not None
        and _finite(row.get('copy_fill_ratio')) is not None
    ]
    if len(pairs) < 2:
        return None
    left = _average_ranks([row[0] for row in pairs])
    right = _average_ranks([row[1] for row in pairs])
    return _pearson(left, right)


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


def summarize_feature(
    rows: Sequence[dict[str, Any]], feature: str
) -> dict[str, Any]:
    values = [float(row[feature]) for row in rows
              if _finite(row.get(feature)) is not None]
    filled = [float(row[feature]) for row in rows
              if row.get('copy_filled')
              and _finite(row.get(feature)) is not None]
    unfilled = [float(row[feature]) for row in rows
                if not row.get('copy_filled')
                and _finite(row.get(feature)) is not None]
    filled_mean = _mean(filled)
    unfilled_mean = _mean(unfilled)
    filled_var = _variance(filled)
    unfilled_var = _variance(unfilled)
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
        'auc_copy_filled': auc_copy_filled(rows, feature),
        'spearman_copy_fill_ratio': spearman_copy_fill_ratio(rows, feature),
    }


def describe_feature(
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


def _sha256(path: str | Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    import json
    out = []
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
    import json
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    import json
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def _aggregate_target_context(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    shares = sum(float(row['target_shares']) for row in rows)
    net = sum(float(row['target_net_worst']) for row in rows)
    resolved = [row for row in rows if bool(row.get('target_resolved'))]
    conditions = {str(row['cond']).lower() for row in rows}
    resolved_conditions = {str(row['cond']).lower() for row in resolved}
    resolved_shares = sum(float(row['target_shares']) for row in resolved)
    return {
        'orders': len(rows),
        'shares': shares,
        'cost': sum(float(row['target_cost']) for row in rows),
        'fee': sum(float(row['target_fee']) for row in rows),
        'net_worst': net,
        'unit_edge_worst': net / shares if shares > 0 else None,
        'resolved_orders': len(resolved),
        'resolved_pnl': sum(float(row['target_pnl']) for row in resolved),
        'coverage': (
            len(resolved_conditions) / len(conditions) if conditions else None),
    }


def _target_context_groups(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    groups = {'ALL': list(rows)}
    groups['PREBOOK_AVAILABLE'] = [
        row for row in rows if row.get('pre_book_available')]
    groups['PREBOOK_MISSING'] = [
        row for row in rows if not row.get('pre_book_available')]
    for stratum in (
        'COPY_FILLED_REQUEST', 'BOOK_MATCHED_UNFILLED', 'NO_POST_BOOK'):
        groups[stratum] = [
            row for row in rows if row.get('target_stratum') == stratum]
        groups[f'PREBOOK_AVAILABLE/{stratum}'] = [
            row for row in groups['PREBOOK_AVAILABLE']
            if row.get('target_stratum') == stratum]
        groups[f'PREBOOK_MISSING/{stratum}'] = [
            row for row in groups['PREBOOK_MISSING']
            if row.get('target_stratum') == stratum]
    return {name: _aggregate_target_context(items)
            for name, items in groups.items()}


def _feature_replication(
    early: dict[str, dict[str, Any]], late: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    out = []
    for feature in FEATURES:
        e = early.get(feature) or {}
        l = late.get(feature) or {}
        e_smd = _finite(e.get('standardized_mean_difference'))
        l_smd = _finite(l.get('standardized_mean_difference'))
        e_auc = _finite(e.get('auc_copy_filled'))
        l_auc = _finite(l.get('auc_copy_filled'))
        e_rho = _finite(e.get('spearman_copy_fill_ratio'))
        l_rho = _finite(l.get('spearman_copy_fill_ratio'))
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


def _sample_rows(
    label: str,
    sample_dir: str | Path,
    stage_ac_dir: str | Path,
    target_rows: Sequence[dict[str, Any]],
    copy_fills: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    import json
    sample_dir = Path(sample_dir)
    result_doc = json.loads((sample_dir / 'result.json').read_text(encoding='utf-8'))
    audit_doc = json.loads(
        (sample_dir / 'AUDIT_UNFILTERED.json').read_text(encoding='utf-8'))
    if not audit_doc.get('ok'):
        raise ValueError(f'{label}: Stage AA/AB audit is not ok')
    meta = result_doc['sample']
    signals = _load_jsonl(sample_dir / 'selected_signals_unfiltered.jsonl')
    pre_signals = load_prebook_signals(
        signals, meta['books_path'], meta['empty_books_path'], max_age=300.0)
    targets = [dict(row) for row in target_rows if row.get('sample') == label]
    fills = [dict(row) for row in copy_fills if row.get('sample') == label]
    if len(targets) != len(signals):
        raise ValueError(f'{label}: Stage AC target rows do not match signals')
    by_index = {int(row['signal_index']): row for row in targets}
    if len(by_index) != len(targets):
        raise ValueError(f'{label}: duplicate Stage AC signal index')
    fills_by_index = collections.defaultdict(list)
    for fill in fills:
        fills_by_index[int(fill['signal_index'])].append(fill)

    rows = []
    for index, (signal, pre_signal) in enumerate(zip(signals, pre_signals)):
        target = by_index.get(index)
        if target is None:
            raise ValueError(f'{label}: missing Stage AC target row {index}')
        target_size = _finite(target.get('target_size'))
        if target_size is None or target_size <= 0:
            raise ValueError(f'{label}: invalid target_size at {index}')
        signal_fills = fills_by_index.get(index, [])
        copy_shares = sum(float(row['size']) for row in signal_fills)
        if copy_shares > target_size + 1e-7:
            raise ValueError(f'{label}: copy shares exceed target at {index}')
        copy_ratio = copy_shares / target_size
        if bool(signal_fills):
            stratum = 'COPY_FILLED_REQUEST'
        elif bool(target.get('book_available')):
            stratum = 'BOOK_MATCHED_UNFILLED'
        else:
            stratum = 'NO_POST_BOOK'
        feature_row = extract_prebook_features(pre_signal, target)
        rows.append({
            **feature_row,
            'sample': label,
            'signal_index': index,
            'event': signal.get('event'),
            'cond': str(signal.get('cond') or '').lower(),
            'signal_date': signal.get('_signal_date'),
            'event_date': signal.get('_event_date'),
            'signal_ts': _finite(signal.get('signal_ts')),
            'signal_price': _finite(signal.get('signal_price')),
            'target_shares': float(target['target_shares']),
            'target_cost': float(target['target_cost']),
            'target_fee': float(target['target_fee']),
            'target_payout': float(target['payout']),
            'target_net_worst': float(target['net_worst']),
            'target_resolved': bool(target.get('resolved')),
            'target_pnl': float(target.get('pnl') or 0.0),
            'pre_book_available': isinstance(pre_signal.get('pre_book'), dict),
            'post_book_available': bool(target.get('book_available')),
            'pre_book_ts': pre_signal.get('pre_book_ts'),
            'pre_book_age': feature_row['pre_book_age'],
            'pre_book': pre_signal.get('pre_book'),
            'copy_fills': len(signal_fills),
            'copy_shares': copy_shares,
            'copy_fill_ratio': copy_ratio,
            'copy_filled': bool(signal_fills),
            'target_stratum': stratum,
        })
    features = {
        feature: summarize_feature(rows, feature) for feature in FEATURES
    }
    strata = {}
    for stratum in (
        'COPY_FILLED_REQUEST', 'BOOK_MATCHED_UNFILLED', 'NO_POST_BOOK'):
        stratum_rows = [
            row for row in rows if row['target_stratum'] == stratum]
        strata[stratum] = {
            'rows': len(stratum_rows),
            'features': {
                feature: describe_feature(stratum_rows, feature)
                for feature in FEATURES
            },
        }
    checks = {
        'stage_ab_audit_ok': bool(audit_doc.get('ok')),
        'signal_count_matches_targets': len(signals) == len(targets),
        'copy_fills_map_to_signals': all(
            int(row['signal_index']) in by_index for row in fills),
        'all_signals_taker_yes_cheap': all(
            str(row.get('source_role') or '').lower() == 'taker'
            and str(row.get('side') or '').lower() == 'yes'
            and 0 < float(row.get('signal_price') or 0) < 0.30
            for row in signals),
        'all_prebook_timestamps_causal': all(
            row['pre_book_ts'] is None
            or float(row['pre_book_ts']) <= float(row['signal_ts']) + 1e-9
            for row in rows),
        'all_available_prebook_ages_valid': all(
            (not row['pre_book_available'])
            or (row['pre_book_age'] is not None
                and 0 <= float(row['pre_book_age']) <= 300.0 + 1e-9)
            for row in rows),
        'copy_fill_ratios_valid': all(
            0 <= float(row['copy_fill_ratio']) <= 1.0 + 1e-9
            for row in rows),
        'stratum_partition_reconciles': (
            sum(value['rows'] for value in strata.values()) == len(rows)),
        'prebook_available_has_timestamp': all(
            (not row['pre_book_available']) or row['pre_book_ts'] is not None
            for row in rows),
    }
    checks['all_checks_pass'] = all(checks.values())
    if not checks['all_checks_pass']:
        raise RuntimeError(f'{label}: Stage AD checks failed: {checks}')
    return {
        'label': label,
        'start_date': meta['start_date'],
        'end_date': meta['end_date'],
        'rows': rows,
        'features': features,
        'strata': strata,
        'target_context': _target_context_groups(rows),
        'coverage': {
            'signals': len(rows),
            'pre_book_available': sum(row['pre_book_available'] for row in rows),
            'pre_book_missing': sum(not row['pre_book_available'] for row in rows),
            'pre_book_available_rate': (
                sum(row['pre_book_available'] for row in rows) / len(rows)
                if rows else None),
            'pre_book_age': _distribution([
                float(row['pre_book_age']) for row in rows
                if row['pre_book_available'] and _finite(row['pre_book_age']) is not None
            ]),
            'copy_filled_requests': sum(row['copy_filled'] for row in rows),
            'copy_fills': len(fills),
            'copy_shares': sum(float(row['size']) for row in fills),
            'copy_fill_ratio': _distribution([
                float(row['copy_fill_ratio']) for row in rows]),
        },
        'checks': checks,
        'source': {
            'sample_dir': str(sample_dir),
            'result': str(sample_dir / 'result.json'),
            'result_sha256': _sha256(sample_dir / 'result.json'),
            'audit': str(sample_dir / 'AUDIT_UNFILTERED.json'),
            'audit_sha256': _sha256(sample_dir / 'AUDIT_UNFILTERED.json'),
            'signals': str(sample_dir / 'selected_signals_unfiltered.jsonl'),
            'signals_sha256': _sha256(
                sample_dir / 'selected_signals_unfiltered.jsonl'),
            'books_path': meta['books_path'],
            'empty_books_path': meta['empty_books_path'],
            'stage_ac_dir': str(stage_ac_dir),
            'stage_ac_result_sha256': _sha256(Path(stage_ac_dir) / 'RESULT.json'),
            'stage_ac_audit_sha256': _sha256(Path(stage_ac_dir) / 'AUDIT.json'),
        },
    }


def _render_readme(result: dict[str, Any]) -> str:
    early = result['samples']['early']
    late = result['samples']['late']
    lines = [
        '# Stage AD — Pre-Signal Book Copyability',
        '',
        '- **Status:** `DESCRIPTIVE_DIAGNOSTIC_ONLY`; production **NO-GO**.',
        '- **Promotion authority:** none.',
        '- **Protocol:** `STAGE_AD_PREBOOK_COPYABILITY_PROTOCOL.md`.',
        '- **Reproducer:** `scripts/target_prebook_copyability.py`.',
        '',
        '## Pre-book coverage',
        '',
        '| window | signals | pre-book available | missing | median age | copy-filled requests | copy shares |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for sample in (early, late):
        cov = sample['coverage']
        lines.append(
            f"| {sample['label']} | {cov['signals']} | "
            f"{cov['pre_book_available']} ({_pct(cov['pre_book_available_rate'])}) | "
            f"{cov['pre_book_missing']} | "
            f"{cov['pre_book_age']['p50'] if cov['pre_book_age']['p50'] is not None else 'n/a'}s | "
            f"{cov['copy_filled_requests']} | {cov['copy_shares']:.2f} |")
    lines.extend([
        '',
        'Pre-book is the latest observed quote at or before target `signal_ts`,',
        'never a future row. It is descriptive and does not assert that the old',
        'quote stayed executable.',
        '',
        '## Feature associations with copy-filled requests',
        '',
        '| feature | early SMD | late SMD | same dir | early AUC | late AUC | early rho | late rho |',
        '|---|---:|---:|---|---:|---:|---:|---:|',
    ])
    for row in result['feature_replication'][:12]:
        lines.append(
            f"| `{row['feature']}` | {_num(row['early_smd'])} | "
            f"{_num(row['late_smd'])} | {row['smd_same_direction']} | "
            f"{_num(row['early_auc'])} | {_num(row['late_auc'])} | "
            f"{_num(row['early_spearman'])} | {_num(row['late_spearman'])} |")
    lines.extend([
        '',
        'SMD and AUC are descriptive associations with the **future copyability',
        'label**, not gates. `rho` is Spearman correlation with the continuous',
        'copy fill ratio. No threshold or selected subset is promoted.',
        '',
        '## Target economics by pre-book/copyability group',
        '',
        '| window | group | orders | shares | target net worst | target unit | target coverage |',
        '|---|---|---:|---:|---:|---:|---:|',
    ])
    for sample in (early, late):
        for name, row in sample['target_context'].items():
            if name not in {
                'PREBOOK_AVAILABLE', 'PREBOOK_MISSING',
                'COPY_FILLED_REQUEST', 'BOOK_MATCHED_UNFILLED', 'NO_POST_BOOK',
            }:
                continue
            lines.append(
                f"| {sample['label']} | `{name}` | {row['orders']} | "
                f"{row['shares']:.2f} | {_money(row['net_worst'])} | "
                f"{_c_per_share(row['unit_edge_worst'])} | {_pct(row['coverage'])} |")
    lines.extend([
        '',
        '## Interpretation',
        '',
        '- This diagnostic asks whether the last observable pre-signal quote and',
        '  target order size explain later copyability.',
        '- A replicated association is only a candidate for a separately',
        '  preregistered test. It is not a production filter.',
        '- If pre-book depth does not explain copyability, the next technical',
        '  question is pre-inclusion transaction/order observation.',
        '- No MERGE/CONVERSION alpha and no real order path are involved.',
    ])
    return '\n'.join(lines) + '\n'


def _num(value: Any) -> str:
    return 'n/a' if value is None else f'{float(value):+.3f}'


def _money(value: Any) -> str:
    return 'n/a' if value is None else f'{float(value):+.2f}'


def _pct(value: Any) -> str:
    return 'n/a' if value is None else f'{100 * float(value):.1f}%'


def _c_per_share(value: Any) -> str:
    return 'n/a' if value is None else f'{100 * float(value):+.2f}c'


def run(
    *,
    out_dir: str | Path,
    early: str | Path,
    late: str | Path,
    stage_ac_dir: str | Path,
) -> dict[str, Any]:
    """Run the fixed Stage AD pre-signal-book diagnostic."""
    import json
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stage_ac_dir = Path(stage_ac_dir)
    stage_ac_result = json.loads(
        (stage_ac_dir / 'RESULT.json').read_text(encoding='utf-8'))
    stage_ac_audit = json.loads(
        (stage_ac_dir / 'AUDIT.json').read_text(encoding='utf-8'))
    if not stage_ac_audit.get('ok'):
        raise ValueError('Stage AC audit is not ok')
    if stage_ac_result.get('status') != 'POST_HOC_DIAGNOSTIC_ONLY':
        raise ValueError('unexpected Stage AC status')
    targets = _load_jsonl(stage_ac_dir / 'TARGET_SIGNALS.jsonl')
    fills = _load_jsonl(stage_ac_dir / 'COPY_FILLS.jsonl')
    samples = {
        'early': _sample_rows('early', early, stage_ac_dir, targets, fills),
        'late': _sample_rows('late', late, stage_ac_dir, targets, fills),
    }
    replication = _feature_replication(
        samples['early']['features'], samples['late']['features'])
    checks = {}
    for label, sample in samples.items():
        for key, value in sample['checks'].items():
            checks[f'{label}_{key}'] = bool(value)
    checks['stage_ac_audit_ok'] = True
    checks['all_checks_pass'] = all(checks.values())
    if not checks['all_checks_pass']:
        raise RuntimeError(f'Stage AD checks failed: {checks}')
    result = {
        'kind': 'target_prebook_copyability',
        'status': 'DESCRIPTIVE_DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'protocol': {
            'path': 'data/research/target_behavior_replication_2026-11-04/'
                    'STAGE_AD_PREBOOK_COPYABILITY_PROTOCOL.md',
            'promotion_authority': False,
        },
        'samples': {
            label: {
                key: value for key, value in sample.items() if key != 'rows'
            }
            for label, sample in samples.items()
        },
        'feature_replication': replication,
        'checks': checks,
        'limitations': [
            'Descriptive diagnostic only; no gate, model, or promotion authority.',
            'Pre-book is the latest observed quote at or before signal_ts and may be stale.',
            'Copy-filled labels are from the frozen Stage AC 5s simulation.',
            'No MERGE/CONVERSION alpha is assumed.',
            'Production remains NO-GO.',
        ],
    }
    _write_json(out_dir / 'RESULT.json', result)
    _write_json(out_dir / 'FEATURE_SUMMARY.json', {
        'kind': 'target_prebook_feature_summary',
        'features': FEATURES,
        'replication': replication,
        'samples': {
            label: {
                'features': sample['features'],
                'strata': sample['strata'],
            }
            for label, sample in samples.items()
        },
    })
    _write_json(out_dir / 'TARGET_CONTEXT.json', {
        'samples': {
            label: sample['target_context']
            for label, sample in samples.items()
        }
    })
    _write_json(out_dir / 'SOURCE_AUDIT.json', {
        'stage_ac': {
            'path': str(stage_ac_dir),
            'result_sha256': _sha256(stage_ac_dir / 'RESULT.json'),
            'audit_sha256': _sha256(stage_ac_dir / 'AUDIT.json'),
        },
        'samples': {
            label: sample['source'] for label, sample in samples.items()
        },
        'checks': checks,
    })
    _write_jsonl(
        out_dir / 'PREBOOK_SIGNALS.jsonl',
        ({**row} for label in ('early', 'late') for row in samples[label]['rows']),
    )
    (out_dir / 'README.md').write_text(_render_readme(result), encoding='utf-8')
    (out_dir / 'RUNBOOK.md').write_text(
        '# Stage AD runbook\n\n'
        '```bash\n'
        'python3 scripts/target_prebook_copyability.py \\\n'
        '  --out data/research/target_behavior_replication_2026-11-04/'
        'stage_ad_prebook_copyability_2026-10-14_11-03 \\\n'
        '  --early-dir data/research/target_behavior_replication_2026-11-04/'
        'stage_ab_unfiltered_taker_cheap_yes_delay5_2026-10-14_10-26 \\\n'
        '  --late-dir data/research/target_behavior_replication_2026-11-04/'
        'stage_aa_unfiltered_taker_cheap_yes_delay5_2026-10-27_11-03 \\\n'
        '  --stage-ac-dir data/research/target_behavior_replication_2026-11-04/'
        'stage_ac_target_vs_copy_attribution_2026-10-14_11-03\n'
        'python3 scripts/audit_target_prebook_copyability.py \\\n'
        '  data/research/target_behavior_replication_2026-11-04/'
        'stage_ad_prebook_copyability_2026-10-14_11-03\n'
        '```\n',
        encoding='utf-8')
    files = [p for p in out_dir.iterdir() if p.is_file() and p.name != 'SHA256SUMS']
    (out_dir / 'SHA256SUMS').write_text(
        ''.join(f'{_sha256(path)}  {path.name}\n' for path in sorted(files)),
        encoding='utf-8')
    return result


def main() -> None:
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--early-dir', required=True)
    parser.add_argument('--late-dir', required=True)
    parser.add_argument('--stage-ac-dir', required=True)
    args = parser.parse_args()
    result = run(
        out_dir=args.out,
        early=args.early_dir,
        late=args.late_dir,
        stage_ac_dir=args.stage_ac_dir,
    )
    print(json.dumps({
        'status': result['status'],
        'production': result['production'],
        'checks': result['checks'],
        'samples': {
            label: sample['coverage']
            for label, sample in result['samples'].items()
        },
        'top_features': result['feature_replication'][:8],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
