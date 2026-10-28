#!/usr/bin/env python3
"""Offline tests for the authenticated fill-event watcher."""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_fill_watch as lfw


def test_trade_event_and_matched_order_wake_the_desk():
    assert lfw.is_fill_signal(dict(type='trade', payload={}))
    assert lfw.is_fill_signal(dict(
        type='order', payload=dict(status='MATCHED')))
    assert lfw.is_fill_signal(dict(
        type='order', payload=dict(status='LIVE', size_matched='0.5')))
    assert not lfw.is_fill_signal(dict(
        type='order', payload=dict(status='LIVE', size_matched='0')))
    assert not lfw.is_fill_signal(dict(type='order', payload=dict(status='CANCELED')))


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
            return dict(type='trade', payload=dict(status='CONFIRMED'))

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


if __name__ == '__main__':
    raise SystemExit('run with pytest')
