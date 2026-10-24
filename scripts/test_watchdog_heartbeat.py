#!/usr/bin/env python3
"""Regression tests for the forward heartbeat archive."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog


def test_heartbeat_archive_dedupes_and_appends():
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, 'data', 'shadow_x')
        os.makedirs(state)
        hb = os.path.join(state, 'heartbeat.txt')
        out = os.path.join(td, 'out')
        last = {}
        with open(hb, 'w') as fh:
            fh.write('[10:00:00] cycle 1: cash 0\n')
        assert watchdog.record_heartbeats(['shadow_x'], now=100.0, root=td,
                                          out_dir=out, last=last) == 1
        assert watchdog.record_heartbeats(['shadow_x'], now=101.0, root=td,
                                          out_dir=out, last=last) == 0
        with open(hb, 'w') as fh:
            fh.write('[10:00:30] cycle 2: cash 0\n')
        assert watchdog.record_heartbeats(['shadow_x'], now=102.0, root=td,
                                          out_dir=out, last=last) == 1
        rows = [json.loads(x) for x in open(os.path.join(out, 'shadow_x.jsonl'))]
        assert [r['cycle'] for r in rows] == [1, 2], rows
        assert rows[0]['ts'] == 100.0, rows
        print('forward heartbeat archive             : OK')


if __name__ == '__main__':
    test_heartbeat_archive_dedupes_and_appends()
