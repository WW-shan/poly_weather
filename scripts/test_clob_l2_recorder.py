from __future__ import annotations

import asyncio
import hashlib
import json
import time

import pytest

import clob_l2_recorder as l2

FEE = {'rate': 0.01, 'exponent': 1, 'takerOnly': True, 'rebateRate': 0.25}



def test_active_tokens_include_both_legs_and_skip_closed_rows(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([
        {'conditionId': 'a', 'slug': 'highest-temperature-in-a-on-november-23-2026-20c',
         'vol24': 500, 'yes': 'y1', 'no': 'n1', 'accepting': True,
         'end': '2026-11-21T00:00:00Z'},
        {'conditionId': 'b', 'slug': 'highest-temperature-in-b-on-november-23-2026-20c',
         'vol24': 500, 'yes': 'y2', 'no': 'n2', 'accepting': False,
         'end': '2026-11-21T00:00:00Z'},
    ]))

    tokens = l2.load_active_tokens(path, now=1795112000)

    assert tokens == ['n1', 'y1']


def test_active_fee_schedules_cover_both_legs(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([{
        'conditionId': 'a',
        'slug': 'highest-temperature-in-a-on-november-23-2026-20c',
        'vol24': 500, 'yes': 'y1', 'no': 'n1', 'accepting': True,
        'end': '2026-11-21T00:00:00Z', 'feesEnabled': True,
        'feeSchedule': {
            'rate': 0.01, 'exponent': 1,
            'takerOnly': True, 'rebateRate': 0.25,
        },
    }]))

    schedules = l2.load_fee_schedules(path, now=1795112000)

    assert schedules['y1']['rate'] == pytest.approx(0.01)
    assert schedules['n1']['rate'] == pytest.approx(0.01)


def test_build_shards_is_deterministic_and_bounded():
    tokens = ['b', 'a', 'c', 'd', 'e']
    assert l2.build_shards(tokens, max_assets_per_shard=2) == [
        ['a', 'b'], ['c', 'd'], ['e']]
    assert l2.build_shards([], max_assets_per_shard=2) == []


def test_build_pair_shards_keeps_both_legs_of_each_condition_together():
    markets = [
        {'conditionId': 'c-a', 'yes': 'a-yes', 'no': 'a-no'},
        {'conditionId': 'c-b', 'yes': 'b-yes', 'no': 'b-no'},
        {'conditionId': 'c-c', 'yes': 'c-yes', 'no': 'c-no'},
    ]

    shards = l2.build_pair_shards(markets, max_assets_per_shard=4)

    assert len(shards) == 2
    assert all(len(shard) <= 4 for shard in shards)
    assigned = {
        token: index for index, shard in enumerate(shards) for token in shard}
    assert assigned == {
        'a-yes': 0, 'a-no': 0,
        'b-yes': 0, 'b-no': 0,
        'c-yes': 1, 'c-no': 1,
    }
    assert [token for shard in shards for token in shard] == sorted(assigned)


def test_session_manifests_content_address_repeated_universe(tmp_path):
    tokens = [f'token-{index:04d}' for index in range(120)]
    shards = l2.build_shards(tokens, max_assets_per_shard=50)
    universe_raw = json.dumps([
        {'conditionId': f'c-{index}', 'yes': token, 'no': f'no-{token}',
         'accepting': True}
        for index, token in enumerate(tokens)
    ], sort_keys=True).encode()

    first = l2.write_session_manifest(
        tmp_path, session_id='session-a', tokens=tokens, shards=shards,
        max_assets_per_shard=50, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': 900.0},
        created_at=1000.0)
    second = l2.write_session_manifest(
        tmp_path, session_id='session-b', tokens=tokens, shards=shards,
        max_assets_per_shard=50, universe_raw=universe_raw,
        universe_metadata={'exists': True}, created_at=2000.0)

    first_manifest = json.loads((tmp_path / first['path']).read_text())
    second_manifest = json.loads((tmp_path / second['path']).read_text())
    assert first_manifest['schema'] == 'poly_weather.clob_l2_session_manifest_v2'
    assert 'tokens' not in first_manifest
    assert 'shards' not in first_manifest
    assert first_manifest['token_universe'] == second_manifest['token_universe']
    assert (first_manifest['universe_snapshot']
            == second_manifest['universe_snapshot'])
    assert first_manifest['shard_ranges'] == [[0, 50], [50, 100], [100, 120]]
    assert first_manifest['universe_age_seconds'] == 100.0
    assert first_manifest['universe_max_age_seconds'] == 3600.0
    assert first_manifest['universe_fresh'] is True
    assert len(list((tmp_path / 'session_manifests' / 'token_sets').iterdir())) == 1
    assert len(list((tmp_path / 'session_manifests' / 'universe_snapshots').iterdir())) == 1
    assert (tmp_path / first['path']).stat().st_size < 5000
    assert (tmp_path / second['path']).stat().st_size < 5000
    token_ref = first_manifest['token_universe']
    token_set = json.loads((tmp_path / token_ref['path']).read_text())
    assert token_set['tokens'] == tokens
    assert token_ref['sha256'] == hashlib.sha256(
        (tmp_path / token_ref['path']).read_bytes()).hexdigest()


def test_session_manifest_is_also_stored_by_digest(tmp_path):
    tokens = ['token-a']
    shards = [tokens]
    result = l2.write_session_manifest(
        tmp_path, session_id='session-a', tokens=tokens, shards=shards,
        max_assets_per_shard=100, created_at=1000.0)

    top_level = tmp_path / result['path']
    by_digest = (
        tmp_path / 'session_manifests' / 'manifests' /
        f"{result['sha256']}.json")

    assert by_digest.read_bytes() == top_level.read_bytes()
    top_level.unlink()
    assert by_digest.read_bytes() == json.dumps(
        json.loads(by_digest.read_text()), sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode() + b'\n'


def test_session_manifest_v3_persists_exact_pair_shard_membership(tmp_path):
    markets = [
        {'conditionId': 'c-a', 'yes': 'a-yes', 'no': 'a-no'},
        {'conditionId': 'c-b', 'yes': 'b-yes', 'no': 'b-no'},
        {'conditionId': 'c-c', 'yes': 'c-yes', 'no': 'c-no'},
    ]
    shards = l2.build_pair_shards(markets, max_assets_per_shard=4)
    tokens = sorted(token for shard in shards for token in shard)
    # Force a layout that is not representable by contiguous sorted ranges.
    shards = [[shards[0][0], shards[0][2]], [shards[0][1], shards[0][3]], shards[1]]

    ref = l2.write_session_manifest(
        tmp_path, session_id='pairs', tokens=tokens, shards=shards,
        max_assets_per_shard=4,
        universe_metadata={'exists': True, 'mtime_epoch': 990.0},
        created_at=1000.0)
    manifest = json.loads((tmp_path / ref['path']).read_text())

    assert manifest['schema'] == 'poly_weather.clob_l2_session_manifest_v3'
    assert manifest['shard_ranges'] == [[0, 2], [2, 4], [4, len(tokens)]]
    shard_ref = manifest['shard_membership']
    assert shard_ref['sha256'] == hashlib.sha256(
        (tmp_path / shard_ref['path']).read_bytes()).hexdigest()
    membership = json.loads((tmp_path / shard_ref['path']).read_text())
    assert membership == {
        'schema': 'poly_weather.clob_l2_shard_membership_v1',
        'shards': [['a-no', 'b-no'], ['a-yes', 'b-yes'], ['c-no', 'c-yes']],
    }


def test_session_manifest_marks_stale_universe(tmp_path):
    manifest_ref = l2.write_session_manifest(
        tmp_path, session_id='stale', tokens=['token'], shards=[['token']],
        max_assets_per_shard=10,
        universe_metadata={'exists': True, 'mtime_epoch': 1_000.0},
        created_at=4_700.0)
    manifest = json.loads((tmp_path / manifest_ref['path']).read_text())
    assert manifest['universe_age_seconds'] == 3_700.0
    assert manifest['universe_max_age_seconds'] == 3_600.0
    assert manifest['universe_fresh'] is False


def test_jsonl_event_sink_keeps_one_session_file_across_midnight(tmp_path):
    clock = {'value': 1795112000.0}
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: clock['value'],
                             fsync_every=10_000)
    common = {'schema': 'x', 'session_id': 'session-a'}
    sink({**common, 'event': {'event_type': 'book'}})
    clock['value'] += 86400
    sink({**common, 'event': {'event_type': 'price_change'}})
    sink.close()

    files = sorted(tmp_path.glob('events_*.jsonl'))
    assert len(files) == 1
    rows = [json.loads(line) for line in files[0].read_text().splitlines()]
    assert len(rows) == 2
    assert [row['written_ts'] for row in rows] == [1795112000.0, 1795198400.0]
    assert sink.events == 2


def test_jsonl_event_sink_never_mixes_sessions_in_one_file(tmp_path):
    clock = {'value': 1795112000.0}
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: clock['value'],
                             fsync_every=10_000)
    sink({'schema': 'x', 'session_id': 'session-a',
          'event': {'event_type': 'book'}})
    clock['value'] += 60
    sink({'schema': 'x', 'session_id': 'session-b',
          'event': {'event_type': 'book'}})
    sink.close()

    files = sorted(tmp_path.glob('events_*.jsonl'))
    assert len(files) == 2
    by_session = {}
    for path in files:
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        assert len(rows) == 1
        by_session[rows[0]['session_id']] = path.name
    assert set(by_session) == {'session-a', 'session-b'}
    assert by_session['session-a'] != by_session['session-b']


def test_status_tape_fields_separate_session_and_process_history():
    class Sink:
        events = 17
        files = {
            'events_20261124_old-session.jsonl',
            'events_20261124_current-session.jsonl',
        }

    fields = l2._status_tape_fields(
        Sink(), session_id='current-session', session_start_events=10)

    assert fields == {
        'events_written': 7,
        'files': ['events_20261124_current-session.jsonl'],
        'process_events_written': 17,
        'process_files': [
            'events_20261124_current-session.jsonl',
            'events_20261124_old-session.jsonl',
        ],
    }


def test_confirmed_empty_books_are_separate_from_missing_live_books():
    import asyncio

    class Response:
        def __init__(self, rows):
            self.rows = rows
        def raise_for_status(self):
            return None
        def json(self):
            return self.rows

    async def fake_post(url, *, json, timeout):
        ids = [row['token_id'] for row in json]
        if len(ids) == 2:
            return Response([])
        if ids == ['empty']:
            return Response([])
        if ids == ['live']:
            return Response([{
                'asset_id': 'live',
                'timestamp': '1700000000000',
                'hash': 'a' * 40,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [],
            }])
        raise AssertionError(ids)

    empty, live = asyncio.run(l2.confirm_empty_books(
        ['empty', 'live'], post=fake_post, batch_size=2))
    assert empty == {'empty'}
    assert live == {'live'}


def test_fetch_missing_books_preserves_full_rows_and_omissions():
    import asyncio

    class Response:
        def __init__(self, rows):
            self.rows = rows
        def raise_for_status(self):
            return None
        def json(self):
            return self.rows

    live_row = {
        'asset_id': 'live',
        'timestamp': '1700000000000',
        'hash': 'b' * 40,
        'bids': [{'price': '0.4', 'size': '1'}],
        'asks': [{'price': '0.5', 'size': '2'}],
    }

    async def fake_post(url, *, json, timeout):
        ids = [row['token_id'] for row in json]
        if len(ids) == 2:
            return Response([])
        if ids == ['empty']:
            return Response([])
        if ids == ['live']:
            return Response([live_row])
        raise AssertionError(ids)

    confirmed, unavailable = asyncio.run(l2.fetch_missing_books(
        ['empty', 'live'], post=fake_post, batch_size=2))
    assert confirmed == {'empty': None, 'live': live_row}
    assert unavailable == set()


def test_fetch_missing_books_rejects_full_rows_without_provenance():
    import asyncio

    class Response:
        def raise_for_status(self):
            return None
        def json(self):
            return [{
                'asset_id': 'live',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [],
            }]

    async def fake_post(url, *, json, timeout):
        return Response()

    confirmed, unavailable = asyncio.run(l2.fetch_missing_books(
        ['live'], post=fake_post, batch_size=1))
    assert confirmed == {}
    assert unavailable == {'live'}

def test_bounded_bootstrap_batch_failure_does_not_fan_out_per_token():
    import asyncio

    calls = []

    class FailedResponse:
        def raise_for_status(self):
            raise RuntimeError('451')

    async def fake_post(url, *, json, timeout):
        calls.append([row['token_id'] for row in json])
        return FailedResponse()

    confirmed, unavailable, skipped = asyncio.run(
        l2.fetch_missing_books_bounded(
            ['a', 'b', 'c'], post=fake_post, batch_size=3,
            max_requests=512))

    assert calls == [['a', 'b', 'c']]
    assert confirmed == {}
    assert unavailable == {'a', 'b', 'c'}
    assert skipped == set()


def test_bounded_bootstrap_respects_request_budget():
    import asyncio

    calls = []

    class EmptyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return []

    async def fake_post(url, *, json, timeout):
        calls.append([row['token_id'] for row in json])
        return EmptyResponse()

    confirmed, unavailable, skipped = asyncio.run(
        l2.fetch_missing_books_bounded(
            ['a', 'b', 'c', 'd', 'e'], post=fake_post, batch_size=5,
            max_requests=2))

    assert calls == [['a', 'b', 'c', 'd', 'e']]
    assert confirmed == {}
    assert unavailable == {'a', 'b', 'c', 'd', 'e'}
    assert skipped == {'a', 'b', 'c', 'd', 'e'}



def test_empty_book_events_make_cache_ready_with_explicit_provenance(tmp_path):
    cache = l2.BookCache()
    cache.register_tokens(['a'], shard=0, generation=1)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    l2.apply_rest_books(
        cache, {'a': 0}, {'a': None}, sink, now=1000.0,
        tick_by_token={'a': 0.001}, session_id='session-a')

    assert cache.ready_tokens() == ['a']
    row = json.loads(next(tmp_path.glob('events_20261119_*.jsonl')).read_text())
    assert row['session_id'] == 'session-a'
    assert row['event']['event_type'] == 'book_empty'
    assert row['event']['asset_id'] == 'a'
    assert row['event']['synthetic'] is True
    assert row['event']['proof'] == 'rest_omitted_empty_confirmation'
    sink.close()


def test_rest_full_book_bootstraps_cache_and_applies_buffered_delta(tmp_path):
    cache = l2.BookCache()
    cache.register_tokens(['a'], shard=0, generation=1)
    cache.apply_price_change({
        'timestamp': '1700000001000',
        'price_changes': [{
            'asset_id': 'a', 'price': '0.5', 'size': '8', 'side': 'SELL',
        }],
    }, shard=0, generation=1, received_ts=900.0)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    row = {
        'asset_id': 'a',
        'market': '0x' + 'ab' * 32,
        'timestamp': '1700000000000',
        'hash': 'c' * 40,
        'tick_size': '0.01',
        'min_order_size': '5',
        'bids': [{'price': '0.4', 'size': '1'}],
        'asks': [{'price': '0.5', 'size': '7'}],
    }

    l2.apply_rest_books(
        cache, {'a': 0}, {'a': row}, sink, now=1000.0,
        tick_by_token={'a': 0.001}, session_id='session-a')

    snap = cache.snapshot('a')
    assert snap['ready'] is True
    assert snap['book_hash'] == 'c' * 40
    assert snap['synthetic'] is True
    assert snap['proof'] == 'rest_initial_book'
    assert snap['asks'][0] == {'price': '0.5', 'size': '8'}
    event_row = json.loads(next(tmp_path.glob('events_20261119_*.jsonl')).read_text())
    assert event_row['session_id'] == 'session-a'
    assert event_row['event']['event_type'] == 'book'
    assert event_row['event']['synthetic'] is True
    assert event_row['event']['proof'] == 'rest_initial_book'
    assert event_row['event']['hash'] == 'c' * 40
    sink.close()

    cache.invalidate_shard(0, reason='socket closed')
    invalidated = cache.snapshot('a')
    assert invalidated['synthetic'] is False
    assert invalidated['proof'] is None


def test_rest_stale_snapshot_keeps_newer_ws_book_without_fatal_rejection(tmp_path):
    cache = l2.BookCache()
    cache.register_tokens(['a'], shard=0, generation=1)
    cache.apply_book({
        'asset_id': 'a',
        'market': '0x' + 'ab' * 32,
        'timestamp': '1700000002000',
        'hash': 'd' * 40,
        'tick_size': '0.01',
        'min_order_size': '5',
        'bids': [{'price': '0.40', 'size': '9'}],
        'asks': [{'price': '0.51', 'size': '7'}],
    }, shard=0, generation=1, received_ts=1000.0)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    stale_rest = {
        'asset_id': 'a',
        'market': '0x' + 'ab' * 32,
        'timestamp': '1700000000000',
        'hash': 'c' * 40,
        'tick_size': '0.01',
        'min_order_size': '5',
        'bids': [{'price': '0.39', 'size': '1'}],
        'asks': [{'price': '0.52', 'size': '1'}],
    }

    counts = l2.apply_rest_books(
        cache, {'a': 0}, {'a': stale_rest}, sink, now=1001.0,
        tick_by_token={'a': 0.001}, session_id='session-a')

    snap = cache.snapshot('a')
    assert counts == {'full_books': 0, 'empty_books': 0, 'stale_books': 1}
    assert snap['ready'] is True
    assert snap['book_timestamp_ms'] == 1700000002000
    assert snap['bids'] == [{'price': '0.4', 'size': '9'}]
    assert snap['asks'] == [{'price': '0.51', 'size': '7'}]
    assert cache.stats()['stale_changes'] == 0
    assert not list(tmp_path.glob('events_*.jsonl'))
    sink.close()


def test_rest_snapshot_older_than_applied_delta_is_skipped_before_cache_anomaly(
        tmp_path):
    cache = l2.BookCache()
    cache.register_tokens(['a'], shard=0, generation=1)
    cache.apply_book({
        'asset_id': 'a',
        'market': '0x' + 'ab' * 32,
        'timestamp': '1700000001000',
        'hash': 'd' * 40,
        'tick_size': '0.01',
        'min_order_size': '5',
        'bids': [{'price': '0.40', 'size': '9'}],
        'asks': [{'price': '0.50', 'size': '7'}],
    }, shard=0, generation=1, received_ts=10.0)
    cache.apply_price_change({
        'timestamp': '1700000002000',
        'price_changes': [{
            'asset_id': 'a', 'price': '0.50', 'size': '9', 'side': 'SELL',
        }],
    }, shard=0, generation=1, received_ts=11.0)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    stale_rest = {
        'asset_id': 'a',
        'market': '0x' + 'ab' * 32,
        'timestamp': '1700000001500',
        'hash': 'c' * 40,
        'tick_size': '0.01',
        'min_order_size': '5',
        'bids': [{'price': '0.39', 'size': '1'}],
        'asks': [{'price': '0.51', 'size': '1'}],
    }

    counts = l2.apply_rest_books(
        cache, {'a': 0}, {'a': stale_rest}, sink, now=12.0,
        tick_by_token={'a': 0.001}, session_id='session-a')

    snap = cache.snapshot('a')
    assert counts == {'full_books': 0, 'empty_books': 0, 'stale_books': 1}
    assert snap['ready'] is True
    assert snap['asks'] == [{'price': '0.5', 'size': '9'}]
    assert cache.stats()['stale_changes'] == 0
    assert cache.stats()['server_time_regressions'] == 0
    assert not list(tmp_path.glob('events_*.jsonl'))
    sink.close()


def test_cli_uses_pm_proxy_by_default(monkeypatch):
    monkeypatch.setenv('PM_PROXY', 'socks5h://127.0.0.1:10808')
    args = l2.parse_args([])
    assert args.proxy == 'socks5h://127.0.0.1:10808'


def test_cache_health_status_treats_stale_rejection_as_audit_evidence():
    cache = l2.BookCache()
    cache.register_tokens(['token'], shard=0, generation=1)
    cache.apply_book({
        'asset_id': 'token', 'timestamp': '1700000001000',
        'bids': [{'price': '0.4', 'size': '1'}],
        'asks': [{'price': '0.5', 'size': '1'}],
    }, shard=0, generation=1, received_ts=10.0)
    cache.apply_price_change({
        'timestamp': '1700000000000',
        'price_changes': [{
            'asset_id': 'token', 'price': '0.5', 'size': '2', 'side': 'SELL',
        }],
    }, shard=0, generation=1, received_ts=9.0)

    # Receive-order violations are retained as audit evidence, but they do
    # not invalidate the current usable book.
    assert cache.stats()['stale_changes'] == 1
    assert cache.stats()['repair_required_tokens'] == 0
    assert l2._cache_health_status(cache, 1) == 'running'


def test_cache_health_status_degrades_after_capacity_drop():
    cache = l2.BookCache(
        max_buffered_events_per_token=10,
        max_buffered_events_total=1,
    )
    cache.register_tokens(['token'], shard=0, generation=1)
    for offset in (1, 2):
        cache.apply_price_change({
            'timestamp': str(1_700_000_000_000 + offset),
            'price_changes': [{
                'asset_id': 'token',
                'price': '0.5',
                'size': '1',
                'side': 'SELL',
            }],
        }, shard=0, generation=1, received_ts=float(offset))
    cache.apply_book({
        'asset_id': 'token',
        'timestamp': '1700000000000',
        'bids': [{'price': '0.4', 'size': '1'}],
        'asks': [{'price': '0.5', 'size': '1'}],
    }, shard=0, generation=1, received_ts=10.0)

    assert cache.ready_tokens() == ['token']
    assert l2._cache_health_status(cache, 1) == 'degraded'


def test_run_period_writes_explicit_start_and_stop_boundaries(tmp_path, monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            self.sink({
                'schema': 'poly_weather.clob_market_event_v1',
                'received_ts': 1000.0, 'shard': 0, 'generation': 1,
                'session_id': self.session_id,
                'event': {'event_type': 'book', 'asset_id': token},
            })
            return {'shards': [], 'ready_tokens': 1, 'errors': []}

        def health(self):
            return {'shards': [], 'ready_tokens': 1, 'errors': [],
                    'event_types': {'book': 1}}

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FakeStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    boundaries = [(row.get('boundary'), row.get('session_id')) for row in rows
                  if row.get('boundary')]
    assert [item[0] for item in boundaries] == ['start', 'stop']
    assert len({item[1] for item in boundaries}) == 1
    assert boundaries[0][1]
    assert all(row.get('session_id') == boundaries[0][1]
               for row in rows if row.get('event'))
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['session_confirmed'] is True
    # This fixture has no fresh universe metadata, so the session must remain
    # closed but incomplete; the boundary lifecycle itself is what is tested.
    assert status['session_complete'] is False
    assert status['status'] == 'stopped'
    assert status.get('error') is None
    assert status['cache_stats']['buffer_pending_total'] == 0
    assert status['cache_stats']['max_buffered_events_total'] == 100_000
    assert status['stream_config'] == {
        'heartbeat_interval': None,
        'heartbeat_timeout': None,
        'connect_timeout': None,
        'max_concurrent_connects': None,
        'replicas_per_shard': 1,
        'replica_reorder_ms': 5000.0,
        'replica_barrier_stall_ms': None,
        'merge_order_scope': None,
    }
    assert status['shard_health'] == []




def test_period_deadline_starts_at_confirmed_session_boundary(
        tmp_path, monkeypatch):
    import asyncio

    class DelayedStartStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            await asyncio.sleep(0.12)
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=time.time())
            return self.health()

        def health(self):
            return {
                'shards': [], 'ready_tokens': 1, 'errors': [],
                'event_types': {'book': 1},
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', DelayedStartStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: time.time())
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.2, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}))
    sink.close()
    boundaries = []
    for path in sorted(tmp_path.glob('events_*.jsonl')):
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if row.get('boundary') in {'start', 'stop'}:
                boundaries.append(row)
    assert [row['boundary'] for row in boundaries] == ['start', 'stop']
    duration = float(boundaries[1]['received_ts']) - float(
        boundaries[0]['received_ts'])
    assert duration >= 0.18
    assert duration < 0.35

def test_run_period_aborts_when_stream_reports_a_fatal_merge_failure(
        tmp_path, monkeypatch):
    import asyncio

    class FatalMergeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.fatal_error = None

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'hash': 'a' * 40,
                'tick_size': '0.01',
                'min_order_size': '5',
            }, shard=0, generation=1, received_ts=1000.0)
            asyncio.get_running_loop().call_later(0.02, self._fail)
            return self.health()

        def _fail(self):
            self.fatal_error = {
                'kind': 'merge',
                'error': 'unique lane event is older than watermark',
            }

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': 1,
                'errors': [],
                'event_types': {'book': 1},
                'gaps': 0,
                'reconnects': 0,
                'parse_errors': 0,
                'cache_rejections': 0,
                'persistence_errors': 0,
                'fatal_error': self.fatal_error,
                'status': 'failed' if self.fatal_error else 'running',
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FatalMergeStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(RuntimeError, match='L2 stream merge failed'):
        asyncio.run(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=2.0, max_assets_per_shard=10,
            ready_timeout=1.0, fee_schedules={'token': FEE}))
    sink.close()
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['status'] == 'error'
    assert status['session_complete'] is False
    assert 'L2 stream merge failed' in status['error']


def test_run_period_uses_pair_preserving_shards(tmp_path, monkeypatch):
    import asyncio

    seen = {}

    class PairStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            seen['shards'] = [list(shard) for shard in shards]

        async def start(self, wait_for_ready=True):
            raise RuntimeError('stop after shard construction')

        def health(self):
            return {'shards': [{'connected': False} for _ in self.shards],
                    'ready_tokens': 0, 'errors': []}

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', PairStream)
    markets = [
        {'conditionId': 'c-a', 'yes': 'a-yes', 'no': 'a-no'},
        {'conditionId': 'c-b', 'yes': 'b-yes', 'no': 'b-no'},
        {'conditionId': 'c-c', 'yes': 'c-yes', 'no': 'c-no'},
    ]
    tokens = sorted(token for row in markets for token in (row['yes'], row['no']))
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(RuntimeError, match='stop after shard construction'):
        asyncio.run(l2.run_period(
            tokens, markets=markets, sink=sink,
            status_path=tmp_path / 'status.json', period_seconds=0.01,
            max_assets_per_shard=4, ready_timeout=1.0,
            fee_schedules={token: FEE for token in tokens}))
    sink.close()

    assert seen['shards'] == l2.build_pair_shards(
        markets, max_assets_per_shard=4)
    assigned = {token: i for i, shard in enumerate(seen['shards'])
                for token in shard}
    assert assigned['a-yes'] == assigned['a-no'] == 0
    assert assigned['b-yes'] == assigned['b-no'] == 0
    assert assigned['c-yes'] == assigned['c-no'] == 1


def test_stop_boundary_is_written_before_slow_stream_cleanup(tmp_path, monkeypatch):
    import asyncio

    order = []

    class SlowStopStream:
        def __new__(cls, *args, **kwargs):
            return super().__new__(cls)

        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
            }, shard=0, generation=1, received_ts=1000.0)
            return {'shards': [{'connected': True}], 'ready_tokens': 1,
                    'errors': [], 'event_types': {}}

        def health(self):
            return {'shards': [{'connected': True}], 'ready_tokens': 1,
                    'errors': [], 'event_types': {}}

        async def stop(self):
            order.append('stop-enter')
            await asyncio.sleep(10)
            order.append('stop-exit')
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', SlowStopStream)
    monkeypatch.setattr(l2, 'STOP', True)
    monkeypatch.setattr(l2, 'SHUTDOWN_DEADLINE', __import__('time').monotonic() + 0.1)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)

    async def scenario():
        return await asyncio.wait_for(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
            fee_schedules={'token': FEE}), timeout=1.0)

    asyncio.run(scenario())
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert [row.get('boundary') for row in rows if row.get('boundary')] == [
        'start', 'stop']
    assert order and order[0] == 'stop-enter'


def test_run_period_sigterm_deadline_still_writes_stop_boundary(tmp_path, monkeypatch):
    import asyncio

    class HangingStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens([self.shards[0][0]], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': self.shards[0][0],
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
            }, shard=0, generation=1, received_ts=1000.0)
            return {'shards': [{'connected': True}], 'ready_tokens': 1,
                    'errors': [], 'event_types': {}}

        def health(self):
            return {'shards': [{'connected': True}], 'ready_tokens': 1,
                    'errors': [], 'event_types': {}}

        async def stop(self):
            await asyncio.sleep(10)
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', HangingStream)
    monkeypatch.setattr(l2, 'STOP', False)
    monkeypatch.setattr(l2, 'SHUTDOWN_DEADLINE', None)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    original_sleep = asyncio.sleep

    async def fast_sleep(seconds, *args, **kwargs):
        return await original_sleep(min(float(seconds), 0.01))

    monkeypatch.setattr(l2.asyncio, 'sleep', fast_sleep)
    async def trigger_stop():
        await original_sleep(0.02)
        l2._stop(signal.SIGTERM, None)

    import signal

    async def scenario():
        task = asyncio.create_task(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=60, max_assets_per_shard=10, ready_timeout=1.0,
            fee_schedules={'token': FEE}))
        await trigger_stop()
        return await asyncio.wait_for(task, timeout=2.0)

    asyncio.run(scenario())
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert [row.get('boundary') for row in rows if row.get('boundary')] == [
        'start', 'stop']


def test_run_period_status_events_never_create_daily_file(tmp_path, monkeypatch):
    """Status rows emitted during startup must stay in the session file."""
    import asyncio

    class StatusStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.status_sink = kwargs['status_sink']

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            # This happens before confirm_session(), so it is buffered and then
            # replayed after the start boundary.
            self.status_sink({
                'event': 'connected', 'shard': 0, 'generation': 1,
                'received_ts': 1000.0,
            })
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'errors': [], 'event_types': {'book': 1},
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'persistence_errors': 0,
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', StatusStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}))
    sink.close()

    files = sorted(tmp_path.glob('events_*.jsonl'))
    assert len(files) == 1
    assert '1795112000' not in files[0].name
    rows = [json.loads(line) for line in files[0].read_text().splitlines()]
    assert rows
    assert all(row.get('session_id') for row in rows)
    assert any(row.get('status_event', {}).get('event') == 'connected'
               for row in rows)


def test_run_period_buffers_startup_market_event_until_start_boundary(
        tmp_path, monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            # A live websocket can deliver the initial dump before start()
            # returns.  That event must be retained and ordered after the
            # session start boundary.
            self.sink({
                'schema': 'poly_weather.clob_market_event_v1',
                'received_ts': 1000.0, 'shard': 0, 'generation': 1,
                'session_id': self.session_id,
                'event': {'event_type': 'book', 'asset_id': token,
                          'timestamp': '1700000000000',
                          'bids': [{'price': '0.4', 'size': '1'}],
                          'asks': [{'price': '0.5', 'size': '1'}]},
            })
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'errors': [], 'event_types': {'book': 1},
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'persistence_errors': 0,
            }

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'errors': [], 'event_types': {'book': 1},
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'persistence_errors': 0,
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FakeStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert [row.get('boundary') for row in rows if row.get('boundary')] == [
        'start', 'stop']
    first = rows[0]
    assert first['boundary'] == 'start'
    book_rows = [row for row in rows if (row.get('event') or {}).get(
        'event_type') == 'book']
    assert len(book_rows) == 1
    assert rows.index(book_rows[0]) > rows.index(first)
    assert book_rows[0]['session_id'] == first['session_id']


def test_run_period_spools_all_startup_market_events_without_silent_drops(
        tmp_path, monkeypatch):
    import asyncio

    class ManyStartupStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            for offset in range(1001):
                self.sink({
                    'schema': 'poly_weather.clob_market_event_v1',
                    'received_ts': 1000.0 + offset / 1000.0,
                    'shard': 0, 'generation': 1,
                    'session_id': self.session_id,
                    'event': {
                        'event_type': 'last_trade_price',
                        'asset_id': token,
                        'timestamp': str(1700000000000 + offset),
                    },
                })
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'errors': [], 'event_types': {'last_trade_price': 1001},
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'persistence_errors': 0,
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', ManyStartupStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    market = [row for row in rows
              if (row.get('event') or {}).get('event_type') == 'last_trade_price']
    assert len(market) == 1001
    status = json.loads((tmp_path / 'status.json').read_text())
    assert not status.get('startup_events_dropped')
    assert status['startup_events_spooled'] == 1001


def test_run_period_connect_failure_does_not_create_session_boundary(
        tmp_path, monkeypatch):
    import asyncio

    class FailedStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.session_id = kwargs.get('session_id')
            self.status_sink = kwargs.get('status_sink')

        async def start(self, wait_for_ready=True):
            if self.status_sink:
                self.status_sink({
                    'event': 'disconnected', 'shard': 0, 'generation': 1,
                    'received_ts': 1000.0,
                    'reason': 'connection reset',
                })
            return {
                'shards': [{'connected': False}],
                'ready_tokens': 0,
                'errors': [{'kind': 'connection', 'error': 'reset'}],
            }

        def health(self):
            return {
                'shards': [{'connected': False}],
                'ready_tokens': 0,
                'errors': [{'kind': 'connection', 'error': 'reset'}],
                'event_types': {},
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FailedStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(RuntimeError, match='failed to connect'):
        asyncio.run(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
            fee_schedules={'token': FEE}))
    sink.close()

    assert list(tmp_path.glob('events_*.jsonl')) == []
    assert list((tmp_path / 'session_manifests').glob('*.json')) == []
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['status'] == 'error'
    assert status['ready_tokens'] == 0
    assert status['session_confirmed'] is False
    assert status.get('manifest_path') is None
    assert status['error'] == 'RuntimeError: L2 stream failed to connect'


def test_run_period_bootstraps_missing_live_rest_book(tmp_path, monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'errors': [],
                'event_types': {},
            }

        async def stop(self):
            return self.health()

    async def old_confirm(*args, **kwargs):
        return set(), {'token'}

    async def fake_fetch(*args, **kwargs):
        return {'token': {
            'asset_id': 'token',
            'timestamp': '1700000000000',
            'hash': 'd' * 40,
            'tick_size': '0.01',
            'min_order_size': '5',
            'bids': [{'price': '0.4', 'size': '1'}],
            'asks': [{'price': '0.5', 'size': '2'}],
        }}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FakeStream)
    monkeypatch.setattr(l2, 'confirm_empty_books', old_confirm)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)

    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}))
    sink.close()

    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['ready_tokens'] == 1
    assert status['bootstrapped_tokens'] == 1
    assert status['status'] == 'stopped'
    rows = [json.loads(line) for line in
            next(tmp_path.glob('events_20261119_*.jsonl')).read_text().splitlines()]
    synthetic = [row for row in rows
                 if (row.get('event') or {}).get('proof') == 'rest_initial_book']
    assert len(synthetic) == 1
    assert synthetic[0]['session_id'] == status['session_id']


def test_run_period_status_records_fee_schedule_coverage(tmp_path, monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.kwargs = kwargs

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(
                self.shards[0], shard=0, generation=1,
                fee_schedules=self.kwargs.get('fee_schedules'))
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': 1,
                'errors': [],
                'event_types': {},
            }

        async def stop(self):
            return self.health()

    async def fake_fetch(*args, **kwargs):
        return {'token': {
            'asset_id': 'token',
            'timestamp': '1700000000000',
            'hash': 'd' * 40,
            'tick_size': '0.01',
            'min_order_size': '5',
            'bids': [{'price': '0.4', 'size': '1'}],
            'asks': [{'price': '0.5', 'size': '2'}],
        }}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FakeStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': {
            'rate': 0.01, 'exponent': 1,
            'takerOnly': True, 'rebateRate': 0.25,
        }}))
    sink.close()
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['fee_schedule_tokens'] == 1
    assert status['missing_fee_schedule_tokens'] == 0
    assert status['fee_schedule_status'] == 'complete'


def test_run_period_reconnect_with_recovered_books_is_not_session_complete(
        tmp_path, monkeypatch):
    import asyncio

    class RecoveredStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self, *, connected=False):
            return {
                'running': False,
                'shards': [{'connected': connected} for _ in self.shards],
                'messages': 2,
                'bytes': 512,
                'event_types': {'book': 2},
                'parse_errors': 0,
                'cache_rejections': 0,
                'connections': 2,
                'reconnects': 1,
                'gaps': 1,
                'persistence_errors': 0,
                'last_received_ts': 1795111999.0,
                'ready_tokens': 1,
                'registered_tokens': 1,
                'cache': self.cache.stats(),
                'errors': [],
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=2)
            self.cache.apply_book({
                'asset_id': 'token',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=2, received_ts=1795111999.0)
            return self.health(connected=True)

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RecoveredStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    universe_mtime = time.time() - 1.0
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE},
        universe_raw=universe_raw,
        universe_metadata={
            'exists': True,
            'mtime_epoch': universe_mtime,
        }))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert stop['ready_tokens'] == 1
    assert stop['universe_fresh'] is True
    assert stop['session_complete'] is False


def test_run_period_stop_boundary_persists_full_stream_health(
        tmp_path, monkeypatch):
    import asyncio

    class CleanStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self, *, connected=False):
            return {
                'running': False,
                'shards': [{'connected': connected} for _ in self.shards],
                'messages': 7,
                'bytes': 2048,
                'event_types': {'book': 1, 'price_change': 6},
                'parse_errors': 0,
                'cache_rejections': 0,
                'connections': 1,
                'reconnects': 0,
                'gaps': 0,
                'heartbeats_sent': 1,
                'pongs_received': 1,
                'persistence_errors': 0,
                'last_received_ts': 1795111999.0,
                'ready_tokens': 1,
                'registered_tokens': 1,
                'cache': self.cache.stats(),
                'errors': [],
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1795111999.0)
            return self.health(connected=True)

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', CleanStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': {
            'rate': 0.01, 'exponent': 1,
            'takerOnly': True, 'rebateRate': 0.25,
        }},
        universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['registered_tokens'] == 1
    assert stop['session_complete'] is True
    assert stop['health']['gaps'] == 0
    assert stop['health']['reconnects'] == 0
    assert stop['health']['messages'] == 7
    assert stop['health']['event_types'] == {'book': 1, 'price_change': 6}


def test_run_period_persists_manifest_for_registered_token_universe(
        tmp_path, monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            for shard, tokens in enumerate(self.shards):
                self.cache.register_tokens(tokens, shard=shard, generation=1)
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': 0,
                'errors': [],
            }

        def health(self):
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'reconnects': 0,
                'parse_errors': 0,
                'cache_rejections': 0,
                'persistence_errors': 0,
                'errors': [],
                'event_types': {},
            }

        async def stop(self):
            return self.health()

    async def fake_fetch(tokens, **kwargs):
        return {token: None for token in tokens}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FakeStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token-a', 'no': 'token-c',
         'accepting': False},
        {'conditionId': 'b', 'yes': 'token-b', 'no': 'token-d',
         'accepting': False},
    ], sort_keys=True).encode()
    universe_meta = {
        'path': 'data/tape/universe.json',
        'exists': True,
        'sha256': hashlib.sha256(universe_raw).hexdigest(),
        'size': len(universe_raw),
        'mtime_epoch': time.time(),
    }
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token-b', 'token-a'], sink=sink,
        status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=1, ready_timeout=1.0,
        tick_by_token={'token-a': 0.001, 'token-b': 0.002},
        fee_schedules={token: {
            'rate': 0.01, 'exponent': 1,
            'takerOnly': True, 'rebateRate': 0.25,
        } for token in ('token-a', 'token-b')},
        universe_raw=universe_raw, universe_metadata=universe_meta))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    start = next(row for row in rows if row.get('boundary') == 'start')
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert start['registered_tokens'] == 2
    assert start['shard_count'] == 2
    manifest_path = tmp_path / start['manifest_path']
    assert hashlib.sha256(manifest_path.read_bytes()).hexdigest() == start['manifest_sha256']
    manifest = json.loads(manifest_path.read_text())
    assert manifest['schema'] == 'poly_weather.clob_l2_session_manifest_v2'
    assert 'tokens' not in manifest
    assert 'shards' not in manifest
    token_set = json.loads((tmp_path / manifest['token_universe']['path']).read_text())
    assert token_set['tokens'] == ['token-a', 'token-b']
    assert manifest['token_count'] == 2
    assert manifest['shard_count'] == 2
    assert manifest['shard_ranges'] == [[0, 1], [1, 2]]
    snapshot = manifest['universe_snapshot']
    snapshot_path = tmp_path / snapshot['path']
    assert snapshot_path.read_bytes() == universe_raw
    assert hashlib.sha256(snapshot_path.read_bytes()).hexdigest() == snapshot['sha256']
    assert stop['registered_tokens'] == 2
    assert stop['ready_tokens'] == 2
    assert stop['missing_token_count'] == 0
    assert stop['missing_tokens_sample'] == []
    assert stop['session_complete'] is True
    assert stop['manifest_sha256'] == start['manifest_sha256']


def test_run_period_stale_cache_skip_is_audited_not_session_failure(
        tmp_path, monkeypatch):
    import asyncio

    class StaleSkipStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0,
                'cache_rejection_reasons': {},
                'stale_cache_skips': 1,
                'stale_cache_skip_reasons': {'stale_snapshot': 1},
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 2},
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000002000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return self.health()

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', StaleSkipStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True,
                           'mtime_epoch': time.time() - 1.0}))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert stop['health']['stale_cache_skips'] == 1
    assert stop['health']['cache_rejections'] == 0
    assert stop['session_complete'] is True


def test_run_period_cache_rejection_fails_session_and_preserves_reason(
        tmp_path, monkeypatch):
    import asyncio

    class RejectedStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 1,
                'cache_rejection_reasons': {
                    'unregistered_or_stale_generation': 1},
                'stale_cache_skips': 0,
                'stale_cache_skip_reasons': {},
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000002000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return self.health()

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RejectedStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True,
                           'mtime_epoch': time.time() - 1.0}))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert stop['session_complete'] is False
    assert stop['health']['cache_rejection_reasons'] == {
        'unregistered_or_stale_generation': 1}


def test_run_period_bounds_cleanup_when_terminal_stop_hangs(tmp_path, monkeypatch):
    import asyncio

    monkeypatch.setattr(
        l2, 'TERMINAL_CLEANUP_TIMEOUT_SECONDS', 0.05, raising=False)

    class HangingStopStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'cache_rejection_reasons': {},
                'stale_cache_skips': 0, 'stale_cache_skip_reasons': {},
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000002000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            raise RuntimeError('terminal after session')

        async def stop(self):
            await asyncio.Event().wait()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', HangingStopStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(RuntimeError, match='terminal after session'):
        asyncio.run(asyncio.wait_for(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
            fee_schedules={'token': FEE}, universe_raw=universe_raw,
            universe_metadata={'exists': True,
                               'mtime_epoch': time.time() - 1.0}), timeout=0.5))
    sink.close()


def test_run_period_does_not_persist_market_events_after_stop_boundary(
        tmp_path, monkeypatch):
    import asyncio

    class LateEventStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.event_sink = kwargs['event_sink']

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'cache_rejection_reasons': {},
                'stale_cache_skips': 0, 'stale_cache_skip_reasons': {},
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000002000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return self.health()

        async def stop(self):
            self.event_sink({
                'schema': 'poly_weather.clob_market_event_v1',
                'received_ts': 1001.0,
                'shard': 0,
                'generation': 1,
                'session_id': 'late',
                'event': {
                    'event_type': 'price_change',
                    'timestamp': '1700000003000',
                    'price_changes': [{
                        'asset_id': 'token', 'price': '0.5', 'size': '9',
                        'side': 'SELL',
                    }],
                },
            })
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', LateEventStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True,
                           'mtime_epoch': time.time() - 1.0}))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop_index = next(
        i for i, row in enumerate(rows)
        if row.get('boundary') == 'stop')
    assert stop_index == len(rows) - 1
    assert not any(
        row.get('schema') == 'poly_weather.clob_market_event_v1'
        for row in rows[stop_index + 1:])


def test_run_period_writes_stop_boundary_only_after_stream_stop(
        tmp_path, monkeypatch):
    import asyncio

    state = {'stop_called': False, 'boundary_after_stop': None}

    class OrderedStopStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 1,
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'cache_rejection_reasons': {},
                'stale_cache_skips': 0, 'stale_cache_skip_reasons': {},
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000002000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return self.health()

        async def stop(self):
            state['stop_called'] = True
            return self.health()

    class CaptureSink:
        def __init__(self, root):
            self.root = root
            self.events = 0
            self.files = set()
            self.rows = []

        def __call__(self, row):
            self.rows.append(row)
            self.events += 1
            if row.get('boundary') == 'stop':
                state['boundary_after_stop'] = state['stop_called']

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', OrderedStopStream)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = CaptureSink(tmp_path)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True,
                           'mtime_epoch': time.time() - 1.0}))

    assert state['boundary_after_stop'] is True


def test_run_period_parse_error_is_not_a_complete_session(tmp_path, monkeypatch):
    import asyncio

    class BrokenStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        def health(self):
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 1, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 2},
            }

        async def start(self, wait_for_ready=True):
            for token in self.shards[0]:
                self.cache.apply_book({
                    'asset_id': token,
                    'bids': [{'price': '0.4', 'size': '1'}],
                    'asks': [{'price': '0.5', 'size': '1'}],
                    'timestamp': '1700000000000',
                    'tick_size': '0.01',
                }, shard=0, generation=1, received_ts=1795111999.0)
            return self.health()

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', BrokenStream)

    async def no_missing_books(tokens, **kwargs):
        return {}, set(), set()

    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', no_missing_books)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': {
            'rate': 0.01, 'exponent': 1,
            'takerOnly': True, 'rebateRate': 0.25,
        }},
        universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert stop['ready_tokens'] == 0
    assert stop['health']['parse_errors'] == 1
    assert stop['session_complete'] is False


def test_run_period_small_server_time_regression_is_audited_not_session_failure(
        tmp_path, monkeypatch):
    import asyncio

    class RegressionStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000000000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
            }, shard=0, generation=1, received_ts=1795111999.0)
            self.cache.apply_price_change({
                'timestamp': '1700000001000',
                'price_changes': [{
                    'asset_id': 'token', 'price': '0.5', 'size': '2',
                    'side': 'SELL',
                }],
            }, shard=0, generation=1, received_ts=1795111999.25)
            self.cache.apply_price_change({
                'timestamp': '1700000000900',
                'price_changes': [{
                    'asset_id': 'token', 'price': '0.5', 'size': '3',
                    'side': 'SELL',
                }],
            }, shard=0, generation=1, received_ts=1795111999.5)
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [], 'event_types': {},
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RegressionStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE},
        universe_raw=b'[]',
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    # An older delta is stale relative to the snapshot.  It is retained as
    # audit evidence, skipped without mutating depth, and does not fail the
    # session or trigger a repair.
    assert stop['cache_stats']['server_time_regressions'] >= 1
    assert stop['cache_stats']['large_server_time_regressions'] == 0
    assert stop['cache_stats']['stale_changes'] == 1
    assert stop['session_complete'] is True
    assert stop['session_clean'] is False
    # The stop boundary must expose the strict evidence layer separately from
    # mere token coverage.  Callers must not infer one from the other.
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['session_complete'] is True
    assert status['session_clean'] is False




def test_run_period_stale_delta_does_not_trigger_repair_without_reconnect(
        tmp_path, monkeypatch):
    import asyncio

    class RegressionStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000100000',
                'hash': 'a' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }, shard=0, generation=1, received_ts=1000.0)
            self.cache.apply_price_change({
                'timestamp': '1699999900000',
                'price_changes': [{
                    'asset_id': 'token', 'price': '0.5', 'size': '2',
                    'side': 'SELL',
                }],
            }, shard=0, generation=1, received_ts=1000.1)
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        def missing_tokens(self):
            return []

        async def stop(self):
            return self.health()

    calls = []

    async def fake_fetch(tokens, **kwargs):
        calls.append(list(tokens))
        return {}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RegressionStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=2.2, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    assert calls == []
    assert json.loads((tmp_path / 'status.json').read_text())['ready_tokens'] == 1


def test_run_period_repairs_large_regression_once_per_generation(
        tmp_path, monkeypatch):
    import asyncio

    class RegressionStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000100000',
                'hash': 'a' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }, shard=0, generation=1, received_ts=1000.0)
            # A reconnect after the initial bootstrap invalidates the book and
            # requires one bounded REST repair for the new generation.
            asyncio.get_running_loop().call_later(
                0.1, self.cache.invalidate_shard, 0, 'reconnect')
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 0,
                'gaps': 1, 'reconnects': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        def missing_tokens(self):
            # Keep reporting the token as missing even after a successful
            # repair so the test proves the generation cooldown, not the
            # happy-path stream state, prevents repeated REST calls.
            return ['token']

        async def stop(self):
            return self.health()

    calls = []

    async def fake_fetch(tokens, **kwargs):
        calls.append(list(tokens))
        return {'token': {
            'asset_id': 'token', 'timestamp': '1700000100500',
            'hash': 'b' * 40, 'tick_size': '0.01',
            'min_order_size': '5',
            'bids': [{'price': '0.41', 'size': '1'}],
            'asks': [{'price': '0.44', 'size': '2'}],
        }}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RegressionStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=2.2, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    assert len(calls) == 1, calls


def test_run_period_refetches_tokens_missing_after_shard_reconnect(
        tmp_path, monkeypatch):
    import asyncio

    class ReconnectedStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.missing = True

        def health(self):
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 1, 'reconnects': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            return self.health()

        def missing_tokens(self):
            return list(self.shards[0]) if self.missing else []

        async def stop(self):
            return self.health()

    async def fake_fetch(tokens, **kwargs):
        assert tokens == ['token']
        return {'token': {
            'asset_id': 'token', 'timestamp': '1700000000000',
            'hash': 'd' * 40, 'tick_size': '0.01', 'min_order_size': '5',
            'bids': [{'price': '0.4', 'size': '1'}],
            'asks': [{'price': '0.5', 'size': '2'}],
        }}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', ReconnectedStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.02, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE},
        universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert any(row.get('event', {}).get('event_type') == 'book'
               and row.get('event', {}).get('synthetic') is True
               for row in rows)
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert stop['ready_tokens'] == 1


def test_run_period_missing_fee_coverage_fails_before_session_start(
        tmp_path, monkeypatch):
    import asyncio

    class ShouldNotStart:
        def __init__(self, *args, **kwargs):
            raise AssertionError('stream must not start without complete fees')

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', ShouldNotStart)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(ValueError, match='fee schedule missing'):
        asyncio.run(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
            universe_raw=b'[]',
            universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()

    assert list(tmp_path.glob('events_*.jsonl')) == []
    assert not (tmp_path / 'session_manifests').exists()


def test_run_period_partial_shard_connection_creates_incomplete_session(
        tmp_path, monkeypatch):
    import asyncio

    class PartialStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.session_id = kwargs['session_id']

        async def start(self, wait_for_ready=True):
            for shard, shard_tokens in enumerate(self.shards):
                self.cache.register_tokens(
                    shard_tokens, shard=shard, generation=1)
            self.cache.apply_book({
                'asset_id': self.shards[0][0],
                'timestamp': '1700000000000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return self.health()

        def health(self):
            return {
                'shards': [
                    {'connected': True}, {'connected': False}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        async def stop(self):
            return self.health()

    async def fake_fetch(tokens, **kwargs):
        # The second shard is disconnected; REST still authoritatively confirms
        # its book so readiness can be distinguished from transport health.
        assert tokens == ['token-b']
        return {'token-b': {
            'asset_id': 'token-b', 'timestamp': '1700000000100',
            'hash': 'b' * 40, 'tick_size': '0.01', 'min_order_size': '5',
            'bids': [{'price': '0.4', 'size': '1'}],
            'asks': [{'price': '0.5', 'size': '2'}],
        }}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', PartialStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    tokens = ['token-a', 'token-b']
    asyncio.run(l2.run_period(
        tokens, sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=1, ready_timeout=1.0,
        fee_schedules={token: FEE for token in tokens}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert [row['boundary'] for row in rows if row.get('boundary')] == [
        'start', 'stop']
    stop = rows[-1]
    assert stop['session_complete'] is False
    assert stop['ready_tokens'] == 2
    assert stop['missing_token_count'] == 0
    assert stop['health']['shards'][1]['connected'] is False


def test_run_period_bootstrap_failure_closes_started_session(
        tmp_path, monkeypatch):
    import asyncio

    class ConnectedStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            for shard, shard_tokens in enumerate(self.shards):
                self.cache.register_tokens(
                    shard_tokens, shard=shard, generation=1)
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': 0, 'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [], 'event_types': {},
            }

        def health(self):
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'cache_rejections': 0, 'persistence_errors': 0,
                'errors': [{'kind': 'rest_bootstrap', 'error': 'HTTP 451'}],
                'event_types': {},
            }

        async def stop(self):
            return self.health()

    async def unavailable_fetch(tokens, **kwargs):
        return {}, set(tokens), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', ConnectedStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', unavailable_fetch)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(RuntimeError, match='books unavailable'):
        asyncio.run(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
            fee_schedules={'token': FEE}))
    sink.close()

    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert [row['boundary'] for row in rows if row.get('boundary')] == [
        'start', 'stop']
    stop = rows[-1]
    assert stop['session_complete'] is False
    assert stop['ready_tokens'] == 0
    assert stop['health']['errors'][0]['error'] == 'HTTP 451'
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['session_confirmed'] is True
    assert status['session_complete'] is False
    assert status['error'] == (
        'RuntimeError: L2 stream books unavailable from WebSocket/REST: token')


def test_run_period_connect_failure_bounds_missing_token_evidence(
        tmp_path, monkeypatch):
    import asyncio

    class FakeStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            raise RuntimeError('connect failed')

        def health(self):
            return {
                'shards': [{'connected': False} for _ in self.shards],
                'ready_tokens': 0,
                'errors': [],
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FakeStream)
    tokens = [f'token-{index:04d}' for index in range(100)]
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)

    with pytest.raises(RuntimeError, match='connect failed'):
        asyncio.run(l2.run_period(
            tokens, sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=40,
            ready_timeout=1.0,
            fee_schedules={token: FEE for token in tokens}))
    sink.close()

    assert list(tmp_path.glob('events_*.jsonl')) == []
    assert not (tmp_path / 'session_manifests').exists()
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['missing_token_count'] == len(tokens)
    assert status['missing_tokens_sample'] == tokens[:20]
    assert 'missing_tokens' not in status
    assert len(json.dumps(status)) < 10_000


def test_run_loop_error_status_preserves_session_manifest_evidence(
        tmp_path, monkeypatch):
    import asyncio

    async def fake_run_period(tokens, **kwargs):
        kwargs['status_path'].write_text(json.dumps({
            'schema': 'clob_l2_collector_status_v1',
            'session_id': 'session-preserved',
            'manifest_path': 'session_manifests/session-preserved.json',
            'manifest_sha256': 'a' * 64,
            'universe_fresh': False,
            'universe_age_seconds': 7200.0,
            'missing_token_count': 0,
            'missing_tokens_sample': [],
            'missing_tokens': tokens,
        }))
        raise RuntimeError('connect failed')

    async def stop_after_retry(_seconds):
        l2.STOP = True

    tokens = [f'token-{index:04d}' for index in range(100)]
    monkeypatch.setattr(l2, 'load_universe_snapshot', lambda *args, **kwargs: (
        [{'yes': token, 'accepting': True} for token in tokens], b'[]', {
            'exists': True, 'mtime_epoch': 1000.0,
        }))
    monkeypatch.setattr(l2, 'run_period', fake_run_period)
    monkeypatch.setattr(l2.asyncio, 'sleep', stop_after_retry)
    l2.STOP = False
    try:
        asyncio.run(l2.run_loop(
            output_dir=tmp_path, status_path=tmp_path / 'status.json',
            period_seconds=1800, max_assets_per_shard=2000,
            ready_timeout=1, proxy=None))
    finally:
        l2.STOP = False

    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['status'] == 'error'
    assert status['session_id'] == 'session-preserved'
    assert status['manifest_path'] == 'session_manifests/session-preserved.json'
    assert status['manifest_sha256'] == 'a' * 64
    assert status['universe'] == {'exists': True, 'mtime_epoch': 1000.0}
    assert status['missing_token_count'] == len(tokens)
    assert status['missing_tokens_sample'] == tokens[:20]
    assert 'missing_tokens' not in status
    assert len(json.dumps(status)) < 10_000
    assert status['errors'] == ['RuntimeError: connect failed']


def test_run_loop_stops_after_one_successful_natural_period(
        tmp_path, monkeypatch):
    import asyncio

    calls = 0

    async def fake_run_period(tokens, **kwargs):
        nonlocal calls
        calls += 1

    async def unexpected_sleep(_seconds):
        raise AssertionError('completed one-period loop must not retry')

    monkeypatch.setattr(l2, 'load_universe_snapshot', lambda *args, **kwargs: (
        [{'yes': 'y1', 'no': 'n1', 'accepting': True}], b'[]', {
            'exists': True, 'mtime_epoch': 1000.0,
        }))
    monkeypatch.setattr(l2, 'run_period', fake_run_period)
    monkeypatch.setattr(l2.asyncio, 'sleep', unexpected_sleep)
    l2.STOP = False
    try:
        asyncio.run(l2.run_loop(
            output_dir=tmp_path, status_path=tmp_path / 'status.json',
            period_seconds=86400, max_assets_per_shard=320,
            ready_timeout=1, proxy=None, max_periods=1))
    finally:
        l2.STOP = False

    assert calls == 1


def test_run_loop_does_not_retry_after_single_period_failure(
        tmp_path, monkeypatch):
    import asyncio

    calls = 0

    async def failed_run_period(tokens, **kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError('session start rejected')

    async def unexpected_retry(_seconds):
        raise AssertionError('bounded one-period deployment must not retry')

    monkeypatch.setattr(l2, 'load_universe_snapshot', lambda *args, **kwargs: (
        [{'yes': 'y1', 'no': 'n1', 'accepting': True}], b'[]', {
            'exists': True, 'mtime_epoch': 1000.0,
        }))
    monkeypatch.setattr(l2, 'run_period', failed_run_period)
    monkeypatch.setattr(l2.asyncio, 'sleep', unexpected_retry)
    l2.STOP = False
    try:
        asyncio.run(l2.run_loop(
            output_dir=tmp_path, status_path=tmp_path / 'status.json',
            period_seconds=86400, max_assets_per_shard=320,
            ready_timeout=1, proxy=None, max_periods=1))
    finally:
        l2.STOP = False

    assert calls == 1


def test_stale_universe_is_rejected_before_session_start(
        tmp_path, monkeypatch):
    import asyncio

    class FreshnessStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=time.time())
            return self.health()

        def health(self):
            return {
                'shards': [], 'ready_tokens': 1, 'errors': [],
                'event_types': {'book': 1},
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', FreshnessStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: time.time())
    with pytest.raises(RuntimeError, match='stale'):
        asyncio.run(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10,
            ready_timeout=1.0, fee_schedules={'token': FEE},
            universe_metadata={
                'exists': True, 'mtime_epoch': time.time() - 3700.0,
            }))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert not any(row.get('boundary') in {'start', 'stop'} for row in rows)


def test_run_loop_failure_retries_use_exponential_backoff(
        tmp_path, monkeypatch):
    """A failed connection attempt must not create a session every five seconds."""
    import asyncio

    attempts = 0
    sleeps = []

    async def fake_run_period(tokens, **kwargs):
        nonlocal attempts
        attempts += 1
        raise RuntimeError('connect failed')

    async def record_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) >= 3:
            l2.STOP = True

    monkeypatch.setattr(l2, 'load_universe_snapshot', lambda *args, **kwargs: (
        [{'yes': 'y1', 'no': 'n1', 'accepting': True}], b'[]', {
            'exists': True, 'mtime_epoch': 1000.0,
        }))
    monkeypatch.setattr(l2, 'run_period', fake_run_period)
    monkeypatch.setattr(l2.asyncio, 'sleep', record_sleep)
    l2.STOP = False
    try:
        asyncio.run(l2.run_loop(
            output_dir=tmp_path, status_path=tmp_path / 'status.json',
            period_seconds=1800, max_assets_per_shard=2000,
            ready_timeout=1, proxy=None))
    finally:
        l2.STOP = False

    assert attempts == 3
    assert sleeps[:3] == [2, 4, 8]


def test_run_loop_error_status_retains_fee_schedule_coverage(
        tmp_path, monkeypatch):
    """An outer run-loop exception must not erase fee completeness evidence."""
    import asyncio

    async def fake_run_period(tokens, **kwargs):
        kwargs['status_path'].write_text(json.dumps({
            'schema': 'clob_l2_collector_status_v1',
            'session_id': 'session-preserved',
            'missing_token_count': 0,
            'missing_tokens_sample': [],
        }))
        raise RuntimeError('connect failed')

    async def stop_after_retry(_seconds):
        l2.STOP = True

    monkeypatch.setattr(l2, 'load_universe_snapshot', lambda *args, **kwargs: (
        [{
            'conditionId': 'a', 'yes': 'y1', 'no': 'n1',
            'accepting': True, 'feeSchedule': {
                'rate': 0.01, 'exponent': 1,
                'takerOnly': True, 'rebateRate': 0.25,
            },
        }], b'[]', {'exists': True, 'mtime_epoch': 1000.0}))
    monkeypatch.setattr(l2, 'run_period', fake_run_period)
    monkeypatch.setattr(l2.asyncio, 'sleep', stop_after_retry)
    l2.STOP = False
    try:
        asyncio.run(l2.run_loop(
            output_dir=tmp_path, status_path=tmp_path / 'status.json',
            period_seconds=1800, max_assets_per_shard=2000,
            ready_timeout=1, proxy=None))
    finally:
        l2.STOP = False
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['fee_schedule_tokens'] == 2
    assert status['missing_fee_schedule_tokens'] == 0
    assert status['fee_schedule_status'] == 'complete'


def test_run_loop_honors_explicit_disabled_fee_schedule(
        tmp_path, monkeypatch):
    """feesEnabled=false is an explicit zero fee, not a missing schedule."""
    import asyncio

    captured = {}

    async def fake_run_period(tokens, **kwargs):
        captured.update(kwargs)
        raise RuntimeError('connect failed')

    async def stop_after_retry(_seconds):
        l2.STOP = True

    monkeypatch.setattr(l2, 'load_universe_snapshot', lambda *args, **kwargs: ([{
        'conditionId': 'a', 'yes': 'y1', 'no': 'n1',
        'accepting': True, 'feesEnabled': False,
    }], b'[]', {'exists': True, 'mtime_epoch': 1000.0}))
    monkeypatch.setattr(l2, 'run_period', fake_run_period)
    monkeypatch.setattr(l2.asyncio, 'sleep', stop_after_retry)
    l2.STOP = False
    try:
        asyncio.run(l2.run_loop(
            output_dir=tmp_path, status_path=tmp_path / 'status.json',
            period_seconds=1800, max_assets_per_shard=2000,
            ready_timeout=1, proxy=None))
    finally:
        l2.STOP = False

    schedules = captured['fee_schedules']
    assert schedules['y1']['rate'] == 0.0
    assert schedules['n1']['rate'] == 0.0
    assert schedules['y1']['feesEnabled'] is False
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['fee_schedule_tokens'] == 2
    assert status['missing_fee_schedule_tokens'] == 0
    assert status['fee_schedule_status'] == 'complete'



def test_run_period_does_not_retry_failed_repair_generation_every_tick(
        tmp_path, monkeypatch):
    """An unavailable REST repair must cool down for the current generation."""
    import asyncio

    class ReconnectedStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.phase = 0
            self.missing_calls = 0

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000000000',
                'hash': 'a' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }, shard=0, generation=1, received_ts=1000.0)
            import asyncio
            asyncio.get_running_loop().call_later(
                0.1, self.cache.invalidate_shard, 0, 'reconnect')
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}], 'ready_tokens': 0,
                'gaps': 1,
                'reconnects': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [],
                'event_types': {'book': 1},
            }

        def missing_tokens(self):
            return ['token']

        async def stop(self):
            return self.health()

    calls = []

    async def fake_fetch(tokens, **kwargs):
        calls.append(list(tokens))
        if len(calls) == 1:
            return {'token': {
                'asset_id': 'token', 'timestamp': '1700000000000',
                'hash': 'b' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }}, set(), set()
        return {}, {'token'}, set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', ReconnectedStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=3.0, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    assert len(calls) == 1, calls



def test_large_server_regression_makes_session_incomplete(tmp_path, monkeypatch):
    import asyncio

    class StaleBookStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000000000',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
            }, shard=0, generation=1, received_ts=1795111999.0)
            self.cache.apply_price_change({
                'timestamp': '1700000100000',
                'price_changes': [{
                    'asset_id': 'token', 'price': '0.5', 'size': '2',
                    'side': 'SELL',
                }],
            }, shard=0, generation=1, received_ts=1795111999.25)
            self.cache.apply_price_change({
                'timestamp': '1700000000500',
                'price_changes': [{
                    'asset_id': 'token', 'price': '0.5', 'size': '3',
                    'side': 'SELL',
                }],
            }, shard=0, generation=1, received_ts=1795111999.5)
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [], 'event_types': {},
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', StaleBookStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE},
        universe_raw=b'[]',
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    stop = next(row for row in rows if row.get('boundary') == 'stop')
    assert stop['cache_stats']['large_server_time_regressions'] == 1
    assert stop['cache_stats']['repair_required_tokens'] == 0
    assert stop['session_complete'] is True



def test_cache_health_status_degrades_only_for_real_repair_required_token():
    cache = l2.BookCache()
    cache.register_tokens(['token'], shard=0, generation=1)
    cache.apply_book({
        'asset_id': 'token', 'timestamp': '1700000100000',
        'bids': [{'price': '0.4', 'size': '1'}],
        'asks': [{'price': '0.5', 'size': '1'}],
    }, shard=0, generation=1, received_ts=10.0)
    cache.invalidate_token('token', 'ambiguous gap')
    assert cache.stats()['repair_required_tokens'] == 1
    assert l2._cache_health_status(cache, 1) == 'degraded'


def test_cache_health_status_treats_stale_snapshot_overlap_as_healthy():
    cache = l2.BookCache()
    cache.register_tokens(['token'], shard=0, generation=1)
    cache.apply_book({
        'asset_id': 'token', 'timestamp': '1700000000000',
        'bids': [{'price': '0.4', 'size': '1'}],
        'asks': [{'price': '0.5', 'size': '1'}],
    }, shard=0, generation=1, received_ts=10.0)
    cache.apply_price_change({
        'timestamp': '1700000100000',
        'price_changes': [{
            'asset_id': 'token', 'price': '0.5', 'size': '2', 'side': 'SELL',
        }],
    }, shard=0, generation=1, received_ts=10.5)
    cache.apply_price_change({
        'timestamp': '1700000000500',
        'price_changes': [{
            'asset_id': 'token', 'price': '0.5', 'size': '3', 'side': 'SELL',
        }],
    }, shard=0, generation=1, received_ts=11.0)
    assert cache.stats()['large_server_time_regressions'] == 1
    assert cache.stats()['repair_required_tokens'] == 0
    assert l2._cache_health_status(cache, 1) == 'running'




def test_run_period_repair_required_token_does_not_bypass_generation_cooldown(
        tmp_path, monkeypatch):
    """A still-missing repair token must not hammer REST every heartbeat."""
    import asyncio

    class RepairRequiredStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000000000',
                'hash': 'a' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }, shard=0, generation=1, received_ts=1000.0)
            # Make the token unready and repair-required after the initial
            # bootstrap so the run enters the integrity-repair path.
            self.cache.invalidate_token('token', 'ambiguous gap')
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [], 'event_types': {},
            }

        def missing_tokens(self):
            return ['token']

        async def stop(self):
            return self.health()

    calls = []

    async def fake_fetch(tokens, **kwargs):
        calls.append(list(tokens))
        if len(calls) == 1:
            return {'token': {
                'asset_id': 'token', 'timestamp': '1700000000500',
                'hash': 'b' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.41', 'size': '1'}],
                'asks': [{'price': '0.44', 'size': '2'}],
            }}, set(), set()
        return {}, {'token'}, set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RepairRequiredStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=2.2, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    # One bootstrap repair repairs the token; the stream keeps reporting it as
    # missing, but the same generation must not trigger another REST call.
    assert calls == [['token']], calls
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status.get('repair_attempts', 0) == 0


def test_run_period_repairs_new_token_integrity_invalidation_in_same_generation(
        tmp_path, monkeypatch):
    """A new token-level invalidation must get one bounded repair.

    Bootstrap is already recorded for this generation.  A later integrity
    epoch change is a distinct cause and must not be suppressed forever by the
    generation cooldown.
    """
    import asyncio

    class LateInvalidationStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards

        async def start(self, wait_for_ready=True):
            self.cache.register_tokens(self.shards[0], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': 'token', 'timestamp': '1700000000000',
                'hash': 'a' * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }, shard=0, generation=1, received_ts=1000.0)
            asyncio.get_running_loop().call_later(
                0.05, self.cache.invalidate_token, 'token', 'ambiguous gap')
            return self.health()

        def health(self):
            return {
                'shards': [{'connected': True}],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0,
                'heartbeats_sent': 1, 'pongs_received': 1,
                'parse_errors': 0, 'cache_rejections': 0,
                'persistence_errors': 0, 'errors': [], 'event_types': {},
            }

        def missing_tokens(self):
            return ['token'] if not self.cache.ready_tokens() else []

        async def stop(self):
            return self.health()

    calls = []

    async def fake_fetch(tokens, **kwargs):
        calls.append(list(tokens))
        return {'token': {
            'asset_id': 'token', 'timestamp': '1700000000500',
            'hash': 'b' * 40, 'tick_size': '0.01',
            'min_order_size': '5',
            'bids': [{'price': '0.41', 'size': '1'}],
            'asks': [{'price': '0.44', 'size': '2'}],
        }}, set(), set()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', LateInvalidationStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    universe_raw = json.dumps([
        {'conditionId': 'a', 'yes': 'token', 'accepting': True},
    ], sort_keys=True).encode()
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=2.2, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0}))
    sink.close()
    assert calls == [['token']], calls
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['repair_attempts'] == 1
    assert status['ready_tokens'] == 1


def test_run_period_opens_late_shard_and_acknowledges_only_after_apply(
        tmp_path, monkeypatch):
    import asyncio

    missing_calls = []

    class DynamicStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = [list(shard) for shard in shards]
            self.tokens = {token for shard in self.shards for token in shard}
            self.added = []

        def health(self):
            return {
                'shards': [{'connected': True} for _ in self.shards],
                'ready_tokens': len(self.cache.ready_tokens()),
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'cache_rejections': 0, 'persistence_errors': 0,
                'errors': [], 'event_types': {'book': len(self.tokens)},
            }

        async def start(self, wait_for_ready=True):
            for index, shard in enumerate(self.shards):
                self.cache.register_tokens(shard, shard=index, generation=1)
            for token in ('n1', 'y1'):
                self.cache.apply_book({
                    'event_type': 'book', 'asset_id': token,
                    'market': 'c1', 'timestamp': '1700000000000',
                    'hash': token[0] * 40, 'tick_size': '0.01',
                    'bids': [{'price': '0.4', 'size': '1'}],
                    'asks': [{'price': '0.5', 'size': '1'}],
                }, shard=0, generation=1, received_ts=1795112000.0)
            return self.health()

        async def add_shard(self, tokens, *, fee_schedules):
            index = len(self.shards)
            self.shards.append(list(tokens))
            self.tokens.update(tokens)
            self.added.append((index, list(tokens), dict(fee_schedules)))
            self.cache.register_tokens(
                tokens, shard=index, generation=1,
                fee_schedules=fee_schedules)
            return self.health()

        def missing_tokens(self):
            ready = set(self.cache.ready_tokens())
            missing = sorted(self.tokens - ready)
            missing_calls.append((len(self.shards), missing,
                                  self.cache.stats()['shard_generations']))
            return missing

        async def stop(self):
            return self.health()

    async def fake_fetch(tokens, **kwargs):
        return {
            token: {
                'asset_id': token, 'timestamp': '1700000001000',
                'hash': token[0] * 40, 'tick_size': '0.01',
                'min_order_size': '5',
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '2'}],
            }
            for token in tokens
        }, set(), set()

    candidate = {
        'reason': 'catalog_new', 'observed_ts': time.time() + 10,
        'source_ts': time.time(), 'source_sha256': 'a' * 64,
        'markets': [_membership_market('c2', 'y2', 'n2')],
    }
    acknowledged = []
    calls = 0

    async def candidate_provider():
        nonlocal calls
        calls += 1
        return [candidate] if calls == 1 else []

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', DynamicStream)
    monkeypatch.setattr(l2, 'fetch_missing_books_bounded', fake_fetch)
    markets = [_membership_market('c1', 'y1', 'n1')]
    tokens = ['n1', 'y1']
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    result = asyncio.run(l2.run_period(
        tokens, sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=2.0, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'n1': FEE, 'y1': FEE},
        universe_raw=json.dumps(markets, sort_keys=True).encode(),
        universe_metadata={'exists': True, 'mtime_epoch': time.time() - 1.0},
        markets=markets, candidate_provider=candidate_provider,
        candidate_ack=acknowledged.extend, discovery_interval=0.01))
    sink.close()

    assert result['membership_epochs'] == 2
    assert len(acknowledged) == 1
    assert acknowledged[0]['markets'][0]['conditionId'] == 'c2'
    assert result['registered_tokens'] == 4
    final_manifest = json.loads(
        (tmp_path / result['final_manifest_path']).read_text())
    assert final_manifest['token_count'] == 4
    assert final_manifest['shard_count'] == 2
    assert missing_calls, 'missing_tokens was never polled'
    assert len(missing_calls) > 1, missing_calls
    assert missing_calls[0][0] == 2, missing_calls
    assert missing_calls[0][1] == ['n2', 'y2'], missing_calls
    assert missing_calls[0][2].get('1') == 1, missing_calls
    assert result.get('repair_attempts') == 1, result.get('repair_attempts')
    assert result['ready_tokens'] == 4, result['ready_tokens']


def test_l2_reader_applies_backtest_family_and_volume_gate(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([
        {'conditionId': 'keep', 'slug': 'highest-temperature-in-a-on-november-23-2026-20c',
         'yes': 'y1', 'no': 'n1', 'accepting': True, 'vol24': 50,
         'end': '2026-11-21T00:00:00Z',
         'policy': 'highest-temperature>=500'},
        {'conditionId': 'lowvol', 'slug': 'highest-temperature-in-b-on-november-23-2026-20c',
         'yes': 'y2', 'no': 'n2', 'accepting': True, 'vol24': 499.99,
         'end': '2026-11-21T00:00:00Z'},
        {'conditionId': 'lowest', 'slug': 'lowest-temperature-in-a-on-november-23-2026-20c',
         'yes': 'y3', 'no': 'n3', 'accepting': True, 'vol24': 5000,
         'end': '2026-11-21T00:00:00Z'},
        {'conditionId': 'precip', 'slug': 'precipitation-in-a-in-november',
         'yes': 'y4', 'no': 'n4', 'accepting': True, 'vol24': 5000,
         'end': '2026-11-21T00:00:00Z'},
    ]))
    tokens = l2.load_active_tokens(path, now=1795112000)
    assert tokens == ['n1', 'y1']
    assert l2.load_universe_snapshot(path, now=1795112000)[0][0]['conditionId'] == 'keep'


def test_l2_live_only_loader_excludes_markets_ended_before_now(tmp_path):
    path = tmp_path / 'universe.json'
    now = 1795112000
    ended = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now - 60))
    future = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now + 3600))
    path.write_text(json.dumps([
        {'conditionId': 'ended', 'slug': 'highest-temperature-in-a-on-november-23-2026-20c',
         'vol24': 500, 'yes': 'y1', 'no': 'n1', 'accepting': True,
         'end': ended, 'policy': 'highest-temperature>=500'},
        {'conditionId': 'future', 'slug': 'highest-temperature-in-b-on-november-24-2026-20c',
         'vol24': 500, 'yes': 'y2', 'no': 'n2', 'accepting': True,
         'end': future, 'policy': 'highest-temperature>=500'},
    ]))
    rows, _raw, _meta = l2.load_universe_snapshot(
        path, now=now, end_grace_seconds=0.0)
    assert [row['conditionId'] for row in rows] == ['future']


def test_l2_loader_legacy_row_still_obeys_current_family_policy(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([
        {
            'conditionId': 'qualified', 'yes': 'Y', 'no': 'N',
            'slug': 'highest-temperature-in-city-on-november-23-2026-20c',
            'vol24': 5000, 'accepting': True,
        },
        {
            'conditionId': 'other-family', 'yes': 'Y2', 'no': 'N2',
            'slug': 'lowest-temperature-in-city-on-november-23-2026-20c',
            'vol24': 5000, 'accepting': True,
        },
    ]) + '\n')
    rows = l2.load_universe_snapshot(path, now=1795112000)[0]
    assert [row['conditionId'] for row in rows] == ['qualified']


def test_l2_loader_retains_admitted_market_after_volume_dip(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([{
        'conditionId': 'admitted', 'yes': 'Y', 'no': 'N',
        'slug': 'highest-temperature-in-city-on-november-23-2026-20c',
        'vol24': 50, 'accepting': True,
        'policy': 'highest-temperature>=500',
    }]) + '\n')
    rows = l2.load_universe_snapshot(path, now=1795112000)[0]
    assert [row['conditionId'] for row in rows] == ['admitted']


def _membership_market(condition, yes, no, *, event='highest-temperature-in-x'):
    return {
        'conditionId': condition,
        'yes': yes,
        'no': no,
        'event': event,
        'slug': event + '-' + condition[-2:] + 'c',
        'accepting': True,
        'feeSchedule': dict(FEE),
        'feesEnabled': True,
    }


def test_membership_journal_is_append_only_and_digest_stable():
    initial = [_membership_market('c1', 'y1', 'n1')]
    journal = l2.MembershipJournal(
        session_id='session-1', started_ts=100.0,
        initial_markets=initial, initial_shards=[['n1', 'y1']])
    added = [_membership_market('c2', 'y2', 'n2')]
    journal.add(
        reason='target_activity', observed_ts=110.0, source_ts=109.0,
        source_sha256='a' * 64, markets=added, shards=[['n2', 'y2']])

    first = journal.serialize()
    second = journal.serialize()
    assert first == second
    assert journal.epochs == 2
    assert journal.tokens() == ['n1', 'n2', 'y1', 'y2']
    assert journal.shards() == [['n1', 'y1'], ['n2', 'y2']]
    assert l2._sha256(first) == l2._sha256(second)
    with pytest.raises(ValueError, match='duplicate condition'):
        journal.add(
            reason='target_activity', observed_ts=111.0, source_ts=110.0,
            source_sha256='b' * 64, markets=initial,
            shards=[['n1', 'y1']])
    with pytest.raises(ValueError, match='observed_ts'):
        journal.add(
            reason='target_activity', observed_ts=105.0, source_ts=104.0,
            source_sha256='c' * 64,
            markets=[_membership_market('c3', 'y3', 'n3')],
            shards=[['n3', 'y3']])


def test_membership_journal_is_content_addressed(tmp_path):
    journal = l2.MembershipJournal(
        session_id='session-1', started_ts=100.0,
        initial_markets=[_membership_market('c1', 'y1', 'n1')],
        initial_shards=[['n1', 'y1']])
    payload = journal.serialize()

    ref = l2.write_membership_journal(tmp_path, journal)

    path = tmp_path / ref['path']
    assert path.read_bytes() == payload
    assert ref['sha256'] == l2._sha256(payload)
    assert ref['size'] == len(payload)
    assert ref['epoch_count'] == 1
    assert ref['token_count'] == 2


def test_membership_candidate_is_journaled_before_late_shard_opens(tmp_path):
    calls = []
    journal = l2.MembershipJournal(
        session_id='session-1', started_ts=100.0,
        initial_markets=[_membership_market('c1', 'y1', 'n1')],
        initial_shards=[['n1', 'y1']])

    class FakeStream:
        async def add_shard(self, tokens, *, fee_schedules):
            calls.append(('add_shard', list(tokens), dict(fee_schedules)))
            return {'shards': [{}, {}]}

    def sink(row):
        calls.append(('sink', row))

    candidate = {
        'reason': 'target_activity',
        'observed_ts': 110.0,
        'source_ts': 109.0,
        'source_sha256': 'a' * 64,
        'markets': [_membership_market('c2', 'y2', 'n2')],
    }

    event = asyncio.run(l2.apply_membership_candidate(
        FakeStream(), journal, candidate, sink=sink,
        session_id='session-1', max_assets_per_shard=10))

    assert [call[0] for call in calls] == ['sink', 'add_shard']
    assert calls[0][1]['membership']['epoch'] == 1
    assert calls[0][1]['membership']['reason'] == 'target_activity'
    assert calls[1][1] == ['n2', 'y2']
    assert event['tokens'] == ['n2', 'y2']
    assert journal.tokens() == ['n1', 'n2', 'y1', 'y2']


def test_membership_supplement_writes_full_union_atomically(tmp_path):
    journal = l2.MembershipJournal(
        session_id='session-1', started_ts=100.0,
        initial_markets=[_membership_market('c1', 'y1', 'n1')],
        initial_shards=[['n1', 'y1']])
    journal.add(
        reason='target_activity', observed_ts=110.0, source_ts=109.0,
        source_sha256='a' * 64,
        markets=[_membership_market('c2', 'y2', 'n2')],
        shards=[['n2', 'y2']])
    path = tmp_path / 'target_active.json'

    ref = l2.write_membership_supplement(path, journal)

    rows = json.loads(path.read_text())
    assert [row['conditionId'] for row in rows] == ['c1', 'c2']
    assert all(row['policy'] == 'target-active-temperature-v1' for row in rows)
    assert ref['condition_count'] == 2
    assert ref['token_count'] == 4
    assert ref['sha256'] == l2._sha256(path.read_bytes())


def test_final_manifest_embeds_membership_journal_reference(tmp_path):
    journal = l2.MembershipJournal(
        session_id='session-1', started_ts=100.0,
        initial_markets=[_membership_market('c1', 'y1', 'n1')],
        initial_shards=[['n1', 'y1']])
    journal_ref = l2.write_membership_journal(tmp_path, journal)
    tokens = journal.tokens()
    shards = journal.shards()
    universe_raw = json.dumps(journal.markets(), sort_keys=True).encode()

    result = l2.write_session_manifest(
        tmp_path, session_id='session-1', tokens=tokens, shards=shards,
        max_assets_per_shard=10, universe_raw=universe_raw,
        universe_metadata={'exists': True, 'mtime_epoch': 100.0},
        created_at=100.0, membership_journal=journal_ref)

    manifest = json.loads((tmp_path / result['path']).read_text())
    assert manifest['membership_journal'] == journal_ref


def test_manifest_uses_v3_for_contiguous_but_nonuniform_shard_boundaries(tmp_path):
    shards = [['a-no', 'a-yes'], ['b-no', 'b-yes']]
    tokens = sorted(token for shard in shards for token in shard)

    result = l2.write_session_manifest(
        tmp_path, session_id='session-1', tokens=tokens, shards=shards,
        max_assets_per_shard=10)

    manifest = json.loads((tmp_path / result['path']).read_text())
    assert manifest['schema'] == 'poly_weather.clob_l2_session_manifest_v3'
    assert manifest['shard_ranges'] == [[0, 2], [2, 4]]
    assert manifest['shard_membership']['sha256']


def test_l2_loader_accepts_target_active_temperature_policy(tmp_path):
    path = tmp_path / 'universe.json'
    path.write_text(json.dumps([
        {'conditionId': 'low', 'yes': 'Y', 'no': 'N', 'accepting': True,
         'slug': 'lowest-temperature-in-city-on-november-30-2026-5c',
         'vol24': 0, 'policy': 'target-active-temperature-v1',
         'end': '2026-12-01T12:00:00Z'},
    ]))
    rows = l2.load_universe_snapshot(path, now=1795990000)[0]
    assert [row['conditionId'] for row in rows] == ['low']


def test_run_period_requires_initial_redundancy_when_configured(
        tmp_path, monkeypatch):
    import asyncio

    class NonRedundantStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return {
                'shards': [{'connected': True, 'ready_lanes': 1}],
                'ready_tokens': 1,
                'errors': [],
                'gaps': 0,
                'reconnects': 0,
                'replicas_per_shard': 2,
                'redundancy_ready': False,
            }

        def health(self):
            return {
                'shards': [{'connected': True, 'ready_lanes': 1}],
                'ready_tokens': 1,
                'errors': [],
                'gaps': 0,
                'reconnects': 0,
                'replicas_per_shard': 2,
                'redundancy_ready': False,
            }

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', NonRedundantStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    with pytest.raises(RuntimeError, match='redundancy'):
        asyncio.run(l2.run_period(
            ['token'], sink=sink, status_path=tmp_path / 'status.json',
            period_seconds=0.01, max_assets_per_shard=10,
            ready_timeout=1.0, fee_schedules={'token': FEE},
            replicas_per_shard=2))
    sink.close()
    rows = [json.loads(line) for path in sorted(tmp_path.glob('events_*.jsonl'))
            for line in path.read_text().splitlines()]
    assert not any(row.get('boundary') == 'start' for row in rows)


def test_run_period_publishes_recovered_transport_evidence(
        tmp_path, monkeypatch):
    import asyncio

    class RecoveredLaneStream:
        def __init__(self, cache, shards, **kwargs):
            self.cache = cache
            self.shards = shards
            self.sink = kwargs['event_sink']
            self.kwargs = kwargs

        def health(self):
            return {
                'shards': [{
                    'connected': True, 'generation': 1, 'ready_lanes': 2,
                    'replicas': 2, 'lanes': [],
                }],
                'ready_tokens': 1, 'errors': [], 'event_types': {'book': 1},
                'gaps': 0, 'reconnects': 0, 'parse_errors': 0,
                'cache_rejections': 0, 'persistence_errors': 0,
                'heartbeats_sent': 2, 'pongs_received': 2,
                'stale_cache_skips': 0, 'stale_cache_skip_reasons': {},
                'physical_connections': 3, 'physical_disconnects': 1,
                'recovered_transport_losses': 1,
                'uncovered_transport_losses': 0,
                'redundancy_degraded_events': 1,
                'replicas_per_shard': 2,
                'redundancy_ready': True,
                'lane_reconnects': 1,
                'replica_duplicates': 4,
                'replica_bootstrap_superseded': 1,
                'replica_reorder_pending': 0,
                'merge_order_scope': 'per_token_server_time',
                'continuity_events': [{
                    'event': 'physical_lane_lost', 'shard': 0, 'lane': 0,
                    'generation': 1, 'covered': True,
                    'ready_lanes_after': 1,
                }],
            }

        async def start(self, wait_for_ready=True):
            token = self.shards[0][0]
            self.cache.register_tokens([token], shard=0, generation=1)
            self.cache.apply_book({
                'asset_id': token,
                'bids': [{'price': '0.4', 'size': '1'}],
                'asks': [{'price': '0.5', 'size': '1'}],
                'timestamp': '1700000000000',
                'tick_size': '0.01',
            }, shard=0, generation=1, received_ts=1000.0)
            return self.health()

        async def stop(self):
            return self.health()

    monkeypatch.setattr(l2, 'ClobMarketCacheStream', RecoveredLaneStream)
    sink = l2.JsonlEventSink(tmp_path, clock=lambda: 1795112000.0)
    asyncio.run(l2.run_period(
        ['token'], sink=sink, status_path=tmp_path / 'status.json',
        period_seconds=0.01, max_assets_per_shard=10, ready_timeout=1.0,
        fee_schedules={'token': FEE}, universe_metadata={
            'exists': True, 'mtime_epoch': l2.time.time() - 1.0},
        replicas_per_shard=2, replica_reorder_ms=5000))
    sink.close()
    status = json.loads((tmp_path / 'status.json').read_text())
    assert status['replicas_per_shard'] == 2
    assert status['physical_disconnects'] == 1
    assert status['stream_config']['merge_order_scope'] == (
        'per_token_server_time')
    assert status['recovered_transport_losses'] == 1
    assert status['uncovered_transport_losses'] == 0
    assert status['redundancy_ready'] is True
    assert status['continuity_events'][0]['covered'] is True
    stop = [json.loads(line) for path in tmp_path.glob('events_*.jsonl')
            for line in path.read_text().splitlines()
            if json.loads(line).get('boundary') == 'stop'][-1]
    assert stop['health']['recovered_transport_losses'] == 1
