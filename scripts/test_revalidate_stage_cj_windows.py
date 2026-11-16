import hashlib
import json

import revalidate_stage_cj_windows as rw


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record(tmp_path, name, floor, end, rows, *, schema=5,
            proof='empty_confirmed', outcome='COMPLETE'):
    data = tmp_path / 'windows' / f'activity_{floor}_{end}.jsonl'
    data.parent.mkdir(parents=True, exist_ok=True)
    payload = ''.join(json.dumps(row, separators=(',', ':')) + '\n' for row in rows)
    data.write_text(payload, encoding='utf-8')
    receipt_rel = f'windows/receipt_{floor}_{end}.json'
    receipt = {'schema_version': schema, 'next_offset_proof': proof,
               'terminal_confirmations': 3 if proof == 'empty_confirmed' else 0,
               'complete': True, 'published': True, 'cap_hit': False,
               'errors': [], 'cross_page_duplicate_count': 0,
               'floor': floor, 'end': end, 'row_count': len(rows),
               'data_sha256': _sha(data)}
    (tmp_path / receipt_rel).write_text(json.dumps(receipt), encoding='utf-8')
    return {'floor': floor, 'end': end, 'outcome': outcome,
            'output': f'windows/activity_{floor}_{end}.jsonl',
            'receipt': receipt_rel,
            'receipt_status': {'data_sha256': _sha(data), 'row_count': len(rows),
                               'complete': True, 'published': True, 'errors': []},
            'command': ['python3', 'fetch_activity_window.py', '--pages', '20']}


def _write(tmp_path, records):
    (tmp_path / 'WINDOW_EVENTS.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in records), encoding='utf-8')


def _fake(artifact, *, mutate=None):
    def fetch_one(record, data_path, receipt_path):
        payload = (artifact / record['output']).read_bytes()
        if mutate:
            payload = mutate(payload)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_bytes(payload)
        rows = sum(1 for line in payload.decode().splitlines() if line.strip())
        receipt = {'schema_version': 6, 'next_offset_proof': 'cursor_exhausted',
                   'terminal_confirmations': 0, 'complete': True, 'published': True,
                   'cap_hit': False, 'errors': [], 'cross_page_duplicate_count': 0,
                   'floor': record['floor'], 'end': record['end'],
                   'row_count': rows, 'data_sha256': hashlib.sha256(payload).hexdigest()}
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt), encoding='utf-8')
        return receipt
    return fetch_one


def test_selects_only_complete_legacy_empty_confirmed(tmp_path):
    records = [
        _record(tmp_path, 'a', 100, 160, [{'timestamp': 150}]),
        _record(tmp_path, 'b', 200, 260, [{'timestamp': 250}], schema=6),
        _record(tmp_path, 'c', 300, 360, [], proof='cursor_exhausted'),
        _record(tmp_path, 'd', 400, 460, [], outcome='DATA_INCOMPLETE'),
    ]
    _write(tmp_path, records)
    for record in records:
        record['_receipt'] = json.loads((tmp_path / record['receipt']).read_text())
    selected = rw.select_windows(records)
    assert [row['floor'] for row in selected] == [100]


def test_exact_match_passes(tmp_path):
    records = [_record(tmp_path, 'a', 100, 160, [{'timestamp': 150}])]
    _write(tmp_path, records)
    result = rw.run(tmp_path, tmp_path / 'WINDOW_EVENTS.jsonl', tmp_path / 'work',
                    fetch_one=_fake(tmp_path))
    assert result['all_match'] is True
    assert result['status_counts'] == {'MATCH': 1}
    row = json.loads((tmp_path / 'work' / 'REVALIDATION.jsonl').read_text())
    assert row['new_receipt_schema_version'] == 6
    assert row['new_next_offset_proof'] == 'cursor_exhausted'


def test_mismatch_fails_gate(tmp_path):
    records = [_record(tmp_path, 'a', 100, 160, [{'timestamp': 150}])]
    _write(tmp_path, records)
    result = rw.run(tmp_path, tmp_path / 'WINDOW_EVENTS.jsonl', tmp_path / 'work',
                    fetch_one=_fake(tmp_path, mutate=lambda p: p.replace(b'150', b'151')))
    assert result['all_match'] is False
    assert result['status_counts'] == {'MISMATCH_SHA': 1}


def test_resume_skips_terminal(tmp_path):
    records = [_record(tmp_path, 'a', 100, 160, []),
               _record(tmp_path, 'b', 200, 260, [])]
    _write(tmp_path, records)
    calls = []
    def fetch_one(record, data_path, receipt_path):
        calls.append(record['floor'])
        return _fake(tmp_path)(record, data_path, receipt_path)
    first = rw.run(tmp_path, tmp_path / 'WINDOW_EVENTS.jsonl', tmp_path / 'work',
                   fetch_one=fetch_one, limit=1)
    assert first['result_windows'] == 1
    second = rw.run(tmp_path, tmp_path / 'WINDOW_EVENTS.jsonl', tmp_path / 'work',
                    fetch_one=fetch_one, resume=True)
    assert second['result_windows'] == 2
    assert calls == [100, 200]
