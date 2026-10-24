#!/usr/bin/env python3
"""Regression tests for shadow quote-gap accounting."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quote_continuity as qc


def test_normal_and_gap():
    rows = qc.parse_cycles([
        '[10:00:00] cycle 1: ok',
        '[10:00:30] cycle 2: ok',
        '[10:03:30] cycle 3: ok',
    ])
    assert len(rows) == 3, rows
    gs = qc.gaps(rows)
    assert len(gs) == 1 and gs[0]['seconds'] == 180.0, gs
    print('quote gap detection                  : OK')


def test_midnight_unwrapped():
    rows = qc.parse_cycles([
        '[23:59:30] cycle 1: ok',
        '[00:00:00] cycle 2: ok',
        '[00:00:30] cycle 3: ok',
    ])
    assert rows[-1][0] - rows[0][0] == 60, rows
    assert qc.gaps(rows) == [], rows
    print('midnight quote log unwrapped         : OK')


if __name__ == '__main__':
    test_normal_and_gap()
    test_midnight_unwrapped()
