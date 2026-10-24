#!/usr/bin/env python3
"""Tests for the heartbeat-based forward gap report."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_gap_report as fgr


def test_summarize_counts_90s_gap():
    times = [0, 60, 120, 300, 360]
    out = fgr.summarize(times, threshold=90)
    assert out['points'] == 5
    assert out['span_s'] == 360
    assert out['max_step_s'] == 180
    assert out['gaps_ge_threshold'] == 1
    assert out['gap_s'] == 180
    assert out['gap_pct'] == 50.0


def test_since_filters_old_observations():
    times = [0, 60, 120, 300, 360]
    out = fgr.summarize(times, since=250, threshold=90)
    assert out['points'] == 2
    assert out['span_s'] == 60
    assert out['gaps_ge_threshold'] == 0


def test_missing_or_short_series_is_nonfatal():
    assert fgr.summarize([], threshold=90)['points'] == 0
    assert fgr.summarize([100], threshold=90)['gaps_ge_threshold'] == 0


def test_forward3_list_start_uses_since_for_each_arm():
    got = fgr.normalize_arms(dict(arms=['a', 'b'], since_utc='2026-10-23T12:30:00Z'))
    assert got['a']['first_nonzero_quotes_utc'] == '2026-10-23T12:30:00Z'
    assert got['b']['first_nonzero_quotes_utc'] == '2026-10-23T12:30:00Z'


if __name__ == '__main__':
    raise SystemExit('run with pytest')
