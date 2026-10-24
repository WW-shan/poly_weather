#!/usr/bin/env python3
"""The quote loop must read weather snapshots, never refresh them inline."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow


def test_load_pyes_uses_last_snapshot_even_when_stale(tmp_path, monkeypatch):
    payload = {'rows': [{'cond': 'c1', 'p_yes': 0.23}], 'ts': 1}
    (tmp_path / 'probs_1.json').write_text(json.dumps(payload))
    monkeypatch.setattr(shadow, 'WDIR_', str(tmp_path))
    monkeypatch.setattr(shadow, '_PYES_STALE_WARN', {'at': 0.0})

    pys, raw = shadow.load_pyes(max_age=0)
    assert pys == {'c1': 0.23}
    assert raw['ts'] == 1


def test_load_pyes_falls_back_past_corrupt_newest_file(tmp_path, monkeypatch):
    good = {'rows': [{'cond': 'c1', 'p_yes': 0.31}], 'ts': 1}
    (tmp_path / 'probs_1.json').write_text(json.dumps(good))
    (tmp_path / 'probs_2.json').write_text('{broken')
    monkeypatch.setattr(shadow, 'WDIR_', str(tmp_path))
    monkeypatch.setattr(shadow, '_PYES_STALE_WARN', {'at': 0.0})

    pys, raw = shadow.load_pyes(max_age=3600)
    assert pys == {'c1': 0.31}
    assert raw['ts'] == 1


def test_no_weather_snapshot_returns_empty_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow, 'WDIR_', str(tmp_path))
    assert shadow.load_pyes() == ({}, {})


if __name__ == '__main__':
    raise SystemExit('run with pytest')
