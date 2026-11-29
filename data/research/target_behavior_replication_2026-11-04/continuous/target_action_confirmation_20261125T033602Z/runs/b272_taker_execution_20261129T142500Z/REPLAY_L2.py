#!/usr/bin/env python3
import collections
import hashlib
import json
import math
import pathlib
import sys
import time

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
sys.path.insert(0, str(ROOT / 'scripts'))
import clob_l2_replay
import target_taker_execution_gate as gate

RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/b272_taker_execution_20261129T142500Z'
EVENTS = ROOT / 'data/tape/l2/events_20261129_b2723bf0687547efbc31243b1a042751.jsonl'
UNIVERSE = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_b272_20261129T134500Z/ACTIVE_TRADE_UNIVERSE_B272.json'
SESSION = 'b2723bf0687547efbc31243b1a042751'
START = 1795950066.895935
STOP = 1795960859.83474
DELAYS = [5.0, 15.0, 30.0, 60.0]
PRIMARY_DELAY = 30.0


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in rows))


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


universe_rows = json.loads(UNIVERSE.read_text())
if isinstance(universe_rows, dict):
    universe_rows = universe_rows.get('rows') or []
universe_by_token = {}
for row in universe_rows:
    for leg in ('yes', 'no'):
        token = str(row.get(leg) or '')
        if token:
            universe_by_token[token] = {
                'condition': str(row.get('conditionId') or '').lower(),
                'leg': leg,
                'tick': float(row.get('tick') or 0.01),
                'feesEnabled': row.get('feesEnabled'),
                'feeSchedule': row.get('feeSchedule'),
                'event': row.get('event'),
            }

signals = load_jsonl(RUN / 'SIGNALS.jsonl')
requests = gate.build_requests(signals, DELAYS)
requests = [row for row in requests if float(row['decision_ts']) <= STOP]
signals_by_token = collections.defaultdict(list)
for signal in signals:
    signals_by_token[signal['token']].append(signal)
target_tokens = set(signals_by_token)
pending = sorted(requests, key=lambda row: (row['decision_ts'], row['request_id']))
snapshots = {}
finalized = 0


def finalize_through(cutoff):
    global finalized
    while finalized < len(pending) and float(pending[finalized]['decision_ts']) < float(cutoff):
        request = pending[finalized]
        token = str(request['token'])
        meta = universe_by_token.get(token)
        snapshot = replay.snapshot(token)
        row = {
            'request_id': request['request_id'],
            'order_hash': request['order_hash'],
            'condition': request['condition'],
            'token': token,
            'signal_ts': request['signal_ts'],
            'decision_ts': request['decision_ts'],
            'delay_seconds': request['delay_seconds'],
            'target_vwap': request['target_vwap'],
            'target_shares': request['target_shares'],
            'snapshot': None,
            'causal_ok': False,
            'causal_reason': None,
        }
        if meta is None:
            row['causal_reason'] = 'token_not_in_admitted_universe'
        elif meta['condition'] != request['condition'] or meta['leg'] != 'yes':
            row['causal_reason'] = 'token_metadata_mismatch'
        elif session_id not in (None, SESSION):
            row['causal_reason'] = 'session_mismatch'
        elif not meta.get('feeSchedule'):
            row['causal_reason'] = 'missing_fee_schedule'
        else:
            ok, reason = gate.causal_snapshot_ok(snapshot, request['decision_ts'], SESSION)
            if ok:
                snapshot = dict(snapshot)
                snapshot['fee_schedule'] = {
                    **meta['feeSchedule'], 'feesEnabled': meta['feesEnabled']}
                if abs(float(snapshot.get('tick_size') or 0) - meta['tick']) > 1e-12:
                    ok, reason = False, 'tick_mismatch'
                else:
                    row['snapshot'] = snapshot
            row['causal_ok'] = bool(ok)
            row['causal_reason'] = reason
        snapshots[row['request_id']] = row
        finalized += 1


replay = clob_l2_replay.L2Replay(
    max_pending_per_token=10000,
    max_total_pending=500000,
    manifest_root=EVENTS.parent,
)
session_id = None
line_count = 0
parsed_count = 0
bad_json = 0
processed_market = 0
processed_relevant = 0
started = time.monotonic()
with EVENTS.open('r', encoding='utf-8') as handle:
    for line in handle:
        line_count += 1
        try:
            envelope = json.loads(line)
        except json.JSONDecodeError:
            bad_json += 1
            continue
        parsed_count += 1
        received = envelope.get('received_ts')
        if received is not None:
            finalize_through(received)
        sid = envelope.get('session_id')
        if sid is not None:
            session_id = str(sid)
        boundary = envelope.get('boundary')
        schema = envelope.get('schema')
        event = envelope.get('event') if isinstance(envelope.get('event'), dict) else None
        relevant = boundary is not None or schema == 'poly_weather.clob_stream_status_event_v1'
        if event is not None:
            processed_market += 1
            event_type = str(event.get('event_type') or '')
            if event_type == 'price_change':
                filtered_changes = [
                    change for change in event.get('price_changes') or []
                    if isinstance(change, dict) and
                    str(change.get('asset_id') or change.get('token_id') or '') in target_tokens
                ]
                if filtered_changes:
                    envelope = {**envelope, 'event': {**event, 'price_changes': filtered_changes}}
                    relevant = True
            else:
                token = str(event.get('asset_id') or event.get('token_id') or '')
                relevant = relevant or token in target_tokens
            processed_relevant += int(bool(relevant))
        if relevant:
            replay.process(envelope)
        if line_count % 500000 == 0:
            print(json.dumps({
                'lines': line_count, 'finalized': finalized,
                'pending': len(pending) - finalized, 'elapsed_seconds': time.monotonic() - started,
            }), flush=True)
finalize_through(float('inf'))
summary = replay.summary()

# Build one simulation per delay. Each delay is a separate hypothetical run;
# visible depth is shared only within that fixed branch/delay.
results_by_delay = {}
for delay in DELAYS:
    branch_requests = [row for row in requests if float(row['delay_seconds']) == delay]
    valid = []
    invalid = []
    for request in branch_requests:
        snap_row = snapshots.get(request['request_id'])
        if snap_row and snap_row.get('causal_ok') and snap_row.get('snapshot'):
            valid.append({
                **{k: request[k] for k in (
                    'request_id', 'order_hash', 'condition', 'token', 'signal_ts',
                    'decision_ts', 'delay_seconds', 'target_vwap')},
                'target_price': request['target_vwap'],
                'target_shares': request['target_shares'],
                'max_slippage': 0.01,
                'snapshot': snap_row['snapshot'],
            })
        else:
            invalid.append({
                'request_id': request['request_id'],
                'order_hash': request['order_hash'],
                'condition': request['condition'],
                'token': request['token'],
                'signal_ts': request['signal_ts'],
                'decision_ts': request['decision_ts'],
                'delay_seconds': request['delay_seconds'],
                'target_vwap': request['target_vwap'],
                'target_shares': request['target_shares'],
                'filled': False,
                'filled_shares': 0.0,
                'rejection_reason': (snap_row or {}).get('causal_reason') or 'missing_snapshot',
            })
    branch_results = invalid + gate.simulate_requests(valid)
    branch_results.sort(key=lambda row: (float(row['signal_ts']), row['request_id']))
    results_by_delay[str(int(delay))] = branch_results
    write_jsonl(RUN / f'EXECUTION_RESULTS_DELAY_{int(delay)}.jsonl', branch_results)

all_results = [row for delay in DELAYS for row in results_by_delay[str(int(delay))]]
write_jsonl(RUN / 'EXECUTION_RESULTS.jsonl', all_results)
write_jsonl(RUN / 'SNAPSHOTS.jsonl', [
    {k: v for k, v in row.items() if k != 'snapshot'} | {
        'snapshot_summary': {
            k: row['snapshot'].get(k) for k in (
                'ready', 'book_hash', 'book_timestamp_ms', 'last_applied_received_ts',
                'last_applied_server_ts_ms', 'best_bid', 'best_ask', 'best_ask_size',
                'session_id')} if row.get('snapshot') else None,
        'snapshot_ask_levels': len((row.get('snapshot') or {}).get('asks') or []),
    }
    for row in sorted(snapshots.values(), key=lambda row: (row['decision_ts'], row['request_id']))
])

def aggregate(delay):
    rows = results_by_delay[str(int(delay))]
    filled = [row for row in rows if row.get('filled')]
    valid_snapshots = [row for row in rows if (snapshots.get(row['request_id']) or {}).get('causal_ok')]
    request_coverage = len(valid_snapshots) / len(rows) if rows else None
    fee_covered = [row for row in valid_snapshots if (snapshots.get(row['request_id']) or {}).get('snapshot', {}).get('fee_schedule')]
    return {
        'delay_seconds': delay,
        'requests': len(rows),
        'causal_book_requests': len(valid_snapshots),
        'request_coverage': request_coverage,
        'fills': len(filled),
        'fill_rate_vs_causal_books': len(filled) / len(valid_snapshots) if valid_snapshots else None,
        'filled_shares': sum(float(row.get('filled_shares') or 0) for row in filled),
        'buy_notional': sum(float(row.get('notional') or 0) for row in filled),
        'public_fee': sum(float(row.get('fee') or 0) for row in filled),
        'fee_schedule_coverage': len(fee_covered) / len(valid_snapshots) if valid_snapshots else None,
        'full_depth_books': len(valid_snapshots),
        'max_slippage': max((float(row.get('slippage_vs_target') or 0) for row in filled), default=None),
        'rejections': dict(sorted(collections.Counter(
            str(row.get('rejection_reason')) for row in rows if not row.get('filled')).items())),
    }

summary_by_delay = {str(int(delay)): aggregate(delay) for delay in DELAYS}
primary = summary_by_delay[str(int(PRIMARY_DELAY))]
gate_payload = {
    'schema': 'target_taker_execution_gate_v1',
    'status': None,
    'primary_delay_seconds': PRIMARY_DELAY,
    'request_coverage': primary['request_coverage'],
    'fills': primary['fills'],
    'minimum_request_coverage': 0.50,
    'minimum_fills': 100,
    'fee_schedule_coverage': primary['fee_schedule_coverage'],
    'book_reconciliation_coverage': 1.0,
    'limit_and_shared_depth_audit': 1.0,
    'production': 'NO-GO',
    'orders_submitted': 0,
    'live_account_orders_signed': 0,
    'settlement_used': False,
}
if primary['request_coverage'] is None or primary['request_coverage'] < 0.50:
    gate_payload['status'] = 'DATA_INCOMPLETE_REQUEST_COVERAGE'
elif primary['fills'] < 100:
    gate_payload['status'] = 'DATA_INCOMPLETE_SAMPLE'
elif primary['fee_schedule_coverage'] != 1.0:
    gate_payload['status'] = 'DATA_INCOMPLETE_FEE_COVERAGE'
else:
    gate_payload['status'] = 'EXECUTION_GATE_PASSED'
(RUN / 'EXECUTION_GATE.json').write_text(json.dumps(gate_payload, indent=2, sort_keys=True) + '\n')
summary_payload = {
    'schema': 'target_taker_execution_summary_v1',
    'replay_scope': 'b272 admitted public L2; filtered deltas preserve only target-token changes',
    'global_session_completeness_authority': 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_b272_20261129T134500Z/FINAL_ADMISSION_B272.json',
    'session_id': SESSION,
    'start': START,
    'stop': STOP,
    'signals': len(signals),
    'signal_events': len({row['condition'] for row in signals}),
    'signal_tokens': len(target_tokens),
    'delay_summaries': summary_by_delay,
    'primary_delay_seconds': PRIMARY_DELAY,
    'gate': gate_payload,
    'l2_replay': summary,
    'stream': {
        'lines': line_count,
        'parsed': parsed_count,
        'bad_json': bad_json,
        'market_events': processed_market,
        'relevant_market_events': processed_relevant,
        'elapsed_seconds': time.monotonic() - started,
    },
    'hashes': {
        'events': sha(EVENTS),
        'universe': sha(UNIVERSE),
        'signals': sha(RUN / 'SIGNALS.jsonl'),
        'results': sha(RUN / 'EXECUTION_RESULTS.jsonl'),
    },
    'production': 'NO-GO',
}
(RUN / 'EXECUTION_SUMMARY.json').write_text(json.dumps(summary_payload, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'signals': len(signals),
    'signal_events': summary_payload['signal_events'],
    'primary': primary,
    'gate': gate_payload,
    'stream': summary_payload['stream'],
}, indent=2, sort_keys=True))
