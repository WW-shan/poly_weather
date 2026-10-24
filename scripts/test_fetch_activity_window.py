#!/usr/bin/env python3
"""Tests for the target-activity window fetcher."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_activity_window as faw


def test_fetch_uses_socks_proxy_and_end_timestamp(monkeypatch):
    seen = {}

    class Result:
        returncode = 0
        stdout = '[]'
        stderr = ''

    def fake_run(cmd, capture_output, text):
        seen['cmd'] = cmd
        return Result()

    monkeypatch.setattr(faw.subprocess, 'run', fake_run)
    assert faw.fetch(1792829808) == []
    cmd = seen['cmd']
    assert '-x' in cmd
    assert cmd[cmd.index('-x') + 1] == faw.PROXY
    assert cmd[-1].endswith('1792829808')


def test_fetch_fails_loudly_after_retries(monkeypatch):
    class Result:
        returncode = 1
        stdout = ''
        stderr = 'network down'

    monkeypatch.setattr(faw.time, 'sleep', lambda _: None)
    monkeypatch.setattr(
        faw.subprocess, 'run', lambda *args, **kwargs: Result())
    try:
        faw.fetch(1, tries=2)
    except RuntimeError as exc:
        assert 'network down' in str(exc)
    else:
        raise AssertionError('expected RuntimeError')
