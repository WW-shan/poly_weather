#!/usr/bin/env python3
"""Tests for target_no_favorite_band helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_no_favorite_band as tnf


def row(side, price, total, lock, residual, day='10-14', event='e1',
        paired=True):
    return dict(
        first_side=side,
        first_price=price,
        first_ts=1791979200.0,
        yes_shares=10.0,
        no_shares=10.0,
        total=total,
        pair_lock=lock,
        residual=residual,
        both_sides=paired,
        event=event,
        day=day,
    )


def test_band_filter_uses_first_side_and_half_open_interval():
    assert tnf.in_band(row('no', 0.80, 0, 0, 0), 0.80, 0.90)
    assert tnf.in_band(row('no', 0.899, 0, 0, 0), 0.80, 0.90)
    assert not tnf.in_band(row('no', 0.90, 0, 0, 0), 0.80, 0.90)
    assert not tnf.in_band(row('yes', 0.85, 0, 0, 0), 0.80, 0.90)


def test_summary_splits_pair_lock_and_residual():
    rows = [
        row('no', 0.82, 10.0, 2.0, 8.0),
        row('no', 0.87, -2.0, -1.0, -1.0, event='e2'),
    ]
    summary = tnf.summarize(rows)
    assert summary['conditions'] == 2
    assert summary['shares'] == 40.0
    assert summary['total'] == 8.0
    assert summary['pair_lock'] == 1.0
    assert summary['residual'] == 7.0
    assert summary['days'] == 1


def test_event_bootstrap_observed_matches_sum():
    rows = [
        row('no', 0.82, 10.0, 2.0, 8.0),
        row('no', 0.87, -2.0, -1.0, -1.0, event='e2'),
    ]
    boot = tnf.event_bootstrap(rows, 'total', 100, 7)
    assert boot['observed'] == 8.0
    assert boot['events'] == 2


if __name__ == '__main__':
    raise SystemExit('run with pytest')
