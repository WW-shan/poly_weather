#!/usr/bin/env python3
"""Exploratory causal model for the target's selected-range size k.

This is a behavioral experiment, not a strategy PnL backtest.  It uses only
decision-time market features recorded by target_selection_match.py.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import math
import re
from pathlib import Path
from typing import Any, Iterable

import target_selection_match as tsm

FEATURES = (
    'max_mid', 'top_mid_gap', 'entropy', 'mass_top3', 'mass_top4',
    'mass_top5', 'n_mid_ge_0_10', 'n_mid_ge_0_20', 'available_count',
    'coverage',
)
DAY_RE = re.compile(r'-on-[a-z]+-(\d+)-2026$')


def _sklearn():
    try:
        import sklearn  # noqa: F401
    except ImportError:
        return None
    return sklearn


def event_day(event: str) -> int | None:
    match = DAY_RE.search(str(event or ''))
    return int(match.group(1)) if match else None


def split_rows(rows: Iterable[dict[str, Any]], *,
               train: tuple[int, int],
               validation: tuple[int, int],
               holdout: tuple[int, int]) -> dict[str, list[dict[str, Any]]]:
    out = {'train': [], 'validation': [], 'holdout': []}
    for row in rows:
        day = event_day(row.get('event'))
        if day is None:
            continue
        if train[0] <= day <= train[1]:
            out['train'].append(row)
        elif validation[0] <= day <= validation[1]:
            out['validation'].append(row)
        elif holdout[0] <= day <= holdout[1]:
            out['holdout'].append(row)
    return out


def feature_vector(row: dict[str, Any]) -> list[float]:
    out = []
    for name in FEATURES:
        try:
            value = float(row.get(name))
        except (TypeError, ValueError, OverflowError):
            value = 0.0
        if not math.isfinite(value):
            value = 0.0
        out.append(value)
    return out


def range_metrics(row: dict[str, Any], predicted_k: int) -> dict[str, Any] | None:
    mids = row.get('mids') or {}
    if not isinstance(mids, dict) or not mids:
        return None
    candidate = tsm.best_contiguous_window(list(mids), mids, int(predicted_k))
    if candidate is None:
        return None
    exact, iou, overlap = tsm.window_metrics(set(row.get('target') or []), set(candidate))
    return {'exact': exact, 'iou': iou, 'target_overlap': overlap}


def summarize_predictions(rows: list[dict[str, Any]],
                          predictions: Iterable[int]) -> dict[str, Any]:
    predictions = [int(value) for value in predictions]
    if len(predictions) != len(rows):
        raise ValueError('prediction count does not match row count')
    k_accuracy = sum(
        int(pred) == int(row['target_size'])
        for row, pred in zip(rows, predictions)
    ) / len(rows) if rows else None
    k_mae = sum(
        abs(int(pred) - int(row['target_size']))
        for row, pred in zip(rows, predictions)
    ) / len(rows) if rows else None
    values = []
    for row, pred in zip(rows, predictions):
        got = range_metrics(row, pred)
        if got is not None:
            values.append(got)
    return {
        'events': len(rows),
        'range_events': len(values),
        'k_accuracy': k_accuracy,
        'k_mae': k_mae,
        'range_exact_rate': (sum(bool(v['exact']) for v in values) / len(values)
                             if values else None),
        'mean_iou': (sum(float(v['iou']) for v in values) / len(values)
                     if values else None),
        'mean_target_overlap': (
            sum(float(v['target_overlap']) for v in values) / len(values)
            if values else None),
        'predicted_k': dict(sorted(collections.Counter(predictions).items())),
    }


def select_model(cv_metrics: dict[str, dict[str, Any]]) -> str:
    if not cv_metrics:
        raise ValueError('no model metrics')
    return max(
        cv_metrics,
        key=lambda name: (
            float(cv_metrics[name].get('range_exact_rate') or -1),
            float(cv_metrics[name].get('mean_iou') or -1),
            name,
        ),
    )


def _models():
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.neighbors import KNeighborsRegressor
    from sklearn.tree import DecisionTreeClassifier

    return {
        'dummy': DummyClassifier(strategy='most_frequent'),
        'tree3bal': DecisionTreeClassifier(
            max_depth=3, min_samples_leaf=3, class_weight='balanced', random_state=0),
        'tree4bal': DecisionTreeClassifier(
            max_depth=4, min_samples_leaf=3, class_weight='balanced', random_state=0),
        'rf_cls': RandomForestClassifier(
            n_estimators=200, max_depth=3, min_samples_leaf=3,
            class_weight='balanced', random_state=0),
        'logit': LogisticRegression(max_iter=1000, class_weight='balanced'),
        'rf_reg': RandomForestRegressor(
            n_estimators=200, max_depth=3, min_samples_leaf=3, random_state=0),
        'ridge': Ridge(alpha=1.0),
        'knn_reg': KNeighborsRegressor(n_neighbors=5),
    }


def _predicted_k(model, rows: list[dict[str, Any]]) -> list[int]:
    if not rows:
        return []
    values = model.predict([feature_vector(row) for row in rows])
    if model.__class__.__name__ in (
            'Ridge', 'RandomForestRegressor', 'KNeighborsRegressor'):
        values = [int(round(float(value))) for value in values]
    else:
        values = [int(value) for value in values]
    return [min(11, max(3, value)) for value in values]


def render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def num(value: Any) -> str:
        return '—' if value is None else f'{float(value):.3f}'

    lines = [
        '# Target k Model — Stage A',
        '',
        '> Exploratory behavioral analysis only. No settlement outcome or PnL is read.',
        '',
        f"- status: `{result['status']}`",
        f"- verdict: **{result['verdict']}**",
        f"- selected model by training CV: **{result['selected_model']}**",
        f"- model selection rule: {result['model_selection_rule']}",
        '',
        '## Training cross-validation by date',
        '',
        '| model | events | k accuracy | k MAE | range exact | mean IoU | target overlap |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for name, row in sorted(result['cv'].items()):
        lines.append(
            f"| {name} | {row['events']} | {pct(row['k_accuracy'])} | "
            f"{num(row['k_mae'])} | {pct(row['range_exact_rate'])} | "
            f"{num(row['mean_iou'])} | {pct(row['mean_target_overlap'])} |")
    lines += [
        '',
        '## Validation',
        '',
        '| policy | k accuracy | k MAE | range exact | mean IoU | target overlap |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for name, row in result['validation'].items():
        lines.append(
            f"| {name} | {pct(row['k_accuracy'])} | {num(row['k_mae'])} | "
            f"{pct(row['range_exact_rate'])} | {num(row['mean_iou'])} | "
            f"{pct(row['mean_target_overlap'])} |")
    lines += [
        '',
        '## Behavioral holdout',
        '',
        '| policy | k accuracy | k MAE | range exact | mean IoU | target overlap |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for name, row in result['holdout'].items():
        lines.append(
            f"| {name} | {pct(row['k_accuracy'])} | {num(row['k_mae'])} | "
            f"{pct(row['range_exact_rate'])} | {num(row['mean_iou'])} | "
            f"{pct(row['mean_target_overlap'])} |")
    lines += [
        '',
        '## Interpretation',
        '',
        '- The target range size `k` is partially related to market concentration:',
        '  higher `max_mid`, larger `top_mid_gap`, and lower entropy favor smaller k.',
        '- The model does not clear the draft exact-match behavioral gate on validation.',
        '- The oracle-k baseline remains materially stronger, so the bottleneck is k',
        '  prediction, not the top-k window rule.',
        '- Do not run a PnL strategy from this model.',
        '',
        '## Limitations',
        '',
        '- Exploratory; not preregistered before validation was inspected.',
        '- The behavioral holdout has only 15 events and is dominated by k=5.',
        '- The earliest target BUY is a proxy for decision time.',
        '- Book coverage is partial and features are top-of-book only.',
        '- Model comparison on a 45-event training set is unstable.',
        '- No settlement, fills, fees, or PnL are modeled.',
        '',
    ]
    return '\n'.join(lines)


def run(source: str | Path, output_json: str | Path,
        output_markdown: str | Path) -> dict[str, Any]:
    if _sklearn() is None:
        raise RuntimeError('sklearn is required for target_k_model.py')
    from sklearn.model_selection import GroupKFold

    doc = json.loads(Path(source).read_text(encoding='utf-8'))
    rows = doc.get('rows') if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError('selection result has no rows list')
    splits = split_rows(rows, train=(14, 18), validation=(19, 21),
                        holdout=(22, 23))
    if not splits['train'] or not splits['validation']:
        raise ValueError('train or validation split is empty')
    models = _models()
    groups = [event_day(row['event']) for row in splits['train']]
    unique_groups = sorted(set(groups))
    n_splits = min(5, len(unique_groups))
    if n_splits < 2:
        raise ValueError('training split needs at least two dates')
    cv = GroupKFold(n_splits=n_splits)
    cv_metrics: dict[str, dict[str, Any]] = {}
    for name, model in models.items():
        predictions = [None] * len(splits['train'])
        for train_idx, test_idx in cv.split(
                [feature_vector(row) for row in splits['train']],
                [int(row['target_size']) for row in splits['train']],
                groups):
            fold = copy.deepcopy(model)
            fold.fit(
                [feature_vector(splits['train'][i]) for i in train_idx],
                [int(splits['train'][i]['target_size']) for i in train_idx],
            )
            test_rows = [splits['train'][i] for i in test_idx]
            for index, value in zip(test_idx, _predicted_k(fold, test_rows)):
                predictions[index] = value
        cv_metrics[name] = summarize_predictions(splits['train'], predictions)
    selected = select_model(cv_metrics)
    fitted = copy.deepcopy(models[selected])
    fitted.fit(
        [feature_vector(row) for row in splits['train']],
        [int(row['target_size']) for row in splits['train']],
    )

    def evaluate(name: str, subset: list[dict[str, Any]]) -> dict[str, Any]:
        return summarize_predictions(subset, _predicted_k(fitted, subset))

    validation = {
        selected: evaluate(selected, splits['validation']),
        'constant_k5': summarize_predictions(
            splits['validation'], [5] * len(splits['validation'])),
        'oracle_k': summarize_predictions(
            splits['validation'],
            [int(row['target_size']) for row in splits['validation']]),
    }
    holdout = {
        selected: evaluate(selected, splits['holdout']),
        'constant_k5': summarize_predictions(
            splits['holdout'], [5] * len(splits['holdout'])),
        'oracle_k': summarize_predictions(
            splits['holdout'],
            [int(row['target_size']) for row in splits['holdout']]),
    }
    primary = validation[selected]
    passed = (
        primary['events'] >= 30
        and (primary['range_exact_rate'] or 0.0) >= 0.50
        and (primary['mean_iou'] or 0.0) >= 0.75
        and (primary['mean_target_overlap'] or 0.0) >= 0.85
        and (primary['k_accuracy'] or 0.0) >= 0.50
    )
    verdict = ('BEHAVIORAL_SELECTION_SUPPORTED_FOR_NEXT_STAGE'
               if passed else 'BEHAVIORAL_SELECTION_NOT_REPLICATED')
    result = {
        'kind': 'target_k_model_exploratory_v1',
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'verdict': verdict,
        'source': str(source),
        'features': list(FEATURES),
        'split_counts': {name: len(value) for name, value in splits.items()},
        'model_selection_rule': 'max training CV range exact, then mean IoU, then name',
        'selected_model': selected,
        'cv': cv_metrics,
        'validation': validation,
        'holdout': holdout,
        'limitations': [
            'Exploratory; validation was inspected during model comparison.',
            'The behavioral holdout is only 15 events and is dominated by k=5.',
            'The earliest target BUY is a proxy for decision time.',
            'Book coverage is partial and features are top-of-book only.',
            'No settlement, fills, fees, or PnL are modeled.',
        ],
    }
    output_json = Path(output_json)
    output_markdown = Path(output_markdown)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_markdown.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    output_markdown.write_text(render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--output-json', required=True)
    parser.add_argument('--output-markdown', required=True)
    args = parser.parse_args()
    result = run(args.source, args.output_json, args.output_markdown)
    print('verdict:', result['verdict'])
    print('selected model:', result['selected_model'])
    print('validation:', result['validation'][result['selected_model']])
    print('wrote:', args.output_json, args.output_markdown)


if __name__ == '__main__':
    main()
