#!/usr/bin/env python3
"""Tests for realized event risk bootstrap helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import base5_event_risk as ber


def test_path_stats_tracks_peak_to_trough_drawdown():
    out = ber.path_stats([10.0, -20.0, 5.0], 100.0, 0.25)
    assert out['profit'] == -5.0
    assert out['max_drawdown'] == -20.0
    assert abs(out['drawdown_frac_of_capital'] - 0.2) < 1e-12
    assert out['drawdown_breaches_cap'] is False


def test_event_bootstrap_is_deterministic_for_seed():
    kwargs = dict(event_pnls=[10.0, -5.0], day_counts=[1],
                  days=3, sims=5, capital=100.0, seed=7)
    a = ber.event_bootstrap(**kwargs)
    b = ber.event_bootstrap(**kwargs)
    assert a == b
    assert all(x['profit'] >= -15.0 for x in a)


def test_quantile_bounds():
    assert ber.quantile([1, 2, 3], 0.0) == 1
    assert ber.quantile([1, 2, 3], 1.0) == 3


def test_utc_now_is_iso_z():
    value = ber.utc_now()
    assert value.endswith('Z')
    assert len(value) == 20


if __name__ == '__main__':
    raise SystemExit('run with pytest')
