#!/usr/bin/env python3
"""Metadata-only preflight for the one-use H-082/T-137 evaluator run.

This checks that the revalidated H-073 artifact is structurally ready before the
evaluator consumes its single forward-sample run.  It does not evaluate
behavior, PnL, settlement or any outcome; it verifies receipts, coverage,
hashes, code freeze and required files only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_h073_forward_evaluator as ev
import preflight_h082_freeze as freeze

SCHEMA = 'poly_weather.h082.input_preflight.v1'
ANCHOR_STATUSES = {
    'SEMANTIC_MATCH_WITH_REVIEW_FIELDS', 'SEMANTIC_MATCH_NON_IDENTICAL_BYTES',
    'EXACT_MATCH',
}


def _sha(path: Path) -> str:
    return ev._sha256(path)


def _check_window_files(artifact: Path, records: list[dict]) -> dict:
    failures = []
    checked = 0
    for row in records:
        if str(row.get('status') or '') != 'COMPLETE':
            continue
        try:
            path = ev._safe_artifact_path(artifact, row.get('data_path'))
        except (TypeError, ValueError, OSError, RuntimeError) as exc:
            failures.append({'record': row.get('data_path'), 'reason': str(exc)})
            continue
        if not path.is_file():
            failures.append({'record': row.get('data_path'), 'reason': 'MISSING'})
            continue
        expected = str(row.get('data_sha256') or '').lower()
        actual = _sha(path)
        checked += 1
        if actual != expected:
            failures.append({
                'record': row.get('data_path'), 'reason': 'SHA256_MISMATCH',
                'expected': expected, 'actual': actual})
    return {'checked': checked, 'failures': failures}


def _book_file_stats(path: Path, max_end_ts: int, *,
                     expected_snapshot_ids: set[str] | None = None) -> dict:
    """Stream a book file without materializing its potentially huge row list."""
    expected_snapshot_ids = set(expected_snapshot_ids or ())
    stats = {
        'rows': 0, 'in_range_rows': 0, 'post_end_rows': 0,
        'malformed_rows': 0, 'first_snapshot_ts': None,
        'last_snapshot_ts': None,
        'in_range_status_counts': {},
        'post_end_status_counts': {},
        'complete_without_snapshot_id': 0,
        'complete_returned_rows': 0,
        'complete_snapshot_ids': set(),
        'matching_snapshot_ids_present': 0,
        'matching_snapshot_rows': 0,
    }
    if not path.is_file():
        stats['status'] = 'MISSING'
        stats['complete_snapshot_ids'] = set()
        return stats
    stats['status'] = 'PRESENT'
    matching_snapshot_ids: set[str] = set()
    with path.open(encoding='utf-8') as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            stats['rows'] += 1
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError('row is not an object')
                snapshot_ts = int(row['snapshot_ts'])
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                stats['malformed_rows'] += 1
                continue
            if snapshot_ts > int(max_end_ts):
                stats['post_end_rows'] += 1
                range_key = 'post_end_status_counts'
            else:
                stats['in_range_rows'] += 1
                range_key = 'in_range_status_counts'
            first = stats['first_snapshot_ts']
            stats['first_snapshot_ts'] = (
                snapshot_ts if first is None else min(first, snapshot_ts))
            last = stats['last_snapshot_ts']
            stats['last_snapshot_ts'] = (
                snapshot_ts if last is None else max(last, snapshot_ts))
            status = str(row.get('status') or '') if 'status' in row else None
            if status:
                status_counts = stats[range_key]
                status_counts[status] = status_counts.get(status, 0) + 1
            if range_key == 'in_range_status_counts' and status == 'COMPLETE':
                snapshot_id = row.get('snapshot_id')
                try:
                    returned = int(row.get('returned') or 0)
                except (TypeError, ValueError):
                    returned = 0
                if snapshot_id is None:
                    stats['complete_without_snapshot_id'] += 1
                elif returned > 0:
                    stats['complete_returned_rows'] += returned
                    stats['complete_snapshot_ids'].add(str(snapshot_id))
            snapshot_id = row.get('snapshot_id')
            if snapshot_id is not None and str(snapshot_id) in expected_snapshot_ids:
                matching_snapshot_ids.add(str(snapshot_id))
                stats['matching_snapshot_rows'] += 1
    stats['matching_snapshot_ids_present'] = len(matching_snapshot_ids)
    return stats


def _check_prior_anchor(path: Path, prior_activity: Path,
                        prereg_expected: str | None) -> dict:
    """Verify the H-088 semantic anchor without parsing prior-activity rows."""
    if not path.is_file():
        return {'ok': False, 'detail': 'MISSING', 'status': None}
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except Exception as exc:
        return {'ok': False, 'detail': f'{type(exc).__name__}: {exc}', 'status': None}

    stage_cj = doc.get('stage_cj') or {}
    stage_bl = doc.get('stage_bl') or {}
    cj_status = str(stage_cj.get('status') or '')
    bl_status = str(stage_bl.get('status') or '')
    detail = {
        'schema': doc.get('schema'),
        'status': doc.get('status'),
        'boundary': cj_status,
        'stage_bl_status': bl_status,
        'byte_identity': bool(stage_cj.get('exact_byte_identity')),
        'review_required': bool(stage_cj.get('material_field_difference_count')
                                or stage_cj.get('review_field_difference_count')),
        'stage_cj_unique_anchor_rows': (
            stage_cj.get('new_unique_anchor_rows')
            or stage_cj.get('new_union_unique_rows')),
        'stage_bl_unique_anchor_rows': (
            stage_bl.get('new_unique_anchor_rows')
            or stage_bl.get('new_union_unique_rows')),
    }
    ok = bool(
        doc.get('schema') == 'poly_weather.h088_prior_anchor_audit.v1'
        and doc.get('stage_cj', {}).get('all_complete_windows_attempted')
        and doc.get('stage_bl', {}).get('all_complete_windows_attempted')
        and cj_status in ANCHOR_STATUSES
        and bl_status in ANCHOR_STATUSES
        and stage_cj.get('anchor_key_multiset_equal')
        and stage_bl.get('anchor_key_multiset_equal')
        and int(stage_cj.get('anchor_keys_without_pair') or 0) == 0
        and int(stage_bl.get('anchor_keys_without_pair') or 0) == 0
        and int(stage_cj.get('material_field_difference_count') or 0) <= 1
        and int(stage_bl.get('material_field_difference_count') or 0) <= 1
        and isinstance(prereg_expected, str) and prereg_expected
        and str(doc.get('stage_cj_activity_sha256') or '').lower()
        == prereg_expected.lower()
        and prior_activity.is_file()
        and _sha(prior_activity) == prereg_expected.lower()
    )
    return {'ok': ok, 'detail': detail, 'status': cj_status}


def _check_prior_anchor_identity(path: Path, audit_dir: Path | None) -> dict:
    """Require the anchor audit to be bound to the frozen ACTIVITY_ALL bytes."""
    if audit_dir is None:
        return {'ok': False, 'detail': 'AUDIT_DIRECTORY_MISSING'}
    sources = audit_dir / 'SOURCE_AUDIT.json'
    if not sources.is_file():
        return {'ok': False, 'detail': 'SOURCE_AUDIT_MISSING'}
    try:
        doc = json.loads(sources.read_text(encoding='utf-8'))
        audit_path = audit_dir / 'H088_ANCHOR_AUDIT.json'
        audit_doc = json.loads(audit_path.read_text(encoding='utf-8'))
    except Exception as exc:
        return {'ok': False, 'detail': f'{type(exc).__name__}: {exc}'}
    inputs = doc.get('inputs') or {}
    stage_cj = inputs.get('stage_cj') or {}
    expected = str(stage_cj.get('sha256') or '').lower()
    actual = _sha(path) if path.is_file() else None
    declared = str(audit_doc.get('stage_cj_activity_sha256') or '').lower()
    ok = bool(expected and actual and declared and expected == actual == declared)
    return {'ok': ok, 'detail': {
        'expected_sha256': expected, 'actual_sha256': actual,
        'audit_declared_sha256': declared,
    }}


def check_artifact(artifact: Path, prior_activity: Path, prereg: Path, *,
                   start_ts: int, end_ts: int, lookback_start_ts: int,
                   conversions: Path | None = None,
                   prior_anchor_audit: Path | None = None,
                   prior_anchor_audit_dir: Path | None = None) -> dict:
    artifact = Path(artifact)
    prior_activity = Path(prior_activity)
    checks = []
    prior_anchor_boundary = None

    def add(name, ok, detail=None):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})

    windows_path = artifact / 'ACTIVITY_WINDOWS.jsonl'
    records = []
    if windows_path.is_file():
        try:
            records = ev._read_jsonl(windows_path)
            add('activity_windows_readable', True, len(records))
        except Exception as exc:
            add('activity_windows_readable', False, f'{type(exc).__name__}: {exc}')
    else:
        add('activity_windows_readable', False, 'MISSING')

    forward = [row for row in records
               if str(row.get('label') or '') in {'FORWARD', 'FINAL'}]
    boot = [row for row in records if str(row.get('label') or '') == 'BOOT']
    forward_cov = ev.validate_forward_coverage(
        forward, start_ts=start_ts, required_end_ts=end_ts)
    boot_cov = ev.validate_forward_coverage(
        records, start_ts=lookback_start_ts, required_end_ts=start_ts)
    add('forward_coverage_complete', forward_cov['status'] == 'COMPLETE', forward_cov)
    add('forward_terminal_proof_complete',
        forward_cov['terminal_proof_status'] == 'COMPLETE',
        forward_cov['terminal_proof_status'])
    add('lookback_coverage_complete', boot_cov['status'] == 'COMPLETE', boot_cov)
    add('lookback_terminal_proof_complete',
        boot_cov['terminal_proof_status'] == 'COMPLETE',
        boot_cov['terminal_proof_status'])

    forward_files = _check_window_files(artifact, forward)
    boot_files = _check_window_files(artifact, boot)
    add('forward_window_files', not forward_files['failures'], forward_files)
    add('lookback_window_files', not boot_files['failures'], boot_files)

    prereg_doc = None
    if (artifact / 'PREREG.json').is_file():
        try:
            prereg_doc = json.loads((artifact / 'PREREG.json').read_text(encoding='utf-8'))
            add('artifact_prereg_readable', True)
        except Exception as exc:
            add('artifact_prereg_readable', False, f'{type(exc).__name__}: {exc}')
    else:
        add('artifact_prereg_readable', False, 'MISSING')
    expected_prior = None
    if isinstance(prereg_doc, dict):
        expected_prior = ((prereg_doc.get('inputs') or {})
                          .get('stage_cj_activity') or {}).get('sha256')
    prior_hash_match = bool(
        isinstance(expected_prior, str) and prior_activity.is_file()
        and _sha(prior_activity) == expected_prior.lower())
    add('stage_cj_prior_hash_match', prior_hash_match, {
        'expected': expected_prior,
        'actual': _sha(prior_activity) if prior_activity.is_file() else None,
    })
    if prior_anchor_audit is not None:
        anchor = _check_prior_anchor(Path(prior_anchor_audit), prior_activity,
                                     expected_prior)
        add('stage_cj_prior_anchor_audit', anchor['ok'], anchor['detail'])
        prior_anchor_boundary = {
            'status': anchor['status'],
            'byte_identity_available': bool(
                (anchor.get('detail') or {}).get('byte_identity')),
            'review_required': bool(
                (anchor.get('detail') or {}).get('review_required')),
            'original_activity_hash_still_required': True,
        }
        if prior_anchor_audit_dir is not None:
            identity = _check_prior_anchor_identity(
                prior_activity, Path(prior_anchor_audit_dir))
            add('stage_cj_prior_anchor_source_binding', identity['ok'], identity['detail'])

    universe_path = artifact / 'UNIVERSE_SNAPSHOTS.jsonl'
    universe_ok = False
    universe_detail = None
    if universe_path.is_file():
        try:
            universe_rows = ev._read_jsonl(universe_path)
            page_failures = []
            pages = 0
            for record in universe_rows:
                if str(record.get('status') or '') != 'COMPLETE':
                    continue
                for page in record.get('pages') or []:
                    pages += 1
                    try:
                        path = ev._safe_artifact_path(artifact, page.get('raw_path'))
                    except (TypeError, ValueError, OSError, RuntimeError) as exc:
                        page_failures.append({'page': page.get('raw_path'), 'reason': str(exc)})
                        continue
                    if not path.is_file():
                        page_failures.append({'page': page.get('raw_path'), 'reason': 'MISSING'})
                    elif page.get('raw_sha256') and _sha(path) != str(page['raw_sha256']).lower():
                        page_failures.append({'page': page.get('raw_path'), 'reason': 'SHA256_MISMATCH'})
            universe_ok = pages > 0 and not page_failures
            universe_detail = {'complete_snapshots': len(universe_rows),
                               'pages': pages, 'failures': page_failures}
        except Exception as exc:
            universe_detail = f'{type(exc).__name__}: {exc}'
    else:
        universe_detail = 'MISSING'
    add('universe_snapshots', universe_ok, universe_detail)

    attempt_stats = _book_file_stats(
        artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl', end_ts)
    complete_snapshot_ids = set(attempt_stats.pop('complete_snapshot_ids'))
    book_stats = _book_file_stats(
        artifact / 'BOOK_SNAPSHOTS.jsonl', end_ts,
        expected_snapshot_ids=complete_snapshot_ids)
    book_ok = bool(
        book_stats['status'] == 'PRESENT'
        and attempt_stats['status'] == 'PRESENT'
        and book_stats['in_range_rows'] > 0
        and attempt_stats['in_range_rows'] > 0
        and book_stats['post_end_rows'] == 0
        and attempt_stats['post_end_rows'] == 0
        and book_stats['malformed_rows'] == 0
        and attempt_stats['malformed_rows'] == 0
        and attempt_stats['in_range_status_counts'].get('COMPLETE', 0) > 0
        and attempt_stats['complete_without_snapshot_id'] == 0
        and complete_snapshot_ids
        and book_stats['matching_snapshot_ids_present'] == len(complete_snapshot_ids))
    add('book_snapshots', book_ok, {
        'snapshot_rows': book_stats['rows'],
        'snapshot_in_range_rows': book_stats['in_range_rows'],
        'post_end_rows': book_stats['post_end_rows'],
        'snapshot_malformed_rows': book_stats['malformed_rows'],
        'attempts': attempt_stats['rows'],
        'attempts_in_range': attempt_stats['in_range_rows'],
        'post_end_attempts': attempt_stats['post_end_rows'],
        'attempt_malformed_rows': attempt_stats['malformed_rows'],
        'attempt_in_range_status_counts': attempt_stats['in_range_status_counts'],
        'attempt_post_end_status_counts': attempt_stats['post_end_status_counts'],
        'complete_attempts_without_snapshot_id': attempt_stats['complete_without_snapshot_id'],
        'complete_attempt_returned_rows': attempt_stats['complete_returned_rows'],
        'complete_snapshot_ids_expected': len(complete_snapshot_ids),
        'complete_snapshot_ids_present': book_stats['matching_snapshot_ids_present'],
        'complete_snapshot_rows': book_stats['matching_snapshot_rows'],
        'first_snapshot_ts': book_stats['first_snapshot_ts'],
        'last_snapshot_ts': book_stats['last_snapshot_ts'],
        'max_end_ts': int(end_ts),
    })

    if conversions is not None:
        add('conversions_file', Path(conversions).is_file(), str(conversions))
    code = freeze.check(Path(prereg), Path(__file__).resolve().parent.parent)
    add('evaluator_code_freeze', code['all_match'], {
        'prereg_sha256': code['prereg_sha256'],
        'prereg_sidecar_match': code['prereg_sidecar_match'],
        'files': {row['name']: row['match'] for row in code['files']},
    })

    return {
        'schema': SCHEMA,
        'artifact': str(artifact.resolve()),
        'prior_activity': str(prior_activity.resolve()),
        'evaluator_prereg': str(Path(prereg).resolve()),
        'checks': checks,
        'checks_passed': sum(row['ok'] for row in checks),
        'checks_total': len(checks),
        'ready': all(row['ok'] for row in checks),
        'prior_anchor_boundary': prior_anchor_boundary,
        'reads_activity_rows': False,
        'pnl_used': False,
        'settlement_outcome_used': False,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': 0,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--prior-activity', required=True)
    parser.add_argument('--prereg', required=True)
    parser.add_argument('--start-ts', type=int, required=True)
    parser.add_argument('--end-ts', type=int, required=True)
    parser.add_argument('--lookback-start-ts', type=int, required=True)
    parser.add_argument('--conversions', default=None)
    parser.add_argument('--prior-anchor-audit', default=None,
                        help='H088_ANCHOR_AUDIT.json from Stage H-088')
    parser.add_argument('--prior-anchor-audit-dir', default=None,
                        help='H-088 artifact directory containing SOURCE_AUDIT.json')
    parser.add_argument('--output', default=None)
    args = parser.parse_args(argv)
    result = check_artifact(
        Path(args.artifact), Path(args.prior_activity), Path(args.prereg),
        start_ts=args.start_ts, end_ts=args.end_ts,
        lookback_start_ts=args.lookback_start_ts,
        conversions=Path(args.conversions) if args.conversions else None,
        prior_anchor_audit=Path(args.prior_anchor_audit) if args.prior_anchor_audit else None,
        prior_anchor_audit_dir=Path(args.prior_anchor_audit_dir) if args.prior_anchor_audit_dir else None)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                       encoding='utf-8')
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['ready'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
