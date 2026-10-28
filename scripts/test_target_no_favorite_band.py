#!/usr/bin/env python3
"""Tests for target_no_favorite_band helpers."""
import os
import sys
import json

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


def test_load_activity_rows_uses_first_buy_and_caps_merge(tmp_path):
    rows = [
        dict(transactionHash='tx1', timestamp=100, type='TRADE',
             asset='no1', size=10, price=0.82, conditionId='c1',
             side='BUY', outcome='No', eventSlug='event-1'),
        dict(transactionHash='tx2', timestamp=200, type='TRADE',
             asset='yes1', size=4, price=0.10, conditionId='c1',
             side='BUY', outcome='Yes', eventSlug='event-1'),
        dict(transactionHash='tx3', timestamp=300, type='MERGE',
             conditionId='c1', size=5, outcome='', eventSlug='event-1'),
        dict(transactionHash='tx4', timestamp=150, type='TRADE',
             asset='no2', size=5, price=0.87, conditionId='c2',
             side='BUY', outcome='No', eventSlug='event-2'),
    ]
    activity = tmp_path / 'activity.jsonl'
    activity.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({'c1': {'yes': False}, 'c2': {'yes': False}}))
    closed = tmp_path / 'closed.jsonl'
    closed.write_text('')
    parsed, files = tnf.load_activity_rows(
        [str(activity)], str(settled), str(closed))
    by_condition = {row['event']: row for row in parsed}
    first = by_condition['event-1']
    assert first['first_side'] == 'no'
    assert first['first_price'] == 0.82
    assert first['both_sides'] is True
    assert abs(first['pair_lock'] - 0.32) < 1e-12
    assert abs(first['residual'] - 1.08) < 1e-12
    assert abs(first['total'] - 1.40) < 1e-12
    assert by_condition['event-2']['both_sides'] is False
    assert len(files) == 1


if __name__ == '__main__':
    raise SystemExit('run with pytest')
