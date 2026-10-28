#!/usr/bin/env python3
"""Regression tests for the live order-heartbeat monitor."""
import time

import pytest

import live_heartbeat as lh


class Client:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def send_order_heartbeat(self, *, heartbeat_id=''):
        self.calls.append(heartbeat_id)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return type('Response', (), {'heartbeat_id': item})()


def test_heartbeat_retries_mismatch_and_tracks_health():
    import polymarket.errors as errors
    client = Client([errors.OrderHeartbeatMismatchError('expected'), 'next'])
    events = []
    monitor = lh.OrderHeartbeatMonitor(
        lambda: client, interval_s=0.01, max_age_s=1.0,
        on_event=lambda kind, **kw: events.append(kind))
    monitor.start()
    try:
        assert monitor.check() is True
        assert monitor.heartbeat_id == 'next'
        assert client.calls == ['', 'expected']
    finally:
        monitor.stop()
    assert events[0] == 'heartbeat_ok'
    assert events[-1] == 'heartbeat_stopped'


def test_heartbeat_start_fails_closed_and_staleness_blocks_placement():
    class Broken:
        def send_order_heartbeat(self, *, heartbeat_id=''):
            raise OSError('offline')

    monitor = lh.OrderHeartbeatMonitor(lambda: Broken())
    with pytest.raises(RuntimeError, match='heartbeat could not be established'):
        monitor.start()

    client = Client(['first'] + [OSError('down')] * 100)
    monitor = lh.OrderHeartbeatMonitor(
        lambda: client, interval_s=0.01, max_age_s=0.03)
    monitor.start()
    try:
        time.sleep(0.08)
        assert monitor.check() is False
    finally:
        monitor.stop()


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-q']))
