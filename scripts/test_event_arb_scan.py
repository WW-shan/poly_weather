#!/usr/bin/env python3
"""Unit tests for exhaustive-event arbitrage accounting."""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_arb_scan as eas
import cache_weather_events as cwe


def row(ya=0.10, na=0.10, ysz=100.0, nsz=80.0):
    return dict(yes_ask=ya, no_ask=na, yes_ask_sz=ysz, no_ask_sz=nsz)


def test_event_key():
    assert eas.event_key(
        'highest-temperature-in-tokyo-on-october-14-2026-25c'
    ) == 'highest-temperature-in-tokyo-on-october-14-2026'
    print('event key extraction                  : OK')


def test_complete_bundle_economics():
    seen = {c: row() for c in 'abcde'}
    st = eas.evaluate_event(seen, set('abcde'), fee=0.01)
    assert st['n'] == 5, st
    assert abs(st['yes_edge'] - (1 - 0.5 - 0.05)) < 1e-9, st
    assert abs(st['no_edge'] - (4 - 0.5 - 0.05)) < 1e-9, st
    assert st['yes_size'] == 100 and st['no_size'] == 80, st
    print('complete bundle accounting            : OK')


def test_incomplete_or_zero_size_is_rejected():
    assert eas.evaluate_event({c: row() for c in 'abcd'}, set('abcde')) is None
    seen = {c: row(ysz=0.0) for c in 'abcde'}
    assert eas.evaluate_event(seen, set('abcde')) is None
    print('incomplete/zero-size bundle rejected  : OK')


def test_compact_event_cache_file():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'events.json')
        json.dump({'events': {'ev': {'markets': [
            {'conditionId': c} for c in 'abcde']}}}, open(path, 'w'))
        got = eas.load_event_cache(path)
        assert got == {'ev': set('abcde')}, got
    print('compact event cache loads             : OK')


def test_gamma_event_compaction():
    event = dict(title='T', endDate='2026-10-20T12:00:00Z', markets=[
        {'groupItemTitle': str(i), 'conditionId': '0x' + str(i)} for i in range(5)])
    out = cwe.compact(event)
    assert out['title'] == 'T' and len(out['markets']) == 5, out
    assert cwe.compact({'markets': event['markets'][:4]}) is None
    print('gamma event compaction               : OK')


if __name__ == '__main__':
    test_event_key()
    test_complete_bundle_economics()
    test_incomplete_or_zero_size_is_rejected()
    test_compact_event_cache_file()
    test_gamma_event_compaction()
