from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

import clob_book_cache as cache_mod
import clob_market_cache_stream as stream_mod


TOKEN_A = '111'
TOKEN_B = '222'
COND = '0x' + 'ab' * 32
FEE_SCHEDULE = {
    'rate': 0.05,
    'exponent': 1,
    'takerOnly': True,
    'rebateRate': 0.25,
}


def _book(token, *, ts=1_700_000_000_000, bid='.40', bid_size='5',
          ask='.45', ask_size='7'):
    return {
        'event_type': 'book', 'asset_id': token, 'market': COND,
        'timestamp': str(ts), 'tick_size': '0.01', 'min_order_size': '5',
        'bids': [{'price': bid, 'size': bid_size}],
        'asks': [{'price': ask, 'size': ask_size}],
    }


class FakeWebSocket:
    def __init__(self, messages=(), *, stay_open=True):
        self.messages = list(messages)
        self.sent = []
        self.closed = asyncio.Event()
        self.stay_open = stay_open

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.messages:
            return json.dumps(self.messages.pop(0))
        if self.stay_open:
            await self.closed.wait()
        raise StopAsyncIteration

    async def close(self):
        self.closed.set()


def _connector(sockets, uris=None):
    index = {'value': 0}

    @asynccontextmanager
    async def connect_fn(uri, *, proxy, **kwargs):
        if uris is not None:
            uris.append((uri, proxy))
        position = index['value']
        index['value'] += 1
        if position >= len(sockets):
            raise AssertionError('unexpected extra connection')
        yield sockets[position]

    return connect_fn


def _stream(cache, shards, sockets, **kwargs):
    return stream_mod.ClobMarketCacheStream(
        cache, shards, connect_fn=_connector(sockets), proxy='http://proxy',
        ready_timeout=1.0, ready_poll=0.01, reconnect_backoff=0.0,
        **kwargs)


def test_start_sends_level_two_initial_dump_and_marks_cache_ready():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket([_book(TOKEN_A), _book(TOKEN_B)], stay_open=True)
        uris = []
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A, TOKEN_B]],
            connect_fn=_connector([ws], uris), proxy='http://proxy',
            ready_timeout=1.0, ready_poll=0.01, reconnect_backoff=0.0)
        summary = await stream.start()
        try:
            assert uris == [(stream_mod.DEFAULT_WS_URL, 'http://proxy')]
            assert ws.sent == [{
                'type': 'market',
                'assets_ids': [TOKEN_A, TOKEN_B],
                'initial_dump': True,
                'level': 2,
                'custom_feature_enabled': False,
            }]
            assert cache.ready_tokens() == [TOKEN_A, TOKEN_B]
            assert summary['ready_tokens'] == 2
            assert stream.health()['shards'][0]['generation'] == 1
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_start_limits_concurrent_cold_handshakes():
    """Ten simultaneous proxy handshakes can starve a slow route.

    The connection semaphore must be released after the handshake completes,
    not held for the lifetime of the stream, so established shards can keep
    consuming while the next bounded group connects.
    """
    async def scenario():
        tokens = [f'token-{index}' for index in range(4)]
        sockets = [
            FakeWebSocket([_book(token)], stay_open=True)
            for token in tokens
        ]
        active = 0
        maximum = 0

        @asynccontextmanager
        async def connect_fn(uri, *, proxy, **kwargs):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            try:
                await asyncio.sleep(0.02)
                # Model websockets.connect: __aenter__ returns once the
                # handshake is complete, before the socket is consumed.
                active -= 1
                yield sockets.pop(0)
            finally:
                if active:
                    active -= 1

        cache = cache_mod.BookCache()
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[token] for token in tokens], connect_fn=connect_fn,
            proxy='http://proxy', ready_timeout=0.2, ready_poll=0.01,
            connect_timeout=1.0, start_stagger=0, reconnect_backoff=0.0,
            max_concurrent_connects=2)
        await stream.start(wait_for_ready=False)
        try:
            assert maximum == 2
            assert all(row['ever_connected'] for row in stream.health()['shards'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_stream_audits_genuine_stale_full_book_without_cache_rejection():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket([
            _book(TOKEN_A, ts=1_700_000_002_000),
            _book(TOKEN_A, ts=1_699_999_900_000, bid='.30', ask='.35'),
        ], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [ws])
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                # Wait for the second (stale) book to be processed as well;
                # checking the timestamp alone can stop after the first row.
                if stream.health()['stale_cache_skips'] >= 1:
                    break
                await asyncio.sleep(0.01)
            health = stream.health()
            assert health['cache_rejections'] == 0
            assert health['stale_cache_skips'] == 1
            assert health['stale_cache_skip_reasons'] == {'stale_snapshot': 1}
            assert cache.snapshot(TOKEN_A)['book_timestamp_ms'] == 1_700_000_002_000
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_stream_keeps_genuine_cache_rejection_as_failure():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket([_book('unregistered')], stay_open=False)
        stream = _stream(cache, [[TOKEN_A]], [ws])
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                if stream.health()['cache_rejections']:
                    break
                await asyncio.sleep(0.01)
            health = stream.health()
            assert health['cache_rejections'] == 1
            assert health['cache_rejection_reasons'] == {
                'unregistered_or_stale_generation': 1}
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_stream_registers_fee_schedule_before_initial_book():
    async def scenario():
        cache = cache_mod.BookCache()
        stream = _stream(
            cache, [[TOKEN_A]], [FakeWebSocket([_book(TOKEN_A)], stay_open=True)],
            fee_schedules={TOKEN_A: FEE_SCHEDULE})
        await stream.start()
        try:
            snapshot = cache.snapshot(TOKEN_A)
            assert snapshot['fee_schedule'] == FEE_SCHEDULE
            assert snapshot['fee_schedule_source'] == 'registered_point_in_time'
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_event_envelopes_carry_one_durable_stream_session_id():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        rows = []
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]), proxy='http://proxy',
            ready_timeout=1.0, ready_poll=0.01, reconnect_backoff=0.0,
            event_sink=rows.append, session_id='session-test-1')
        await stream.start()
        try:
            assert rows
            assert {row['session_id'] for row in rows} == {'session-test-1'}
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_rejects_more_than_2000_assets_and_duplicate_assets():
    with pytest.raises(ValueError, match='2000'):
        stream_mod.ClobMarketCacheStream(
            cache_mod.BookCache(), [[str(i) for i in range(2001)]],
            connect_fn=lambda **kwargs: None)
    with pytest.raises(ValueError, match='duplicate'):
        stream_mod.ClobMarketCacheStream(
            cache_mod.BookCache(), [[TOKEN_A], [TOKEN_A]],
            connect_fn=lambda **kwargs: None)


def test_disconnect_invalidates_generation_and_reconnects_with_fresh_dump():
    async def scenario():
        cache = cache_mod.BookCache()
        first = FakeWebSocket([_book(TOKEN_A, bid='.30')], stay_open=False)
        second = FakeWebSocket(
            [_book(TOKEN_A, bid='.35', ts=1_700_000_010_000)], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [first, second])
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                snap = cache.snapshot(TOKEN_A)
                if snap and snap['ready'] and snap['generation'] == 2:
                    break
                await asyncio.sleep(0.01)
            snap = cache.snapshot(TOKEN_A)
            assert snap['ready'] is True
            assert snap['generation'] == 2
            assert snap['best_bid'] == '0.35'
            health = stream.health()
            assert health['reconnects'] == 1
            assert health['gaps'] == 1
            assert second.sent[0]['initial_dump'] is True
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_initial_connect_reset_is_startup_retry_not_session_reconnect():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        attempts = {'n': 0}

        @asynccontextmanager
        async def connect_then_succeed(uri, *, proxy, **kwargs):
            attempts['n'] += 1
            if attempts['n'] == 1:
                raise ConnectionResetError('cold route reset')
            yield ws

        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=connect_then_succeed,
            proxy='http://proxy', ready_timeout=1.0, ready_poll=0.01,
            reconnect_backoff=0.0)
        await stream.start()
        try:
            health = stream.health()
            assert attempts['n'] == 2
            assert cache.snapshot(TOKEN_A)['ready'] is True
            assert health['reconnects'] == 0
            assert health['gaps'] == 0
            assert any(row.get('kind') == 'connection'
                       for row in health['errors'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_non_object_frame_is_counted_without_killing_shard():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket(['not-an-event', _book(TOKEN_A)], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [ws])
        await stream.start()
        try:
            assert cache.snapshot(TOKEN_A)['ready'] is True
            assert stream.health()['parse_errors'] == 1
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_event_sink_persists_book_price_change_and_trade_events():
    async def scenario():
        cache = cache_mod.BookCache()
        received = []
        trade = {
            'event_type': 'last_trade_price', 'asset_id': TOKEN_A,
            'market': COND, 'timestamp': '1700000002000', 'price': '.41',
            'size': '3', 'side': 'BUY', 'fee_rate_bps': '5',
        }
        change = {
            'event_type': 'price_change', 'market': COND,
            'timestamp': '1700000001000',
            'price_changes': [{
                'asset_id': TOKEN_A, 'price': '.45', 'size': '8',
                'side': 'SELL',
            }],
        }
        ws = FakeWebSocket([_book(TOKEN_A), change, trade], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [ws],
                         event_sink=received.append)
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                if len(received) >= 3:
                    break
                await asyncio.sleep(0.01)
            assert [row['event']['event_type'] for row in received] == [
                'book', 'price_change', 'last_trade_price']
            assert all(row['schema'] == 'poly_weather.clob_market_event_v1'
                       for row in received)
            assert all(row['shard'] == 0 for row in received)
            assert all(row['generation'] == 1 for row in received)
            assert stream.health()['event_types']['last_trade_price'] == 1
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_tick_size_change_is_persisted_and_applied_to_cache():
    async def scenario():
        cache = cache_mod.BookCache()
        received = []
        tick = {
            'event_type': 'tick_size_change', 'asset_id': TOKEN_A,
            'market': COND, 'timestamp': '1700000002000',
            'old_tick_size': '0.01', 'new_tick_size': '0.001',
        }
        ws = FakeWebSocket([_book(TOKEN_A), tick], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [ws],
                         event_sink=received.append)
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                snap = cache.snapshot(TOKEN_A)
                if snap and snap['tick_size'] == '0.001':
                    break
                await asyncio.sleep(0.01)
            assert cache.snapshot(TOKEN_A)['tick_size'] == '0.001'
            assert [row['event']['event_type'] for row in received] == [
                'book', 'tick_size_change']
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_event_sink_failure_fails_closed_and_is_visible():
    async def scenario():
        cache = cache_mod.BookCache()
        ws = FakeWebSocket([_book(TOKEN_A)], stay_open=True)

        def fail(_row):
            raise OSError('disk full')

        stream = _stream(cache, [[TOKEN_A]], [ws], event_sink=fail)
        await stream.start(wait_for_ready=False)
        try:
            await asyncio.sleep(0.05)
            health = stream.health()
            assert health['persistence_errors'] == 1
            assert health['errors'][0]['kind'] == 'event_sink'
            assert cache.snapshot(TOKEN_A)['ready'] is False
        finally:
            await stream.stop()
    asyncio.run(scenario())


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeHttp:
    def __init__(self, books, *, on_request=None):
        self.books = books
        self.on_request = on_request
        self.calls = []

    async def post(self, url, *, json, timeout):
        self.calls.append((url, json, timeout))
        if self.on_request:
            self.on_request()
        return FakeResponse(self.books)


def _ready_cache():
    cache = cache_mod.BookCache()
    cache.register_tokens([TOKEN_A], shard=0, generation=1)
    cache.apply_book(_book(TOKEN_A), shard=0, generation=1, received_ts=10.0)
    return cache


def test_validate_tokens_compares_stable_cache_to_batch_rest_books():
    async def scenario():
        cache = _ready_cache()
        client = FakeHttp([{
            'asset_id': TOKEN_A, 'market': COND, 'timestamp': '1700000000000',
            'tick_size': '0.01',
            'bids': [{'price': '.40', 'size': '5'}],
            'asks': [{'price': '.45', 'size': '7'}],
        }])
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=lambda **kwargs: None)
        result = await stream.validate_tokens([TOKEN_A], client)
        assert result['summary'] == {
            'requested': 1, 'compared': 1, 'matched': 1,
            'mismatched': 0, 'mutated': 0, 'unavailable': 0, 'errors': 0,
        }
        assert result['rows'][0]['status'] == 'match'
        assert client.calls[0][0] == 'https://clob.polymarket.com/books'
        assert client.calls[0][1] == [{'token_id': TOKEN_A}]
    asyncio.run(scenario())


def test_validate_tokens_reports_mismatch_and_mutation():
    async def scenario():
        cache = _ready_cache()
        mismatch = FakeHttp([{
            'asset_id': TOKEN_A, 'market': COND, 'timestamp': '1700000000000',
            'tick_size': '0.01',
            'bids': [{'price': '.41', 'size': '5'}],
            'asks': [{'price': '.45', 'size': '7'}],
        }])
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=lambda **kwargs: None)
        result = await stream.validate_tokens([TOKEN_A], mismatch)
        assert result['rows'][0]['status'] == 'mismatch'
        assert result['rows'][0]['mismatch_fields'] == ['best_bid']

        def mutate():
            cache.apply_price_change({
                'event_type': 'price_change', 'market': COND,
                'timestamp': '1700000001000',
                'price_changes': [{
                    'asset_id': TOKEN_A, 'price': '.45', 'size': '8',
                    'side': 'SELL',
                }],
            }, shard=0, generation=1, received_ts=11.0)

        cache = _ready_cache()
        mutated = FakeHttp([{
            'asset_id': TOKEN_A, 'market': COND, 'timestamp': '1700000000000',
            'tick_size': '0.01',
            'bids': [{'price': '.40', 'size': '5'}],
            'asks': [{'price': '.45', 'size': '7'}],
        }], on_request=mutate)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=lambda **kwargs: None)
        result = await stream.validate_tokens([TOKEN_A], mutated)
        assert result['rows'][0]['status'] == 'mutated'
        assert result['summary']['mutated'] == 1
    asyncio.run(scenario())


def test_protocol_keepalive_timeout_records_close_code_and_reconnects():
    async def scenario():
        cache = cache_mod.BookCache()

        class KeepaliveTimeoutWebSocket(FakeWebSocket):
            async def __anext__(self):
                raise stream_mod.websockets.ConnectionClosed(
                    rcvd=stream_mod.websockets.frames.Close(
                        1011, 'keepalive ping timeout'),
                    sent=None)

        ws = KeepaliveTimeoutWebSocket()
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=0.1, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=60.0)
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                health = stream.health()
                if health['errors']:
                    break
                await asyncio.sleep(0.01)
            errors = stream.health()['errors']
            assert any('code=1011' in row.get('error', '') for row in errors)
            assert any('keepalive ping timeout' in row.get('error', '')
                       for row in errors)
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_market_stream_sends_application_ping_and_accepts_pong():
    async def scenario():
        cache = cache_mod.BookCache()
        sent = []
        pong_delivered = False

        class HeartbeatWebSocket(FakeWebSocket):
            async def send(self, raw):
                sent.append(raw)

            def __aiter__(self):
                return self

            async def __anext__(self):
                nonlocal pong_delivered
                if self.messages:
                    return json.dumps(self.messages.pop(0))
                if not pong_delivered:
                    pong_delivered = True
                    return 'PONG'
                await self.closed.wait()
                raise StopAsyncIteration

        ws = HeartbeatWebSocket([_book(TOKEN_A)], stay_open=True)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=1.0, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.01)
        await stream.start()
        try:
            for _ in range(200):
                health = stream.health()
                if health['heartbeats_sent'] and health['pongs_received']:
                    break
                await asyncio.sleep(0.01)
            assert sent.count('PING') >= 1
            health = stream.health()
            assert health['heartbeats_sent'] >= 1
            assert health['pongs_received'] >= 1
            assert health['parse_errors'] == 0
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_market_stream_shards_before_single_socket_overload():
    async def scenario():
        cache = cache_mod.BookCache()
        tokens = [str(i) for i in range(401)]
        shards = stream_mod.ClobMarketCacheStream.build_balanced_shards(
            tokens, max_assets_per_shard=200)
        assert [len(shard) for shard in shards] == [200, 200, 1]
        assert sorted(token for shard in shards for token in shard) == sorted(tokens)
        assert len({token for shard in shards for token in shard}) == len(tokens)
    asyncio.run(scenario())


def test_stream_stop_closes_sockets_concurrently_within_shutdown_budget():
    async def scenario():
        cache = cache_mod.BookCache()
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A], [TOKEN_B]], connect_fn=lambda **kwargs: None,
            socket_close_timeout=0.3)

        class SlowClose:
            def __init__(self):
                self.closed = False

            async def close(self):
                await asyncio.sleep(0.2)
                self.closed = True

        sockets = {0: SlowClose(), 1: SlowClose()}
        stream._sockets.update(sockets)
        started = asyncio.get_running_loop().time()
        await stream.stop()
        elapsed = asyncio.get_running_loop().time() - started
        assert all(socket.closed for socket in sockets.values())
        assert elapsed < 0.35

    asyncio.run(scenario())


def test_stream_stop_bounds_each_socket_close():
    async def scenario():
        cache = cache_mod.BookCache()
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A], [TOKEN_B]], connect_fn=lambda **kwargs: None,
            socket_close_timeout=0.05)

        class HungClose:
            async def close(self):
                await asyncio.sleep(10)

        stream._sockets.update({0: HungClose(), 1: HungClose()})
        started = asyncio.get_running_loop().time()
        await stream.stop()
        elapsed = asyncio.get_running_loop().time() - started
        assert elapsed < 0.25

    asyncio.run(scenario())


def test_connection_close_records_websocket_close_code_and_reason():
    async def scenario():
        cache = cache_mod.BookCache()

        class ClosingWebSocket(FakeWebSocket):
            async def __anext__(self):
                raise stream_mod.websockets.ConnectionClosed(
                    rcvd=stream_mod.websockets.frames.Close(1006, 'abnormal'),
                    sent=None)

        ws = ClosingWebSocket()
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=0.1, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=60.0)
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                health = stream.health()
                if health['errors']:
                    break
                await asyncio.sleep(0.01)
            errors = stream.health()['errors']
            assert any('code=1006' in row.get('error', '') for row in errors)
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_market_stream_keeps_live_data_connection_when_pong_is_delayed():
    async def scenario():
        cache = cache_mod.BookCache()

        class LiveButNoPong(FakeWebSocket):
            async def send(self, raw):
                self.sent.append(raw)

            async def __anext__(self):
                # Keep producing data longer than the PONG deadline.  A live
                # market stream must not be killed merely because the control
                # reply was delayed by the server.
                await asyncio.sleep(0.02)
                self.messages.append(_book(TOKEN_A))
                return json.dumps(self.messages.pop(0))

        ws = LiveButNoPong([_book(TOKEN_A)])
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=1.0, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.01,
            heartbeat_timeout=0.03)
        await stream.start()
        try:
            await asyncio.sleep(0.15)
            health = stream.health()
            assert health['heartbeats_sent'] >= 1
            assert health['gaps'] == 0
            assert not any(row.get('kind') == 'heartbeat'
                           for row in health['errors'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_heartbeat_evidence_is_scoped_per_shard():
    async def scenario():
        cache = cache_mod.BookCache()

        class DataOnlyWebSocket(FakeWebSocket):
            async def send(self, raw):
                self.sent.append(raw)

            def __aiter__(self):
                return self

            async def __anext__(self):
                if self.messages:
                    return json.dumps(self.messages.pop(0))
                await asyncio.sleep(0.01)
                return json.dumps(_book(TOKEN_A if self is ws0 else TOKEN_B))

        ws0 = DataOnlyWebSocket([_book(TOKEN_A)], stay_open=True)
        ws1 = DataOnlyWebSocket([_book(TOKEN_B)], stay_open=True)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A], [TOKEN_B]],
            connect_fn=_connector([ws0, ws1]),
            proxy='http://proxy', ready_timeout=1.0, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.01,
            heartbeat_timeout=0.03)
        await stream.start()
        try:
            for _ in range(100):
                health = stream.health()
                if (health['shards'][0]['heartbeats_sent'] >= 1
                        and health['shards'][1]['heartbeats_sent'] >= 1):
                    break
                await asyncio.sleep(0.01)
            health = stream.health()
            assert health['shards'][0]['heartbeats_sent'] >= 1
            assert health['shards'][1]['heartbeats_sent'] >= 1
            assert health['shards'][0]['last_received_ts'] is not None
            assert health['shards'][1]['last_received_ts'] is not None
            assert health['gaps'] == 0
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_quiet_shard_survives_beyond_legacy_twelve_second_deadline():
    async def scenario():
        cache = cache_mod.BookCache()

        class QuietWebSocket(FakeWebSocket):
            async def send(self, raw):
                self.sent.append(raw)

            async def __anext__(self):
                # No data and no PONG.  The old 12-second policy would close
                # this socket; the stream must keep it open through at least
                # two heartbeat intervals unless the silence reaches the
                # explicit grace period.
                await self.closed.wait()
                raise StopAsyncIteration

        ws = QuietWebSocket([_book(TOKEN_A)], stay_open=True)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=0.1, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.05,
            heartbeat_timeout=0.2)
        await stream.start(wait_for_ready=False)
        try:
            await asyncio.sleep(0.15)
            health = stream.health()
            assert health['heartbeats_sent'] >= 2
            assert health['gaps'] == 0
            assert not any(row.get('kind') == 'heartbeat'
                           for row in health['errors'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_heartbeat_timeout_defaults_to_180_seconds():
    cache = cache_mod.BookCache()
    stream = stream_mod.ClobMarketCacheStream(
        cache, [[TOKEN_A]], connect_fn=lambda *a, **k: None)
    assert stream.heartbeat_interval == 10.0
    assert stream.heartbeat_timeout == 180.0


def test_legacy_heartbeat_timeout_still_closes_after_explicit_grace():
    async def scenario():
        cache = cache_mod.BookCache()

        class SilentWebSocket(FakeWebSocket):
            async def send(self, raw):
                self.sent.append(raw)

            async def __anext__(self):
                await self.closed.wait()
                raise StopAsyncIteration

        ws = SilentWebSocket([], stay_open=True)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=0.1, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.01,
            heartbeat_timeout=0.05)
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                if stream.health()['gaps']:
                    break
                await asyncio.sleep(0.01)
            assert stream.health()['gaps'] >= 1
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_heartbeat_timeout_starts_from_last_successful_ping():
    async def scenario():
        cache = cache_mod.BookCache()

        class DataSocket(FakeWebSocket):
            async def send(self, raw):
                # Simulate a live shard that emits data but withholds PONG.
                self.sent.append(raw)

            async def __anext__(self):
                await asyncio.sleep(0.01)
                return json.dumps(_book(TOKEN_A, ts=1_700_000_000_000))

        ws = DataSocket([_book(TOKEN_A)], stay_open=True)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=1.0, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.05,
            heartbeat_timeout=0.12)
        await stream.start()
        try:
            await asyncio.sleep(0.35)
            health = stream.health()
            assert health['heartbeats_sent'] >= 2
            assert health['gaps'] == 0
            assert not any(row.get('kind') == 'heartbeat'
                           for row in health['errors'])
            assert health['shards'][0]['last_ping_sent_ts'] is not None
            assert health['shards'][0]['last_data_ts'] is not None
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_market_stream_heartbeat_timeout_closes_silent_connection():
    async def scenario():
        cache = cache_mod.BookCache()

        class SilentWebSocket(FakeWebSocket):
            async def send(self, raw):
                self.sent.append(raw)

        ws = SilentWebSocket([_book(TOKEN_A)], stay_open=True)
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=_connector([ws]),
            proxy='http://proxy', ready_timeout=1.0, ready_poll=0.01,
            reconnect_backoff=0.0, heartbeat_interval=0.01,
            heartbeat_timeout=0.02)
        await stream.start()
        try:
            for _ in range(200):
                health = stream.health()
                if any(row.get('kind') == 'heartbeat'
                       for row in health['errors']):
                    break
                await asyncio.sleep(0.01)
            health = stream.health()
            assert ws.sent.count('PING') >= 1
            assert health['pongs_received'] == 0
            assert any(row.get('kind') == 'heartbeat'
                       and 'timed out' in str(row.get('error'))
                       for row in health['errors'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_start_fails_fast_when_shard_cannot_connect():
    async def scenario():
        cache = cache_mod.BookCache()

        @asynccontextmanager
        async def never_connect(uri, *, proxy, **kwargs):
            raise ConnectionError('dns route down')
            yield  # pragma: no cover

        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=never_connect,
            proxy=None, ready_timeout=5.0, ready_poll=0.01,
            reconnect_backoff=0.0, connect_timeout=0.05)
        started = __import__('time').monotonic()
        health = await stream.start()
        elapsed = __import__('time').monotonic() - started
        try:
            assert elapsed < 1.0
            assert health['ready_tokens'] == 0
            assert any(row.get('error') == 'shard did not start'
                       for row in health['errors'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_startup_readiness_timeout_is_not_retained_after_tokens_become_ready():
    async def scenario():
        cache = cache_mod.BookCache()
        stream = stream_mod.ClobMarketCacheStream(
            cache, [[TOKEN_A]], connect_fn=lambda *a, **k: None,
            ready_timeout=0.01, ready_poll=0.001)

        async def delayed_ready():
            await asyncio.sleep(0.03)
            cache.register_tokens([TOKEN_A], shard=0, generation=1)
            cache.apply_book(_book(TOKEN_A), shard=0, generation=1,
                             received_ts=1.0)

        task = asyncio.create_task(delayed_ready())
        try:
            stream._running = True
            stream.cache.register_tokens([TOKEN_A], shard=0, generation=1)
            ready = await stream._wait_ready(0)
            assert ready is False
            stream._record_error(0, 'startup', 'initial books incomplete')
            await task
            stream._clear_resolved_startup_errors()
            health = stream.health()
            assert not any(row.get('error') == 'initial books incomplete'
                           for row in health['errors'])
            assert health['shards'][0]['errors'] == 0
            assert health['shards'][0]['startup_errors'] == 0
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_resolved_startup_clear_does_not_hide_transport_errors():
    cache = cache_mod.BookCache()
    stream = stream_mod.ClobMarketCacheStream(
        cache, [[TOKEN_A]], connect_fn=lambda *a, **k: None)
    stream._running = True
    cache.register_tokens([TOKEN_A], shard=0, generation=1)
    cache.apply_book(_book(TOKEN_A), shard=0, generation=1,
                     received_ts=1.0)
    stream._record_error(0, 'startup', 'initial books incomplete')
    stream._record_error(0, 'connection', 'transport reset')
    stream._clear_resolved_startup_errors()
    health = stream.health()
    assert health['shards'][0]['startup_errors'] == 0
    assert health['shards'][0]['errors'] == 1
    assert any(row.get('kind') == 'connection' for row in health['errors'])


def test_empty_connection_error_still_records_exception_type():
    cache = cache_mod.BookCache()
    stream = stream_mod.ClobMarketCacheStream(
        cache, [[TOKEN_A]], connect_fn=lambda *a, **k: None,
        reconnect_backoff=0.0)
    stream._record_error(0, 'connection', ConnectionResetError())
    row = stream.health()['errors'][-1]
    assert row['error']
    assert 'ConnectionResetError' in row['error']


def test_disconnect_preserves_websocket_close_code_and_reason():
    async def scenario():
        cache = cache_mod.BookCache()
        first = FakeWebSocket([_book(TOKEN_A)], stay_open=False)
        first.close_code = 1012
        first.close_reason = 'service restart'
        second = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [first, second])
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(200):
                errors = stream.health()['errors']
                if errors:
                    break
                await asyncio.sleep(0.01)
            errors = stream.health()['errors']
            assert errors
            message = errors[0]['error']
            assert 'market stream closed' in message
            assert 'code=1012' in message
            assert 'reason=service restart' in message
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_add_shard_appends_late_join_without_touching_existing_shard():
    async def scenario():
        cache = cache_mod.BookCache()
        first = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        late = FakeWebSocket([_book(TOKEN_B)], stay_open=True)
        stream = _stream(cache, [[TOKEN_A]], [first, late])
        await stream.start()
        try:
            before = stream.health()
            assert before['shards'][0]['generation'] == 1

            health = await stream.add_shard(
                [TOKEN_B], fee_schedules={TOKEN_B: FEE_SCHEDULE})

            assert len(health['shards']) == 2
            assert health['shards'][0]['generation'] == 1
            assert health['shards'][1]['generation'] == 1
            assert cache.ready_tokens() == [TOKEN_A, TOKEN_B]
            assert first.sent == [{
                'type': 'market',
                'assets_ids': [TOKEN_A],
                'initial_dump': True,
                'level': 2,
                'custom_feature_enabled': False,
            }]
            assert late.sent == [{
                'type': 'market',
                'assets_ids': [TOKEN_B],
                'initial_dump': True,
                'level': 2,
                'custom_feature_enabled': False,
            }]
            assert health['reconnects'] == 0
            assert health['gaps'] == 0
            with pytest.raises(ValueError, match='already registered'):
                await stream.add_shard([TOKEN_A])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_redundant_lane_server_close_keeps_logical_shard_continuous():
    async def scenario():
        cache = cache_mod.BookCache()
        initial = _book(TOKEN_A)
        primary = FakeWebSocket([initial], stay_open=True)
        standby = FakeWebSocket([initial], stay_open=True)
        replacement = FakeWebSocket([initial], stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]], [primary, standby, replacement],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0)
        await stream.start()
        try:
            before = stream.health()
            assert before['redundancy_ready'] is True
            assert before['shards'][0]['ready_lanes'] == 2
            assert before['shards'][0]['generation'] == 1

            primary.close_code = 1001
            primary.close_reason = 'server shutting down'
            await primary.close()
            for _ in range(200):
                health = stream.health()
                if health['recovered_transport_losses'] >= 1:
                    break
                await asyncio.sleep(0.01)
            health = stream.health()

            assert health['gaps'] == 0
            assert health['reconnects'] == 0
            assert health['errors'] == []
            assert health['recovered_transport_losses'] == 1
            assert health['physical_disconnects'] == 1
            assert health['shards'][0]['generation'] == 1
            assert health['continuity_events'][0]['covered'] is True
            assert health['continuity_events'][0]['close_code'] == 1001
            assert cache.snapshot(TOKEN_A)['ready'] is True
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_loss_of_final_ready_lane_still_fails_closed():
    async def scenario():
        cache = cache_mod.BookCache()
        initial = _book(TOKEN_A)
        first = FakeWebSocket([initial], stay_open=True)
        second = FakeWebSocket([initial], stay_open=True)
        reconnect = FakeWebSocket([], stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]], [first, second, reconnect],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0)
        await stream.start()
        try:
            first.close_code = 1001
            first.close_reason = 'server shutting down'
            await first.close()
            for _ in range(200):
                if stream.health()['recovered_transport_losses']:
                    break
                await asyncio.sleep(0.01)

            second.close_code = 1001
            second.close_reason = 'server shutting down'
            await second.close()
            for _ in range(200):
                health = stream.health()
                if health['gaps']:
                    break
                await asyncio.sleep(0.01)
            health = stream.health()

            assert health['gaps'] == 1
            assert health['reconnects'] >= 1
            assert health['uncovered_transport_losses'] == 1
            assert health['shards'][0]['generation'] == 2
            assert any('code=1001' in row.get('error', '')
                       for row in health['errors'])
            assert any(row.get('covered') is False
                       for row in health['continuity_events'])
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_redundancy_ready_requires_complete_books_on_both_lanes():
    async def scenario():
        cache = cache_mod.BookCache()
        ready = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        incomplete = FakeWebSocket([], stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]], [ready, incomplete],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0)
        await stream.start(wait_for_ready=False)
        try:
            for _ in range(100):
                if cache.ready_tokens():
                    break
                await asyncio.sleep(0.01)
            health = stream.health()
            assert health['redundancy_ready'] is False
            assert health['shards'][0]['ready_lanes'] == 1
            assert health['shards'][0]['replicas'] == 2
            assert health['physical_connections'] == 2
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_duplicate_frames_from_two_lanes_are_persisted_once():
    async def scenario():
        cache = cache_mod.BookCache()
        received = []
        book = _book(TOKEN_A)
        change = {
            'event_type': 'price_change', 'market': COND,
            'timestamp': '1700000001000',
            'price_changes': [{
                'asset_id': TOKEN_A, 'price': '.45', 'size': '8',
                'side': 'SELL', 'hash': 'change-a',
            }],
        }
        first = FakeWebSocket([book, change], stay_open=True)
        second = FakeWebSocket([book, change], stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]], [first, second],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0, event_sink=received.append)
        await stream.start()
        try:
            for _ in range(200):
                if len(received) >= 2:
                    break
                await asyncio.sleep(0.01)
            assert [row['event']['event_type'] for row in received] == [
                'book', 'price_change']
            assert stream.health()['replica_duplicates'] >= 2
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_late_shard_opens_two_redundant_lanes():
    async def scenario():
        cache = cache_mod.BookCache()
        first = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        first_standby = FakeWebSocket([_book(TOKEN_A)], stay_open=True)
        late = FakeWebSocket([_book(TOKEN_B)], stay_open=True)
        late_standby = FakeWebSocket([_book(TOKEN_B)], stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]],
            [first, first_standby, late, late_standby],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0)
        await stream.start()
        try:
            health = await stream.add_shard(
                [TOKEN_B], fee_schedules={TOKEN_B: FEE_SCHEDULE})
            assert len(health['shards']) == 2
            assert all(row['replicas'] == 2 for row in health['shards'])
            assert all(row['ready_lanes'] == 2 for row in health['shards'])
            assert health['redundancy_ready'] is True
            assert health['physical_connections'] == 4
            assert cache.ready_tokens() == [TOKEN_A, TOKEN_B]
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_reordered_startup_waits_for_both_lane_bootstrap_books():
    async def scenario():
        cache = cache_mod.BookCache()

        class DelayedBookWebSocket(FakeWebSocket):
            async def __anext__(self):
                if self.messages:
                    await asyncio.sleep(0.06)
                return await super().__anext__()

        first = FakeWebSocket([
            _book(TOKEN_A, ts=1_700_000_002_000)],
            stay_open=True)
        second = DelayedBookWebSocket([
            _book(TOKEN_A, ts=1_700_000_001_000)],
            stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]], [first, second],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0)
        await stream.start()
        try:
            await asyncio.sleep(0.1)
            health = stream.health()
            assert health['redundancy_ready'] is True
            assert health['errors'] == []
            assert health['shards'][0]['ready_lanes'] == 2
            # Cross-lane emission is in server time: the delayed lane's older
            # bootstrap is the causally first event.  The stream must not
            # discard it merely because lane 0's newer dump arrived first.
            assert cache.snapshot(TOKEN_A)['book_timestamp_ms'] == (
                1_700_000_001_000)
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_flush_rechecks_replacement_bootstrap_after_deltas_advance():
    cache = cache_mod.BookCache()
    cache.register_tokens([TOKEN_A], shard=0, generation=1)
    cache.apply_book(
        _book(TOKEN_A, ts=1_700_000_002_000),
        shard=0, generation=1, received_ts=100.0)
    events = []
    stream = _stream(
        cache, [[TOKEN_A]], [],
        replicas_per_shard=2, replica_reorder_ms=5_000,
        event_sink=events.append)
    stream._lane_health[(0, 1)]['connections'] = 2

    stale_bootstrap = _book(
        TOKEN_A, ts=1_700_000_001_500, bid='.35', ask='.45')
    stream._apply_item(
        stale_bootstrap, shard=0, lane_id=1, generation=1,
        received_ts=110.0, source_received_ts=109.9)

    assert events == []
    assert cache.stats()['stale_changes'] == 0
    assert cache.snapshot(TOKEN_A)['book_timestamp_ms'] == (
        1_700_000_002_000)
    assert stream.health()['replica_bootstrap_superseded'] == 1


def test_covered_lane_replacement_ignores_older_bootstrap_book():
    async def scenario():
        cache = cache_mod.BookCache()
        current = _book(TOKEN_A, ts=1_700_000_002_000)
        older = _book(
            TOKEN_A, ts=1_700_000_001_000, bid='.35', ask='.45')
        first = FakeWebSocket([current], stay_open=True)
        survivor = FakeWebSocket([current], stay_open=True)
        replacement = FakeWebSocket([older], stay_open=True)
        stream = _stream(
            cache, [[TOKEN_A]], [first, survivor, replacement],
            replicas_per_shard=2, replica_reorder_ms=0,
            heartbeat_interval=60.0)
        await stream.start()
        try:
            first.close_code = 1001
            first.close_reason = 'server shutting down'
            await first.close()
            for _ in range(200):
                health = stream.health()
                if (health['recovered_transport_losses'] >= 1
                        and health['lane_reconnects'] >= 1):
                    break
                await asyncio.sleep(0.01)
            health = stream.health()
            assert health['gaps'] == 0
            assert health['reconnects'] == 0
            assert not any(row.get('kind') == 'merge'
                           for row in health['errors'])
            assert cache.snapshot(TOKEN_A)['book_timestamp_ms'] == (
                1_700_000_002_000)
        finally:
            await stream.stop()
    asyncio.run(scenario())


def test_redundant_start_flushes_only_after_all_shards_have_ready_lanes():
    cache = cache_mod.BookCache()
    cache.register_tokens([TOKEN_A], shard=0, generation=1)
    cache.register_tokens([TOKEN_B], shard=1, generation=1)
    clock = {'now': 10.0}
    stream = _stream(
        cache, [[TOKEN_A], [TOKEN_B]],
        [FakeWebSocket(stay_open=True) for _ in range(4)],
        replicas_per_shard=2, replica_reorder_ms=2_000,
        start_stagger=0, clock_fn=lambda: clock['now'])

    for lane in (0, 1):
        lane_health = stream._lane_health[(0, lane)]
        lane_health['generation'] = 1
        lane_health['connected'] = True
        lane_health['ready'] = True
        for shard in (0, 1):
            stream._lane_health[(shard, lane)]['generation'] = 1
            stream._lane_health[(shard, lane)]['connected'] = True
    stream._initialized_shards.add(0)
    stream._initialized_at[0] = 0.0
    stream._merger.submit(
        0, _book(TOKEN_A), lane_id=0, received_ts=0.0)

    # Shard 0 is ready, but starting its live watermark before every startup
    # lane has completed its bootstrap dump lets another lane's older backlog
    # arrive after the watermark and fail the merge.
    assert stream._flush_shard(0) == 0

    for lane in (0, 1):
        stream._mark_lane_book(1, lane, _book(TOKEN_B))
    assert stream._startup_barrier_at == 10.0
    assert stream._flush_shard(0) == 0

    clock['now'] = 12.0
    assert stream._flush_shard(0) == 1


def test_merge_failure_is_visible_as_a_fatal_nonrunning_stream():
    async def scenario():
        cache = cache_mod.BookCache()
        cache.register_tokens([TOKEN_A], shard=0, generation=1)
        stream = _stream(
            cache, [[TOKEN_A]], [FakeWebSocket(stay_open=True)],
            start_stagger=0, replica_reorder_ms=0)

        class FailingMerger:
            duplicates = 0

            def drain(self, shard, *, force=False):
                raise stream_mod.LateLaneEventError(
                    'unique lane event is older than watermark')

            def pending_total(self):
                return 0

        stream._merger = FailingMerger()
        task = asyncio.create_task(stream._flush_loop())
        for _ in range(100):
            if task.done():
                break
            await asyncio.sleep(0.01)
        assert task.done()
        health = stream.health()
        assert health['fatal_error'] == {
            'kind': 'merge',
            'error': 'unique lane event is older than watermark',
        }
        assert health['status'] == 'failed'
        await stream.stop()

    asyncio.run(scenario())


def test_redundant_stream_declares_per_token_merge_order_scope():
    cache = cache_mod.BookCache()
    stream = _stream(
        cache, [[TOKEN_A]], [FakeWebSocket(stay_open=True) for _ in range(2)],
        replicas_per_shard=2, replica_reorder_ms=5_000)

    health = stream.health()
    assert health['merge_order_scope'] == 'per_token_server_time'


def test_stale_lane_recovery_invalidates_only_affected_tokens_and_closes_lane():
    async def scenario():
        cache = cache_mod.BookCache()
        cache.register_tokens([TOKEN_A, TOKEN_B], shard=0, generation=1)
        for token in (TOKEN_A, TOKEN_B):
            cache.apply_book(_book(token), shard=0, generation=1,
                             received_ts=100.0)
        stream = _stream(
            cache, [[TOKEN_A, TOKEN_B]],
            [FakeWebSocket(stay_open=True), FakeWebSocket(stay_open=True)],
            replicas_per_shard=2, replica_reorder_ms=100,
            heartbeat_interval=60.0)
        for lane_id in (0, 1):
            lane = stream._lane_health[(0, lane_id)]
            lane['connected'] = True
            lane['ready'] = True
            lane['generation'] = 1
        lagging = FakeWebSocket(stay_open=True)
        stream._sockets[(0, 1)] = lagging

        error = stream_mod.LateLaneEventError(
            'unique lane event is older than the emitted token watermark: '
            'server_ts=1700000001500 watermark=1700000002000 '
            'token=111 event_type=price_change lanes=[1]',
            shard=0, lane_id=1, tokens=(TOKEN_A,),
            server_ts=1_700_000_001_500,
            watermark=1_700_000_002_000,
            event_type='price_change')
        await stream._recover_stale_lane(error)

        assert lagging.closed.is_set()
        assert stream._lane_health[(0, 1)]['pending_failure']['kind'] == (
            'stale_lane_backlog')
        assert cache.snapshot(TOKEN_A)['ready'] is False
        assert cache.snapshot(TOKEN_A)['error_reason'] == 'stale_lane_backlog'
        assert cache.repair_required_tokens() == [TOKEN_A]
        assert cache.snapshot(TOKEN_B)['ready'] is True
        health = stream.health()
        assert health['stale_lane_recoveries'] == 1
        assert health['errors'] == []
        assert health['fatal_error'] is None
        assert health['continuity_events'][-1]['covered'] is True
        assert health['continuity_events'][-1]['event'] == (
            'stale_lane_backlog_recovered')

    asyncio.run(scenario())


def test_recoverable_late_lane_error_does_not_poison_stream_fatal_state():
    async def scenario():
        cache = cache_mod.BookCache()
        cache.register_tokens([TOKEN_A], shard=0, generation=1)
        cache.apply_book(_book(TOKEN_A), shard=0, generation=1,
                         received_ts=100.0)
        stream = _stream(
            cache, [[TOKEN_A]],
            [FakeWebSocket(stay_open=True), FakeWebSocket(stay_open=True)],
            replicas_per_shard=2, replica_reorder_ms=100)
        for lane_id in (0, 1):
            lane = stream._lane_health[(0, lane_id)]
            lane['connected'] = True
            lane['ready'] = True
            lane['generation'] = 1
        stream._sockets[(0, 1)] = FakeWebSocket(stay_open=True)
        stream._initialized_shards.add(0)
        stream._initialized_at[0] = 0.0
        stream._startup_barrier_at = 0.0

        class OneLateMerger:
            duplicates = 0

            def __init__(self):
                self.raised = False

            def drain(self, shard, *, force=False):
                if not self.raised:
                    self.raised = True
                    raise stream_mod.LateLaneEventError(
                        'unique lane event is older than watermark: '
                        'server_ts=1700000001500 watermark=1700000002000',
                        shard=0, lane_id=1, tokens=(TOKEN_A,),
                        server_ts=1_700_000_001_500,
                        watermark=1_700_000_002_000,
                        event_type='price_change')
                return []

            def discard_lane(self, shard, lane_id):
                return 0

            def pending_total(self):
                return 0

        stream._merger = OneLateMerger()
        task = asyncio.create_task(stream._flush_loop())
        for _ in range(100):
            if stream.health()['stale_lane_recoveries'] == 1:
                break
            await asyncio.sleep(0.01)
        assert not task.done()
        health = stream.health()
        assert health['fatal_error'] is None
        assert health['errors'] == []
        assert health['stale_lane_recoveries'] == 1
        stream._stop_event.set()
        await task

    asyncio.run(scenario())


def test_barrier_stall_recovery_recycles_lagging_lane_without_invalidating_books():
    async def scenario():
        cache = cache_mod.BookCache()
        cache.register_tokens([TOKEN_A, TOKEN_B], shard=0, generation=1)
        for token in (TOKEN_A, TOKEN_B):
            cache.apply_book(_book(token), shard=0, generation=1,
                             received_ts=100.0)
        stream = _stream(
            cache, [[TOKEN_A, TOKEN_B]],
            [FakeWebSocket(stay_open=True), FakeWebSocket(stay_open=True)],
            replicas_per_shard=2, replica_reorder_ms=100,
            heartbeat_interval=60.0)
        for lane_id in (0, 1):
            lane = stream._lane_health[(0, lane_id)]
            lane['connected'] = True
            lane['ready'] = True
            lane['generation'] = 1
        lagging = FakeWebSocket(stay_open=True)
        stream._sockets[(0, 1)] = lagging
        stream._merger.set_active_lanes(0, {0, 1})

        error = stream_mod.BarrierStalledError(
            'active-lane barrier stalled', shard=0, lane_id=1,
            server_ts=1_700_000_001_500,
            blocked_server_ts=1_700_000_002_000)
        recovered = await stream._recover_barrier_stalled_lane(error)

        assert recovered is True
        assert lagging.closed.is_set()
        assert stream._merger._active_lanes[0] == {0}
        assert stream._lane_health[(0, 1)]['pending_failure']['kind'] == (
            'barrier_stall')
        assert cache.snapshot(TOKEN_A)['ready'] is True
        assert cache.snapshot(TOKEN_B)['ready'] is True
        assert cache.repair_required_tokens() == []
        health = stream.health()
        assert health['barrier_stall_recoveries'] == 1
        assert health['errors'] == []
        assert health['fatal_error'] is None
        assert health['continuity_events'][-1]['covered'] is True
        assert health['continuity_events'][-1]['event'] == (
            'barrier_stalled_lane_recovered')

    asyncio.run(scenario())


def test_recoverable_barrier_stall_does_not_poison_stream_fatal_state():
    async def scenario():
        cache = cache_mod.BookCache()
        cache.register_tokens([TOKEN_A], shard=0, generation=1)
        cache.apply_book(_book(TOKEN_A), shard=0, generation=1,
                         received_ts=100.0)
        stream = _stream(
            cache, [[TOKEN_A]],
            [FakeWebSocket(stay_open=True), FakeWebSocket(stay_open=True)],
            replicas_per_shard=2, replica_reorder_ms=100)
        for lane_id in (0, 1):
            lane = stream._lane_health[(0, lane_id)]
            lane['connected'] = True
            lane['ready'] = True
            lane['generation'] = 1
        stream._sockets[(0, 1)] = FakeWebSocket(stay_open=True)
        stream._initialized_shards.add(0)
        stream._initialized_at[0] = 0.0
        stream._startup_barrier_at = 0.0

        class OneStalledMerger:
            duplicates = 0

            def __init__(self):
                self.raised = False

            def drain(self, shard, *, force=False):
                if not self.raised:
                    self.raised = True
                    raise stream_mod.BarrierStalledError(
                        'active-lane barrier stalled', shard=0, lane_id=1,
                        server_ts=1_700_000_001_500,
                        blocked_server_ts=1_700_000_002_000)
                return []

            def discard_lane(self, shard, lane_id):
                return 0

            def set_active_lanes(self, shard, lane_ids):
                self.active_lanes = {int(shard): set(lane_ids)}

            def pending_total(self):
                return 0

        stream._merger = OneStalledMerger()
        task = asyncio.create_task(stream._flush_loop())
        for _ in range(100):
            if stream.health()['barrier_stall_recoveries'] == 1:
                break
            await asyncio.sleep(0.01)
        assert not task.done()
        health = stream.health()
        assert health['fatal_error'] is None
        assert health['errors'] == []
        assert health['barrier_stall_recoveries'] == 1
        stream._stop_event.set()
        await task

    asyncio.run(scenario())
