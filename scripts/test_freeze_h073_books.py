import json
import os
from pathlib import Path

import pytest

import freeze_h073_books as freeze


def _write_rows(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')


def _artifact(tmp_path):
    source = tmp_path / 'source'
    derived = tmp_path / 'derived'
    source.mkdir()
    derived.mkdir()
    _write_rows(source / 'BOOK_SNAPSHOTS.jsonl', [
        {'snapshot_ts': 100, 'snapshot_id': 'a', 'book': {}},
        {'snapshot_ts': 200, 'snapshot_id': 'b', 'book': {}},
        {'snapshot_ts': 201, 'snapshot_id': 'c', 'book': {}},
    ])
    _write_rows(source / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl', [
        {'snapshot_ts': 100, 'snapshot_id': 'a', 'status': 'COMPLETE'},
        {'snapshot_ts': 200, 'snapshot_id': 'b', 'status': 'PARTIAL_DATA_INCOMPLETE'},
        {'snapshot_ts': 201, 'snapshot_id': 'c', 'status': 'PARTIAL_DATA_INCOMPLETE'},
    ])
    os.link(source / 'BOOK_SNAPSHOTS.jsonl', derived / 'BOOK_SNAPSHOTS.jsonl')
    os.link(source / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl',
            derived / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl')
    (derived / 'REVALIDATION_MANIFEST.json').write_text(json.dumps({
        'revalidated_artifact': True,
    }), encoding='utf-8')
    return source, derived


def test_freeze_removes_post_end_books_without_touching_source(tmp_path):
    source, derived = _artifact(tmp_path)
    source_book = (source / 'BOOK_SNAPSHOTS.jsonl').read_bytes()
    source_attempts = (source / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').read_bytes()

    result = freeze.freeze(derived, max_end_ts=200)

    assert result['status'] == 'COMPLETE'
    assert result['books']['excluded_rows'] == 1
    assert result['attempts']['excluded_rows'] == 1
    assert (source / 'BOOK_SNAPSHOTS.jsonl').read_bytes() == source_book
    assert (source / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').read_bytes() == source_attempts
    kept_books = [json.loads(line) for line in
                  (derived / 'BOOK_SNAPSHOTS.jsonl').read_text().splitlines()]
    kept_attempts = [json.loads(line) for line in
                     (derived / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').read_text().splitlines()]
    assert [row['snapshot_ts'] for row in kept_books] == [100, 200]
    assert [row['snapshot_ts'] for row in kept_attempts] == [100, 200]
    excluded = [json.loads(line) for line in
                (derived / 'BOOK_POST_END_ATTEMPTS.jsonl').read_text().splitlines()]
    assert [row['snapshot_ts'] for row in excluded] == [201]
    manifest = json.loads((derived / 'BOOK_FREEZE.json').read_text())
    assert manifest['cutoff_ts'] == 200
    assert manifest['books']['excluded_rows'] == 1


def test_freeze_refuses_rows_without_snapshot_timestamp(tmp_path):
    _, derived = _artifact(tmp_path)
    (derived / 'BOOK_SNAPSHOTS.jsonl').write_text('{"book": {}}\n', encoding='utf-8')
    with pytest.raises(ValueError, match='snapshot_ts'):
        freeze.freeze(derived, max_end_ts=200)


def test_freeze_refuses_artifact_without_revalidation_manifest(tmp_path):
    _, derived = _artifact(tmp_path)
    (derived / 'REVALIDATION_MANIFEST.json').unlink()

    with pytest.raises(ValueError, match='REVALIDATION_MANIFEST'):
        freeze.freeze(derived, max_end_ts=200)
