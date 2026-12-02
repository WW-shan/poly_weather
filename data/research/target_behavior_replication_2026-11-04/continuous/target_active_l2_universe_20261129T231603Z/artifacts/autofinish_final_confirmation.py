#!/usr/bin/env python3
"""Wait for one natural L2 stop, admit it once, then run the frozen target taker.

This orchestrator is deliberately stop-only. It never restarts the collector,
never edits a tape, never changes a threshold, and never signs or submits an
order. Any failed gate is preserved as a terminal DATA_INCOMPLETE result.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
MISSION = Path(__file__).resolve().parent.parent
FINALIZER = MISSION / 'artifacts' / 'finalize_target_active_session.py'
PREPARE = MISSION / 'artifacts' / 'prepare_target_taker_run.py'
RUNNER = MISSION / 'artifacts' / 'run_target_taker.py'
RUNS_ROOT = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs'
NATURAL_MIN = 86_400.0
NATURAL_MAX = 86_700.0


def utc(epoch: float | None = None) -> str:
    value = time.time() if epoch is None else float(epoch)
    return dt.datetime.fromtimestamp(value, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def stage(path: Path, name: str, **extra) -> None:
    write_json(path, {
        'schema': 'poly_weather.target_active_l2_autofinish_state_v1',
        'stage': name,
        'updated_utc': utc(),
        **extra,
    })


def tail_stop_boundaries(events: Path, *, max_bytes: int = 8 * 1024 * 1024) -> list[dict]:
    with events.open('rb') as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        offset = max(0, size - max_bytes)
        fh.seek(offset)
        lines = fh.read().splitlines()
    if offset:
        lines = lines[1:]
    out = []
    for raw in lines:
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if (str(row.get('schema', '')).endswith('boundary_v1')
                and row.get('boundary') == 'stop'):
            out.append(row)
    return out


def wait_for_stop(events: Path, start_epoch: float, state_path: Path) -> dict:
    deadline = start_epoch + NATURAL_MAX + 3600.0
    while time.time() < deadline:
        stops = tail_stop_boundaries(events)
        if len(stops) == 1:
            return stops[0]
        if len(stops) > 1:
            raise RuntimeError(f'multiple stop boundaries: {len(stops)}')
        stage(state_path, 'waiting_for_stop', elapsed_seconds=round(time.time() - start_epoch, 3))
        time.sleep(30.0)
    raise RuntimeError('timed out waiting for natural stop boundary')


def validate_stop(stop: dict, start_epoch: float) -> dict:
    health = stop.get('health') or {}
    cache = stop.get('cache_stats') or {}
    duration = float(stop.get('received_ts') or 0.0) - float(start_epoch)
    checks = {
        'natural_duration_window': NATURAL_MIN <= duration <= NATURAL_MAX,
        'session_complete': stop.get('session_complete') is True,
        'session_clean': stop.get('session_clean') is True,
        'registered_equals_ready': (
            stop.get('registered_tokens') == stop.get('ready_tokens')),
        'final_token_count_matches': (
            stop.get('final_token_count') in (None, stop.get('registered_tokens'))),
        'fee_schedule_complete': (
            stop.get('fee_schedule_status') == 'complete'
            and stop.get('missing_fee_schedule_tokens') == 0),
        'zero_gaps_reconnects_errors': (
            int(health.get('gaps') or 0) == 0
            and int(health.get('reconnects') or 0) == 0
            and not (health.get('errors') or [])),
        'zero_stale_changes': int(cache.get('stale_changes') or 0) == 0,
        'zero_server_time_regressions': (
            int(cache.get('server_time_regressions') or 0) == 0
            and int(cache.get('large_server_time_regressions') or 0) == 0),
        'zero_cache_buffer_loss': (
            int(cache.get('buffer_drops') or 0) == 0
            and int(cache.get('repair_required_tokens') or 0) == 0),
    }
    return {
        'schema': 'poly_weather.target_active_l2_autofinish_stop_gate_v1',
        'status': 'PASS' if all(checks.values()) else 'FAIL',
        'duration_seconds': duration,
        'checks': checks,
        'failed_checks': [key for key, value in checks.items() if not value],
    }


def wait_for_deploy_result(deploy_dir: Path, *, timeout_seconds: float = 900.0) -> dict:
    path = deploy_dir / 'DEPLOY_RESULT.json'
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if path.exists():
            try:
                value = json.loads(path.read_text())
            except (OSError, json.JSONDecodeError):
                time.sleep(5.0)
                continue
            if value.get('l2_exit_code') != 0:
                raise RuntimeError(f'collector supervisor exit code {value.get("l2_exit_code")}')
            return value
        time.sleep(5.0)
    raise RuntimeError('DEPLOY_RESULT.json did not appear after stop')


def copy_trim_jsonl(src: Path, dst: Path) -> None:
    shutil.copyfile(src, dst)
    with dst.open('r+b') as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        if size == 0:
            return
        fh.seek(-1, os.SEEK_END)
        if fh.read(1) == b'\n':
            return
        probe = min(size, 1024 * 1024)
        fh.seek(size - probe)
        data = fh.read()
        index = data.rfind(b'\n')
        if index >= 0:
            fh.truncate(size - probe + index + 1)


def run_finalizer(session: str, events: Path, deploy_dir: Path) -> dict:
    admission = deploy_dir / 'admission'
    inputs = admission / 'inputs'
    inputs.mkdir(parents=True, exist_ok=True)
    for name in ('gt_coverage.jsonl', 'gt.jsonl', 'trades.jsonl', 'gt_participants.jsonl'):
        copy_trim_jsonl(ROOT / 'data/tape' / name, inputs / name)
    command = [
        sys.executable, str(FINALIZER), '--session', session,
        '--events', str(events), '--out-dir', str(admission),
        '--coverage', str(inputs / 'gt_coverage.jsonl'),
        '--gt', str(inputs / 'gt.jsonl'),
        '--trades', str(inputs / 'trades.jsonl'),
        '--participants', str(inputs / 'gt_participants.jsonl'),
    ]
    proc = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (admission / 'FINALIZE.stdout').write_text(proc.stdout)
    path = admission / 'FINAL_ADMISSION.json'
    return {
        'exit_code': proc.returncode,
        'stdout': proc.stdout,
        'admission': json.loads(path.read_text()) if path.exists() else None,
        'admission_dir': admission,
    }


def run_target_taker(session: str, events: Path, stop: dict, admission_dir: Path) -> dict:
    stop_epoch = float(stop['received_ts'])
    run_id = 'target_active_taker_' + dt.datetime.fromtimestamp(
        stop_epoch, dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    run_dir = RUNS_ROOT / run_id
    if run_dir.exists():
        return {'stage': 'prepare_refused_existing_run', 'run_dir': str(run_dir)}
    command = [
        sys.executable, str(PREPARE),
        '--session', session,
        '--admission-dir', str(admission_dir),
        '--events', str(events),
        '--start', repr(float(stop['start_received_ts'])),
        '--stop', repr(stop_epoch),
        '--run-id', run_id,
    ]
    prep = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if prep.returncode != 0 or not run_dir.exists():
        return {'stage': 'prepare_failed', 'exit_code': prep.returncode, 'stdout': prep.stdout, 'run_dir': str(run_dir)}
    run = subprocess.run([sys.executable, str(RUNNER), str(run_dir)], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (run_dir / 'RUNNER.stdout').write_text(run.stdout)
    status_path = run_dir / 'RUN_STATUS.json'
    gate_path = run_dir / 'EXECUTION_GATE.json'
    audit_path = run_dir / 'audit' / 'PHASE5_INDEPENDENT_AUDIT.json'
    gate = json.loads(gate_path.read_text()) if gate_path.exists() else None
    audit = json.loads(audit_path.read_text()) if audit_path.exists() else None
    return {'stage': 'ran', 'exit_code': run.returncode, 'stdout': run.stdout, 'run_dir': str(run_dir), 'status': json.loads(status_path.read_text()) if status_path.exists() else None, 'gate': gate, 'audit': audit}


def gate_result(gate: dict | None, audit: dict | None) -> tuple[str, dict]:
    gate = gate or {}
    audit = audit or {}
    checks = {
        'gate_status': gate.get('status') == 'EXECUTION_GATE_PASSED',
        'audit_status': audit.get('status') == 'PASS',
        'primary_delay_30': float(gate.get('primary_delay_seconds') or 0.0) == 30.0,
        'frozen_minimum_request_coverage': float(gate.get('minimum_request_coverage') or 0.0) == 0.50,
        'frozen_minimum_fills': int(gate.get('minimum_fills') or 0) == 100,
        'request_coverage': float(gate.get('request_coverage') or 0.0) >= 0.50,
        'fills': int(gate.get('fills') or 0) >= 100,
        'fee_schedule_coverage': float(gate.get('fee_schedule_coverage') or 0.0) == 1.0,
        'causal_depth_reconciliation': float(gate.get('book_reconciliation_coverage') or 0.0) == 1.0,
        'limit_shared_depth_audit': float(gate.get('limit_and_shared_depth_audit') or 0.0) == 1.0,
        'zero_live_orders_signed': int(gate.get('live_account_orders_signed') or 0) == 0,
        'zero_orders_submitted': int(gate.get('orders_submitted') or 0) == 0,
        'no_settlement_used': gate.get('settlement_used') is False,
        'production_no_go': gate.get('production') == 'NO-GO',
    }
    if all(checks.values()):
        status = 'COMPLETED'
    elif gate.get('status') == 'DATA_INCOMPLETE_REQUEST_COVERAGE':
        status = 'DATA_INCOMPLETE_REQUEST_COVERAGE'
    elif gate.get('status') == 'DATA_INCOMPLETE_SAMPLE':
        status = 'DATA_INCOMPLETE_SAMPLE'
    elif gate.get('status') == 'DATA_INCOMPLETE_FEE_COVERAGE':
        status = 'DATA_INCOMPLETE_FEE_COVERAGE'
    else:
        status = 'DATA_INCOMPLETE_EXECUTION'
    return status, checks


def append_ledger(entry: dict) -> None:
    with (MISSION / 'LEDGER.jsonl').open('a') as fh:
        fh.write(json.dumps(entry, sort_keys=True) + '\n')


def update_state(status: str, *, session: str, result: dict) -> None:
    path = MISSION / 'STATE.json'
    state = json.loads(path.read_text())
    state['status'] = status
    state['last_checkpoint_utc'] = utc()
    state['progress_signature'] = f'autofinish {status} for session {session}'
    state['next_action'] = (
        'Review AUTOFINISH_RESULT.json and final evidence; do not rerun the frozen target-taker protocol. '
        'PnL remains PNL_PENDING and production NO-GO.'
    )
    state['autofinish'] = result
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + '\n')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', required=True)
    ap.add_argument('--start-epoch', required=True, type=float)
    ap.add_argument('--events', required=True)
    ap.add_argument('--deploy-dir', required=True)
    args = ap.parse_args()
    session = str(args.session)
    start_epoch = float(args.start_epoch)
    events = Path(args.events).resolve()
    deploy_dir = Path(args.deploy_dir).resolve()
    state_path = deploy_dir / 'AUTOFINISH_STATE.json'
    result_path = deploy_dir / 'AUTOFINISH_RESULT.json'
    lock_path = deploy_dir / 'AUTOFINISH.lock'
    lock_fh = lock_path.open('w')
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0
    if result_path.exists():
        return 0
    stage(state_path, 'waiting_for_stop', session_id=session, start_epoch=start_epoch)
    try:
        stop = wait_for_stop(events, start_epoch, state_path)
        gate = validate_stop(stop, start_epoch)
        stage(state_path, 'stop_detected', session_id=session, stop_gate=gate)
        if gate['status'] != 'PASS':
            result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1', 'status': 'DATA_INCOMPLETE_ADMISSION', 'reason': 'natural stop gate failed', 'stop_gate': gate, 'stop': stop}
            write_json(result_path, result)
            update_state('DATA_INCOMPLETE_ADMISSION', session=session, result=result)
            append_ledger({'event': 'autofinish_stop_gate_failed', 'ts': utc(), 'session_id': session, 'gate': gate})
            return 2
        wait_for_deploy_result(deploy_dir)
        stage(state_path, 'running_admission_finalizer', session_id=session)
        admission_result = run_finalizer(session, events, deploy_dir)
        admission = admission_result.get('admission') or {}
        stage(state_path, 'admission_finalized', session_id=session, exit_code=admission_result['exit_code'], status=admission.get('status'))
        if admission_result['exit_code'] != 0 or admission.get('status') != 'PASS':
            result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1', 'status': 'DATA_INCOMPLETE_ADMISSION', 'reason': 'admission failed', 'admission_dir': str(admission_result['admission_dir']), 'admission': admission}
            write_json(result_path, result)
            update_state('DATA_INCOMPLETE_ADMISSION', session=session, result=result)
            append_ledger({'event': 'autofinish_admission_failed', 'ts': utc(), 'session_id': session, 'admission_dir': str(admission_result['admission_dir']), 'status': admission.get('status')})
            return 3
        stage(state_path, 'target_taker_start', session_id=session)
        taker = run_target_taker(session, events, {**stop, 'start_received_ts': start_epoch}, admission_result['admission_dir'])
        status, checks = gate_result(taker.get('gate'), taker.get('audit'))
        result = {
            'schema': 'poly_weather.target_active_l2_autofinish_result_v1',
            'status': status,
            'session_id': session,
            'admission_dir': str(admission_result['admission_dir']),
            'admission_status': admission.get('status'),
            'taker': taker,
            'gate_checks': checks,
            'boundaries': {'private_lifecycle_queue_fees': 'DATA_BLOCKED', 'pnl': 'PNL_PENDING', 'production': 'NO-GO'},
            'finished_utc': utc(),
        }
        write_json(result_path, result)
        update_state(status, session=session, result=result)
        append_ledger({'event': 'autofinish_completed', 'ts': utc(), 'session_id': session, 'status': status, 'gate_status': (taker.get('gate') or {}).get('status'), 'audit_status': (taker.get('audit') or {}).get('status'), 'run_dir': taker.get('run_dir')})
        stage(state_path, 'completed', session_id=session, status=status)
        return 0 if status == 'COMPLETED' else 4
    except Exception as exc:
        result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1', 'status': 'DATA_INCOMPLETE', 'error': f'{type(exc).__name__}: {exc}', 'finished_utc': utc()}
        write_json(result_path, result)
        update_state('DATA_INCOMPLETE', session=session, result=result)
        append_ledger({'event': 'autofinish_error', 'ts': utc(), 'session_id': session, 'error': result['error']})
        stage(state_path, 'error', session_id=session, error=result['error'])
        return 5


if __name__ == '__main__':
    raise SystemExit(main())
