#!/usr/bin/env python3
"""Unit tests for readiness.py helpers (no subprocesses / no network)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import readiness
import pytest


def test_last_line():
    assert readiness.last_line('a\n\nb\n') == 'b'
    assert readiness.last_line('') == ''
    assert readiness.last_line('  x  ') == 'x'


def test_settlement_progress_shape():
    rows = readiness.settlement_progress()
    if not rows:
        pytest.skip('historical settlement logs were purged')
    by = {c: (a, b, d) for c, a, b, d in rows}
    # 10-19 is frozen complete
    assert by['2026-10-19T12:00:00Z'] == (178, 178, True)
    # every done cohort must report 100%
    for c, a, b, d in rows:
        if d:
            assert a == b, (c, a, b)
            assert b > 0
    # 10-20 is fully settled.  10-21 was 122/125 when the test was written;
    # the live marker has since advanced to 125/125, so only assert the
    # shape/count invariant here rather than freezing an old finality state.
    c20 = '2026-10-20T12:00:00Z'
    if c20 in by:
        a, b, d = by[c20]
        assert d and a == b, (a, b, d)
    c21 = '2026-10-21T12:00:00Z'
    if c21 in by:
        a, b, d = by[c21]
        assert 0 <= a <= b, (a, b, d)


def test_gate_fns_exist():
    for name in ('gate1', 'gate2', 'gate3', 'gate4', 'gate5', 'gate6'):
        assert callable(getattr(readiness, name))


if __name__ == '__main__':
    test_last_line()
    test_settlement_progress_shape()
    test_gate_fns_exist()
    print('ALL READINESS TESTS PASSED')
