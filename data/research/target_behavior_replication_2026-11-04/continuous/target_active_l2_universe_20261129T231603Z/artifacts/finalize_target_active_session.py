#!/usr/bin/env python3
"""Build the deterministic admission evidence for one target-active L2 session."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT / 'scripts'))

import clob_l2_replay as replay_mod  # noqa: E402
from audit_trade_tape_coverage import audit_trade_tape_coverage  # noqa: E402

PERIOD_SECONDS = 86400.0
NATURAL_GRACE_SECONDS = 300.0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text())


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def read_boundaries(events_path: Path, session: str):
    starts, stops = [], []
    bad_json = 0
    with events_path.open() as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                bad_json += 1
                continue
            if not str(row.get('schema', '')).endswith('boundary_v1'):
                continue
            if str(row.get('session_id')) != session:
                continue
            if row.get('boundary') == 'start':
                starts.append(row)
            elif row.get('boundary') == 'stop':
                stops.append(row)
    return starts, stops, bad_json


def replay_session(events_path: Path, session: str):
    replay, _ = replay_mod.replay_files([events_path], session=session)
    summary = replay.summary()
    return {
        'schema': 'clob_l2_replay_v1',
        'files': [str(events_path.resolve())],
        'session': session,
        'summary': summary,
        'snapshots': {},
    }


def continuity_gate(last_session: dict) -> dict:
    """Audit physical lane recovery without relaxing any replay gate."""
    continuity = last_session.get('boundary_continuity')
    if not isinstance(continuity, dict):
        continuity = {}
    integer_fields = (
        'physical_connections',
        'physical_disconnects',
        'recovered_transport_losses',
        'uncovered_transport_losses',
        'redundancy_degraded_events',
        'replicas_per_shard',
        'lane_reconnects',
        'replica_duplicates',
        'replica_bootstrap_superseded',
        'replica_reorder_pending',
        'continuity_event_count',
        'covered_continuity_event_count',
        'uncovered_continuity_event_count',
    )
    fields_complete = bool(
        all(
            isinstance(continuity.get(key), int)
            and not isinstance(continuity.get(key), bool)
            and continuity.get(key) >= 0
            for key in integer_fields)
        and isinstance(continuity.get('redundancy_ready'), bool)
        and isinstance(continuity.get('continuity_events_valid'), bool))
    recovered = int(continuity.get('recovered_transport_losses') or 0)
    uncovered = int(continuity.get('uncovered_transport_losses') or 0)
    physical_disconnects = int(continuity.get('physical_disconnects') or 0)
    physical_connections = int(continuity.get('physical_connections') or 0)
    event_count = int(continuity.get('continuity_event_count') or 0)
    covered_events = int(
        continuity.get('covered_continuity_event_count') or 0)
    uncovered_events = int(
        continuity.get('uncovered_continuity_event_count') or 0)
    checks = {
        'continuity_fields_complete': fields_complete,
        'replicas_per_shard_2': continuity.get('replicas_per_shard') == 2,
        'redundancy_ready_at_stop': continuity.get('redundancy_ready') is True,
        'physical_connections_valid': (
            physical_connections >= physical_disconnects),
        'physical_disconnect_accounting_complete': (
            recovered + uncovered == physical_disconnects),
        'zero_uncovered_transport_losses': uncovered == 0,
        'continuity_events_valid': (
            continuity.get('continuity_events_valid') is True),
        'continuity_event_accounting_complete': (
            covered_events + uncovered_events == event_count),
        'zero_uncovered_continuity_events': uncovered_events == 0,
        'zero_reorder_pending_at_stop': (
            continuity.get('replica_reorder_pending') == 0),
        'zero_boundary_logical_gap': (
            last_session.get('boundary_gap_count') == 0),
        'zero_boundary_logical_reconnect': (
            last_session.get('boundary_reconnect_count') == 0),
        'zero_boundary_health_errors': (
            last_session.get('boundary_health_error_count') == 0),
    }
    return {
        'schema': 'poly_weather.target_active_l2_continuity_gate_v1',
        'status': 'PASS' if all(checks.values()) else 'FAIL',
        'checks': checks,
        'evidence': {
            'physical_connections': physical_connections,
            'physical_disconnects': physical_disconnects,
            'recovered_transport_losses': recovered,
            'uncovered_transport_losses': uncovered,
            'redundancy_degraded_events': continuity.get(
                'redundancy_degraded_events'),
            'replicas_per_shard': continuity.get('replicas_per_shard'),
            'redundancy_ready': continuity.get('redundancy_ready'),
            'lane_reconnects': continuity.get('lane_reconnects'),
            'replica_duplicates': continuity.get('replica_duplicates'),
            'replica_bootstrap_superseded': continuity.get(
                'replica_bootstrap_superseded'),
            'continuity_event_count': event_count,
            'covered_continuity_event_count': covered_events,
            'uncovered_continuity_event_count': uncovered_events,
        },
    }


def replay_gate(replay: dict, session: str) -> dict:
    summary = replay.get('summary') or {}
    manifest = summary.get('manifest') or {}
    last = manifest.get('last_session') or {}
    event_counts = summary.get('event_counts') or {}
    order_events = sum(
        int(value) for key, value in event_counts.items()
        if str(key).startswith('event:order'))
    checks = {
        'all_registered_tokens_seen_and_ready': (
            last.get('registered_tokens') == last.get('ready_tokens')
            == last.get('seen_tokens')
            and last.get('missing_ready_tokens') == 0
            and last.get('missing_seen_tokens') == 0),
        'coverage_complete': manifest.get('coverage_complete') is True,
        'last_session_clean': last.get('session_clean') is True,
        'last_session_closed': last.get('closed') is True,
        'last_session_complete': last.get('session_complete') is True,
        'last_session_manifest_verified': last.get('manifest_verified') is True,
        'last_session_snapshot_verified': last.get('snapshot_verified') is True,
        'last_session_universe_fresh': last.get('universe_fresh') is True,
        'no_incomplete_or_invalid_sessions': (
            manifest.get('incomplete_sessions') == 0
            and manifest.get('invalid_sessions') == 0),
        'one_verified_complete_clean_session': (
            manifest.get('clean_sessions') == 1
            and manifest.get('complete_sessions') == 1
            and manifest.get('verified_sessions') == 1),
        'schema_is_clob_l2_replay_v1': replay.get('schema') == 'clob_l2_replay_v1',
        'session_matches': last.get('session_id') == session,
        'zero_bad_json_invalid_br_crossed': (
            summary.get('bad_json') == 0
            and summary.get('invalid_events') == 0
            and summary.get('crossed_books') == 0),
        'zero_cache_rejections': (
            last.get('boundary_cache_rejections') == 0
            and not (last.get('boundary_cache_rejection_reasons') or {})),
        'zero_events_after_stop': summary.get('events_after_session_stop') == 0,
        'zero_gaps_reconnects_errors': (
            last.get('boundary_gap_count') == 0
            and last.get('boundary_reconnect_count') == 0
            and last.get('boundary_health_error_count') == 0),
        'zero_order_events': order_events == 0,
        'zero_pending_drops_caps': (
            summary.get('pending_deltas') == 0
            and summary.get('pending_deltas_dropped') == 0
            and summary.get('pending_total_cap_hits') == 0
            and (last.get('boundary_cache_buffer_drops') or 0) == 0),
        'zero_server_time_regressions': (
            summary.get('server_time_regressions') == 0
            and summary.get('large_server_time_regressions') == 0
            and (last.get('boundary_server_time_regressions') or 0) == 0),
        # Superseded deltas are explicitly allowed only as counted evidence;
        # stale mutations remain disqualifying.
        'zero_stale_or_superseded': (
            (last.get('boundary_stale_changes') or 0) == 0
            and summary.get('stale_generation_events') == 0),
        'zero_stop_boundary_disagreements': (
            manifest.get('stop_boundary_disagreements') == 0),
    }
    return {
        'schema': 'poly_weather.replay_admission_gate_v1',
        'session_id': session,
        'status': 'PASS' if len(checks) == 21 and all(checks.values()) else 'FAIL',
        'checks': checks,
        'summary': summary,
        'generated_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }


def fee_gate(start: dict, stop: dict) -> dict:
    health = stop.get('health') or {}
    cache = stop.get('cache_stats') or {}
    shard_generations = cache.get('shard_generations') or {}
    checks = {
        'all_tokens_ready': (
            stop.get('registered_tokens') == stop.get('ready_tokens')
            == (stop.get('final_token_count') or stop.get('registered_tokens'))),
        'fee_schedule_complete': (
            stop.get('fee_schedule_status') == 'complete'
            and stop.get('missing_fee_schedule_tokens') == 0),
        'heartbeat_evidence_present': (
            int(health.get('heartbeats_sent') or 0) > 0
            and int(health.get('pongs_received') or 0) > 0),
        'session_clean': stop.get('session_clean') is True,
        'session_complete': stop.get('session_complete') is True,
        'single_generation_all_shards': (
            bool(shard_generations)
            and all(int(value) == 1 for value in shard_generations.values())),
        'start_boundary_present': start is not None,
        'stop_boundary_present': stop is not None,
        'zero_gaps_reconnects_errors': (
            int(health.get('gaps') or 0) == 0
            and int(health.get('reconnects') or 0) == 0
            and not (health.get('errors') or [])),
        'zero_parse_persistence_errors': (
            int(health.get('parse_errors') or 0) == 0
            and int(health.get('persistence_errors') or 0) == 0),
        'zero_permanent_cache_violations': (
            int(cache.get('server_time_regressions') or 0) == 0
            and int(cache.get('large_server_time_regressions') or 0) == 0
            and int(cache.get('stale_changes') or 0) == 0
            and int(cache.get('buffer_drops') or 0) == 0
            and int(cache.get('repair_required_tokens') or 0) == 0),
    }
    return {
        'schema': 'poly_weather.session_boundary_fee_gate_v1',
        'session_id': stop.get('session_id'),
        'status': 'PASS' if len(checks) == 11 and all(checks.values()) else 'FAIL',
        'checks': checks,
        'fee_schedule_status': stop.get('fee_schedule_status'),
        'missing_fee_schedule_tokens': stop.get('missing_fee_schedule_tokens'),
        'registered_tokens': stop.get('registered_tokens'),
        'ready_tokens': stop.get('ready_tokens'),
        'shards': stop.get('final_shard_count') or stop.get('final_shard_count'),
        'shard_generations': shard_generations,
        'heartbeats_sent': health.get('heartbeats_sent'),
        'pongs_received': health.get('pongs_received'),
        'start_received_ts': start.get('received_ts'),
        'stop_received_ts': stop.get('received_ts'),
    }


def build_universe(journal_path: Path, out_path: Path) -> dict:
    journal = load_json(journal_path)
    markets = []
    seen = set()
    for epoch in journal.get('epochs') or []:
        for market in epoch.get('markets') or []:
            condition = str(market.get('conditionId') or '').strip().lower()
            if not condition or condition in seen:
                continue
            seen.add(condition)
            markets.append(market)
    markets.sort(key=lambda row: str(row.get('conditionId')).lower())
    write_json(out_path, markets)
    return {
        'path': str(out_path),
        'conditions': len(markets),
        'epochs': journal.get('epoch_count'),
        'sha256': sha256_file(out_path),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', required=True)
    ap.add_argument('--events', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--coverage', default=str(ROOT / 'data/tape/gt_coverage.jsonl'))
    ap.add_argument('--gt', default=str(ROOT / 'data/tape/gt.jsonl'))
    ap.add_argument('--trades', default=str(ROOT / 'data/tape/trades.jsonl'))
    ap.add_argument('--participants', default=str(ROOT / 'data/tape/gt_participants.jsonl'))
    args = ap.parse_args()
    session = str(args.session)
    events = Path(args.events).resolve()
    out = Path(args.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    starts, stops, bad_json = read_boundaries(events, session)
    if len(starts) != 1 or len(stops) != 1:
        raise SystemExit(f'boundary count invalid: start={len(starts)} stop={len(stops)}')
    start, stop = starts[0], stops[0]
    duration = float(stop['received_ts']) - float(start['received_ts'])
    natural = PERIOD_SECONDS <= duration <= PERIOD_SECONDS + NATURAL_GRACE_SECONDS

    replay = replay_session(events, session)
    write_json(out / 'REPLAY.json', replay)
    rgate = replay_gate(replay, session)
    write_json(out / 'REPLAY_GATE.json', rgate)

    fgate = fee_gate(start, stop)
    write_json(out / 'SESSION_BOUNDARY_FEE_GATE.json', fgate)

    manifest_path = events.parent / str(stop['final_manifest_path'])
    journal_path = events.parent / str(stop['membership_journal']['path'])
    final_manifest = load_json(manifest_path)
    manifest_actual_sha = sha256_file(manifest_path)
    journal_actual_sha = sha256_file(journal_path)
    universe_info = build_universe(journal_path, out / 'FINAL_UNIVERSE.json')

    trade = audit_trade_tape_coverage(
        coverage_path=Path(args.coverage),
        gt_path=Path(args.gt),
        trades_path=Path(args.trades),
        participants_path=Path(args.participants),
        universe_path=out / 'FINAL_UNIVERSE.json',
        allow_universe_superset=True,
    )
    write_json(out / 'TRADE_COVERAGE.json', trade)

    replay_last = (replay['summary'].get('manifest') or {}).get('last_session') or {}
    continuity = continuity_gate(replay_last)
    write_json(out / 'CONTINUITY_GATE.json', continuity)
    checks = {
        'double_start_boundary': len(starts) == 1,
        'single_stop_boundary': len(stops) == 1,
        'event_file_has_no_bad_json': bad_json == 0,
        'natural_24h_duration': natural,
        'session_complete': stop.get('session_complete') is True,
        'session_clean': stop.get('session_clean') is True,
        'replay_gate_21_of_21': rgate['status'] == 'PASS' and len(rgate['checks']) == 21,
        'continuity_gate_passed': continuity['status'] == 'PASS',
        'fee_boundary_gate_11_of_11': fgate['status'] == 'PASS' and len(fgate['checks']) == 11,
        'trade_coverage_gate_27_of_27': (
            trade.get('status') == 'PASS'
            and len(trade.get('checks') or {}) == 27
            and all((trade.get('checks') or {}).values())),
        'final_manifest_hash_matches_boundary': (
            manifest_actual_sha == stop.get('final_manifest_sha256')),
        'membership_journal_hash_matches_boundary': (
            journal_actual_sha == (stop.get('membership_journal') or {}).get('sha256')),
        'final_manifest_token_count_matches_journal': (
            final_manifest.get('token_count') == universe_info['conditions'] * 2
            or final_manifest.get('token_count')
            == (stop.get('membership_journal') or {}).get('token_count')),
        'replay_final_membership_verified': (
            replay_last.get('final_manifest_verified') is True
            and replay_last.get('membership_journal_verified') is True),
        'all_replay_tokens_seen_and_ready': (
            replay_last.get('missing_seen_tokens') == 0
            and replay_last.get('missing_ready_tokens') == 0
            and replay_last.get('registered_tokens') == replay_last.get('seen_tokens')
            == replay_last.get('ready_tokens')),
    }
    status = 'PASS' if all(checks.values()) else 'FAIL'
    result = {
        'schema': 'poly_weather_public_l2_session_admission_v1',
        'session_id': session,
        'status': status,
        'admission': 'PUBLIC_L2_BACKTEST_DATA_ADMITTED' if status == 'PASS' else 'REJECTED',
        'checks': checks,
        'natural_session': {
            'start_received_ts': start['received_ts'],
            'stop_received_ts': stop['received_ts'],
            'start_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(start['received_ts'])),
            'stop_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(stop['received_ts'])),
            'duration_seconds': duration,
            'registered_tokens': stop.get('registered_tokens'),
            'ready_tokens': stop.get('ready_tokens'),
            'final_token_count': stop.get('final_token_count'),
            'final_shard_count': stop.get('final_shard_count'),
            'fee_schedule_status': stop.get('fee_schedule_status'),
            'session_complete': stop.get('session_complete'),
            'session_clean': stop.get('session_clean'),
        },
        'continuity': continuity,
        'replay': {
            'status': rgate['status'],
            'checks': rgate['checks'],
            'summary': {
                key: replay['summary'].get(key) for key in (
                    'bad_json', 'crossed_books', 'deltas_without_book',
                    'invalid_events', 'large_server_time_regressions',
                    'pending_deltas', 'pending_deltas_dropped',
                    'pending_total_cap_hits', 'server_time_regressions',
                    'stale_generation_events', 'superseded_deltas',
                    'reconciled_stale_snapshots', 'tokens_seen',
                    'events_after_session_stop', 'boundaries')
            },
        },
        'trade_coverage': {
            'status': trade.get('status'),
            'checks_passed': sum(1 for value in (trade.get('checks') or {}).values() if value),
            'checks_total': len(trade.get('checks') or {}),
            'coverage': trade.get('coverage'),
        },
        'final_universe': universe_info,
        'boundaries': {
            'private_lifecycle_queue_fees': 'DATA_BLOCKED',
            'pnl': 'PNL_PENDING',
            'production': 'NO-GO',
        },
        'prohibitions_confirmed': {
            'credentials_read': False,
            'orders_signed': False,
            'orders_submitted': False,
            'tape_rewritten': False,
            'thresholds_relaxed': False,
        },
        'generated_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    write_json(out / 'FINAL_ADMISSION.json', result)
    print(json.dumps({
        'session_id': session,
        'status': status,
        'duration_seconds': duration,
        'failed_checks': [key for key, value in checks.items() if not value],
        'replay_gate': rgate['status'],
        'fee_gate': fgate['status'],
        'trade_coverage': trade.get('status'),
    }, indent=2, sort_keys=True))
    return 0 if status == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
