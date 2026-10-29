#!/usr/bin/env python3
"""Tests for paper/live parity profile resolution."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refresh_paper_live_parity as rpl


def test_profile_inferred_from_current_atcap_state():
    state = ('data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_'
             'lowfirst_8095')
    assert rpl.profile_for_state_dir(state) == 'b250_atcap3c'
    assert rpl.resolve_profile(state) == 'b250_atcap3c'


def test_profile_inferred_from_lowonly_state():
    state = 'data/shadow_combined_lowonly_m3_s250_atcap3c_8095'
    assert rpl.profile_for_state_dir(state) == 'lowonly_s250_atcap3c'
    assert rpl.resolve_profile(state) == 'lowonly_s250_atcap3c'


def test_explicit_profile_must_match_state():
    state = ('data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_'
             'lowfirst_8095')
    try:
        rpl.resolve_profile(state, 'b')
    except ValueError as exc:
        assert 'does not match' in str(exc)
    else:
        raise AssertionError('mismatched profile was accepted')


def test_unknown_state_requires_explicit_profile():
    try:
        rpl.resolve_profile('data/not_a_registered_state')
    except ValueError as exc:
        assert 'cannot infer profile' in str(exc)
    else:
        raise AssertionError('unknown state was accepted without a profile')


def test_fill_audit_is_not_clean_when_any_fill_is_unverifiable(monkeypatch):
    monkeypatch.setattr(rpl, '_run', lambda *a, **k: (
        0,
        'checked 1 fills: 0 violations, 1 unverifiable, 0 stale-condition\n'
        'pair-cap violations: 0\nfill-size violations: 0\n'))

    audit = rpl._fill_audit('unused')

    assert audit['unverifiable'] == 1
    assert audit['clean'] is False


if __name__ == '__main__':
    raise SystemExit('run with pytest')
