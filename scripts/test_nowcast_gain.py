#!/usr/bin/env python3
"""Offline regression for nowcast_gain (C4).

Pins the scoring rules:
  * Brier skips units missing the variant; n reported per variant;
  * paired_t differences the Brier TERMS per unit (paired design, not two
    independent samples) and returns t=None for zero variance;
  * build_units drops snapshots taken after the market resolved (+1h grace) and
    conditions with no outcome.

Run: python3 scripts/test_nowcast_gain.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nowcast_gain as ng


def main():
    units = [
        dict(cond='a', lead=0, y=1, p=0.9, p_grid=0.8, p_none=0.6),
        dict(cond='b', lead=1, y=0, p=0.2, p_grid=0.1, p_none=None),
    ]
    b, n = ng.brier(units, 'p')
    assert n == 2 and abs(b - (0.01 + 0.04) / 2) < 1e-12, (b, n)
    b, n = ng.brier(units, 'p_none')
    assert n == 1 and abs(b - 0.16) < 1e-12, (b, n)
    b, n = ng.brier(units, 'missing')
    assert b is None and n == 0
    print("brier: skips None, correct n           : OK")

    # unit a: (0.9-1)^2 - (0.8-1)^2 = 0.01-0.04 = -0.03
    # unit b: (0.2-0)^2 - (0.1-0)^2 = 0.04-0.01 = +0.03  -> mean 0
    d, t, n = ng.paired_t(units, 'p', 'p_grid')
    assert n == 2 and abs(d) < 1e-9, (d, t, n)                  # diffs cancel
    assert t is None or abs(t) < 1e-6, t                        # float-dust guard
    d, t, n = ng.paired_t(units, 'p', 'p_none')
    assert n == 1 and t is None                                # not enough pairs
    print("paired_t: per-unit Brier diff, t guard : OK")

    outcomes = {'a': (1, 1000.0), 'b': (0, 2000.0)}
    ledger = [
        dict(ts=500, cond='a', lead=0, p=0.9, p_grid=0.8, p_none=0.6),   # keep
        dict(ts=4000, cond='a', lead=0, p=0.9, p_grid=0.8),              # post-resolve, dropped
        dict(ts=500, cond='a', lead=0, p=0.9),                           # legacy, no CF: dropped
        dict(ts=5000, cond='b', lead=1, p=0.2, p_grid=0.1),              # annotated but post-resolve
        dict(ts=600, cond='zz', lead=1, p=0.5, p_grid=0.4),              # no outcome
    ]
    built = ng.build_units(ledger, outcomes)
    assert len(built) == 1 and built[0]['cond'] == 'a' and built[0]['y'] == 1, built
    assert ng.parse_epoch('2026-10-17T03:59:00Z') == 1792209540.0
    assert ng.parse_epoch(None) is None and ng.parse_epoch('garbage') is None
    print("build_units: CF filter + outcome join + end guard : OK")

    # An empty comparable set must be reported as empty, not as a measured zero.
    summary = ng.report([], collect=True)
    assert summary['units'] == 0 and summary['metar_moved'] == 0, summary
    assert summary.get('note') == 'no comparable units yet', summary
    print("report: empty comparison set is explicit        : OK")
    print("ALL NOWCAST_GAIN TESTS PASSED")


if __name__ == '__main__':
    main()
