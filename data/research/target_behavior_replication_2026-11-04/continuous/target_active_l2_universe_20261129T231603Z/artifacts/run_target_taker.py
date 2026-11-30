#!/usr/bin/env python3
"""Execute one pre-registered target-taker confirmation run exactly once."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def run_step(name: str, command_file: str, *, cwd: Path) -> dict:
    command = (cwd / command_file).read_text().strip()
    if not command:
        raise SystemExit(f'empty command: {command_file}')
    started = time_now()
    proc = subprocess.run(
        ['/bin/zsh', '-lc', command], cwd=str(cwd), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    stdout_path = cwd / f'{name}.stdout'
    stdout_path.write_text(proc.stdout)
    result = {
        'name': name, 'command': command, 'cwd': str(cwd),
        'exit_code': proc.returncode, 'started_utc': started,
        'finished_utc': time_now(), 'stdout_path': str(stdout_path),
    }
    if proc.returncode != 0:
        raise RuntimeError(f'{name} failed with exit {proc.returncode}: {proc.stdout[-2000:]}')
    return result


def time_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit('usage: run_target_taker.py <run_dir>')
    run = Path(sys.argv[1]).resolve()
    prereg_path = run / 'PREREG.json'
    prereg = json.loads(prereg_path.read_text())
    expected = (run / 'PREREG.sha256').read_text().split()[0]
    if sha(prereg_path) != expected:
        raise SystemExit('PREREG hash mismatch')
    status_path = run / 'RUN_STATUS.json'
    status = json.loads(status_path.read_text())
    if status.get('status') != 'PREREGISTERED':
        raise SystemExit(f"run is not in PREREGISTERED state: {status.get('status')}")
    status.update({'status': 'RUNNING', 'started_utc': time_now()})
    write_json(status_path, status)
    steps = []
    try:
        steps.append(run_step('activity', 'ACTIVITY_COMMAND.txt', cwd=ROOT))
        activity_path = run / 'TARGET_ACTIVITY_TARGET.jsonl'
        receipt = json.loads((run / 'TARGET_ACTIVITY_RECEIPT.json').read_text())
        activity_rows = read_jsonl(activity_path) if activity_path.exists() else []
        if not (receipt.get('complete') is True
                and receipt.get('next_offset_proof') == 'cursor_exhausted'
                and receipt.get('errors') == []
                and receipt.get('row_count') == len(activity_rows)):
            raise RuntimeError(f'activity receipt incomplete: {receipt}')
        steps.append(run_step('chain', 'CHAIN_COMMAND.txt', cwd=ROOT))
        chain_result = json.loads((run / 'chain_lifecycle' / 'result.json').read_text())
        if chain_result.get('kind') != 'target_order_lifecycle_audit_v1':
            raise RuntimeError('unexpected chain result kind')
        steps.append(run_step('select', 'SELECT_SIGNALS_COMMAND.txt', cwd=run))
        selection = json.loads((run / 'SIGNAL_SELECTION.json').read_text())
        signals_path = run / 'SIGNALS.jsonl'
        signals = read_jsonl(signals_path)
        if selection.get('fresh_cheap_yes_primary') != len(signals):
            raise RuntimeError('signal selection count mismatch')

        implementation = {
            'schema': 'poly_weather.target_active_taker_execution_implementation_v1',
            'created_utc': time_now(),
            'implementation_is_rule_following_not_rule_selection': True,
            'rule_freeze': 'PREREG.json',
            'artifacts': {
                'activity': {'path': activity_path.relative_to(ROOT).as_posix(), 'sha256': sha(activity_path), 'bytes': activity_path.stat().st_size},
                'orders': {'path': (run / 'chain_lifecycle' / 'orders.jsonl').relative_to(ROOT).as_posix(), 'sha256': sha(run / 'chain_lifecycle' / 'orders.jsonl'), 'bytes': (run / 'chain_lifecycle' / 'orders.jsonl').stat().st_size},
                'prereg': {'path': prereg_path.relative_to(ROOT).as_posix(), 'sha256': sha(prereg_path), 'bytes': prereg_path.stat().st_size},
                'protocol': {'path': (run / 'PROTOCOL_PARENT.md').relative_to(ROOT).as_posix(), 'sha256': sha(run / 'PROTOCOL_PARENT.md'), 'bytes': (run / 'PROTOCOL_PARENT.md').stat().st_size},
                'replay_implementation': {'path': (run / 'REPLAY_L2.py').relative_to(ROOT).as_posix(), 'sha256': sha(run / 'REPLAY_L2.py'), 'bytes': (run / 'REPLAY_L2.py').stat().st_size},
                'selector_implementation': {'path': 'scripts/d40_select_signals.py', 'sha256': sha(ROOT / 'scripts/d40_select_signals.py')},
                'selector_run_copy': {'path': (run / 'SELECT_SIGNALS.py').relative_to(ROOT).as_posix(), 'sha256': sha(run / 'SELECT_SIGNALS.py'), 'bytes': (run / 'SELECT_SIGNALS.py').stat().st_size},
                'selector_test': {'path': 'scripts/test_d40_select_signals.py', 'sha256': sha(ROOT / 'scripts/test_d40_select_signals.py')},
                'signals': {'path': signals_path.relative_to(ROOT).as_posix(), 'sha256': sha(signals_path), 'bytes': signals_path.stat().st_size},
            },
        }
        write_json(run / 'IMPLEMENTATION.json', implementation)

        steps.append(run_step('replay', 'REPLAY_COMMAND.txt', cwd=run))
        gate = json.loads((run / 'EXECUTION_GATE.json').read_text())
        steps.append(run_step('audit', 'AUDIT_COMMAND.txt', cwd=run))
        audit = json.loads((run / 'audit' / 'PHASE5_INDEPENDENT_AUDIT.json').read_text())
        status.update({
            'status': 'COMPLETED',
            'finished_utc': time_now(),
            'gate_status': gate.get('status'),
            'audit_status': audit.get('status'),
            'check_count': len(audit.get('checks') or {}),
            'failed_checks': audit.get('failed_checks'),
            'production': 'NO-GO',
            'steps': steps,
        })
        write_json(status_path, status)
        print(json.dumps({
            'status': 'COMPLETED',
            'gate': gate,
            'audit_status': audit.get('status'),
            'failed_checks': audit.get('failed_checks'),
            'checks': len(audit.get('checks') or {}),
        }, indent=2, sort_keys=True))
        return 0 if audit.get('status') == 'PASS' else 1
    except Exception as exc:
        status.update({
            'status': 'FAILED', 'finished_utc': time_now(),
            'error': f'{type(exc).__name__}: {exc}', 'steps': steps,
            'production': 'NO-GO',
        })
        write_json(status_path, status)
        print(json.dumps(status, indent=2, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
