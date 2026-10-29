#!/usr/bin/env python3
"""Offline tests for the authenticated fill-event watcher."""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_fill_watch as lfw


def test_trade_event_and_matched_order_wake_the_desk():
    base = dict(asset_id='A', condition_id='C', side='BUY', price='0.8')
    assert lfw.is_fill_signal(dict(
        type='trade', payload=dict(base, size='5', status='CONFIRMED', id='t1')))
    assert lfw.is_fill_signal(dict(
        type='order', payload=dict(base, status='MATCHED', size_matched='0',
                                   id='o1')))
    assert lfw.is_fill_signal(dict(
        type='order', payload=dict(base, status='LIVE', size_matched='0.5',
                                   id='o2')))
    assert not lfw.is_fill_signal(dict(
        type='order', payload=dict(base, status='LIVE', size_matched='0',
                                   id='o3')))
    assert not lfw.is_fill_signal(dict(
        type='order', payload=dict(base, status='CANCELED', id='o4')))
    assert not lfw.is_fill_signal(dict(
        type='trade', payload=dict(base, size='5', status='FAILED', id='t5')))


def test_signal_normalization_and_drain_are_bounded():
    event = dict(type='trade', payload=dict(
        id='t1', asset_id='A', condition_id='C', side='BUY',
        size='5', price='0.8', status='CONFIRMED', matched_at='100'))
    signal = lfw.normalize_fill_signal(event)
    assert signal == dict(kind='trade', signal_id='t1', asset_id='A',
                          condition_id='C', side='BUY', size=5.0,
                          price=0.8, status='CONFIRMED', matched_at=100.0)


def test_watcher_queues_one_signal_per_event_identity():
    watcher = lfw.FillWatcher()
    event = dict(type='trade', payload=dict(
        id='t1', asset_id='A', condition_id='C', side='BUY',
        size='5', price='0.8', status='CONFIRMED'))
    watcher._push_signal(lfw.normalize_fill_signal(event))
    watcher._push_signal(lfw.normalize_fill_signal(event))
    assert watcher.signals == 1
    assert len(watcher.drain_signals()) == 1
    assert watcher.drain_signals() == []


def test_default_subscription_is_the_official_user_spec():
    from polymarket.streams import UserSpec
    assert isinstance(lfw.FillWatcher()._make_spec(), UserSpec)


def test_watcher_delivers_a_trade_event_from_an_async_stream():
    class Handle:
        def __init__(self):
            self.sent = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self.sent:
                raise StopAsyncIteration
            self.sent = True
            return dict(type='trade', payload=dict(
                id='t1', asset_id='A', condition_id='C', side='BUY',
                size='5', price='0.8', status='CONFIRMED'))

        async def close(self):
            return None

    class Client:
        async def subscribe(self, _spec):
            return Handle()

        async def close(self):
            return None

    async def factory():
        return Client()

    watcher = lfw.FillWatcher(
        client_factory=factory, spec_factory=lambda: object(),
        reconnect_s=0.01, max_reconnect_s=0.01)
    watcher.start()
    try:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not watcher.wait(0.05):
            pass
        assert watcher.signals == 1
        assert watcher.status()['connections'] == 1
    finally:
        assert watcher.stop(timeout_s=2.0)


def test_stop_closes_a_blocked_stream_promptly():
    class Handle:
        def __init__(self):
            self.closed = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            while not self.closed:
                await asyncio.sleep(0.01)
            raise StopAsyncIteration

        async def close(self):
            self.closed = True

    class Client:
        async def subscribe(self, _spec):
            return Handle()

        async def close(self):
            return None

    async def factory():
        return Client()

    watcher = lfw.FillWatcher(
        client_factory=factory, spec_factory=lambda: object(),
        reconnect_s=0.01, max_reconnect_s=0.01)
    watcher.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not watcher.ready:
        time.sleep(0.01)
    assert watcher.ready
    assert watcher.stop(timeout_s=1.0)


if __name__ == '__main__':
    raise SystemExit('run with pytest')
