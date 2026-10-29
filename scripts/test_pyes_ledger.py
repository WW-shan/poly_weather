#!/usr/bin/env python3
"""Regression tests for append-only weather-ledger deduplication."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib


def test_last_write_wins_and_filters(tmp_path):
    path = tmp_path / 'pyes.jsonl'
    rows = [
        dict(cond='c', ts=100, p=0.90, p_grid=0.8),
        dict(cond='c', ts=100, p=0.10, p_grid=0.1),
        dict(cond='c', ts=101, p=0.20),
        dict(cond='d', ts=100, p=0.30),
        dict(cond='c', ts=102, p=1.5),
        dict(cond='c', ts=103, p=None),
        'not-an-object',
    ]
    path.write_text('\n'.join(
        r if isinstance(r, str) else json.dumps(r) for r in rows) + '\n')
    out = pmlib.load_pyes_ledger(str(path), conds={'c'}, strict=False)
    by_ts = {int(r['ts']): r for r in out}
    assert set(by_ts) == {100, 101}, by_ts
    assert by_ts[100]['p'] == 0.10 and by_ts[100]['p_grid'] == 0.1
    assert by_ts[101]['p'] == 0.20
    assert pmlib.load_pyes_ledger(str(path), conds={'d'}, strict=False) == [
        dict(cond='d', ts=100, p=0.30)]
    assert [r['ts'] for r in pmlib.load_pyes_ledger(
        str(path), start=101, end=101, strict=False)] == [101]
    assert [(r['ts'], r['cond']) for r in pmlib.load_pyes_ledger(str(path), strict=False)] == [
        (100, 'c'), (100, 'd'), (101, 'c')]
    assert pmlib.load_pyes_ledger(str(tmp_path / 'missing.jsonl')) == []


if __name__ == '__main__':
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        test_last_write_wins_and_filters(Path(d))
    print('weather ledger dedupe: OK')


def test_strict_mode_rejects_malformed_complete_row(tmp_path):
    import pytest
    path = tmp_path / 'bad.jsonl'
    path.write_text('{"cond":"c","ts":1,"p":0.5}\nnot-json\n')
    with pytest.raises(ValueError):
        pmlib.load_pyes_ledger(str(path))
