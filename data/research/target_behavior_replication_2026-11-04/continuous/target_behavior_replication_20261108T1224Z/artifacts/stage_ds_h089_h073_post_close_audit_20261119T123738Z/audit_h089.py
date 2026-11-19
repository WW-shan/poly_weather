#!/usr/bin/env python3
"""Independent closure audit for the H-089 post-close integrity record."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--source', required=True)
    parser.add_argument('--revalidation-run', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    ds = Path(args.artifact).resolve()
    source = Path(args.source).resolve()
    run = Path(args.revalidation_run).resolve()
    checks = []

    def add(name: str, ok: bool, detail) -> None:
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})

    process = (ds / 'source_observations/PROCESS_CHECK.txt').read_text()
    process_values = dict(line.split('=', 1) for line in process.splitlines())
    add('launchd_and_observer_stopped',
        process_values.get('launchd_matches') == '0'
        and process_values.get('observer_processes') == '0', process_values)

    before = (ds / 'source_observations/SOURCE_SHA256.txt').read_text().strip()
    after = (ds / 'source_observations/SOURCE_SHA256_AFTER_REVALIDATION.txt').read_text().strip()
    add('source_artifact_hashes_unchanged', before == after,
        {'before_sha256': before.split()[0], 'after_sha256': after.split()[0],
         'identical': before == after})

    selection = load(run / 'revalidation/LEGACY_SELECTION.json')
    recon = load(ds / 'OBSERVER_FINAL_RECONCILIATION.json')
    add('activity_hash_binds_selection',
        selection.get('activity_windows_sha256') == recon.get('source_activity_sha256')
        and recon.get('source_activity_sha256_matches_selection') is True,
        {'activity_sha256': recon.get('source_activity_sha256'),
         'selection_sha256': selection.get('activity_windows_sha256')})

    summary = load(run / 'revalidation/REVALIDATION_SUMMARY.json')
    add('all_selected_windows_attempted',
        summary.get('legacy_windows') == 358
        and summary.get('attempted_windows') == 358,
        {key: summary.get(key) for key in ('legacy_windows', 'attempted_windows')})
    add('revalidation_source_stable', summary.get('source_stable') is True,
        {'before': summary.get('source_windows_sha256'),
         'after': summary.get('source_windows_sha256_after')})
    add('revalidation_failed_closed',
        summary.get('all_match') is False
        and summary.get('revalidated_artifact_ready') is False
        and not (run / 'revalidated_artifact').exists(),
        {'all_match': summary.get('all_match'),
         'revalidated_artifact_ready': summary.get('revalidated_artifact_ready'),
         'revalidated_artifact_exists': (run / 'revalidated_artifact').exists()})
    expected_status_counts = {
        'MATCH': 340, 'MISMATCH_SHA': 11, 'MISMATCH_SHA_AND_ROWS': 7,
    }
    add('revalidation_status_counts',
        summary.get('matched_windows') == 340
        and summary.get('status_counts') == expected_status_counts,
        {'matched_windows': summary.get('matched_windows'),
         'status_counts': summary.get('status_counts')})

    diagnostics = load(ds / 'REVALIDATION_MISMATCH_DIAGNOSTICS.json')
    aggregate = diagnostics.get('aggregate') or {}
    add('mismatch_row_level_diagnostics',
        diagnostics.get('mismatched_windows') == 18
        and aggregate.get('added_core_row_occurrences') == 51
        and aggregate.get('added_core_keys_absent_from_original_union') == 45
        and aggregate.get('added_core_keys_present_elsewhere_in_original_union') == 6
        and aggregate.get('removed_core_row_occurrences') == 0,
        aggregate)
    add('metadata_drift_classified',
        aggregate.get('metadata_changed_rows') == 15
        and aggregate.get('metadata_changed_field_counts') == {
            'eventSlug': 15, 'outcome': 2, 'outcomeIndex': 12,
            'slug': 1, 'title': 1},
        aggregate.get('metadata_changed_field_counts'))

    source_preflight = load(ds / 'preclose_source/H082_INPUT_PREFLIGHT_SOURCE.json')
    failed = [row['name'] for row in source_preflight.get('checks', []) if not row.get('ok')]
    book = next((row.get('detail') for row in source_preflight.get('checks', [])
                 if row.get('name') == 'book_snapshots'), {})
    add('source_preflight_blocks_evaluator',
        source_preflight.get('ready') is False
        and source_preflight.get('checks_passed') == 11
        and source_preflight.get('checks_total') == 14
        and 'book_snapshots' in failed
        and book.get('post_end_rows') == 224957
        and book.get('post_end_attempts') == 59,
        {'ready': source_preflight.get('ready'),
         'checks_passed': source_preflight.get('checks_passed'),
         'checks_total': source_preflight.get('checks_total'),
         'failed': failed,
         'post_end_rows': book.get('post_end_rows'),
         'post_end_attempts': book.get('post_end_attempts')})
    time_log = (ds / 'preclose_source/H082_INPUT_PREFLIGHT_SOURCE.time.log').read_text()
    match = re.search(r'(\d+)\s+maximum resident set size', time_log)
    peak = int(match.group(1)) if match else None
    add('book_preflight_streaming_memory',
        peak is not None and peak < 256 * 1024 * 1024,
        {'maximum_resident_set_size_bytes': peak,
         'ceiling_bytes': 256 * 1024 * 1024})

    code_freeze = load(ds / 'preclose_source/H082_CODE_FREEZE_PREFLIGHT.json')
    add('h082_evaluator_code_freeze', code_freeze.get('all_match') is True,
        {'all_match': code_freeze.get('all_match'),
         'prereg_sha256': code_freeze.get('prereg_sha256')})

    incident = load(ds / 'POST_CLOSE_RESTART_LOOP_INCIDENT.json')
    add('restart_loop_reconciled',
        incident.get('status') == 'MITIGATED'
        and incident.get('restart_loop', {}).get('event_counts') == {
            'COMPLETE': 59, 'START': 64, 'STOP': 2}
        and incident.get('impact', {}).get('post_end_book_rows') == 224957
        and incident.get('impact', {}).get('post_end_book_attempts') == 59,
        {'status': incident.get('status'),
         'event_counts': incident.get('restart_loop', {}).get('event_counts'),
         'impact': incident.get('impact')})
    add('stale_observer_state_disclosed',
        recon.get('process_state', {}).get('observer_state_file_status') == 'RUNNING'
        and recon.get('process_state', {}).get('observer_state_file_is_current_runtime_truth') is False,
        recon.get('process_state'))

    evaluation_result = run / 'evaluation/result.json'
    add('h082_evaluator_not_run',
        not evaluation_result.exists()
        and not (run / 'conversions.json').exists()
        and load(ds / 'PREREG.json').get('evaluator_runs_before_audit') == 0,
        {'evaluation_result_exists': evaluation_result.exists(),
         'conversions_exists': (run / 'conversions.json').exists(),
         'evaluator_runs_before_audit': load(ds / 'PREREG.json').get('evaluator_runs_before_audit')})

    focused = (ds / 'test_logs/FOCUSED.log').read_text()
    full = (ds / 'test_logs/FULL_SUITE.log').read_text()
    add('focused_tests_pass',
        '96 passed' in focused
        and (ds / 'test_logs/FOCUSED.rc').read_text().strip() == 'pytest_rc=0',
        focused.strip().splitlines()[-1])
    add('full_suite_pass',
        '3272 passed, 5 skipped' in full
        and (ds / 'test_logs/FULL_SUITE.rc').read_text().strip() == 'pytest_rc=0',
        full.strip().splitlines()[-1])

    add('no_orders_or_credentials',
        all(load(path).get('orders_submitted') == 0
            and load(path).get('live_account_orders_signed') == 0
            and load(path).get('credentials_read') == 0
            for path in (ds / 'POST_CLOSE_RESTART_LOOP_INCIDENT.json',
                         ds / 'OBSERVER_FINAL_RECONCILIATION.json')),
        {'orders_submitted': 0, 'live_account_orders_signed': 0,
         'credentials_read': 0})

    result = {
        'schema': 'poly_weather.h089_audit.v1',
        'status': 'PASS' if all(row['ok'] for row in checks) else 'FAIL',
        'checks_passed': sum(row['ok'] for row in checks),
        'checks_total': len(checks),
        'sample_verdict': 'DATA_INCOMPLETE',
        'production': 'NO-GO',
        'h082_evaluator_runs': 0,
        'checks': checks,
    }
    Path(args.output).write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                                 encoding='utf-8')
    print(json.dumps({key: result[key] for key in (
        'status', 'checks_passed', 'checks_total', 'sample_verdict',
        'production', 'h082_evaluator_runs')}, indent=2, sort_keys=True))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
