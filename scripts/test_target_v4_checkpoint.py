#!/usr/bin/env python3
"""Tests for the three-day target-v4 pilot checkpoint."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_v4_checkpoint as checkpoint


def good_metrics(**overrides):
    out = dict(
        fills=60,
        realized_events=12,
        realized=5.0,
        maxdd=10.0,
        pair_completion=0.60,
        merge_share=0.20,
        pos_days=2,
        continuity_ok=True,
        markout_10m_coverage=0.90,
        markout_10m_median=0.001,
        markout_1h_coverage=0.85,
        markout_1h_median=-0.001,
        fresh_yes_initiations=0,
        unbacked_completions=0,
        pair_cost_violations=0,
        max_pair_cost=0.99,
        audited_peak_quotes=20,
        audited_peak_open_exposure=100.0,
        audited_peak_residual=50.0,
        audited_peak_city_cost=50.0,
        audited_peak_event_cost=20.0,
    )
    out.update(overrides)
    return out


def policy():
    return dict(
        hard_stop=dict(
            min_fills=20, min_realized_events=5, min_realized_usd=-25.0,
            max_drawdown_usd=125.0, min_markout_10m_coverage=0.50,
            max_markout_10m_median_drop=-0.01,
            max_markout_1h_median_drop=-0.02,
            any_hard_limit_violation=True, require_continuity=True),
        **{'continue': dict(
            min_fills=50, min_realized_events=10, min_realized_usd=0.0,
            min_pair_completion=0.50, min_merge_share=0.15,
            min_positive_days=2, min_markout_10m_coverage=0.80,
            min_markout_10m_median=0.0, min_markout_1h_median=-0.005,
            max_drawdown_usd=75.0)},
        early_red_flags=dict(
            min_fills=5, min_realized_usd=-15.0, max_drawdown_usd=50.0,
            any_hard_limit_violation=True, require_continuity=True),
    )


def test_pilot_verdict_hard_stops_no_fills():
    result = checkpoint.pilot_verdict(good_metrics(fills=0), policy())
    assert result['verdict'] == 'HARD_STOP'
    assert any('fills' in reason for reason in result['hard_reasons'])


def test_pilot_verdict_continue_requires_on_pace_metrics():
    result = checkpoint.pilot_verdict(good_metrics(), policy())
    assert result['verdict'] == 'CONTINUE'
    assert result['hard_reasons'] == []


def test_pilot_verdict_watch_keeps_ambiguous_arm_running():
    result = checkpoint.pilot_verdict(good_metrics(
        fills=30, realized_events=7, realized=-5.0, maxdd=50.0,
        pair_completion=0.40, merge_share=0.10, pos_days=1,
        markout_10m_coverage=0.70, markout_10m_median=-0.005,
        markout_1h_median=-0.010), policy())
    assert result['verdict'] == 'WATCH'
    assert result['hard_reasons'] == []
    assert result['continue_reasons']


def test_pilot_verdict_hard_stops_hard_limit_violation():
    result = checkpoint.pilot_verdict(
        good_metrics(fresh_yes_initiations=1), policy())
    assert result['verdict'] == 'HARD_STOP'
    assert any('hard limit' in reason for reason in result['hard_reasons'])


def test_early_verdict_red_flags_no_fills():
    result = checkpoint.early_verdict(good_metrics(fills=0), policy())
    assert result['verdict'] == 'RED_FLAG'


def _write_json(path, payload):
    path.write_text(json.dumps(payload, indent=1, sort_keys=True) + '\n')


def _pilot_file(tmp_path, *, early_at, report_at):
    payload = policy()
    payload.update(dict(
        schema_version=1, kind='target_v4_pilot_checkpoint_v1',
        since='2026-10-31T15:00:00Z',
        early_report_at=early_at,
        report_at=report_at,
        prereg_path='P2_PREREG.json',
    ))
    path = tmp_path / 'P2_PILOT_V4_72H.json'
    _write_json(path, payload)
    return path


def test_tick_72h_hard_stop_pauses_and_writes_report(tmp_path):
    pilot = _pilot_file(
        tmp_path, early_at='2026-11-01T15:05:00Z',
        report_at='2026-11-03T15:10:00Z')
    prereg = tmp_path / 'P2_PREREG.json'
    _write_json(prereg, {'since': '2026-10-31T15:00:00Z'})
    (tmp_path / 'state').mkdir()
    _write_json(tmp_path / 'state' / 'state.json', {})
    (tmp_path / 'state' / 'events.jsonl').write_text('')
    calls = []

    def fake_metrics(*args, **kwargs):
        return good_metrics(fills=0)

    def fake_markout(*args, **kwargs):
        Path(kwargs['out_path']).write_text('{}\n')

    report = checkpoint.tick(
        pilot_path=str(pilot), prereg_path=str(prereg),
        state_dir=str(tmp_path / 'state'),
        now=checkpoint.parse_epoch('2026-11-03T15:10:01Z'),
        read_pid_fn=lambda *_: 123,
        pause_fn=lambda pid: calls.append(('pause', pid)),
        resume_fn=lambda pid: calls.append(('resume', pid)),
        collect_metrics_fn=fake_metrics,
        make_markout_fn=fake_markout,
        sleep_fn=lambda _seconds: None,
    )
    assert calls == [('pause', 123)]
    assert report['verdict'] == 'HARD_STOP'
    assert report['action'] == 'PAUSED_HARD_STOP'
    out = tmp_path / 'P2_PILOT_V4_72H_REPORT.json'
    assert out.exists()
    assert json.loads(out.read_text())['verdict'] == 'HARD_STOP'


def test_tick_72h_continue_resumes_after_report(tmp_path):
    pilot = _pilot_file(
        tmp_path, early_at='2026-11-01T15:05:00Z',
        report_at='2026-11-03T15:10:00Z')
    prereg = tmp_path / 'P2_PREREG.json'
    _write_json(prereg, {'since': '2026-10-31T15:00:00Z'})
    (tmp_path / 'state').mkdir()
    _write_json(tmp_path / 'state' / 'state.json', {})
    (tmp_path / 'state' / 'events.jsonl').write_text('')
    calls = []

    def fake_markout(*args, **kwargs):
        Path(kwargs['out_path']).write_text('{}\n')

    report = checkpoint.tick(
        pilot_path=str(pilot), prereg_path=str(prereg),
        state_dir=str(tmp_path / 'state'),
        now=checkpoint.parse_epoch('2026-11-03T15:10:01Z'),
        read_pid_fn=lambda *_: 123,
        pause_fn=lambda pid: calls.append(('pause', pid)),
        resume_fn=lambda pid: calls.append(('resume', pid)),
        collect_metrics_fn=lambda *a, **k: good_metrics(),
        make_markout_fn=fake_markout,
        sleep_fn=lambda _seconds: None,
    )
    assert calls == [('pause', 123), ('resume', 123)]
    assert report['verdict'] == 'CONTINUE'
    assert report['action'] == 'RESUMED'
