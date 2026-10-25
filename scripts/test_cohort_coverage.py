#!/usr/bin/env python3
"""Regression for full-universe cohort coverage counting."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cohort_coverage as cc


def test_dedup_and_family_filter(tmp_path):
    path = tmp_path / 'universe.jsonl'
    rows = [
        dict(conditionId='a', end='E1', slug='highest-temperature-x'),
        dict(conditionId='a', end='E1', slug='highest-temperature-x'),
        dict(conditionId='b', end='E1', slug='highest-temperature-y'),
        dict(conditionId='c', end='E1', slug='lowest-temperature-z'),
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
    }, 'E1')
    assert out['due'] == 2 and out['resolved'] == 1
    assert abs(out['coverage'] - 0.5) < 1e-9
    assert out['missing'] == 0 and out['invalid'] == 1
    assert not cc.definite_winner({'yes': 1, 'no': 0})
    assert not cc.definite_winner({'yes': True, 'no': True})
    assert cc.definite_winner({'yes': False, 'no': True})


if __name__ == '__main__':
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        test_dedup_and_family_filter(Path(d))
    print('cohort coverage dedupe/coverage: OK')
