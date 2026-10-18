#!/usr/bin/env python3
"""Offline regression for queue_survival (C5).

Pins:
  * survival_prob = P(print size > shares ahead), strict '>' (a print of exactly
    `ahead` is absorbed by the makers in front, never reaches us);
  * no local sample -> None, and the caller's fallback chain ends at 0.5;
  * calibrate() is the stated linear interpolation between the strict and raw
    bounds; None survival -> None (never silently returns a fabricated number);
  * day bucketing is UTC.

Run: python3 scripts/test_queue_survival.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_survival as qs


def main():
    assert qs.survival_prob([10, 20, 30], 20) == 1 / 3      # 30 only (> 20)
    assert qs.survival_prob([10, 20, 30], 10) == 2 / 3      # 20, 30
    assert qs.survival_prob([10, 20], 30) == 0.0
    assert qs.survival_prob([40], 39.999) == 1.0
    assert qs.survival_prob([], 5) is None
    assert qs.survival_prob(None, 5) is None
    print("survival_prob: strict >, empty -> None   : OK")

    assert qs.calibrate(600.0, 300.0, 0.25) == 375.0
    assert qs.calibrate(600.0, 300.0, 0.0) == 300.0
    assert qs.calibrate(600.0, 300.0, 1.0) == 600.0
    assert qs.calibrate(600.0, 300.0, None) is None
    print("calibrate: strict + (raw-strict)*surv   : OK")

    # 2026-10-15T23:30Z vs 2026-10-16T00:10Z boundary
    assert qs.day_of(1792107000) == '2026-10-15', qs.day_of(1792107000)
    assert qs.day_of(1792109400) == '2026-10-16', qs.day_of(1792109400)
    print("day_of: UTC bucketing                   : OK")
    print("ALL QUEUE_SURVIVAL TESTS PASSED")


if __name__ == '__main__':
    main()
