#!/usr/bin/env python3
"""Tests for the h12 120h/30-day gate runner."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_h12_gate as g


def test_age_and_stages():
    first = '2026-10-24T00:00:00Z'
    stages, age = g.stages_for(first, '2026-10-25T00:00:00Z')
    assert age == 24.0 and stages == [], (age, stages)
    stages, age = g.stages_for(first, '2026-10-29T00:00:00Z')
    assert stages == ['120h'], (age, stages)
    stages, age = g.stages_for(first, '2026-11-23T00:00:00Z')
    assert stages == ['120h', '30d'], (age, stages)
    print('h12 gate stages                       : OK')


def test_command_uses_arm_start_and_gate_flags():
    cmd = g.gate_cmd('data/shadow_x', '2026-10-24T00:00:00Z')
    assert cmd[-1] == '30' and '--min-unit-c' in cmd and '3.83' in cmd
    assert '--since' in cmd and '2026-10-24T00:00:00Z' in cmd
    assert 'data/shadow_x' in cmd
    print('h12 gate command shape                : OK')


def test_verdict_parser_distinguishes_pass_and_fail():
    pass_row = ('shadow_arm  134.8  250  2500  1.20  '
                '3.90  975.00  975.00  1000  1.00  0  100.0%  PASS  LT_WAIT (5.6/30d)')
    fail_row = ('shadow_arm  720.0  250  2500  0.20  '
                '0.40  100.00  100.00  1000  1.00  0  100.0%  FAIL:unit  FAIL:event')
    assert g.verdict_from_output(pass_row, 'shadow_arm', '120h') == 'PASS'
    assert g.verdict_from_output(pass_row, 'shadow_arm', '30d') == 'LT_WAIT (5.6/30d)'
    assert g.verdict_from_output(fail_row, 'shadow_arm', '120h') == 'FAIL:unit'
    assert g.verdict_from_output(fail_row, 'shadow_arm', '30d') == 'FAIL:event'
    assert g.verdict_from_output('no row', 'shadow_arm', '120h') == 'UNDETERMINED'
    print('h12 gate verdict parsing              : OK')


def test_band_command_uses_official_start():
    cmd = g.band_cmd('data/shadow_x', '2026-10-24T02:09:43Z',
                     'data/out/x_120h_bands.json')
    assert cmd[1].endswith('scripts/forward_band_report.py')
    assert cmd[2] == 'data/shadow_x'
    assert cmd[cmd.index('--since') + 1] == '2026-10-24T02:09:43Z'
    assert cmd[cmd.index('--json') + 1] == 'data/out/x_120h_bands.json'
    print('h12 gate band command                 : OK')


if __name__ == '__main__':
    test_age_and_stages()
    test_command_uses_arm_start_and_gate_flags()
    test_verdict_parser_distinguishes_pass_and_fail()
    test_band_command_uses_official_start()
    print('FORWARD H12 GATE TESTS PASSED')
