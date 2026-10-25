#!/usr/bin/env python3
import importlib.util
import os


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location(
    'target_sleeve_prior',
    os.path.join(ROOT, 'scripts', 'target_sleeve_prior.py'))
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_event_rows_clusters_buckets_by_event():
    rows = [
        {'event': 'city-date', 'size': 10.0, 'win': 1.0, 'price': 0.8},
        {'event': 'city-date', 'size': 5.0, 'win': 0.0, 'price': 0.9},
        {'event': 'other', 'size': 2.0, 'win': 1.0, 'price': 0.8},
    ]
    events = module.event_rows(rows)
    assert events['city-date'][0] == 15.0
    assert abs(events['city-date'][1] + 2.5) < 1e-9
    assert events['city-date'][2] == 2
    assert abs(events['other'][1] - 0.4) < 1e-9


def test_bootstrap_is_deterministic_and_bounded():
    events = {'a': (10.0, 1.0, 1), 'b': (10.0, -2.0, 1)}
    first = module.bootstrap_events(events, 500, 7)
    second = module.bootstrap_events(events, 500, 7)
    assert first == second
    assert first[0] <= first[1]
    assert -20.0 <= first[0] and first[1] <= 10.0
