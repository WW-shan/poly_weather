#!/usr/bin/env python3
"""Offline regression for corrected-ledger cohort bounds."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cohort_bounds as cb


def main():
    ends = {'c1': 'A', 'c2': 'A', 'c3': 'B'}
    positions = {
        'data/shadow': {
            'c1': dict(yes=10.0, no=0.0, yes_cost=5.0, no_cost=0.0),
            'c2': dict(yes=5.0, no=5.0, yes_cost=8.0, no_cost=0.0),
        },
        'data/shadow_vg': {
            'c1': dict(yes=0.0, no=5.0, yes_cost=0.0, no_cost=1.0),
            'c2': dict(yes=5.0, no=5.0, yes_cost=8.0, no_cost=0.0),
        },
    }
    lo, hi, rows = cb.bounds(positions, ends, 'A')
    # c1: YES 5-(-1)=+6, NO -5-4=-9. c2: both outcomes -3, delta 0.
    assert (lo, hi) == (-9.0, 6.0), (lo, hi)
    assert len(rows) == 2, rows
    assert cb.pnl_if(dict(yes=3, no=4, yes_cost=1, no_cost=2), 'yes') == 0
    assert cb.pnl_if(dict(yes=3, no=4, yes_cost=1, no_cost=2), 'no') == 1
    print('bounds: yes/no delta + missing arm   : OK')

    lo, hi, rows = cb.bounds(positions, ends, 'B')
    assert (lo, hi, rows) == (0.0, 0.0, []), (lo, hi, rows)
    print('bounds: empty cohort                 : OK')
    print('ALL COHORT_BOUNDS TESTS PASSED')


if __name__ == '__main__':
    main()
