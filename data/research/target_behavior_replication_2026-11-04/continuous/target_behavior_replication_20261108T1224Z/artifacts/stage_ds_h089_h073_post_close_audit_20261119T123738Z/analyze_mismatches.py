#!/usr/bin/env python3
"""Deterministically classify H-073 window revalidation mismatches."""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

CORE_FIELDS = (
    'timestamp', 'transactionHash', 'conditionId', 'type', 'asset', 'side',
)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()]


def core_key(row: dict) -> tuple:
    return tuple(row.get(field) for field in CORE_FIELDS)


def canonical_row(row: dict) -> str:
    return json.dumps(row, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def classify_row_change(old: dict, new: dict) -> dict:
    fields = sorted(set(old) | set(new))
    changes = {
        field: {'old': old.get(field), 'new': new.get(field)}
        for field in fields if old.get(field) != new.get(field)
    }
    return {'core_key': list(core_key(old)), 'changed_fields': changes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True)
    parser.add_argument('--revalidation', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    artifact = Path(args.artifact).resolve()
    revalidation = Path(args.revalidation).resolve()

    global_original_keys: set[tuple] = set()
    for path in sorted((artifact / 'raw/activity').glob('*.jsonl')):
        global_original_keys.update(core_key(row) for row in read_jsonl(path))

    attempts = read_jsonl(revalidation / 'REVALIDATION_ATTEMPTS.jsonl')
    mismatches = []
    total_added = total_removed = total_changed = total_absent_elsewhere = 0
    field_counts: collections.Counter[str] = collections.Counter()
    added_type_counts: collections.Counter[str] = collections.Counter()
    for row in attempts:
        if row.get('status') == 'MATCH':
            continue
        original = artifact / str(row['original_data_path'])
        staged = Path(str(row['staged_data_path']))
        old_rows = read_jsonl(original)
        new_rows = read_jsonl(staged)
        old_by_core: dict[tuple, list[dict]] = collections.defaultdict(list)
        new_by_core: dict[tuple, list[dict]] = collections.defaultdict(list)
        for item in old_rows:
            old_by_core[core_key(item)].append(item)
        for item in new_rows:
            new_by_core[core_key(item)].append(item)
        old_counts = collections.Counter(core_key(item) for item in old_rows)
        new_counts = collections.Counter(core_key(item) for item in new_rows)
        added = new_counts - old_counts
        removed = old_counts - new_counts
        added_rows = list(added.elements())
        removed_rows = list(removed.elements())
        absent_elsewhere = [key for key in added_rows if key not in global_original_keys]
        changed = []
        for key, count in (old_counts & new_counts).items():
            old_payloads = sorted(old_by_core[key], key=canonical_row)
            new_payloads = sorted(new_by_core[key], key=canonical_row)
            for old, new in zip(old_payloads[:count], new_payloads[:count]):
                if old != new:
                    changed.append(classify_row_change(old, new))
        for item in changed:
            field_counts.update(item['changed_fields'].keys())
        for item in added_rows:
            added_type_counts[str(item[3] or '')] += 1
        total_added += len(added_rows)
        total_removed += len(removed_rows)
        total_changed += len(changed)
        total_absent_elsewhere += len(absent_elsewhere)
        timestamps = [int(key[0]) for key in added_rows]
        mismatches.append({
            'status': row['status'],
            'data_path': row['original_data_path'],
            'floor': int(row['floor']),
            'end': int(row['end']),
            'original_sha256': row['original_sha256'],
            'new_sha256': row['new_sha256'],
            'original_row_count': int(row['original_row_count']),
            'new_row_count': int(row['new_row_count']),
            'row_count_delta': int(row['new_row_count']) - int(row['original_row_count']),
            'added_core_row_occurrences': len(added_rows),
            'added_core_keys_absent_from_original_union': len(absent_elsewhere),
            'added_core_keys_present_elsewhere_in_original_union': len(added_rows) - len(absent_elsewhere),
            'added_at_window_end': sum(ts == int(row['end']) for ts in timestamps),
            'added_timestamp_min': min(timestamps) if timestamps else None,
            'added_timestamp_max': max(timestamps) if timestamps else None,
            'removed_core_row_occurrences': len(removed_rows),
            'metadata_changed_rows': len(changed),
            'metadata_changed_fields': dict(sorted(collections.Counter(
                field for item in changed for field in item['changed_fields']).items())),
            'metadata_change_examples': changed[:10],
        })

    output = {
        'schema': 'poly_weather.h073_revalidation_mismatch_diagnostics.v1',
        'artifact': str(artifact),
        'revalidation': str(revalidation),
        'selected_windows': len(attempts),
        'matched_windows': sum(row.get('status') == 'MATCH' for row in attempts),
        'mismatched_windows': len(mismatches),
        'status_counts': dict(sorted(collections.Counter(
            row.get('status') for row in attempts).items())),
        'aggregate': {
            'added_core_row_occurrences': total_added,
            'added_core_keys_absent_from_original_union': total_absent_elsewhere,
            'added_core_keys_present_elsewhere_in_original_union': total_added - total_absent_elsewhere,
            'removed_core_row_occurrences': total_removed,
            'metadata_changed_rows': total_changed,
            'metadata_changed_field_counts': dict(sorted(field_counts.items())),
            'added_type_counts': dict(sorted(added_type_counts.items())),
        },
        'mismatches': mismatches,
        'interpretation_boundary': (
            'Core-key identity here is an audit diagnostic only. It does not '
            'upgrade any mismatched window to MATCH and does not authorize a '
            'derived artifact or the one-use H-082 evaluator.'),
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': 0,
    }
    Path(args.output).write_text(json.dumps(output, indent=2, sort_keys=True) + '\n',
                                 encoding='utf-8')
    print(json.dumps({key: output[key] for key in (
        'selected_windows', 'matched_windows', 'mismatched_windows',
        'status_counts', 'aggregate')}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
