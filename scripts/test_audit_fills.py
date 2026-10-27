#!/usr/bin/env python3
"""Regressions for the paper fill audit's provenance and size checks."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_fills as af


def test_print_loader_rejects_nonfinite_and_duplicate_keys(tmp_path):
    path = tmp_path / 'gt.jsonl'
    path.write_text('{"ts":1,"asset":"a","price":0.5,"size":NaN,"side":"SELL"}\n')
    with pytest.raises(ValueError):
        af.load_prints((str(path),))
    path.write_text('{"ts":1,"asset":"a","price":0.5,"size":1,"size":2,"side":"SELL"}\n')
    with pytest.raises(ValueError):
        af.load_prints((str(path),))


def test_size_violation_is_scoped_to_the_fill_wallet():
    prints = [
        dict(ts=10, cond='c', asset='yes', price=0.4, size=5.0,
             side='SELL', wallet='w1'),
        dict(ts=10, cond='c', asset='yes', price=0.4, size=100.0,
             side='SELL', wallet='w2'),
    ]
    fills = [dict(print_ts=10, cond='c', leg='yes', price=0.4, size=10.0,
                  cause='sell', wallet='w1')]
    out = af.size_violations(fills, prints, amap={'yes': ('c', 'yes')})
    assert len(out) == 1, out
    assert out[0][1] == pytest.approx(10.0)
    assert out[0][2] == pytest.approx(5.0)
