#!/usr/bin/env python3
"""Offline tests for the h12 gate runner's band-report integration."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_h12_gate as g


def test_band_command_uses_official_start():
    cmd = g.band_cmd('data/shadow_x', '2026-10-24T02:09:43Z',
                     'data/out/x_120h_bands.json')
    assert cmd[1].endswith('scripts/forward_band_report.py')
    assert cmd[2] == 'data/shadow_x'
    assert cmd[cmd.index('--since') + 1] == '2026-10-24T02:09:43Z'
    assert cmd[cmd.index('--json') + 1] == 'data/out/x_120h_bands.json'


if __name__ == '__main__':
    test_band_command_uses_official_start()
    print('FORWARD H12 GATE TESTS PASSED')
