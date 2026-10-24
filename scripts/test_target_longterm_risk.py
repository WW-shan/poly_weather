#!/usr/bin/env python3
"""Basis-selection tests for target_longterm_risk (no data files touched)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_longterm_risk as r


def test_event_edges_uses_requested_basis():
    recs = [dict(event='e', shares=100, realized=10, settle=20)]
    assert r.event_edges(recs, 'settlement')[0][2] == 20
    assert r.event_edges(recs, 'realized')[0][2] == 10


def test_rolling_uses_requested_basis():
    daily = [('2026-05-01', 100, 10, 20, 10.0, 20.0)]
    assert r.rolling(daily, 1, 'settlement')[0][3] == 20
    assert r.rolling(daily, 1, 'realized')[0][3] == 10


def test_bootstrap_uses_requested_basis():
    daily = [('2026-05-01', 100, 10, 20, 10.0, 20.0)]
    settle_totals, _ = r.bootstrap(
        daily, 10, 100, 1000, 7, basis='settlement')
    realized_totals, _ = r.bootstrap(
        daily, 10, 100, 1000, 7, basis='realized')
    assert all(abs(x - 60.0) < 1e-9 for x in settle_totals)
    assert all(abs(x - 30.0) < 1e-9 for x in realized_totals)


def test_settlement_basis_rejects_nonfinal_marks():
    recs = [dict(settled=True, shares=10),
            dict(settled=False, shares=5)]
    assert len(r.basis_records(recs, 'settlement')) == 1
    assert len(r.basis_records(recs, 'realized')) == 2
    assert len(r.basis_records(recs, 'settlement',
                               include_unresolved=True)) == 2
