#!/usr/bin/env python3
"""Normalize causal first-leg rows for an exploratory side model.

This module deliberately does not claim to identify the target's side
decision.  Public fills are execution outcomes; a two-sided maker can produce
either observed ``first_side`` depending on which resting quote is hit.  The
helpers here only make the replay inputs explicit and causal for diagnostic
analysis.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _book_mid(book: Any) -> float | None:
    if not isinstance(book, dict) or book.get('empty') is True:
        return None
    bid = _finite(book.get('yes_bid'))
    ask = _finite(book.get('yes_ask'))
    if bid is None or ask is None:
        return None
    if not (0.0 <= bid <= ask <= 1.0):
        return None
    return (bid + ask) / 2.0


def normalize_row(row: dict[str, Any], *, source: str) -> dict[str, Any] | None:
    """Return one canonical row, or ``None`` when causal fields are invalid.

    ``pair`` rows come from the frozen pair-selection file and carry a
    decision-time book under ``first_book``.  ``replay`` rows come from the
    first-leg behavioral replay and carry an already computed ``yes_mid``.
    """
    if not isinstance(row, dict):
        return None
    if source not in {'pair', 'replay'}:
        raise ValueError("source must be 'pair' or 'replay'")

    if source == 'pair':
        side = str(row.get('first_side') or '').strip().lower()
        mid = _book_mid(row.get('first_book'))
        size = _finite(row.get('first_size'))
        ts = _finite(row.get('first_ts'))
        hours = _finite(row.get('hours_to_end'))
    else:
        side = str(row.get('observed_side') or '').strip().lower()
        mid = _finite(row.get('yes_mid'))
        size = _finite(row.get('size'))
        ts = _finite(row.get('first_ts'))
        hours = _finite(row.get('hours_to_end'))

    if side not in {'yes', 'no'} or mid is None or ts is None:
        return None

    event = str(row.get('event') or '')
    cond = str(row.get('cond') or '').lower()
    if not event or not cond:
        return None

    return {
        'event': event,
        'cond': cond,
        'first_ts': ts,
        'side': side,
        'y': 1 if side == 'yes' else 0,
        'size': size if size is not None and size > 0 else None,
        'mid': mid,
        'hours': hours,
    }


def normalize_rows(rows: Iterable[dict[str, Any]], *, source: str) -> list[dict[str, Any]]:
    """Normalize rows and discard incomplete/non-causal observations."""
    out = []
    for row in rows:
        normalized = normalize_row(row, source=source)
        if normalized is not None:
            out.append(normalized)
    return out


def add_prior_inventory(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach strict pre-action inventory features within each event.

    The feature snapshot for a row excludes every action at the same timestamp
    or later.  This conservative rule avoids treating same-timestamp ordering
    in the public activity feed as known before the action.
    """
    ordered = sorted(
        (dict(row) for row in rows),
        key=lambda row: (
            str(row.get('event') or ''),
            float(row.get('first_ts') or 0.0),
            str(row.get('cond') or ''),
        ),
    )
    out: list[dict[str, Any]] = []
    by_event: dict[str, list[dict[str, Any]]] = {}
    for row in ordered:
        event = str(row.get('event') or '')
        prior = by_event.setdefault(event, [])
        ts = _finite(row.get('first_ts'))
        if ts is None:
            continue
        earlier = [item for item in prior if float(item['first_ts']) < ts]
        yes = [item for item in earlier if item.get('side') == 'yes']
        no = [item for item in earlier if item.get('side') == 'no']
        yes_size = sum(float(item.get('size') or 0.0) for item in yes)
        no_size = sum(float(item.get('size') or 0.0) for item in no)
        total = yes_size + no_size
        row['prior_n'] = len(earlier)
        row['prior_yes_n'] = len(yes)
        row['prior_no_n'] = len(no)
        row['prior_yes_s'] = yes_size
        row['prior_no_s'] = no_size
        row['prior_yes_notional'] = sum(
            float(item.get('size') or 0.0) * float(item.get('mid') or 0.0)
            for item in yes)
        row['prior_no_notional'] = sum(
            float(item.get('size') or 0.0) * (1.0 - float(item.get('mid') or 0.0))
            for item in no)
        row['prior_net_yes_s'] = yes_size - no_size
        row['prior_side_ratio'] = yes_size / total if total > 0 else 0.5
        out.append(row)
        prior.append(row)
    return out


FEATURE_NAMES = (
    'mid',
    'mid_squared',
    'distance_from_half',
    'hours',
    'prior_n',
    'prior_yes_n',
    'prior_no_n',
    'prior_yes_s',
    'prior_no_s',
    'prior_net_yes_s',
    'prior_side_ratio',
    'prior_yes_notional',
    'prior_no_notional',
)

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


def feature_vector(row: dict[str, Any]) -> list[float]:
    """Causal side-model features; observed fill price/side are excluded."""
    mid = _finite(row.get('mid'))
    mid = 0.5 if mid is None else mid
    hours = _finite(row.get('hours'))
    hours = 37.0 if hours is None else hours
    return [
        mid,
        mid * mid,
        abs(mid - 0.5),
        hours,
        float(_finite(row.get('prior_n')) or 0.0),
        float(_finite(row.get('prior_yes_n')) or 0.0),
        float(_finite(row.get('prior_no_n')) or 0.0),
        float(_finite(row.get('prior_yes_s')) or 0.0),
        float(_finite(row.get('prior_no_s')) or 0.0),
        float(_finite(row.get('prior_net_yes_s')) or 0.0),
        float(_finite(row.get('prior_side_ratio')) or 0.5),
        float(_finite(row.get('prior_yes_notional')) or 0.0),
        float(_finite(row.get('prior_no_notional')) or 0.0),
    ]


def split_by_date(rows: Iterable[dict[str, Any]], *,
                  train_end: str,
                  test_start: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    train = []
    test = []
    for row in rows:
        day = event_date(str(row.get('event') or ''))
        if day is None:
            continue
        if day <= str(train_end):
            train.append(row)
        elif day >= str(test_start):
            test.append(row)
    return train, test


def _sklearn():
    try:
        import sklearn
        return sklearn
    except Exception:
        return None


def _load_json_rows(path: str | Path, *, key: str) -> list[dict[str, Any]]:
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = doc.get(key) if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError(f'{path}: expected a {key} list')
    return [row for row in rows if isinstance(row, dict)]


def load_side_rows(pair_rows_path: str | Path,
                   replay_rows_path: str | Path
                   ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pair = add_prior_inventory(normalize_rows(
        _load_json_rows(pair_rows_path, key='rows'), source='pair'))
    replay = add_prior_inventory(normalize_rows(
        _load_json_rows(replay_rows_path, key='details'), source='replay'))
    return pair, replay


def _evaluate_model(name: str, model: Any, train_rows: list[dict[str, Any]],
                    test_rows: list[dict[str, Any]], indices: list[int],
                    metrics: Any) -> dict[str, Any]:
    import numpy as np
    x_train = np.asarray([[feature_vector(row)[i] for i in indices]
                          for row in train_rows], dtype=float)
    x_test = np.asarray([[feature_vector(row)[i] for i in indices]
                         for row in test_rows], dtype=float)
    y_train = np.asarray([int(row['y']) for row in train_rows], dtype=int)
    y_test = np.asarray([int(row['y']) for row in test_rows], dtype=int)
    model.fit(x_train, y_train)
    train_pred = model.predict(x_train)
    test_pred = model.predict(x_test)
    out = {
        'model': name,
        'train_accuracy': float(metrics.accuracy_score(y_train, train_pred)),
        'test_accuracy': float(metrics.accuracy_score(y_test, test_pred)),
        'test_confusion': metrics.confusion_matrix(
            y_test, test_pred, labels=[0, 1]).tolist(),
        'features': [FEATURE_NAMES[i] for i in indices],
    }
    if hasattr(model, 'predict_proba'):
        proba = model.predict_proba(x_test)[:, 1]
        out['test_brier'] = float(metrics.brier_score_loss(y_test, proba))
    return out


def evaluate_side_models(train_rows: list[dict[str, Any]],
                         test_rows: list[dict[str, Any]]) -> dict[str, Any]:
    sklearn = _sklearn()
    if sklearn is None:
        raise RuntimeError('sklearn is unavailable')
    from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, brier_score_loss, confusion_matrix
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    import numpy as np

    metrics = type('Metrics', (), {
        'accuracy_score': staticmethod(accuracy_score),
        'brier_score_loss': staticmethod(brier_score_loss),
        'confusion_matrix': staticmethod(confusion_matrix),
    })
    y_test = np.asarray([int(row['y']) for row in test_rows], dtype=int)
    majority = int(np.bincount(y_test).argmax())
    baseline = {
        'model': 'majority_baseline',
        'train_accuracy': None,
        'test_accuracy': float(accuracy_score(
            y_test, np.full_like(y_test, majority))),
        'test_confusion': confusion_matrix(
            y_test, np.full_like(y_test, majority), labels=[0, 1]).tolist(),
        'features': [],
    }
    prior_indices = list(range(4, len(FEATURE_NAMES)))
    mid_indices = [0, 1, 2]
    full_indices = list(range(len(FEATURE_NAMES)))
    models = [
        _evaluate_model(
            'logistic_mid_only',
            make_pipeline(StandardScaler(), LogisticRegression(
                max_iter=2000, class_weight='balanced', random_state=20261104)),
            train_rows, test_rows, mid_indices, metrics),
        _evaluate_model(
            'rf_prior_only',
            RandomForestClassifier(
                n_estimators=300, min_samples_leaf=10,
                class_weight='balanced', random_state=20261104, n_jobs=1),
            train_rows, test_rows, prior_indices, metrics),
        _evaluate_model(
            'logistic_mid_prior',
            make_pipeline(StandardScaler(), LogisticRegression(
                max_iter=2000, class_weight='balanced', random_state=20261104)),
            train_rows, test_rows, full_indices, metrics),
        _evaluate_model(
            'rf_mid_prior',
            RandomForestClassifier(
                n_estimators=300, min_samples_leaf=10,
                class_weight='balanced', random_state=20261104, n_jobs=1),
            train_rows, test_rows, full_indices, metrics),
        _evaluate_model(
            'gb_mid_prior',
            GradientBoostingClassifier(
                n_estimators=200, max_depth=2, learning_rate=.05,
                random_state=20261104),
            train_rows, test_rows, full_indices, metrics),
    ]
    best = max(models, key=lambda row: float(row['test_accuracy']))
    return {
        'baseline': baseline,
        'models': models,
        'best_model': best['model'],
        'best_test_accuracy': best['test_accuracy'],
        'side_gate_threshold': 0.90,
        'side_gate_passed': bool(best['test_accuracy'] >= 0.90),
        'verdict': 'DATA_BLOCKED_SIDE_IS_FILL_OUTCOME',
    }


def _render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    lines = [
        '# Target First-Leg Side Model (Exploratory)',
        '',
        '> Diagnostic only. The observed first side is a fill outcome, not a',
        '> causal directional decision. This result is DATA_BLOCKED for Stage B.',
        '',
        f"- status: `{result['status']}`",
        f"- verdict: `{result['verdict']}`",
        f"- train rows: **{result['rows']['train']}**",
        f"- test rows: **{result['rows']['test']}**",
        f"- train dates: {result['sample']['train_dates']}",
        f"- test dates: {result['sample']['test_dates']}",
        '',
        '## Test accuracy',
        '',
        '| model | test accuracy | test Brier |',
        '|---|---:|---:|',
    ]
    rows = [result['baseline']] + result['models']
    for row in rows:
        brier = row.get('test_brier')
        brier_text = '—' if brier is None else f'{float(brier):.4f}'
        lines.append(
            f"| {row['model']} | {pct(row['test_accuracy'])} | "
            f"{brier_text} |")
    lines += [
        '',
        f"- best model: `{result['best_model']}` at **{pct(result['best_test_accuracy'])}**",
        f"- frozen side gate: **{pct(result['side_gate_threshold'])}**",
        f"- side gate passed: **{result['side_gate_passed']}**",
        '',
        '## Features',
        '',
        '```text',
        *result['features'],
        '```',
        '',
        'The feature list deliberately excludes the observed fill price, observed',
        'side, size, and any post-fill state. Even a high test accuracy would not',
        'identify a side decision without order submissions, cancels, replaces,',
        'and queue position.',
        '',
        '## Limitations',
        '',
    ]
    for limitation in result['limitations']:
        lines.append(f'- {limitation}')
    lines.append('')
    return '\n'.join(lines)


def run(pair_rows_path: str | Path,
        replay_rows_path: str | Path,
        output_json: str | Path,
        output_markdown: str | Path,
        *,
        train_end: str = '2026-10-22',
        test_start: str = '2026-10-24') -> dict[str, Any]:
    pair_rows, replay_rows = load_side_rows(pair_rows_path, replay_rows_path)
    train_rows, _ = split_by_date(
        pair_rows, train_end=train_end, test_start=test_start)
    _, test_rows = split_by_date(
        replay_rows, train_end=train_end, test_start=test_start)
    if not train_rows or not test_rows:
        raise ValueError('side model train/test rows are empty')
    evaluation = evaluate_side_models(train_rows, test_rows)
    result = {
        'kind': 'target_side_model_exploratory_v1',
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'verdict': evaluation['verdict'],
        'production': 'NO-GO',
        'rows': {'train': len(train_rows), 'test': len(test_rows)},
        'sample': {
            'pair_rows_path': str(pair_rows_path),
            'replay_rows_path': str(replay_rows_path),
            'train_dates': f'2026-10-14..{train_end}',
            'test_dates': f'{test_start}..2026-10-26',
        },
        'features': list(FEATURE_NAMES),
        'baseline': evaluation['baseline'],
        'models': evaluation['models'],
        'best_model': evaluation['best_model'],
        'best_test_accuracy': evaluation['best_test_accuracy'],
        'side_gate_threshold': evaluation['side_gate_threshold'],
        'side_gate_passed': evaluation['side_gate_passed'],
        'limitations': [
            'The target label is the observed first fill side, not an order-submission decision.',
            'Public fills do not contain submissions, cancels, replaces, or queue position.',
            'A two-sided maker can produce either first side depending on which quote fills.',
            'The 10/24–26 sample is not a pristine economic holdout and overlaps prior research.',
            'No PnL, settlement outcome, fee, or live order is read.',
        ],
    }
    out_json = Path(output_json)
    out_md = Path(output_markdown)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n',
                        encoding='utf-8')
    out_md.write_text(_render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pair-rows', required=True)
    parser.add_argument('--replay-rows', required=True)
    parser.add_argument('--output-json', required=True)
    parser.add_argument('--output-markdown', required=True)
    parser.add_argument('--train-end', default='2026-10-22')
    parser.add_argument('--test-start', default='2026-10-24')
    args = parser.parse_args()
    result = run(
        args.pair_rows, args.replay_rows, args.output_json,
        args.output_markdown, train_end=args.train_end,
        test_start=args.test_start)
    print(json.dumps({
        'status': result['status'], 'verdict': result['verdict'],
        'rows': result['rows'], 'best_model': result['best_model'],
        'best_test_accuracy': result['best_test_accuracy'],
        'side_gate_passed': result['side_gate_passed'],
    }, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
