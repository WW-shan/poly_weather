#!/usr/bin/env python3
import hashlib
import json
import math
import pathlib

RUN = pathlib.Path('/Users/ww/Project/poly_weather/data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z')
ROOT = pathlib.Path('/Users/ww/Project/poly_weather')


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def close(left, right, tol=1e-12):
    return abs(float(left) - float(right)) <= tol


prereg = json.loads((RUN / 'PREREG.json').read_text())
prereg_line = (RUN / 'PREREG.sha256').read_text().split()[0]
gate = json.loads((RUN / 'BEHAVIOR_GATE.json').read_text())
ledger_summary = json.loads((RUN / 'LEDGER_SUMMARY.json').read_text())
ledger_events = load_jsonl(RUN / 'LEDGER_EVENTS.jsonl')
ledger_errors = json.loads((RUN / 'LEDGER_ERRORS.json').read_text())
conversion_audit = json.loads((RUN / 'CONVERSION_AUDIT.json').read_text())
scope = json.loads((RUN / 'SCOPE_AUDIT.json').read_text())
receipt = json.loads((RUN / 'TARGET_ACTIVITY_LIFETIME_RECEIPT.json').read_text())
result = json.loads((RUN / 'stage_c_conditional_replay/result.json').read_text())
details = result['details']
evaluable = [row for row in details if row.get('evaluable') and row.get('inventory_reconciled')]
merge_actions = sum(int(row.get('merge_actions') or 0) for row in evaluable)
conv_actions = sum(int(row.get('conversion_actions') or 0) for row in evaluable)
endogenous = sum(int(row.get('endogenous_actions') or 0) for row in evaluable)
post_selected = sum(float(row.get('post_conversion_selected_merge_shares') or 0) for row in evaluable)
post_all = sum(float(row.get('post_conversion_all_merge_shares') or 0) for row in evaluable)
cosines = [float(row['inventory_path_cosine']) for row in evaluable if row.get('inventory_path_cosine') is not None]
metrics = {
    'merge_exact_accuracy': sum(int(row.get('merge_exact') or 0) for row in evaluable) / merge_actions,
    'conversion_bits_accuracy': sum(int(row.get('conversion_bits_matches') or 0) for row in evaluable) / conv_actions,
    'conversion_amount_accuracy': sum(int(row.get('conversion_amount_matches') or 0) for row in evaluable) / conv_actions,
    'conversion_exact_accuracy': sum(int(row.get('conversion_exact') or 0) for row in evaluable) / conv_actions,
    'endogenous_action_accuracy': sum(int(row.get('endogenous_type_matches') or 0) for row in evaluable) / endogenous,
    'post_conversion_selected_merge_share': post_selected / post_all,
    'inventory_path_cosine': sum(cosines) / len(cosines),
}
checks = {
    'prereg_hash_matches': sha(RUN / 'PREREG.json') == prereg_line,
    'code_hashes_match_prereg': all(sha(ROOT / path) == digest for path, digest in prereg['source_code'].items()),
    'activity_receipt_complete': receipt.get('complete') is True,
    'activity_rows_consistent': receipt.get('row_count') == 13369 and receipt.get('data_sha256') == sha(RUN / 'TARGET_ACTIVITY_LIFETIME_ALL.jsonl'),
    'scope_all_checks_pass': not scope.get('failed_checks'),
    'ledger_47_complete': ledger_summary.get('completeInventoryEvents') == 47 and len(ledger_events) == 47,
    'ledger_no_errors': ledger_errors == [] and ledger_summary.get('errors') == 0,
    'conversions_253_complete': conversion_audit.get('complete') is True and conversion_audit.get('decoded') == 253,
    'stage_c_47_evaluable': result['events']['evaluable'] == 47 and len(evaluable) == 47,
    'stage_c_47_inventory_reconciled': result['events']['inventory_reconciled'] == 47,
    'merge_exact_recomputed': close(metrics['merge_exact_accuracy'], result['all']['merge_exact_accuracy']),
    'conversion_bits_recomputed': close(metrics['conversion_bits_accuracy'], result['all']['conversion_bits_accuracy']),
    'conversion_amount_recomputed': close(metrics['conversion_amount_accuracy'], result['all']['conversion_amount_accuracy']),
    'conversion_exact_recomputed': close(metrics['conversion_exact_accuracy'], result['all']['conversion_exact_accuracy']),
    'endogenous_type_recomputed': close(metrics['endogenous_action_accuracy'], result['all']['endogenous_action_accuracy']),
    'post_conversion_merge_recomputed': close(metrics['post_conversion_selected_merge_share'], result['all']['post_conversion_selected_merge_share']),
    'inventory_cosine_recomputed': close(metrics['inventory_path_cosine'], result['all']['inventory_path_cosine']),
    'behavior_gate_passed': gate.get('status') == 'BEHAVIOR_GATE_PASSED',
    'production_no_go': gate.get('production') == 'NO-GO',
}
failed = [name for name, passed in checks.items() if not passed]
payload = {
    'schema': 'target_action_phase1_independent_audit_v1',
    'status': 'PASS' if not failed else 'FAIL',
    'checks': checks,
    'failed_checks': failed,
    'recomputed_metrics': metrics,
    'source_hashes': {
        'stage_c_result': sha(RUN / 'stage_c_conditional_replay/result.json'),
        'behavior_gate': sha(RUN / 'BEHAVIOR_GATE.json'),
        'ledger_events': sha(RUN / 'LEDGER_EVENTS.jsonl'),
        'decoded_conversions': sha(RUN / 'DECODED_CONVERSIONS.json'),
        'prereg': sha(RUN / 'PREREG.json'),
    },
}
(RUN / 'PHASE1_INDEPENDENT_AUDIT.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
print(json.dumps({'status': payload['status'], 'failed_checks': failed, 'recomputed_metrics': metrics}, indent=2, sort_keys=True))
raise SystemExit(0 if not failed else 1)
