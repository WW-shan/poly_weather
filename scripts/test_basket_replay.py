#!/usr/bin/env python3
"""Regression tests for strict basket settlement accounting."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import basket_replay as br


def test_settlement_requires_definite_two_sided_winner():
    settled = {
        'good': {'yes': False, 'no': True},
        'one_sided': {'yes': True},
        'ambiguous': {'yes': False, 'no': False},
    }
    assert br.settlement_winner(settled, 'good') is not None
    assert br.settlement_winner(settled, 'one_sided') is None
    assert br.settlement_winner(settled, 'ambiguous') is None


def test_settlement_grace_and_resolution_time_are_respected():
    ends = {'c': 10.0}
    settled = {'c': {'yes': True, 'no': False}}
    assert not br.settlement_eligible(
        'c', ended=10.0, settled=settled, cutoff=20.0, settle_grace=20.0)
    assert br.settlement_eligible(
        'c', ended=10.0, settled=settled, cutoff=20.0, settle_grace=20.0,
        resolution_times={'c': 15.0})
    assert not br.settlement_eligible(
        'c', ended=10.0, settled=settled, cutoff=20.0, settle_grace=20.0,
        resolution_times={'c': 25.0})
