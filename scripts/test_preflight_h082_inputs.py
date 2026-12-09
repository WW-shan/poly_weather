import hashlib
import json
from pathlib import Path

import pytest

import preflight_h082_inputs as pf

REPO = Path(__file__).resolve().parent.parent
PREREG = REPO / 'data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_dl_h082_h073_forward_evaluator_amendment_2_20261116T103533Z/PREREG_AMENDMENT_2.json'
pytestmark = pytest.mark.skipif(not PREREG.exists(), reason='historical H082 artifact was purged')


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _window(artifact, label, floor, end, *, schema=6, proof='cursor_exhausted'):
    path = artifact / 'raw' / f'{label}-{floor}-{end}.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('', encoding='utf-8')
    return {
        'label': label, 'status': 'COMPLETE', 'floor': floor, 'end': end,
        'data_path': str(path.relative_to(artifact)), 'data_sha256': _sha(path),
        'receipt': {'schema_version': schema, 'next_offset_proof': proof,
                    'complete': True, 'published': True, 'cap_hit': False,
                    'errors': [], 'cross_page_duplicate_count': 0,
                    'floor': floor, 'end': end},
    }


def _artifact(tmp_path):
    artifact = tmp_path / 'artifact'
    artifact.mkdir()
    prior = tmp_path / 'prior.jsonl'
    prior.write_text('', encoding='utf-8')
    (artifact / 'PREREG.json').write_text(json.dumps({
        'inputs': {'stage_cj_activity': {'sha256': _sha(prior)}}}), encoding='utf-8')
    page = artifact / 'raw/universe/page0.json'
    page.parent.mkdir(parents=True)
    page.write_text('[]', encoding='utf-8')
    (artifact / 'UNIVERSE_SNAPSHOTS.jsonl').write_text(json.dumps({
        'status': 'COMPLETE', 'snapshot_ts': 900,
        'pages': [{'raw_path': 'raw/universe/page0.json', 'raw_sha256': _sha(page)}],
    }) + '\n', encoding='utf-8')
    (artifact / 'BOOK_SNAPSHOTS.jsonl').write_text(
        json.dumps({'snapshot_ts': 950, 'snapshot_id': 'snap-950',
                    'book': {}}) + '\n', encoding='utf-8')
    (artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').write_text(
        json.dumps({'snapshot_ts': 950, 'snapshot_id': 'snap-950',
                    'status': 'COMPLETE',
                    'requested': 1, 'returned': 1}) + '\n', encoding='utf-8')
    windows = [_window(artifact, 'BOOT', 900, 1000),
               _window(artifact, 'FORWARD', 1000, 200000)]
    (artifact / 'ACTIVITY_WINDOWS.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in windows), encoding='utf-8')
    return artifact, prior


def _anchor_audit(tmp_path, prior=None, *, status='SEMANTIC_MATCH_WITH_REVIEW_FIELDS'):
    path = tmp_path / 'H088_ANCHOR.json'
    path.write_text(json.dumps({
        'schema': 'poly_weather.h088_prior_anchor_audit.v1',
        'status': status,
        'stage_cj_activity_sha256': _sha(prior) if prior else '0' * 64,
        'stage_cj': {
            'status': status,
            'all_complete_windows_attempted': True,
            'anchor_key_multiset_equal': True,
            'anchor_keys_without_pair': 0,
            'material_field_differences': 1,
            'review_field_difference_count': 1,
            'exact_byte_identity': False,
            'windows': 224,
        },
        'stage_bl': {
            'status': 'EXACT_MATCH',
            'all_complete_windows_attempted': True,
            'anchor_key_multiset_equal': True,
            'anchor_keys_without_pair': 0,
            'material_field_differences': 0,
            'exact_byte_identity': True,
            'windows': 26,
        },
    }), encoding='utf-8')
    return path


def test_ready_artifact_passes_metadata_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is True, result
    assert result['reads_activity_rows'] is False
    assert result['checks_passed'] == result['checks_total']
    assert result['prior_anchor_boundary'] == {
        'status': 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS',
        'byte_identity_available': False,
        'review_required': True,
        'original_activity_hash_still_required': True,
    }


def test_legacy_empty_confirmed_window_blocks_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    row = json.loads((artifact / 'ACTIVITY_WINDOWS.jsonl').read_text().splitlines()[1])
    row['receipt']['schema_version'] = 5
    row['receipt']['next_offset_proof'] = 'empty_confirmed'
    (artifact / 'ACTIVITY_WINDOWS.jsonl').write_text(
        json.dumps(_window(artifact, 'BOOT', 900, 1000)) + '\n'
        + json.dumps(row) + '\n', encoding='utf-8')
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is False
    failed = {row['name'] for row in result['checks'] if not row['ok']}
    assert 'forward_terminal_proof_complete' in failed


def test_missing_universe_page_blocks_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    (artifact / 'raw/universe/page0.json').unlink()
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is False
    failed = {row['name'] for row in result['checks'] if not row['ok']}
    assert 'universe_snapshots' in failed


def test_non_identical_prior_anchor_is_explicit_but_not_byte_clean(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    check = next(row for row in result['checks']
                 if row['name'] == 'stage_cj_prior_anchor_audit')
    assert check['ok'] is True
    assert check['detail']['byte_identity'] is False
    assert check['detail']['boundary'] == 'SEMANTIC_MATCH_WITH_REVIEW_FIELDS'
    assert check['detail']['review_required'] is True


def test_material_prior_anchor_drift_blocks_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior, status='SEMANTIC_MISMATCH')
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is False
    failed = {row['name'] for row in result['checks'] if not row['ok']}
    assert 'stage_cj_prior_anchor_audit' in failed


def test_prior_anchor_audit_must_bind_frozen_activity_hash(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    doc = json.loads(anchor.read_text(encoding='utf-8'))
    doc['stage_cj_activity_sha256'] = 'f' * 64
    anchor.write_text(json.dumps(doc), encoding='utf-8')
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is False
    failed = {row['name'] for row in result['checks'] if not row['ok']}
    assert 'stage_cj_prior_anchor_audit' in failed


def test_book_snapshots_are_streamed_without_whole_file_json_loading(tmp_path, monkeypatch):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    original = pf.ev._read_jsonl

    def guarded(path):
        if Path(path).name == 'BOOK_SNAPSHOTS.jsonl':
            raise AssertionError('BOOK_SNAPSHOTS must not be loaded as one list')
        return original(path)

    monkeypatch.setattr(pf.ev, '_read_jsonl', guarded)
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is True, result


def test_post_freeze_book_rows_block_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    with (artifact / 'BOOK_SNAPSHOTS.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'snapshot_ts': 200001, 'book': {}}) + '\n')
    with (artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'snapshot_ts': 200001, 'status': 'PARTIAL_DATA_INCOMPLETE',
                                 'requested': 1, 'returned': 0}) + '\n')
    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)
    assert result['ready'] is False
    check = next(row for row in result['checks'] if row['name'] == 'book_snapshots')
    assert check['ok'] is False
    assert check['detail']['post_end_rows'] == 1
    assert check['detail']['post_end_attempts'] == 1


def test_in_range_partial_book_attempts_block_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    (artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').write_text(json.dumps({
        'snapshot_ts': 950, 'snapshot_id': 'snap-950',
        'status': 'PARTIAL_DATA_INCOMPLETE', 'requested': 1, 'returned': 1,
    }) + '\n', encoding='utf-8')

    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)

    assert result['ready'] is False
    check = next(row for row in result['checks'] if row['name'] == 'book_snapshots')
    assert check['ok'] is False
    assert check['detail']['attempt_in_range_status_counts'] == {
        'PARTIAL_DATA_INCOMPLETE': 1,
    }


def test_complete_book_attempt_without_matching_rows_blocks_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    (artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').write_text(json.dumps({
        'snapshot_ts': 950, 'snapshot_id': 'snap-950',
        'status': 'COMPLETE', 'requested': 1, 'returned': 1,
    }) + '\n', encoding='utf-8')
    (artifact / 'BOOK_SNAPSHOTS.jsonl').write_text(json.dumps({
        'snapshot_ts': 950, 'snapshot_id': 'different-snapshot', 'book': {},
    }) + '\n', encoding='utf-8')

    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)

    assert result['ready'] is False
    check = next(row for row in result['checks'] if row['name'] == 'book_snapshots')
    assert check['ok'] is False
    assert check['detail']['complete_snapshot_ids_expected'] == 1
    assert check['detail']['complete_snapshot_ids_present'] == 0


def test_malformed_book_row_blocks_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    with (artifact / 'BOOK_SNAPSHOTS.jsonl').open('a', encoding='utf-8') as handle:
        handle.write('{not-json}\n')

    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)

    assert result['ready'] is False
    check = next(row for row in result['checks'] if row['name'] == 'book_snapshots')
    assert check['ok'] is False
    assert check['detail']['snapshot_malformed_rows'] == 1


def test_complete_attempt_without_snapshot_id_blocks_preflight(tmp_path):
    artifact, prior = _artifact(tmp_path)
    anchor = _anchor_audit(tmp_path, prior)
    (artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').write_text(json.dumps({
        'snapshot_ts': 950, 'status': 'COMPLETE',
        'requested': 1, 'returned': 1,
    }) + '\n', encoding='utf-8')

    result = pf.check_artifact(artifact, prior, PREREG,
                               start_ts=1000, end_ts=200000,
                               lookback_start_ts=900,
                               prior_anchor_audit=anchor)

    assert result['ready'] is False
    check = next(row for row in result['checks'] if row['name'] == 'book_snapshots')
    assert check['ok'] is False
    assert check['detail']['complete_attempts_without_snapshot_id'] == 1
