#!/usr/bin/env python3
"""Durable read-only monitor for the target-active L2 confirmation session."""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
MISSION = Path(__file__).resolve().parent.parent
SESSION = 'a413acdcf39b487e8cb1199417e872dd'
START_EPOCH = 1795999449.8516061
EVENTS = ROOT / 'data/tape/l2' / f'events_20261130_{SESSION}.jsonl'
STATUS = ROOT / 'data/lake/l2_status.json'
OUT = MISSION / 'artifacts/deploy_20261130T004409Z'
CHECKPOINTS = OUT / 'SESSION_CHECKPOINTS.jsonl'
INTERVAL = 300.0


def load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def find_boundaries():
    result = []
    if not EVENTS.exists():
        return result
    with EVENTS.open() as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(row.get('schema', '')).endswith('boundary_v1'):
                result.append(row)
    return result


def check_once() -> int | None:
    now = time.time()
    status = load_json(STATUS) or {}
    actual = status.get('session_id')
    cache = status.get('cache_stats') or {}
    checkpoint = {
        'checked_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now)),
        'elapsed_seconds': round(now - START_EPOCH, 3),
        'session_id': actual,
        'status': status.get('status'),
        'registered_tokens': status.get('registered_tokens'),
        'ready_tokens': status.get('ready_tokens'),
        'fee_schedule_status': status.get('fee_schedule_status'),
        'connections': status.get('connections'),
        'gaps': status.get('gaps'),
        'reconnects': status.get('reconnects'),
        'errors': len(status.get('errors') or []),
        'events_written': status.get('events_written'),
        'stale_changes': cache.get('stale_changes'),
        'server_time_regressions': cache.get('server_time_regressions'),
        'reconciled_stale_snapshots': cache.get('reconciled_stale_snapshots'),
        'superseded_deltas': cache.get('superseded_deltas'),
        'large_server_time_regressions': cache.get('large_server_time_regressions'),
        'repair_required_tokens': cache.get('repair_required_tokens'),
        'stale_cache_skips': status.get('stale_cache_skips'),
        'manifest_sha256': status.get('manifest_sha256'),
    }
    with CHECKPOINTS.open('a') as fh:
        fh.write(json.dumps(checkpoint, sort_keys=True) + '\n')
        fh.flush()
        os.fsync(fh.fileno())

    boundaries = find_boundaries()
    stop = next((row for row in boundaries if row.get('boundary') == 'stop'), None)
    if stop is not None:
        report = {
            'schema': 'poly_weather.target_active_l2_monitor_result_v1',
            'session_id': SESSION,
            'result': 'STOPPED',
            'stop_boundary': stop,
            'duration_seconds': round(float(stop.get('received_ts', 0)) - START_EPOCH, 3),
            'natural_duration_ok': float(stop.get('received_ts', 0)) - START_EPOCH >= 86400.0,
            'session_complete': stop.get('session_complete'),
            'session_clean': stop.get('session_clean'),
            'checked_utc': checkpoint['checked_utc'],
        }
        (OUT / 'SESSION_MONITOR_RESULT.json').write_text(
            json.dumps(report, indent=2, sort_keys=True) + '\n')
        print(json.dumps(report, sort_keys=True), flush=True)
        return 0 if (report['natural_duration_ok']
                     and report['session_complete'] is True
                     and report['session_clean'] is True) else 2
    if actual not in (None, SESSION):
        report = {
            'schema': 'poly_weather.target_active_l2_monitor_result_v1',
            'session_id': SESSION,
            'result': 'SESSION_CHANGED',
            'observed_session_id': actual,
            'checked_utc': checkpoint['checked_utc'],
        }
        (OUT / 'SESSION_MONITOR_RESULT.json').write_text(
            json.dumps(report, indent=2, sort_keys=True) + '\n')
        print(json.dumps(report, sort_keys=True), flush=True)
        return 3
    if now - START_EPOCH > 86400.0 + 7200.0:
        report = {
            'schema': 'poly_weather.target_active_l2_monitor_result_v1',
            'session_id': SESSION,
            'result': 'TIMEOUT',
            'checked_utc': checkpoint['checked_utc'],
        }
        (OUT / 'SESSION_MONITOR_RESULT.json').write_text(
            json.dumps(report, indent=2, sort_keys=True) + '\n')
        print(json.dumps(report, sort_keys=True), flush=True)
        return 4
    return None


def main() -> int:
    global SESSION, START_EPOCH, EVENTS, OUT, CHECKPOINTS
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
    CHECKPOINTS = OUT / 'SESSION_CHECKPOINTS.jsonl'
    CHECKPOINTS.parent.mkdir(parents=True, exist_ok=True)
    print('monitor_start', time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), flush=True)
    while True:
        try:
            result = check_once()
            if result is not None:
                return result
        except Exception as exc:
            print('monitor_error', type(exc).__name__, str(exc), flush=True)
            import traceback
            traceback.print_exc()
            time.sleep(60.0)
            continue
        time.sleep(INTERVAL)


if __name__ == '__main__':
    raise SystemExit(main())
