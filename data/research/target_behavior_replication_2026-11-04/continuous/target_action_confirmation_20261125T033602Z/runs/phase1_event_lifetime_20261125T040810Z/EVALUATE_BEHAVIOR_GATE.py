#!/usr/bin/env python3
import json
import pathlib
import sys

RUN = pathlib.Path('/Users/ww/Project/poly_weather/data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z')
prereg = json.loads((RUN / 'PREREG.json').read_text())
result = json.loads((RUN / 'stage_c_conditional_replay/result.json').read_text())
g = prereg['behavior_gate']
all_metrics = result['all']
events = result['events']
checks = [
    ('minimum_evaluable_inventory_complete_events',
     events['evaluable'], g['minimum_evaluable_inventory_complete_events'], 'min'),
    ('merge_exact_accuracy', all_metrics['merge_exact_accuracy'],
     g['merge_exact_accuracy_min'], 'min'),
    ('conversion_bits_accuracy', all_metrics['conversion_bits_accuracy'],
     g['conversion_bits_accuracy_min'], 'min'),
    ('conversion_amount_accuracy', all_metrics['conversion_amount_accuracy'],
     g['conversion_amount_accuracy_min'], 'min'),
    ('conversion_exact_accuracy', all_metrics['conversion_exact_accuracy'],
     g['conversion_exact_accuracy_min'], 'min'),
    ('endogenous_action_accuracy', all_metrics['endogenous_action_accuracy'],
     g['endogenous_action_accuracy_min'], 'min'),
    ('post_conversion_selected_merge_share',
     all_metrics['post_conversion_selected_merge_share'],
     g['post_conversion_selected_merge_share_min'], 'min'),
    ('inventory_path_cosine', all_metrics['inventory_path_cosine'],
     g['inventory_path_cosine_min'], 'min'),
]
gate_rows = []
for name, observed, threshold, direction in checks:
    passed = observed is not None and (
        float(observed) >= float(threshold) if direction == 'min'
        else float(observed) <= float(threshold))
    gate_rows.append({'name': name, 'observed': observed, 'threshold': threshold,
                      'direction': direction, 'passed': passed})
payload = {
    'schema': 'target_action_phase1_behavior_gate_v1',
    'status': 'BEHAVIOR_GATE_PASSED' if all(row['passed'] for row in gate_rows)
              else 'BEHAVIOR_GATE_REJECTED',
    'production': 'NO-GO',
    'orders_submitted': 0,
    'live_account_orders_signed': 0,
    'credentials_read': False,
    'trial_count': 1,
    'behavior_evaluation_runs': 1,
    'infrastructure_attempts_without_result': 1,
    'events': events,
    'gates': gate_rows,
    'metrics': all_metrics,
    'source_result': 'stage_c_conditional_replay/result.json',
    'source_script_status_preserved': result['status'],
    'authorized_next_layer': 'selected target-owned taker execution audit only',
    'data_blocked': [
        'exact own-order placement',
        'cancel/replace lifecycle',
        'exact own queue position',
        'partial maker priority',
        'private fee receipts',
    ],
}
(RUN / 'BEHAVIOR_GATE.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
lines = [
    '# Phase 1 Behavior Gate', '',
    f"- status: **{payload['status']}**",
    f"- events: **{events['evaluable']}/{events['selected']}** evaluable and inventory-reconciled",
    '- production: **NO-GO**', '', '| metric | observed | threshold | result |',
    '|---|---:|---:|---|',
]
for row in gate_rows:
    lines.append(f"| {row['name']} | {row['observed']} | {row['threshold']} | {'PASS' if row['passed'] else 'FAIL'} |")
lines += ['', 'This gate authorizes only the selected taker execution audit. It does not authorize PnL, paper trading, live orders, maker-queue claims or production.']
(RUN / 'BEHAVIOR_GATE.md').write_text('\n'.join(lines) + '\n')
print(json.dumps({'status': payload['status'], 'failed': [row['name'] for row in gate_rows if not row['passed']]}, indent=2))
raise SystemExit(0 if payload['status'] == 'BEHAVIOR_GATE_PASSED' else 2)
