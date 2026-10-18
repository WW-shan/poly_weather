#!/usr/bin/env python3
"""Offline regression for audit_fills.size_violations()."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_fills as af


def main():
    prints = [dict(ts=10, cond='c', size=5.0), dict(ts=10, cond='c', size=2.0)]
    fills = [dict(print_ts=10, cond='c', size=4.0),
             dict(print_ts=10, cond='c', size=3.0)]
    assert af.size_violations(fills, prints) == []
    fills.append(dict(print_ts=10, cond='c', size=0.1))
    bad = af.size_violations(fills, prints)
    assert len(bad) == 1 and bad[0][1] == 7.1 and bad[0][2] == 7.0, bad
    print("fill size <= print size                    : OK")
    print("ALL AUDIT_FILLS TESTS PASSED")


if __name__ == '__main__':
    main()
