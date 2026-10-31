#!/usr/bin/env python3
"""Tests for target-replication research gate."""
import json
import os
import sys
import hashlib
import datetime as dt
import shlex
import threading
import subprocess
import time
import shutil
import types
import uuid

import pytest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_replication_gate as gate
import adverse_selection as adverse


SLUG = 'highest-temperature-in-x-on-october-13-2026-20c'
END = '2026-10-13T20:00:00Z'
SETTLE_END = '1970-01-01T00:01:40Z'


def formal_state(since, last_cycle_ts=None):
    cond = 'c1'
    return {
        'config': {
            'exposure': 500.0,
            'max_quotes': 200,
            'combined': {'max_residual_exposure': 100.0},
            'q': {'max_residual_exposure': 100.0},
            'low': {'max_residual_exposure': 100.0},
        },
        'positions': {}, 'cash': 0.0, 'realized': 0.0,
        'intervals': [], 'offsets': {}, 'recent_keys': [],
        'processed_prints': [], 'pending_prints': [],
        'started': float(since),
        'ev_size': 0,
        'quote_audit': {
            'version': 1, 'first_ts': float(since),
            'last_ts': float(since if last_cycle_ts is None else last_cycle_ts),
            'cycles': 1, 'peak_quotes': 0,
            'peak_quoted_cost': 0.0, 'peak_open_exposure': 0.0,
            'peak_residual_exposure': 0.0, 'peak_city_cost': 0.0,
            'peak_event_cost': 0.0,
        },
        'last_cycle_ts': float(since if last_cycle_ts is None else last_cycle_ts),
        '_books_last': {cond: {'slug': SLUG}},
        '_end': {cond: END},
    }


def purchase(ev='fill', ts=100, cond='c1', leg='yes', size=5.0,
             price=0.4, end=END):
    return dict(ev=ev, ts=ts, print_ts=ts, cond=cond, leg=leg,
                size=size, price=price, slug=SLUG, end=end)


def settlement(ts=200, cond='c1', yes=5.0, no=0.0, winner='yes',
               payout=None, pnl=None, end=SETTLE_END):
    resolution_yes = winner == 'yes'
    resolution_no = winner == 'no'
    raw_market = dict(
        conditionId=cond, closed=True, endDate=end,
        tokens=[dict(outcome='Yes', winner=resolution_yes),
                dict(outcome='No', winner=resolution_no)])
    raw_market_sha256 = gate.carry_gate.pmlib.canonical_json_sha256(raw_market)
    if payout is None:
        payout = yes if resolution_yes else no
    if pnl is None:
        pnl = payout - yes * 0.4 - no * 0.5
    return dict(
        ev='settle', ts=ts, cond=cond, yes=yes, no=no,
        payout=payout, pnl=pnl, winner=winner,
        resolution_yes=resolution_yes, resolution_no=resolution_no,
        resolution_source='polymarket_clob_markets',
        resolution_sha256=gate._resolution_sha256(
            cond, resolution_yes, resolution_no,
            'polymarket_clob_markets', end=end,
            raw_market_sha256=raw_market_sha256),
        resolution_tokens=[
            dict(outcome='yes', winner=resolution_yes),
            dict(outcome='no', winner=resolution_no)],
        resolution_provenance='clob_market_response',
        resolution_raw_market=raw_market,
        resolution_raw_market_sha256=raw_market_sha256,
        slug=SLUG, end=end)


def write_ledger(tmp_path, events):
    path = tmp_path / 'events.jsonl'
    rows = list(events)
    state_path = tmp_path / 'state.json'
    if state_path.exists():
        state = json.loads(state_path.read_text())
        audit = state.get('quote_audit')
        if isinstance(audit, dict):
            audit_event = dict(
                ev='quote_audit', ts=int(audit.get('last_ts', 0)),
                version=1, cycle=int(audit.get('cycles', 1)),
                peak_quotes=int(audit.get('peak_quotes', 0)),
                peak_quoted_cost=float(audit.get('peak_quoted_cost', 0.0)),
                peak_open_exposure=float(audit.get('peak_open_exposure', 0.0)),
                peak_residual_exposure=float(
                    audit.get('peak_residual_exposure', 0.0)),
                peak_city_cost=float(audit.get('peak_city_cost', 0.0)),
                peak_event_cost=float(audit.get('peak_event_cost', 0.0)),
                prev_sha256=gate.QUOTE_AUDIT_GENESIS_SHA256)
            audit_event['record_sha256'] = gate._quote_audit_record_sha256(
                audit_event)
            (tmp_path / 'quote_audit.jsonl').write_text(
                json.dumps(audit_event) + '\n')
            audit['last_event_sha256'] = audit_event['record_sha256']
            audit['last_event_ts'] = audit_event['ts']
            audit['last_event_cycle'] = audit_event['cycle']
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        state['ev_size'] = path.stat().st_size
        state_path.write_text(json.dumps(state))
    else:
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    return path


def heartbeat(tmp_path, since, cutoff):
    path = tmp_path / 'heartbeat.jsonl'
    path.write_text(json.dumps(dict(ts=since)) + '\n' +
                    json.dumps(dict(ts=cutoff)) + '\n')
    return path


def iso_utc(epoch):
    return dt.datetime.fromtimestamp(
        float(epoch), dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def start_record_path(tmp_path):
    return tmp_path / 'P2_START_V4.json'


def write_start_record(path, prereg_path, name, since, deadline, state_dir,
                       started_utc=None, preregistered_at=None):
    state_payload = json.loads((Path(state_dir) / 'state.json').read_text())
    payload = dict(
        schema_version=1, kind='target_replication_start_v1', name=name,
        prereg=str(Path(prereg_path).resolve()),
        prereg_sha256=hashlib.sha256(Path(prereg_path).read_bytes()).hexdigest(),
        since=since, deadline=deadline,
        started_utc=since if started_utc is None else started_utc,
        state_dir=str(Path(state_dir).resolve()),
        state_config_sha256=gate.config_sha256(state_payload['config']),
        initial_positions_empty=True,
        status='READY_RESEARCH_ONLY',
    )
    if preregistered_at is not None:
        payload['preregistered_at'] = preregistered_at
    Path(path).write_text(json.dumps(payload))
    return payload


def timestamp_before_since(path, since_epoch, offset=1.0):
    stamp = float(since_epoch) - float(offset)
    os.utime(path, (stamp, stamp))


def rewrite_json_preserving_mtime(path, payload):
    stat = os.stat(path)
    Path(path).write_text(json.dumps(payload))
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))



def verify_prereg_for_test(*args, **kwargs):
    kwargs.setdefault('enforce_state_location', False)
    return gate.verify_prereg(*args, **kwargs)


def metrics(**overrides):
    out = dict(
        fresh=True, age_days=30.1, fills=600, realized_events=120,
        coverage=0.97, settled_cost=485.0, due_open_cost=15.0,
        future_open_cost=0.0, coverage_evidence_cost=500.0,
        coverage_evidence_ok=True, coverage_available=True,
        realized=25.0, maxdd=20.0, cap=500.0,
        open_cost=50.0, open_cost_peak=50.0, configured_max_exposure=500.0,
        configured_max_quotes=200, configured_max_residual=100.0,
        max_pair_cost=0.90, pair_cost_violations=0,
        audited_peak_quotes=0, audited_peak_open_exposure=0.0,
        audited_peak_residual=0.0, audited_peak_city_cost=0.0,
        audited_peak_event_cost=0.0, audited_peak_quoted_cost=0.0,
        fresh_yes_initiations=0, unbacked_completions=0,
        top_event_profit_share=0.20, pos_days=21,
        pair_completion=0.55, merge_share=0.20,
        residual_cost=50.0, residual_peak=70.0,
        max_city_cost=80.0, max_city_cost_peak=80.0,
        max_event_cost=15.0, max_event_cost_peak=15.0,
        markout_10m_median=0.001, markout_1h_median=-0.001,
        markout_10m_coverage=0.90, markout_1h_coverage=0.90,
        continuity_ok=True, window_complete=True,
        window_since_epoch=0.0,
        window_deadline_epoch=30.0 * 86400.0,
        window_cutoff_epoch=30.0 * 86400.0 + 60.0,
    )
    out.update(overrides)
    return out


@pytest.fixture
def terminal_marker_study(tmp_path):
    name = f'_target_gate_{uuid.uuid4().hex[:10]}'
    state_dir = Path(gate.REPO_ROOT) / 'data' / name
    state_dir.mkdir(parents=True, exist_ok=False)
    try:
        since = '2026-01-01T00:00:00Z'
        deadline = '2026-01-31T00:00:00Z'
        since_epoch = gate.carry_gate.epoch_iso(since)
        deadline_epoch = gate.carry_gate.epoch_iso(deadline)
        config = target_arm_config()
        config['books_file'] = f'data/{name}/books.jsonl'
        config['empty_books_file'] = f'data/{name}/books_empty.jsonl'
        state = formal_state(since_epoch, last_cycle_ts=deadline_epoch)
        state['config'] = config
        state['started'] = float(since_epoch)
        state['last_cycle_ts'] = float(deadline_epoch)

        heartbeat_path = state_dir / 'heartbeat.jsonl'
        datapoints = list(range(int(since_epoch), int(deadline_epoch) + 1,
                                300))
        if datapoints[-1] != deadline_epoch:
            datapoints.append(int(deadline_epoch))
        heartbeat_path.write_text(''.join(
            json.dumps(dict(ts=ts)) + '\n' for ts in datapoints))

        quote_audit_path = state_dir / 'quote_audit.jsonl'
        previous = gate.QUOTE_AUDIT_GENESIS_SHA256
        cycles = 0
        rows = []
        for ts in datapoints:
            cycles += 1
            row = dict(
                ev='quote_audit', ts=ts, version=1, cycle=cycles,
                peak_quotes=0, peak_quoted_cost=0.0,
                peak_open_exposure=0.0, peak_residual_exposure=0.0,
                peak_city_cost=0.0, peak_event_cost=0.0,
                prev_sha256=previous)
            row['record_sha256'] = gate._quote_audit_record_sha256(row)
            previous = row['record_sha256']
            rows.append(row)
        quote_audit_path.write_text(''.join(
            json.dumps(row) + '\n' for row in rows))
        state['quote_audit'].update(
            first_ts=float(since_epoch), last_ts=float(deadline_epoch),
            cycles=cycles, peak_quotes=0, peak_quoted_cost=0.0,
            peak_open_exposure=0.0, peak_residual_exposure=0.0,
            peak_city_cost=0.0, peak_event_cost=0.0,
            last_event_sha256=previous)

        events_path = state_dir / 'events.jsonl'
        events_path.write_bytes(b'')
        state['ev_size'] = 0
        state_path = state_dir / 'state.json'
        state_path.write_text(json.dumps(state))

        markout_path = empty_markout_artifact(
            state_dir, since=since_epoch, cutoff=deadline_epoch,
            books_path=state_dir / 'books.jsonl',
            empty_books_path=state_dir / 'books_empty.jsonl')

        code_sha256 = {
            path: gate.file_sha256(path) for path in gate.REQUIRED_PREREG_CODE
        }
        argv = target_arm_argv(name)
        argv[argv.index('--books-file') + 1] = config['books_file']
        argv[argv.index('--empty-books-file') + 1] = (
            config['empty_books_file'])
        preregistered_at = iso_utc(since_epoch - 60)
        start_path = start_record_path(state_dir)
        prereg = dict(
            name=name, since=since, deadline=deadline,
            preregistered_at=preregistered_at,
            start_record=str(start_path),
            config=config, state_config_sha256=gate.config_sha256(config),
            gate_sha256=gate.file_sha256(gate.__file__),
            code_sha256=code_sha256,
            argv=argv,
            hard_limits=hard_limits(), gate_thresholds=gate_thresholds(),
            window_days=30.0, status='FROZEN',
            heartbeat_path=str(heartbeat_path),
            quote_audit_path=str(quote_audit_path),
            quote_audit_genesis_sha256=gate.QUOTE_AUDIT_GENESIS_SHA256,
            cap=500.0, settle_lag_hours=72.0, max_gap_seconds=300.0,
            min_markout_coverage=0.80,
            markout_since=since, markout_until=deadline,
            markout_horizons=[600, 3600], markout_slack_seconds=600,
        )
        prereg['argv_shell'] = shlex.join(prereg['argv'])
        prereg_path = state_dir / 'prereg.json'
        prereg_path.write_text(json.dumps(prereg))
        write_start_record(
            start_path, prereg_path, name, since, deadline, state_dir,
            preregistered_at=preregistered_at)
        timestamp_before_since(prereg_path, since_epoch, offset=60)
        timestamp_before_since(start_path, since_epoch, offset=30)
        yield dict(
            name=name, state_dir=state_dir, state_path=state_path,
            events_path=events_path, heartbeat_path=heartbeat_path,
            quote_audit_path=quote_audit_path, prereg_path=prereg_path,
            markout_path=markout_path, start_path=start_path,
            since=since, deadline=deadline, since_epoch=since_epoch,
            deadline_epoch=deadline_epoch, config=config)
    finally:
        shutil.rmtree(state_dir, ignore_errors=True)


def hard_limits(**overrides):
    out = dict(
        total_exposure_usd=500.0,
        residual_peak_usd=100.0,
        city_cost_usd=100.0,
        city_date_event_cost_usd=20.0,
        pair_completion_max_cost=1.0,
        fresh_yes_initiation=False,
        max_quotes=200,
    )
    out.update(overrides)
    return out


def gate_thresholds(**overrides):
    out = dict(
        min_age_days=30.0,
        min_fills=500,
        min_realized_events=100,
        min_coverage=0.95,
        max_cash_dd_fraction=0.25,
        max_top_event_profit_share=0.25,
        min_positive_days=20,
        min_pair_completion=0.50,
        min_merge_share=0.15,
        max_residual_cost_usd=100.0,
        max_city_cost_usd=100.0,
        max_event_cost_usd=20.0,
        min_markout_10m_median=0.0,
        min_markout_1h_median=-0.005,
        min_markout_coverage=0.80,
        max_heartbeat_gap_seconds=300.0,
        settle_lag_hours=72.0,
    )
    out.update(overrides)
    return out


def test_target_verdict_passes_complete_book():
    assert gate.target_verdict(metrics()) == 'PASS'


def test_target_verdict_enforces_quote_time_cost_cap():
    verdict = gate.target_verdict(metrics(
        audited_peak_quoted_cost=1000.0, cap=500.0))
    assert verdict.startswith('FAIL:')
    assert 'quote' in verdict


def test_target_verdict_rejects_micro_coverage_evidence_with_large_future_book():
    coverage = gate.settlement_coverage(
        {
            'due': dict(yes=1.0, no=0.0, yes_cost=1e-6, no_cost=0.0,
                        end='1970-01-01T00:00:00Z'),
            'future': dict(yes=500.0, no=0.0, yes_cost=500.0, no_cost=0.0,
                           end='2099-01-01T00:00:00Z'),
        },
        [],
        now=100.0,
        settle_lag_hours=0.0,
        grace=0.0,
    )
    assert coverage['future_open_cost'] == pytest.approx(500.0)
    assert coverage['coverage_evidence_cost'] == pytest.approx(1e-6)
    verdict = gate.target_verdict(metrics(
        settled_cost=coverage['settled_cost'],
        due_open_cost=coverage['due_open_cost'],
        future_open_cost=coverage['future_open_cost'],
        coverage=coverage['coverage'],
        coverage_evidence_cost=coverage['coverage_evidence_cost'],
        coverage_evidence_ok=False,
        coverage_available=coverage['coverage_available'],
    ))
    assert verdict.startswith('FAIL:')
    assert 'cov' in verdict or 'evidence' in verdict


def test_target_verdict_rejects_coverage_detached_from_costs():
    verdict = gate.target_verdict(metrics(
        settled_cost=0.0, due_open_cost=125.0,
        coverage_evidence_cost=125.0, coverage_evidence_ok=True,
        coverage_available=True, coverage=1.0))
    assert verdict == 'FAIL:data'


def test_target_verdict_rejects_cap_above_explicit_hard_limit():
    limits = hard_limits(total_exposure_usd=499.99)
    verdict = gate.target_verdict(
        metrics(cap=500.0, configured_max_exposure=499.99),
        thresholds=gate_thresholds(), hard_limits=limits)
    assert verdict == 'FAIL:data'


@pytest.mark.parametrize('overrides', [
    {'maxdd': -1.0},
    {'coverage': 2.0},
    {'pair_completion': -0.01},
    {'merge_share': 1.01},
    {'fills': -1},
    {'settled_cost': -1.0},
    {'audited_peak_quotes': -1},
    {'audited_peak_quoted_cost': -1.0},
    {'coverage_available': 1},
    {'coverage_evidence_ok': 'yes'},
    {'markout_10m_median': 1.01},
    {'configured_max_quotes': 200.5},
    {'realized': True},
    {'audited_peak_open_exposure': False},
    {'coverage_evidence_cost': False},
    {'age_days': True},
    {'cap': True},
])
def test_target_verdict_fails_data_for_invalid_metric_domains(overrides):
    assert gate.target_verdict(metrics(**overrides)) == 'FAIL:data'


def test_target_verdict_waits_before_30_days():
    assert gate.target_verdict(metrics(
        age_days=29.9, window_complete=False)).startswith('WAIT')
    # At launch there are no fills or markouts yet.  Age must gate first so a
    # healthy new arm reports WAIT rather than a terminal data failure.
    assert gate.target_verdict(dict(fresh=True, age_days=0.01)).startswith('WAIT')


def test_target_verdict_lists_all_failed_dimensions():
    verdict = gate.target_verdict(metrics(
        fills=499, realized_events=99, settled_cost=470.0,
        due_open_cost=30.0, coverage_evidence_cost=500.0,
        coverage=0.94, realized=0,
        maxdd=125.0, top_event_profit_share=0.26, pos_days=19,
        pair_completion=0.49, merge_share=0.14, residual_cost=50.0,
        residual_peak=101.0, max_city_cost=101.0, max_event_cost=21.0,
        markout_10m_median=-0.001, markout_1h_median=-0.006,
    ))
    assert verdict.startswith('FAIL:')
    for flag in ('fills', 'events', 'cov', 'real', 'dd', 'event', 'days',
                 'pair', 'merge', 'residual', 'city', 'exposure',
                 'markout10', 'markout1h'):
        assert flag in verdict, (flag, verdict)


def test_target_verdict_fails_prereg_hard_limit_violations():
    limits = hard_limits()
    thresholds = gate_thresholds()
    cases = (
        ('open_cost', 501.0),
        ('open_cost_peak', 501.0),
        ('configured_max_exposure', 501.0),
        ('configured_max_quotes', 201),
        ('configured_max_residual', 101.0),
        ('audited_peak_quotes', 201),
        ('audited_peak_open_exposure', 501.0),
        ('audited_peak_residual', 101.0),
        ('audited_peak_city_cost', 101.0),
        ('audited_peak_event_cost', 21.0),
        ('max_pair_cost', 1.01),
        ('pair_cost_violations', 1),
        ('fresh_yes_initiations', 1),
        ('unbacked_completions', 1),
    )
    for field, value in cases:
        verdict = gate.target_verdict(
            metrics(**{field: value}), thresholds=thresholds,
            hard_limits=limits)
        assert 'limits' in verdict, (field, verdict)


@pytest.mark.parametrize('field,value', [
    ('min_age_days', 29.999),
    ('min_fills', 499),
    ('min_realized_events', 99),
    ('min_coverage', 0.949),
    ('max_cash_dd_fraction', 0.251),
    ('max_top_event_profit_share', 0.251),
    ('min_positive_days', 19),
    ('min_pair_completion', 0.499),
    ('min_merge_share', 0.149),
    ('max_residual_cost_usd', 100.001),
    ('max_city_cost_usd', 100.001),
    ('max_event_cost_usd', 20.001),
    ('min_markout_10m_median', -0.000001),
    ('min_markout_1h_median', -0.005001),
    ('min_markout_coverage', 0.799),
    ('max_heartbeat_gap_seconds', 300.001),
    ('settle_lag_hours', 72.001),
])
def test_validate_thresholds_rejects_every_safety_relaxation(field, value):
    thresholds = gate_thresholds(**{field: value})

    with pytest.raises(ValueError, match=field):
        gate._validate_thresholds(thresholds)
    assert gate.target_verdict(
        metrics(), thresholds=thresholds,
        hard_limits=hard_limits()) == 'FAIL:data'


@pytest.mark.parametrize('field,value', [
    ('total_exposure_usd', 500.001),
    ('residual_peak_usd', 100.001),
    ('city_cost_usd', 100.001),
    ('city_date_event_cost_usd', 20.001),
    ('max_quotes', 201),
])
def test_validate_hard_limits_rejects_every_safety_relaxation(field, value):
    limits = hard_limits(**{field: value})

    with pytest.raises(ValueError, match=field):
        gate._validate_hard_limits(limits)
    assert gate.target_verdict(
        metrics(), thresholds=gate_thresholds(),
        hard_limits=limits) == 'FAIL:data'


def test_target_verdict_uses_preregistered_thresholds():
    verdict = gate.target_verdict(
        metrics(), thresholds=gate_thresholds(min_fills=700),
        hard_limits=hard_limits())
    assert 'fills' in verdict


def test_continuity_stats_requires_span_and_no_large_gap(tmp_path):
    path = tmp_path / 'heartbeats.jsonl'
    rows = [dict(ts=ts, cycle=i) for i, ts in enumerate((100, 200, 300, 400))]
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    ok = gate.continuity_stats(str(path), since=100, until=400,
                               max_gap_seconds=110)
    assert ok['continuity_ok'] is True
    assert ok['max_gap_seconds'] == 100
    rows = [dict(ts=ts, cycle=i) for i, ts in enumerate((100, 200, 400))]
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    bad = gate.continuity_stats(str(path), since=100, until=400,
                                max_gap_seconds=110)
    assert bad['continuity_ok'] is False
    assert bad['max_gap_seconds'] == 200


def test_continuity_rejects_future_heartbeat_masking_a_gap(tmp_path):
    path = tmp_path / 'heartbeats.jsonl'
    path.write_text(json.dumps(dict(ts=250)) + '\n')
    out = gate.continuity_stats(str(path), since=100, until=200,
                                max_gap_seconds=200)
    assert out['continuity_ok'] is False
    assert out['heartbeat_samples'] == 0


def test_terminal_continuity_rejects_post_cutoff_heartbeat_rows(tmp_path):
    path = tmp_path / 'heartbeats.jsonl'
    path.write_text(''.join(json.dumps(dict(ts=ts)) + '\n'
                            for ts in (100, 200, 200.5, 202)))

    out = gate.continuity_stats(
        str(path), since=100, until=200, max_gap_seconds=300,
        reject_after_until=True)

    assert out['continuity_ok'] is False
    assert any('after' in error and 'cutoff' in error
               for error in out['continuity_errors'])


def test_terminal_collect_rejects_post_deadline_heartbeat(
        tmp_path, monkeypatch):
    since = 50
    deadline = 1000
    state = formal_state(since, last_cycle_ts=deadline)
    state['last_cycle_ts'] = deadline
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [])
    path = tmp_path / 'heartbeat.jsonl'
    path.write_text(''.join(json.dumps(dict(ts=ts)) + '\n'
                            for ts in (since, deadline, deadline + 2)))
    monkeypatch.setattr(gate, 'quote_audit_metrics', lambda *a, **k: dict(
        audited_peak_quotes=0, audited_peak_quoted_cost=0.0,
        audited_peak_open_exposure=0.0, audited_peak_residual=0.0,
        audited_peak_city_cost=0.0, audited_peak_event_cost=0.0,
        quote_audit_first_ts=float(since), quote_audit_last_ts=float(deadline),
        quote_audit_cycles=1, quote_audit_state_sha256='0' * 64))

    out = gate.collect_metrics(
        str(tmp_path), since=since, now=deadline, deadline=deadline,
        cap=500, heartbeat_path=str(path), max_gap_seconds=1000,
        hard_limits=hard_limits())

    assert out['continuity_ok'] is False
    assert gate.target_verdict(
        out, thresholds=gate_thresholds(),
        hard_limits=hard_limits()) == 'FAIL:continuity'


def test_continuity_rejects_boolean_and_nonfinite_heartbeat_timestamps(tmp_path):
    path = tmp_path / 'heartbeats.jsonl'
    path.write_text(json.dumps({'ts': True}) + '\n' +
                    json.dumps({'ts': 'nan'}) + '\n' +
                    json.dumps({'ts': 100}) + '\n')
    out = gate.continuity_stats(str(path), since=100, until=100,
                                max_gap_seconds=300)
    assert out['continuity_ok'] is False
    assert len(out['continuity_errors']) >= 2


def test_target_verdict_requires_fixed_window_and_continuity():
    assert gate.target_verdict(metrics(window_complete=False)).startswith('WAIT')
    assert gate.target_verdict(metrics(continuity_ok=False)) == 'FAIL:continuity'


def test_target_verdict_requires_markout_sample_coverage():
    verdict = gate.target_verdict(metrics(
        markout_10m_coverage=0.10, markout_1h_coverage=0.20))
    assert 'markout10cov' in verdict and 'markout1hcov' in verdict


def test_target_verdict_uses_peak_residual_not_just_current_book():
    assert 'residual' in gate.target_verdict(metrics(
        residual_cost=10.0, residual_peak=101.0))


def test_verify_prereg_binds_gate_and_state_config(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen gate\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    got = verify_prereg_for_test(
        str(prereg), str(tmp_path), since, deadline,
        gate_path=str(gate_path), evaluation=evaluation_args())
    assert got['name'] == tmp_path.name
    gate_path.write_text('# changed\n')
    try:
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())
    except ValueError as exc:
        assert 'gate hash' in str(exc)
    else:
        raise AssertionError('changed gate hash was accepted')


def test_replay_risk_at_fixed_cutoff_uses_events_not_current_state():
    cond = 'c1'
    events = [
        dict(ev='fill', ts=100, print_ts=100, cond=cond, leg='no',
             size=100.0, price=0.9),
        dict(ev='fill', ts=200, print_ts=200, cond=cond, leg='yes',
             size=40.0, price=0.05),
        dict(ev='merge', ts=300, cond=cond, size=40.0, gain=2.0),
    ]
    st = {'positions': {cond: dict(slug='highest-temperature-in-x-on-october-13-2026-20c',
                                   end='2026-10-13T12:00:00Z')}}
    before = gate.replay_risk_at(events, 250, st, require_metadata=False)
    assert before['positions'][cond]['no'] == 100.0
    assert before['positions'][cond]['yes'] == 40.0
    assert before['positions'][cond]['slug'] == (
        'highest-temperature-in-x-on-october-13-2026-20c')
    assert before['positions'][cond]['end'] == '2026-10-13T12:00:00Z'
    assert abs(before['residual_peak'] - 90.0) < 1e-9
    after = gate.replay_risk_at(events, 400, st, require_metadata=False)
    # A merge removes only the matched quantity.  The 60-share NO tail must
    # remain in the replayed book; dropping it would hide residual risk.
    assert after['positions'][cond]['yes'] == 0.0
    assert after['positions'][cond]['no'] == 60.0
    assert abs(after['positions'][cond]['no_cost'] - 54.0) < 1e-9
    assert abs(after['residual_peak'] - 90.0) < 1e-9


def test_replay_risk_keeps_open_cost_separate_from_unmatched_residual():
    events = [
        purchase(ts=100, leg='yes', size=5.0, price=0.4),
        purchase(ts=110, leg='no', size=5.0, price=0.5),
    ]
    risk = gate.replay_risk_at(events, 200, None, require_metadata=True)
    assert risk['residual_cost'] == 0.0
    assert risk['open_cost'] == pytest.approx(4.5)
    assert risk['max_pair_cost'] == pytest.approx(0.9)


def test_replay_audits_fresh_yes_and_expensive_pairs():
    fresh = gate.replay_risk_at(
        [purchase(ts=100, leg='yes', size=5.0, price=0.4)],
        200, None, require_metadata=True)
    assert fresh['fresh_yes_initiations'] == 1

    expensive = [
        purchase(ts=100, leg='yes', size=5.0, price=0.6),
        purchase(ts=110, leg='no', size=5.0, price=0.5),
        dict(ev='merge', ts=120, cond='c1', size=5.0, gain=-0.5,
             slug=SLUG, end=END),
    ]
    risk = gate.replay_risk_at(expensive, 200, None, require_metadata=True)
    assert risk['pair_cost_violations'] >= 1
    assert risk['max_pair_cost'] == pytest.approx(1.1)


def test_replay_state_at_includes_events_at_cutoff_and_metadata():
    cond = 'c1'
    events = [dict(ev='fill', ts=100, print_ts=100, cond=cond, leg='yes',
                   size=5.0, price=0.4)]
    state = {'_books_last': {cond: {
        'slug': 'highest-temperature-in-x-on-october-13-2026-20c'}},
        '_end': {cond: '2026-10-13T12:00:00Z'}}
    positions = gate.replay_state_at(
        events, 100, state, require_metadata=False)
    assert positions[cond]['yes'] == 5.0
    assert positions[cond]['slug'].startswith('highest-temperature-in-x-on-')
    assert positions[cond]['end'] == '2026-10-13T12:00:00Z'


def test_replay_risk_at_cutoff_uses_booking_ts_not_print_ts():
    event = dict(ev='fill', ts=200, print_ts=100, cond='c1', leg='yes',
                 size=5.0, price=0.4)
    risk = gate.replay_risk_at([event], 150, {}, require_metadata=False)
    assert risk['positions'] == {}
    assert risk['residual_cost'] == 0.0
    assert risk['residual_peak'] == 0.0


def test_replay_risk_at_rejects_malformed_fill_and_overmerge():
    with pytest.raises(ValueError):
        gate.replay_risk_at([dict(ev='fill', ts=1, cond='c', leg='yes',
                                 size='bad', price=0.5)], 2, {},
                            require_metadata=False)
    events = [
        dict(ev='fill', ts=1, cond='c', leg='yes', size=5.0, price=0.5),
        dict(ev='fill', ts=2, cond='c', leg='no', size=5.0, price=0.5),
        dict(ev='merge', ts=3, cond='c', size=6.0, gain=0.0),
    ]
    with pytest.raises(ValueError):
        gate.replay_risk_at(events, 4, {}, require_metadata=False)


def test_collect_metrics_replays_cutoff_book_for_risk_and_coverage(tmp_path):
    cond = 'c1'
    other = 'c2'
    slug = 'highest-temperature-in-x-on-october-13-2026-20c'
    state = {
        # This is the state after later fills/merges.  It must not drive a
        # historical cutoff report.
        'positions': {other: dict(
            yes=100.0, no=0.0, yes_cost=500.0, no_cost=0.0,
            slug='highest-temperature-in-y-on-december-1-2026-10c',
            end='2099-01-01T00:00:00Z')},
        'cash': 0.0, 'realized': 0.0, 'intervals': [], 'offsets': {},
        'recent_keys': [], 'processed_prints': [], 'pending_prints': [],
        'started': 50, 'last_cycle_ts': 250, 'residual_peak': 999.0,
        '_books_last': {
            cond: {'slug': slug},
            other: {'slug': 'highest-temperature-in-y-on-december-1-2026-10c'},
        },
        '_end': {cond: '1969-12-31T00:00:00Z'},
    }
    (tmp_path / 'state.json').write_text(json.dumps(state))
    events = [
        dict(ev='fill', ts=100, print_ts=100, cond=cond, leg='no',
             size=100.0, price=0.9),
        dict(ev='fill', ts=150, print_ts=150, cond=cond, leg='yes',
             size=100.0, price=0.9),
        # Booked after the cutoff.  It must not leak into cutoff risk.
        dict(ev='merge', ts=300, cond=cond, size=100.0, gain=0.0),
    ]
    (tmp_path / 'events.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in events))
    heartbeat = tmp_path / 'heartbeat.jsonl'
    heartbeat.write_text(''.join(json.dumps(dict(ts=ts)) + '\n'
                                 for ts in (50, 250)))

    metrics = gate.collect_metrics(
        str(tmp_path), since=50, now=250, deadline=1000, cap=500,
        heartbeat_path=str(heartbeat), require_metadata=False,
        require_fresh_start=False)

    assert metrics['fills'] == 2
    assert abs(metrics['open_cost'] - 180.0) < 1e-9
    assert abs(metrics['residual_cost']) < 1e-9
    assert abs(metrics['open_cost'] - 180.0) < 1e-9
    assert abs(metrics['residual_peak'] - 90.0) < 1e-9
    assert abs(metrics['due_open_cost'] - 180.0) < 1e-9
    assert metrics['coverage'] == 0.0
    assert abs(metrics['max_city_cost'] - 180.0) < 1e-9
    assert abs(metrics['max_event_cost'] - 180.0) < 1e-9
    assert metrics['city_cost'] == {'x': pytest.approx(180.0)}
    assert 'positions' not in metrics


def _position_row(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0):
    return dict(yes=yes, no=no, yes_cost=yes_cost, no_cost=no_cost)


def _set_quote_position_peaks(state):
    total = residual = 0.0
    for row in state.get('positions', {}).values():
        yes, no = float(row.get('yes') or 0.0), float(row.get('no') or 0.0)
        yes_cost = float(row.get('yes_cost') or 0.0)
        no_cost = float(row.get('no_cost') or 0.0)
        total += yes_cost + no_cost
        if yes > no:
            residual += (yes - no) * (yes_cost / yes if yes else 0.0)
        elif no > yes:
            residual += (no - yes) * (no_cost / no if no else 0.0)
    state['quote_audit'].update(
        peak_open_exposure=total, peak_residual_exposure=residual,
        peak_city_cost=total, peak_event_cost=total,
        peak_quoted_cost=0.0, peak_quotes=0)


@pytest.mark.parametrize('state_positions,replay_positions', [
    ({'extra': _position_row(yes=1.0, yes_cost=0.5)}, {}),
    ({}, {'missing': _position_row(yes=1.0, yes_cost=0.5)}),
    ({'bad': _position_row(yes=-1.0, yes_cost=-0.5)},
     {'bad': _position_row()}),
    ({'bad': _position_row(yes=2.0, yes_cost=1.0)},
     {'bad': _position_row(yes=1.0, yes_cost=0.5)}),
    ({'bad': _position_row(yes=1.0, yes_cost=1.0)},
     {'bad': _position_row(yes=1.0, yes_cost=0.5)}),
])
def test_reconcile_state_positions_rejects_extra_missing_negative_and_mismatch(
        state_positions, replay_positions):
    with pytest.raises(ValueError, match='position|state.positions|replay'):
        gate._reconcile_state_positions(
            {'positions': state_positions}, replay_positions)


def test_reconcile_state_positions_ignores_zeroed_historical_rows():
    gate._reconcile_state_positions(
        {'positions': {'settled': _position_row()}}, {})


def test_collect_metrics_rejects_state_positions_hidden_from_replay(tmp_path):
    since = 50
    slate_slug = 'highest-temperature-in-y-on-october-13-2026-20c'
    state = formal_state(since)
    state['_end']['c1'] = SETTLE_END
    state['positions'] = {'hidden': _position_row(
        yes=100.0, no=0.0, yes_cost=50.0, no_cost=0.0)}
    state['_books_last']['hidden'] = {'slug': slate_slug}
    state['_end']['hidden'] = END
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [
        purchase(ts=100, leg='yes', size=5.0, price=0.5,
                 end=SETTLE_END),
        settlement(ts=200, yes=5.0, no=0.0, winner='yes', payout=5.0,
                   pnl=2.5, end=SETTLE_END),
    ])
    hb = heartbeat(tmp_path, since, 250)

    with pytest.raises(ValueError, match='position|state.positions|replay'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            settle_lag_hours=0.0, heartbeat_path=str(hb),
            max_gap_seconds=1000)


def test_collect_metrics_state_load_hash_race_never_binds_replacement(
        tmp_path, monkeypatch):
    since = 50
    state_a = formal_state(since)
    state_path = tmp_path / 'state.json'
    state_path.write_bytes(json.dumps(state_a).encode())
    write_ledger(tmp_path, [])
    hb = heartbeat(tmp_path, since, 250)
    state_a_bytes = state_path.read_bytes()
    state_a_sha = hashlib.sha256(state_a_bytes).hexdigest()
    state_b = json.loads(state_a_bytes)
    state_b['positions']['hidden'] = _position_row(
        yes=100.0, yes_cost=50.0)
    state_b['_books_last']['hidden'] = {
        'slug': 'highest-temperature-in-y-on-october-13-2026-20c'}
    state_b['_end']['hidden'] = END
    _set_quote_position_peaks(state_b)
    state_b_bytes = json.dumps(state_b).encode()
    state_b_sha = hashlib.sha256(state_b_bytes).hexdigest()
    original_load = gate.carry_gate.pmlib.load_json_strict
    swapped = False

    def load_then_replace(path):
        nonlocal swapped
        payload = original_load(path)
        if (not swapped and os.path.realpath(path)
                == os.path.realpath(state_path)):
            swapped = True
            state_path.write_bytes(state_b_bytes)
        return payload

    monkeypatch.setattr(
        gate.carry_gate.pmlib, 'load_json_strict', load_then_replace)
    try:
        out = gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)
    except ValueError:
        return

    assert out['quote_audit_state_sha256'] == state_a_sha
    assert out['quote_audit_state_sha256'] != state_b_sha


def test_collect_metrics_includes_events_at_cutoff(tmp_path):
    cond = 'c1'
    state = {
        'positions': {}, 'cash': 0.0, 'realized': 0.0,
        'intervals': [], 'offsets': {}, 'recent_keys': [],
        'processed_prints': [], 'pending_prints': [],
        'started': 50, 'last_cycle_ts': 250,
        '_books_last': {cond: {
            'slug': 'highest-temperature-in-x-on-october-13-2026-20c'}},
        '_end': {cond: '2099-01-01T00:00:00Z'},
    }
    (tmp_path / 'state.json').write_text(json.dumps(state))
    event = dict(ev='fill', ts=250, print_ts=250, cond=cond, leg='yes',
                 size=5.0, price=0.4)
    (tmp_path / 'events.jsonl').write_text(json.dumps(event) + '\n')
    heartbeat = tmp_path / 'heartbeat.jsonl'
    heartbeat.write_text(''.join(json.dumps(dict(ts=ts)) + '\n'
                                 for ts in (50, 250)))

    metrics = gate.collect_metrics(
        str(tmp_path), since=50, now=250, deadline=1000, cap=500,
        heartbeat_path=str(heartbeat), require_metadata=False,
        require_fresh_start=False)

    assert metrics['fills'] == 1
    assert abs(metrics['open_cost'] - 2.0) < 1e-9
    assert abs(metrics['residual_cost'] - 2.0) < 1e-9


def test_collect_metrics_cutoff_uses_booking_ts_not_print_ts(tmp_path):
    cond = 'c1'
    state = {
        'positions': {}, 'cash': 0.0, 'realized': 0.0,
        'intervals': [], 'offsets': {}, 'recent_keys': [],
        'processed_prints': [], 'pending_prints': [],
        'started': 50, 'last_cycle_ts': 200,
        '_books_last': {cond: {
            'slug': 'highest-temperature-in-x-on-october-13-2026-20c'}},
        '_end': {cond: '2099-01-01T00:00:00Z'},
    }
    (tmp_path / 'state.json').write_text(json.dumps(state))
    event = dict(ev='fill', ts=250, print_ts=100, cond=cond, leg='yes',
                 size=5.0, price=0.4)
    (tmp_path / 'events.jsonl').write_text(json.dumps(event) + '\n')
    heartbeat = tmp_path / 'heartbeat.jsonl'
    heartbeat.write_text(''.join(json.dumps(dict(ts=ts)) + '\n'
                                 for ts in (50, 200)))

    metrics = gate.collect_metrics(
        str(tmp_path), since=50, now=200, deadline=1000, cap=500,
        heartbeat_path=str(heartbeat), require_metadata=False,
        require_fresh_start=False)

    assert metrics['fills'] == 0
    assert metrics['open_cost'] == 0.0
    assert metrics['residual_cost'] == 0.0
    assert metrics['residual_peak'] == 0.0


def test_collect_metrics_rejects_torn_final_ledger_line(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    events_path = tmp_path / 'events.jsonl'
    events_path.write_bytes(
        (json.dumps(purchase(ts=100)) + '\n').encode() +
        b'{"ev":"fill","ts":200')
    state['ev_size'] = events_path.stat().st_size
    (tmp_path / 'state.json').write_text(json.dumps(state))
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='final newline|torn|ledger'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_validate_event_rejects_future_print_ts_and_end_before_fill():
    future_print = purchase(ts=100)
    future_print['print_ts'] = 200
    with pytest.raises(ValueError, match='print_ts'):
        gate.validate_ledger_events([future_print], require_metadata=True)

    expired = purchase(ts=100)
    expired['end'] = '1970-01-01T00:00:00Z'
    with pytest.raises(ValueError, match='end|fill'):
        gate.validate_ledger_events([expired], require_metadata=True)

    missing_print = purchase(ts=100)
    missing_print.pop('print_ts')
    with pytest.raises(ValueError, match='print_ts'):
        gate.validate_ledger_events([missing_print], require_metadata=True)


def test_collect_metrics_rejects_pre_study_print_for_in_window_purchase(tmp_path):
    since = 2000
    (tmp_path / 'state.json').write_text(json.dumps(formal_state(since)))
    event = purchase(ts=since)
    event['print_ts'] = 100
    write_ledger(tmp_path, [event])
    hb = heartbeat(tmp_path, since, 2100)

    with pytest.raises(ValueError, match='print_ts.*since|pre-study'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=2100, deadline=3000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_collect_metrics_allows_old_print_for_opening_inventory(tmp_path):
    since = 2000
    state = formal_state(since)
    state['positions']['c1'] = _position_row(
        yes=5.0, yes_cost=2.0)
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    event = purchase(ts=1000)
    event['print_ts'] = 100
    write_ledger(tmp_path, [event])
    hb = heartbeat(tmp_path, since, 2100)

    out = gate.collect_metrics(
        str(tmp_path), since=since, now=2100, deadline=3000, cap=500,
        heartbeat_path=str(hb), max_gap_seconds=1000,
        require_fresh_start=False)
    assert out['fills'] == 0
    assert out['opening_cost'] == pytest.approx(2.0)


def test_pair_completion_and_merge_share():
    events = [
        dict(ev='fill', cond='c1', leg='yes', size=5, price=0.3),
        dict(ev='fill', cond='c1', leg='no', size=5, price=0.6),
        dict(ev='fill', cond='c2', leg='no', size=10, price=0.8),
        dict(ev='merge', cond='c1', size=5),
    ]
    stats = gate.pair_completion_stats(events)
    assert stats['conditions'] == 2
    assert stats['paired_conditions'] == 1
    assert stats['pair_completion'] == 0.5
    assert stats['merge_share'] == 0.25


def test_write_marker_is_terminal_only(tmp_path):
    with pytest.raises(ValueError, match='terminal'):
        gate.write_marker(
            str(tmp_path), 'arm', 'WAIT (1.0/30d)',
            str(tmp_path / 'report.json'), 0.0, {})
    path = gate._write_fail_marker_atomic_for_test(
        str(tmp_path), 'arm', str(tmp_path / 'report.json'), 0.0, {})
    assert path.endswith('.fail')
    with pytest.raises(FileExistsError):
        gate._write_fail_marker_atomic_for_test(
            str(tmp_path), 'arm', str(tmp_path / 'report2.json'), 0.0, {})
    assert not hasattr(gate, '_write_marker_atomic')


def test_target_verdict_does_not_use_live_freshness():
    assert gate.target_verdict(metrics(fresh=False)) == 'PASS'
    without_fresh = metrics()
    without_fresh.pop('fresh')
    assert gate.target_verdict(without_fresh) == 'PASS'


def test_collect_metrics_requires_explicit_cap(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(TypeError):
        gate.collect_metrics(str(tmp_path), since=since, now=250,
                             deadline=1000, heartbeat_path=str(hb),
                             max_gap_seconds=1000)


def test_collect_metrics_does_not_read_post_cutoff_state_freshness(tmp_path):
    since = 50
    state = formal_state(since, last_cycle_ts=999999)
    state['positions']['c1'] = _position_row(yes=5.0, yes_cost=2.0)
    state['cash'] = -2.0
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    hb = heartbeat(tmp_path, since, 250)
    out = gate.collect_metrics(
        str(tmp_path), since=since, now=250, deadline=1000, cap=500,
        heartbeat_path=str(hb), max_gap_seconds=1000)
    assert 'fresh' not in out
    assert out['fills'] == 1
    assert not gate.target_verdict(out).startswith('WAIT (stale')


@pytest.mark.parametrize('started', [None, -1000, 10_000])
def test_collect_metrics_requires_fresh_study_inception(tmp_path, started):
    since = 50
    state = formal_state(since)
    if started is None:
        state.pop('started')
    else:
        state['started'] = started
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='started|inception'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_collect_metrics_rejects_missing_committed_ledger_prefix(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    state.pop('ev_size')
    (tmp_path / 'state.json').write_text(json.dumps(state))
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='ev_size|inception'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_collect_metrics_rejects_truncated_committed_history(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    events_path = write_ledger(tmp_path, [purchase(ts=100)])
    state['ev_size'] = events_path.stat().st_size + 10
    (tmp_path / 'state.json').write_text(json.dumps(state))
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='missing committed|inception'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_completed_window_requires_fully_committed_event_ledger(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    events_path = write_ledger(tmp_path, [purchase(ts=100)])
    state['ev_size'] = events_path.stat().st_size - 1
    (tmp_path / 'state.json').write_text(json.dumps(state))
    hb = heartbeat(tmp_path, since, 1000)
    with pytest.raises(ValueError, match='committed|uncommitted'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=1000, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


@pytest.mark.parametrize('bad', [
    dict(ev='unknown', ts=100, slug=SLUG, end=END),
    dict(ev='fill', ts=100, cond='c1', leg='yes', size=5, slug=SLUG, end=END),
    dict(ev='complete', ts=100, cond='c1', leg='no', price=0.5,
         slug=SLUG, end=END),
    dict(ev='merge', ts=100, cond='c1', size=5, slug=SLUG, end=END),
    dict(ev='flatten', ts=100, cond='c1', leg='yes', size=5, price=0.3,
         slug=SLUG, end=END),
    dict(ev='settle', ts=100, cond='c1', slug=SLUG, end=END),
    dict(ev='fill', ts=100, cond='c1', leg='yes', size=-1, price=0.5,
         slug=SLUG, end=END),
    dict(ev='fill', ts=100, cond='c1', leg='yes', size=5, price=-0.1,
         slug=SLUG, end=END),
    dict(ev='fill', ts=100, cond='c1', leg='yes', size=float('nan'),
         price=0.5, slug=SLUG, end=END),
    dict(ev='fill', ts=100, cond='c1', leg='yes', size=5, price=0.5),
])
def test_validate_ledger_events_rejects_malformed_or_unknown(bad):
    with pytest.raises(ValueError):
        gate.validate_ledger_events([bad], require_metadata=True)


def test_replay_rejects_settlement_quantity_mismatch():
    events = [
        purchase(ts=100, leg='yes', size=5, price=0.4, end=SETTLE_END),
        settlement(yes=4, payout=4, pnl=2),
    ]
    with pytest.raises(ValueError, match='settle|quantity'):
        gate.replay_risk_at(events, 300, None, require_metadata=True)


def test_replay_rejects_settlement_tolerance_and_pnl_mismatches():
    base = purchase(ts=100, leg='yes', size=5, price=0.4, end=SETTLE_END)
    bad_quantity = settlement(yes=5.000002, payout=5, pnl=3)
    with pytest.raises(ValueError, match='settle|quantity'):
        gate.replay_risk_at(
            [base, bad_quantity], 300, None, require_metadata=True)
    bad_payout = settlement(yes=5, payout=6, pnl=4)
    with pytest.raises(ValueError, match='settle|payout|quantity'):
        gate.replay_risk_at(
            [base, bad_payout], 300, None, require_metadata=True)
    bad_pnl = settlement(yes=5, payout=5, pnl=2.99)
    with pytest.raises(ValueError, match='settle|pnl|cost basis'):
        gate.replay_risk_at(
            [base, bad_pnl], 300, None, require_metadata=True)


def test_replay_rejects_merge_and_flatten_cost_basis_mismatch():
    merged = [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        purchase(ts=110, leg='no', size=5, price=0.5),
        dict(ev='merge', ts=120, cond='c1', size=5, gain=0.51,
             slug=SLUG, end=END),
    ]
    with pytest.raises(ValueError, match='merge|cost basis'):
        gate.replay_risk_at(merged, 200, None, require_metadata=True)
    flattened = [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        dict(ev='flatten', ts=120, cond='c1', leg='yes', size=5,
             price=0.3, avg=0.5, pnl=-1.0, slug=SLUG, end=END),
    ]
    with pytest.raises(ValueError, match='flatten|avg|cost basis'):
        gate.replay_risk_at(flattened, 200, None, require_metadata=True)


def test_replay_rejects_settlement_before_market_end():
    events = [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        settlement(yes=5, payout=5, pnl=3, end=END),
    ]
    with pytest.raises(ValueError, match='settle|market end|precedes'):
        gate.replay_risk_at(events, 300, None, require_metadata=True)


def test_replay_requires_valid_settlement_resolution_commitment():
    base = purchase(ts=100, leg='yes', size=5, price=0.4, end=SETTLE_END)
    bad_hash = settlement(yes=5, winner='yes', payout=5, pnl=3)
    bad_hash['resolution_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='resolution hash'):
        gate.replay_risk_at(
            [base, bad_hash], 300, None, require_metadata=True)
    bad_winner = settlement(yes=5, winner='yes', payout=5, pnl=3)
    bad_winner['winner'] = 'no'
    bad_winner['resolution_yes'] = False
    bad_winner['resolution_no'] = True
    bad_winner['resolution_sha256'] = gate._resolution_sha256(
        'c1', False, True, 'polymarket_clob_markets', end=SETTLE_END)
    bad_winner['resolution_tokens'] = [
        dict(outcome='yes', winner=False), dict(outcome='no', winner=True)]
    with pytest.raises(ValueError, match='payout|winner'):
        gate.replay_risk_at(
            [base, bad_winner], 300, None, require_metadata=True)


def test_replay_rejects_flatten_over_reduction():
    events = [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        dict(ev='flatten', ts=200, cond='c1', leg='yes', size=6,
             price=0.3, avg=0.4, pnl=-0.6, slug=SLUG, end=END),
    ]
    with pytest.raises(ValueError, match='flatten|exceeds'):
        gate.replay_risk_at(events, 300, None, require_metadata=True)


def test_collect_metrics_rejects_unknown_post_cutoff_event(tmp_path):
    since = 50
    (tmp_path / 'state.json').write_text(json.dumps(formal_state(since)))
    write_ledger(tmp_path, [
        purchase(ts=100),
        dict(ev='unknown', ts=300, cond='c1', slug=SLUG, end=END),
    ])
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='unknown ev'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_completed_formal_window_rejects_post_deadline_rows(tmp_path):
    since = 50
    deadline = 1000
    (tmp_path / 'state.json').write_text(json.dumps(formal_state(since)))
    write_ledger(tmp_path, [
        purchase(ts=deadline + 1),
    ])
    hb = heartbeat(tmp_path, since, deadline)
    with pytest.raises(ValueError, match='deadline|post-deadline'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=deadline, deadline=deadline,
            cap=500, heartbeat_path=str(hb), max_gap_seconds=1000,
            hard_limits=hard_limits())


def test_replay_accepts_zero_payout_for_losing_settlement():
    events = [
        purchase(ts=100, leg='yes', size=5, price=0.4, end=SETTLE_END),
        settlement(yes=5, winner='no', payout=0, pnl=-2),
    ]
    risk = gate.replay_risk_at(events, 300, None, require_metadata=True)
    assert risk['positions'] == {}


def test_replay_rejects_effectively_zero_purchase_price_or_size():
    with pytest.raises(ValueError, match='price|invalid'):
        gate.replay_risk_at(
            [purchase(price=0.0005)], 200, None, require_metadata=True)
    with pytest.raises(ValueError, match='size|invalid'):
        gate.replay_risk_at(
            [purchase(size=0.0000005)], 200, None, require_metadata=True)


def test_settlement_tolerance_cannot_create_positive_pnl_from_zero_cost():
    base = purchase(ts=100, leg='no', size=5.0, price=0.001)
    lose = settlement(
        ts=200, yes=0.0, no=5.0, winner='yes', payout=0.0000005,
        pnl=0.0000004)
    with pytest.raises(ValueError, match='price|settle|payout|pnl'):
        gate.replay_risk_at(
            [base, lose], 300, None, require_metadata=True)


def test_settlement_requires_raw_clob_provenance_and_consistent_end():
    base = purchase(ts=100, leg='yes', size=5, price=0.4,
                    end=SETTLE_END)
    event = settlement(yes=5, winner='yes', payout=5, pnl=3)
    missing = dict(event)
    del missing['resolution_raw_market']
    with pytest.raises(ValueError, match='raw market'):
        gate.replay_risk_at(
            [base, missing], 300, None, require_metadata=True)
    bad_hash = dict(event)
    bad_hash['resolution_raw_market_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='raw market hash'):
        gate.replay_risk_at(
            [base, bad_hash], 300, None, require_metadata=True)
    bad_end = dict(event)
    bad_end['end'] = '1970-01-01T00:01:41Z'
    with pytest.raises(ValueError, match='end|resolution hash'):
        gate.replay_risk_at(
            [base, bad_end], 300, None, require_metadata=True)


def test_same_second_settlement_cannot_hide_fresh_yes():
    yes = purchase(ts=100, leg='yes', size=5, price=0.4,
                   end=SETTLE_END)
    settle = settlement(ts=100, yes=5, winner='yes', payout=5, pnl=3)
    risk = gate.replay_risk_at(
        [yes, settle], 200, None, require_metadata=True)
    assert risk['fresh_yes_initiations'] == 1
    assert risk['positions'] == {}


def test_same_second_reduction_before_fill_is_reordered_only_when_needed():
    events = [
        dict(ev='merge', ts=100, cond='c1', size=5, gain=0.5,
             slug=SLUG, end=END),
        purchase(ts=100, leg='yes', size=5, price=0.4),
        purchase(ts=100, leg='no', size=5, price=0.5),
    ]
    risk = gate.replay_risk_at(
        events, 200, None, require_metadata=True)
    assert risk['positions'] == {}


def test_completed_window_never_returns_wait_for_age_rounding():
    assert not gate.target_verdict(metrics(
        age_days=29.999999999, window_complete=True)).startswith('WAIT')
    thresholds = gate_thresholds()
    thresholds['min_age_days'] = 30.1
    verdict = gate.target_verdict(
        metrics(age_days=30.0, window_complete=True), thresholds=thresholds)
    assert verdict.startswith('FAIL:age')


def test_same_timestamp_events_use_stable_ledger_order():
    events = [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        purchase(ts=100, leg='no', size=5, price=0.5),
        dict(ev='merge', ts=100, cond='c1', size=5, gain=0.5,
             slug=SLUG, end=END),
    ]
    ordered = gate._ledger_events_until(
        events, 100, require_metadata=True)
    assert [event['ev'] for event in ordered] == ['fill', 'fill', 'merge']


def test_complete_purchases_count_as_fills_and_pair_completions(tmp_path):
    since = 50
    state = formal_state(since)
    state['positions']['c1'] = _position_row(
        yes=5.0, no=5.0, yes_cost=2.0, no_cost=2.5)
    state['cash'] = -4.5
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        purchase(ev='complete', ts=150, leg='no', size=5, price=0.5),
    ])
    hb = heartbeat(tmp_path, since, 250)
    out = gate.collect_metrics(
        str(tmp_path), since=since, now=250, deadline=1000, cap=500,
        heartbeat_path=str(hb), max_gap_seconds=1000)
    assert out['fills'] == 2
    assert out['buy'] == pytest.approx(4.5)
    assert out['buy_sh'] == 10
    assert out['pair_completion'] == 1.0
    assert out['fills_semantics'] == 'purchases_including_complete_v1'
    assert out['markout_denominator_semantics'] == 'unique_purchases_v1'


def test_duplicate_purchase_rows_use_one_metric_and_markout_denominator(tmp_path):
    since = 50
    state = formal_state(since)
    state['positions']['c1'] = _position_row(yes=5.0, yes_cost=2.0)
    state['cash'] = -2.0
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    first = purchase(ts=100)
    near_duplicate = dict(first, q_bid=0.123)
    write_ledger(tmp_path, [first, near_duplicate])
    hb = heartbeat(tmp_path, since, 250)
    out = gate.collect_metrics(
        str(tmp_path), since=since, now=250, deadline=1000, cap=500,
        heartbeat_path=str(hb), max_gap_seconds=1000)
    assert out['selected_purchases'] == 2
    assert out['unique_purchases'] == 1
    assert out['fills'] == 1
    assert out['markout_purchases'] == 1


def test_duplicate_purchase_identity_ignores_booking_ts_when_print_ts_exists(
        tmp_path):
    since = 1
    state = formal_state(since)
    state['positions']['c1'] = _position_row(
        yes=499.0, yes_cost=199.6)
    state['cash'] = -199.6
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    events = []
    for print_ts in range(1, 500):
        if print_ts == 50:
            continue
        event = purchase(ts=500, leg='yes', size=1.0, price=0.4)
        event['print_ts'] = print_ts
        events.append(event)
    duplicate_a = purchase(ts=60, leg='yes', size=1.0, price=0.4)
    duplicate_b = purchase(ts=70, leg='yes', size=1.0, price=0.4)
    duplicate_a['print_ts'] = duplicate_b['print_ts'] = 50
    events.extend([duplicate_a, duplicate_b])
    write_ledger(tmp_path, events)
    hb = heartbeat(tmp_path, since, 600)

    out = gate.collect_metrics(
        str(tmp_path), since=since, now=600, deadline=2000, cap=500,
        heartbeat_path=str(hb), max_gap_seconds=1000)

    assert out['selected_purchases'] == 500
    assert out['unique_purchases'] == 499
    assert out['markout_purchases'] == 499
    assert out['fills'] == 499
    assert out['buy'] == pytest.approx(199.6)
    assert out['buy_sh'] == pytest.approx(499.0)
    assert 'fills' in gate.target_verdict(metrics(fills=out['fills']))


def test_duplicate_pair_metrics_use_economic_identity_not_booking_ts():
    events = [
        purchase(ts=60, cond='c1', leg='yes', size=5.0, price=0.4),
        purchase(ts=61, cond='c1', leg='no', size=5.0, price=0.5),
        purchase(ts=60, cond='c2', leg='no', size=5.0, price=0.5),
        purchase(ts=70, cond='c2', leg='no', size=5.0, price=0.5),
    ]
    events[-2]['print_ts'] = events[-1]['print_ts'] = 50
    stats = gate.pair_completion_stats(gate._dedupe_events(events))
    assert stats['conditions'] == 2
    assert stats['paired_conditions'] == 1
    assert stats['pair_completion'] == pytest.approx(0.5)


def test_distinct_print_ts_purchases_remain_distinct():
    first = purchase(ts=100, leg='yes', size=5.0, price=0.4)
    second = dict(first)
    first['print_ts'] = 90
    second['print_ts'] = 91
    assert len(gate._dedupe_events([first, second])) == 2
    selected, unique = gate._purchase_event_counts(
        [first, second], since=50, cutoff=200)
    assert selected == 2
    assert unique == 2


def test_near_duplicate_purchase_identity_ignores_quote_provenance():
    first = purchase(ts=100)
    near_duplicate = dict(
        first, q_bid=0.123, sleeves=['q'], sleeve_alloc={'q': 1.0})
    numeric_duplicate = dict(first, price='0.4', size=5)
    selected, unique = gate._purchase_event_counts(
        [first, near_duplicate, numeric_duplicate], since=50, cutoff=200)
    assert selected == 3
    assert unique == 1


def test_purchase_identity_keeps_different_wallets_and_intervals_separate():
    first = purchase(ts=100)
    different_wallet = dict(first, wallet='other')
    different_interval = dict(first, t0=99)
    _, unique = gate._purchase_event_counts(
        [first, different_wallet, different_interval], since=50, cutoff=200)
    assert unique == 3


def test_as_of_before_since_does_not_replay_future_opening_events(tmp_path):
    since = 100
    state = formal_state(since)
    state['positions']['c1'] = _position_row(yes=5.0, yes_cost=2.0)
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [
        purchase(ts=20, size=5, price=0.4),
        purchase(ts=75, size=5, price=0.4),
    ])
    hb = heartbeat(tmp_path, since, since)
    out = gate.collect_metrics(
        str(tmp_path), since=since, now=50, deadline=200, cap=500,
        heartbeat_path=str(hb), max_gap_seconds=1000,
        require_fresh_start=False)
    assert out['opening_shares'] == 5
    assert out['opening_cost'] == pytest.approx(2.0)
    assert out['fills'] == 0


def test_formal_collect_rejects_self_declared_city_metadata(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    event = purchase(ts=100)
    event['slug'] = 'highest-temperature-in-y-on-october-13-2026-20c'
    write_ledger(tmp_path, [event])
    hb = heartbeat(tmp_path, since, 250)

    with pytest.raises(ValueError, match='metadata|slug|city'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_formal_collect_rejects_fabricated_future_end_for_coverage(tmp_path):
    since = 50
    state = formal_state(since)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    event = purchase(ts=100, end='2099-01-01T00:00:00Z')
    write_ledger(tmp_path, [event])
    hb = heartbeat(tmp_path, since, 250)

    with pytest.raises(ValueError, match='metadata|end'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_formal_collect_requires_authoritative_state_metadata(tmp_path):
    since = 50
    state = formal_state(since)
    state.pop('_books_last')
    state.pop('_end')
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    hb = heartbeat(tmp_path, since, 250)

    with pytest.raises(ValueError, match='state metadata|missing slug|missing end'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_formal_collect_rejects_conflicting_authoritative_metadata(tmp_path):
    since = 50
    state = formal_state(since)
    state['_books_last']['c1']['end'] = '2026-10-14T00:00:00Z'
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    hb = heartbeat(tmp_path, since, 250)

    with pytest.raises(ValueError, match='conflict|metadata|end'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def test_formal_risk_binds_event_metadata_to_authoritative_state(tmp_path):
    since = 50
    state = formal_state(since)
    state['_books_last']['c1']['slug'] = (
        'highest-temperature-in-y-on-october-13-2026-20c')
    state['_end']['c1'] = '2026-10-14T00:00:00Z'
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [purchase(ts=100)])
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='metadata|slug|end'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000)


def markout_artifact(tmp_path, events, *, since=100, cutoff=200,
                     selected=3, unique=2, n600=2, n3600=2,
                     horizons=(600, 3600), slack=600):
    events_path = write_ledger(tmp_path, events)
    sha = hashlib.sha256(events_path.read_bytes()).hexdigest()
    books_path = tmp_path / 'books.jsonl'
    empty_books_path = tmp_path / 'books_empty.jsonl'
    purchase_events = [
        event for event in gate._dedupe_events(events)
        if event.get('ev') in gate.PURCHASE_EVS
        and since <= float(event['ts']) <= cutoff]
    book_times = set()
    for event in purchase_events:
        base = float(event.get('print_ts', event['ts']))
        for offset in (0, 600, 3600):
            if base + offset <= cutoff + max(horizons) + slack:
                book_times.add(base + offset)
    book_lines = []
    for ts in sorted(book_times):
        for cond in sorted({event['cond'] for event in purchase_events}):
            book_lines.append(json.dumps(dict(
                cond=cond, ts=ts, yes_bid=0.4, yes_ask=0.4,
                no_bid=0.4, no_ask=0.4)))
    books_path.write_text(''.join(line + '\n' for line in book_lines))
    empty_books_path.write_text('')
    empty_sha = hashlib.sha256(b'').hexdigest()
    book_tape = dict(
        path=str(books_path), exists=True, size=books_path.stat().st_size,
        sha256=hashlib.sha256(books_path.read_bytes()).hexdigest())
    empty_books = dict(
        path=str(empty_books_path), exists=True, size=0, sha256=empty_sha)
    idx = adverse.load_mid_index(
        {event['cond'] for event in purchase_events},
        books_path=str(books_path), empty_path=str(empty_books_path),
        until=cutoff, max_horizon=max(horizons), slack=slack)
    markout_rows = adverse.fill_drifts(
        purchase_events, idx, horizons=horizons, city_map={},
        since=since, until=cutoff, slack=slack)
    overall = adverse.overall_summary(markout_rows, horizons=horizons)
    for horizon, n in (('600', n600), ('3600', n3600)):
        if horizon in overall:
            overall[horizon]['n'] = n
    observed = [ts for values in idx.values() for ts, _mid in values]
    max_observed = max(observed, default=None)
    source = dict(
        sha256=sha, path=str(events_path), size=events_path.stat().st_size,
        selected_purchases=selected, unique_purchases=unique,
    )
    provenance = dict(
        generator='scripts/adverse_selection.py', since=since, until=cutoff,
        horizons=list(horizons), slack_seconds=slack,
        observation_cap=cutoff + max(horizons) + slack,
        max_observed_ts=max_observed,
        source_events_sha256=sha, source_events_path=str(events_path),
        source_events_size=events_path.stat().st_size,
        selected_purchases=selected, unique_purchases=unique,
        book_tape=book_tape, empty_books=empty_books,
    )
    payload = dict(
        schema_version=1, since=since, until=cutoff, purchases=unique,
        overall=overall,
        by_city=adverse.by_city(markout_rows, max(horizons)),
        source_events=source, provenance=provenance,
    )
    path = tmp_path / 'markout.json'
    path.write_text(json.dumps(payload))
    return path, sha, events_path


def markout_code_hashes():
    return {
        relative: hashlib.sha256(
            (Path(gate.REPO_ROOT) / relative).read_bytes()).hexdigest()
        for relative in (
            'scripts/adverse_selection.py',
            'scripts/book_tape.py',
            'scripts/pmlib.py',
        )
    }


def empty_markout_artifact(tmp_path, *, since, cutoff, books_path,
                           empty_books_path, horizons=(600, 3600), slack=600,
                           include_manifests=True):
    """Create a valid zero-purchase markout bound to the given empty tapes."""
    books_path = Path(books_path)
    empty_books_path = Path(empty_books_path)
    books_path.write_bytes(b'')
    empty_books_path.write_bytes(b'')
    events_path = tmp_path / 'events.jsonl'
    sha = hashlib.sha256(events_path.read_bytes()).hexdigest()
    book_tape = dict(
        path=str(books_path), exists=True, size=0,
        sha256=hashlib.sha256(b'').hexdigest())
    empty_books = dict(
        path=str(empty_books_path), exists=True, size=0,
        sha256=hashlib.sha256(b'').hexdigest())
    provenance = {
        'generator': 'scripts/adverse_selection.py', 'since': since,
        'until': cutoff, 'horizons': list(horizons),
        'slack_seconds': slack,
        'observation_cap': cutoff + max(horizons) + slack,
        'max_observed_ts': None, 'source_events_sha256': sha,
        'source_events_path': str(events_path),
        'source_events_size': events_path.stat().st_size,
        'selected_purchases': 0, 'unique_purchases': 0,
    }
    if include_manifests:
        provenance.update(book_tape=book_tape, empty_books=empty_books)
    source = dict(
        sha256=sha, path=str(events_path),
        size=events_path.stat().st_size, selected_purchases=0,
        unique_purchases=0)
    empty_horizons = {
        str(horizon): dict(
            n=0, mean_drift=0.0, median_drift=0.0, pickoff_frac=0.0)
        for horizon in horizons}
    payload = dict(
        schema_version=1, since=since, until=cutoff, purchases=0,
        overall=empty_horizons,
        by_city={}, source_events=source, provenance=provenance)
    path = tmp_path / 'markout.json'
    path.write_text(json.dumps(payload))
    return path


def test_load_markout_verifies_source_hash_window_and_unique_counts(tmp_path):
    events = [
        purchase(ts=100, leg='yes'),
        purchase(ts=100, leg='yes'),
        purchase(ev='complete', ts=150, leg='no'),
        purchase(ts=300, leg='no'),
    ]
    path, sha, events_path = markout_artifact(tmp_path, events)
    out = gate.load_markout(
        str(path), since=100, cutoff=200, source_events_sha256=sha,
        selected_purchases=3, unique_purchases=2, purchase_events=events,
        expected_horizons=(600, 3600), expected_slack=600)
    assert out['markout_10m_n'] == 2
    assert out['markout_1h_n'] == 2
    assert out['markout_purchases'] == 2
    assert out['markout_selected_purchases'] == 3
    assert out['markout_source_events_sha256'] == sha


def test_load_markout_rejects_selected_purchase_with_pre_study_print(tmp_path):
    event = purchase(ts=2000)
    event['print_ts'] = 100
    path, sha, _events_path = markout_artifact(
        tmp_path, [event], since=2000, cutoff=3000,
        selected=1, unique=1, n600=1, n3600=1)
    with pytest.raises(ValueError, match='print_ts.*since|pre-study'):
        gate.load_markout(
            str(path), since=2000, cutoff=3000,
            source_events_sha256=sha, selected_purchases=1,
            unique_purchases=1, purchase_events=[event],
            expected_horizons=(600, 3600), expected_slack=600)


@pytest.mark.parametrize('field,value,match', [
    ('since', 99, 'since'),
    ('until', 201, 'cutoff|until'),
    ('selected', 2, 'selected'),
    ('unique', 1, 'unique'),
    ('n600', 3, 'purchase|overcount'),
    ('horizons', (600,), 'horizon'),
    ('slack', 300, 'slack'),
])
def test_load_markout_rejects_unbound_or_overcounted_evidence(
        tmp_path, field, value, match):
    events = [
        purchase(ts=100, leg='yes'),
        purchase(ts=100, leg='yes'),
        purchase(ev='complete', ts=150, leg='no'),
        purchase(ts=300, leg='no'),
    ]
    kwargs = dict(since=100, cutoff=200, selected=3, unique=2,
                  n600=2, n3600=2, horizons=(600, 3600), slack=600)
    key = {'until': 'cutoff'}.get(field, field)
    kwargs[key] = value
    path, sha, _events_path = markout_artifact(tmp_path, events, **kwargs)
    with pytest.raises(ValueError, match=match):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=3, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_rejects_source_hash_mismatch(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, _sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    with pytest.raises(ValueError, match='hash'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256='0' * 64,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_rejects_nonfinite_numeric_provenance(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    payload['since'] = 'nan'
    payload['provenance']['slack_seconds'] = 'nan'
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='finite|since|slack'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_rejects_impossible_median_drift(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    payload['overall']['600']['median_drift'] = 1e9
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='median|drift|range'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_requires_observation_timestamp_when_samples_exist(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    payload['provenance']['max_observed_ts'] = None
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='max_observed|observation'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_recomputes_and_rejects_forged_in_range_median(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    payload['overall']['600']['median_drift'] = 0.99
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='recompute|median'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_ignores_poisoned_adverse_selection_module(
        tmp_path, monkeypatch):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    def fail_if_live_module_is_used(*args, **kwargs):
        raise AssertionError('poisoned adverse_selection module was imported')

    for module_name in ('adverse_selection', 'book_tape', 'pmlib'):
        poisoned = types.ModuleType(module_name)
        for name in ('file_signature', 'load_mid_index', 'fill_drifts',
                     'overall_summary', 'iter_rows', 'iter_jsonl'):
            setattr(poisoned, name, fail_if_live_module_is_used)
        monkeypatch.setitem(sys.modules, module_name, poisoned)

    out = gate.load_markout(
        str(path), since=100, cutoff=200, source_events_sha256=sha,
        selected_purchases=2, unique_purchases=2, purchase_events=events,
        expected_horizons=(600, 3600), expected_slack=600)
    assert out['markout_adverse_selection_sha256'] == hashlib.sha256(
        (Path(gate.REPO_ROOT) / 'scripts/adverse_selection.py').read_bytes()
    ).hexdigest()


def test_load_markout_rejects_wrong_adverse_source_hash_with_poisoned_module(
        tmp_path, monkeypatch):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    code_hashes = markout_code_hashes()
    code_hashes['scripts/adverse_selection.py'] = '0' * 64
    poisoned = types.ModuleType('adverse_selection')
    poisoned.load_mid_index = lambda *args, **kwargs: pytest.fail(
        'poisoned adverse_selection module was imported')
    monkeypatch.setitem(sys.modules, 'adverse_selection', poisoned)

    with pytest.raises(ValueError, match='adverse|source|hash|code'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600,
            expected_code_sha256=code_hashes)


def test_load_markout_rejects_transient_adverse_source_swap(
        tmp_path, monkeypatch):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    code_hashes = markout_code_hashes()
    source_path = Path(gate.REPO_ROOT) / 'scripts/adverse_selection.py'
    source_a = source_path.read_bytes()
    source_b = source_a + b'\n# transient forged adverse source\n'
    source_stat = source_path.stat()
    real_read = gate._read_bytes_once
    swapped = False

    def read_with_swap(read_path, label):
        nonlocal swapped
        if (not swapped
                and os.path.realpath(read_path) == os.path.realpath(source_path)):
            swapped = True
            source_path.write_bytes(source_b)
            try:
                return real_read(read_path, label)
            finally:
                source_path.write_bytes(source_a)
                os.utime(source_path, ns=(
                    source_stat.st_atime_ns, source_stat.st_mtime_ns))
        return real_read(read_path, label)

    monkeypatch.setattr(gate, '_read_bytes_once', read_with_swap)
    with pytest.raises(ValueError, match='adverse|source|hash|code'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600,
            expected_code_sha256=code_hashes)


def test_load_markout_rejects_poisoned_statistics_module(tmp_path, monkeypatch):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    for horizon in ('600', '3600'):
        payload['overall'][horizon]['mean_drift'] = 0.1
        payload['overall'][horizon]['median_drift'] = 0.1
    path.write_text(json.dumps(payload))
    poisoned = types.ModuleType('statistics')
    poisoned.mean = lambda values: 0.1
    poisoned.median = lambda values: 0.1
    monkeypatch.setitem(sys.modules, 'statistics', poisoned)

    with pytest.raises(ValueError, match='mean|median|recompute'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600,
            expected_code_sha256=markout_code_hashes())


def test_gate_isolates_carry_gate_and_pmlib_from_sys_modules():
    scripts_dir = Path(gate.REPO_ROOT) / 'scripts'
    code = f'''
import sys, types
fake_carry = types.ModuleType("carry_gate")
fake_carry.__file__ = "<preloaded-poison-carry>"
fake_carry.epoch_iso = lambda value: 1.0
fake_pmlib = types.ModuleType("pmlib")
fake_pmlib.__file__ = "<preloaded-poison-pmlib>"
sys.modules["carry_gate"] = fake_carry
sys.modules["pmlib"] = fake_pmlib
sys.path.insert(0, {str(scripts_dir)!r})
import target_replication_gate as gate
assert gate.carry_gate is not fake_carry
assert gate.carry_gate.pmlib is not fake_pmlib
assert gate.carry_gate.__file__ == {str(scripts_dir / "carry_gate.py")!r}
assert gate.carry_gate.epoch_iso("1970-01-01T00:01:40Z") == 100.0
'''
    result = subprocess.run(
        [sys.executable, '-c', code], cwd=gate.REPO_ROOT, text=True,
        capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    assert result.returncode == 0, result.stderr


def test_load_markout_rejects_poisoned_math_mean(tmp_path, monkeypatch):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    for horizon in ('600', '3600'):
        payload['overall'][horizon]['mean_drift'] = 0.1
    path.write_text(json.dumps(payload))
    poisoned = types.ModuleType('math')
    poisoned.isfinite = gate.math.isfinite
    poisoned.fsum = lambda values: 0.1
    monkeypatch.setitem(sys.modules, 'math', poisoned)

    with pytest.raises(ValueError, match='mean|recompute'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600,
            expected_code_sha256=markout_code_hashes())


def test_load_markout_uses_immutable_snapshot_for_transient_book_tape(
        tmp_path, monkeypatch):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    books_path = Path(payload['provenance']['book_tape']['path'])
    books_a = books_path.read_bytes()
    rows = [json.loads(line) for line in books_a.splitlines()]
    for row in rows:
        row['yes_bid'] = row['yes_ask'] = 0.8
        row['no_bid'] = row['no_ask'] = 0.8
    books_b = ''.join(json.dumps(row) + '\n' for row in rows).encode()
    original_load = adverse.load_mid_index

    def transient_load(*args, **kwargs):
        books_path.write_bytes(books_b)
        try:
            return original_load(*args, **kwargs)
        finally:
            books_path.write_bytes(books_a)

    monkeypatch.setattr(adverse, 'load_mid_index', transient_load)
    out = gate.load_markout(
        str(path), since=100, cutoff=200, source_events_sha256=sha,
        selected_purchases=2, unique_purchases=2, purchase_events=events,
        expected_horizons=(600, 3600), expected_slack=600)
    assert out['markout_10m_n'] == 2
    assert out['markout_1h_n'] == 2


def test_load_markout_requires_and_verifies_book_provenance(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    del payload['provenance']['book_tape']
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='book_tape|books|provenance'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)

    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    books_path = payload['provenance']['book_tape']['path']
    with open(books_path, 'ab') as fh:
        fh.write(b'{"cond":"tampered"}\n')
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='hash|book_tape|books'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_collect_metrics_uses_bound_markout_purchase_denominator(tmp_path):
    since = 50
    state = formal_state(since)
    state['positions']['c1'] = _position_row(
        yes=5.0, no=5.0, yes_cost=2.0, no_cost=2.5)
    state['cash'] = -4.5
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    events = [
        purchase(ts=100, leg='yes', size=5, price=0.4),
        purchase(ev='complete', ts=150, leg='no', size=5, price=0.5),
    ]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, since=since, cutoff=250,
        selected=2, unique=2, n600=2, n3600=2)
    payload = json.loads(path.read_text())
    hb = heartbeat(tmp_path, since, 250)
    out = gate.collect_metrics(
        str(tmp_path), since=since, now=250, deadline=1000, cap=500,
        markout_path=str(path), heartbeat_path=str(hb),
        max_gap_seconds=1000,
        books_path=payload['provenance']['book_tape']['path'],
        empty_books_path=payload['provenance']['empty_books']['path'])
    assert out['fills'] == 2
    assert out['markout_purchases'] == 2
    assert out['markout_10m_coverage'] == 1.0
    assert out['markout_1h_coverage'] == 1.0
    assert out['source_events_sha256'] == sha


def test_collect_metrics_accepts_duplicate_purchase_rows_with_bound_markout(tmp_path):
    since = 50
    state = formal_state(since)
    state['positions']['c1'] = _position_row(yes=5.0, yes_cost=2.0)
    state['cash'] = -2.0
    _set_quote_position_peaks(state)
    (tmp_path / 'state.json').write_text(json.dumps(state))
    first = purchase(ts=100)
    near_duplicate = dict(first, ts=101, q_bid=0.123)
    events = [first, near_duplicate]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, since=since, cutoff=250,
        selected=2, unique=1, n600=1, n3600=1)
    payload = json.loads(path.read_text())
    hb = heartbeat(tmp_path, since, 250)

    out = gate.collect_metrics(
        str(tmp_path), since=since, now=250, deadline=1000, cap=500,
        markout_path=str(path), heartbeat_path=str(hb),
        max_gap_seconds=1000,
        books_path=payload['provenance']['book_tape']['path'],
        empty_books_path=payload['provenance']['empty_books']['path'])

    assert out['selected_purchases'] == 2
    assert out['unique_purchases'] == 1
    assert out['markout_selected_purchases'] == 2
    assert out['markout_purchases'] == 1
    assert out['source_events_sha256'] == sha


def test_terminal_marker_lock_allows_only_one_concurrent_writer(tmp_path):
    barrier = threading.Barrier(8)
    errors = []

    def worker(index):
        barrier.wait()
        try:
            gate._write_fail_marker_atomic_for_test(
                str(tmp_path), 'arm',
                str(tmp_path / f'report-{index}.json'), 0.0, {})
        except Exception as exc:
            errors.append(type(exc).__name__)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    markers = [name for name in os.listdir(tmp_path)
               if name.endswith(('.pass', '.fail'))]
    assert len(markers) == 1, markers
    assert len(errors) == 7, errors


def test_terminal_marker_lock_works_across_processes(tmp_path):
    code = (
        "import os,sys;sys.path.insert(0,os.path.abspath('scripts'));"
        "import target_replication_gate as g;"
        "g._write_fail_marker_atomic_for_test("
        "sys.argv[1],'arm',sys.argv[2],0.0,{})")
    procs = []
    for index in range(12):
        procs.append(subprocess.Popen(
            [sys.executable, '-B', '-c', code, str(tmp_path),
             str(tmp_path / f'report-{index}.json')],
            cwd=os.getcwd(), stdout=subprocess.PIPE, stderr=subprocess.PIPE))
    for proc in procs:
        proc.communicate(timeout=20)
    markers = [name for name in os.listdir(tmp_path)
               if name.endswith(('.pass', '.fail'))]
    assert len(markers) == 1, markers
    assert sum(proc.returncode == 0 for proc in procs) == 1


def target_arm_config():
    q_sleeve = {
        'allow_single_leg_init': True, 'min_yes_mid': 1.0,
        'max_exposure': 500.0, 'max_event_exposure': 20.0,
        'max_residual_exposure': 100.0, 'max_quotes': 200,
        'pair_complete_at_cap': True, 'pair_complete_min_edge': 0.0,
    }
    low_sleeve = {
        'allow_single_leg_init': True, 'min_yes_mid': 1.0,
        'max_exposure': 500.0, 'max_event_exposure': 20.0,
        'max_residual_exposure': 100.0, 'max_quotes': 200,
        'pair_complete_at_cap': True, 'pair_complete_min_edge': 0.0,
    }
    return {
        'config_version': 2, 'exposure': 500.0, 'max_event': 20.0,
        'max_city': 100.0, 'max_residual': 100.0, 'max_quotes': 200,
        'queue_mult': 2.0, 'sleeve_priority': 'low-q',
        'cycle': 30, 'book_keep': 300.0, 'settle_fetch_cycles': 10,
        'weather_gate': False,
        'q_base_size': 5.0, 'q_fav_size': 5.0, 'q_fav_size_min': 0.80,
        'q_premium_size': 67.0, 'q_premium_size_min': 0.90,
        'q_tail_size': 0.0, 'q_tail_size_min': 0.0,
        'q_min_leg': 0.80, 'q_max_leg': 0.90,
        'q_min_hours': 24.0, 'q_max_hours': 48.0, 'q_improve': 0,
        'low_size': 5.0, 'low_min_edge': 0.005,
        'low_min_leg': 0.50, 'low_max_leg': 0.70,
        'low_min_hours': 24.0, 'low_max_hours': 48.0, 'low_improve': 0,
        'low_pair_at_cap': True, 'low_pair_min_edge': 0.0,
        'combined': {'min_edge': 0.0, 'max_exposure': 500.0,
                     'max_event_exposure': 20.0,
                     'max_residual_exposure': 100.0,
                     'max_quotes': 200},
        'books_file': 'data/tape/books.jsonl',
        'empty_books_file': 'data/tape/books_empty.jsonl',
        'prints_files': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
        'q': q_sleeve, 'low': low_sleeve,
        'yes': {'enabled': False},
    }


def target_arm_argv(state_name):
    return [
        'python3', 'scripts/combined_shadow.py', '--state-dir',
        f'data/{state_name}',
        '--max-exposure', '500', '--max-event', '20', '--max-city', '100',
        '--max-residual', '100', '--max-quotes', '200',
        '--books-file', 'data/tape/books.jsonl',
        '--prints-files', 'data/tape/gt.jsonl,data/tape/trades.jsonl',
        '--combined-min-edge', '0',
        '--q-base-size', '5', '--q-fav-size', '5', '--q-fav-size-min', '0.8',
        '--q-tail-size', '0', '--q-tail-size-min', '0',
        '--q-premium-size', '67', '--q-premium-size-min', '0.9',
        '--q-max-leg', '0.9', '--q-min-leg', '0.8',
        '--q-min-hours', '24', '--q-max-hours', '48',
        '--q-single-leg', '--q-no-only', '--q-pair-at-cap',
        '--q-pair-min-edge', '0',
        '--low-size', '5', '--low-min-edge', '0.005',
        '--low-min-leg', '0.5', '--low-max-leg', '0.7',
        '--low-single-leg', '--low-no-only', '--low-pair-at-cap',
        '--low-pair-min-edge', '0',
        '--sleeve-priority', 'low-q', '--queue-mult', '2',
        '--settle-fetch-cycles', '10', '--no-weather-gate',
        '--empty-books-file', 'data/tape/books_empty.jsonl',
    ]


def remove_argv_option(argv, option):
    out = list(argv)
    index = out.index(option)
    del out[index]
    if option not in {
            '--q-single-leg', '--q-no-only', '--q-pair-at-cap',
            '--low-single-leg', '--low-no-only', '--low-pair-at-cap',
            '--no-weather-gate'}:
        del out[index]
    return out


def prereg_with_evaluation(tmp_path, gate_path, since, deadline, **overrides):
    started_utc = overrides.pop('_started_utc', since)
    config = overrides.pop('config', None)
    if config is None:
        config = target_arm_config()
    (tmp_path / 'state.json').write_text(json.dumps({'config': config}))
    code_sha256 = {
        path: gate.file_sha256(path)
        for path in gate.REQUIRED_PREREG_CODE
    }
    since_epoch = gate.carry_gate.epoch_iso(since)
    preregistered_at = overrides.pop(
        'preregistered_at', iso_utc(since_epoch - 60))
    default_start_path = start_record_path(tmp_path)
    prereg = dict(
        name=tmp_path.name, since=since, deadline=deadline,
        preregistered_at=preregistered_at,
        start_record=str(default_start_path),
        config=config,
        gate_sha256=gate.file_sha256(str(gate_path)),
        state_config_sha256=gate.config_sha256(config),
        code_sha256=code_sha256,
        argv=target_arm_argv(tmp_path.name),
        hard_limits=hard_limits(),
        gate_thresholds=gate_thresholds(),
        window_days=30.0,
        status='ACTIVE',
        heartbeat_path='data/forward_h12/heartbeats/test.jsonl',
        quote_audit_path='data/forward_h12/heartbeats/test-quote-audit.jsonl',
        quote_audit_genesis_sha256=gate.QUOTE_AUDIT_GENESIS_SHA256,
        cap=500.0, settle_lag_hours=72.0, max_gap_seconds=300.0,
        min_markout_coverage=0.80,
        markout_since=since, markout_until=deadline,
        markout_horizons=[600, 3600], markout_slack_seconds=600,
    )
    prereg.update(overrides)
    if 'argv_shell' not in overrides:
        prereg['argv_shell'] = shlex.join(prereg['argv'])
    path = tmp_path / 'prereg.json'
    path.write_text(json.dumps(prereg))
    declared_start = Path(prereg['start_record'])
    if not declared_start.is_absolute():
        declared_start = tmp_path / declared_start
    write_start_record(
        declared_start, path, prereg['name'], since, deadline, tmp_path,
        started_utc=started_utc, preregistered_at=preregistered_at)
    timestamp_before_since(path, since_epoch, offset=60)
    timestamp_before_since(declared_start, since_epoch, offset=30)
    return path


def evaluation_args():
    return dict(
        cap=500.0, settle_lag_hours=72.0, max_gap_seconds=300.0,
        min_markout_coverage=0.80,
        heartbeat_path='data/forward_h12/heartbeats/test.jsonl',
        quote_audit_path='data/forward_h12/heartbeats/test-quote-audit.jsonl',
        hard_limits=hard_limits(), gate_thresholds=gate_thresholds(),
        markout_since='2026-10-30T00:00:00Z',
        markout_until='2026-11-29T00:00:00Z',
        markout_horizons=[600, 3600], markout_slack_seconds=600,
    )


def test_verify_prereg_binds_all_evaluation_inputs(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    got = verify_prereg_for_test(
        str(prereg), str(tmp_path), since, deadline,
        gate_path=str(gate_path), evaluation=evaluation_args())
    assert got['cap'] == 500.0
    start_path = Path(got['start_record_path'])
    assert start_path.is_file()
    assert got['start_record_sha256'] == hashlib.sha256(
        start_path.read_bytes()).hexdigest()


def test_verify_prereg_rejects_missing_start_record(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    payload = json.loads(prereg.read_text())
    del payload['start_record']
    rewrite_json_preserving_mtime(prereg, payload)

    with pytest.raises(ValueError, match='start record|start_record'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_post_hoc_preregistered_at(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    since_epoch = gate.carry_gate.epoch_iso(since)
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline,
        preregistered_at=iso_utc(since_epoch + 60))

    with pytest.raises(ValueError, match='preregistered_at|before.*since'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_post_hoc_start_time(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    since_epoch = gate.carry_gate.epoch_iso(since)
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline,
        _started_utc=iso_utc(since_epoch + 60))

    with pytest.raises(ValueError, match='started_utc|start time|before.*since'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


@pytest.mark.parametrize('attestation', ['missing', False, 'true'])
def test_verify_prereg_requires_initial_positions_empty_attestation(
        tmp_path, attestation):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    since_epoch = gate.carry_gate.epoch_iso(since)
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    start_path = Path(json.loads(prereg.read_text())['start_record'])
    start = json.loads(start_path.read_text())
    if attestation == 'missing':
        del start['initial_positions_empty']
    else:
        start['initial_positions_empty'] = attestation
    start_path.write_text(json.dumps(start))
    timestamp_before_since(start_path, since_epoch)

    with pytest.raises(ValueError, match='initial_positions_empty|initial positions'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_load_start_record_rejects_wrong_internal_prereg_hash(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg_path = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline)
    prereg = json.loads(prereg_path.read_text())
    start_path = Path(prereg['start_record'])
    start = json.loads(start_path.read_text())
    start['prereg_sha256'] = '0' * 64
    rewrite_json_preserving_mtime(start_path, start)

    with pytest.raises(ValueError, match='prereg.*hash|hash.*prereg'):
        gate._load_start_record(
            str(prereg_path), prereg,
            expected_prereg_sha256=hashlib.sha256(
                prereg_path.read_bytes()).hexdigest())


@pytest.mark.parametrize('path_kind', ['prereg', 'start'])
def test_verify_prereg_rejects_post_since_file_timing(tmp_path, path_kind):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    since_epoch = gate.carry_gate.epoch_iso(since)
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    path = prereg if path_kind == 'prereg' else Path(
        json.loads(prereg.read_text())['start_record'])
    late = since_epoch + 60
    os.utime(path, (late, late))

    with pytest.raises(ValueError, match='file|mtime|before.*since|post-since'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


@pytest.mark.parametrize('field,value,match', [
    ('cap', 8000, 'cap'),
    ('settle_lag_hours', 0, 'settle'),
    ('max_gap_seconds', 86400, 'gap'),
    ('min_markout_coverage', 0, 'markout coverage'),
    ('markout_since', '2026-10-29T00:00:00Z', 'markout since'),
    ('markout_until', '2026-11-30T00:00:00Z', 'markout until'),
    ('markout_horizons', [600], 'markout horizons'),
    ('markout_slack_seconds', 300, 'markout slack'),
    ('quote_audit_path', 'data/forward_h12/heartbeats/other-quote-audit.jsonl',
     'quote audit'),
])
def test_verify_prereg_rejects_evaluation_drift(tmp_path, field, value, match):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    evaluation = evaluation_args()
    evaluation[field] = value
    with pytest.raises(ValueError, match=match):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation)


@pytest.mark.parametrize('field,value,match', [
    ('code_sha256', {'scripts/target_replication_gate.py': '0' * 64}, 'code hash'),
    ('argv', ['python3', 'different.py'], 'argv'),
    ('hard_limits', {'total_exposure_usd': 500.0}, 'hard limit'),
    ('gate_thresholds', {'min_fills': 500}, 'threshold'),
    ('window_days', 29.0, 'window'),
    ('status', 'SUPERSEDED', 'status'),
    ('quote_audit_genesis_sha256', '0' * 64, 'genesis'),
])
def test_verify_prereg_rejects_unbound_metadata(
        tmp_path, field, value, match):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, **{field: value})
    with pytest.raises(ValueError, match=match):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_heartbeat_path_drift(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    evaluation = evaluation_args()
    evaluation['heartbeat_path'] = 'data/forward_h12/heartbeats/other.jsonl'
    with pytest.raises(ValueError, match='heartbeat'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation)


def test_verify_prereg_requires_recognized_arm_entrypoint(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline,
        argv=['python3', 'different.py', '--state-dir',
              f'data/{tmp_path.name}'])
    with pytest.raises(ValueError, match='argv|entrypoint'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())

    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline,
        argv=['python3', 'different.py', 'scripts/shadow.py',
              '--state-dir', f'data/{tmp_path.name}'])
    with pytest.raises(ValueError, match='argv|entrypoint'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_requires_all_arm_dependency_hashes(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    payload = json.loads(prereg.read_text())
    del payload['code_sha256']['scripts/combined_shadow.py']
    prereg.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='code hash|incomplete'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_unregistered_state_location(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    with pytest.raises(ValueError, match='state directory|preregistered data'):
        gate.verify_prereg(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_binds_argv_risk_limits_and_shell(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name)
    argv[argv.index('--max-exposure') + 1] = '999999'
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)
    with pytest.raises(ValueError, match='max exposure|hard limit'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv_shell='python3 altered.py')
    with pytest.raises(ValueError, match='argv_shell|argv'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


@pytest.mark.parametrize('option', [
    '--max-exposure', '--max-event', '--max-city', '--max-residual',
    '--max-quotes',
])
def test_verify_prereg_requires_every_hard_cap_argv(tmp_path, option):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = remove_argv_option(target_arm_argv(tmp_path.name), option)
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match=option):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


@pytest.mark.parametrize('option', [
    '--q-max-leg', '--q-pair-min-edge', '--low-size',
    '--no-weather-gate',
])
def test_verify_prereg_requires_nondefault_sleeve_overrides(tmp_path, option):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = remove_argv_option(target_arm_argv(tmp_path.name), option)
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match=option):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_accepts_q_size_alias_for_base_and_fav(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = remove_argv_option(target_arm_argv(tmp_path.name), '--q-base-size')
    argv = remove_argv_option(argv, '--q-fav-size')
    argv.extend(['--q-size', '5'])
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    got = verify_prereg_for_test(
        str(prereg), str(tmp_path), since, deadline,
        gate_path=str(gate_path), evaluation=evaluation_args())

    assert got['name'] == tmp_path.name


def test_verify_prereg_accepts_q_size_with_explicit_fav_override(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    config = target_arm_config()
    config['q_fav_size'] = 7.0
    argv = remove_argv_option(target_arm_argv(tmp_path.name), '--q-base-size')
    argv[argv.index('--q-fav-size') + 1] = '7'
    argv.extend(['--q-size', '5'])
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv, config=config)

    got = verify_prereg_for_test(
        str(prereg), str(tmp_path), since, deadline,
        gate_path=str(gate_path), evaluation=evaluation_args())

    assert got['config']['q_fav_size'] == 7.0


def test_verify_prereg_requires_empty_books_binding(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = remove_argv_option(
        target_arm_argv(tmp_path.name), '--empty-books-file')
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match='empty-books-file'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_unknown_risk_argv(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name) + ['--max-exposur', '999']
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match='unknown|max-exposur'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_conflicting_q_size_alias(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name) + ['--q-size', '6']
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match='q-size|q_base_size|q_fav_size'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_duplicate_risk_argv(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name) + ['--max-event=20']
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match='max-event.*more than once|duplicate'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_trailing_value_after_boolean_risk_argv(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name)
    argv.insert(argv.index('--q-single-leg') + 1, 'false')
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match='q-single-leg.*ambiguous|trailing'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_rejects_inline_boolean_risk_argv(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name)
    argv[argv.index('--q-single-leg')] = '--q-single-leg=false'
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)

    with pytest.raises(ValueError, match='q-single-leg.*boolean|ambiguous'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


@pytest.mark.parametrize('option,value', [
    ('--max-event', '999'),
    ('--max-city', '999'),
    ('--max-residual', '999'),
    ('--low-size', '999'),
    ('--queue-mult', '99'),
])
def test_verify_prereg_binds_every_risk_argv_field(
        tmp_path, option, value):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    argv = target_arm_argv(tmp_path.name)
    argv[argv.index(option) + 1] = value
    prereg = prereg_with_evaluation(
        tmp_path, gate_path, since, deadline, argv=argv)
    with pytest.raises(ValueError, match='argv|config|hard limit'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_verify_prereg_requires_evaluation_inputs(tmp_path):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    with pytest.raises(ValueError, match='evaluation'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path))


def test_resolution_cache_preserves_raw_clob_provenance(tmp_path, monkeypatch):
    pmlib = gate.carry_gate.pmlib
    cache_path = tmp_path / 'settled_cache.json'
    monkeypatch.setattr(pmlib, '_RESOLVED_CACHE', str(cache_path))
    cond = '0x' + 'a' * 64
    raw = dict(
        conditionId=cond, closed=True, endDate=SETTLE_END,
        tokens=[dict(outcome='Yes', winner=True),
                dict(outcome='No', winner=False)])
    pmlib.remember_resolution(cond, {'yes': True, 'no': False}, raw_market=raw)
    full = pmlib.resolved_cache(with_provenance=True)[cond]
    assert full['raw_market'] == raw
    assert full['raw_market_sha256'] == pmlib.canonical_json_sha256(raw)
    assert pmlib.resolved_cache()[cond] == {'yes': True, 'no': False}


def test_validate_as_of_rejects_future_or_post_deadline():
    with pytest.raises(ValueError, match='future'):
        gate.validate_as_of(1002, 2000, wall_now=1000)
    with pytest.raises(ValueError, match='deadline'):
        gate.validate_as_of(1002, 1000, wall_now=2000)


def test_collect_metrics_rejects_future_cutoff_directly(tmp_path):
    since = 50
    (tmp_path / 'state.json').write_text(json.dumps(formal_state(since)))
    write_ledger(tmp_path, [])
    hb = heartbeat(tmp_path, since, since)
    future = time.time() + 120
    with pytest.raises(ValueError, match='future'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=future,
            deadline=future + 1000, cap=500, heartbeat_path=str(hb))


def test_write_marker_requires_prereg_and_rejects_as_of_terminal():
    with pytest.raises(ValueError, match='prereg'):
        gate.validate_marker_request(None, None, 'PASS')
    with pytest.raises(ValueError, match='as-of|terminal'):
        gate.validate_marker_request('prereg.json', '2026-10-30T00:00:00Z', 'PASS')
    gate.validate_marker_request('prereg.json', None, 'PASS')


def test_cli_write_marker_requires_prereg(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', [
        'target_replication_gate.py', str(tmp_path),
        '--since', '2026-10-30T00:00:00Z', '--cap', '500',
        '--write-marker', '--json', str(tmp_path / 'out.json'),
    ])
    with pytest.raises(SystemExit, match='prereg'):
        gate.main()


def test_cli_requires_explicit_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', [
        'target_replication_gate.py', str(tmp_path),
        '--since', '2026-10-30T00:00:00Z',
    ])
    with pytest.raises(SystemExit):
        gate.main()


def test_cli_rejects_config_mutation_after_prereg_verification(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    report_path = study['state_dir'] / 'cli-report.json'
    original_verify = gate.verify_prereg

    def verify_then_mutate_config(*args, **kwargs):
        verified = original_verify(*args, **kwargs)
        state = json.loads(study['state_path'].read_text())
        state['config']['low']['min_edge'] = 0.006
        study['state_path'].write_text(json.dumps(state))
        return verified

    monkeypatch.setattr(gate, 'verify_prereg', verify_then_mutate_config)
    monkeypatch.setattr(sys, 'argv', [
        'target_replication_gate.py', str(study['state_dir']),
        '--since', study['since'], '--deadline', study['deadline'],
        '--heartbeat', str(study['heartbeat_path']), '--cap', '500',
        '--prereg', str(study['prereg_path']),
        '--json', str(report_path),
    ])

    with pytest.raises(ValueError, match='config hash|state config'):
        gate.main()
    assert not report_path.exists()


def test_replay_tracks_open_cost_peak_across_a_round_trip():
    events = [
        purchase(ts=100, leg='no', size=10.0, price=0.9),
        purchase(ts=110, leg='yes', size=10.0, price=0.5),
        dict(ev='merge', ts=120, cond='c1', size=10.0, gain=-4.0,
             slug=SLUG, end=END),
    ]
    risk = gate.replay_risk_at(events, 200, None, require_metadata=True)
    assert risk['open_cost'] == pytest.approx(0.0)
    assert risk['open_cost_peak'] == pytest.approx(14.0)


def test_replay_counts_partial_yes_completion_as_fresh_yes():
    events = [
        purchase(ts=100, leg='no', size=5.0, price=0.5),
        purchase(ev='complete', ts=110, leg='yes', size=7.0, price=0.2),
    ]
    risk = gate.replay_risk_at(events, 200, None, require_metadata=True)
    assert risk['fresh_yes_initiations'] == 1
    assert risk['unbacked_completions'] == 1


def test_replay_does_not_treat_already_matched_opposite_as_yes_backing():
    events = [
        purchase(ts=100, leg='no', size=5.0, price=0.5),
        purchase(ts=110, leg='yes', size=5.0, price=0.4),
        purchase(ts=120, leg='yes', size=1.0, price=0.2),
    ]
    risk = gate.replay_risk_at(events, 200, None, require_metadata=True)
    assert risk['fresh_yes_initiations'] == 1


def test_same_second_fresh_yes_audit_preserves_purchase_order():
    no = purchase(ts=100, leg='no', size=5.0, price=0.5)
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.4)
    forward = gate.replay_risk_at(
        [no, yes], 200, None, require_metadata=True)
    reverse = gate.replay_risk_at(
        [yes, no], 200, None, require_metadata=True)
    assert forward['fresh_yes_initiations'] == 0
    assert reverse['fresh_yes_initiations'] == 1
    fresh = gate.replay_risk_at(
        [yes], 200, None, require_metadata=True)
    assert fresh['fresh_yes_initiations'] == 1


def test_same_second_reduction_cannot_hide_fresh_yes():
    no = purchase(ts=100, leg='no', size=5.0, price=0.5)
    flatten = dict(
        ev='flatten', ts=100, cond='c1', leg='no', size=5.0,
        price=0.4, avg=0.5, pnl=-0.5, slug=SLUG, end=END)
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.2)
    risk = gate.replay_risk_at(
        [no, flatten, yes], 200, None, require_metadata=True)
    assert risk['fresh_yes_initiations'] == 1


def test_held_no_flatten_before_same_second_yes_is_not_hidden():
    held_no = purchase(ts=90, leg='no', size=5.0, price=0.5)
    flatten = dict(
        ev='flatten', ts=100, cond='c1', leg='no', size=5.0,
        price=0.4, avg=0.5, pnl=-0.5, slug=SLUG, end=END)
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.3)

    risk = gate.replay_risk_at(
        [held_no, flatten, yes], 200, None, require_metadata=True)

    assert risk['fresh_yes_initiations'] == 1
    assert risk['positions']['c1']['yes'] == pytest.approx(5.0)
    assert risk['positions']['c1']['no'] == pytest.approx(0.0)


def test_same_second_flatten_then_yes_then_no_still_counts_fresh_yes():
    held_no = purchase(ts=90, leg='no', size=5.0, price=0.5)
    flatten = dict(
        ev='flatten', ts=100, cond='c1', leg='no', size=5.0,
        price=0.4, avg=0.5, pnl=-0.5, slug=SLUG, end=END)
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.3)
    replacement_no = purchase(ts=100, leg='no', size=5.0, price=0.6)

    risk = gate.replay_risk_at(
        [held_no, flatten, yes, replacement_no], 200, None,
        require_metadata=True)

    assert risk['fresh_yes_initiations'] == 1
    assert risk['positions']['c1']['yes'] == pytest.approx(5.0)
    assert risk['positions']['c1']['no'] == pytest.approx(5.0)


def test_same_second_yes_before_no_is_conservatively_fresh():
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.4)
    no = purchase(ts=100, leg='no', size=5.0, price=0.5)

    risk = gate.replay_risk_at(
        [yes, no], 200, None, require_metadata=True)

    assert risk['fresh_yes_initiations'] == 1


def test_held_no_paired_yes_before_same_second_flatten_is_not_fresh():
    held_no = purchase(ts=90, leg='no', size=5.0, price=0.5)
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.3)
    flatten = dict(
        ev='flatten', ts=100, cond='c1', leg='no', size=5.0,
        price=0.4, avg=0.5, pnl=-0.5, slug=SLUG, end=END)

    risk = gate.replay_risk_at(
        [held_no, yes, flatten], 200, None, require_metadata=True)

    assert risk['fresh_yes_initiations'] == 0
    assert risk['positions']['c1']['yes'] == pytest.approx(5.0)


def test_same_second_merge_repair_does_not_reorder_prior_flatten():
    held_no = purchase(ts=90, leg='no', size=5.0, price=0.5)
    flatten = dict(
        ev='flatten', ts=100, cond='c1', leg='no', size=5.0,
        price=0.4, avg=0.5, pnl=-0.5, slug=SLUG, end=END)
    fresh_yes = purchase(ts=100, leg='yes', size=5.0, price=0.3)
    merge = dict(
        ev='merge', ts=100, cond='c2', size=5.0, gain=0.0,
        slug=SLUG, end=END)
    merge_no = purchase(ts=100, cond='c2', leg='no', size=5.0, price=0.6)
    merge_yes = purchase(ts=100, cond='c2', leg='yes', size=5.0, price=0.4)

    risk = gate.replay_risk_at(
        [held_no, flatten, fresh_yes, merge, merge_no, merge_yes],
        200, None, require_metadata=True)

    assert risk['fresh_yes_initiations'] == 1
    assert risk['positions']['c1']['yes'] == pytest.approx(5.0)
    assert 'c2' not in risk['positions']


def test_same_second_settlement_can_use_following_yes_purchase():
    held_no = purchase(ts=90, leg='no', size=5.0, price=0.5,
                       end=SETTLE_END)
    settle = settlement(ts=100, yes=5.0, no=5.0, winner='yes', payout=5.0,
                        pnl=1.5)
    yes = purchase(ts=100, leg='yes', size=5.0, price=0.2,
                   end=SETTLE_END)

    risk = gate.replay_risk_at(
        [held_no, settle, yes], 200, None, require_metadata=True)

    assert risk['fresh_yes_initiations'] == 0
    assert risk['positions'] == {}


def test_same_second_reordering_fails_closed_across_intervening_reduction():
    events = [
        dict(ev='merge', ts=100, cond='c1', size=5.0, gain=0.0,
             slug=SLUG, end=END),
        purchase(ts=100, leg='yes', size=5.0, price=0.5),
        dict(ev='flatten', ts=100, cond='c1', leg='yes', size=5.0,
             price=0.3, avg=0.5, pnl=-1.0, slug=SLUG, end=END),
        purchase(ts=100, leg='no', size=5.0, price=0.5),
    ]
    with pytest.raises(ValueError, match='same-second|order|reduction'):
        gate._ledger_events_until(events, 200, require_metadata=True)


def test_replay_city_and_event_peaks_survive_unwind():
    events = [
        purchase(ts=100, leg='no', size=100.0, price=0.9),
        purchase(ts=110, leg='yes', size=100.0, price=0.05),
        dict(ev='merge', ts=120, cond='c1', size=100.0, gain=5.0,
             slug=SLUG, end=END),
    ]
    risk = gate.replay_risk_at(events, 200, None, require_metadata=True)
    assert risk['max_city_cost'] == 0.0
    assert risk['max_event_cost'] == 0.0
    assert risk['max_city_cost_peak'] == pytest.approx(95.0)
    assert risk['max_event_cost_peak'] == pytest.approx(95.0)


def test_same_second_realized_events_preserve_drawdown():
    events = [
        dict(ev='merge', ts=100, gain=200.0),
        dict(ev='settle', ts=100, pnl=-200.0),
    ]
    stats = gate.ledger_cash_drawdown_stats(events)
    assert stats['maxdd'] == pytest.approx(200.0)


def test_settlement_coverage_ignores_future_settle_events():
    positions = {'c1': dict(
        yes=5.0, no=0.0, yes_cost=2.0, no_cost=0.0,
        end='1970-01-01T00:00:00Z')}
    future_settle = settlement(
        ts=6000, yes=5, winner='yes', payout=5, pnl=3,
        end='1970-01-01T00:00:00Z')
    coverage = gate.settlement_coverage(
        positions, [future_settle], now=5000, settle_lag_hours=0.0)
    assert coverage['settled_cost'] == 0.0
    assert coverage['due_open_cost'] == pytest.approx(2.0)
    assert coverage['coverage'] == 0.0


def test_settlement_coverage_without_due_or_settled_cost_is_unavailable():
    positions = {'c1': dict(
        yes=5.0, no=0.0, yes_cost=2.0, no_cost=0.0,
        end='1970-01-01T00:02:00Z')}

    coverage = gate.settlement_coverage(
        positions, [], now=100.0, settle_lag_hours=0.0, grace=0.0)

    assert coverage['settled_cost'] == 0.0
    assert coverage['due_open_cost'] == 0.0
    assert coverage['future_open_cost'] == pytest.approx(2.0)
    assert coverage['coverage'] == 0.0
    assert coverage['coverage_available'] is False


def test_terminal_target_verdict_rejects_zero_coverage_denominator():
    verdict = gate.target_verdict(metrics(
        settled_cost=0.0, due_open_cost=0.0, coverage=1.0))
    assert verdict.startswith('FAIL:')
    assert 'cov' in verdict or 'data' in verdict


def test_nonterminal_target_verdict_keeps_wait_with_zero_coverage_denominator():
    verdict = gate.target_verdict(metrics(
        age_days=10.0, window_complete=False,
        settled_cost=0.0, due_open_cost=0.0, coverage=0.0))
    assert verdict.startswith('WAIT')


def test_collect_metrics_uses_loosest_configured_exposure(tmp_path):
    since = 50
    state = formal_state(since)
    state['config']['exposure'] = 100.0
    state['config']['q']['max_exposure'] = 500.0
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [])
    hb = heartbeat(tmp_path, since, 250)
    limits = hard_limits(total_exposure_usd=200.0)
    out = gate.collect_metrics(
        str(tmp_path), since=since, now=250, deadline=1000, cap=200,
        heartbeat_path=str(hb), max_gap_seconds=1000, hard_limits=limits)
    assert out['configured_max_exposure'] == 500.0
    assert 'limits' in gate.target_verdict(
        metrics(cap=200.0,
                configured_max_exposure=out['configured_max_exposure']),
        thresholds=gate_thresholds(),
        hard_limits=limits)
    assert out['heartbeat_path'] == os.path.abspath(hb)
    assert out['heartbeat_sha256'] == hashlib.sha256(hb.read_bytes()).hexdigest()


def test_formal_collect_requires_configured_hard_limits(tmp_path):
    since = 50
    state = formal_state(since)
    del state['config']['max_quotes']
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [])
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='configured max quotes|state config'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000,
            hard_limits=hard_limits())


def test_formal_collect_requires_quote_time_audit(tmp_path):
    since = 50
    state = formal_state(since)
    del state['quote_audit']
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [])
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='quote_audit|quote audit'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000,
            hard_limits=hard_limits())


def test_quote_audit_must_cover_active_intervals():
    state = formal_state(50)
    state['intervals'] = [dict(
        cond='c1', leg='yes', price=1.0, size=1000.0,
        remaining=1000.0, t0=50, t1=None)]
    with pytest.raises(ValueError, match='active state|peak'):
        gate.quote_audit_metrics(
            state, '0' * 64, since=50, cutoff=100,
            max_gap_seconds=300, required=False, audit_events=[])


def test_quote_audit_state_peak_cannot_exceed_history_peak():
    state = formal_state(50)
    event = dict(
        ev='quote_audit', ts=50, version=1, cycle=1,
        peak_quotes=0, peak_quoted_cost=0.0, peak_open_exposure=0.0,
        peak_residual_exposure=0.0, peak_city_cost=0.0,
        peak_event_cost=0.0, prev_sha256=gate.QUOTE_AUDIT_GENESIS_SHA256)
    event['record_sha256'] = gate._quote_audit_record_sha256(event)
    state['quote_audit'].update(
        peak_quotes=501, last_event_sha256=event['record_sha256'])

    with pytest.raises(ValueError, match='exceed|history|peak'):
        gate.quote_audit_metrics(
            state, '0' * 64, since=50, cutoff=100,
            max_gap_seconds=300, required=True, audit_events=[event])


def test_terminal_quote_audit_peak_must_match_cutoff_history():
    state = formal_state(50)
    first = dict(
        ev='quote_audit', ts=50, version=1, cycle=1,
        peak_quotes=0, peak_quoted_cost=0.0, peak_open_exposure=0.0,
        peak_residual_exposure=0.0, peak_city_cost=0.0,
        peak_event_cost=0.0, prev_sha256=gate.QUOTE_AUDIT_GENESIS_SHA256)
    first['record_sha256'] = gate._quote_audit_record_sha256(first)
    later = dict(
        ev='quote_audit', ts=150, version=1, cycle=2,
        peak_quotes=1, peak_quoted_cost=501.0,
        peak_open_exposure=501.0, peak_residual_exposure=501.0,
        peak_city_cost=501.0, peak_event_cost=501.0,
        prev_sha256=first['record_sha256'])
    later['record_sha256'] = gate._quote_audit_record_sha256(later)
    state['quote_audit'].update(
        first_ts=50.0, last_ts=150.0, cycles=2, peak_quotes=1,
        peak_quoted_cost=501.0, peak_open_exposure=501.0,
        peak_residual_exposure=501.0, peak_city_cost=501.0,
        peak_event_cost=501.0, last_event_sha256=later['record_sha256'])

    with pytest.raises(ValueError, match='terminal|cutoff|peak|history'):
        gate.quote_audit_metrics(
            state, '0' * 64, since=50, cutoff=100,
            max_gap_seconds=300, required=True, terminal=True,
            audit_events=[first, later])


def test_quote_audit_cutoff_history_cannot_hide_later_active_peaks():
    state = formal_state(50)
    state['intervals'] = [dict(
        cond='c1', leg='yes', price=1.0, size=1000.0,
        remaining=1000.0, t0=50, t1=None)]

    first = dict(
        ev='quote_audit', ts=50, version=1, cycle=1,
        peak_quotes=0, peak_quoted_cost=0.0, peak_open_exposure=0.0,
        peak_residual_exposure=0.0, peak_city_cost=0.0,
        peak_event_cost=0.0, prev_sha256=gate.QUOTE_AUDIT_GENESIS_SHA256)
    first['record_sha256'] = gate._quote_audit_record_sha256(first)
    later = dict(
        ev='quote_audit', ts=150, version=1, cycle=2,
        peak_quotes=1, peak_quoted_cost=1000.0,
        peak_open_exposure=1000.0, peak_residual_exposure=1000.0,
        peak_city_cost=1000.0, peak_event_cost=1000.0,
        prev_sha256=first['record_sha256'])
    later['record_sha256'] = gate._quote_audit_record_sha256(later)

    state['quote_audit'].update(
        first_ts=50.0, last_ts=150.0, cycles=2,
        peak_quotes=1, peak_quoted_cost=1000.0,
        peak_open_exposure=1000.0, peak_residual_exposure=1000.0,
        peak_city_cost=1000.0, peak_event_cost=1000.0,
        last_event_sha256=later['record_sha256'])

    with pytest.raises(ValueError, match='cutoff history|active state'):
        gate.quote_audit_metrics(
            state, '0' * 64, since=50, cutoff=100,
            max_gap_seconds=300, required=True,
            audit_events=[first, later])


def test_formal_collect_rejects_broken_quote_audit_chain(tmp_path):
    since = 50
    (tmp_path / 'state.json').write_text(json.dumps(formal_state(since)))
    write_ledger(tmp_path, [])
    audit_path = tmp_path / 'quote_audit.jsonl'
    record = json.loads(audit_path.read_text())
    record['prev_sha256'] = '0' * 64
    record['record_sha256'] = gate._quote_audit_record_sha256(record)
    audit_path.write_text(json.dumps(record) + '\n')
    hb = heartbeat(tmp_path, since, 250)
    with pytest.raises(ValueError, match='hash chain'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000,
            hard_limits=hard_limits())


@pytest.mark.parametrize('field', ['cash', 'realized'])
def test_formal_collect_rejects_unreconciled_state_cash(tmp_path, field):
    since = 50
    state = formal_state(since)
    state[field] = 1.0
    (tmp_path / 'state.json').write_text(json.dumps(state))
    write_ledger(tmp_path, [])
    hb = heartbeat(tmp_path, since, 250)

    with pytest.raises(ValueError, match=f'{field}.*ledger|cash.*ledger|realized.*ledger'):
        gate.collect_metrics(
            str(tmp_path), since=since, now=250, deadline=1000, cap=500,
            heartbeat_path=str(hb), max_gap_seconds=1000,
            hard_limits=hard_limits())


def _set_nested(obj, parts, value):
    target = obj
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value


@pytest.mark.parametrize('parts,value,match', [
    (('provenance', 'slack_seconds'), 'nan', 'slack'),
    (('provenance', 'observation_cap'), 'nan', 'observation'),
    (('provenance', 'max_observed_ts'), 'nan', 'observed'),
    (('source_events', 'size'), 'nan', 'size'),
    (('overall', '600', 'n'), 'nan', 'sample|count'),
    (('overall', '600', 'mean_drift'), 'nan', 'mean'),
    (('overall', '600', 'pickoff_frac'), 'nan', 'pickoff'),
    (('provenance', 'book_tape', 'size'), True, 'book_tape|size'),
])
def test_load_markout_rejects_nonfinite_or_boolean_numeric_fields(
        tmp_path, parts, value, match):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    _set_nested(payload, parts, value)
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match=match):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_rejects_empty_tape_and_missing_sidecar(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    books_path = payload['provenance']['book_tape']['path']
    with open(books_path, 'wb') as fh:
        fh.write(b'')
    payload['provenance']['book_tape']['size'] = 0
    payload['provenance']['book_tape']['sha256'] = hashlib.sha256(b'').hexdigest()
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='empty|book_tape'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)

    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    del payload['provenance']['empty_books']
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='empty_books|provenance'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_rejects_non_boolean_empty_tombstone(tmp_path):
    events = [purchase(ts=100)]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=1, unique=1, n600=1, n3600=1)
    payload = json.loads(path.read_text())
    empty_books_path = Path(payload['provenance']['empty_books']['path'])
    empty_books_path.write_text(json.dumps(dict(
        cond=events[0]['cond'], ts=events[0]['print_ts'] + 600, empty=1)) + '\n')
    payload['provenance']['empty_books'].update(
        size=empty_books_path.stat().st_size,
        sha256=hashlib.sha256(empty_books_path.read_bytes()).hexdigest())
    path.write_text(json.dumps(payload))

    with pytest.raises(ValueError, match='empty|book tape'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=1, unique_purchases=1, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


def test_load_markout_rejects_boolean_schema_version(tmp_path):
    events = [purchase(ts=100), purchase(ev='complete', ts=150, leg='no')]
    path, sha, _events_path = markout_artifact(
        tmp_path, events, selected=2, unique=2)
    payload = json.loads(path.read_text())
    payload['schema_version'] = True
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='schema'):
        gate.load_markout(
            str(path), since=100, cutoff=200, source_events_sha256=sha,
            selected_purchases=2, unique_purchases=2, purchase_events=events,
            expected_horizons=(600, 3600), expected_slack=600)


@pytest.mark.parametrize('missing', ['hard_limits', 'gate_thresholds'])
def test_verify_prereg_requires_complete_risk_metadata(tmp_path, missing):
    gate_path = tmp_path / 'gate.py'
    gate_path.write_text('# frozen\n')
    since = '2026-10-30T00:00:00Z'
    deadline = '2026-11-29T00:00:00Z'
    prereg = prereg_with_evaluation(tmp_path, gate_path, since, deadline)
    payload = json.loads(prereg.read_text())
    del payload[missing]
    prereg.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='hard limit|threshold'):
        verify_prereg_for_test(
            str(prereg), str(tmp_path), since, deadline,
            gate_path=str(gate_path), evaluation=evaluation_args())


def test_cli_rejects_marker_name_that_differs_from_prereg(monkeypatch, tmp_path):
    prereg = dict(
        name=tmp_path.name, hard_limits=hard_limits(),
        gate_thresholds=gate_thresholds(),
    )
    prereg_path = tmp_path / 'prereg.json'
    prereg_path.write_text(json.dumps(prereg))
    monkeypatch.setattr(gate, 'verify_prereg', lambda *a, **k: prereg)
    monkeypatch.setattr(sys, 'argv', [
        'target_replication_gate.py', str(tmp_path),
        '--since', '2026-10-30T00:00:00Z', '--cap', '500',
        '--prereg', str(prereg_path), '--name', 'different-arm',
    ])
    with pytest.raises(SystemExit, match='name'):
        gate.main()


def test_write_marker_refuses_nonfinite_metrics(tmp_path):
    with pytest.raises(ValueError, match='Out of range|NaN|finite'):
        gate._write_fail_marker_atomic_for_test(
            str(tmp_path), 'arm', str(tmp_path / 'report.json'),
            0.0, {'bad': float('nan')})
    assert not any(name.endswith(('.pass', '.fail'))
                   for name in os.listdir(tmp_path))


def test_formal_marker_rejects_fabricated_pass_on_empty_ledger(
        terminal_marker_study):
    study = terminal_marker_study
    state_sha = hashlib.sha256(study['state_path'].read_bytes()).hexdigest()
    fabricated_metrics = metrics(
        name=study['name'],
        window_since_epoch=float(study['since_epoch']),
        window_deadline_epoch=float(study['deadline_epoch']),
        window_cutoff_epoch=float(study['deadline_epoch']),
        source_events_sha256=hashlib.sha256(b'').hexdigest(),
        heartbeat_path=str(study['heartbeat_path']),
        heartbeat_sha256=hashlib.sha256(
            study['heartbeat_path'].read_bytes()).hexdigest(),
        quote_audit_path=str(study['quote_audit_path']),
        quote_audit_sha256=hashlib.sha256(
            study['quote_audit_path'].read_bytes()).hexdigest(),
        quote_audit_state_sha256=state_sha)
    report = gate._terminal_report_payload(
        fabricated_metrics, verdict='PASS', gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']), markout_path=None,
        since=study['since'])
    report_path = study['state_dir'] / 'fabricated_report.json'
    report_path.write_text(json.dumps(report))

    with pytest.raises(ValueError, match='recomput|verdict|FAIL|metrics'):
        gate.write_marker(
            str(study['state_dir']), study['name'], 'PASS',
            str(report_path), study['since'], fabricated_metrics,
            prereg_path=str(study['prereg_path']),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_formal_marker_recomputes_terminal_fail_and_binds_proof(
        terminal_marker_study):
    study = terminal_marker_study
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits())
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    assert verdict.startswith('FAIL:')
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']), markout_path=None,
        since=study['since'])
    report_path = study['state_dir'] / 'report.json'
    report_path.write_text(json.dumps(report))

    marker_path = gate.write_marker(
        str(study['state_dir']), study['name'], verdict,
        str(report_path), study['since'], recomputed,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']))

    marker = json.loads(Path(marker_path).read_text())
    expected_sha = gate.carry_gate.pmlib.canonical_json_sha256(recomputed)
    assert marker['recomputed_metrics_sha256'] == expected_sha
    assert marker['recomputed_verdict'] == verdict
    assert marker['metrics'] == recomputed
    assert marker['gate_sha256'] == gate.file_sha256(gate.__file__)
    for key, path in (
            ('prereg_sha256', study['prereg_path']),
            ('report_sha256', report_path),
            ('state_sha256', study['state_path'])):
        assert marker[key] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert marker['source_events_sha256'] == recomputed['source_events_sha256']


def test_formal_fail_marker_allows_zero_sample_markout_without_tape_manifests(
        terminal_marker_study):
    study = terminal_marker_study
    markout_path = empty_markout_artifact(
        study['state_dir'], since=study['since_epoch'],
        cutoff=study['deadline_epoch'],
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'],
        include_manifests=False)
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(markout_path),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    assert recomputed['markout_10m_n'] == 0
    assert recomputed['markout_1h_n'] == 0
    assert recomputed['markout_book_tape_sha256'] is None
    assert recomputed['markout_empty_books_sha256'] is None
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    assert verdict.startswith('FAIL:')
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']),
        markout_path=str(markout_path), since=study['since'])
    report_path = study['state_dir'] / 'no-tape-report.json'
    report_path.write_text(json.dumps(report))

    marker_path = gate.write_marker(
        str(study['state_dir']), study['name'], verdict,
        str(report_path), study['since'], recomputed,
        prereg_path=str(study['prereg_path']),
        markout_path=str(markout_path),
        state_path=str(study['state_path']))
    assert marker_path.endswith('.fail')
    marker = json.loads(Path(marker_path).read_text())
    assert marker['markout_book_tape_sha256'] is None
    assert marker['markout_empty_books_sha256'] is None
    assert marker['start_record_sha256'] == hashlib.sha256(
        study['start_path'].read_bytes()).hexdigest()


def test_formal_pass_marker_accepts_tape_backed_evidence(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    state_sha = hashlib.sha256(study['state_path'].read_bytes()).hexdigest()
    books_sha = hashlib.sha256(Path(
        study['config']['books_file']).read_bytes()).hexdigest()
    empty_sha = hashlib.sha256(Path(
        study['config']['empty_books_file']).read_bytes()).hexdigest()
    markout_sha = hashlib.sha256(
        Path(study['markout_path']).read_bytes()).hexdigest()
    actual = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(study['markout_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    pass_metrics = metrics(
        name=study['name'], quote_audit_state_sha256=state_sha,
        markout_10m_n=1, markout_1h_n=1,
        markout_book_tape_sha256=books_sha,
        markout_empty_books_sha256=empty_sha,
        markout_sha256=markout_sha,
        source_events_sha256=actual['source_events_sha256'],
        heartbeat_path=actual['heartbeat_path'],
        heartbeat_sha256=actual['heartbeat_sha256'],
        quote_audit_path=actual['quote_audit_path'],
        quote_audit_sha256=actual['quote_audit_sha256'])
    assert gate.target_verdict(
        pass_metrics, thresholds=gate_thresholds(),
        hard_limits=hard_limits()) == 'PASS'
    report = gate._terminal_report_payload(
        pass_metrics, verdict='PASS', gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']),
        markout_path=str(study['markout_path']), since=study['since'])
    report_path = study['state_dir'] / 'tape-pass-report.json'
    report_path.write_text(json.dumps(report))

    def fake_recompute(*args, **kwargs):
        return pass_metrics, 'PASS'

    monkeypatch.setattr(gate, '_recompute_terminal_evaluation', fake_recompute)
    marker_path = gate.write_marker(
        str(study['state_dir']), study['name'], 'PASS',
        str(report_path), study['since'], pass_metrics,
        prereg_path=str(study['prereg_path']),
        markout_path=str(study['markout_path']),
        state_path=str(study['state_path']))
    assert marker_path.endswith('.pass')
    marker = json.loads(Path(marker_path).read_text())
    assert marker['markout_book_tape_sha256'] == books_sha
    assert marker['markout_empty_books_sha256'] == empty_sha


def test_formal_marker_rejects_state_swap_after_recomputation(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits())
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']), markout_path=None,
        since=study['since'])
    report_path = study['state_dir'] / 'state-race-report.json'
    report_path.write_text(json.dumps(report))
    original = gate._recompute_terminal_evaluation

    def swap_state_after_recompute(*args, **kwargs):
        result = original(*args, **kwargs)
        state = json.loads(study['state_path'].read_text())
        state['cash'] = 0.25
        study['state_path'].write_text(json.dumps(state))
        return result

    monkeypatch.setattr(
        gate, '_recompute_terminal_evaluation', swap_state_after_recompute)
    with pytest.raises(ValueError, match='state|recomputed|changed'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(study['prereg_path']),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_formal_marker_rejects_report_swap_after_verification(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits())
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']), markout_path=None,
        since=study['since'])
    report_path = study['state_dir'] / 'report-race.json'
    report_path.write_text(json.dumps(report))
    verified_report_sha = hashlib.sha256(report_path.read_bytes()).hexdigest()
    original = gate._recompute_terminal_evaluation

    def swap_report_after_recompute(*args, **kwargs):
        result = original(*args, **kwargs)
        report_path.write_text(json.dumps(dict(swapped=True)))
        return result

    monkeypatch.setattr(
        gate, '_recompute_terminal_evaluation', swap_report_after_recompute)
    with pytest.raises(ValueError, match='report|changed|evidence'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(study['prereg_path']),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())
    assert verified_report_sha != hashlib.sha256(
        report_path.read_bytes()).hexdigest()


def test_formal_marker_rejects_markout_swap_restore_during_recompute(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    markout_path = Path(study['markout_path'])
    markout_a = markout_path.read_bytes()
    payload_b = json.loads(markout_a)
    payload_b['swap_probe'] = True
    markout_b = json.dumps(payload_b).encode()
    assert hashlib.sha256(markout_b).digest() != hashlib.sha256(markout_a).digest()
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(markout_path),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']),
        markout_path=str(markout_path), since=study['since'])
    report_path = study['state_dir'] / 'markout-swap-report.json'
    report_path.write_text(json.dumps(report))
    original_load_markout = gate.load_markout
    swapped = False

    def load_swapped_markout(path, **kwargs):
        nonlocal swapped
        if not swapped and os.path.realpath(path) == os.path.realpath(
                markout_path):
            swapped = True
            markout_path.write_bytes(markout_b)
            try:
                return original_load_markout(path, **kwargs)
            finally:
                markout_path.write_bytes(markout_a)
        return original_load_markout(path, **kwargs)

    monkeypatch.setattr(gate, 'load_markout', load_swapped_markout)
    with pytest.raises(ValueError, match='markout|hash|changed'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(study['prereg_path']),
            markout_path=str(markout_path),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_formal_marker_rejects_prereg_swap_restore_during_recompute(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    prereg_path = Path(study['prereg_path'])
    start_path = Path(study['start_path'])
    prereg_a = prereg_path.read_bytes()
    start_a = start_path.read_bytes()
    prereg_stat = prereg_path.stat()
    start_stat = start_path.stat()
    prereg_b_obj = json.loads(prereg_a)
    prereg_b_obj['swap_probe'] = True
    prereg_b = json.dumps(prereg_b_obj).encode()
    start_b_obj = json.loads(start_a)
    start_b_obj['prereg_sha256'] = hashlib.sha256(prereg_b).hexdigest()
    start_b = json.dumps(start_b_obj).encode()
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(study['markout_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(prereg_path), state_path=str(study['state_path']),
        markout_path=str(study['markout_path']), since=study['since'])
    report_path = study['state_dir'] / 'prereg-swap-report.json'
    report_path.write_text(json.dumps(report))
    original_verify = gate.verify_prereg
    swapped = False

    def verify_swapped_prereg(*args, **kwargs):
        nonlocal swapped
        if not swapped:
            swapped = True
            prereg_path.write_bytes(prereg_b)
            start_path.write_bytes(start_b)
            os.utime(prereg_path, ns=(
                prereg_stat.st_atime_ns, prereg_stat.st_mtime_ns))
            os.utime(start_path, ns=(
                start_stat.st_atime_ns, start_stat.st_mtime_ns))
            try:
                return original_verify(*args, **kwargs)
            finally:
                prereg_path.write_bytes(prereg_a)
                start_path.write_bytes(start_a)
                os.utime(prereg_path, ns=(
                    prereg_stat.st_atime_ns, prereg_stat.st_mtime_ns))
                os.utime(start_path, ns=(
                    start_stat.st_atime_ns, start_stat.st_mtime_ns))
        return original_verify(*args, **kwargs)

    monkeypatch.setattr(gate, 'verify_prereg', verify_swapped_prereg)
    with pytest.raises(ValueError, match='prereg|hash|changed'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(prereg_path),
            markout_path=str(study['markout_path']),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_formal_marker_rejects_start_record_swap_restore_during_recompute(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    start_path = Path(study['start_path'])
    start_a = start_path.read_bytes()
    start_stat = start_path.stat()
    start_b_obj = json.loads(start_a)
    start_b_obj['swap_probe'] = True
    start_b = json.dumps(start_b_obj).encode()
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(study['markout_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']), state_path=str(study['state_path']),
        markout_path=str(study['markout_path']), since=study['since'])
    report_path = study['state_dir'] / 'start-swap-report.json'
    report_path.write_text(json.dumps(report))
    original_verify = gate.verify_prereg
    swapped = False

    def verify_with_start_swap(*args, **kwargs):
        nonlocal swapped
        if not swapped:
            swapped = True
            start_path.write_bytes(start_b)
            os.utime(start_path, ns=(
                start_stat.st_atime_ns, start_stat.st_mtime_ns))
            try:
                return original_verify(*args, **kwargs)
            finally:
                start_path.write_bytes(start_a)
                os.utime(start_path, ns=(
                    start_stat.st_atime_ns, start_stat.st_mtime_ns))
        return original_verify(*args, **kwargs)

    monkeypatch.setattr(gate, 'verify_prereg', verify_with_start_swap)
    with pytest.raises(ValueError, match='start|hash|changed'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(study['prereg_path']),
            markout_path=str(study['markout_path']),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_formal_marker_rejects_prereg_split_brain_swap_restore(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    prereg_path = Path(study['prereg_path'])
    start_path = Path(study['start_path'])
    prereg_a = prereg_path.read_bytes()
    start_a = start_path.read_bytes()
    prereg_stat = prereg_path.stat()
    start_stat = start_path.stat()
    prereg_b_obj = json.loads(prereg_a)
    prereg_b_obj['swap_probe'] = True
    prereg_b = json.dumps(prereg_b_obj).encode()
    start_b_obj = json.loads(start_a)
    start_b_obj['prereg_sha256'] = hashlib.sha256(prereg_b).hexdigest()
    start_b = json.dumps(start_b_obj).encode()
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(study['markout_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(prereg_path), state_path=str(study['state_path']),
        markout_path=str(study['markout_path']), since=study['since'])
    report_path = study['state_dir'] / 'prereg-split-report.json'
    report_path.write_text(json.dumps(report))
    original_verify = gate.verify_prereg
    original_load_start = gate._load_start_record
    swapping = False
    swapped = False

    def load_start_during_prereg_swap(*args, **kwargs):
        nonlocal swapped
        if swapping and not swapped:
            swapped = True
            prereg_path.write_bytes(prereg_b)
            start_path.write_bytes(start_b)
            os.utime(prereg_path, ns=(
                prereg_stat.st_atime_ns, prereg_stat.st_mtime_ns))
            os.utime(start_path, ns=(
                start_stat.st_atime_ns, start_stat.st_mtime_ns))
            return original_load_start(*args, **kwargs)
        return original_load_start(*args, **kwargs)

    def verify_with_prereg_swap(*args, **kwargs):
        nonlocal swapping
        swapping = True
        try:
            return original_verify(*args, **kwargs)
        finally:
            swapping = False
            prereg_path.write_bytes(prereg_a)
            start_path.write_bytes(start_a)
            os.utime(prereg_path, ns=(
                prereg_stat.st_atime_ns, prereg_stat.st_mtime_ns))
            os.utime(start_path, ns=(
                start_stat.st_atime_ns, start_stat.st_mtime_ns))

    monkeypatch.setattr(gate, '_load_start_record', load_start_during_prereg_swap)
    monkeypatch.setattr(gate, 'verify_prereg', verify_with_prereg_swap)
    with pytest.raises(ValueError, match='prereg|start|hash|changed'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(prereg_path),
            markout_path=str(study['markout_path']),
            state_path=str(study['state_path']))

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_terminal_recomputation_rejects_post_hoc_start_record(
        terminal_marker_study):
    study = terminal_marker_study
    start_sha256 = hashlib.sha256(study['start_path'].read_bytes()).hexdigest()
    prereg_sha256 = hashlib.sha256(study['prereg_path'].read_bytes()).hexdigest()
    start = json.loads(study['start_path'].read_text())
    start['started_utc'] = iso_utc(study['since_epoch'] + 60)
    study['start_path'].write_text(json.dumps(start))
    timestamp_before_since(study['start_path'], study['since_epoch'])
    prereg = json.loads(study['prereg_path'].read_text())

    with pytest.raises(ValueError, match='start time|started_utc|since|hash'):
        gate._recompute_terminal_evaluation(
            prereg, str(study['prereg_path']), str(study['state_path']),
            str(study['markout_path']), study['since'],
            expected_prereg_sha256=prereg_sha256,
            expected_start_record_path=str(study['start_path']),
            expected_start_record_sha256=start_sha256)


def test_terminal_recomputation_requires_exact_prereg_and_start_hashes(
        terminal_marker_study):
    study = terminal_marker_study
    prereg = json.loads(study['prereg_path'].read_text())

    with pytest.raises(ValueError, match='prereg|start|hash|evidence'):
        gate._recompute_terminal_evaluation(
            prereg, str(study['prereg_path']), str(study['state_path']),
            str(study['markout_path']), study['since'])


def test_terminal_recomputation_rejects_config_drift_after_verify(
        terminal_marker_study, monkeypatch):
    study = terminal_marker_study
    prereg = json.loads(study['prereg_path'].read_text())
    start_sha256 = hashlib.sha256(study['start_path'].read_bytes()).hexdigest()
    prereg_sha256 = hashlib.sha256(study['prereg_path'].read_bytes()).hexdigest()
    original_verify = gate.verify_prereg

    def verify_then_mutate_config(*args, **kwargs):
        verified = original_verify(*args, **kwargs)
        state = json.loads(study['state_path'].read_text())
        state['config']['low']['min_edge'] = 0.006
        study['state_path'].write_text(json.dumps(state))
        return verified

    monkeypatch.setattr(gate, 'verify_prereg', verify_then_mutate_config)
    with pytest.raises(ValueError, match='config hash|state config'):
        gate._recompute_terminal_evaluation(
            prereg, str(study['prereg_path']), str(study['state_path']),
            str(study['markout_path']), study['since'],
            expected_prereg_sha256=prereg_sha256,
            expected_start_record_path=str(study['start_path']),
            expected_start_record_sha256=start_sha256)


@pytest.mark.parametrize('tape', ['book', 'empty'])
def test_formal_marker_rejects_markout_tape_mutation_before_commit(
        terminal_marker_study, tape):
    study = terminal_marker_study
    recomputed = gate.collect_metrics(
        str(study['state_dir']), since=study['since_epoch'],
        now=study['deadline_epoch'], deadline=study['deadline_epoch'],
        cap=500, heartbeat_path=str(study['heartbeat_path']),
        markout_path=str(study['markout_path']),
        settle_lag_hours=72.0, max_gap_seconds=300.0,
        hard_limits=hard_limits(),
        books_path=study['config']['books_file'],
        empty_books_path=study['config']['empty_books_file'])
    verdict = gate.target_verdict(
        recomputed, thresholds=gate_thresholds(), hard_limits=hard_limits())
    report = gate._terminal_report_payload(
        recomputed, verdict=verdict, gate_path=gate.__file__,
        prereg_path=str(study['prereg_path']),
        state_path=str(study['state_path']),
        markout_path=str(study['markout_path']), since=study['since'])
    report_path = study['state_dir'] / 'race-report.json'
    report_path.write_text(json.dumps(report))
    tape_path = Path(study['config'][
        'books_file' if tape == 'book' else 'empty_books_file'])

    def mutate_tape():
        with tape_path.open('ab') as fh:
            fh.write(b'{"tampered":true}\n')

    with pytest.raises(ValueError, match='changed|stability|evidence|tape'):
        gate.write_marker(
            str(study['state_dir']), study['name'], verdict,
            str(report_path), study['since'], recomputed,
            prereg_path=str(study['prereg_path']),
            markout_path=str(study['markout_path']),
            state_path=str(study['state_path']),
            before_commit=mutate_tape)

    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


def test_formal_marker_requires_prereg_report_and_state_paths(tmp_path):
    report = tmp_path / 'report.json'
    report.write_text('{}')

    with pytest.raises(ValueError, match='prereg|report|state'):
        gate.write_marker(
            str(tmp_path), 'arm', 'PASS', str(report), 0.0, metrics())
    assert not any(name.endswith(('.pass', '.fail'))
                   for name in os.listdir(tmp_path))


def test_formal_marker_rejects_unbound_report_and_metrics(
        terminal_marker_study):
    study = terminal_marker_study
    fabricated = study['state_dir'] / 'fabricated.json'
    fabricated.write_text('{}')
    fabricated_metrics = metrics(name=study['name'])

    with pytest.raises(ValueError, match='report|binding|metrics|schema'):
        gate.write_marker(
            str(study['state_dir']), study['name'], 'PASS',
            str(fabricated), study['since'], fabricated_metrics,
            prereg_path=str(study['prereg_path']),
            state_path=str(study['state_path']))
    assert not any(path.suffix in ('.pass', '.fail')
                   for path in study['state_dir'].iterdir())


if __name__ == '__main__':
    raise SystemExit('run with pytest')
