#!/usr/bin/env python3
"""Tests for the multi-sort open-position union without network access."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_target_open as f


def test_fetch_sort_unions_both_directions(monkeypatch):
    calls = []

    def fake_page(sort, direction, off):
        calls.append((sort, direction, off))
        if direction == 'ASC':
            return [{'asset': 'a'}, {'asset': 'b'}]
        return [{'asset': 'b'}, {'asset': 'c'}]

    monkeypatch.setattr(f, 'page', fake_page)
    got = f.fetch_sort('TOKENS', workers=2)
    assert set(got) == {'a', 'b', 'c'}
    assert any(direction == 'ASC' for _, direction, _ in calls)
    assert any(direction == 'DESC' for _, direction, _ in calls)
    assert sorted({off for _, _, off in calls}) == list(range(0, 10000, 500))


def test_fetch_sort_ignores_none_and_duplicates(monkeypatch):
    def fake_page(sort, direction, off):
        if off == 0:
            return None
        return [{'asset': 'a'}, {'asset': 'a'}]

    monkeypatch.setattr(f, 'page', fake_page)
    got = f.fetch_sort('TOKENS', workers=2)
    assert set(got) == {'a'}


if __name__ == '__main__':
    raise SystemExit('run with pytest')
