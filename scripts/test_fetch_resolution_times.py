#!/usr/bin/env python3
"""Unit tests for the Gamma closedTime sidecar fetcher."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_resolution_times as frt


def test_parse_closed_time_accepts_gamma_formats():
    assert frt.parse_closed_time('2024-05-10 19:20:08+00') == 1715368808
    assert frt.parse_closed_time('2024-05-10T19:20:08Z') == 1715368808
    assert frt.parse_closed_time('2024-05-10T19:20:08+00:00') == 1715368808
    assert frt.parse_closed_time(None) is None
    assert frt.parse_closed_time('not-a-time') is None


def test_load_conditions_accepts_list_and_wrapper(tmp_path):
    p = tmp_path / 'conditions.json'
    p.write_text(json.dumps(['0xABC', '0xdef', '0xABC', None]))
    assert frt.load_conditions(str(p)) == ['0xabc', '0xdef']
    p.write_text(json.dumps({'conditions': ['0x123', '0x456']}))
    assert frt.load_conditions(str(p)) == ['0x123', '0x456']


if __name__ == '__main__':
    test_parse_closed_time_accepts_gamma_formats()
    print('resolution-time parser                         : OK')
