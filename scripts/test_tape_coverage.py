#!/usr/bin/env python3
"""Offline regression for tape_coverage.compute()."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tape_coverage as tc


def main():
    rows = [
        dict(cond='a', ts=0), dict(cond='a', ts=600), dict(cond='a', ts=3600),
        dict(cond='b', ts=0), dict(cond='b', ts=1200),
        dict(cond='other', ts=0),
    ]
    out = tc.compute(rows, {'a', 'b'}, max_gap=1800)
    assert out['conditions'] == 2 and out['conditions_with_books'] == 2, out
    assert out['span_hours'] == 1.33, out
    assert out['silence_minutes'] == 50.0, out
    assert out['silence_pct'] == 62.5, out
    assert out['max_gap_minutes'] == 50.0, out
    print("tape coverage gaps + denominator          : OK")
    print("ALL TAPE_COVERAGE TESTS PASSED")


if __name__ == '__main__':
    main()
