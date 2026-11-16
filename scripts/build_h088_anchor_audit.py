#!/usr/bin/env python3
"""Build the H-088 prior-anchor audit summary from completed revalidation files."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def _stage_complete(summary: dict) -> bool:
    return bool(
        int(summary.get('legacy_windows') or 0) > 0
        and int(summary.get('result_windows') or 0) == int(summary.get('legacy_windows') or 0)
        and int(summary.get('matched_windows') or 0)
        + sum(int(v) for k, v in (summary.get('status_counts') or {}).items()
              if k != 'MATCH') == int(summary.get('legacy_windows') or 0)
    )


def _stage_status(revalidation: dict, union: dict) -> str:
    if (not union.get('anchor_key_multiset_equal')
            or int(union.get('anchor_keys_only_new') or 0)
            or int(union.get('anchor_keys_only_aggregate') or 0)):
        return 'SEMANTIC_MISMATCH'
    if int(union.get('anchor_keys_without_pair') or 0):
        return 'SEMANTIC_MISMATCH'
    if int(union.get('material_field_difference_count') or 0):
        return 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    if union.get('exact_byte_identity'):
        return 'EXACT_MATCH'
    return 'SEMANTIC_MATCH_NON_IDENTICAL_BYTES'


def _field_counts(stages: dict) -> dict:
    counts = {'merge_outcome_drift': 0, 'outcome_index_drift': 0,
              'metadata_enrichment': 0}
    for stage in stages.values():
        for row in stage.get('paired_field_differences') or []:
            fields = row.get('differences') or {}
            if row.get('type') == 'MERGE' and 'outcome' in fields:
                counts['merge_outcome_drift'] += 1
            if 'outcomeIndex' in fields:
                counts['outcome_index_drift'] += 1
            if any(name in fields for name in ('slug', 'title', 'eventSlug')):
                counts['metadata_enrichment'] += 1
    return counts


def _required_count(stage: dict, name: str) -> int:
    if name not in stage:
        raise ValueError(f'missing required union-audit field: {name}')
    try:
        value = int(stage[name])
    except (TypeError, ValueError) as exc:
        raise ValueError(f'invalid union-audit field: {name}') from exc
    if value < 0:
        raise ValueError(f'negative union-audit field: {name}')
    return value


def _byte_differences(stages: dict) -> dict:
    result = {}
    for name in ('stage_cj', 'stage_bl'):
        stage = stages[name]
        counts = stage.get('status_counts') or {}
        result[name] = {
            'different_windows_sha_only': int(counts.get('MISMATCH_SHA') or 0),
            'different_windows_sha_and_rows': (
                int(counts.get('MISMATCH_SHA_AND_ROWS') or 0)
                + int(counts.get('MISMATCH_ROWS') or 0)),
            'raw_not_in_aggregate_rows': _required_count(stage, 'raw_rows_only_new'),
            'raw_not_in_revalidation_rows': _required_count(
                stage, 'raw_rows_only_aggregate'),
        }
    return result


def build(*, stage_cj_revalidation: dict, stage_cj_union: dict,
          stage_bl_revalidation: dict, stage_bl_union: dict,
          source_hashes: dict, generated_utc: str) -> dict:
    stages = {}
    for name, revalidation, union in (
            ('stage_cj', stage_cj_revalidation, stage_cj_union),
            ('stage_bl', stage_bl_revalidation, stage_bl_union)):
        stages[name] = {
            **union,
            'status': _stage_status(revalidation, union),
            'windows': int(revalidation.get('legacy_windows') or 0),
            'result_windows': int(revalidation.get('result_windows') or 0),
            'matched_windows': int(revalidation.get('matched_windows') or 0),
            'status_counts': revalidation.get('status_counts') or {},
            'all_complete_windows_attempted': (
                _stage_complete(revalidation)
                and not union.get('missing_window_files')),
            'normalized_anchor_key_multiset_equal': bool(
                union.get('anchor_key_multiset_equal')),
            'unique_anchor_key_symmetric_difference': int(
                union.get('anchor_keys_without_pair') or 0),
        }
    fail = not all(stage['all_complete_windows_attempted']
                   and stage['status'] != 'SEMANTIC_MISMATCH'
                   and stage['anchor_key_multiset_equal']
                   and stage['anchor_keys_without_pair'] == 0
                   for stage in stages.values())
    if fail:
        status = 'SEMANTIC_MISMATCH'
    elif any(stage['status'] == 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
             for stage in stages.values()):
        status = 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    elif all(stage['status'] == 'EXACT_MATCH' for stage in stages.values()):
        status = 'EXACT_MATCH'
    else:
        status = 'SEMANTIC_MATCH_NON_IDENTICAL_BYTES'
    field_counts = _field_counts(stages)
    summary = {
        'schema': 'poly_weather.h088_prior_anchor_audit.v1',
        'generated_utc': generated_utc,
        'status': status,
        'stage_cj_activity_sha256': source_hashes['stage_cj_activity_all'],
        'stage_bl_activity_sha256': source_hashes['stage_bl_activity_all'],
        'stage_cj': stages['stage_cj'],
        'stage_bl': stages['stage_bl'],
        'h082_preflight': {
            'annotation': status,
            'byte_identity_available': False,
            'original_activity_hash_still_required': True,
            'allow_semantic_match_as_preflight_pass': (
                status in {'EXACT_MATCH', 'SEMANTIC_MATCH_NON_IDENTICAL_BYTES',
                           'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'}),
            'review_required': status == 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS',
        },
        'pnl_used': False,
        'settlement_outcome_used': False,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': 0,
    }
    summary.update({
        'pair_comparison': 'H088_ANCHOR_V2',
        'unpaired_anchor_rows': (
            int(stages['stage_cj'].get('anchor_keys_without_pair') or 0)
            + int(stages['stage_bl'].get('anchor_keys_without_pair') or 0)),
        'byte_differences': _byte_differences(stages),
        'field_differences': field_counts,
        'conclusion': {
            'no_lost_rows_or_order_ids': not fail,
            'merge_outcome_field_drift': bool(field_counts['merge_outcome_drift']),
            'byte_identical': False,
        },
    })
    summary['semantic_anchor_complete'] = not fail
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--h088-dir', required=True)
    parser.add_argument('--stage-cj-activity-all', required=True)
    parser.add_argument('--stage-bl-activity-all', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    base = Path(args.h088_dir)

    def summary(path: Path) -> dict:
        return _load(path)

    result = build(
        stage_cj_revalidation=summary(base / 'stage_cj/REVALIDATION_SUMMARY.json'),
        stage_cj_union=_load(base / 'stage_cj/UNION_AUDIT.json'),
        stage_bl_revalidation=summary(base / 'stage_bl/REVALIDATION_SUMMARY.json'),
        stage_bl_union=_load(base / 'stage_bl/UNION_AUDIT.json'),
        source_hashes={
            'stage_cj_activity_all': _sha(Path(args.stage_cj_activity_all)),
            'stage_bl_activity_all': _sha(Path(args.stage_bl_activity_all)),
        },
        generated_utc=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    )
    out = Path(args.output)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                   encoding='utf-8')
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['status'] != 'SEMANTIC_MISMATCH' else 2


if __name__ == '__main__':
    raise SystemExit(main())
