import build_h088_anchor_audit as build


def _summary(windows, *, exact):
    return {
        'legacy_windows': windows,
        'result_windows': windows,
        'matched_windows': windows if exact else windows - 1,
        'status_counts': {'MATCH': windows} if exact else {
            'MATCH': windows - 1, 'MISMATCH_SHA': 1},
        'all_match': exact,
    }


def _union(*, rows, exact, material, review, merge=0):
    return {
        'status': 'EXACT_MATCH' if exact else (
            'SEMANTIC_MATCH_WITH_REVIEW_FIELDS' if material or review else
            'SEMANTIC_MATCH_NON_IDENTICAL_BYTES'),
        'new_raw_rows': rows + 1,
        'new_unique_anchor_rows': rows,
        'aggregate_rows_in_coverage': rows,
        'aggregate_unique_anchor_rows': rows,
        'anchor_key_multiset_equal': True,
        'anchor_keys_without_pair': 0,
        'exact_byte_identity': exact,
        'material_field_difference_count': material,
        'review_field_difference_count': review,
        'merge_outcome_drift_count': merge,
        'raw_rows_only_new': rows + 5,
        'raw_rows_only_aggregate': rows + 3,
        'missing_window_files': [],
    }


def test_build_marks_semantic_anchor_as_review_not_byte_clean():
    cj_revalidation = _summary(224, exact=False)
    cj_revalidation.update({
        'matched_windows': 209,
        'status_counts': {
            'MATCH': 209,
            'MISMATCH_SHA': 10,
            'MISMATCH_SHA_AND_ROWS': 5,
        },
    })
    result = build.build(
        stage_cj_revalidation=cj_revalidation,
        stage_cj_union=_union(rows=19242, exact=False, material=1, review=1, merge=1),
        stage_bl_revalidation=_summary(26, exact=False),
        stage_bl_union=_union(rows=7541, exact=False, material=0, review=1),
        source_hashes={'stage_cj_activity_all': 'a' * 64, 'stage_bl_activity_all': 'b' * 64},
        generated_utc='2026-11-16T13:20:00Z',
    )
    assert result['status'] == 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    assert result['stage_cj']['merge_outcome_drift_count'] == 1
    assert result['h082_preflight']['byte_identity_available'] is False
    assert result['h082_preflight']['original_activity_hash_still_required'] is True
    assert result['pair_comparison'] == 'H088_ANCHOR_V2'
    assert result['unpaired_anchor_rows'] == 0
    assert result['semantic_anchor_complete'] is True
    assert result['stage_cj']['normalized_anchor_key_multiset_equal'] is True
    assert result['stage_cj']['unique_anchor_key_symmetric_difference'] == 0
    assert result['byte_differences']['stage_cj']['different_windows_sha_only'] == 10
    assert result['byte_differences']['stage_cj']['different_windows_sha_and_rows'] == 5
    assert result['byte_differences']['stage_cj']['raw_not_in_aggregate_rows'] == 19247
    assert result['byte_differences']['stage_cj']['raw_not_in_revalidation_rows'] == 19245


def test_build_fails_closed_on_unpaired_anchor_rows():
    cj_union = _union(rows=19242, exact=False, material=1, review=1, merge=1)
    cj_union['anchor_keys_without_pair'] = 1
    result = build.build(
        stage_cj_revalidation=_summary(224, exact=False),
        stage_cj_union=cj_union,
        stage_bl_revalidation=_summary(26, exact=True),
        stage_bl_union=_union(rows=7541, exact=True, material=0, review=0),
        source_hashes={'stage_cj_activity_all': 'a' * 64, 'stage_bl_activity_all': 'b' * 64},
        generated_utc='2026-11-16T13:20:00Z',
    )
    assert result['status'] == 'SEMANTIC_MISMATCH'


def test_new_only_anchor_key_fails_closed():
    bl_union = _union(rows=7541, exact=True, material=0, review=0)
    bl_union['anchor_keys_only_new'] = 1
    result = build.build(
        stage_cj_revalidation=_summary(224, exact=False),
        stage_cj_union=_union(rows=19242, exact=False, material=1, review=1, merge=1),
        stage_bl_revalidation=_summary(26, exact=True),
        stage_bl_union=bl_union,
        source_hashes={'stage_cj_activity_all': 'a' * 64, 'stage_bl_activity_all': 'b' * 64},
        generated_utc='2026-11-16T13:20:00Z',
    )
    assert result['status'] == 'SEMANTIC_MISMATCH'
    assert result['semantic_anchor_complete'] is False
