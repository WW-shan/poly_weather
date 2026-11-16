#!/usr/bin/env python3
"""Independent raw-artifact audit for H-070."""
from __future__ import annotations

import hashlib
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

ARTIFACT = Path(__file__).resolve().parent
REPO = ARTIFACT.parents[6]
MANIFEST = json.loads((ARTIFACT / 'SCENARIO_MANIFEST.json').read_text())
PREREG = json.loads((ARTIFACT / 'PREREG.json').read_text())
LOCKED = json.loads((ARTIFACT / 'LOCKED_SOURCES.json').read_text())
SUMMARY = json.loads((ARTIFACT / 'SUMMARY.json').read_text())
RUN_STATUS = json.loads((ARTIFACT / 'RUN_STATUS.json').read_text())

checks = []


def check(name, condition, detail=None):
    checks.append({
        'name': name,
        'passed': bool(condition),
        'detail': detail,
    })


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


observed_hashes = {
    rel: sha256(REPO / rel)
    for rel in LOCKED['sources']
}
check('locked_source_count_matches',
      set(observed_hashes) == set(PREREG['locked_sources_sha256']),
      len(observed_hashes))
check('locked_source_hashes_match',
      observed_hashes == LOCKED['sources'] == PREREG['locked_sources_sha256'],
      {rel: observed_hashes[rel] == LOCKED['sources'].get(rel)
       for rel in observed_hashes if observed_hashes[rel] != LOCKED['sources'].get(rel)})

expected_nodes = {
    node_id
    for scenario in MANIFEST['scenarios']
    for node_id in scenario['node_ids']
}
root = ET.parse(ARTIFACT / 'pytest-junit.xml').getroot()
raw = {}
for case in root.iter('testcase'):
    file_attr = case.get('file')
    classname = case.get('classname', '')
    if file_attr:
        relative = Path(file_attr).as_posix()
        if relative.startswith('./'):
            relative = relative[2:]
    else:
        relative = classname.replace('.', '/') + '.py'
    node_id = f"{relative}::{case.get('name')}"
    if case.find('failure') is not None:
        state = 'failed'
    elif case.find('error') is not None:
        state = 'error'
    elif case.find('skipped') is not None:
        state = 'skipped'
    else:
        state = 'passed'
    raw[node_id] = state

check('junit_raw_case_count', len(raw) == 74, len(raw))
check('junit_raw_case_set_matches_manifest', set(raw) == expected_nodes,
      {'missing': sorted(expected_nodes - set(raw)),
       'extra': sorted(set(raw) - expected_nodes)})
check('junit_all_cases_passed',
      len(raw) == len(expected_nodes) and all(v == 'passed' for v in raw.values()),
      {v: sum(1 for x in raw.values() if x == v)
       for v in sorted(set(raw.values()))})
check('junit_no_skips', 'skipped' not in raw.values())
check('junit_no_failures_or_errors',
      not ({'failed', 'error'} & set(raw.values())))

scenario_recompute = []
for scenario in MANIFEST['scenarios']:
    statuses = [raw.get(node_id, 'missing') for node_id in scenario['node_ids']]
    scenario_recompute.append({
        'id': scenario['id'],
        'passed': bool(statuses) and all(v == 'passed' for v in statuses),
        'test_count': len(statuses),
        'missing_count': sum(v == 'missing' for v in statuses),
        'nonpass_count': sum(v != 'passed' for v in statuses),
    })
check('all_scenarios_recomputed_pass',
      len(scenario_recompute) == 12 and all(x['passed'] for x in scenario_recompute),
      scenario_recompute)

result_rows = []
for line in (ARTIFACT / 'SCENARIO_RESULTS.tsv').read_text().splitlines()[1:]:
    scenario_id, status, count, failed = line.split('\t')
    result_rows.append({
        'id': scenario_id, 'status': status,
        'test_count': int(count), 'failed_test_count': int(failed),
    })
check('scenario_results_tsv_matches',
      result_rows == [
          {
              'id': x['id'],
              'status': 'PASS' if x['passed'] else 'FAIL',
              'test_count': x['test_count'],
              'failed_test_count': x['nonpass_count'],
          }
          for x in scenario_recompute
      ])

network_lines = [
    line for line in (ARTIFACT / 'NETWORK_ATTEMPTS.jsonl').read_text().splitlines()
    if line.strip()
]
check('network_attempt_log_empty', network_lines == [], network_lines)
check('summary_ok_and_verdict',
      SUMMARY['ok'] is True
      and SUMMARY['verdict'] == PREREG['decision_on_pass'],
      SUMMARY['verdict'])
check('run_status_complete',
      RUN_STATUS['lifecycle'] == 'COMPLETE'
      and RUN_STATUS['terminal_classification'] == PREREG['decision_on_pass'],
      RUN_STATUS['lifecycle'])
check('all_summary_gates_true',
      all(SUMMARY['gates'].values()), SUMMARY['gates'])
check('no_network_attempts_in_summary', SUMMARY['network_attempts'] == [])
check('matrix_unique_nodes_74', SUMMARY['unique_node_count'] == 74)
check('matrix_executed_cases_74', SUMMARY['executed_case_count'] == 74)
check('matrix_scenario_count_12', SUMMARY['scenario_count'] == 12)
check('matrix_scenario_pass_count_12',
      SUMMARY['scenario_pass_count'] == 12)
check('external_prerequisites_complete',
      set(SUMMARY['external_status']) == set(PREREG['external_prerequisites'])
      and set(SUMMARY['external_status']) == set(MANIFEST['external_prerequisites']))
expected_external = {
    key: 'DATA_BLOCKED' if key.startswith('X04') else 'EXTERNAL_BLOCKED'
    for key in PREREG['external_prerequisites']
}
check('external_statuses_are_blocked',
      SUMMARY['external_status'] == expected_external,
      SUMMARY['external_status'])
check('child_peak_rss_within_budget',
      SUMMARY['child_peak_rss_bytes']
      < PREREG['resource_budget']['expected_peak_rss_mib_lt'] * 1024 * 1024,
      SUMMARY['child_peak_rss_bytes'])

pre = json.loads((ARTIFACT / 'PRE_RUN_RESOURCES.json').read_text())
post_disk = sum(p.stat().st_size for p in ARTIFACT.rglob('*') if p.is_file())
growth = post_disk - pre['matrix_disk_bytes_before']
check('artifact_disk_growth_within_budget',
      growth < PREREG['resource_budget']['disk_bytes_lt'], growth)

prohibited = [token for token in PREREG['prohibited_tokens']
              if token.lower() in json.dumps(MANIFEST).lower()]
check('no_prohibited_route_in_manifest', prohibited == [], prohibited)
check('scope_no_real_orders',
      SUMMARY['scope_boundary']['real_orders_submitted'] == 0
      and SUMMARY['scope_boundary']['live_account_orders_signed'] == 0
      and SUMMARY['scope_boundary']['pnl_computed'] is False,
      SUMMARY['scope_boundary'])

result = {
    'schema': 'poly_weather.h070.audit.v1',
    'audited_utc': __import__('datetime').datetime.now(
        __import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'checks_passed': sum(x['passed'] for x in checks),
    'checks_total': len(checks),
    'ok': all(x['passed'] for x in checks),
    'checks': checks,
    'independent_inputs': {
        'manifest_sha256': sha256(ARTIFACT / 'SCENARIO_MANIFEST.json'),
        'prereg_sha256': sha256(ARTIFACT / 'PREREG.json'),
        'junit_sha256': sha256(ARTIFACT / 'pytest-junit.xml'),
        'summary_sha256': sha256(ARTIFACT / 'SUMMARY.json'),
        'run_status_sha256': sha256(ARTIFACT / 'RUN_STATUS.json'),
        'network_attempts_sha256': sha256(ARTIFACT / 'NETWORK_ATTEMPTS.jsonl'),
    },
}
(ARTIFACT / 'AUDIT.json').write_text(
    json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(json.dumps({
    'ok': result['ok'],
    'checks_passed': result['checks_passed'],
    'checks_total': result['checks_total'],
    'failed_checks': [x for x in checks if not x['passed']],
}, indent=2, sort_keys=True))
raise SystemExit(0 if result['ok'] else 1)
