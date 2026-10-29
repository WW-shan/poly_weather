#!/usr/bin/env python3
"""Regression tests for the fill-mix historical loader."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest_fillmix as bf


def test_load_since_dedupes_authoritative_and_realtime_sources(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tape = tmp_path / 'data' / 'tape'
    tape.mkdir(parents=True)
    row = dict(ts=100, cond='c', asset='a', wallet='w1', side='SELL',
               price=0.4, size=10)
    (tape / 'gt.jsonl').write_text(json.dumps(row) + '\n')
    (tape / 'trades.jsonl').write_text(json.dumps(row) + '\n')
    (tape / 'books.jsonl').write_text('')
    monkeypatch.setattr(bf.fm, 'asset_map', lambda *a, **k: {})

    prints, books = bf.load_since(0)

    assert books == []
    assert len(prints) == 1, prints
    assert prints[0]['asset'] == 'a'
