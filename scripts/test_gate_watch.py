#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_watch as gw


def test_gate_command_runs_frozen_runner_without_band_report():
    cmd = gw.gate_command('data/forward_h12/start.json', '/tmp/gate')
    assert cmd[1:] == [
        'scripts/forward_h12_gate.py', '--run', '--no-band',
        '--start-file', 'data/forward_h12/start.json',
        '--out-dir', '/tmp/gate']


if __name__ == '__main__':
    raise SystemExit('run with pytest')
