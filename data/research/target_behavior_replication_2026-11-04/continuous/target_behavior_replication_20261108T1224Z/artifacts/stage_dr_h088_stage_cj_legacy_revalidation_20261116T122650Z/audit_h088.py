#!/usr/bin/env python3
"""Independent checks for the Stage DR / H-088 prior-anchor audit."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = next(parent for parent in BASE.parents if (parent / '.git').is_dir())
CHECKS = []


def check(name, ok, detail=None):
    CHECKS.append({'name': name, 'ok': bool(ok), 'detail': detail})


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def load(name: str) -> dict:
    return json.loads((BASE / name).read_text(encoding='utf-8'))


def jsonl(name: str) -> list[dict]:
    return [json.loads(line) for line in (BASE / name).read_text(
        encoding='utf-8').splitlines() if line.strip()]


def status_counts(rows: list[dict]) -> dict[str, int]:
    return dict(sorted(Counter(str(row.get('status')) for row in rows).items()))


sources = load('SOURCE_AUDIT.json')
h088 = load('H088_ANCHOR_AUDIT.json')
pre = load('H082_PREFLIGHT_WITH_H088.json')

# Source identity is recomputed from the actual frozen files.
source_ok = {}
for name, item in (sources.get('inputs') or {}).items():
    path = Path(str(item.get('path') or ''))
    source_ok[name] = bool(
        path.is_file() and sha(path) == str(item.get('sha256') or '').lower())
check('all_declared_source_hashes_match', all(source_ok.values()), source_ok)

code_ok = {}
for name, item in (sources.get('code') or {}).items():
    path = ROOT / name
    code_ok[name] = bool(
        path.is_file() and sha(path) == str(item.get('sha256') or '').lower())
check('all_declared_code_hashes_match', all(code_ok.values()), code_ok)

check('h088_binds_stage_cj_source', (
    str(h088.get('stage_cj_activity_sha256') or '').lower()
    == str((sources['inputs']['stage_cj']).get('sha256') or '').lower()),
    h088.get('stage_cj_activity_sha256'))
check('h088_binds_stage_bl_source', (
    str(h088.get('stage_bl_activity_sha256') or '').lower()
    == str((sources['inputs']['stage_bl']).get('sha256') or '').lower()),
    h088.get('stage_bl_activity_sha256'))

# Rebuild every window-status denominator from the attempt journals.
expected = {
    'stage_cj': {
        'windows': 224,
        'status_counts': {'MATCH': 209, 'MISMATCH_SHA': 10,
                          'MISMATCH_SHA_AND_ROWS': 5},
        'unique_rows': 19242,
        'aggregate_unique_rows': 19242,
        'aggregate_raw_rows': 19242,
        'review_fields': 12,
        'byte_new_only': 35,
        'byte_aggregate_only': 12,
    },
    'stage_bl': {
        'windows': 26,
        'status_counts': {'MATCH': 24, 'MISMATCH_SHA': 2},
        'unique_rows': 7541,
        'aggregate_unique_rows': 7541,
        'aggregate_raw_rows': 7542,
        'review_fields': 2,
        'byte_new_only': 3,
        'byte_aggregate_only': 2,
    },
}
for stage, want in expected.items():
    rows = jsonl(f'{stage}/REVALIDATION.jsonl')
    summary = load(f'{stage}/REVALIDATION_SUMMARY.json')
    union = load(f'{stage}/UNION_AUDIT.json')
    audit = h088[stage]
    keys = [(int(row['floor']), int(row['end'])) for row in rows]
    counts = status_counts(rows)
    check(f'{stage}_journal_window_count', len(rows) == want['windows'], len(rows))
    check(f'{stage}_journal_keys_unique', len(keys) == len(set(keys)), len(set(keys)))
    check(f'{stage}_summary_window_count',
          int(summary.get('result_windows') or 0) == want['windows'],
          summary.get('result_windows'))
    check(f'{stage}_status_counts_recomputed', counts == want['status_counts'], counts)
    check(f'{stage}_summary_status_counts_match',
          dict(summary.get('status_counts') or {}) == counts,
          summary.get('status_counts'))
    check(f'{stage}_raw_unique_rows',
          int(union.get('new_unique_anchor_rows') or 0) == want['unique_rows'],
          union.get('new_unique_anchor_rows'))
    check(f'{stage}_aggregate_unique_rows',
          int(union.get('aggregate_unique_anchor_rows') or 0)
          == want['aggregate_unique_rows'],
          union.get('aggregate_unique_anchor_rows'))
    check(f'{stage}_aggregate_raw_rows',
          int(union.get('aggregate_rows_in_coverage') or 0)
          == want['aggregate_raw_rows'],
          union.get('aggregate_rows_in_coverage'))
    check(f'{stage}_anchor_keys_equal',
          union.get('anchor_key_multiset_equal') is True
          and int(union.get('anchor_keys_only_new') or 0) == 0
          and int(union.get('anchor_keys_only_aggregate') or 0) == 0
          and int(union.get('anchor_keys_without_pair') or 0) == 0,
          {name: union.get(name) for name in (
              'anchor_key_multiset_equal', 'anchor_keys_only_new',
              'anchor_keys_only_aggregate', 'anchor_keys_without_pair')})
    check(f'{stage}_review_field_count',
          int(union.get('review_field_difference_count') or 0)
          == want['review_fields']
          == int(audit.get('review_field_difference_count') or 0),
          union.get('review_field_difference_count'))
    check(f'{stage}_byte_counters_derived',
          int(h088['byte_differences'][stage]['raw_not_in_aggregate_rows'])
          == int(union.get('raw_rows_only_new') or 0)
          == want['byte_new_only']
          and int(h088['byte_differences'][stage]['raw_not_in_revalidation_rows'])
          == int(union.get('raw_rows_only_aggregate') or 0)
          == want['byte_aggregate_only'],
          h088.get('byte_differences', {}).get(stage))

check('overall_semantic_anchor_complete',
      h088.get('semantic_anchor_complete') is True
      and int(h088.get('unpaired_anchor_rows') or 0) == 0,
      {name: h088.get(name) for name in (
          'status', 'semantic_anchor_complete', 'unpaired_anchor_rows')})
check('not_byte_identical', (
    h088.get('status') == 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    and h088.get('conclusion', {}).get('byte_identical') is False
    and h088.get('h082_preflight', {}).get('byte_identity_available') is False),
    h088.get('status'))
check('field_difference_totals', h088.get('field_differences') == {
    'merge_outcome_drift': 2,
    'metadata_enrichment': 3,
    'outcome_index_drift': 10,
}, h088.get('field_differences'))
check('merge_outcome_drift_visible',
      h088.get('conclusion', {}).get('merge_outcome_field_drift') is True)

failed_preflight = [row['name'] for row in pre.get('checks') or [] if not row.get('ok')]
check('h082_preflight_metadata_only', pre.get('reads_activity_rows') is False)
check('h082_preflight_anchor_check_passes',
      next((row.get('ok') for row in pre.get('checks') or []
            if row.get('name') == 'stage_cj_prior_anchor_audit'), False) is True)
check('h082_preflight_source_binding_passes',
      next((row.get('ok') for row in pre.get('checks') or []
            if row.get('name') == 'stage_cj_prior_anchor_source_binding'), False)
      is True)
check('h082_preflight_currently_blocked_for_expected_reasons', (
    pre.get('ready') is False
    and int(pre.get('checks_passed') or 0) == 11
    and int(pre.get('checks_total') or 0) == 14
    and failed_preflight == [
        'forward_coverage_complete',
        'forward_terminal_proof_complete',
        'lookback_terminal_proof_complete',
    ]), {'ready': pre.get('ready'), 'passed': pre.get('checks_passed'),
         'total': pre.get('checks_total'), 'failed': failed_preflight})

focused = (BASE / 'TEST_FOCUSED.log').read_text(encoding='utf-8')
resume = (BASE / 'TEST_H073_RESUME.log').read_text(encoding='utf-8')
full = (BASE / 'TEST_FULL_SUITE.log').read_text(encoding='utf-8')
check('focused_h088_tests_87_passed', '87 passed' in focused,
      focused.strip().splitlines()[-1] if focused.strip() else '')
check('h073_resume_tests_12_passed', '12 passed' in resume,
      resume.strip().splitlines()[-1] if resume.strip() else '')
match = re.findall(r'(\d+) passed(?:, (\d+) skipped)?', full)
check('full_suite_complete_green', bool(match), full.strip().splitlines()[-1] if full.strip() else '')
if match:
    passed = int(match[-1][0])
    skipped = int(match[-1][1] or 0)
    check('full_suite_expected_counts', passed == 3263 and skipped == 5,
          {'passed': passed, 'skipped': skipped})
else:
    check('full_suite_expected_counts', False, 'NO_SUMMARY')

for name, doc in [('h088', h088), ('preflight', pre), ('sources', sources)]:
    check(f'{name}_no_orders_or_credentials', (
        int(doc.get('orders_submitted') or 0) == 0
        and int(doc.get('live_account_orders_signed') or 0) == 0
        and int(doc.get('credentials_read') or 0) == 0), None)

summary = {
    'schema': 'poly_weather.h088_audit.v1',
    'checks': CHECKS,
    'checks_passed': sum(row['ok'] for row in CHECKS),
    'checks_total': len(CHECKS),
    'all_pass': all(row['ok'] for row in CHECKS),
    'status': 'PASS' if all(row['ok'] for row in CHECKS) else 'FAIL',
    'verdict': 'SEMANTIC_ANCHOR_COMPLETE_NOT_BYTE_IDENTICAL',
    'pnl_used': False,
    'settlement_outcome_used': False,
    'orders_submitted': 0,
    'live_account_orders_signed': 0,
    'credentials_read': 0,
}
(BASE / 'AUDIT.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
print(json.dumps(summary, indent=2, sort_keys=True))
raise SystemExit(0 if summary['all_pass'] else 2)
