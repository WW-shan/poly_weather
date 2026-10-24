#!/usr/bin/env python3
"""Tests for target closed-position union and pagination-hole detection."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_target_full as f


def test_merge_keeps_old_only_and_counts_new_assets():
    old = [{'asset': 'a', 'v': 1}, {'asset': 'b', 'v': 2}]
    new = [{'asset': 'b', 'v': 3}, {'asset': 'c', 'v': 4}]
    merged, added = f.merge_rows(old, new)
    assert set(merged) == {'a', 'b', 'c'}
    assert merged['a']['v'] == 1
    assert merged['b']['v'] == 3
    assert added == 1


def test_merge_ignores_rows_without_asset():
    merged, added = f.merge_rows([], [{'asset': 'a'}, {'v': 1}, {}])
    assert set(merged) == {'a'}
    assert added == 1


def test_trailing_empty_pages_are_not_holes():
    holes, last = f.page_holes({0: [1], 50: [2], 100: [], 150: []})
    assert holes == []
    assert last == 50


def test_interior_empty_page_is_a_hole():
    holes, last = f.page_holes({0: [1], 50: [], 100: [2], 150: []})
    assert holes == [50]
    assert last == 100


def test_all_empty_pages_are_incomplete():
    holes, last = f.page_holes({0: [], 50: []})
    assert holes == []
    assert last is None


if __name__ == '__main__':
    raise SystemExit('run with pytest')
