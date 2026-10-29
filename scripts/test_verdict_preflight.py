#!/usr/bin/env python3
"""Regression tests for verdict_preflight cohort selection."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verdict_preflight as vp


def test_ledger_includes_the_live_paper_state():
    assert vp.lc.PAPER_STATES['b250_atcap3c'] in vp.LEDGER_STATES
    assert vp.lc.PAPER_STATES['lowonly_s250_atcap3c'] in vp.LEDGER_STATES
    assert any(path.endswith('s250_atcap3c_lowfirst_8095')
               for path in vp.LEDGER_STATES)
    assert any(path.endswith('lowonly_m3_s250_atcap3c_8095')
               for path in vp.LEDGER_STATES)


def _write_marker(tmp_path, day, meta):
    data = tmp_path / 'data'
    data.mkdir(exist_ok=True)
    done = data / f'post_settle_{day}.done'
    done.write_text('marker\n')
    if meta is not None:
        (data / f'post_settle_{day}.done.json').write_text(
            json.dumps(meta) if not isinstance(meta, str) else meta)


def test_marker_final_distinguishes_preliminary_and_terminal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cohort = '2026-10-25T12:00:00Z'
    assert vp.marker_final(cohort) is False
    _write_marker(tmp_path, '2026-10-25', {'final': False})
    assert vp.marker_final(cohort) is False
    _write_marker(tmp_path, '2026-10-25', {'final': True})
    assert vp.marker_final(cohort) is True
    _write_marker(tmp_path, '2026-10-25', '{broken')
    assert vp.marker_final(cohort) is False
    # Legacy marker with no metadata is treated as already finalized.
    (tmp_path / 'data' / 'post_settle_2026-10-25.done.json').unlink()
    assert vp.marker_final(cohort) is True


def test_pick_cohort_does_not_skip_preliminary_marker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cohorts = ['2026-10-24T12:00:00Z', '2026-10-25T12:00:00Z',
               '2026-10-26T12:00:00Z']
    monkeypatch.setattr(vp.post_settle, 'discover_cohorts',
                        lambda dirs: list(cohorts))
    _write_marker(tmp_path, '2026-10-24', {'final': True})
    _write_marker(tmp_path, '2026-10-25', {'final': False})
    assert vp.pick_cohort() == cohorts[1]
    _write_marker(tmp_path, '2026-10-25', {'final': True})
    assert vp.pick_cohort() == cohorts[2]


def test_check_markers_reports_pending_for_preliminary(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cohorts = ['2026-10-24T12:00:00Z', '2026-10-25T12:00:00Z']
    monkeypatch.setattr(vp.post_settle, 'discover_cohorts',
                        lambda dirs: list(cohorts))
    _write_marker(tmp_path, '2026-10-24', {'final': True})
    _write_marker(tmp_path, '2026-10-25', {'final': False})
    ok, msg = vp.check_markers(cohorts[1], [])
    assert ok is True
    assert '2026-10-24: done' in msg
    assert '2026-10-25: pending (correct)' in msg


def test_freshness_requires_a_healthy_book_commit_receipt(tmp_path, monkeypatch):
    gt = tmp_path / 'gt.jsonl'
    gt.write_text('')
    monkeypatch.setattr(
        vp.watchdog, 'book_receipt_problem',
        lambda *a, **k: 'book commit receipt missing')
    ok, msg = vp.check_freshness(gt_path=str(gt))
    assert ok is False
    assert 'book commit receipt missing' in msg
    monkeypatch.setattr(vp.watchdog, 'book_receipt_problem',
                        lambda *a, **k: None)
    ok, msg = vp.check_freshness(gt_path=str(gt))
    assert ok is True
    assert 'book receipt ok' in msg


if __name__ == '__main__':
    raise SystemExit('run with pytest')
