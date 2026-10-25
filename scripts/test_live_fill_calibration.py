#!/usr/bin/env python3
"""Tests for live fill-rate calibration helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_fill_calibration as lfc


def test_per_100():
    assert lfc.per_100(2, 1000) == 0.2
    assert lfc.per_100(0, 100) == 0.0
    assert lfc.per_100(1, 0) == 0.0


def test_implied_multiplier():
    assert abs(lfc.implied_multiplier(10, 1000, 5, 1000) - 2.0) < 1e-12
    assert lfc.implied_multiplier(10, 1000, 0, 1000) is None


def test_parse_live_spec():
    got = lfc.parse_live_spec('q200|data/shadow|2026-10-24T02:09:43Z')
    assert got['name'] == 'q200'
    assert got['state_dir'] == 'data/shadow'
    assert got['start'] == '2026-10-24T02:09:43Z'


if __name__ == '__main__':
    raise SystemExit('run with pytest')
