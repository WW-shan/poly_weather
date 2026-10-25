#!/usr/bin/env python3
"""Tests for exact-sleeve base5 risk helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import base5_sleeve_risk as bsr


def test_sleeve_daily_groups_by_end_date_and_uses_edge():
    rows = [
        dict(price=0.80, size=10.0, win=1.0, end_date='2026-07-01'),
        dict(price=0.90, size=10.0, win=0.0, end_date='2026-07-01'),
    ]
    out = bsr.sleeve_daily(rows)
    assert out['2026-07-01'][0] == 20.0
    assert abs(out['2026-07-01'][1] + 7.0) < 1e-12
    assert abs(out['2026-07-01'][2] + 35.0) < 1e-12


def test_select_sleeve_respects_band_and_horizon():
    rows = [dict(price=0.82, lead=30.0), dict(price=0.84, lead=12.0),
            dict(price=0.86, lead=30.0)]
    got = bsr.select_sleeve(rows, 0.80, 0.85, 24.0, 48.0)
    assert got == [rows[0]]


if __name__ == '__main__':
    raise SystemExit('run with pytest')
