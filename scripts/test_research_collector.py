import json
import os
import random
import subprocess
import sys
import time
import tracemalloc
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


def test_sync_wallet_streams_existing_activity_instead_of_materializing_it(
        tmp_path, monkeypatch):
    wallet_dir = tmp_path / 'wallets' / 'target'
    wallet_dir.mkdir(parents=True)
    rc.write_jsonl_atomic(wallet_dir / 'activity.jsonl', [
        _row(100, '0x1'), _row(200, '0x2'),
    ])
    rc.write_json_atomic(wallet_dir / 'activity.receipt.json', {
        'complete': True,
        'last_success_timestamp': 200,
        'last_complete_timestamp': 200,
    })

    def must_not_read_whole_file(_path):
        raise AssertionError('sync_wallet materialized the canonical activity file')

    monkeypatch.setattr(rc, 'read_jsonl', must_not_read_whole_file)

    receipt = rc.sync_wallet(
        name='target', address=WALLET, directory=wallet_dir,
        fetch_page=lambda _start, _end, _cursor: _page([_row(300, '0x3')]),
        now=1000, overlap_seconds=60, max_pages=4)

    assert receipt['complete'] is True
    raw = (wallet_dir / 'activity.jsonl').read_text().splitlines()
    rows = [json.loads(line) for line in raw]
    assert [row['timestamp'] for row in rows] == [100, 200, 300]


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


def test_activity_file_merge_uses_bounded_memory(tmp_path):
    existing = tmp_path / 'activity.jsonl'
    output = tmp_path / 'merged.jsonl'
    with existing.open('w', encoding='utf-8') as fh:
        for timestamp in range(30_000):
            row = _row(timestamp, f'0x{timestamp:064x}')
            fh.write(json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n')

    tracemalloc.start()
    try:
        count, latest = rc._merge_activity_file_atomic(
            existing_path=existing, new_rows=[], output_path=output)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert count == 30_000
    assert latest == 29_999
    assert peak < 4_000_000, f'activity merge retained O(n) memory: {peak} bytes'


def test_streaming_activity_merge_matches_exact_row_semantics(tmp_path):
    rng = random.Random(20261121)
    existing = [
        _row(rng.randrange(0, 80), f'0x{rng.randrange(0, 140):064x}')
        for _ in range(240)
    ]
    new_rows = [
        _row(rng.randrange(0, 100), f'0x{rng.randrange(0, 180):064x}')
        for _ in range(180)
    ]
    expected = rc.merge_activity_rows(existing, new_rows)
    existing = sorted(existing, key=rc._activity_sort_key)
    source = tmp_path / 'activity.jsonl'
    output = tmp_path / 'merged.jsonl'
    with source.open('w', encoding='utf-8') as fh:
        for row in existing:
            fh.write(json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n')

    count, latest = rc._merge_activity_file_atomic(
        existing_path=source, new_rows=new_rows, output_path=output)

    assert rc.read_jsonl(output) == expected
    assert count == len(expected)
    assert latest == max(row['timestamp'] for row in expected)


def test_sync_wallet_scans_existing_activity_once(tmp_path, monkeypatch):
    wallet_dir = tmp_path / 'wallets' / 'target'
    wallet_dir.mkdir(parents=True)
    rc.write_jsonl_atomic(wallet_dir / 'activity.jsonl', [_row(100, '0x1')])
    rc.write_json_atomic(wallet_dir / 'activity.receipt.json', {
        'complete': True,
        'last_complete_timestamp': 100,
    })
    real_stats = rc._activity_file_stats
    calls = []

    def counted(path):
        calls.append(str(path))
        return real_stats(path)

    monkeypatch.setattr(rc, '_activity_file_stats', counted)
    rc.sync_wallet(
        name='target', address=WALLET, directory=wallet_dir,
        fetch_page=lambda _start, _end, _cursor: _page([_row(200, '0x2')]),
        now=1000, overlap_seconds=60, max_pages=4)

    assert len(calls) == 1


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


def test_trade_feed_health_accepts_recent_successful_empty_poll(tmp_path):
    tape = tmp_path / 'trades.jsonl'
    liveness = tmp_path / 'trade_feed_status.json'
    tape.write_text(json.dumps({'ts': 100}) + '\n')
    os.utime(tape, (100, 100))
    rc.write_json_atomic(liveness, {
        'schema': 'poly_weather.trade_feed_status_v1',
        'status': 'fresh',
        'last_attempt_epoch': 995,
        'last_success_epoch': 995,
        'consecutive_failures': 0,
        'last_error': None,
    })
    os.utime(liveness, (995, 995))

    result = rc.trade_feed_health(
        tape, liveness, now=1000, max_age_seconds=300, timestamp_key='ts')

    assert result['status'] == 'fresh'
    assert result['tape_status'] == 'stale'
    assert result['freshness_basis'] == 'successful_empty_poll'
    assert result['feed_last_success_epoch'] == 995


def test_trade_feed_health_fails_closed_on_recent_poll_error(tmp_path):
    tape = tmp_path / 'trades.jsonl'
    liveness = tmp_path / 'trade_feed_status.json'
    tape.write_text(json.dumps({'ts': 995}) + '\n')
    os.utime(tape, (995, 995))
    rc.write_json_atomic(liveness, {
        'schema': 'poly_weather.trade_feed_status_v1',
        'status': 'failed',
        'last_attempt_epoch': 999,
        'last_success_epoch': 980,
        'consecutive_failures': 2,
        'last_error': 'trade feed returned NoneType, not an object',
    })
    os.utime(liveness, (999, 999))

    result = rc.trade_feed_health(
        tape, liveness, now=1000, max_age_seconds=300, timestamp_key='ts')

    assert result['status'] == 'incomplete'
    assert result['feed_status'] == 'failed'
    assert result['feed_consecutive_failures'] == 2
    assert 'NoneType' in result['error']


def test_resolution_times_health_marks_missing_settled_incomplete(tmp_path):
    path = tmp_path / 'resolution_times.json'
    rc.write_json_atomic(path, {
        'conditions': 3,
        'resolved': 2,
        'missing_settled': ['condition-3'],
        'scan_errors': [],
        'times': {'condition-1': 100, 'condition-2': 200},
    })
    os.utime(path, (999, 999))

    result = rc.resolution_times_health(
        path, now=1000, max_age_seconds=60)

    assert result['status'] == 'incomplete'
    assert result['missing_settled'] == 1
    assert 'exact resolution timestamp' in result['error']


def test_resolution_times_health_marks_scan_errors_incomplete(tmp_path):
    path = tmp_path / 'resolution_times.json'
    rc.write_json_atomic(path, {
        'conditions': 2,
        'resolved': 2,
        'missing_settled': [],
        'scan_errors': ['1 settled condition could not be scanned'],
        'times': {'condition-1': 100, 'condition-2': 200},
    })
    os.utime(path, (999, 999))

    result = rc.resolution_times_health(
        path, now=1000, max_age_seconds=60)

    assert result['status'] == 'incomplete'
    assert result['scan_errors'] == 1
    assert 'scan error' in result['error']


def test_resolution_times_health_accepts_complete_fresh_artifact(tmp_path):
    path = tmp_path / 'resolution_times.json'
    rc.write_json_atomic(path, {
        'conditions': 2,
        'resolved': 2,
        'missing_settled': [],
        'scan_errors': [],
        'times': {'condition-1': 100, 'condition-2': 200},
    })
    os.utime(path, (999, 999))

    result = rc.resolution_times_health(
        path, now=1000, max_age_seconds=60)

    assert result['status'] == 'fresh'
    assert result['conditions'] == 2
    assert result['resolved'] == 2
    assert result['missing_settled'] == 0
    assert result.get('error') is None


def test_task_overlay_preserves_incomplete_semantic_health():
    source = {
        'status': 'incomplete',
        'error': '46 settled conditions lack an exact resolution timestamp',
    }
    task = {'ok': False, 'error': 'exit 1'}

    result = rc.apply_task_health(source, task)

    assert result['status'] == 'incomplete'
    assert '46 settled conditions' in result['error']
    assert 'exit 1' in result['error']


def test_task_overlay_marks_failed_task_not_fresh():
    source = {'status': 'fresh', 'error': None}
    task = {'ok': False, 'error': 'timeout after 1800s'}

    result = rc.apply_task_health(source, task)

    assert result['status'] == 'failed'
    assert result['error'] == 'timeout after 1800s'


def test_task_overlay_does_not_hide_freshness_with_task_success():
    source = {'status': 'stale', 'error': None}
    task = {'ok': True}

    result = rc.apply_task_health(source, task)

    assert result['status'] == 'stale'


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

    assert set(commands) == {'recorder', 'sweeper', 'l2'}
    assert commands['recorder'][:3] == [
        '/usr/bin/python3', '/repo/scripts/recorder.py', '--minutes']
    assert '--no-extra' in commands['recorder']
    assert commands['sweeper'][:3] == [
        '/usr/bin/python3', '/repo/scripts/sweeper.py', '--minutes']
    assert float(commands['recorder'][3]) > 1440
    assert float(commands['sweeper'][3]) > 1440
    assert commands['l2'][:3] == [
        '/usr/bin/python3', '/repo/scripts/clob_l2_recorder.py', '--output-dir']
    assert '--period-seconds' in commands['l2']
    period = float(commands['l2'][commands['l2'].index('--period-seconds') + 1])
    assert period == 24 * 3600
    assert commands['l2'][commands['l2'].index('--universe-path') + 1] == (
        '/repo/data/tape/target_active_l2_universe.json')
    assert commands['l2'][
        commands['l2'].index('--catalog-baseline-path') + 1] == (
            '/repo/data/tape/target_active_catalog_baseline.json')
    assert commands['l2'][
        commands['l2'].index('--membership-supplement-path') + 1] == (
            '/repo/data/tape/target_active_l2_membership.json')
    assert commands['l2'][commands['l2'].index('--max-assets-per-shard') + 1] == '320'
    assert commands['l2'][commands['l2'].index('--replicas-per-shard') + 1] == '2'
    assert commands['l2'][commands['l2'].index('--catalog-interval') + 1] == '10'
    assert commands['l2'][commands['l2'].index('--activity-interval') + 1] == '2'


def test_tail_jsonl_record_reads_last_valid_line(tmp_path):
    path = tmp_path / 'books.jsonl'
    path.write_text(
        json.dumps({'ts': 1}) + '\n' +
        json.dumps({'ts': 2}) + '\n' +
        '{"ts": 3, bad}\n')
    assert rc.tail_jsonl_record(path)['ts'] == 2


def test_task_output_tail_reader_never_reads_the_whole_file():
    import io

    class TrackingBytesIO(io.BytesIO):
        def __init__(self, value):
            super().__init__(value)
            self.read_sizes = []

        def read(self, size=-1):
            self.read_sizes.append(size)
            return super().read(size)

    stream = TrackingBytesIO(b'x' * 1_000_000 + b'END')
    tail = rc._read_tail_text(stream, max_chars=4000)
    assert tail.endswith('END')
    assert len(tail) == 4000
    assert stream.read_sizes
    assert all(0 <= size <= 16384 for size in stream.read_sizes)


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


def test_bounded_task_pool_keeps_collector_loop_responsive():
    import sys
    import time

    pool = rc._BoundedTaskPool()
    try:
        started = time.monotonic()
        assert pool.submit(
            'probe', 'slow probe',
            [sys.executable, '-c', 'import time; time.sleep(0.4)'],
            timeout=5) is True
        assert time.monotonic() - started < 0.2
        assert pool.active() == {'probe': 'slow probe'}
        deadline = time.monotonic() + 5
        done = []
        while not done and time.monotonic() < deadline:
            time.sleep(0.02)
            done = pool.poll()
        assert done and done[0][0] == 'probe'
        assert done[0][1]['ok'] is True
    finally:
        pool.close()


def test_bounded_task_pool_active_checks_keys_not_labels():
    import sys
    import time

    pool = rc._BoundedTaskPool()
    try:
        assert pool.submit(
            'probe-key', 'probe-label',
            [sys.executable, '-c', 'import time; time.sleep(0.25)'],
            timeout=5) is True
        assert 'probe-key' in pool.active()
        assert 'probe-label' not in pool.active()
        assert pool.submit(
            'probe-label', 'another task',
            [sys.executable, '-c', 'import time; time.sleep(0.05)'],
            timeout=5) is True
        assert set(pool.active()) == {'probe-key', 'probe-label'}
    finally:
        pool.close()


def test_bounded_task_pool_distinguishes_queued_from_running():
    import sys
    import time

    pool = rc._BoundedTaskPool()
    try:
        assert pool.submit(
            'first', 'first probe',
            [sys.executable, '-c', 'import time; time.sleep(0.5)'],
            timeout=5) is True
        assert pool.submit(
            'second', 'second probe',
            [sys.executable, '-c', 'import time; time.sleep(0.05)'],
            timeout=5) is True

        deadline = time.monotonic() + 2
        states = {}
        while time.monotonic() < deadline:
            states = pool.statuses()
            if states.get('first', {}).get('status') == 'running':
                break
            time.sleep(0.01)

        assert states['first']['status'] == 'running'
        assert states['first']['started_at_utc'] is not None
        assert states['second']['status'] == 'queued'
        assert states['second']['started_at_utc'] is None
        assert states['second']['submitted_at_utc'] is not None
    finally:
        pool.close()


def test_l2_status_health_fails_closed_on_partial_or_failed_subscription(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'schema': 'clob_l2_collector_status_v1',
        'status': 'running',
        'updated_at_epoch': 990,
        'registered_tokens': 10,
        'ready_tokens': 7,
        'events_written': 100,
        'errors': [],
    })
    partial = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert partial['status'] == 'incomplete'
    assert partial['registered_tokens'] == 10
    assert partial['ready_tokens'] == 7

    rc.write_json_atomic(path, {
        'status': 'error', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 0,
        'errors': ['RuntimeError: stream down'],
    })
    failed = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert failed['status'] == 'failed'
    assert 'stream down' in failed['error']


def test_l2_worker_watchdog_detects_stale_status_and_pid_replacement(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'pid': 111,
        'status': 'running',
        'updated_at_epoch': 995,
    })
    fresh = rc.l2_worker_watchdog(
        path, pid=111, started_at_epoch=900, now=1000,
        max_age_seconds=180)
    assert fresh['stale'] is False

    os.utime(path, (700, 700))
    stale = rc.l2_worker_watchdog(
        path, pid=111, started_at_epoch=650, now=1000,
        max_age_seconds=180)
    assert stale['stale'] is True
    assert stale['reason'] == 'status_stale'

    rc.write_json_atomic(path, {
        'pid': 222,
        'status': 'running',
        'updated_at_epoch': 999,
    })
    replaced = rc.l2_worker_watchdog(
        path, pid=111, started_at_epoch=950, now=1000,
        max_age_seconds=180)
    assert replaced['stale'] is True
    assert replaced['reason'] == 'pid_replaced'

    missing = rc.l2_worker_watchdog(
        tmp_path / 'missing.json', pid=111, started_at_epoch=900,
        now=1000, max_age_seconds=60)
    assert missing['stale'] is True
    assert missing['reason'] == 'status_missing'


def test_l2_worker_watchdog_retires_session_after_stream_integrity_failure(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'pid': 111,
        'status': 'running',
        'updated_at_epoch': 995,
        'gaps': 5,
        'reconnects': 5,
        'errors': [{
            'kind': 'connection',
            'error': 'no close frame received or sent (code=None)',
        }],
        'cache_stats': {
            'server_time_regressions': 5,
            'large_server_time_regressions': 2,
            'stale_changes': 5,
        },
    })

    result = rc.l2_worker_watchdog(
        path, pid=111, started_at_epoch=900, now=1000,
        max_age_seconds=180)

    assert result['stale'] is True
    assert result['reason'] == 'session_integrity_failed'
    assert result['session_integrity_violations'] == {
        'errors': 1,
        'gaps': 5,
        'reconnects': 5,
        'server_time_regressions': 5,
        'large_server_time_regressions': 2,
        'stale_changes': 5,
    }


def test_l2_worker_watchdog_allows_superseded_updates_without_repair(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'pid': 111,
        'status': 'running',
        'updated_at_epoch': 995,
        'errors': [],
        'gaps': 0,
        'reconnects': 0,
        'cache_stats': {
            'server_time_regressions': 0,
            'large_server_time_regressions': 0,
            'stale_changes': 0,
            'superseded_deltas': 4,
            'buffer_drops': 0,
            'repair_required_tokens': 0,
        },
    })

    result = rc.l2_worker_watchdog(
        path, pid=111, started_at_epoch=900, now=1000,
        max_age_seconds=180)

    assert result['stale'] is False
    assert result.get('session_integrity_violations') is None


def test_source_snapshot_exposes_l2_status_and_latest_events(tmp_path, monkeypatch):
    tape = tmp_path / 'tape'
    lake = tmp_path / 'lake'
    (tape / 'l2').mkdir(parents=True)
    lake.mkdir()
    (tape / 'l2' / 'events_20261120.jsonl').write_text(
        json.dumps({
            'received_ts': 995,
            'schema': 'poly_weather.clob_market_event_v1',
            'event': {'event_type': 'price_change'},
        }) + '\n')
    rc.write_json_atomic(tape / 'universe.json', [])
    (tape / 'gt_coverage.jsonl').write_text(json.dumps({
        'schema': 'poly_weather.gt_cycle_coverage_v1',
        'cycle': 1,
        'status': 'complete',
        'finished_at_epoch': 995,
        'complete': True,
    }) + '\n')
    os.utime(tape / 'gt_coverage.jsonl', (995, 995))
    (tape / 'gt_participants.jsonl').write_text(json.dumps({
        'ts': 994,
        'cond': '0xabc',
        'marketRole': 'maker',
        'marketRoleSource': 'api_taker_only_comparison',
    }) + '\n')
    os.utime(tape / 'gt_participants.jsonl', (995, 995))
    rc.write_json_atomic(lake / 'l2_status.json', {
        'status': 'running', 'updated_at_epoch': 995,
        'registered_tokens': 2, 'ready_tokens': 2, 'events_written': 1,
            'missing_fee_schedule_tokens': 0, 'errors': [],
    })
    monkeypatch.setattr(rc, 'TAPE', tape)
    monkeypatch.setattr(rc, 'LAKE', lake)

    sources = rc.build_source_snapshot(now=1000, wallets=[])

    assert sources['l2_status']['status'] == 'fresh'
    assert sources['l2_events']['status'] == 'fresh'
    assert sources['l2_events']['last_ts'] == 995
    assert sources['l2_events']['last_event_type'] == 'price_change'
    assert sources['print_history_coverage']['status'] == 'fresh'
    assert sources['print_history_coverage']['last_ts'] == 995
    assert sources['participant_history']['status'] == 'fresh'
    assert sources['participant_history']['last_ts'] == 994


def test_source_snapshot_uses_trade_liveness_when_tape_is_quiet(tmp_path, monkeypatch):
    tape = tmp_path / 'tape'
    lake = tmp_path / 'lake'
    (tape / 'l2').mkdir(parents=True)
    lake.mkdir()
    (tape / 'trades.jsonl').write_text(json.dumps({'ts': 100}) + '\n')
    os.utime(tape / 'trades.jsonl', (100, 100))
    rc.write_json_atomic(lake / 'trade_feed_status.json', {
        'schema': 'poly_weather.trade_feed_status_v1',
        'status': 'fresh',
        'last_attempt_epoch': 995,
        'last_success_epoch': 995,
        'consecutive_failures': 0,
        'last_error': None,
    })
    os.utime(lake / 'trade_feed_status.json', (995, 995))
    monkeypatch.setattr(rc, 'TAPE', tape)
    monkeypatch.setattr(rc, 'LAKE', lake)

    sources = rc.build_source_snapshot(now=1000, wallets=[])

    assert sources['realtime_trades']['status'] == 'fresh'
    assert sources['realtime_trades']['freshness_basis'] == 'successful_empty_poll'


def test_l2_events_health_marks_boundary_only_stream_incomplete(tmp_path):
    path = tmp_path / 'events_20261121.jsonl'
    path.write_text(json.dumps({
        'received_ts': 995,
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start',
        'session_id': 'session-1',
    }) + '\n')
    os.utime(path, (995, 995))

    result = rc.l2_events_health(path, now=1000, max_age_seconds=60)

    assert result['status'] == 'incomplete'
    assert result['last_record_schema'] == 'poly_weather.clob_l2_session_boundary_v1'
    assert result['last_event_type'] is None
    assert 'market event' in result['error']


def test_manifest_catalogs_every_l2_event_file(tmp_path):
    tape = tmp_path / 'tape'
    lake = tmp_path / 'lake'
    (tape / 'l2').mkdir(parents=True)
    lake.mkdir()
    for day, received in ((19, 900), (20, 995)):
        (tape / 'l2' / f'events_202611{day}.jsonl').write_text(
            json.dumps({'received_ts': received}) + '\n')
    rc.write_json_atomic(lake / 'l2_status.json', {'status': 'running'})

    manifest = rc.build_manifest(
        wallets=[], sources={}, tape=tape, lake=lake)
    files = manifest['l2']['event_files']

    assert [row['path'].rsplit('/', 1)[-1] for row in files] == [
        'events_20261119.jsonl', 'events_20261120.jsonl']
    assert all(row['exists'] for row in files)
    assert manifest['l2']['status']['exists'] is True
    assert manifest['l2']['session_manifest_count'] == 0


def test_source_snapshot_does_not_advertise_disabled_optional_lanes(tmp_path, monkeypatch):
    tape = tmp_path / 'tape'
    lake = tmp_path / 'lake'
    (tape / 'l2').mkdir(parents=True)
    lake.mkdir()
    rc.write_json_atomic(tape / 'universe.json', [])
    monkeypatch.setattr(rc, 'TAPE', tape)
    monkeypatch.setattr(rc, 'LAKE', lake)
    sources = rc.build_source_snapshot(
        now=1000, wallets=[], include_weather=False)
    assert 'weather' not in sources
    assert not any(key.startswith('wallet:') for key in sources)


def test_latest_l2_event_file_ignores_archives_and_non_daily_names(tmp_path):
    l2 = tmp_path / 'l2'
    l2.mkdir()
    (l2 / 'events_20261120.jsonl').write_text('\n')
    (l2 / 'events_20261121.jsonl.archive').write_text('\n')
    (l2 / 'events_20261122.backup.jsonl').write_text('\n')
    (l2 / 'events_20261122.jsonl').write_text('\n')
    (l2 / 'events_20261123_0123456789abcdef0123456789abcdef.jsonl').write_text('\n')
    assert rc.latest_l2_event_file(l2).name == (
        'events_20261123_0123456789abcdef0123456789abcdef.jsonl')


def test_latest_l2_event_file_uses_mtime_across_session_files(tmp_path):
    """A closed lexicographically-later session must not hide the live writer."""
    l2 = tmp_path / 'l2'
    l2.mkdir()
    closed = l2 / 'events_20261123_ffffffffffffffffffffffffffffffff.jsonl'
    live = l2 / 'events_20261123_00000000000000000000000000000000.jsonl'
    closed.write_text('closed\n')
    live.write_text('live\n')
    os.utime(closed, (1_000, 1_000))
    os.utime(live, (2_000, 2_000))

    assert rc.latest_l2_event_file(l2) == live


def test_manifest_counts_only_top_level_session_manifests(tmp_path):
    tape = tmp_path / 'tape'
    lake = tmp_path / 'lake'
    manifests = tape / 'l2' / 'session_manifests'
    (manifests / 'token_sets').mkdir(parents=True)
    lake.mkdir()
    (manifests / 's1.json').write_text('{}')
    (manifests / 's2.universe.json').write_text('{}')
    (manifests / 'token_sets' / 'abc.json').write_text('{}')
    manifest = rc.build_manifest(
        wallets=[], sources={}, tape=tape, lake=lake,
        include_weather=False)
    assert manifest['l2']['session_manifest_count'] == 1
    assert 'weather' not in manifest


def test_cumulative_conditions_include_current_history_and_settled(tmp_path):
    tape = tmp_path / 'tape'
    tape.mkdir()
    rc.write_json_atomic(tape / 'universe.json', [
        {'conditionId': 'CURRENT', 'slug': 'highest-temperature-in-x',
         'vol24': 600, 'policy': 'highest-temperature>=500'},
        {'conditionId': 'UNDER', 'slug': 'highest-temperature-in-x',
         'vol24': 499.99},
        {'conditionId': 'OTHER', 'slug': 'will-it-rain-in-x', 'vol24': 10000},
    ])
    (tape / 'universe_hist.jsonl').write_text(
        json.dumps({'rows': [
            {'conditionId': 'HISTORY', 'slug': 'highest-temperature-in-y',
             'vol24': 500.01},
            {'conditionId': 'CURRENT', 'slug': 'highest-temperature-in-x',
             'policy': 'highest-temperature>=500'},
            {'conditionId': 'LOW_HISTORY', 'slug': 'highest-temperature-in-y',
             'vol24': 100},
        ]}) + '\n')
    settled = tmp_path / 'settled.json'
    rc.write_json_atomic(settled, {
        'CURRENT': {'yes': True, 'no': False},
        'UNRELATED_SETTLED': {'yes': True, 'no': False},
    })

    out = rc.collect_cumulative_conditions(
        tape=tape, settled_path=settled)

    assert out == ['current', 'history']


def test_cumulative_conditions_drops_legacy_unscoped_existing_archive(tmp_path):
    tape = tmp_path / 'tape'
    tape.mkdir()
    rc.write_json_atomic(tape / 'universe.json', [{
        'conditionId': 'CURRENT', 'slug': 'highest-temperature-in-x',
        'policy': 'highest-temperature>=500',
    }])
    rc.write_json_atomic(tmp_path / 'existing.json', ['OLD_UNRELATED'])

    out = rc.collect_cumulative_conditions(
        tape=tape, settled_path=tmp_path / 'missing.json',
        existing_path=tmp_path / 'existing.json')

    assert out == ['current']


def test_cumulative_conditions_ignore_only_a_torn_final_history_line(tmp_path):
    tape = tmp_path / 'tape'
    tape.mkdir()
    rc.write_json_atomic(tape / 'universe.json', [])
    (tape / 'universe_hist.jsonl').write_text(
        json.dumps({'rows': [{
            'conditionId': 'GOOD', 'slug': 'highest-temperature-in-x',
            'policy': 'highest-temperature>=500',
        }]}) + '\n' +
        '{"rows": [{"conditionId": "TORN"}')

    assert rc.collect_cumulative_conditions(
        tape=tape, settled_path=tmp_path / 'missing.json') == ['good']


def test_manifest_catalogs_cumulative_condition_archive(tmp_path):
    tape = tmp_path / 'tape'
    lake = tmp_path / 'lake'
    tape.mkdir()
    lake.mkdir()
    rc.write_json_atomic(lake / 'conditions.json', ['C1', 'C2'])
    manifest = rc.build_manifest(
        wallets=[], sources={}, tape=tape, lake=lake)
    assert manifest['conditions_archive']['exists'] is True


def test_l2_status_health_treats_recent_period_boundary_as_incomplete(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'stopped', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 0, 'errors': [],
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'


def test_l2_status_health_ignores_confirmed_empty_startup_warning(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'empty_tokens': 2, 'bootstrapped_tokens': 3,
            'missing_fee_schedule_tokens': 0,
        'errors': [{'kind': 'startup', 'error': 'initial books incomplete'}],
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'fresh'
    assert result.get('error') is None
    assert result['empty_tokens'] == 2
    assert result['bootstrapped_tokens'] == 3


def test_l2_status_health_fails_closed_on_missing_fee_schedule(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'fee_schedule_tokens': 8, 'missing_fee_schedule_tokens': 2,
        'fee_schedule_status': 'incomplete', 'errors': [],
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert 'fee schedule missing for 2' in result['error']


def test_l2_status_health_fails_closed_on_startup_event_drops(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'missing_token_count': 0, 'missing_fee_schedule_tokens': 0,
        'startup_events_dropped': 7, 'errors': [],
        'cache_stats': {'buffer_drops': 0},
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert result['startup_events_dropped'] == 7
    assert 'startup' in result['error']


def test_l2_status_health_fails_closed_on_heartbeat_timeout(tmp_path):
    path = tmp_path / 'status.json'
    path.write_text(json.dumps({
        'status': 'running', 'registered_tokens': 2, 'ready_tokens': 2,
        'missing_token_count': 0, 'missing_fee_schedule_tokens': 0,
        'errors': [{'kind': 'heartbeat', 'error': 'heartbeat timed out'}],
    }))
    result = rc.l2_status_health(path, now=path.stat().st_mtime, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert 'heartbeat' in result['error'].lower()


def test_l2_status_health_fails_closed_on_live_connection_error(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'missing_token_count': 0, 'missing_fee_schedule_tokens': 0,
        'errors': [{'kind': 'connection', 'error': 'no close frame received or sent'}],
        'cache_stats': {'buffer_drops': 0},
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert 'connection' in result['error'].lower()


def test_l2_status_health_fails_closed_when_cache_dropped_deltas(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
            'missing_fee_schedule_tokens': 0,
        'errors': [],
        'cache_stats': {
            'buffer_pending_total': 0,
            'buffer_drops': 3,
            'buffer_token_cap_drops': 2,
            'buffer_total_cap_drops': 1,
            'max_buffered_events_total': 100_000,
        },
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert 'dropped' in result['error']
    assert result['cache_stats']['buffer_total_cap_drops'] == 1



def test_l2_status_health_keeps_timestamp_overlap_as_audit_evidence(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'missing_fee_schedule_tokens': 0,
        'errors': [],
        'cache_stats': {
            'buffer_pending_total': 0,
            'buffer_drops': 0,
            'large_server_time_regressions': 2,
            'rejected_large_server_updates': 17,
            'repair_required_tokens': 0,
            'stale_changes': 17,
        },
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'fresh'
    assert result['error'] is None
    assert result['cache_stats']['rejected_large_server_updates'] == 17


def test_l2_status_health_fails_closed_on_missing_token_count(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'missing_token_count': 2,
        'missing_fee_schedule_tokens': 0, 'errors': [],
        'cache_stats': {'buffer_drops': 0},
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert result['missing_token_count'] == 2
    assert '2 missing token' in result['error']



def test_l2_status_health_fails_closed_when_snapshot_repair_required(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'missing_fee_schedule_tokens': 0,
        'errors': [],
        'cache_stats': {
            'buffer_pending_total': 0,
            'buffer_drops': 0,
            'repair_required_tokens': 1,
        },
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert 'fresh snapshot' in result['error']


def test_terminate_processes_uses_one_shared_deadline():
    procs = [
        subprocess.Popen(
            [sys.executable, '-c', 'import time; time.sleep(10)'],
            start_new_session=True)
        for _ in range(3)
    ]
    started = time.monotonic()
    try:
        rc._terminate_processes(procs, timeout=0.3)
        elapsed = time.monotonic() - started
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2)

    assert elapsed < 2.0, elapsed
    assert all(proc.poll() is not None for proc in procs)


def test_stop_aware_sleep_is_interrupted_promptly(monkeypatch):
    import threading
    import time

    monkeypatch.setattr(rc, 'STOP', False)
    timer = threading.Timer(0.1, setattr, args=(rc, 'STOP', True))
    timer.start()
    started = time.monotonic()
    try:
        rc._sleep_until_stop(5.0)
        elapsed = time.monotonic() - started
    finally:
        timer.cancel()

    assert elapsed < 0.6, elapsed


def test_terminate_process_clamps_to_shutdown_deadline(monkeypatch):
    import time

    proc = subprocess.Popen(
        [sys.executable, '-c',
         'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(10)'],
        start_new_session=True)
    monkeypatch.setattr(rc, 'STOP', True)
    monkeypatch.setattr(rc, 'STOP_DEADLINE', time.monotonic() + 0.25)
    started = time.monotonic()
    try:
        rc._terminate_process(proc, timeout=2.0)
        elapsed = time.monotonic() - started
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)

    assert elapsed < 0.8, elapsed
    assert proc.poll() is not None


def test_task_pool_request_stop_cancels_within_shutdown_budget(monkeypatch):
    import time

    monkeypatch.setattr(rc, 'STOP', True)
    monkeypatch.setattr(rc, 'STOP_DEADLINE', time.monotonic() + 1.0)
    pool = rc._BoundedTaskPool()
    try:
        assert pool.submit(
            'probe', 'slow probe',
            [sys.executable, '-c',
             'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(10)'],
            timeout=30) is True
        started = time.monotonic()
        pool.request_stop()
        pool.close()
        elapsed = time.monotonic() - started
    finally:
        pool.close()

    assert elapsed < 1.5, elapsed


def test_l2_status_health_rejects_connection_error_without_reason(tmp_path):
    path = tmp_path / 'l2_status.json'
    rc.write_json_atomic(path, {
        'status': 'running', 'updated_at_epoch': 999,
        'registered_tokens': 10, 'ready_tokens': 10,
        'missing_fee_schedule_tokens': 0,
        'errors': [{'kind': 'connection', 'error': ''}],
    })
    result = rc.l2_status_health(path, now=1000, max_age_seconds=180)
    assert result['status'] == 'incomplete'
    assert 'connection error lacks a reason' in result['error']
