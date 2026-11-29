#!/usr/bin/env python3
"""Independent audit for the frozen b272 target-taker execution run."""
from __future__ import annotations

import collections
import hashlib
import json
import math
import pathlib
import sys

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
sys.path.insert(0, str(ROOT / 'scripts'))
import paper_copy_execution as pce

RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/b272_taker_execution_20261129T142500Z'
AUDIT = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_b272_20261129T134500Z'
START = 1795950066.895935
STOP = 1795960859.83474
SESSION = 'b2723bf0687547efbc31243b1a042751'
PRIMARY_DELAY = 30


def sha(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def jsonl(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def close(left, right, tol=1e-8) -> bool:
    return abs(float(left) - float(right)) <= tol


prereg = json.loads((RUN / 'PREREG.json').read_text())
implementation = json.loads((RUN / 'IMPLEMENTATION.json').read_text())
gate = json.loads((RUN / 'EXECUTION_GATE.json').read_text())
summary = json.loads((RUN / 'EXECUTION_SUMMARY.json').read_text())
receipt = json.loads((RUN / 'TARGET_ACTIVITY_RECEIPT.json').read_text())
chain = json.loads((RUN / 'chain_lifecycle/result.json').read_text())
final_admission = json.loads((AUDIT / 'FINAL_ADMISSION_B272.json').read_text())
active_universe = json.loads((AUDIT / 'ACTIVE_TRADE_UNIVERSE_B272.json').read_text())
run_status = json.loads((RUN / 'RUN_STATUS.json').read_text())
signals = jsonl(RUN / 'SIGNALS.jsonl')
snapshots = jsonl(RUN / 'SNAPSHOTS.jsonl')
results30 = jsonl(RUN / 'EXECUTION_RESULTS_DELAY_30.jsonl')
orders = jsonl(RUN / 'chain_lifecycle/orders.jsonl')
activity = jsonl(RUN / 'TARGET_ACTIVITY_B272.jsonl')
snapshots30 = [row for row in snapshots if float(row.get('delay_seconds')) == PRIMARY_DELAY]

# Independent signal reconstruction from the public lifecycle and activity.
token_leg = {}
token_condition = {}
for row in activity:
    if str(row.get('type') or '').upper() != 'TRADE':
        continue
    token = str(row.get('asset') or '')
    leg = str(row.get('outcome') or '').lower()
    condition = str(row.get('conditionId') or '').lower()
    if token and leg in {'yes', 'no'}:
        if token_leg.get(token) not in (None, leg):
            raise AssertionError(f'conflicting leg for {token}')
        if token_condition.get(token) not in (None, condition) and condition:
            raise AssertionError(f'conflicting condition for {token}')
        token_leg[token] = leg
        if condition:
            token_condition[token] = condition

maker_times = collections.defaultdict(list)
for order in orders:
    if str(order.get('role') or '').lower() == 'maker':
        maker_times[str(order.get('condition') or '').lower()].append(
            float(order.get('first_ts') or 0))
rebuilt = []
for order in orders:
    if str(order.get('role') or '').lower() != 'taker':
        continue
    ts = float(order.get('first_ts') or 0)
    if not (START <= ts < STOP):
        continue
    token = str(order.get('token') or '')
    if token_leg.get(token) != 'yes':
        continue
    if float(order.get('vwap') or 1) >= 0.30:
        continue
    condition = str(order.get('condition') or token_condition.get(token) or '').lower()
    if any(ts - 3600 <= prior < ts for prior in maker_times[condition]):
        continue
    rebuilt.append(str(order.get('order_hash') or '').lower())
rebuilt.sort()
signal_hashes = sorted(row['order_hash'] for row in signals)
signal_check = {
    'selected': len(signals),
    'rebuilt': len(rebuilt),
    'exact_order_set': rebuilt == signal_hashes,
    'unique': len(set(signal_hashes)) == len(signal_hashes),
    'all_target_taker_buy_yes_under_30': all(
        row.get('side') == 'buy' and row.get('leg') == 'yes'
        and float(row['target_vwap']) < .30 for row in signals),
    'all_fresh': all(
        not any(float(row['signal_ts']) - 3600 <= prior < float(row['signal_ts'])
                for prior in maker_times[row['condition']])
        for row in signals),
}

# Scope: the admitted session cannot cover target conditions it never collected.
universe_tokens = set()
universe_conditions = set()
for row in active_universe:
    universe_conditions.add(str(row.get('conditionId') or '').lower())
    for leg in ('yes', 'no'):
        token = str(row.get(leg) or '')
        if token:
            universe_tokens.add(token)
inside_signals = [row for row in signals if row['token'] in universe_tokens]
outside_signals = [row for row in signals if row['token'] not in universe_tokens]
scope_check = {
    'admitted_conditions': len(universe_conditions),
    'admitted_tokens': len(universe_tokens),
    'signals': len(signals),
    'inside': len(inside_signals),
    'outside': len(outside_signals),
    'outside_reason': 'token_not_in_admitted_universe',
}

# Snapshot causality: a causal snapshot must have both clocks and session id
# no later than the decision. The target-scoped replay may not have a complete
# manifest, so global admission is checked separately below.
snapshot_checks = []
for row in snapshots:
    decision = float(row['decision_ts'])
    snapshot = row.get('snapshot_summary')
    valid = row.get('causal_ok') is True and snapshot is not None
    if valid:
        valid = (
            str(snapshot.get('session_id')) == SESSION
            and float(snapshot.get('last_applied_received_ts')) <= decision + 1e-9
            and float(snapshot.get('last_applied_server_ts_ms')) <= decision * 1000 + 1e-6
            and float(snapshot.get('book_timestamp_ms')) <= decision * 1000 + 1e-6
        )
    snapshot_checks.append({
        'request_id': row['request_id'],
        'decision_ts': decision,
        'causal_ok': bool(row.get('causal_ok')),
        'stored_ok': bool(valid),
        'reason': row.get('causal_reason'),
    })

snapshot_by_request = {row['request_id']: row for row in snapshots}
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
    notional = sum(float(level.get('price') or 0) * float(level.get('size') or 0)
                  for level in allocations)
    schedule = row.get('fee_schedule')
    fee = pce.sweep_fee(allocations, fee_schedule=schedule) if schedule else None
    snap = snapshot_by_request.get(row['request_id']) or {}
    snap_summary = snap.get('snapshot_summary') or {}
    best_ask = row.get('best_ask')
    tick = row.get('tick')
    limit = (min(1.0, float(best_ask) + float(tick))
             if best_ask is not None and tick is not None else None)
    checks = {
        'shares_match': close(shares, row.get('filled_shares')),
        'notional_match': close(notional, row.get('notional')),
        'fee_match': fee is not None and close(fee, row.get('fee')),
        'limit_match': limit is not None and close(limit, row.get('limit')),
        'slippage_within_cap': float(row.get('slippage_vs_target') or 0)
        <= float(row.get('max_slippage') or 0) + 1e-12,
        'snapshot_joined': bool(snap_summary),
        'snapshot_book_hash_matches': not snap_summary or row.get('book_hash') in
        (None, snap_summary.get('book_hash')),
        'book_timestamp_causal': not snap_summary or float(snap_summary.get('book_timestamp_ms'))
        <= float(row['decision_ts']) * 1000 + 1e-6,
    }
    allocation_checks.append(checks)
    fee_recomputed += fee or 0
    notional_recomputed += notional
    shares_recomputed += shares

summary_primary = summary['delay_summaries'][str(PRIMARY_DELAY)]
filled_shares = sum(float(row.get('filled_shares') or 0) for row in filled)
recomputed = {
    'requests': len(results30),
    'causal_books': sum(1 for row in snapshots30 if row.get('causal_ok')),
    'fills': len(filled),
    'filled_shares': filled_shares,
    'buy_notional': notional_recomputed,
    'public_fee': fee_recomputed,
    'request_coverage': (sum(1 for row in snapshots30 if row.get('causal_ok'))
                         / len(results30) if results30 else None),
    'fee_schedule_coverage': (
        sum(1 for row in results30 if row.get('fee_schedule'))
        / sum(1 for row in snapshots30 if row.get('causal_ok'))
        if any(row.get('causal_ok') for row in snapshots30) else None),
}

# Verify the implementation hashes recorded after the rule freeze.
implementation_checks = {
    name: sha(ROOT / item['path']) == item['sha256']
    for name, item in implementation['artifacts'].items()
}
prereg_input_checks = {
    name: sha(ROOT / item['path']) == item['sha256']
    for name, item in prereg['inputs'].items()
    if name != 'b272_tape'
}
tape_hash_matches = sha(ROOT / prereg['inputs']['b272_tape']['path']) == prereg['inputs']['b272_tape']['sha256']

checks = {
    'prereg_hash_matches': sha(RUN / 'PREREG.json') ==
    (RUN / 'PREREG.sha256').read_text().split()[0],
    'prereg_input_hashes_match': all(prereg_input_checks.values()),
    'tape_hash_matches': tape_hash_matches,
    'implementation_hashes_match': all(implementation_checks.values()),
    'activity_receipt_complete': (
        receipt.get('complete') is True and receipt.get('next_offset_proof') == 'cursor_exhausted'
        and receipt.get('errors') == [] and receipt.get('row_count') == len(activity)),
    'signal_set_rebuilt': signal_check['exact_order_set'],
    'scope_is_exact': (
        scope_check['inside'] + scope_check['outside'] == len(signals)
        and scope_check['outside'] == sum(
            1 for row in results30
            if row.get('rejection_reason') == 'token_not_in_admitted_universe')),
    'all_snapshots_causal': all(row['stored_ok'] for row in snapshot_checks if row['causal_ok']),
    'all_30_results_serialized': len(results30) == len(signals),
    'summary_counts_match': (
        summary_primary['requests'] == recomputed['requests']
        and summary_primary['causal_book_requests'] == recomputed['causal_books']
        and summary_primary['fills'] == recomputed['fills']
        and close(summary_primary['filled_shares'], recomputed['filled_shares'])
        and close(summary_primary['buy_notional'], recomputed['buy_notional'])
        and close(summary_primary['public_fee'], recomputed['public_fee'])),
    'all_fill_arithmetic': all(all(row.values()) for row in allocation_checks),
    'request_coverage_below_gate_as_expected': (
        recomputed['request_coverage'] is not None
        and recomputed['request_coverage'] < 0.50
        and gate.get('status') == 'DATA_INCOMPLETE_REQUEST_COVERAGE'),
    'fee_coverage_complete': recomputed['fee_schedule_coverage'] == 1.0,
    'global_b272_admission_pass': (
        final_admission.get('status') == 'PASS'
        and final_admission.get('admission') == 'PUBLIC_L2_BACKTEST_DATA_ADMITTED'),
    'target_scoped_replay_has_no_invalid_events': (
        summary['l2_replay'].get('bad_json') == 0
        and summary['l2_replay'].get('invalid_events') == 0
        and summary['l2_replay'].get('crossed_books') == 0
        and summary['l2_replay'].get('deltas_without_book') == 0
        and summary['l2_replay'].get('events_after_session_stop') == 0
        and summary['l2_replay'].get('server_time_regressions') == 0),
    'no_settlement_used': gate.get('settlement_used') is False,
    'production_no_go': gate.get('production') == 'NO-GO'
    and run_status.get('production') == 'NO-GO'
    and prereg.get('production', 'NO-GO') == 'NO-GO',
}
failed = [name for name, passed in checks.items() if not passed]
payload = {
    'schema': 'poly_weather.b272_taker_execution_independent_audit_v1',
    'status': 'PASS' if not failed else 'FAIL',
    'checks': checks,
    'failed_checks': failed,
    'signal_check': signal_check,
    'scope_check': scope_check,
    'recomputed_primary': recomputed,
    'snapshot_rows': len(snapshots),
    'snapshot_checks': snapshot_checks,
    'filled_arithmetic_rows': len(allocation_checks),
    'prereg_input_checks': prereg_input_checks,
    'implementation_checks': implementation_checks,
    'global_admission': {
        'status': final_admission.get('status'),
        'admission': final_admission.get('admission'),
        'session_id': final_admission.get('session_id'),
    },
    'scope_note': 'The filtered replay is target-scoped and its manifest coverage is intentionally not used as global session completeness; FINAL_ADMISSION_B272 is the authority.',
    'source_hashes': {
        'signals': sha(RUN / 'SIGNALS.jsonl'),
        'snapshots': sha(RUN / 'SNAPSHOTS.jsonl'),
        'results_30': sha(RUN / 'EXECUTION_RESULTS_DELAY_30.jsonl'),
        'summary': sha(RUN / 'EXECUTION_SUMMARY.json'),
        'gate': sha(RUN / 'EXECUTION_GATE.json'),
    },
}
(RUN / 'audit' / 'PHASE5_INDEPENDENT_AUDIT.json').parent.mkdir(parents=True, exist_ok=True)
(RUN / 'audit' / 'PHASE5_INDEPENDENT_AUDIT.json').write_text(
    json.dumps(payload, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'status': payload['status'],
    'failed_checks': failed,
    'recomputed_primary': recomputed,
    'scope_check': scope_check,
    'checks': checks,
}, indent=2, sort_keys=True))
raise SystemExit(0 if not failed else 1)
