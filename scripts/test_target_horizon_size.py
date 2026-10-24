#!/usr/bin/env python3
"""Tests for target clean-NO horizon/size summaries."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_horizon_size as ths


def row(size, price, win, lead, window='w1'):
    return dict(size=size, price=price, win=win, lead=lead, window=window)


def test_stats_reports_settled_edge_and_prices():
    rows = [row(5.0, 0.80, 1.0, 30), row(10.0, 0.90, 0.0, 30)]
    out = ths.stats(rows, 2)
    assert out['fills'] == 2
    assert out['shares'] == 15.0
    assert abs(out['avg_price'] - (5 * 0.8 + 10 * 0.9) / 15) < 1e-12
    assert abs(out['win_rate'] - 5 / 15) < 1e-12
    assert abs(out['edge_c'] - ((5 - 13) / 15 * 100)) < 1e-12
    assert out['p50'] == 10.0 and out['p90'] == 10.0


def test_summarize_separates_horizon_band_and_size():
    rows = [
        row(5.0, 0.82, 1.0, 30),
        row(10.0, 0.92, 1.0, 30),
        row(20.0, 0.82, 0.0, 18),
        row(5.0, 0.82, 1.0, 50),
    ]
    out = ths.summarize(rows, ['w1', 'w2'])
    h = out['horizons']['24-48h']
    assert h['bands']['0.80-0.95']['fills'] == 2
    assert h['bands']['0.80-0.90']['fills'] == 1
    assert h['bands']['0.90-0.95']['fills'] == 1
    assert set(h['size_buckets']) == {'5-10', '10-20'}
    assert h['size_percentiles']['max_size'] == 10.0
    assert out['horizons']['12-24h']['bands']['0.80-0.90']['fills'] == 1
    assert out['horizons']['48h+']['bands']['0.80-0.95']['fills'] == 1


def test_size_percentile_handles_empty_and_bounds():
    assert ths.size_percentile([], 0.5) is None
    assert ths.size_percentile([1, 2, 3, 4], 0.5) == 3
    assert ths.size_percentile([1, 2, 3, 4], 0.99) == 4


if __name__ == '__main__':
    raise SystemExit('run with pytest')
