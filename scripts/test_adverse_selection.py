#!/usr/bin/env python3
"""Offline regression for adverse_selection (mid-drift mechanism test).

Run: python3 scripts/test_adverse_selection.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adverse_selection as ad


def main():
    idx = {('c1', 'yes'): [(0, 0.30), (900, 0.28), (4000, 0.26), (9000, 0.25)]}
    # fill at t=100, price 0.30 -> +10min uses the 900s snapshot (0.28)
    f = dict(cond='c1', leg='yes', price=0.30, size=10, print_ts=100,
             slug='highest-temperature-in-nyc-on-october-17-2026-28c')
    rows = ad.fill_drifts([f], idx, city_map={'c1': ('nyc', '28C')})
    assert len(rows) == 1, rows
    r = rows[0]
    assert r['city'] == 'nyc'
    assert abs(r['drift_600'] - (-0.02)) < 1e-9, r
    assert abs(r['drift_3600'] - (-0.04)) < 1e-9, r
    # stale base (>600s old) -> dropped
    f2 = dict(f, print_ts=2000)
    assert ad.fill_drifts([f2], idx) == []
    # target beyond slack -> that horizon is None, fill still kept via base
    idx2 = {('c1', 'yes'): [(0, 0.31), (900, 0.30)]}
    f3 = dict(f, print_ts=100)
    rows3 = ad.fill_drifts([f3], idx2)
    assert len(rows3) == 1 and rows3[0]['drift_600'] == 0.30 - 0.30
    assert rows3[0]['drift_3600'] is None
    print("mid lookup + drift math                   : OK")

    arows = [dict(city='a', drift_3600=-0.02), dict(city='a', drift_3600=+0.01),
             dict(city='b', drift_3600=None)]
    agg = ad.by_city(arows, 3600)
    assert agg['a']['n'] == 2 and abs(agg['a']['mean_drift'] + 0.005) < 1e-9
    assert abs(agg['a']['pickoff_frac'] - 0.5) < 1e-9
    assert 'b' not in agg                     # all-None city drops out
    print("by_city aggregation                       : OK")
    print("ALL ADVERSE_SELECTION TESTS PASSED")


if __name__ == '__main__':
    main()
