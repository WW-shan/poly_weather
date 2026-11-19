import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_collector as rc


WALLET = '0x' + 'a' * 40


def _row(ts, tx, *, user=WALLET, price=0.88, size=10.0):
    return {
        'proxyWallet': user,
        'timestamp': ts,
        'conditionId': 'cond-1',
        'type': 'TRADE',
        'size': size,
        'usdcSize': size * price,
        'transactionHash': tx,
        'price': price,
        'asset': 'token-no',
        'side': 'BUY',
        'outcomeIndex': 1,
        'title': 'Weather',
        'slug': 'weather',
        'icon': '',
        'eventSlug': 'weather-event',
        'outcome': 'No',
        'name': 'Trader',
        'pseudonym': '',
        'bio': '',
        'profileImage': '',
        'profileImageOptimized': '',
    }


def _page(rows, *, has_more=False, cursor=None):
    return {
        'data': rows,
        'pagination': {
            'has_more': has_more,
            'next_cursor': cursor,
            'limit': max(1, len(rows)),
            'offset': 0,
        },
    }


def test_merge_activity_rows_deduplicates_exact_rows_and_sorts():
    first = _row(100, '0x1')
    duplicate = json.loads(json.dumps(first))
    newer = _row(200, '0x2')

    merged = rc.merge_activity_rows([first], [duplicate, newer])

    assert [row['timestamp'] for row in merged] == [100, 200]
    assert len(merged) == 2


def test_sync_wallet_uses_overlap_deduplicates_and_is_atomic(tmp_path):
    wallet_dir = tmp_path / 'wallets' / 'target'
    wallet_dir.mkdir(parents=True)
    rc.write_jsonl_atomic(wallet_dir / 'activity.jsonl', [
        _row(100, '0x1'),
        _row(200, '0x2'),
    ])
    rc.write_json_atomic(wallet_dir / 'activity.receipt.json', {
        'schema': 'wallet_activity_receipt_v1',
        'complete': True,
        'last_success_timestamp': 200,
        'last_complete_timestamp': 200,
    })
    calls = []

    def fetch_page(start, end, cursor):
        calls.append((start, end, cursor))
        return _page([_row(190, '0x2'), _row(300, '0x3')])

    receipt = rc.sync_wallet(
        name='target', address=WALLET, directory=wallet_dir,
        fetch_page=fetch_page, now=1000, overlap_seconds=60,
        max_pages=4)

    assert calls == [(140, 1000, None)]
    rows = rc.read_jsonl(wallet_dir / 'activity.jsonl')
    assert [row['timestamp'] for row in rows] == [100, 190, 200, 300]
    assert len(rows) == 4
    assert receipt['complete'] is True
    assert receipt['last_complete_timestamp'] == 300
    assert receipt['last_success_timestamp'] == 300
    assert receipt['sync']['start'] == 140
    assert receipt['sync']['end'] == 1000
    assert json.loads((wallet_dir / 'activity.receipt.json').read_text()) == receipt


def test_incomplete_sync_never_replaces_canonical_store(tmp_path):
    wallet_dir = tmp_path / 'wallets' / 'target'
    wallet_dir.mkdir(parents=True)
    canonical = [_row(100, '0x1')]
    rc.write_jsonl_atomic(wallet_dir / 'activity.jsonl', canonical)
    rc.write_json_atomic(wallet_dir / 'activity.receipt.json', {
        'schema': 'wallet_activity_receipt_v1',
        'complete': True,
        'last_success_timestamp': 100,
        'last_complete_timestamp': 100,
    })

    def fetch_page(_start, _end, _cursor):
        return _page([_row(200, '0x2')], has_more=True, cursor='more')

    receipt = rc.sync_wallet(
        name='target', address=WALLET, directory=wallet_dir,
        fetch_page=fetch_page, now=1000, overlap_seconds=60,
        max_pages=1)

    assert receipt['complete'] is False
    assert rc.read_jsonl(wallet_dir / 'activity.jsonl') == canonical
    assert (wallet_dir / 'activity.jsonl.partial').exists()
    assert (wallet_dir / 'activity.receipt.json.partial').exists()
    original = json.loads((wallet_dir / 'activity.receipt.json').read_text())
    assert original['last_complete_timestamp'] == 100


def test_source_health_is_fail_closed_per_source(tmp_path):
    fresh = tmp_path / 'books.jsonl'
    stale = tmp_path / 'gt.jsonl'
    fresh.write_text(json.dumps({'ts': 980}) + '\n')
    stale.write_text(json.dumps({'ts': 100}) + '\n')
    os.utime(fresh, (980, 980))
    os.utime(stale, (100, 100))

    good = rc.source_health(
        'books', fresh, now=1000, max_age_seconds=60,
        timestamp_key='ts')
    bad = rc.source_health(
        'print_history', stale, now=1000, max_age_seconds=60,
        timestamp_key='ts')
    failed = rc.source_health(
        'weather', tmp_path / 'missing.json', now=1000,
        max_age_seconds=60, override='failed', error='network down')

    assert good['status'] == 'fresh'
    assert good['last_ts'] == 980
    assert bad['status'] == 'stale'
    assert bad['age_seconds'] == 900
    assert failed['status'] == 'failed'
    assert failed['error'] == 'network down'


def test_exclusive_collector_lock_rejects_second_writer(tmp_path):
    path = tmp_path / 'COLLECTOR.lock'
    with rc.exclusive_lock(path, pid=111):
        with pytest.raises(rc.CollectorAlreadyRunning):
            with rc.exclusive_lock(path, pid=222):
                pass
    with rc.exclusive_lock(path, pid=333):
        assert rc.read_json(path)['pid'] == 333


def test_worker_commands_are_one_supervised_collection_stack():
    commands = rc.worker_commands(python='/usr/bin/python3', root=Path('/repo'))

    assert set(commands) == {'recorder', 'sweeper'}
    assert commands['recorder'][:3] == [
        '/usr/bin/python3', '/repo/scripts/recorder.py', '--minutes']
    assert commands['sweeper'][:3] == [
        '/usr/bin/python3', '/repo/scripts/sweeper.py', '--minutes']
    assert float(commands['recorder'][3]) > 1440
    assert float(commands['sweeper'][3]) > 1440


def test_tail_jsonl_record_reads_last_valid_line(tmp_path):
    path = tmp_path / 'books.jsonl'
    path.write_text(
        json.dumps({'ts': 1}) + '\n' +
        json.dumps({'ts': 2}) + '\n' +
        '{"ts": 3, bad}\n')
    assert rc.tail_jsonl_record(path)['ts'] == 2


def test_bounded_task_is_cancelled_promptly_by_collector_stop():
    import sys
    import time

    started = time.monotonic()
    result = rc._run_bounded(
        'cancel-probe',
        [sys.executable, '-c', 'import time; time.sleep(30)'],
        timeout=20,
        stop_fn=lambda: time.monotonic() - started > 0.2)

    assert result['ok'] is False
    assert result['error'] == 'cancelled by collector stop'
    assert time.monotonic() - started < 5


def test_wallet_sync_command_is_a_bounded_worker(tmp_path):
    cmd = rc.wallet_sync_command(
        python='/usr/bin/python3',
        script=Path('/repo/scripts/research_collector.py'),
        wallet={'name': 'target', 'address': WALLET}, now=1234)

    assert cmd[:4] == ['/usr/bin/python3',
                       '/repo/scripts/research_collector.py',
                       'sync-wallet', '--name']
    assert 'target' in cmd
    assert '--address' in cmd and WALLET in cmd
    assert '--now' in cmd and '1234' in cmd


def test_bounded_task_heartbeats_while_running():
    import sys
    import time

    beats = []
    result = rc._run_bounded(
        'heartbeat-probe',
        [sys.executable, '-c', 'import time; time.sleep(0.6)'],
        timeout=5,
        heartbeat_fn=lambda: beats.append(time.monotonic()))

    assert result['ok'] is True
    assert len(beats) >= 2
