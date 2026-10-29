"""Regression tests for the continuous edge watcher.

The one-shot scan may reuse a cached Gamma page, but the watcher must refresh
the event universe on every snapshot.  Otherwise new markets never enter the
series and closed markets remain forever.
"""
import sys

import watch


def test_watch_forces_fresh_gamma_event_scan(monkeypatch, capsys):
    calls = []

    def fake_scan(**kwargs):
        calls.append(kwargs)
        # scan() returns five values; the snapshot itself has no events key.
        return {'buckets': []}, 'unused', 0, 0, 0

    monkeypatch.setattr(watch, 'scan', fake_scan)
    monkeypatch.setattr(sys, 'argv', ['watch.py', '--count', '1'])
    watch.main()
    assert calls == [{'force': True}]
    captured = capsys.readouterr()
    assert 'ERROR' not in captured.out, captured.out
