#!/usr/bin/env python3
"""Offline tests for verify_capture tape loading."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verify_capture as vc


def test_load_tape_merges_sources_and_dedupes():
    with tempfile.TemporaryDirectory() as td:
        a = os.path.join(td, 'trades.jsonl')
        b = os.path.join(td, 'gt.jsonl')
        row = dict(ts=100, cond='c1', asset='a1', price=0.5, size=10,
                   side='BUY')
        with open(a, 'w') as fh:
            fh.write(json.dumps(row) + '\n')
        with open(b, 'w') as fh:
            fh.write(json.dumps(row) + '\n')
            fh.write(json.dumps(dict(row, ts=101)) + '\n')
        out = vc.load_tape((a, b))
        assert len(out) == 2
        assert {x['ts'] for x in out} == {100, 101}


def test_load_tape_missing_path_is_empty():
    assert vc.load_tape(('/tmp/does-not-exist-verify-capture.jsonl',)) == []


if __name__ == '__main__':
    raise SystemExit('run with pytest')
