import hashlib
import json
from pathlib import Path

import pytest

import settle_forward_activity as settle

H090 = Path(__file__).resolve().parent.parent / (
    'data/research/target_behavior_replication_2026-11-04/continuous/'
    'target_behavior_replication_20261108T1224Z/artifacts/'
    'stage_dt_h090_independent_forward_observer_20261119T135809Z/observer.py')


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _record(floor, end, status='COMPLETE', label='W'):
    return {
        'label': label, 'floor': floor, 'end': end, 'status': status,
        'command': ['fetch', '--pages', '30'],
        'data_path': f'raw/activity/{label}_{floor}_{end}.jsonl',
        'data_sha256': '0' * 64,
        'row_count': 0,
        'receipt': {
            'complete': status == 'COMPLETE', 'published': True,
            'cap_hit': False, 'errors': [], 'cross_page_duplicate_count': 0,
            'floor': floor, 'end': end, 'schema_version': 6,
            'next_offset_proof': 'cursor_exhausted', 'row_count': 0,
        },
    }


def _source(tmp_path, records):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'ACTIVITY_WINDOWS.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in records))
    old_activity = source / 'raw/activity/old.jsonl'
    old_activity.parent.mkdir(parents=True)
    old_activity.write_text(json.dumps(_row(150, '0xold')) + '\n')
    return source


def _fetch(rows_by_interval, *, shift=False):
    def fetch(record, data_path, receipt_path):
        floor, end = int(record['floor']), int(record['end'])
        rows = list(rows_by_interval[(floor, end)])
        if shift:
            rows.append({'timestamp': 199, 'transactionHash': '0xshift',
                         'conditionId': '0xnew', 'type': 'TRADE', 'asset': 'yes',
                         'side': 'BUY', 'size': 1, 'price': 0.1})
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        receipt = {
            'complete': True, 'published': True, 'cap_hit': False,
            'errors': [], 'cross_page_duplicate_count': 0,
            'floor': floor, 'end': end, 'schema_version': 6,
            'next_offset_proof': 'cursor_exhausted', 'row_count': len(rows),
            'data_sha256': _sha(data_path),
        }
        receipt_path.write_text(json.dumps(receipt))
        return receipt
    return fetch


def _row(ts, tx):
    return {
        'timestamp': ts, 'transactionHash': tx, 'conditionId': '0xc',
        'type': 'TRADE', 'asset': 'yes', 'side': 'BUY', 'size': 1,
        'price': 0.1,
    }


def test_select_intervals_uses_latest_complete_retry(tmp_path):
    failed = _record(100, 200, status='DATA_INCOMPLETE', label='FAIL')
    complete = _record(100, 200, label='OK')
    assert settle.select_intervals([failed, complete]) == [(100, 200, complete)]


@pytest.mark.skipif(not H090.exists(), reason='historical H090 observer was purged')
def test_settle_requires_two_identical_passes(tmp_path):
    source = _source(tmp_path, [_record(100, 200)])
    rows = {(100, 200): [_row(150, '0xa')]}
    work = tmp_path / 'work'
    derived = tmp_path / 'derived'

    summary = settle.run_settle(
        source, work, observer_path=H090, lookback_start_ts=100,
        max_end_ts=200, passes=2, settle_seconds=300,
        fetch_one=_fetch(rows), sleep_fn=lambda _seconds: None,
        build_artifact=derived,
    )

    assert summary['status'] == 'SETTLED'
    assert len(summary['passes']) == 2
    assert summary['union_hashes'][0] == summary['union_hashes'][1]
    assert (work / 'SETTLE_SUMMARY.json').is_file()
    assert (derived / 'ACTIVITY_UNION.jsonl').is_file()
    assert (derived / 'raw/activity/W_100_200.jsonl').is_file()
    assert not (derived / 'raw/activity/old.jsonl').exists()
    manifest = json.loads((derived / 'REVALIDATION_MANIFEST.json').read_text())
    assert manifest['revalidated_artifact'] is True


@pytest.mark.skipif(not H090.exists(), reason='historical H090 observer was purged')
def test_settle_changed_union_is_data_incomplete(tmp_path):
    source = _source(tmp_path, [_record(100, 200)])
    rows = {(100, 200): [_row(150, '0xa')]}
    calls = {'n': 0}

    def changing_fetch(record, data_path, receipt_path):
        calls['n'] += 1
        return _fetch(rows, shift=calls['n'] >= 2)(record, data_path, receipt_path)

    with pytest.raises(RuntimeError, match='union changed'):
        settle.run_settle(
            source, tmp_path / 'work', observer_path=H090,
            lookback_start_ts=100, max_end_ts=200, passes=2,
            settle_seconds=0, fetch_one=changing_fetch,
            sleep_fn=lambda _seconds: None,
        )
