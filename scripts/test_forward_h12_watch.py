#!/usr/bin/env python3
"""End-to-end test of the watchdog's h12 first-quote recorder (pytest)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog


def _arm(root, name, quotes, second=0):
    p = root / name
    p.mkdir()
    (p / 'heartbeat.txt').write_text(f'[22:00:00] cycle 1: quotes {quotes} (0.0s)\n')
    return str(p)


def test_partial_then_complete_start(tmp_path, monkeypatch):
    root = tmp_path / 'states'
    root.mkdir()
    arms = {name: _arm(root, name, 0) for name in ('a', 'b', 'c', 'd')}
    out = tmp_path / 'forward_h12'
    monkeypatch.setattr(watchdog, 'FORWARD_H12', arms)
    monkeypatch.setattr(watchdog, 'FORWARD_H12_DIR', str(out))
    monkeypatch.setattr(watchdog, 'FORWARD_H12_FIRST', str(out / 'first_quotes.json'))
    monkeypatch.setattr(watchdog, 'FORWARD_H12_START', str(out / 'start.json'))

    assert watchdog.record_forward_h12(now='2026-10-24T00:00:00Z') is False
    assert not (out / 'start.json').exists()

    # First arm quotes -> partial start must be visible immediately.
    (root / 'a' / 'heartbeat.txt').write_text('[22:00:01] cycle 2: quotes 3 (0.0s)\n')
    assert watchdog.record_forward_h12(now='2026-10-24T00:00:01Z') is False
    start = json.load(open(out / 'start.json'))
    assert start['complete'] is False, start
    assert start['pending'] == ['b', 'c', 'd'], start
    assert start['arms']['a']['quotes'] == 3, start

    # Remaining arms appear -> complete, no pending.
    for name in ('b', 'c', 'd'):
        (root / name / 'heartbeat.txt').write_text('[22:00:02] cycle 2: quotes 4 (0.0s)\n')
    assert watchdog.record_forward_h12(now='2026-10-24T00:00:02Z') is True
    start = json.load(open(out / 'start.json'))
    assert start['complete'] is True, start
    assert start['pending'] == [], start
    assert sorted(start['arms']) == ['a', 'b', 'c', 'd'], start


def test_m3c500_arm_is_registered():
    name = 'shadow_h12s4j300m3c500_8095'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert '--min-hours-to-end' in argv
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'
    assert '--max-event-exposure' in argv


def test_s200_m3c500_arm_is_registered():
    name = 'shadow_h12s4j200m3c500_8095'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '200'
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'


def test_s200_m3c500_8090_arm_is_registered():
    name = 'shadow_h12s4j200m3c500_8090'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '200'
    assert argv[argv.index('--max-leg-price') + 1] == '0.90'
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'
