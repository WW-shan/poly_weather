#!/usr/bin/env python3
"""Offline regression for cohort_preview cohort filtering.

Run: python3 scripts/test_cohort_preview.py
"""
import json, os, sys
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cohort_preview as cp

C = '2026-10-16T12:00:00Z'


def test_cond_end_map_reads_pretty_json_array(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([
        dict(conditionId='c1', end=C, slug='s1'),
    ], indent=2))
    ends, slugs = cp.cond_end_map(paths=(str(path),))
    assert ends == {'c1': C}, ends
    assert slugs == {'c1': 's1'}, slugs


def test_cond_end_map_rejects_bad_jsonl(tmp_path):
    path = tmp_path / 'universe_hist.jsonl'
    path.write_text('{"rows": []}\nnot-json\n')
    with pytest.raises(ValueError):
        cp.cond_end_map(paths=(str(path),))


def test_cond_end_map_rejects_conflicting_end(tmp_path):
    path = tmp_path / 'universe_hist.jsonl'
    path.write_text('\n'.join([
        json.dumps(dict(rows=[dict(conditionId='c1', end=C)])),
        json.dumps(dict(rows=[dict(conditionId='c1', end='2026-10-17T12:00:00Z')])),
    ]) + '\n')
    with pytest.raises(ValueError):
        cp.cond_end_map(paths=(str(path),))


def test_cond_end_map_rejects_missing_or_invalid_end(tmp_path):
    for end in (None, '', 'not-a-date'):
        path = tmp_path / 'universe.json'
        path.write_text(json.dumps([
            dict(conditionId='c1', end=end, slug='s1'),
        ]))
        with pytest.raises(ValueError, match='end'):
            cp.cond_end_map(paths=(str(path),))


def test_load_events_rejects_duplicate_keys(tmp_path):
    path = tmp_path / 'events.jsonl'
    path.write_text('{"ev": "merge", "ev": "settle"}\n')
    with pytest.raises(ValueError):
        cp.load_events(str(path))


def main():
    ends = {'a': C, 'b': '2026-10-17T12:00:00Z'}
    slugs = {'a': 'highest-temperature-in-nyc-on-october-16-2026-28c'}
    ev = [
        dict(ev='merge', cond='a', gain=1.5),
        dict(ev='merge', cond='b', gain=99.0),        # other cohort: excluded
        dict(ev='settle', cond='a', pnl=-0.4),
        dict(ev='settle', cond='a', pnl=-0.1),
        dict(ev='flatten', cond='a', pnl=-0.2),
        dict(ev='complete', cond='a', size=2, price=0.4),
        dict(ev='fill', cond='a', size=5, price=0.5),  # ignored
    ]
    s = cp.summarize(ev, ends, C, slugs)
    assert s['merge'] == 1.5 and s['merge_n'] == 1, s
    assert abs(s['settle'] + 0.5) < 1e-9 and s['settle_n'] == 2, s
    assert abs(s['flatten'] + 0.2) < 1e-9 and s['flatten_n'] == 1, s
    assert abs(s['complete'] - 0.8) < 1e-9 and s['complete_n'] == 1, s
    assert abs(s['realized'] - 0.8) < 1e-9, s
    assert abs(s['by_city']['nyc'] + 0.7) < 1e-9, s['by_city']
    print("cohort filter + aggregation               : OK")
    ev_ts = [
        dict(ev='merge', cond='a', gain=9.0, ts=50),    # pre-reopen: excluded
        dict(ev='merge', cond='a', gain=1.0, ts=150),
    ]
    s = cp.summarize(ev_ts, ends, C, slugs, since=100)
    assert s['merge'] == 1.0 and s['merge_n'] == 1, s
    print("state.started anchor excludes old ledger   : OK")
    print("ALL COHORT_PREVIEW TESTS PASSED")


if __name__ == '__main__':
    main()
