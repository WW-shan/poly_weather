import hashlib
from pathlib import Path

import research_archive_manifest as ram


def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def test_manifest_is_sorted_unique_and_reuses_unchanged_hashes(tmp_path):
    root = tmp_path / 'research'
    _write(root / 'b.txt', 'beta')
    _write(root / 'a.txt', 'alpha')

    stat = (root / 'a.txt').stat()
    old = tmp_path / 'old.tsv'
    old.write_text(
        'path\tbytes\tmtime_ns\tmtime_utc\tsha256\n'
        f'a.txt\t{stat.st_size}\t{stat.st_mtime_ns}\t{ram.utc_mtime(stat.st_mtime_ns)}\t'
        + hashlib.sha256(b'alpha').hexdigest() + '\n',
        encoding='utf-8',
    )

    rows = ram.build_manifest(root, previous=old, include_large=True)

    assert [row['path'] for row in rows] == ['a.txt', 'b.txt']
    assert rows[0]['reused'] is True
    assert rows[1]['reused'] is False
    assert len({row['path'] for row in rows}) == 2


def test_changed_file_is_rehashed_and_large_files_are_explicitly_excluded(tmp_path):
    root = tmp_path / 'research'
    _write(root / 'small.txt', 'new')
    _write(root / 'large.bin', 'x' * 32)
    old = tmp_path / 'old.tsv'
    old.write_text(
        'path\tbytes\tmtime_ns\tmtime_utc\tsha256\n'
        f'small.txt\t3\t1\t1970-01-01T00:00:00Z\t{hashlib.sha256(b"old").hexdigest()}\n',
        encoding='utf-8',
    )

    rows = ram.build_manifest(
        root, previous=old, include_large=False, max_bytes=16)
    assert [row['path'] for row in rows] == ['small.txt']
    assert rows[0]['reused'] is False
    assert rows[0]['sha256'] == hashlib.sha256(b'new').hexdigest()
    assert ram.excluded_large(root, max_bytes=16) == ['large.bin']


def test_previous_manifest_rejects_duplicate_or_escaping_paths(tmp_path):
    root = tmp_path / 'research'
    _write(root / 'a.txt', 'a')
    duplicate = tmp_path / 'duplicate.tsv'
    duplicate.write_text(
        'path\tbytes\tmtime_ns\tmtime_utc\tsha256\n'
        'a.txt\t1\t1\t1970-01-01T00:00:00Z\t00\n'
        'a.txt\t1\t1\t1970-01-01T00:00:00Z\t00\n', encoding='utf-8')
    try:
        ram.load_previous(duplicate)
    except ValueError as exc:
        assert 'duplicate' in str(exc)
    else:
        raise AssertionError('duplicate paths must fail')

    escaping = tmp_path / 'escaping.tsv'
    escaping.write_text(
        'path\tbytes\tmtime_ns\tmtime_utc\tsha256\n'
        '../escape\t1\t1\t1970-01-01T00:00:00Z\t00\n', encoding='utf-8')
    try:
        ram.load_previous(escaping)
    except ValueError as exc:
        assert 'unsafe' in str(exc)
    else:
        raise AssertionError('escaping paths must fail')


def test_extra_file_is_added_once_with_repo_relative_path(tmp_path, monkeypatch):
    root = tmp_path / 'research'
    _write(root / 'a.txt', 'a')
    extra = tmp_path / 'scripts' / 'x.py'
    _write(extra, 'print(1)\n')
    monkeypatch.chdir(tmp_path)
    rows = ram.build_manifest(
        root, include_large=True,
        extra_files=[extra, extra, root / 'a.txt'])
    assert [row['path'] for row in rows] == ['a.txt', 'scripts/x.py']


def test_reuse_requires_nanosecond_mtime_match(tmp_path):
    import hashlib
    root = tmp_path / 'research'
    _write(root / 'a.txt', 'alpha')
    st = (root / 'a.txt').stat()
    old = tmp_path / 'old.tsv'
    old.write_text(
        'path\tbytes\tmtime_ns\tmtime_utc\tsha256\n'
        f'a.txt\t{st.st_size}\t{st.st_mtime_ns - 1}\t'
        f'{ram.utc_mtime(st.st_mtime_ns)}\t{hashlib.sha256(b"old").hexdigest()}\n',
        encoding='utf-8')
    rows = ram.build_manifest(root, previous=old, include_large=True)
    assert rows[0]['reused'] is False
    assert rows[0]['sha256'] == hashlib.sha256(b'alpha').hexdigest()


def test_verify_manifest_detects_missing_size_and_hash_mismatch(tmp_path):
    import hashlib
    root = tmp_path / 'repo'
    path = root / 'a.txt'
    _write(path, 'alpha')
    st = path.stat()
    manifest = tmp_path / 'manifest.tsv'
    manifest.write_text(
        'path\tbytes\tmtime_ns\tmtime_utc\tsha256\n'
        f'a.txt\t{st.st_size}\t{st.st_mtime_ns}\t'
        f'{ram.utc_mtime(st.st_mtime_ns)}\t'
        f'{hashlib.sha256(b"alpha").hexdigest()}\n', encoding='utf-8')
    good = ram.verify_manifest(manifest, root, verify_hashes=True)
    assert good['missing'] == []
    assert good['size_mismatch'] == []
    assert good['hash_mismatch'] == []

    _write(path, 'alpha!')
    changed = ram.verify_manifest(manifest, root, verify_hashes=True)
    assert changed['size_mismatch'] == ['a.txt']
    assert changed['hash_mismatch'] == ['a.txt']

    path.unlink()
    missing = ram.verify_manifest(manifest, root, verify_hashes=True)
    assert missing['missing'] == ['a.txt']
