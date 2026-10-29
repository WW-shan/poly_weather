#!/usr/bin/env python3
"""Tests for the h12 120h gate runner."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_h12_gate as g


def test_age_and_stages():
    first = '2026-10-24T00:00:00Z'
    stages, age = g.stages_for(first, '2026-10-25T00:00:00Z')
    assert age == 24.0 and stages == [], (age, stages)
    stages, age = g.stages_for(first, '2026-10-29T00:00:00Z')
    assert stages == ['120h'], (age, stages)
    stages, age = g.stages_for(first, '2026-11-23T00:00:00Z')
    assert stages == ['120h'], (age, stages)
    print('h12 gate stages                       : OK')


def test_command_uses_arm_start_and_gate_flags():
    cmd = g.gate_cmd('data/shadow_x', '2026-10-24T00:00:00Z')
    assert '--min-unit-c' in cmd and '3.83' in cmd
    assert '--long-term-days' not in cmd
    assert '--since' in cmd and '2026-10-24T00:00:00Z' in cmd
    assert 'data/shadow_x' in cmd
    print('h12 gate command shape                : OK')


def test_b_arm_uses_its_registered_4c_floor():
    name = 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-25T10:27:03Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for('shadow_x') == 3.83
    assert g.settle_lag_hours_for('shadow_x') == 0.0
    print('h12 gate per-arm unit floor            : OK')


def test_low200_arm_uses_same_registered_floor_and_lag():
    name = 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-27T08:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate low200 floor/lag              : OK')


def test_low250_arm_uses_same_registered_floor_and_lag():
    name = 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-27T09:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate low250 floor/lag              : OK')


def test_atcap_arm_uses_same_registered_floor_and_lag():
    name = 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-27T15:26:42Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate at-cap floor/lag              : OK')


def test_lowonly_arm_uses_registered_floor_and_lag():
    name = 'shadow_combined_lowonly_m3_s250_atcap3c_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-28T00:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate low-only floor/lag            : OK')


def test_cap1000_arm_uses_registered_floor_and_lag():
    name = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-29T00:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert cmd[cmd.index('--min-fills') + 1] == '200'
    assert cmd[cmd.index('--min-buy') + 1] == '2000'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate cap1000 floor/lag             : OK')


def test_verdict_parser_distinguishes_pass_and_fail():
    pass_row = ('shadow_arm  134.8  250  2500  1.20  '
                '3.90  975.00  975.00  1000  1.00  0  100.0%  PASS')
    fail_row = ('shadow_arm  720.0  250  2500  0.20  '
                '0.40  100.00  100.00  1000  1.00  0  100.0%  FAIL:unit  FAIL:event')
    assert g.verdict_from_output(pass_row, 'shadow_arm', '120h') == 'PASS'
    assert g.verdict_from_output(fail_row, 'shadow_arm', '120h') == 'FAIL:unit'
    assert g.verdict_from_output('no row', 'shadow_arm', '120h') == 'UNDETERMINED'
    print('h12 gate verdict parsing              : OK')


def test_verdict_parser_does_not_terminalize_stale_wait():
    row = ('shadow_arm  134.8  250  2500  1.20  3.90  975.00  975.00'
           '  1000  1.00  0  100.0%  WAIT (stale 3600s)')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'UNDETERMINED'
    print('h12 stale wait remains undetermined  : OK')


def test_verdict_parser_accepts_carry_gate_drawdown_suffix():
    row = ('shadow_h12j100_8095      125.6    830   13,193   0.51   0.38'
           '    66.96  -242.18   2,561  368.75   1,872  95.1%  FAIL:equnit'
           ' [dd=realized_cash]')
    assert g.verdict_from_output(row, 'shadow_h12j100_8095', '120h') == 'FAIL:equnit'


def test_verdict_parser_accepts_pass_with_drawdown_suffix():
    row = ('shadow_arm  134.8  250  2500  1.20  3.90  975.00  975.00'
           '  1000  1.00  0  100.0%  PASS [dd=realized_cash]')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'PASS'


def test_verdict_parser_accepts_second_verdict_after_drawdown_suffix():
    row = ('shadow_arm  720.0  250  2500  0.20  0.40  100.00  100.00'
           '  1000  1.00  0  100.0%  FAIL:unit [dd=realized_cash]  FAIL:event')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'FAIL:unit'


def test_verdict_parser_accepts_longterm_wait_after_drawdown_suffix():
    row = ('shadow_arm  134.8  250  2500  1.20  3.90  975.00  975.00'
           '  1000  1.00  0  100.0%  PASS [dd=realized_cash]'
           '  LT_WAIT (5.0/30d)')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'PASS'


def test_band_command_uses_official_start():
    cmd = g.band_cmd('data/shadow_x', '2026-10-24T02:09:43Z',
                     'data/out/x_120h_bands.json')
    assert cmd[1].endswith('scripts/forward_band_report.py')
    assert cmd[2] == 'data/shadow_x'
    assert cmd[cmd.index('--since') + 1] == '2026-10-24T02:09:43Z'
    assert cmd[cmd.index('--json') + 1] == 'data/out/x_120h_bands.json'
    print('h12 gate band command                 : OK')


def test_gate_marker_updates_remove_stale_opposite_result():
    with tempfile.TemporaryDirectory() as td:
        done, fail = g.marker_paths(td, 'shadow_arm', '120h')
        with open(fail, 'w') as fh:
            fh.write('FAIL:unit\nold.txt\n')
        g.write_terminal_marker(td, 'shadow_arm', '120h', 'PASS', 'new.txt',
                                '2026-10-25T10:27:03Z')
        assert os.path.exists(done) and not os.path.exists(fail)
        assert open(done).read() == 'PASS\nnew.txt\n2026-10-25T10:27:03Z\n'

        with open(done, 'w') as fh:
            fh.write('PASS\nold.txt\n')
        g.write_terminal_marker(td, 'shadow_arm', '120h', 'FAIL:unit', 'new.txt',
                                '2026-10-25T10:27:03Z')
        assert os.path.exists(fail) and not os.path.exists(done)
        assert open(fail).read() == 'FAIL:unit\nnew.txt\n2026-10-25T10:27:03Z\n'

        with open(done, 'w') as fh:
            fh.write('PASS\nold.txt\n')
        with open(fail, 'w') as fh:
            fh.write('FAIL:unit\nold.txt\n')
        assert g.terminal_marker(td, 'shadow_arm', '120h') is None


if __name__ == '__main__':
    test_age_and_stages()
    test_command_uses_arm_start_and_gate_flags()
    test_b_arm_uses_its_registered_4c_floor()
    test_low200_arm_uses_same_registered_floor_and_lag()
    test_low250_arm_uses_same_registered_floor_and_lag()
    test_atcap_arm_uses_same_registered_floor_and_lag()
    test_lowonly_arm_uses_registered_floor_and_lag()
    test_cap1000_arm_uses_registered_floor_and_lag()
    test_verdict_parser_distinguishes_pass_and_fail()
    test_verdict_parser_does_not_terminalize_stale_wait()
    test_band_command_uses_official_start()
    test_gate_marker_updates_remove_stale_opposite_result()
    print('FORWARD H12 GATE TESTS PASSED')
