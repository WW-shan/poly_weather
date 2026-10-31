#!/usr/bin/env python3
"""Tests for the six-arm forward3 carry-gate runner."""
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward3_gate as g
import forward_h12_gate as h12


def test_load_start_reads_list_and_since():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'start.json')
        json.dump(dict(arms=['a', 'b'],
                       since_utc='2026-10-23T12:30:00Z'), open(path, 'w'))
        arms, since = g.load_start(path)
        assert arms == ['a', 'b']
        assert since == '2026-10-23T12:30:00Z'


def test_forward3_uses_since_and_carry_thresholds():
    cmd = g.gate_cmd('data/shadow_x', '2026-10-23T12:30:00Z')
    assert 'data/shadow_x' in cmd and '--since' in cmd
    assert '2026-10-23T12:30:00Z' in cmd
    assert cmd[cmd.index('--min-unit-c') + 1] == '3.83'
    assert cmd[cmd.index('--min-fills') + 1] == '200'
    assert cmd[cmd.index('--min-buy') + 1] == '2000'


def test_forward3_waits_until_120h():
    stages, age = h12.stages_for('2026-10-23T12:30:00Z',
                                 '2026-10-24T01:40:00Z')
    assert not stages and abs(age - 13.1667) < 0.01, (stages, age)
    stages, _ = h12.stages_for('2026-10-23T12:30:00Z',
                               '2026-10-28T12:30:00Z')
    assert stages == ['120h'], stages


def test_forward3_markers_are_immutable_one_shot():
    with tempfile.TemporaryDirectory() as td:
        done, fail = h12.marker_paths(td, 'arm', '120h')
        with open(fail, 'w') as fh:
            fh.write('FAIL:unit\nold.txt\n')
        original = open(fail, 'rb').read()
        with pytest.raises(ValueError, match='already|immutable'):
            g.write_result_marker(td, 'arm', '120h', 'PASS', 'new.txt',
                                  '2026-10-24T00:00:00Z')
        assert open(fail, 'rb').read() == original
        assert not os.path.exists(done)

        os.unlink(fail)
        with open(done, 'w') as fh:
            fh.write('PASS\nold.txt\n')
        original = open(done, 'rb').read()
        with pytest.raises(ValueError, match='already|immutable'):
            g.write_result_marker(td, 'arm', '120h', 'FAIL:unit', 'new.txt',
                                  '2026-10-24T00:00:00Z')
        assert open(done, 'rb').read() == original
        assert not os.path.exists(fail)


def test_forward3_has_no_force_overwrite_flag(tmp_path):
    with pytest.raises(SystemExit):
        g.main([
            '--start-file', str(tmp_path / 'missing-start.json'),
            '--out-dir', str(tmp_path / 'gate'), '--force',
        ])


if __name__ == '__main__':
    test_load_start_reads_list_and_since()
    test_forward3_uses_since_and_carry_thresholds()
    test_forward3_waits_until_120h()
    test_forward3_markers_are_immutable_one_shot()
    test_forward3_has_no_force_overwrite_flag()
    print('forward3 gate                           : OK')
