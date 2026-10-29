"""Regression tests for residual settlement projections."""
import json

import pytest

import settle_projection as sp


def _state(tmp_path, positions):
    arm = tmp_path / 'arm'
    arm.mkdir(exist_ok=True)
    (arm / 'state.json').write_text(json.dumps(dict(positions=positions)))
    return str(arm)


def test_reopened_position_is_included_after_settle(tmp_path):
    arm = _state(tmp_path, {'c': dict(
        yes=2.0, no=0.0, yes_cost=0.8, no_cost=0.0,
        end='2026-10-15T12:00:00Z', settled={'yes': True, 'ts': 1})})
    out = sp.residual_by_bucket(arm)
    assert out[0.4] == [2.0, 0.8], out


def test_residual_rejects_missing_or_invalid_end(tmp_path):
    for end in (None, '', 'not-a-date'):
        arm = _state(tmp_path, {'c': dict(
            yes=1.0, no=0.0, yes_cost=0.5, no_cost=0.0, end=end)})
        with pytest.raises(ValueError, match='end'):
            sp.residual_by_bucket(arm)
