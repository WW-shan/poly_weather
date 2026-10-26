#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oos_watch as ow


def test_coverage_ready_requires_the_target_cohort():
    rows = [
        {'end': '2026-10-23T12:00:00Z', 'coverage': 0.99},
        {'end': '2026-10-24T12:00:00Z', 'coverage': 0.95},
    ]
    assert ow.coverage_ready(rows, '2026-10-24T12:00:00Z', 0.95) is True
    rows[1]['coverage'] = 0.9499
    assert ow.coverage_ready(rows, '2026-10-24T12:00:00Z', 0.95) is False


def test_coverage_ready_requires_every_low_sleeve_cohort():
    rows = [
        {'end': '2026-10-24T12:00:00Z', 'coverage': 0.99},
        {'end': '2026-10-25T12:00:00Z', 'coverage': 0.95},
    ]
    assert ow.REQUIRED_COHORTS == ('2026-10-24T12:00:00Z',
                                   '2026-10-25T12:00:00Z')
    assert ow.coverage_ready(rows, ow.REQUIRED_COHORTS, 0.95) is True

    # The original single-cohort trigger could run with 10-25 still at zero,
    # leaving 24-48h low-sleeve positions unresolved.
    assert ow.coverage_ready(rows[:1], ow.REQUIRED_COHORTS, 0.95) is False
    rows[1]['coverage'] = 0.9499
    assert ow.coverage_ready(rows, ow.REQUIRED_COHORTS, 0.95) is False


def test_build_commands_pins_each_arm_and_queue():
    cmds = ow.build_commands('/tmp/oos')
    names = [label for label, _argv in cmds]
    assert names == ['base5_q1', 'base5_q2', 'base10_q1', 'base10_q2',
                     'q8892_q1', 'q8892_q2']
    by_name = dict(cmds)

    base5 = by_name['base5_q1']
    assert base5[base5.index('--q-base-size') + 1] == '5'
    assert base5[base5.index('--q-fav-size') + 1] == '200'
    assert base5[base5.index('--q-premium-size') + 1] == '67'
    assert base5[base5.index('--low-size') + 1] == '300'
    assert base5[base5.index('--sleeve-priority') + 1] == 'low-q'
    assert '--queue-mult' not in base5
    assert base5[base5.index('--resolution-times') + 1].endswith(
        'resolution_20261026T0450Z/resolution_times.json')
    assert base5[base5.index('--books-file') + 1].endswith(
        'tape_20261025T1850Z/books.jsonl')
    assert '--allow-file' not in base5
    assert '--print-dedup-ts-cond' in base5
    assert '--paper-arrival-filter' in base5
    assert '--settle-during' in base5
    assert '--mid-hist-mode' in base5

    base10 = by_name['base10_q1']
    assert base10[base10.index('--q-base-size') + 1] == '10'

    q8892 = by_name['q8892_q1']
    assert q8892[q8892.index('--q-size') + 1] == '200'
    assert q8892[q8892.index('--q-min-leg') + 1] == '0.88'
    assert q8892[q8892.index('--q-max-leg') + 1] == '0.92'

    q2 = by_name['base5_q2']
    assert q2[q2.index('--queue-mult') + 1] == '2'
    assert q2[q2.index('--out') + 1] == '/tmp/oos/base5_q2.json'


def main():
    test_coverage_ready_requires_the_target_cohort()
    test_coverage_ready_requires_every_low_sleeve_cohort()
    test_build_commands_pins_each_arm_and_queue()
    print('oos watch tests: OK')


if __name__ == '__main__':
    main()
