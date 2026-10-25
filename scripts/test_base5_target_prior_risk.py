#!/usr/bin/env python3
"""Tests for the target-prior base5 portfolio risk helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import base5_target_prior_risk as bpr


def test_portfolio_daily_preserves_same_date_bands():
    band_daily = {
        'a': {'d1': (None, None, None, None, None, 10.0)},
        'b': {'d1': (None, None, None, None, None, -5.0)},
    }
    shares = {'a': 100.0, 'b': 200.0}
    out = bpr.portfolio_daily(band_daily, shares, ['d1'])
    assert len(out) == 1
    assert abs(out[0]['pnl'] - (100 * 0.10 + 200 * -0.05)) < 1e-12
    assert out[0]['edge_c']['a'] == 10.0


def test_missing_band_day_is_zero_edge():
    band_daily = {'a': {'d1': (None, None, None, None, None, 10.0)}, 'b': {}}
    out = bpr.portfolio_daily(band_daily, {'a': 10.0, 'b': 20.0}, ['d1'])
    assert out[0]['edge_c']['b'] == 0.0
    assert abs(out[0]['pnl'] - 1.0) < 1e-12


def test_rolling_30d_uses_total_share_denominator():
    daily = [dict(date=f'd{i}', pnl=1.0, edge_c={}) for i in range(30)]
    rolls = bpr.rolling_30d(daily, 10.0, 30)
    assert len(rolls) == 1
    assert abs(rolls[0]['edge_c'] - 100.0 * 30.0 / 300.0) < 1e-12


if __name__ == '__main__':
    raise SystemExit('run with pytest')
