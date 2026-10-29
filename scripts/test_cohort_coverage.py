#!/usr/bin/env python3
"""Regression for full-universe cohort coverage counting."""
import json
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cohort_coverage as cc


def test_dedup_and_family_filter(tmp_path):
    path = tmp_path / 'universe.jsonl'
    end = '2026-10-15T12:00:00Z'
    rows = [
        dict(conditionId='a', end=end, slug='highest-temperature-x'),
        dict(conditionId='a', end=end, slug='highest-temperature-x'),
        dict(conditionId='b', end=end, slug='highest-temperature-y'),
        dict(conditionId='c', end=end, slug='lowest-temperature-z'),
    ]
    with open(path, 'w') as fh:
        for r in rows:
            fh.write(json.dumps({'rows': [r]}) + '\n')
    due = cc.load_due(str(path), 'highest')
    assert set(c for _e, c in due) == {'a', 'b'}
    assert cc.family_match('lowest-temperature-z', 'weather')
    assert not cc.family_match('lowest-temperature-z', 'highest')
    out = cc.coverage_for(due, {
        'a': {'yes': True, 'no': False},
        'b': {'yes': False, 'no': False},       # ambiguous: not resolved
    }, end)
    assert out['due'] == 2 and out['resolved'] == 1
    assert abs(out['coverage'] - 0.5) < 1e-9
    assert out['missing'] == 0 and out['invalid'] == 1
    assert not cc.definite_winner({'yes': 1, 'no': 0})
    assert not cc.definite_winner({'yes': True, 'no': True})
    assert cc.definite_winner({'yes': False, 'no': True})
    assert not cc.definite_winner({'yes': True})
    assert not cc.definite_winner({'no': False})


def test_load_due_rejects_missing_or_invalid_end(tmp_path):
    for end in (None, '', 'not-a-date'):
        path = tmp_path / f'universe-{end!r}.jsonl'
        path.write_text(json.dumps({'rows': [
            dict(conditionId='a', end=end, slug='highest-temperature-x')]}) + '\n')
        with pytest.raises(ValueError, match='end'):
            cc.load_due(str(path), 'highest')


def test_load_due_rejects_malformed_rows_and_conflicting_end(tmp_path):
    path = tmp_path / 'universe.jsonl'
    path.write_text('not-json\n')
    with pytest.raises(ValueError, match='malformed'):
        cc.load_due(str(path), 'highest')
    path.write_text('\n'.join([
        json.dumps(dict(rows=[dict(conditionId='a', end='2026-10-15T12:00:00Z',
                                   slug='highest-temperature-x')])),
        json.dumps(dict(rows=[dict(conditionId='a', end='2026-10-16T12:00:00Z',
                                   slug='highest-temperature-x')])),
    ]) + '\n')
    with pytest.raises(ValueError, match='conflicting end'):
        cc.load_due(str(path), 'highest')


if __name__ == '__main__':
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        test_dedup_and_family_filter(Path(d))
    print('cohort coverage dedupe/coverage: OK')
