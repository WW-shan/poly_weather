#!/usr/bin/env python3
"""Regression tests for exact target/replay window alignment."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare_target_windows as ctw


def test_exact_alignment_sums():
    ours = {f'2026-10-{d:02d}': {'realized': 10.0, 'shares': 100.0}
            for d in (14, 15)}
    target = {f'2026-10-{d:02d}': {'realized': 20.0, 'shares': 200.0}
              for d in (14, 15)}
    out = ctw.compare(ours, target, ['2026-10-14', '2026-10-15'])
    assert out['totals']['ours_realized'] == 20.0, out
    assert out['totals']['target_realized'] == 40.0, out
    assert out['totals']['ours_absolute_ratio'] == 0.5, out
    print('exact window alignment sums           : OK')


def test_target_file_date_maps_to_prior_start():
    assert ctw.target_start_date('data/activity_windows/2026-10-15_24h.jsonl') == '2026-10-14'
    assert ctw.target_start_date('data/activity_windows/2026-10-21_24h.jsonl') == '2026-10-20'
    print('target filename date maps to start    : OK')


def test_mismatched_dates_are_refused():
    ours = {'2026-10-14': {'realized': 1.0, 'shares': 10.0}}
    target = {'2026-10-15': {'realized': 1.0, 'shares': 10.0}}
    try:
        ctw.compare(ours, target, ['2026-10-14', '2026-10-15'])
    except ValueError as e:
        assert 'date-set mismatch' in str(e), e
    else:
        raise AssertionError('mismatched dates were silently aligned')
    print('mismatched dates are refused          : OK')


def test_paired_stats_keep_daily_pairing():
    p = ctw.paired_stats([100, -20, -20, -20, -20, -20, -20], sims=5000)
    assert p['n'] == 7, p
    assert p['ours_larger_days'] == 1, p
    assert p['mean'] == -2.86, p
    assert p['prob_positive'] < 0.4, p
    print('paired daily bootstrap keeps pairing  : OK')


if __name__ == '__main__':
    test_exact_alignment_sums()
    test_target_file_date_maps_to_prior_start()
    test_mismatched_dates_are_refused()
    test_paired_stats_keep_daily_pairing()
