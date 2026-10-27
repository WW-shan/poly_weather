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


if __name__ == '__main__':
    test_history_cache_staleness()
    print('weather history cache expiry          : OK')


def test_winner_bucket_rejects_nonfinite_outcome_prices():
    ev = dict(markets=[dict(closed=True, slug='x',
                            outcomePrices='[NaN, 0]')])
    with pytest.raises(ValueError):
        cw.winner_bucket(ev)
