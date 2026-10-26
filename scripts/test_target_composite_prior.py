#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_composite_prior as tcp


def test_stratified_bootstrap_uses_fixed_local_sleeve_weights():
    events = {
        'low': [(10.0, 1.0)],
        'q': [(20.0, 0.2)],
    }
    result = tcp.stratified_event_bootstrap(
        events, {'low': 25.0, 'q': 75.0}, sims=100, seed=10,
        benchmark_c=3.0)
    assert result['median_c'] == 3.25
    assert result['p05_c'] == 3.25
    assert result['p95_c'] == 3.25
    assert result['prob_gt_benchmark'] == 1.0


def test_stratified_bootstrap_is_reproducible_and_rejects_empty_sleeve():
    events = {
        'low': [(10.0, 1.0), (10.0, 0.0)],
        'q': [(20.0, 0.2)],
    }
    first = tcp.stratified_event_bootstrap(
        events, {'low': 50.0, 'q': 50.0}, sims=1000, seed=42,
        benchmark_c=5.0)
    second = tcp.stratified_event_bootstrap(
        events, {'low': 50.0, 'q': 50.0}, sims=1000, seed=42,
        benchmark_c=5.0)
    assert first == second
    try:
        tcp.stratified_event_bootstrap(
            {'low': [], 'q': [(20.0, 0.2)]},
            {'low': 50.0, 'q': 50.0}, sims=10, seed=1,
            benchmark_c=5.0)
    except ValueError as exc:
        assert 'low' in str(exc)
    else:
        raise AssertionError('expected empty positive-weight sleeve to fail')


def test_day_block_bootstrap_uses_fixed_shares_per_day():
    result = tcp.day_block_bootstrap(
        [2.0, 2.0], shares_per_day=100.0, days=30,
        sims=100, seed=3, benchmark_c=1.5)
    assert result['median_c'] == 2.0
    assert result['p05_c'] == 2.0
    assert result['prob_gt_benchmark'] == 1.0
