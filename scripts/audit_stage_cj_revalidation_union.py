#!/usr/bin/env python3
"""Audit the semantic anchor behind re-fetched Stage CJ/BL activity windows."""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conversion_inventory_ledger as cil


PAIR_FIELDS = ('timestamp', 'type', 'transactionHash', 'conditionId', 'asset', 'side')
NON_MATERIAL_FIELDS = {
    'bio', 'eventSlug', 'icon', 'name', 'outcome', 'outcomeIndex',
    'price', 'profileImage', 'profileImageOptimized', 'proxyWallet',
    'pseudonym', 'slug', 'title',
}


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()]


def _canonical(row: dict) -> str:
    return json.dumps(row, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _lower(value) -> str:
    return str(value or '').lower()


def anchor_key(row: dict) -> tuple:
    """Identity/economic fields used by the H-082 prior-activity anchor."""
    return (
        row.get('timestamp'), str(row.get('type') or '').upper(),
        _lower(row.get('transactionHash')), _lower(row.get('conditionId')),
        str(row.get('asset') or ''), str(row.get('side') or '').upper(),
        row.get('size'), row.get('usdcSize'),
    )


def pairing_key(row: dict) -> tuple:
    """A looser identity used only to pair and explain field-level drift."""
    return (
        row.get('timestamp'), str(row.get('type') or '').upper(),
        _lower(row.get('transactionHash')), _lower(row.get('conditionId')),
        str(row.get('asset') or ''), str(row.get('side') or '').upper(),
    )


def _unique_by_anchor(rows: list[dict]) -> list[dict]:
    selected: dict[tuple, dict] = {}
    for row in rows:
        selected.setdefault(anchor_key(row), row)
    return list(selected.values())


def _field_difference(aggregate: dict, revalidated: dict) -> dict:
    fields = {}
    for name in sorted(set(aggregate) | set(revalidated)):
        if aggregate.get(name) != revalidated.get(name):
            fields[name] = [aggregate.get(name), revalidated.get(name)]
    material = [name for name in fields if name not in NON_MATERIAL_FIELDS]
    return {'differences': fields, 'material_fields': material,
            'material': bool(material),
            'review_required': 'outcome' in fields}


def _pair_explained_differences(new_rows: list[dict], aggregate_rows: list[dict]) -> tuple[list[dict], int, int]:
    """Pair exact-anchor leftovers by stable trade identity and explain field drift."""
    new_map = {anchor_key(row): row for row in _unique_by_anchor(new_rows)}
    agg_map = {anchor_key(row): row for row in _unique_by_anchor(aggregate_rows)}
    common = new_map.keys() & agg_map.keys()
    paired = []
    for key in common:
        diff = _field_difference(agg_map[key], new_map[key])
        if diff['differences']:
            diff.update({name: new_map[key].get(name) for name in PAIR_FIELDS})
            diff.update({'size': new_map[key].get('size'),
                         'usdcSize': new_map[key].get('usdcSize')})
            paired.append(diff)
    only_new = [new_map[key] for key in new_map.keys() - agg_map.keys()]
    only_agg = [agg_map[key] for key in agg_map.keys() - new_map.keys()]

    candidates: dict[tuple, list[dict]] = collections.defaultdict(list)
    for row in only_agg:
        candidates[pairing_key(row)].append(row)
    for rows in candidates.values():
        rows.sort(key=lambda row: (str(row.get('size')), str(row.get('usdcSize')),
                                   _canonical(row)))

    unpaired_new = []
    used = set()
    for new_row in sorted(only_new, key=_canonical):
        bucket = candidates.get(pairing_key(new_row)) or []
        match_index = next((index for index, row in enumerate(bucket)
                            if id(row) not in used), None)
        if match_index is None:
            unpaired_new.append(new_row)
            continue
        agg_row = bucket[match_index]
        used.add(id(agg_row))
        diff = _field_difference(agg_row, new_row)
        diff.update({name: new_row.get(name) for name in PAIR_FIELDS})
        diff.update({'size': new_row.get('size'), 'usdcSize': new_row.get('usdcSize')})
        paired.append(diff)
    unpaired_agg = [row for bucket in candidates.values() for row in bucket
                    if id(row) not in used]
    return paired, len(unpaired_new), len(unpaired_agg)


def audit_rows(new_rows: list[dict], aggregate_rows: list[dict]) -> dict:
    new_unique = _unique_by_anchor(new_rows)
    aggregate_unique = _unique_by_anchor(aggregate_rows)
    new_keys = {anchor_key(row) for row in new_unique}
    aggregate_keys = {anchor_key(row) for row in aggregate_unique}
    anchor_equal = new_keys == aggregate_keys
    paired, unpaired_new, unpaired_aggregate = _pair_explained_differences(
        new_rows, aggregate_rows)
    material = [row for row in paired if row['review_required']]
    review_required = [row for row in paired if row['differences']]
    exact_new = collections.Counter(_canonical(row) for row in new_rows)
    exact_aggregate = collections.Counter(_canonical(row) for row in aggregate_rows)
    exact_identity = exact_new == exact_aggregate
    raw_rows_only_new = sum((exact_new - exact_aggregate).values())
    raw_rows_only_aggregate = sum((exact_aggregate - exact_new).values())

    if not anchor_equal or unpaired_new or unpaired_aggregate:
        status = 'SEMANTIC_MISMATCH'
    elif review_required:
        status = 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    elif exact_identity:
        status = 'EXACT_MATCH'
    else:
        status = 'SEMANTIC_MATCH_NON_IDENTICAL_BYTES'

    return {
        'status': status,
        'new_raw_rows': len(new_rows),
        'new_unique_anchor_rows': len(new_unique),
        'new_duplicate_extra_rows': len(new_rows) - len(new_unique),
        'aggregate_raw_rows': len(aggregate_rows),
        'aggregate_unique_anchor_rows': len(aggregate_unique),
        'anchor_keys_only_new': len(new_keys - aggregate_keys),
        'anchor_keys_only_aggregate': len(aggregate_keys - new_keys),
        'anchor_key_multiset_equal': anchor_equal,
        'anchor_keys_without_pair': unpaired_new + unpaired_aggregate,
        'anchor_keys_without_pair_new': unpaired_new,
        'anchor_keys_without_pair_aggregate': unpaired_aggregate,
        'exact_byte_identity': exact_identity,
        'exact_unique_rows_only_new': sum(bool(value) for value in (exact_new - exact_aggregate).values()),
        'exact_unique_rows_only_aggregate': sum(bool(value) for value in (exact_aggregate - exact_new).values()),
        'raw_rows_only_new': raw_rows_only_new,
        'raw_rows_only_aggregate': raw_rows_only_aggregate,
        'paired_field_difference_count': len(paired),
        'paired_field_differences': paired,
        'review_field_difference_count': len(review_required),
        'material_field_difference_count': len(material),
        'material_field_differences': material,
        'semantic_anchor_complete': anchor_equal and not unpaired_new and not unpaired_aggregate,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revalidation', required=True,
                        help='REVALIDATION.jsonl from revalidate_stage_cj_windows.py')
    parser.add_argument('--activity-all', required=True)
    parser.add_argument('--window-events', required=True)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    artifact = Path(args.artifact)
    results = load_rows(Path(args.revalidation))
    events = load_rows(Path(args.window_events))
    selected = [row for row in events if str(row.get('outcome') or '') == 'COMPLETE']
    start = min(int(row['floor']) for row in selected)
    end = max(int(row['end']) for row in selected)

    new_rows = []
    missing_files = []
    for result in results:
        path = Path(str(result.get('staged_data_path') or ''))
        if not path.is_file():
            missing_files.append(str(path))
            continue
        new_rows.extend(load_rows(path))
    aggregate = [row for row in load_rows(Path(args.activity_all))
                 if start <= int(row.get('timestamp') or 0) <= end]

    audit = audit_rows(new_rows, aggregate)
    new_counter = collections.Counter(cil._row_key(row) for row in new_rows)
    agg_counter = collections.Counter(cil._row_key(row) for row in aggregate)
    summary = {
        'schema': 'poly_weather.stage_cj_revalidation_union_audit.v2',
        'coverage_start_ts': start, 'coverage_end_ts': end,
        'windows': len(results), 'missing_window_files': missing_files,
        'new_union_rows': len(new_rows),
        'new_union_unique_rows': audit['new_unique_anchor_rows'],
        'aggregate_rows_in_coverage': len(aggregate),
        'aggregate_unique_rows': audit['aggregate_unique_anchor_rows'],
        'only_new_rows_not_in_aggregate': audit['anchor_keys_only_new'],
        'only_aggregate_rows_not_in_union': audit['anchor_keys_only_aggregate'],
        **audit,
        'pnl_used': False, 'settlement_outcome_used': False,
        'orders_submitted': 0, 'live_account_orders_signed': 0,
    }
    Path(args.output).write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n',
                                 encoding='utf-8')
    print(json.dumps({k: summary[k] for k in (
        'coverage_start_ts', 'coverage_end_ts', 'windows', 'new_union_rows',
        'new_union_unique_rows', 'aggregate_rows_in_coverage',
        'aggregate_unique_rows', 'only_new_rows_not_in_aggregate',
        'only_aggregate_rows_not_in_union', 'status', 'exact_byte_identity',
        'paired_field_difference_count', 'material_field_difference_count',
        'missing_window_files')}, indent=2, sort_keys=True))
    return 0 if summary['semantic_anchor_complete'] and not missing_files else 2


if __name__ == '__main__':
    raise SystemExit(main())
