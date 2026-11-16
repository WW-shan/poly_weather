import json

import audit_stage_cj_revalidation_union as audit


def _write_jsonl(path, rows):
    path.write_text(
        ''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows),
        encoding='utf-8',
    )


def test_semantic_audit_ignores_window_duplication_and_reports_merge_outcome_drift(tmp_path):
    base = {
        'timestamp': 100,
        'type': 'TRADE',
        'transactionHash': '0xabc',
        'conditionId': '0xCOND',
        'asset': '123',
        'side': 'BUY',
        'size': 5.0,
        'usdcSize': 2.5,
        'eventSlug': 'event',
        'outcome': 'Yes',
        'outcomeIndex': 999,
        'slug': '',
        'title': '',
    }
    merge = {
        **base,
        'timestamp': 200,
        'type': 'MERGE',
        'transactionHash': '0xmerge',
        'side': '',
        'size': 5.0,
        'usdcSize': 5.0,
        'outcome': '',
    }
    aggregate = [
        base,
        {**merge, 'outcome': 'Yes'},
    ]
    revalidated = [
        # A boundary row repeated by two adjacent windows is not a new anchor row.
        base,
        base,
        merge,
    ]
    aggregate_path = tmp_path / 'ACTIVITY_ALL.jsonl'
    _write_jsonl(aggregate_path, aggregate)
    new_path = tmp_path / 'new.jsonl'
    _write_jsonl(new_path, revalidated)
    revalidation_path = tmp_path / 'REVALIDATION.jsonl'
    _write_jsonl(revalidation_path, [{
        'floor': 100,
        'end': 200,
        'staged_data_path': str(new_path),
    }])

    result = audit.audit_rows(revalidated, aggregate)

    assert result['new_unique_anchor_rows'] == 2
    assert result['aggregate_unique_anchor_rows'] == 2
    assert result['anchor_key_multiset_equal'] is True
    assert result['exact_byte_identity'] is False
    assert result['status'] == 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    assert len(result['paired_field_differences']) == 1
    diff = result['paired_field_differences'][0]
    assert diff['transactionHash'] == '0xmerge'
    assert diff['differences'] == {'outcome': ['Yes', '']}
    assert diff['review_required'] is True
    assert len(result['material_field_differences']) == 1
    assert result['raw_rows_only_new'] == 2
    assert result['raw_rows_only_aggregate'] == 1


def test_material_difference_fails_semantic_gate(tmp_path):
    aggregate = [{
        'timestamp': 100, 'type': 'TRADE', 'transactionHash': '0xabc',
        'conditionId': '0xCOND', 'asset': '123', 'side': 'BUY',
        'size': 5.0, 'usdcSize': 2.5,
    }]
    revalidated = [{**aggregate[0], 'size': 6.0}]

    result = audit.audit_rows(revalidated, aggregate)

    assert result['anchor_key_multiset_equal'] is False
    assert result['status'] == 'SEMANTIC_MISMATCH'
