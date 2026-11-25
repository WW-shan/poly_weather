#!/usr/bin/env python3
import collections
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
sys.path.insert(0, str(ROOT / 'scripts'))
import conversion_inventory_ledger as cl
import target_conversions as tc
import target_event_lifetime as tel

RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z'
PHASE0 = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z'
STOP_TS = 1795569360.3717859
FETCH_START_TS = 1795407050


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


metadata = json.loads((RUN / 'EVENT_METADATA.json').read_text())
expected = [line.split('\t', 1)[0] for line in (PHASE0 / 'PHASE1_EVENTS.tsv').read_text().splitlines() if line.strip()]
expected_set = set(expected)
activity = cl.load_activity([RUN / 'TARGET_ACTIVITY_LIFETIME_ALL.jsonl'])
scoped = [
    row for row in activity
    if str(row.get('eventSlug') or row.get('event') or '') in expected_set
    and float(row.get('timestamp') or 0) <= STOP_TS
]
(RUN / 'TARGET_ACTIVITY_47_RAW.jsonl').write_text(
    ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in scoped))

hashes = sorted({str(row.get('transactionHash') or '').lower() for row in scoped if row.get('transactionHash')})
txs, missing_tx = tc.capture_tx_inputs(
    hashes,
    raw_output=str(RUN / 'ACTIVITY_TX_INPUTS.jsonl'),
    chunk=40,
    rpc='https://polygon-bor-rpc.polkadot.io' if False else 'https://polygon-bor-rpc.publicnode.com',
    proxy=None,
    retries=4,
)
positions = {}
position_rows = []
for tx, row in txs.items():
    try:
        block = int(str(row.get('blockNumber')), 0)
        index = int(str(row.get('transactionIndex')), 0)
    except (TypeError, ValueError):
        continue
    positions[tx.lower()] = {'block': block, 'index': index}
    position_rows.append({'hash': tx.lower(), 'block': block, 'index': index})
position_rows.sort(key=lambda row: (row['block'], row['index'], row['hash']))
(RUN / 'TX_POSITIONS.jsonl').write_text(
    ''.join(json.dumps(row, sort_keys=True) + '\n' for row in position_rows))

enriched = []
for row in scoped:
    item = dict(row)
    position = positions.get(str(row.get('transactionHash') or '').lower())
    if position:
        item['_chainBlockNumber'] = position['block']
        item['_chainTransactionIndex'] = position['index']
    enriched.append(item)
(RUN / 'TARGET_ACTIVITY_47_ENRICHED.jsonl').write_text(
    ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in enriched))

phase0_activity = cl.load_activity([PHASE0 / 'TARGET_ACTIVITY.jsonl'])
phase0_trade_keys = {
    key for row in phase0_activity
    if str(row.get('eventSlug') or '') in expected_set
    and str(row.get('type') or '').upper() == 'TRADE'
    for key in [tel.activity_trade_key(row)]
    if key is not None
}
scope = tel.audit_lifetime_scope(
    enriched, metadata, expected,
    fetch_start_ts=FETCH_START_TS,
    stop_ts=STOP_TS,
    tx_positions=positions,
    phase0_trade_keys=phase0_trade_keys,
)
same_tx = tel.audit_same_tx_order(enriched)
scope['same_tx_order'] = same_tx
if not same_tx['complete']:
    scope['failed_checks'].append('same_tx_order_complete')
scope['checks'] = {name: value for name, value in scope.items()
                   if name in {
                       'population_complete', 'metadata_complete',
                       'conditions_in_metadata', 'fetch_before_creation',
                       'activity_after_creation', 'activity_within_stop',
                       'chain_order_complete', 'phase0_trade_coverage'}}
scope['checks']['same_tx_order_complete'] = same_tx['complete']
scope['activity_types'] = dict(sorted(collections.Counter(
    str(row.get('type') or '').upper() for row in enriched).items()))
scope['activity_events'] = len({str(row.get('eventSlug') or '') for row in enriched})
scope['activity_conditions'] = len({str(row.get('conditionId') or '').lower()
                                    for row in enriched if row.get('conditionId')})
scope['activity_hashes'] = {
    'raw': sha(RUN / 'TARGET_ACTIVITY_47_RAW.jsonl'),
    'enriched': sha(RUN / 'TARGET_ACTIVITY_47_ENRICHED.jsonl'),
    'tx_inputs': sha(RUN / 'ACTIVITY_TX_INPUTS.jsonl'),
    'tx_positions': sha(RUN / 'TX_POSITIONS.jsonl'),
}
scope['tx_inputs'] = {
    'requested': len(hashes),
    'available': len(txs),
    'missing': missing_tx,
    'positions': len(positions),
}
(RUN / 'SCOPE_AUDIT.json').write_text(json.dumps(scope, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'rows': len(enriched),
    'types': scope['activity_types'],
    'events': scope['activity_events'],
    'conditions': scope['activity_conditions'],
    'tx_requested': len(hashes),
    'tx_available': len(txs),
    'tx_positions': len(positions),
    'failed_checks': scope['failed_checks'],
    'same_tx_ambiguous': len(same_tx['ambiguous']),
}, indent=2, sort_keys=True))
raise SystemExit(0 if not scope['failed_checks'] else 2)
