#!/usr/bin/env python3
"""Unit tests for the h12 first-quote recorder (no daemons touched)."""
import os
import sys
import tempfile
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import record_h12_start as rh


def test_quote_count_uses_last_heartbeat_value():
    assert rh.quote_count('[20:00:00] cycle 1: quotes 0 (0.0s)') == 0
    assert rh.quote_count('[20:00:00] cycle 2: quotes 44 (0.0s)') == 44
    assert rh.quote_count('quotes 12 quotes 37') == 37
    assert rh.quote_count('') == 0
    print('h12 quote parser                      : OK')


def test_first_nonzero_is_not_overwritten():
    first = {'a': {'first_nonzero_quotes_utc': '2026-10-24T00:00:00Z', 'quotes': 3}}
    calls = {'a': 3}
    old = rh.arm_quotes
    try:
        rh.arm_quotes = lambda _d: calls['a']
        out = rh.poll_once({'a': 'x'}, first, now='2026-10-24T00:05:00Z')
        assert out == {'a': 3}, out
        assert first['a']['first_nonzero_quotes_utc'] == '2026-10-24T00:00:00Z', first
        calls['a'] = 0
        rh.poll_once({'a': 'x'}, first, now='2026-10-24T01:00:00Z')
        assert first['a']['first_nonzero_quotes_utc'] == '2026-10-24T00:00:00Z', first
    finally:
        rh.arm_quotes = old
    print('h12 first quote is sticky             : OK')


def test_partial_start_is_written_and_pending_is_explicit():
    first = {'a': {'first_nonzero_quotes_utc': '2026-10-24T00:00:00Z', 'quotes': 3}}
    path = os.path.join(tempfile.mkdtemp(), 'start.json')
    payload = rh.write_start(path, first, {'a': 3}, expected=['a', 'b'])
    assert payload['complete'] is False, payload
    assert payload['pending'] == ['b'], payload
    saved = json.load(open(path))
    assert saved['arms']['a']['quotes'] == 3, saved
    assert saved['pending'] == ['b'], saved
    print('partial h12 start remains visible       : OK')


if __name__ == '__main__':
    test_quote_count_uses_last_heartbeat_value()
    test_first_nonzero_is_not_overwritten()
    test_partial_start_is_written_and_pending_is_explicit()
