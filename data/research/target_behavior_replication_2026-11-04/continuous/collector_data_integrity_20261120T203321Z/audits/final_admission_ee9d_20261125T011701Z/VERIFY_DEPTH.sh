#!/bin/zsh
set -euo pipefail
if [[ $# -ne 4 ]]; then
  echo "usage: $0 DEPTH.jsonl DEPTH.summary.json DEPTH_GATE.json UNIVERSE_SNAPSHOT.json" >&2
  exit 2
fi
python3 - "$1" "$2" "$3" "$4" <<'PY'
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

DEPTH, SUMMARY, OUTPUT, UNIVERSE = map(Path, sys.argv[1:5])
SESSION = 'ee9dd64dfeaa4d1ebbfafad8cf64bdf2'
START = 1795558567.799967
STOP = 1795569360.3717859
MANIFEST_SHA = 'd0f62b46c6ddd8301bb268092613207ade99f7aafeeaa09d85b7054c659f030e'
UNIVERSE_SHA = 'a20ddc6a52bc3859ae9317aac6ea4bb27ff5550d89371f626b4c3d0bdfcbc929'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def levels_ok(raw, side):
    if not isinstance(raw, list):
        return False
    prices = []
    for level in raw:
        if not isinstance(level, dict):
            return False
        try:
            price = float(level['price'])
            size = float(level['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return False
        if not (math.isfinite(price) and 0 <= price <= 1 and
                math.isfinite(size) and size > 0):
            return False
        prices.append(price)
    return len(prices) == len(set(prices))


summary = json.loads(SUMMARY.read_text())
universe_doc = json.loads(UNIVERSE.read_text())
universe_rows = universe_doc.get('rows') if isinstance(universe_doc, dict) else universe_doc
if not isinstance(universe_rows, list):
    raise SystemExit('universe snapshot has no rows')
universe_conditions = {
    str(row.get('conditionId') or row.get('condition_id') or '').lower()
    for row in universe_rows if isinstance(row, dict)
}
universe_conditions.discard('')
summary_checks = {
    'schema': summary.get('schema') == 'poly_weather_l2_depth_tape_summary_v1',
    'session': summary.get('session') == SESSION,
    'min_received_ts_absent': summary.get('min_received_ts') is None,
    'max_received_ts': summary.get('max_received_ts') == STOP,
    'books_min_ts': summary.get('books_min_ts') == START,
    'books_max_ts': summary.get('books_max_ts') == STOP,
    'rows_positive': isinstance(summary.get('rows'), int) and summary.get('rows') > 0,
    'depth_available_positive': isinstance(summary.get('depth_available'), int) and summary.get('depth_available') > 0,
    'depth_missing_zero': summary.get('depth_missing') == 0,
    'in_scope_depth_missing_zero': summary.get('in_scope_depth_missing') == 0,
    'in_scope_depth_available_equals_nonempty': summary.get('in_scope_depth_available') == summary.get('in_scope_nonempty_rows'),
    'in_scope_top_mismatches_zero': summary.get('in_scope_top_mismatches') == 0,
    'in_scope_depth_coverage_one': summary.get('in_scope_depth_coverage') == 1.0,
    'missing_conditions_empty': summary.get('missing_conditions') == [],
    'unordered_events_zero': summary.get('l2_unordered_events') == 0,
    'unordered_tokens_zero': summary.get('l2_unordered_tokens') == 0,
    'l2_event_source_exact': any(Path(p).name == f'events_20261124_{SESSION}.jsonl' for p in (summary.get('l2_events') or [])),
}

rows = 0
empty_rows = 0
in_scope_rows = 0
in_scope_empty_rows = 0
in_scope_nonempty_rows = 0
available_rows = 0
missing_rows = 0
top_mismatches = 0
parse_errors = 0
out_of_scope_empty_rows = 0
out_of_scope_nonempty_rows = 0
out_of_scope_disallowed = 0
row_errors = []
cause_counts = Counter()
source_counts = Counter()
proof_counts = Counter()
for lineno, line in enumerate(DEPTH.open(encoding='utf-8'), 1):
    if not line.strip():
        continue
    rows += 1
    try:
        row = json.loads(line)
    except json.JSONDecodeError as exc:
        parse_errors += 1
        if len(row_errors) < 50:
            row_errors.append(f'line {lineno}: invalid JSON: {exc}')
        continue
    if not isinstance(row, dict):
        parse_errors += 1
        if len(row_errors) < 50:
            row_errors.append(f'line {lineno}: row is not an object')
        continue
    cond = str(row.get('cond') or '').lower()
    try:
        row_ts = float(row.get('ts'))
    except (TypeError, ValueError, OverflowError):
        row_ts = float('nan')
    if not (finite(row_ts) and START <= row_ts <= STOP):
        if len(row_errors) < 50:
            row_errors.append(f'line {lineno}: row timestamp outside frozen session')
    if row.get('empty') is True:
        empty_rows += 1
    if cond not in universe_conditions:
        if row.get('empty') is True:
            out_of_scope_empty_rows += 1
        else:
            out_of_scope_nonempty_rows += 1
            reason = str(row.get('depth_missing_reason') or '')
            if row.get('depth_available') is not False or reason != 'condition absent from universe':
                out_of_scope_disallowed += 1
                if len(row_errors) < 50:
                    row_errors.append(f'line {lineno}: out-of-scope row carries usable or unexplained depth')
        continue
    in_scope_rows += 1
    if row.get('empty') is True:
        in_scope_empty_rows += 1
        continue
    in_scope_nonempty_rows += 1
    reason = str(row.get('depth_missing_reason') or '')
    if row.get('depth_available') is not True:
        missing_rows += 1
        if reason.startswith('top mismatch:'):
            top_mismatches += 1
        continue
    available_rows += 1
    source = str(row.get('depth_source') or '')
    cause = str(row.get('book_depth_source') or '')
    source_counts[source] += 1
    cause_counts[cause] += 1
    proof_counts[str(row.get('yes_depth_proof'))] += 1
    proof_counts[str(row.get('no_depth_proof'))] += 1
    checks = [
        ('depth_causal_complete', row.get('depth_causal_complete') is True),
        ('depth_not_synthetic', row.get('depth_synthetic') is False),
        ('session_ids_exact', row.get('depth_session_ids') == [SESSION, SESSION]),
        ('manifest_sha_exact', row.get('depth_session_manifest_sha256') == MANIFEST_SHA),
        ('yes_bid_levels', levels_ok(row.get('yes_bid_levels'), 'bid')),
        ('yes_ask_levels', levels_ok(row.get('yes_ask_levels'), 'ask')),
        ('no_bid_levels', levels_ok(row.get('no_bid_levels'), 'bid')),
        ('no_ask_levels', levels_ok(row.get('no_ask_levels'), 'ask')),
        ('hashes', all(isinstance(row.get(k), str) and row.get(k) for k in ('yes_book_hash', 'no_book_hash'))),
        ('book_ts', all(finite(row.get(k)) for k in ('yes_book_ts_ms', 'no_book_ts_ms'))),
        ('decision_ts', finite(row.get('depth_decision_ts_ms'))),
        ('causal_ts', all(finite(row.get(k)) for k in (
            'yes_depth_last_received_ts', 'no_depth_last_received_ts',
            'yes_depth_last_applied_server_ts_ms', 'no_depth_last_applied_server_ts_ms',
        ))),
        ('proofs', all(isinstance(row.get(k), str) and row.get(k) for k in ('yes_depth_proof', 'no_depth_proof'))),
    ]
    bad = [name for name, ok in checks if not ok]
    if bad and len(row_errors) < 50:
        row_errors.append(f'line {lineno}: available-row fields failed: {",".join(bad)}')
    ys = float(row['yes_book_ts_ms'])
    yn = float(row['no_book_ts_ms'])
    decision = float(row['depth_decision_ts_ms'])
    if ys > decision or yn > decision:
        row_errors.append(f'line {lineno}: depth book timestamp follows decision timestamp') if len(row_errors) < 50 else None
    for leg in ('yes', 'no'):
        bids = row.get(f'{leg}_bid_levels') or []
        asks = row.get(f'{leg}_ask_levels') or []
        if bids and asks and max(float(x['price']) for x in bids) >= min(float(x['price']) for x in asks):
            row_errors.append(f'line {lineno}: crossed {leg} book') if len(row_errors) < 50 else None

row_checks = {
    'jsonl_rows_match_summary': rows == summary.get('rows'),
    'json_parse_errors_zero': parse_errors == 0,
    'out_of_scope_rows_disallowed_zero': out_of_scope_disallowed == 0,
    'empty_rows_match_summary': empty_rows == summary.get('empty_rows'),
    'in_scope_empty_rows_match_summary': in_scope_empty_rows == summary.get('in_scope_empty_rows'),
    'in_scope_nonempty_rows_match_summary': in_scope_nonempty_rows == summary.get('in_scope_nonempty_rows'),
    'out_of_scope_empty_rows_match_summary': out_of_scope_empty_rows == summary.get('out_of_scope_empty_rows'),
    'out_of_scope_nonempty_rows_match_summary': out_of_scope_nonempty_rows == summary.get('out_of_scope_nonempty_rows'),
    'available_rows_match_summary': available_rows == summary.get('depth_available'),
    'missing_rows_match_summary': missing_rows == summary.get('depth_missing'),
    'top_mismatches_match_summary': top_mismatches == summary.get('depth_top_mismatches'),
    'available_row_field_errors_zero': not row_errors,
}

replay = summary.get('replay') or {}
manifest = replay.get('manifest') or {}
last = manifest.get('last_session') or {}
replay_checks = {
    'bad_json_zero': replay.get('bad_json') == 0,
    'invalid_events_zero': replay.get('invalid_events') == 0,
    'crossed_books_zero': replay.get('crossed_books') == 0,
    'deltas_without_book_zero': replay.get('deltas_without_book') == 0,
    'pending_deltas_zero': replay.get('pending_deltas') == 0,
    'pending_dropped_zero': replay.get('pending_deltas_dropped') == 0,
    'pending_dropped_changes_zero': replay.get('pending_deltas_dropped_changes') == 0,
    'pending_cap_hits_zero': replay.get('pending_total_cap_hits') == 0,
    'server_time_regressions_zero': replay.get('server_time_regressions') == 0,
    'large_server_time_regressions_zero': replay.get('large_server_time_regressions') == 0,
    'superseded_deltas_zero': replay.get('superseded_deltas') == 0,
    'reconciled_stale_snapshots_five': replay.get('reconciled_stale_snapshots') == 5,
    'events_after_stop_zero': replay.get('events_after_session_stop') == 0,
    'events_after_change_zero': replay.get('events_after_session_change') == 0,
    'implicit_boundaries_zero': replay.get('implicit_session_boundaries') == 0,
    'start_boundary_one': (replay.get('boundaries') or {}).get('start') == 1,
    'stop_boundary_one': (replay.get('boundaries') or {}).get('stop') == 1,
    'tokens_seen_952': replay.get('tokens_seen') == 952,
    'last_received_ts': replay.get('last_received_ts') == STOP,
    'coverage_complete': manifest.get('coverage_complete') is True,
    'clean_complete_verified_one': manifest.get('clean_sessions') == manifest.get('complete_sessions') == manifest.get('verified_sessions') == 1,
    'incomplete_invalid_zero': manifest.get('incomplete_sessions') == 0 and manifest.get('invalid_sessions') == 0,
    'manifest_errors_empty': manifest.get('errors') == [],
    'stop_boundary_disagreements_zero': manifest.get('stop_boundary_disagreements') == 0,
    'one_session': len(manifest.get('sessions') or []) == 1,
    'last_session_id': last.get('session_id') == SESSION,
    'last_closed': last.get('closed') is True,
    'last_manifest_verified': last.get('manifest_verified') is True,
    'last_snapshot_verified': last.get('snapshot_verified') is True,
    'last_universe_fresh': last.get('universe_fresh') is True,
    'last_boundary_claim_complete': last.get('boundary_claim_complete') is True,
    'last_session_complete': last.get('session_complete') is True,
    'last_session_clean': last.get('session_clean') is True,
    'last_boundary_session_clean': last.get('boundary_session_clean') is True,
    'last_counts_952': last.get('registered_tokens') == last.get('ready_tokens') == last.get('seen_tokens') == 952,
    'last_missing_ready_zero': last.get('missing_ready_tokens') == 0,
    'last_missing_seen_zero': last.get('missing_seen_tokens') == 0,
    'last_replay_gap_zero': last.get('replay_gap_count') == 0,
    'last_boundary_gap_zero': last.get('boundary_gap_count') == 0,
    'last_replay_anomaly_zero': last.get('replay_anomaly_count') == 0,
    'last_reconnect_zero': last.get('boundary_reconnect_count') == 0,
    'last_health_error_zero': last.get('boundary_health_error_count') == 0,
    'last_server_regressions_zero': all(last.get(k) == 0 for k in (
        'boundary_server_time_regressions', 'server_time_regression_count',
        'large_server_time_regression_count')),
    'last_stale_skips_zero': all(last.get(k) == 0 for k in (
        'boundary_stale_cache_skips', 'boundary_stale_changes')),
    'last_cache_drops_zero': all(last.get(k) == 0 for k in (
        'boundary_cache_buffer_drops', 'boundary_cache_rejections')),
    'last_boundary_parse_persist_zero': all(last.get(k) == 0 for k in (
        'boundary_parse_errors', 'boundary_persistence_errors')),
    'last_events_after_stop_zero': last.get('events_after_session_stop') == 0,
    'last_boundary_no_disagreement': last.get('boundary_disagreement') is False,
}

all_checks = {**summary_checks, **row_checks, **replay_checks}
status = 'PASS' if all(all_checks.values()) else 'FAIL'
result = {
    'schema': 'poly_weather_l2_depth_admission_gate_v1',
    'status': status,
    'session': SESSION,
    'depth_jsonl': str(DEPTH.resolve()),
    'depth_sha256': sha(DEPTH),
    'depth_bytes': DEPTH.stat().st_size,
    'summary_json': str(SUMMARY.resolve()),
    'summary_sha256': sha(SUMMARY),
    'universe_snapshot': str(UNIVERSE.resolve()),
    'universe_sha256': sha(UNIVERSE),
    'expected_universe_sha256': UNIVERSE_SHA,
    'universe_sha_matches': sha(UNIVERSE) == UNIVERSE_SHA,
    'expected_session_manifest_sha256': MANIFEST_SHA,
    'summary_checks': summary_checks,
    'row_checks': row_checks,
    'replay_checks': replay_checks,
    'failed_checks': sorted(name for name, ok in all_checks.items() if not ok),
    'row_counts': {
        'rows': rows,
        'empty_rows': empty_rows,
        'in_scope_rows': in_scope_rows,
        'in_scope_empty_rows': in_scope_empty_rows,
        'in_scope_nonempty_rows': in_scope_nonempty_rows,
        'out_of_scope_empty_rows': out_of_scope_empty_rows,
        'out_of_scope_nonempty_rows': out_of_scope_nonempty_rows,
        'out_of_scope_disallowed': out_of_scope_disallowed,
        'available_rows': available_rows,
        'missing_rows': missing_rows,
        'top_mismatches': top_mismatches,
        'parse_errors': parse_errors,
    },
    'depth_sources': dict(sorted(source_counts.items())),
    'book_depth_sources': dict(sorted(cause_counts.items())),
    'depth_proofs': dict(sorted(proof_counts.items())),
    'row_errors': row_errors,
}
if result['universe_sha_matches'] is not True:
    result['status'] = status = 'FAIL'
OUTPUT.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'status': result['status'],
    'failed_checks': result['failed_checks'],
    'row_counts': result['row_counts'],
    'depth_sha256': result['depth_sha256'],
    'depth_bytes': result['depth_bytes'],
}, indent=2, sort_keys=True))
raise SystemExit(0 if status == 'PASS' else 1)
PY
