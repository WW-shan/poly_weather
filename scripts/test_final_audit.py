#!/usr/bin/env python3
"""Offline regression for final_audit's PASS/FAIL aggregation.

The full audit hits the network and is meant for the FINAL moment; this test
pins the decision logic: one failing item must make the whole audit fail.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import final_audit as fa


def main():
    assert fa.summarize([('a', True, ''), ('b', True, '')]) == 0
    assert fa.summarize([('a', True, ''), ('b', False, 'x')]) == 1
    assert fa.summarize([]) == 0
    print("final_audit: all-pass -> 0, any-fail -> 1 : OK")
    print("ALL FINAL_AUDIT TESTS PASSED")


if __name__ == '__main__':
    main()
