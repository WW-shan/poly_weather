#!/usr/bin/env python3
import collections
import hashlib
import json
import math
import pathlib
import sys

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
sys.path.insert(0, str(ROOT / 'scripts'))
import paper_copy_execution as pce

RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase2_taker_execution_20261125T042841Z'
PHASE1 = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z'
START = 1795558567.799967
STOP = 1795569360.3717859


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def close(left, right, tol=1e-8):
    return abs(float(left) - float(right)) <= tol


prereg = json.loads((RUN / 'PREREG.json').read_text())
gate = json.loads((RUN / 'EXECUTION_GATE.json').read_text())
summary = json.loads((RUN / 'EXECUTION_SUMMARY.json').read_text())
signals = jsonl(RUN / 'SIGNALS.jsonl')
snapshots = jsonl(RUN / 'SNAPSHOTS.jsonl')
results30 = jsonl(RUN / 'EXECUTION_RESULTS_DELAY_30.jsonl')
snapshots30 = [row for row in snapshots if float(row.get('delay_seconds')) == 30.0]
orders = jsonl(RUN / 'chain_lifecycle_lifetime/orders.jsonl')
activity = jsonl(PHASE1 / 'TARGET_ACTIVITY_47_ENRICHED.jsonl')
final_admission = json.loads((ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/FINAL_ADMISSION.json').read_text())

# Independently rebuild token leg labels and the fresh-cheap target-taker set.
token_leg = {}
for row in activity:
    if str(row.get('type') or '').upper() != 'TRADE':
        continue
    token = str(row.get('asset') or '')
    leg = str(row.get('outcome') or '').lower()
    if token and leg in {'yes', 'no'}:
        if token_leg.get(token) not in (None, leg):
            raise AssertionError(f'conflicting leg for {token}')
        token_leg[token] = leg
maker_times = collections.defaultdict(list)
for order in orders:
    if str(order.get('role') or '').lower() == 'maker':
        maker_times[str(order.get('condition') or '').lower()].append(float(order.get('first_ts') or 0))
rebuilt = []
for order in orders:
    if str(order.get('role') or '').lower() != 'taker':
        continue
    ts = float(order.get('first_ts') or 0)
    if not (START <= ts < STOP):
        continue
    if token_leg.get(str(order.get('token') or '')) != 'yes':
        continue
    if float(order.get('vwap') or 1) >= 0.30:
        continue
    condition = str(order.get('condition') or '').lower()
    if any(ts - 3600 <= prior < ts for prior in maker_times[condition]):
        continue
    rebuilt.append(order['order_hash'])
rebuilt = sorted(rebuilt)
signal_hashes = sorted(row['order_hash'] for row in signals)
signal_check = {
    'selected': len(signals),
    'rebuilt': len(rebuilt),
    'exact_order_set': rebuilt == signal_hashes,
    'unique': len(set(signal_hashes)) == len(signal_hashes),
    'all_target_taker_buy_yes_under_30': all(
        row.get('side') == 'buy' and row.get('leg') == 'yes' and float(row['target_vwap']) < .30
        for row in signals),
    'all_fresh': all(not row.get('prior_maker_within_1h') for row in signals),
}

# Snapshot causality and timestamp checks.
snapshot_by_request = {row['request_id']: row for row in snapshots}
snapshot_checks = []
for row in snapshots:
    decision = float(row['decision_ts'])
    summary_snapshot = row.get('snapshot_summary')
    valid = row.get('causal_ok') is True and summary_snapshot is not None
    if valid:
        valid = (
            str(summary_snapshot.get('session_id')) == 'ee9dd64dfeaa4d1ebbfafad8cf64bdf2' and
            float(summary_snapshot.get('last_applied_received_ts')) <= decision + 1e-9 and
            float(summary_snapshot.get('last_applied_server_ts_ms')) <= decision * 1000 + 1e-6
        )
    snapshot_checks.append({
        'request_id': row['request_id'], 'decision_ts': decision,
        'causal_ok': bool(row.get('causal_ok')),
        'stored_ok': bool(valid),
        'reason': row.get('causal_reason'),
    })

# Recompute 30s executions from serialized rows and validate each fill's arithmetic.
filled = [row for row in results30 if row.get('filled')]
allocation_checks = []
fee_recomputed = 0.0
notional_recomputed = 0.0
shares_recomputed = 0.0
for row in results30:
    if not row.get('filled'):
        continue
    allocations = row.get('level_allocations') or []
    shares = sum(float(level.get('size') or 0) for level in allocations)
    notional = sum(float(level.get('price') or 0) * float(level.get('size') or 0) for level in allocations)
    schedule = row.get('fee_schedule')
    fee = pce.sweep_fee(allocations, fee_schedule=schedule) if schedule else None
    snap = snapshot_by_request.get(row['request_id']) or {}
    snap_summary = snap.get('snapshot_summary') or {}
    limit = min(1.0, float(row.get('best_ask')) + float(row.get('tick')))
    checks = {
        'shares_match': close(shares, row.get('filled_shares')),
        'notional_match': close(notional, row.get('notional')),
        'fee_match': fee is not None and close(fee, row.get('fee')),
        'limit_match': close(limit, row.get('limit')),
        'slippage_within_cap': float(row.get('slippage_vs_target') or 0) <= float(row.get('max_slippage') or 0) + 1e-12,
        'snapshot_joined': bool(snap_summary),
        'snapshot_book_hash_matches': not snap_summary or row.get('book_hash') in (None, snap_summary.get('book_hash')),
        'book_timestamp_causal': not snap_summary or float(snap_summary.get('book_timestamp_ms')) <= float(row['decision_ts']) * 1000 + 1e-6,
    }
    allocation_checks.append(checks)
    fee_recomputed += fee or 0
    notional_recomputed += notional
    shares_recomputed += shares

summary_primary = summary['delay_summaries']['30']
filled_shares = sum(float(row.get('filled_shares') or 0) for row in filled)
recomputed = {
    'requests': len(results30),
    'causal_books': sum(1 for row in snapshots30 if row.get('causal_ok')),
    'fills': len(filled),
    'filled_shares': filled_shares,
    'buy_notional': notional_recomputed,
    'public_fee': fee_recomputed,
    'request_coverage': sum(1 for row in snapshots30 if row.get('causal_ok')) / len(results30),
    'fee_schedule_coverage': sum(1 for row in results30 if row.get('fee_schedule')) / sum(1 for row in snapshots30 if row.get('causal_ok')),
}
checks = {
    'prereg_hash_matches': sha(RUN / 'PREREG.json') == (RUN / 'PREREG.sha256').read_text().split()[0],
    'source_hashes_match_prereg': all(sha(ROOT / path) == digest for path, digest in prereg['source_code'].items()),
    'run_program_hashes_match_prereg': all(sha(RUN / path) == digest for path, digest in prereg['run_programs'].items()),
    'signal_set_rebuilt': signal_check['exact_order_set'],
    'all_snapshots_causal': all(row['stored_ok'] for row in snapshot_checks if row['causal_ok']),
    'all_30_results_serialized': len(results30) == 47,
    'summary_counts_match': (
        summary_primary['requests'] == recomputed['requests'] and
        summary_primary['causal_book_requests'] == recomputed['causal_books'] and
        summary_primary['fills'] == recomputed['fills'] and
        close(summary_primary['filled_shares'], recomputed['filled_shares']) and
        close(summary_primary['buy_notional'], recomputed['buy_notional']) and
        close(summary_primary['public_fee'], recomputed['public_fee'])
    ),
    'all_fill_arithmetic': all(all(row.values()) for row in allocation_checks),
    'request_coverage_gate': recomputed['request_coverage'] >= 0.50,
    'sample_gate_failed_as_expected': gate['status'] == 'DATA_INCOMPLETE_SAMPLE',
    'fee_coverage_complete': recomputed['fee_schedule_coverage'] == 1.0,
    'global_admission_pass': final_admission.get('admission') == 'PUBLIC_DATA_ADMITTED',
    'no_settlement_used': gate.get('settlement_used') is False,
    'production_no_go': gate.get('production') == 'NO-GO' and prereg.get('production') == 'NO-GO',
}
failed = [name for name, passed in checks.items() if not passed]
payload = {
    'schema': 'target_taker_execution_independent_audit_v1',
    'status': 'PASS' if not failed else 'FAIL',
    'checks': checks,
    'failed_checks': failed,
    'signal_check': signal_check,
    'recomputed_primary': recomputed,
    'snapshot_rows': len(snapshots),
    'filled_arithmetic_rows': len(allocation_checks),
    'source_hashes': {
        'signals': sha(RUN / 'SIGNALS.jsonl'),
        'snapshots': sha(RUN / 'SNAPSHOTS.jsonl'),
        'results_30': sha(RUN / 'EXECUTION_RESULTS_DELAY_30.jsonl'),
        'summary': sha(RUN / 'EXECUTION_SUMMARY.json'),
        'gate': sha(RUN / 'EXECUTION_GATE.json'),
    },
}
(RUN / 'PHASE2_INDEPENDENT_AUDIT.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
print(json.dumps({'status': payload['status'], 'failed_checks': failed, 'recomputed_primary': recomputed}, indent=2, sort_keys=True))
raise SystemExit(0 if not failed else 1)
