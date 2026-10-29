"""Regression tests for nonweather universe shape and atomic publication."""
import json
import sys

import pytest

import nonweather_universe as nu


def test_build_rows_ignores_non_list_old_payload():
    assert nu.build_rows([], old={'bad': 1}) == []


def test_score_rejects_nonfinite_inputs():
    assert nu.score_of({'postable': float('nan'), 'depth': 100, 'vol24': 1}) == 0.0
    assert nu.score_of({'postable': 0.1, 'depth': 100, 'vol24': float('inf')}) == 0.0


def test_main_refuses_to_overwrite_a_corrupt_existing_universe(tmp_path, monkeypatch):
    snapshots = tmp_path / 'data/snapshots'
    universe = tmp_path / 'data/tape/nonweather_universe.json'
    snapshots.mkdir(parents=True)
    universe.parent.mkdir(parents=True)
    (snapshots / 'tags_scan_1.json').write_text('[]')
    universe.write_text('{broken')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(nu, 'OUT', str(universe))
    monkeypatch.setattr(sys, 'argv', ['nonweather_universe.py'])
    with pytest.raises(ValueError, match='nonweather universe'):
        nu.main()
    assert universe.read_text() == '{broken'
