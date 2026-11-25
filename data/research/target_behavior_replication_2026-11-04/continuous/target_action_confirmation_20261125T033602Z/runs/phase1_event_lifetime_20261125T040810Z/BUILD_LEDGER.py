#!/usr/bin/env python3
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
sys.path.insert(0, str(ROOT / 'scripts'))
import conversion_inventory_ledger as cl
import target_event_lifetime as tel

RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z'


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


metadata = json.loads((RUN / 'EVENT_METADATA.json').read_text())
activity = load_jsonl(RUN / 'TARGET_ACTIVITY_47_ENRICHED.jsonl')
conversion_rows = json.loads((RUN / 'DECODED_CONVERSIONS.json').read_text())
conversion_by_tx = {str(row.get('tx') or '').lower(): row for row in conversion_rows}
scope = json.loads((RUN / 'SCOPE_AUDIT.json').read_text())
conversion_audit = tel.audit_conversions(activity, conversion_by_tx, metadata)
result = tel.build_lifetime_ledger(
    activity, conversion_by_tx, metadata,
    scope_report=scope,
    conversion_report=conversion_audit,
)
(RUN / 'CONVERSION_AUDIT.json').write_text(json.dumps(conversion_audit, indent=2, sort_keys=True) + '\n')
(RUN / 'LEDGER_EVENTS.jsonl').write_text(
    ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in result['events']))
(RUN / 'LEDGER_ERRORS.json').write_text(json.dumps(result['errors'], indent=2, sort_keys=True) + '\n')
(RUN / 'LEDGER_SUMMARY.json').write_text(json.dumps(result['summary'], indent=2, sort_keys=True) + '\n')
(RUN / 'STOP_INVENTORY.jsonl').write_text(
    ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in result['stop_inventory']))
phase_result = {
    'schema': 'target_event_lifetime_ledger_result_v1',
    'status': 'PASS' if (
        not scope.get('failed_checks') and conversion_audit.get('complete') and
        result['summary']['completeInventoryEvents'] == 47 and
        not result['errors']
    ) else 'DATA_INCOMPLETE',
    'scope': scope,
    'conversions': conversion_audit,
    'ledger': result['summary'],
    'inputs': {
        'activity_sha256': sha(RUN / 'TARGET_ACTIVITY_47_ENRICHED.jsonl'),
        'metadata_sha256': sha(RUN / 'EVENT_METADATA.json'),
        'conversions_sha256': sha(RUN / 'DECODED_CONVERSIONS.json'),
        'tx_positions_sha256': sha(RUN / 'TX_POSITIONS.jsonl'),
    },
    'production': 'NO-GO',
    'orders_submitted': 0,
    'live_account_orders_signed': 0,
}
(RUN / 'PHASE1_LEDGER_RESULT.json').write_text(json.dumps(phase_result, indent=2, sort_keys=True) + '\n')
print(json.dumps({
    'status': phase_result['status'],
    'events': result['summary']['events'],
    'completeInventoryEvents': result['summary']['completeInventoryEvents'],
    'completeConversionEvents': result['summary']['completeConversionEvents'],
    'errors': len(result['errors']),
    'conversion_audit': conversion_audit,
    'scope_failed': scope.get('failed_checks'),
}, indent=2, sort_keys=True))
raise SystemExit(0 if phase_result['status'] == 'PASS' else 2)
