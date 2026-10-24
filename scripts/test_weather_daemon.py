#!/usr/bin/env python3
"""Tests for the out-of-band weather refresh daemon."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog
import weather_daemon


class Ok:
    returncode = 0
    stdout = 'annotated 100 buckets\n'
    stderr = ''


def test_refresh_once_success():
    calls = []

    def runner(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return Ok()

    ok, elapsed = weather_daemon.refresh_once(timeout=12, runner=runner)
    assert ok is True
    assert elapsed >= 0
    assert calls and calls[0][0][-1].endswith('scripts/weather.py')
    assert calls[0][1]['timeout'] == 12


def test_refresh_once_timeout_is_nonfatal():
    def runner(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs['timeout'])

    ok, _ = weather_daemon.refresh_once(timeout=1, runner=runner)
    assert ok is False


def test_weather_daemon_is_supervised():
    assert 'weather' in watchdog.ACTIVE_DAEMONS
    argv = watchdog.PROCS['weather'][1]
    assert argv[1] == 'scripts/weather_daemon.py'
    assert argv[argv.index('--interval') + 1] == '1200'


if __name__ == '__main__':
    raise SystemExit('run with pytest')
