#!/usr/bin/env python3
"""Autonomous, honest completion after the a413 natural L2 stop.

Stages:
1. wait for exactly one natural stop boundary;
2. wait for a complete trade-coverage cycle covering the final journal universe;
3. stop the launchd-owned collector so evidence files are quiescent;
4. run the deterministic admission finalizer;
5. only if admission PASS, prepare and execute the frozen target-taker run once;
6. write AUTOFINISH_RESULT.json and append a ledger entry.

Any failure is recorded as DATA_INCOMPLETE, never retried or relaxed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
MISSION = Path(__file__).resolve().parent.parent
SESSION = 'a413acdcf39b487e8cb1199417e872dd'
START_EPOCH = 1795999449.8516061
EVENTS = ROOT / 'data/tape/l2' / f'events_20261130_{SESSION}.jsonl'
OUT = MISSION / 'artifacts/deploy_20261130T004409Z'
STATE = OUT / 'AUTOFINISH_STATE.json'
RESULT = OUT / 'AUTOFINISH_RESULT.json'
GT_COVERAGE = ROOT / 'data/tape/gt_coverage.jsonl'
FINALIZER = MISSION / 'artifacts' / 'finalize_target_active_session.py'
PREPARE = MISSION / 'artifacts' / 'prepare_target_taker_run.py'
RUNNER = MISSION / 'artifacts' / 'run_target_taker.py'
PYTHON = sys.executable


def utc(epoch: float | None = None) -> str:
    value = time.time() if epoch is None else float(epoch)
    return dt.datetime.fromtimestamp(value, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(message: str) -> None:
    print(f'{utc()} {message}', flush=True)


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def stage(name: str, **extra) -> None:
    value = {
        'schema': 'poly_weather.target_active_l2_autofinish_state_v1',
        'session_id': SESSION,
        'stage': name,
        'updated_utc': utc(),
        **extra,
    }
    write_json(STATE, value)
    log(f'stage={name} {json.dumps(extra, sort_keys=True)}')


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def read_boundaries():
    starts, stops = [], []
    with EVENTS.open() as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(row.get('schema', '')).endswith('boundary_v1') and str(row.get('session_id')) == SESSION:
                if row.get('boundary') == 'start':
                    starts.append(row)
                elif row.get('boundary') == 'stop':
                    stops.append(row)
    return starts, stops


def wait_for_stop(timeout_seconds: float = 93600.0) -> dict:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        starts, stops = read_boundaries()
        if len(starts) == 1 and len(stops) == 1:
            return stops[0]
        if len(starts) > 1 or len(stops) > 1:
            raise RuntimeError(f'boundary count ambiguous: start={len(starts)} stop={len(stops)}')
        time.sleep(60.0)
    raise RuntimeError('timed out waiting for natural stop boundary')


def final_universe_conditions(stop: dict) -> set[str]:
    journal_path = ROOT / 'data/tape/l2' / str(stop['membership_journal']['path'])
    journal = json.loads(journal_path.read_text())
    conditions = set()
    for epoch in journal.get('epochs') or []:
        for market in epoch.get('markets') or []:
            condition = str(market.get('conditionId') or '').strip().lower()
            if condition:
                conditions.add(condition)
    return conditions


def tail_json_lines(path: Path, max_bytes: int = 128 * 1024 * 1024):
    with path.open('rb') as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        offset = max(0, size - max_bytes)
        fh.seek(offset)
        data = fh.read()
    lines = data.splitlines()
    if offset:
        lines = lines[1:]
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            yield row


def wait_for_covering_cycle(final_conditions: set[str], *, timeout_seconds: float = 7200.0) -> dict:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        summaries = []
        receipts = defaultdict(dict)
        for row in tail_json_lines(GT_COVERAGE):
            schema = str(row.get('schema') or '')
            key = (str(row.get('run_id') or ''), row.get('cycle'))
            if schema == 'poly_weather.gt_cycle_coverage_v1':
                summaries.append(row)
            elif schema == 'poly_weather.gt_market_coverage_v1':
                condition = str(row.get('condition_id') or '').strip().lower()
                if condition:
                    receipts[key][condition] = row
        for summary in sorted(summaries, key=lambda row: float(row.get('finished_at_epoch') or 0), reverse=True):
            if summary.get('complete') is not True or summary.get('status') != 'complete':
                continue
            if int(summary.get('markets_complete') or 0) != int(summary.get('markets_planned') or -1):
                continue
            key = (str(summary.get('run_id') or ''), summary.get('cycle'))
            covered = set(receipts.get(key, {}))
            if final_conditions and final_conditions <= covered:
                return summary
        time.sleep(60.0)
    raise RuntimeError('timed out waiting for a complete trade-coverage cycle covering the final universe')


def stop_collector() -> dict:
    uid = os.getuid()
    commands = [
        ['launchctl', 'bootout', f'gui/{uid}/com.polyweather.research-collector'],
        ['launchctl', 'disable', f'gui/{uid}/com.polyweather.research-collector'],
    ]
    results = []
    for command in commands:
        proc = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        results.append({'command': command, 'exit_code': proc.returncode, 'stdout': proc.stdout})
        time.sleep(0.5)
    # Ensure no supervisor or child remains.
    for _ in range(30):
        pids = []
        for pattern in ('/scripts/research_collector.py run',
                        '/scripts/clob_l2_recorder.py',
                        '/scripts/recorder.py --minutes',
                        '/scripts/sweeper.py --minutes'):
            proc = subprocess.run(['pgrep', '-f', pattern], text=True, stdout=subprocess.PIPE)
            pids.extend(int(line) for line in proc.stdout.split() if line.strip().isdigit())
        if not pids:
            break
        for pid in set(pids):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        time.sleep(1.0)
    time.sleep(2.0)
    return {'commands': results, 'remaining': subprocess.run(
        ['pgrep', '-fl', 'research_collector.py run'], text=True,
        stdout=subprocess.PIPE).stdout.strip()}


def copy_trim_jsonl(src: Path, dst: Path) -> None:
    """Copy a static JSONL file and trim only a trailing partial line."""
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
        if index < 0:
            return
        fh.truncate(size - probe + index + 1)


def run_finalizer(stop: dict) -> dict:
    stop_epoch = float(stop['received_ts'])
    out_dir = MISSION / 'artifacts' / ('admission_' + utc(stop_epoch).replace(':', '').replace('-', ''))
    inputs_dir = out_dir / 'inputs'
    inputs_dir.mkdir(parents=True, exist_ok=True)
    for name in ('gt_coverage.jsonl', 'gt.jsonl', 'trades.jsonl', 'gt_participants.jsonl'):
        copy_trim_jsonl(ROOT / 'data/tape' / name, inputs_dir / name)
    command = [PYTHON, str(FINALIZER), '--session', SESSION,
               '--events', str(EVENTS), '--out-dir', str(out_dir),
               '--coverage', str(inputs_dir / 'gt_coverage.jsonl'),
               '--gt', str(inputs_dir / 'gt.jsonl'),
               '--trades', str(inputs_dir / 'trades.jsonl'),
               '--participants', str(inputs_dir / 'gt_participants.jsonl')]
    proc = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (out_dir / 'FINALIZE.stdout').write_text(proc.stdout)
    admission_path = out_dir / 'FINAL_ADMISSION.json'
    admission = json.loads(admission_path.read_text()) if admission_path.exists() else None
    return {'exit_code': proc.returncode, 'stdout': proc.stdout,
            'out_dir': str(out_dir), 'admission': admission}


def prepare_and_run(admission_result: dict, stop: dict) -> dict:
    admission_dir = Path(admission_result['out_dir'])
    stop_epoch = float(stop['received_ts'])
    run_id = 'target_active_taker_' + dt.datetime.fromtimestamp(
        stop_epoch, dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    prepare_cmd = [PYTHON, str(PREPARE), '--session', SESSION,
                   '--admission-dir', str(admission_dir),
                   '--events', str(EVENTS), '--start', repr(START_EPOCH),
                   '--stop', repr(stop_epoch), '--run-id', run_id]
    prep = subprocess.run(prepare_cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if prep.returncode != 0:
        return {'stage': 'prepare_failed', 'exit_code': prep.returncode,
                'stdout': prep.stdout}
    run_dir = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs' / run_id
    run_cmd = [PYTHON, str(RUNNER), str(run_dir)]
    proc = subprocess.run(run_cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (run_dir / 'RUNNER.stdout').write_text(proc.stdout)
    gate_path = run_dir / 'EXECUTION_GATE.json'
    audit_path = run_dir / 'audit' / 'PHASE5_INDEPENDENT_AUDIT.json'
    gate = json.loads(gate_path.read_text()) if gate_path.exists() else None
    audit = json.loads(audit_path.read_text()) if audit_path.exists() else None
    return {'stage': 'ran', 'exit_code': proc.returncode,
            'stdout': proc.stdout, 'run_dir': str(run_dir),
            'gate': gate, 'audit_status': (audit or {}).get('status'),
            'failed_checks': (audit or {}).get('failed_checks')}


def append_ledger(entry: dict) -> None:
    with (MISSION / 'LEDGER.jsonl').open('a') as fh:
        fh.write(json.dumps(entry, sort_keys=True) + '\n')


def update_state(result: dict) -> None:
    path = MISSION / 'STATE.json'
    try:
        state = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return
    state['status'] = result.get('status', 'DATA_INCOMPLETE')
    state['last_checkpoint_utc'] = utc()
    state['progress_signature'] = (
        f"Autofinish {result.get('status')} for session {SESSION}; "
        f"admission={result.get('admission_status')}; "
        f"taker={((result.get('taker') or {}).get('gate') or {}).get('status')}; "
        f"audit={((result.get('taker') or {}).get('audit_status'))}")
    state['next_action'] = (
        'Review AUTOFINISH_RESULT.json and final evidence; do not rerun the frozen '
        'target-taker protocol. PnL remains PNL_PENDING and production NO-GO.')
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + '\n')


def main() -> int:
    global SESSION, START_EPOCH, EVENTS, OUT, STATE, RESULT
    parser = argparse.ArgumentParser()
    parser.add_argument('--session', required=True)
    parser.add_argument('--start-epoch', required=True, type=float)
    parser.add_argument('--events', required=True)
    parser.add_argument('--out-dir', required=True)
    args = parser.parse_args()
    SESSION = str(args.session)
    START_EPOCH = float(args.start_epoch)
    EVENTS = Path(args.events).resolve()
    OUT = Path(args.out_dir).resolve()
    STATE = OUT / 'AUTOFINISH_STATE.json'
    RESULT = OUT / 'AUTOFINISH_RESULT.json'
    stage('waiting_for_stop')
    try:
        stop = wait_for_stop()
        duration = float(stop['received_ts']) - START_EPOCH
        stage('stop_detected', duration_seconds=duration,
              session_complete=stop.get('session_complete'),
              session_clean=stop.get('session_clean'))
        if duration < 86400.0 or stop.get('session_complete') is not True or stop.get('session_clean') is not True:
            result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1',
                      'status': 'DATA_INCOMPLETE_ADMISSION', 'reason': 'natural stop gates failed',
                      'stop_boundary': stop, 'duration_seconds': duration}
            write_json(RESULT, result)
            update_state(result)
            stage('failed', reason=result['reason'])
            return 2
        conditions = final_universe_conditions(stop)
        stage('waiting_for_covering_cycle', final_conditions=len(conditions))
        try:
            cycle = wait_for_covering_cycle(conditions, timeout_seconds=2700.0)
            stage('covering_cycle_found', cycle=cycle.get('cycle'), run_id=cycle.get('run_id'),
                  finished_at_epoch=cycle.get('finished_at_epoch'))
        except Exception as exc:
            cycle = None
            stage('covering_cycle_unavailable', error=f'{type(exc).__name__}: {exc}')
        stage('stopping_collector')
        collector = stop_collector()
        stage('collector_stopped', remaining=collector.get('remaining'))
        stage('running_admission_finalizer')
        admission_result = run_finalizer(stop)
        admission = admission_result.get('admission') or {}
        stage('admission_finalized', exit_code=admission_result['exit_code'],
              status=admission.get('status'), admission=admission.get('admission'),
              failed_checks=admission.get('checks') and [k for k, v in admission['checks'].items() if not v])
        if admission_result['exit_code'] != 0 or admission.get('status') != 'PASS':
            result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1',
                      'status': 'DATA_INCOMPLETE_ADMISSION',
                      'reason': 'admission failed',
                      'admission_dir': admission_result['out_dir'],
                      'admission': admission,
                      'duration_seconds': duration}
            write_json(RESULT, result)
            update_state(result)
            append_ledger({'event': 'autofinish_admission_failed', 'ts': utc(),
                           'session_id': SESSION, 'admission_dir': admission_result['out_dir'],
                           'status': admission.get('status')})
            return 3
        stage('target_taker_start')
        taker = prepare_and_run(admission_result, stop)
        gate = taker.get('gate') or {}
        audit_status = taker.get('audit_status')
        gate_status = gate.get('status')
        if gate_status == 'EXECUTION_GATE_PASSED' and audit_status == 'PASS':
            status = 'COMPLETED'
        elif gate_status in {
                'DATA_INCOMPLETE_REQUEST_COVERAGE', 'DATA_INCOMPLETE_SAMPLE',
                'DATA_INCOMPLETE_FEE_COVERAGE'}:
            status = gate_status
        elif audit_status not in (None, 'PASS'):
            status = 'DATA_INCOMPLETE_AUDIT'
        else:
            status = 'DATA_INCOMPLETE_EXECUTION'
        result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1',
                  'status': status,
                  'session_id': SESSION,
                  'duration_seconds': duration,
                  'admission_dir': admission_result['out_dir'],
                  'admission_status': admission.get('status'),
                  'taker': taker,
                  'boundaries': {'private_lifecycle_queue_fees': 'DATA_BLOCKED',
                                 'pnl': 'PNL_PENDING', 'production': 'NO-GO'},
                  'finished_utc': utc()}
        write_json(RESULT, result)
        update_state(result)
        append_ledger({'event': 'autofinish_completed', 'ts': utc(), 'session_id': SESSION,
                       'status': status, 'gate_status': gate.get('status'),
                       'audit_status': audit_status,
                       'run_dir': taker.get('run_dir')})
        stage('completed', status=status, gate_status=gate.get('status'),
              audit_status=audit_status)
        return 0 if status == 'COMPLETED' else 4
    except Exception as exc:
        result = {'schema': 'poly_weather.target_active_l2_autofinish_result_v1',
                  'status': 'DATA_INCOMPLETE', 'error': f'{type(exc).__name__}: {exc}',
                  'finished_utc': utc()}
        write_json(RESULT, result)
        update_state(result)
        stage('error', error=result['error'])
        return 5


if __name__ == '__main__':
    raise SystemExit(main())
