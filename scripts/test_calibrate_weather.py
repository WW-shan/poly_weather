#!/usr/bin/env python3
"""Regression: the weather history cache must expire, not live forever."""
import os
import sys
import tempfile
import time
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calibrate_weather as cw


def test_history_cache_staleness():
    fd, path = tempfile.mkstemp(prefix='hist_', suffix='.json')
    os.close(fd)
    try:
        now = time.time()
        assert not cw.history_cache_stale(path, ttl=3600, now=now)
        os.utime(path, (now - 7200, now - 7200))
        assert cw.history_cache_stale(path, ttl=3600, now=now)
    finally:
        os.remove(path)
    assert cw.history_cache_stale(path, ttl=3600)


def test_winner_bucket_rejects_nonfinite_outcome_prices():
    ev = dict(markets=[dict(closed=True, slug='x',
                            outcomePrices='[NaN, 0]')])
    with pytest.raises(ValueError):
        cw.winner_bucket(ev)


def _events(n):
    return [dict(slug=f'event-{i}', markets=[]) for i in range(n)]


def test_closed_events_fails_on_any_page_error(monkeypatch):
    calls = []

    def fake_fetch(*args, **kwargs):
        calls.append(args[0])
        return _events(2) if len(calls) == 1 else None

    monkeypatch.setattr(cw, 'fetch', fake_fetch)
    with pytest.raises(RuntimeError, match='page'):
        cw.closed_events(pages=2, page=2)


def test_closed_events_fails_when_page_cap_truncates(monkeypatch):
    monkeypatch.setattr(cw, 'fetch', lambda *args, **kwargs: _events(2))
    with pytest.raises(RuntimeError, match='max pages'):
        cw.closed_events(pages=2, page=2)


def test_closed_events_rejects_non_list_payload(monkeypatch):
    monkeypatch.setattr(cw, 'fetch', lambda *args, **kwargs: dict(error=True))
    with pytest.raises(RuntimeError, match='returned dict'):
        cw.closed_events(pages=1, page=2)


if __name__ == '__main__':
    test_history_cache_staleness()
    print('weather history cache expiry          : OK')
