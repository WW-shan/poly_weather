#!/usr/bin/env python3
"""Offline regression for tape_coverage.compute()."""
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tape_coverage as tc


def main():
    rows = [
        dict(cond='a', ts=0), dict(cond='a', ts=600), dict(cond='a', ts=3600),
        dict(cond='b', ts=0), dict(cond='b', ts=1200),
        dict(cond='other', ts=0),
    ]
    out = tc.compute(rows, {'a', 'b'}, max_gap=1800)
    assert out['conditions'] == 2 and out['conditions_with_books'] == 2, out
    assert out['span_hours'] == 2.0, out
    assert out['silence_minutes'] == 90.0, out
    assert out['silence_pct'] == 75.0, out
    assert out['max_gap_minutes'] == 50.0, out
    print("tape coverage gaps + denominator          : OK")
    print("ALL TAPE_COVERAGE TESTS PASSED")


if __name__ == '__main__':
    main()


def test_compute_reports_missing_and_single_book_conditions():
    rows = [
        dict(cond='a', ts=0), dict(cond='a', ts=600),
        dict(cond='b', ts=0),
    ]
    out = tc.compute(rows, {'a', 'b', 'missing'}, max_gap=1800)
    assert out['conditions'] == 3
    assert out['conditions_with_books'] == 2
    assert out['conditions_missing'] == 1
    assert out['conditions_single_book'] == 1


def test_compute_counts_missing_condition_against_global_window():
    rows = [
        dict(cond='a', ts=0), dict(cond='a', ts=500), dict(cond='a', ts=1000),
        dict(cond='b', ts=0), dict(cond='b', ts=500), dict(cond='b', ts=1000),
    ]
    out = tc.compute(rows, {'a', 'b', 'missing'}, max_gap=600)
    assert out['conditions_missing'] == 1
    assert out['silence_minutes'] == 16.7
    assert out['silence_pct'] == 33.33


def test_compute_includes_leading_and_trailing_gaps():
    rows = [
        dict(cond='a', ts=500), dict(cond='a', ts=1500),
        dict(cond='b', ts=0), dict(cond='b', ts=2000),
    ]
    out = tc.compute(rows, {'a'}, max_gap=400)
    assert out['span_hours'] == 0.56
    assert out['silence_minutes'] == 33.3
    assert out['silence_pct'] == 100.0


def test_cohort_conditions_matches_equivalent_epoch_strings(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([{'end': '2026-10-18T12:00:00.000Z',
                                 'conditionId': 'c1'}]))
    assert tc.cohort_conditions([str(path)], '2026-10-18T12:00:00Z') == {'c1'}
