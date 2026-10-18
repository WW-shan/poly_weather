#!/usr/bin/env python3
"""Offline regression for tag_persistence (C1 step 2 readout).

Run: python3 scripts/test_tag_persistence.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tag_persistence as tp


def row(cond, postable=0.02, depth=50, vol=1000, crossed=False, rate=0.05,
        taker_only=True):
    return dict(cond=cond, slug='s-' + cond, tags=['crypto'], postable=postable,
                depth=depth, vol24=vol, crossed=crossed, rate=rate, taker_only=taker_only,
                space=postable + 0.008)


def main():
    a_row = row('a')
    s = tp.screen([a_row])
    assert len(s) == 1
    asserts = [
        (row('b', postable=0.005), False, 'postable<1%'),
        (row('c', depth=10), False, 'thin depth'),
        (row('d', vol=100), False, 'low vol'),
        (row('e', crossed=True), False, 'crossed'),
        (row('f', rate=0.05, taker_only=False), False, 'maker fees'),
    ]
    for r, keep, why in asserts:
        assert (len(tp.screen([r])) == 1) == keep, why
    print("screen: five conditions pinned           : OK")

    snaps = [[a_row, row('x')], [a_row], [a_row, row('y', depth=5)]]
    seen, total = tp.persist(snaps)
    assert total == 3
    assert seen['a']['n'] == 3 and seen['a']['everywhere'] is True, seen['a']
    assert seen['x']['n'] == 1 and seen['x']['n_sampled'] == 1
    assert not seen['x']['everywhere']
    assert seen['y']['n'] == 0 and seen['y']['n_sampled'] == 1   # sampled, never passed
    print("persist: survival counts + medians       : OK")
    print("ALL TAG_PERSISTENCE TESTS PASSED")


if __name__ == '__main__':
    main()
