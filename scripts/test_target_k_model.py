import json
from pathlib import Path

import pytest

import target_k_model as tkm


def _row(event, k, mids):
    return {'event': event, 'target_size': k, 'mids': mids,
            'target': list(mids)}


def test_split_by_day_uses_event_slug_day():
    rows = [
        _row('highest-temperature-in-a-on-october-14-2026', 4, {'a': .2, 'b': .3}),
        _row('highest-temperature-in-b-on-october-18-2026', 5, {'a': .2, 'b': .3}),
        _row('highest-temperature-in-c-on-october-19-2026', 6, {'a': .2, 'b': .3}),
    ]
    splits = tkm.split_rows(rows, train=(14, 18), validation=(19, 21), holdout=(22, 23))
    assert len(splits['train']) == 2
    assert len(splits['validation']) == 1
    assert splits['holdout'] == []


def test_feature_vector_uses_fixed_order_and_defaults():
    row = {
        'max_mid': .4, 'top_mid_gap': .1, 'entropy': .6,
        'mass_top3': .8, 'mass_top4': .9, 'mass_top5': .95,
        'n_mid_ge_0_10': 3, 'n_mid_ge_0_20': 2,
        'available_count': 8, 'coverage': .8,
    }
    vec = tkm.feature_vector(row)
    assert vec == [.4, .1, .6, .8, .9, .95, 3.0, 2.0, 8.0, .8]


def test_range_metrics_for_predicted_k():
    row = {
        'target': ['b', 'c', 'd'],
        'mids': {'a': .01, 'b': .10, 'c': .30, 'd': .10, 'e': .01},
    }
    out = tkm.range_metrics(row, 3)
    assert out['exact'] is True
    assert out['iou'] == 1.0
    assert out['target_overlap'] == 1.0


def test_select_model_uses_cv_exact_then_iou():
    cv = {
        'a': {'exact': .30, 'iou': .90},
        'b': {'exact': .40, 'iou': .80},
        'c': {'exact': .40, 'iou': .85},
    }
    assert tkm.select_model(cv) == 'c'


@pytest.mark.skipif(tkm._sklearn() is None, reason='sklearn unavailable')
def test_run_writes_exploratory_result(tmp_path):
    rows = []
    for day in range(14, 22):
        for k in (4, 5, 6):
            rows.append({
                'event': f'highest-temperature-in-city-{day}-{k}-on-october-{day}-2026',
                'target_size': k,
                'mids': {'a': .01, 'b': .05, 'c': .10, 'd': .20,
                         'e': .30, 'f': .20, 'g': .14},
                'target': ['b', 'c', 'd', 'e'][:k - 1] + ['f'],
                'max_mid': .30, 'top_mid_gap': .10, 'entropy': .70,
                'mass_top3': .80, 'mass_top4': .90, 'mass_top5': .95,
                'n_mid_ge_0_10': 4, 'n_mid_ge_0_20': 2,
                'available_count': 7, 'coverage': .64,
            })
    source = tmp_path / 'selection.json'
    source.write_text(json.dumps({'rows': rows}), encoding='utf-8')
    out = tmp_path / 'result.json'
    md = tmp_path / 'README.md'
    result = tkm.run(source, out, md)
    assert result['kind'] == 'target_k_model_exploratory_v1'
    assert out.exists() and md.exists()


def test_predicted_k_returns_empty_without_calling_model_on_empty_rows():
    class ExplodingModel:
        def predict(self, rows):
            raise AssertionError('predict must not be called for empty rows')

    assert tkm._predicted_k(ExplodingModel(), []) == []


def test_predicted_k_rounds_regression_like_model_without_importing_ridge():
    class Ridge:
        def predict(self, rows):
            return [4.4, 5.6]

    assert tkm._predicted_k(Ridge(), [{}, {}]) == [4, 6]
