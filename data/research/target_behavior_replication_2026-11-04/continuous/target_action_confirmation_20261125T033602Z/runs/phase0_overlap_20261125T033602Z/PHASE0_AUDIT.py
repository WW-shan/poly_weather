import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

R = Path('data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z')
A = Path('data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z')
START = 1795558567.799967
STOP = 1795569360.3717859
TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
CONTRACT = '0xe2222d279d744050d28e00520010520000310f59'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def event_name(row):
    return str(row.get('eventSlug') or row.get('event') or row.get('slug') or row.get('title') or '')


def trade_key(row, *, chain=False):
    if chain:
        tx = str(row.get('tx') or '').lower()
        cond = str(row.get('condition') or '').lower()
        side = str(row.get('side') or '').lower()
        price = row.get('activity_price')
        size = row.get('target_size')
        ts = row.get('activity_ts')
    else:
        tx = str(row.get('transactionHash') or '').lower()
        cond = str(row.get('conditionId') or '').lower()
        side = str(row.get('side') or '').lower()
        price = row.get('price')
        size = row.get('size')
        ts = row.get('timestamp')
    try:
        return (tx, cond, side, round(float(price), 8), round(float(size), 6), int(float(ts)))
    except (TypeError, ValueError, OverflowError):
        return None

universe = json.loads((A / 'UNIVERSE_SNAPSHOT.json').read_text())
universe_rows = universe.get('rows') if isinstance(universe, dict) else universe
if not isinstance(universe_rows, list):
    raise SystemExit('universe snapshot has no rows')
condition_tokens = {}
all_tokens = set()
for row in universe_rows:
    if not isinstance(row, dict):
        continue
    cond = str(row.get('conditionId') or row.get('condition_id') or '').lower()
    yes = str(row.get('yes') or row.get('yes_token') or '')
    no = str(row.get('no') or row.get('no_token') or '')
    if cond and yes and no:
        condition_tokens[cond] = {'yes': yes, 'no': no}
        all_tokens.update((yes, no))
conditions = set(condition_tokens)

activity_receipt = json.loads((R / 'TARGET_ACTIVITY_RECEIPT.json').read_text())
activity = [json.loads(line) for line in (R / 'TARGET_ACTIVITY.jsonl').read_text().splitlines() if line.strip()]
fills = [json.loads(line) for line in (R / 'FILLS_PIT.jsonl').read_text().splitlines() if line.strip()]
orders = [json.loads(line) for line in (R / 'chain_lifecycle/orders.jsonl').read_text().splitlines() if line.strip()]

fills_in_scope = [r for r in fills if str(r.get('condition') or '').lower() in conditions]
orders_in_scope = [r for r in orders if str(r.get('condition') or '').lower() in conditions]
activity_in_scope = [r for r in activity if str(r.get('conditionId') or '').lower() in conditions]
all_activity_trades = [r for r in activity if str(r.get('type') or '').upper() == 'TRADE']
activity_trades = [r for r in activity_in_scope if str(r.get('type') or '').upper() == 'TRADE']
activity_ops = [r for r in activity_in_scope if str(r.get('type') or '').upper() in {'MERGE', 'CONVERSION', 'REDEEM'}]

activity_trade_by_key = {}
for row in activity_trades:
    key = trade_key(row)
    if key is not None:
        activity_trade_by_key.setdefault(key, []).append(row)
fill_by_key = defaultdict(list)
for row in fills_in_scope:
    key = trade_key(row, chain=True)
    if key is not None:
        fill_by_key[key].append(row)
matched_trade_keys = set(activity_trade_by_key) & set(fill_by_key)
unmatched_trade_keys = set(activity_trade_by_key) - set(fill_by_key)
unmatched_activity_rows = [row for key in sorted(unmatched_trade_keys) for row in activity_trade_by_key[key]]
unmatched_fill_rows = [row for key, rows in fill_by_key.items() if key not in activity_trade_by_key for row in rows]

by_event = defaultdict(lambda: {
    'activity_rows': 0, 'trade_rows': 0, 'operation_rows': 0,
    'matched_trade_rows': 0, 'unmatched_trade_rows': 0,
    'target_order_fills': 0, 'counterparty_taker_fills': 0,
    'target_order_hashes': set(), 'tokens': set(), 'conditions': set(),
    'fee_raw': 0, 'fill_shares': 0.0,
})
for row in activity_in_scope:
    ev = event_name(row)
    b = by_event[ev]
    b['activity_rows'] += 1
    typ = str(row.get('type') or '').upper()
    if typ == 'TRADE':
        b['trade_rows'] += 1
    elif typ in {'MERGE', 'CONVERSION', 'REDEEM'}:
        b['operation_rows'] += 1
for row in fills_in_scope:
    ev = event_name(row)
    b = by_event[ev]
    b['conditions'].add(str(row.get('condition') or '').lower())
    b['tokens'].add(str(row.get('token') or ''))
    if row.get('target_order') is True:
        b['target_order_fills'] += 1
        b['target_order_hashes'].add(str(row.get('order_hash') or '').lower())
    else:
        b['counterparty_taker_fills'] += 1
    try:
        b['fee_raw'] += int(row.get('fee') or 0)
        b['fill_shares'] += float(row.get('fill_shares') or 0)
    except (TypeError, ValueError, OverflowError):
        pass
for row in activity_trades:
    key = trade_key(row)
    if key in matched_trade_keys:
        by_event[event_name(row)]['matched_trade_rows'] += 1
    else:
        by_event[event_name(row)]['unmatched_trade_rows'] += 1

event_rows = []
for ev, b in sorted(by_event.items()):
    trade_reconciled = (b['trade_rows'] > 0 and b['unmatched_trade_rows'] == 0)
    target_order_event = b['target_order_fills'] > 0
    event_rows.append({
        'event': ev,
        'activity_rows': b['activity_rows'],
        'trade_rows': b['trade_rows'],
        'operation_rows': b['operation_rows'],
        'matched_trade_rows': b['matched_trade_rows'],
        'unmatched_trade_rows': b['unmatched_trade_rows'],
        'target_order_fills': b['target_order_fills'],
        'counterparty_taker_fills': b['counterparty_taker_fills'],
        'target_order_hashes': len(b['target_order_hashes']),
        'conditions': len(b['conditions']),
        'tokens': len(b['tokens']),
        'fill_shares': b['fill_shares'],
        'fee_raw_units': b['fee_raw'],
        'trade_reconciled': trade_reconciled,
        'has_target_order': target_order_event,
        'phase1_eligible': trade_reconciled and target_order_event,
    })

trade_reconciled_events = [x for x in event_rows if x['trade_reconciled']]
phase1_eligible_events = [x for x in event_rows if x['phase1_eligible']]
target_order_hashes = {str(r.get('order_hash') or '').lower() for r in orders_in_scope}
target_order_fills = [r for r in fills_in_scope if r.get('target_order') is True]
counterparty_fills = [r for r in fills_in_scope if r.get('target_order') is not True]
block_times = [r.get('block_time') for r in fills_in_scope if r.get('block_time') is not None]
token_mapping = []
for row in fills_in_scope:
    cond = str(row.get('condition') or '').lower()
    token = str(row.get('token') or '')
    legs = condition_tokens.get(cond, {})
    leg = 'yes' if token == legs.get('yes') else 'no' if token == legs.get('no') else None
    token_mapping.append(leg is not None)
activity_trade_count = len(all_activity_trades)
fill_count = len(fills_in_scope)
checks = {
    'activity_receipt_complete': activity_receipt.get('complete') is True,
    'activity_rows_in_exact_window': all(START <= float(r['timestamp']) <= STOP for r in activity),
    'in_scope_activity_trades_mapped': len(unmatched_trade_keys) == 0,
    'in_scope_fills_have_activity_row': len(unmatched_fill_rows) == 0,
    'in_scope_fills_have_block_time': len(block_times) == fill_count,
    'in_scope_fill_time_within_window': bool(block_times) and all(START <= float(x) <= STOP for x in block_times),
    'in_scope_fill_tokens_map_to_universe': all(token_mapping),
    'target_owned_order_sample_nonzero': len(orders_in_scope) > 0,
    'phase1_event_sample_at_least_30': len(phase1_eligible_events) >= 30,
}
status = 'PASS_OVERLAP' if all(checks.values()) else 'PARTIAL_OVERLAP' if fills_in_scope else 'NO_OVERLAP'
if activity_receipt.get('complete') is not True:
    status = 'DATA_BLOCKED'
result = {
    'schema': 'target_ee9d_phase0_overlap_v1',
    'status': status,
    'window': {'start_ts': START, 'stop_ts': STOP,
               'start_utc': '2026-11-24T22:16:07Z', 'stop_utc': '2026-11-25T01:16:00Z'},
    'target': TARGET, 'contract': CONTRACT,
    'universe': {'conditions': len(conditions), 'tokens': len(all_tokens),
                 'sha256': sha(A/'UNIVERSE_SNAPSHOT.json')},
    'inputs': {
        'activity': str(R/'TARGET_ACTIVITY.jsonl'), 'activity_sha256': sha(R/'TARGET_ACTIVITY.jsonl'),
        'fills': str(R/'chain_lifecycle/fills.jsonl'), 'fills_sha256': sha(R/'chain_lifecycle/fills.jsonl'),
        'orders': str(R/'chain_lifecycle/orders.jsonl'), 'orders_sha256': sha(R/'chain_lifecycle/orders.jsonl'),
        'fills_pit': str(R/'FILLS_PIT.jsonl'), 'fills_pit_sha256': sha(R/'FILLS_PIT.jsonl'),
    },
    'activity': {
        'rows': len(activity), 'trade_rows': activity_trade_count,
        'types': dict(sorted(Counter(str(r.get('type') or '') for r in activity).items())),
        'in_scope_rows': len(activity_in_scope), 'in_scope_trade_rows': len(activity_trades),
        'in_scope_operation_rows': len(activity_ops), 'unique_conditions': len({str(r.get('conditionId') or '').lower() for r in activity if r.get('conditionId')}),
    },
    'chain': {
        'fills_all_windows': len(fills), 'fills_in_scope': fill_count,
        'target_order_fills_in_scope': len(target_order_fills),
        'counterparty_taker_fills_in_scope': len(counterparty_fills),
        'target_orders_in_scope': len(orders_in_scope), 'target_order_hashes': len(target_order_hashes),
        'fill_role_counts': dict(sorted(Counter(str(r.get('order_role') or 'counterparty_taker') for r in fills_in_scope).items())),
        'fill_side_counts': dict(sorted(Counter(str(r.get('side') or '') for r in fills_in_scope).items())),
        'fill_shares': sum(float(r.get('fill_shares') or 0) for r in fills_in_scope),
        'target_order_shares': sum(float(r.get('fill_shares') or 0) for r in target_order_fills),
        'fee_raw_units': sum(int(r.get('fee') or 0) for r in fills_in_scope),
        'fee_usdc_6dp': sum(int(r.get('fee') or 0) for r in fills_in_scope) / 1_000_000,
        'block_min': min(int(r['block_number']) for r in fills_in_scope),
        'block_max': max(int(r['block_number']) for r in fills_in_scope),
        'block_time_min': min(block_times), 'block_time_max': max(block_times),
        'unique_tokens': len({str(r.get('token') or '') for r in fills_in_scope}),
        'unique_conditions': len({str(r.get('condition') or '').lower() for r in fills_in_scope}),
    },
    'reconciliation': {
        'activity_trade_keys': len(activity_trade_by_key),
        'matched_activity_trade_keys': len(matched_trade_keys),
        'unmatched_activity_trade_keys': len(unmatched_trade_keys),
        'unmatched_activity_rows': len(unmatched_activity_rows),
        'unmatched_fill_rows': len(unmatched_fill_rows),
        'event_count': len(event_rows),
        'trade_reconciled_events': len(trade_reconciled_events),
        'phase1_eligible_events': len(phase1_eligible_events),
        'inventory_complete_events': None,
        'inventory_status': 'NOT_EVALUATED_PHASE1_REQUIRES_FULL_EVENT_LIFECYCLE',
    },
    'checks': checks,
    'failed_checks': sorted(name for name, ok in checks.items() if not ok),
    'event_rows': event_rows,
    'point_in_time': {
        'fill_time_authority': 'Polygon block timestamp',
        'activity_timestamp_role': 'reconciliation only; not a decision-time availability claim',
        'l2_join_authority': 'block time and local L2 received/server time; Phase 1 only',
        'later_outcomes_used': False,
        'settlement_used': False,
    },
    'limitations': [
        'Phase 0 proves overlap and trade reconciliation, not inventory completeness.',
        'Activity rows are not evidence of order placement, cancellation or queue position.',
        'Counterparty-taker fills are target fills but not target-owned orders.',
        'No PnL, settlement, paper or live execution is evaluated.',
    ],
}
(R/'PHASE0_RESULT.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
(R/'EVENT_RECONCILIATION.jsonl').write_text(''.join(json.dumps(row, sort_keys=True) + '\n' for row in event_rows))
for row in fills_in_scope:
    pass
(R/'TARGET_FILLS_EE9D.jsonl').write_text(''.join(json.dumps(row, sort_keys=True) + '\n' for row in fills_in_scope))
(R/'TARGET_ORDERS_EE9D.jsonl').write_text(''.join(json.dumps(row, sort_keys=True) + '\n' for row in orders_in_scope))
print(json.dumps({
    'status': status, 'failed_checks': result['failed_checks'],
    'activity_trades': len(activity_trades), 'fills_in_scope': fill_count,
    'target_order_fills': len(target_order_fills),
    'counterparty_taker_fills': len(counterparty_fills),
    'target_orders': len(orders_in_scope),
    'events': len(event_rows), 'trade_reconciled_events': len(trade_reconciled_events),
    'phase1_eligible_events': len(phase1_eligible_events),
    'conditions': result['chain']['unique_conditions'],
    'tokens': result['chain']['unique_tokens'],
    'shares': result['chain']['fill_shares'],
    'fee_usdc_6dp': result['chain']['fee_usdc_6dp'],
}, indent=2, sort_keys=True))
raise SystemExit(0 if status == 'PASS_OVERLAP' else 1)
