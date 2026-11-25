#!/usr/bin/env python3
import collections
import hashlib
import json
import pathlib

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase2_taker_execution_20261125T042841Z'
PHASE1 = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z'
START = 1795558567.799967
STOP = 1795569360.3717859


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


orders = load_jsonl(RUN / 'chain_lifecycle_lifetime/orders.jsonl')
activity = load_jsonl(PHASE1 / 'TARGET_ACTIVITY_47_ENRICHED.jsonl')
token_leg = {}
token_condition = {}
conflicts = []
for row in activity:
    if str(row.get('type') or '').upper() != 'TRADE':
        continue
    token = str(row.get('asset') or '')
    leg = str(row.get('outcome') or '').lower()
    condition = str(row.get('conditionId') or '').lower()
    if token and leg in {'yes', 'no'}:
        old = token_leg.get(token)
        if old is not None and old != leg:
            conflicts.append({'token': token, 'legs': [old, leg]})
        token_leg[token] = leg
        token_condition[token] = condition
if conflicts:
    raise SystemExit(f'token leg conflicts: {conflicts[:5]}')

for order in orders:
    order['leg'] = token_leg.get(str(order.get('token') or ''))
    order['condition'] = str(order.get('condition') or token_condition.get(str(order.get('token') or '')) or '').lower()
missing_legs = [order for order in orders if not order.get('leg')]

makers_by_condition = collections.defaultdict(list)
for order in orders:
    if str(order.get('role') or '').lower() == 'maker':
        makers_by_condition[order['condition']].append(float(order.get('first_ts') or 0))

def prior_maker_1h(order):
    signal_ts = float(order.get('first_ts') or 0)
    return any(signal_ts - 3600 <= ts < signal_ts for ts in makers_by_condition[order['condition']])

takers = [order for order in orders if str(order.get('role') or '').lower() == 'taker']
takers_in_window = [order for order in takers if START <= float(order.get('first_ts') or 0) < STOP]
cheap_yes = [order for order in takers_in_window if order.get('leg') == 'yes' and float(order.get('vwap') or 1) < 0.30]
primary = [order for order in cheap_yes if not prior_maker_1h(order)]
primary.sort(key=lambda row: (float(row['first_ts']), row['condition'], row['order_hash']))
cheap_yes.sort(key=lambda row: (float(row['first_ts']), row['condition'], row['order_hash']))
takers_in_window.sort(key=lambda row: (float(row['first_ts']), row['condition'], row['order_hash']))

def compact(order, branch):
    return {
        'branch': branch,
        'order_hash': order['order_hash'],
        'condition': order['condition'],
        'token': order['token'],
        'leg': order['leg'],
        'side': order['side'],
        'target_vwap': float(order['vwap']),
        'target_shares': float(order['total_shares']),
        'target_cost': float(order['total_cost']),
        'signal_ts': float(order['first_ts']),
        'last_fill_ts': float(order['last_ts']),
        'fill_count': int(order['fill_count']),
        'prior_maker_within_1h': prior_maker_1h(order),
    }

(RUN / 'SIGNALS.jsonl').write_text(''.join(
    json.dumps(compact(row, 'fresh_cheap_yes_target_taker'), sort_keys=True) + '\n'
    for row in primary))
(RUN / 'SIGNALS_UNFILTERED_CHEAP_YES.jsonl').write_text(''.join(
    json.dumps(compact(row, 'unfiltered_cheap_yes_target_taker'), sort_keys=True) + '\n'
    for row in cheap_yes))
(RUN / 'SIGNALS_ALL_TARGET_TAKER.jsonl').write_text(''.join(
    json.dumps(compact(row, 'all_target_taker'), sort_keys=True) + '\n'
    for row in takers_in_window))
summary = {
    'orders': len(orders),
    'missing_leg_orders': len(missing_legs),
    'token_leg_conflicts': len(conflicts),
    'taker_orders_total': len(takers),
    'taker_orders_in_window': len(takers_in_window),
    'unfiltered_cheap_yes': len(cheap_yes),
    'fresh_cheap_yes_primary': len(primary),
    'primary_shares': sum(float(row['total_shares']) for row in primary),
    'primary_conditions': len({row['condition'] for row in primary}),
    'primary_events': len({row['condition'] for row in primary}),
    'primary_price_min': min((float(row['vwap']) for row in primary), default=None),
    'primary_price_max': max((float(row['vwap']) for row in primary), default=None),
    'input_hashes': {
        'orders': hashlib.sha256((RUN / 'chain_lifecycle_lifetime/orders.jsonl').read_bytes()).hexdigest(),
        'activity': hashlib.sha256((PHASE1 / 'TARGET_ACTIVITY_47_ENRICHED.jsonl').read_bytes()).hexdigest(),
    },
}
(RUN / 'SIGNAL_SELECTION.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
print(json.dumps(summary, indent=2, sort_keys=True))
