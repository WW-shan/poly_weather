#!/bin/zsh
set -euo pipefail
python3 - <<'PY'
import hashlib
import json
import re
from pathlib import Path

ROOT = Path('data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z')
A = ROOT / 'audits' / 'final_admission_ee9d_20261125T011701Z'
S = ROOT / 'audits' / 'full_suite_post_fee_fix_20261125T022014Z'
SESSION = 'ee9dd64dfeaa4d1ebbfafad8cf64bdf2'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


replay = json.loads((A / 'REPLAY.json').read_text())
trade = json.loads((A / 'TRADE_COVERAGE.json').read_text())
depth = json.loads((A / 'DEPTH_GATE.json').read_text())
pair = json.loads((A / 'PAIR_FILL_FINAL_GATE.json').read_text())
suite_exit = int((S / 'exit_code.txt').read_text().strip())
suite_text = (S / 'pytest.stdout').read_text()
suite_match = re.search(r'(\d+) passed, (\d+) skipped(?:, (\d+) failed)?', suite_text)
suite_rss_match = re.search(r'(\d+)  maximum resident set size', (S / 'time.stderr').read_text())
suite_swaps_match = re.search(r'(\d+)  swaps', (S / 'time.stderr').read_text())
if not suite_match:
    raise SystemExit('full-suite summary line missing')
passed, skipped, failed = (int(x or 0) for x in suite_match.groups())
suite_rss = int(suite_rss_match.group(1)) if suite_rss_match else None
suite_swaps = int(suite_swaps_match.group(1)) if suite_swaps_match else None

replay_summary = replay.get('summary') or {}
replay_manifest = replay_summary.get('manifest') or {}
replay_last = replay_manifest.get('last_session') or {}
replay_pass = (
    replay_summary.get('bad_json') == 0
    and replay_summary.get('invalid_events') == 0
    and replay_summary.get('crossed_books') == 0
    and replay_summary.get('pending_deltas') == 0
    and replay_summary.get('pending_deltas_dropped') == 0
    and replay_summary.get('pending_total_cap_hits') == 0
    and replay_summary.get('server_time_regressions') == 0
    and replay_summary.get('large_server_time_regressions') == 0
    and replay_summary.get('superseded_deltas') == 0
    and replay_summary.get('reconciled_stale_snapshots') == 5
    and replay_summary.get('events_after_session_stop') == 0
    and replay_manifest.get('coverage_complete') is True
    and replay_manifest.get('clean_sessions') == replay_manifest.get('complete_sessions') == replay_manifest.get('verified_sessions') == 1
    and replay_manifest.get('incomplete_sessions') == 0
    and replay_manifest.get('invalid_sessions') == 0
    and replay_manifest.get('stop_boundary_disagreements') == 0
    and replay_manifest.get('errors') == []
    and replay_last.get('session_id') == SESSION
    and replay_last.get('session_complete') is True
    and replay_last.get('session_clean') is True
    and replay_last.get('registered_tokens') == replay_last.get('ready_tokens') == replay_last.get('seen_tokens') == 952
    and replay_last.get('missing_ready_tokens') == replay_last.get('missing_seen_tokens') == 0
    and replay_last.get('replay_gap_count') == replay_last.get('replay_anomaly_count') == 0
)
trade_pass = (
    trade.get('status') == 'PASS'
    and all((trade.get('checks') or {}).values())
    and (trade.get('coverage') or {}).get('matched_realtime_rows') == 2851
    and (trade.get('coverage') or {}).get('gt_taker_rows_expected') == 1467
    and (trade.get('coverage') or {}).get('gt_taker_rows_missing') == 0
    and (trade.get('coverage') or {}).get('pending_after_fetch') == 0
)
depth_pass = depth.get('status') == 'PASS' and depth.get('failed_checks') == []
pair_pass = pair.get('status') == 'PASS' and pair.get('failed_checks') == [] and pair.get('fills') == 32
suite_pass = suite_exit == 0 and failed == 0 and passed == 3736 and skipped == 52 and suite_swaps == 0
admission_pass = bool(replay_pass and trade_pass and depth_pass and pair_pass and suite_pass)
metrics = pair.get('metrics') or {}
result = {
    'schema': 'poly_weather_public_l2_final_admission_v1',
    'session_id': SESSION,
    'admission_scope': 'public L2/execution-data sufficiency for the frozen bounded pair replay',
    'status': 'PASS' if admission_pass else 'FAIL',
    'admission': 'PUBLIC_DATA_ADMITTED' if admission_pass else 'REJECTED',
    'frozen_identity': {
        'start_received_ts': 1795558567.799967,
        'start_utc': '2026-11-24T22:16:07Z',
        'stop_received_ts': 1795569360.3717859,
        'stop_utc': '2026-11-25T01:16:00Z',
        'conditions': 476,
        'tokens': 952,
        'min_vol24': 501.053,
        'universe_snapshot_sha256': 'a20ddc6a52bc3859ae9317aac6ea4bb27ff5550d89371f626b4c3d0bdfcbc929',
        'session_manifest_sha256': 'd0f62b46c6ddd8301bb268092613207ade99f7aafeeaa09d85b7054c659f030e',
        'tape_sha256': '6a9531f3e332251e4b5a973bd12f031286f3df2e6365311a4c170c82d3662ab0',
        'tape_bytes': 6426531227,
    },
    'gates': {
        'manifest_bound_replay': {
            'status': 'PASS' if replay_pass else 'FAIL',
            'evidence': str(A / 'REPLAY.json'),
            'sha256': sha(A / 'REPLAY.json'),
            'clean_sessions': replay_manifest.get('clean_sessions'),
            'complete_sessions': replay_manifest.get('complete_sessions'),
            'verified_sessions': replay_manifest.get('verified_sessions'),
            'tokens_seen': replay_summary.get('tokens_seen'),
            'reconciled_stale_snapshots': replay_summary.get('reconciled_stale_snapshots'),
        },
        'trade_coverage': {
            'status': 'PASS' if trade_pass else 'FAIL',
            'evidence': str(A / 'TRADE_COVERAGE.json'),
            'sha256': sha(A / 'TRADE_COVERAGE.json'),
            'selected_cycle': (trade.get('selected_cycle') or {}).get('cycle'),
            'conditions': ((trade.get('selected_cycle') or {}).get('universe_conditions')),
            'realtime_rows': (trade.get('coverage') or {}).get('matched_realtime_rows'),
            'taker_rows': (trade.get('coverage') or {}).get('gt_taker_rows_expected'),
        },
        'full_depth': {
            'status': 'PASS' if depth_pass else 'FAIL',
            'evidence': str(A / 'DEPTH_GATE.json'),
            'sha256': sha(A / 'DEPTH_GATE.json'),
            'depth_jsonl': str(A / 'DEPTH.jsonl'),
            'depth_jsonl_sha256': depth.get('depth_sha256'),
            'depth_jsonl_bytes': depth.get('depth_bytes'),
            'rows': (depth.get('row_counts') or {}).get('rows'),
            'in_scope_nonempty_rows': (depth.get('row_counts') or {}).get('in_scope_nonempty_rows'),
            'available_rows': (depth.get('row_counts') or {}).get('available_rows'),
            'missing_rows': (depth.get('row_counts') or {}).get('missing_rows'),
            'top_mismatches': (depth.get('row_counts') or {}).get('top_mismatches'),
            'out_of_scope_disallowed': (depth.get('row_counts') or {}).get('out_of_scope_disallowed'),
        },
        'per_fill_depth_fee': {
            'status': 'PASS' if pair_pass else 'FAIL',
            'evidence': str(A / 'PAIR_FILL_FINAL_GATE.json'),
            'sha256': sha(A / 'PAIR_FILL_FINAL_GATE.json'),
            'fill_log': str(A / 'PAIR_FILL_FINAL.json'),
            'fill_log_sha256': pair.get('source_sha256'),
            'fills': pair.get('fills'),
            'per_fill_depth_violation': pair.get('per_fill_depth_violation'),
            'per_fill_fee_violation': pair.get('per_fill_fee_violation'),
        },
        'full_test_suite': {
            'status': 'PASS' if suite_pass else 'FAIL',
            'evidence': str(S),
            'stdout_sha256': sha(S / 'pytest.stdout'),
            'time_sha256': sha(S / 'time.stderr'),
            'passed': passed,
            'skipped': skipped,
            'failed': failed,
            'exit_code': suite_exit,
            'maximum_rss_bytes': suite_rss,
            'swaps': suite_swaps,
        },
    },
    'economic_result': {
        'status': 'NEGATIVE_AND_UNRESOLVED',
        'fills': pair.get('fills'),
        'buy_cost': metrics.get('buy_cost'),
        'buy_shares': metrics.get('buy_sh'),
        'fee_paid': metrics.get('fee_paid'),
        'realized_total': metrics.get('realized_total'),
        'mark_pnl': metrics.get('mark_pnl'),
        'total': metrics.get('total'),
        'settlement_coverage': metrics.get('settlement_coverage'),
        'unresolved_cost': metrics.get('unresolved_cost'),
        'fresh_book_coverage_min': metrics.get('fresh_book_coverage_min'),
        'fresh_book_coverage_avg': metrics.get('fresh_book_coverage_avg'),
        'fresh_book_coverage_end': metrics.get('fresh_book_coverage_end'),
        'stale_book_cost_max': metrics.get('stale_book_cost_max'),
        'nobook_book_cost_max': metrics.get('nobook_book_cost_max'),
        'fill_quote_age_median_seconds': metrics.get('fill_quote_age_median'),
        'fill_quote_age_max_seconds': metrics.get('fill_quote_age_max'),
        'positions': metrics.get('positions'),
        'events': metrics.get('events'),
        'event_pnl': metrics.get('event_pnl'),
        'pnl_status': 'PNL_PENDING',
        'warning': 'No profitability claim. Mark-to-market was negative and unresolved inventory remains.',
    },
    'evidence_files': {
        'protocol': str(ROOT / 'FINAL_ADMISSION_PROTOCOL.md'),
        'pair_fill_final_command': str(A / 'PAIR_FILL_FINAL_COMMAND.txt'),
        'depth_gate_program': str(A / 'VERIFY_DEPTH.sh'),
        'pair_fill_gate_program': str(A / 'VERIFY_PAIR_FILL_FINAL.sh'),
        'depth_build_output': str(A / 'DEPTH.jsonl'),
        'depth_build_output_committed': False,
    },
    'boundaries': {
        'authenticated_own_order_lifecycle': 'DATA_BLOCKED',
        'exact_own_queue_position': 'DATA_BLOCKED',
        'partial_maker_fills': 'DATA_BLOCKED',
        'cancel_replace': 'DATA_BLOCKED',
        'private_fee_receipts': 'DATA_BLOCKED',
        'pnl': 'PNL_PENDING',
        'production': 'NO-GO',
    },
}
(A / 'FINAL_ADMISSION.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'status': result['status'],
    'admission': result['admission'],
    'gates': {name: row['status'] for name, row in result['gates'].items()},
    'fills': result['economic_result']['fills'],
    'unresolved_cost': result['economic_result']['unresolved_cost'],
    'total': result['economic_result']['total'],
}, indent=2, sort_keys=True))
raise SystemExit(0 if admission_pass else 1)
PY
