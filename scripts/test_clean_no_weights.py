#!/usr/bin/env python3
"""Regression for clean-NO sleeve assignment.

The 0.85 boundary is the critical case: without the lead-time check it is
miscounted from the 24-48h low sleeve into the 3-12h q sleeve.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_no_weights as cnw


def test_sleeve_boundaries():
    # 0.85 is the exclusive top of the low sleeve; a 24-48h fill there is
    # outside both target sleeves and must not be counted as q 3-12h.
    assert cnw.sleeve_for(0.85, 30.0) is None
    assert cnw.sleeve_for(0.85, 6.0) == 'q_0.85-0.88_3-12h'
    assert cnw.sleeve_for(0.879, 6.0) == 'q_0.85-0.88_3-12h'
    assert cnw.sleeve_for(0.88, 6.0) == 'q_0.88-0.90_3-12h'
    assert cnw.sleeve_for(0.92, 6.0) == 'q_0.92-0.95_3-12h'
    assert cnw.sleeve_for(0.949, 6.0) == 'q_0.92-0.95_3-12h'
    assert cnw.sleeve_for(0.95, 6.0) is None
    assert cnw.sleeve_for(0.84, 3.0) is None
    assert cnw.sleeve_for(0.84, 24.0) is None
    assert cnw.sleeve_for(0.84, 48.0) == 'low_0.80-0.85_24-48h'


if __name__ == '__main__':
    test_sleeve_boundaries()
    print('clean-NO sleeve boundaries: OK')
