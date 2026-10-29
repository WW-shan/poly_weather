#!/usr/bin/env python3
"""Regressions for unmapped-print retry in the paper fill loop."""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow


def _state(amap):
    return dict(
        cash=0.0,
        fills_count=0,
        positions={},
        recent_keys=[],
        processed_prints=[],
        pending_prints=[],
        _amap=amap,
        intervals=[dict(cond='c1', leg='no', price=0.90, size=10.0,
                        remaining=10.0, t0=100, t1=None)],
    )


def test_unmapped_print_is_retried_after_asset_index_update(monkeypatch):
    old = dict(shadow.CFG)
    monkeypatch.setattr(shadow, 'CFG', dict(old, queue=False,
                                            max_exposure=1e9))
    st = _state({})
    p = dict(ts=150, side='BUY', asset='yes1', price=0.10, size=6.0)

    assert shadow.process_prints([p], st, io.StringIO(), now=150) == []
    assert len(st['pending_prints']) == 1
    assert st['processed_prints'] == []

    st['_amap']['yes1'] = ('c1', 'yes')
    fills = shadow.process_prints([], st, io.StringIO(), now=160)
    assert len(fills) == 1, fills
    assert fills[0]['size'] == 6.0
    assert st['pending_prints'] == []
    assert len(st['processed_prints']) == 1


def test_print_without_active_interval_is_retried(monkeypatch):
    old = dict(shadow.CFG)
    monkeypatch.setattr(shadow, 'CFG', dict(old, queue=False,
                                            max_exposure=1e9))
    st = _state({'yes1': ('c1', 'yes')})
    st['intervals'] = [dict(cond='c1', leg='no', price=0.90, size=10.0,
                            remaining=10.0, t0=200, t1=300)]
    p = dict(ts=150, side='BUY', asset='yes1', price=0.10, size=6.0)

    assert shadow.process_prints([p], st, io.StringIO(), now=150) == []
    assert st['processed_prints'] == []
    assert len(st['pending_prints']) == 1

    st['intervals'] = [dict(cond='c1', leg='no', price=0.90, size=10.0,
                            remaining=10.0, t0=100, t1=200)]
    fills = shadow.process_prints([], st, io.StringIO(), now=160)
    assert len(fills) == 1, fills
    assert fills[0]['size'] == 6.0
    assert st['pending_prints'] == []


def test_pending_print_expires_without_fill(monkeypatch):
    old = dict(shadow.CFG)
    monkeypatch.setattr(shadow, 'CFG', dict(old, queue=False,
                                            max_exposure=1e9))
    st = _state({})
    p = dict(ts=150, side='BUY', asset='yes1', price=0.10, size=6.0)
    assert shadow.process_prints([p], st, io.StringIO(), now=150) == []
    assert shadow.process_prints([], st, io.StringIO(), now=150 + 7201) == []
    assert st['pending_prints'] == []


def test_invalid_pending_print_fails_closed(monkeypatch):
    old = dict(shadow.CFG)
    monkeypatch.setattr(shadow, 'CFG', dict(old, queue=False,
                                            max_exposure=1e9))
    st = _state({})
    st['pending_prints'] = [{'ts': 150}]
    with pytest.raises(ValueError, match='pending print missing fields'):
        shadow.process_prints([], st, io.StringIO(), now=160)
