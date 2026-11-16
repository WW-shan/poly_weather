import hashlib
import json
import os

import pytest

import revalidate_h073_windows as rw


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _receipt(floor, end, *, schema=5, proof='empty_confirmed', complete=True,
             row_count=0, data_sha=''):
    return {
        'schema_version': schema,
        'next_offset_proof': proof,
        'empty_confirmations': 3,
        'terminal_confirmations': 3 if proof == 'empty_confirmed' else 0,
        'complete': complete,
        'published': complete,
        'cap_hit': False,
        'errors': [],
        'cross_page_duplicate_count': 0,
        'floor': floor,
        'end': end,
        'row_count': row_count,
        'data_sha256': data_sha,
        'pages_requested': 30,
        'pages_fetched': 1,
        'retry_requests': 0,
    }


def _window(tmp_path, name, *, floor=100, end=160, label='FORWARD',
            schema=5, proof='empty_confirmed', rows=None, complete=True,
            data_path=None):
    rows = [] if rows is None else rows
    data_path = data_path or f'raw/activity/{name}.jsonl'
    path = tmp_path / data_path
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = ''.join(json.dumps(row, separators=(',', ':')) + '\n' for row in rows)
    path.write_text(payload, encoding='utf-8')
    receipt = _receipt(floor, end, schema=schema, proof=proof,
                       complete=complete, row_count=len(rows),
                       data_sha=_sha(path))
    receipt_path = f'raw/activity/{name}.receipt.json'
    (tmp_path / receipt_path).write_text(json.dumps(receipt), encoding='utf-8')
    return {
        'label': label,
        'floor': floor,
        'end': end,
        'end_utc': 'test',
        'status': 'COMPLETE' if complete else 'DATA_INCOMPLETE',
        'data_path': data_path,
        'data_sha256': _sha(path),
        'row_count': len(rows),
        'receipt_path': receipt_path,
        'receipt': receipt,
        'command': ['python3', 'fetch_activity_window.py', '--pages', '30'],
    }


def _write_windows(tmp_path, windows):
    with (tmp_path / 'ACTIVITY_WINDOWS.jsonl').open('w', encoding='utf-8') as f:
        for row in windows:
            f.write(json.dumps(row) + '\n')


def _fake_fetch_from_source(source, *, schema=6, proof='cursor_exhausted',
                            mutate=None):
    def fetch_one(record, data_path, receipt_path):
        src = source / record['data_path']
        payload = src.read_bytes()
        if mutate:
            payload = mutate(payload)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_bytes(payload)
        rows = sum(1 for line in payload.decode().splitlines() if line.strip())
        receipt = _receipt(record['floor'], record['end'], schema=schema,
                           proof=proof, row_count=rows,
                           data_sha=hashlib.sha256(payload).hexdigest())
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt), encoding='utf-8')
        return receipt
    return fetch_one


def test_selects_only_complete_v5_empty_confirmed(tmp_path):
    windows = [
        _window(tmp_path, 'legacy', floor=100, end=160, rows=[{'timestamp': 150}]),
        _window(tmp_path, 'v6empty', floor=200, end=260, schema=6,
                rows=[{'timestamp': 250}]),
        _window(tmp_path, 'v5cursor', floor=300, end=360,
                proof='cursor_exhausted', rows=[{'timestamp': 350}]),
        _window(tmp_path, 'incomplete', floor=400, end=460, complete=False),
    ]
    selected = rw.select_legacy_windows(windows)
    assert [row['data_path'] for row in selected] == ['raw/activity/legacy.jsonl']


def test_match_requires_exact_sha_and_row_count(tmp_path):
    windows = [_window(tmp_path, 'legacy', rows=[{'timestamp': 150}, {'timestamp': 151}])]
    _write_windows(tmp_path, windows)
    result = rw.run_revalidation(
        tmp_path, tmp_path / 'work', fetch_one=_fake_fetch_from_source(tmp_path),
        limit=1, resume=False)
    assert result['all_match'] is True
    row = json.loads((tmp_path / 'work' / 'REVALIDATION.jsonl').read_text())
    assert row['status'] == 'MATCH'
    assert row['new_receipt_schema_version'] == 6
    assert row['new_next_offset_proof'] == 'cursor_exhausted'
    assert row['sha_match'] is True


def test_different_bytes_same_row_count_is_mismatch(tmp_path):
    windows = [_window(tmp_path, 'legacy', rows=[{'timestamp': 150}])]
    _write_windows(tmp_path, windows)

    def mutate(payload):
        row = json.loads(payload)
        row['size'] = 999
        return (json.dumps(row, separators=(',', ':')) + '\n').encode()

    result = rw.run_revalidation(
        tmp_path, tmp_path / 'work',
        fetch_one=_fake_fetch_from_source(tmp_path, mutate=mutate), limit=1)
    assert result['all_match'] is False
    assert result['status_counts'] == {'MISMATCH_SHA': 1}
    row = json.loads((tmp_path / 'work' / 'REVALIDATION.jsonl').read_text())
    assert row['canonical_set_match'] is False


def test_resume_skips_terminal_results(tmp_path):
    windows = [
        _window(tmp_path, 'a', floor=100, end=160),
        _window(tmp_path, 'b', floor=200, end=260),
    ]
    _write_windows(tmp_path, windows)
    calls = []

    def fetch_one(record, data_path, receipt_path):
        calls.append(record['data_path'])
        return _fake_fetch_from_source(tmp_path)(record, data_path, receipt_path)

    first = rw.run_revalidation(tmp_path, tmp_path / 'work', fetch_one=fetch_one,
                                limit=1)
    assert first['result_windows'] == 1
    second = rw.run_revalidation(tmp_path, tmp_path / 'work', fetch_one=fetch_one,
                                 resume=True)
    assert second['result_windows'] == 2
    assert len(calls) == 2


def test_build_artifact_replaces_legacy_and_leaves_source_untouched(tmp_path):
    windows = [_window(tmp_path, 'legacy', rows=[{'timestamp': 150}])]
    _write_windows(tmp_path, windows)
    (tmp_path / 'BOOK_SNAPSHOTS.jsonl').write_text('{"book": {}}\n', encoding='utf-8')
    (tmp_path / 'PREREG.json').write_text('{"x": 1}\n', encoding='utf-8')
    original_window = (tmp_path / 'raw/activity/legacy.jsonl').read_bytes()
    original_windows = (tmp_path / 'ACTIVITY_WINDOWS.jsonl').read_bytes()
    out = tmp_path.parent / (tmp_path.name + '-revalidated')
    result = rw.run_revalidation(
        tmp_path, tmp_path / 'work', fetch_one=_fake_fetch_from_source(tmp_path),
        build_artifact=out)
    assert result['all_match'] is True
    assert (out / 'BOOK_SNAPSHOTS.jsonl').read_text() == '{"book": {}}\n'
    assert (tmp_path / 'raw/activity/legacy.jsonl').read_bytes() == original_window
    assert (tmp_path / 'ACTIVITY_WINDOWS.jsonl').read_bytes() == original_windows
    updated = json.loads((out / 'ACTIVITY_WINDOWS.jsonl').read_text())
    assert updated['revalidation']['status'] == 'MATCH'
    assert updated['receipt']['schema_version'] == 6
    assert updated['receipt']['next_offset_proof'] == 'cursor_exhausted'
    assert updated['data_sha256'] == updated['receipt']['data_sha256']


def test_build_refuses_on_mismatch(tmp_path):
    windows = [_window(tmp_path, 'legacy', rows=[{'timestamp': 150}])]
    _write_windows(tmp_path, windows)

    def mutate(payload):
        return payload.replace(b'150', b'151')

    with pytest.raises(RuntimeError, match='not all legacy windows match'):
        rw.run_revalidation(
            tmp_path, tmp_path / 'work',
            fetch_one=_fake_fetch_from_source(tmp_path, mutate=mutate),
            build_artifact=tmp_path.parent / (tmp_path.name + '-revalidated'))
    assert not (tmp_path.parent / (tmp_path.name + '-revalidated')).exists()


def test_fetch_error_is_preserved_and_not_a_match(tmp_path):
    windows = [_window(tmp_path, 'legacy', rows=[{'timestamp': 150}])]
    _write_windows(tmp_path, windows)

    def boom(record, data_path, receipt_path):
        raise RuntimeError('network down')

    result = rw.run_revalidation(tmp_path, tmp_path / 'work', fetch_one=boom)
    assert result['all_match'] is False
    assert result['status_counts'] == {'FETCH_ERROR': 1}
    row = json.loads((tmp_path / 'work' / 'REVALIDATION.jsonl').read_text())
    assert 'network down' in row['error']


def test_dry_run_lists_legacy_windows(tmp_path, capsys):
    windows = [_window(tmp_path, 'legacy', rows=[{'timestamp': 150}])]
    _write_windows(tmp_path, windows)
    rc = rw.main(['--artifact', str(tmp_path), '--work-dir',
                  str(tmp_path / 'work'), '--dry-run'])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out['legacy_windows'] == 1
    assert out['first']['data_path'] == 'raw/activity/legacy.jsonl'


def test_default_fetch_one_uses_fixed_fetcher_schema_v6(tmp_path, monkeypatch):
    import fetch_activity_window as faw

    rows = [{'timestamp': 150, 'transactionHash': 'tx1', 'type': 'TRADE',
             'asset': 'a', 'side': 'BUY', 'outcome': 'Yes', 'size': 5,
             'price': 0.5, 'usdcSize': 2.5}]

    def fake_fetch(end, offset, tries=4):
        if offset == 0:
            return list(rows)
        raise faw._CursorExhausted()

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    out = tmp_path / 'raw/activity/original.jsonl'
    receipt_path = tmp_path / 'raw/activity/original.receipt.json'
    receipt = faw.fetch_window(160, 100, 30, str(out), str(receipt_path))
    record = {
        'label': 'FORWARD', 'floor': 100, 'end': 160,
        'data_path': 'raw/activity/original.jsonl',
        'receipt_path': 'raw/activity/original.receipt.json',
        'data_sha256': receipt['data_sha256'],
        'row_count': receipt['row_count'],
        'status': 'COMPLETE',
        'command': ['python3', 'fetch_activity_window.py', '--pages', '30'],
        'receipt': dict(receipt, schema_version=5,
                        next_offset_proof='empty_confirmed'),
    }
    record['_source_artifact'] = str(tmp_path)
    result = rw.revalidate_one(
        record, work_dir=tmp_path / 'work', fetch_one=rw.default_fetch_one)
    assert result['status'] == 'MATCH'
    assert result['new_receipt_schema_version'] == 6
    assert result['new_next_offset_proof'] == 'cursor_exhausted'


def test_built_artifact_passes_evaluator_terminal_proof_gate(tmp_path):
    import target_h073_forward_evaluator as ev

    windows = [_window(tmp_path, 'legacy', floor=100, end=160,
                       rows=[{'timestamp': 150}])]
    _write_windows(tmp_path, windows)
    out = tmp_path.parent / (tmp_path.name + '-revalidated')
    rw.run_revalidation(
        tmp_path, tmp_path / 'work', fetch_one=_fake_fetch_from_source(tmp_path),
        build_artifact=out)
    updated = json.loads((out / 'ACTIVITY_WINDOWS.jsonl').read_text())
    coverage = ev.validate_forward_coverage(
        [updated], start_ts=100, required_end_ts=160)
    assert coverage['terminal_proof_status'] == 'COMPLETE'
    assert coverage['legacy_empty_confirmed_windows'] == 0
