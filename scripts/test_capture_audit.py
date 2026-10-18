#!/usr/bin/env python3
"""Offline regression for capture_audit dedup/comparison logic.

Run: python3 scripts/test_capture_audit.py
"""
import os, sys, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import capture_audit as ca


def main():
    t = dict(timestamp=100, asset='a1', price=0.5, size=10, side='BUY')
    assert ca.dedup_key(t) == (100, 'a1', 0.5, 10.0, 'BUY')
    t2 = dict(ts=100, asset='a1', price='0.5', size='10', side='BUY')   # tape rows use ts
    assert ca.dedup_key(t2) == ca.dedup_key(t), (ca.dedup_key(t2), ca.dedup_key(t))
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'x.jsonl')
    with open(p, 'w') as fh:
        fh.write(json.dumps(dict(ts=100, asset='a1', price=0.5, size=10, side='BUY')) + '\n')
        fh.write('{bad\n')
    keys = ca.captured_keys(p)
    assert keys == {(100.0, 'a1', 0.5, 10.0, 'BUY')} or keys == {(100, 'a1', 0.5, 10.0, 'BUY')}, keys
    assert 100 in {k[0] for k in keys}
    assert ca.captured_keys(os.path.join(d, 'missing.jsonl')) == set()
    print("dedup_key + captured_keys                  : OK")
    print("ALL CAPTURE_AUDIT TESTS PASSED")


if __name__ == '__main__':
    main()
