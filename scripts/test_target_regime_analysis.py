#!/usr/bin/env python3
"""Tests for the target desk's long-horizon attribution helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_regime_analysis as tra


def leg(shares=100.0, value=100.0, cost=90.0, realized=5.0,
        end='2026-10-20', event='event-a'):
    return dict(shares=shares, value=value, cost=cost, realized=realized,
                end=end, event=event)


def test_clean_single_leg_no_excludes_pairs_and_open_legs():
    closed = {
        'clean': {'no': leg()},
        'paired': {'yes': leg(), 'no': leg()},
        'mixed-open': {'no': leg()},
        'old': {'no': leg(end='2026-04-30')},
    }
    opened = {'mixed-open': {'yes': leg()}}
    out = tra.clean_single_leg_no(closed, opened)
    assert [x['event'] for x in out] == ['event-a'], out


def test_cluster_totals_aggregate_buckets_by_event():
    records = [leg(shares=10, value=11, cost=9, realized=2, event='e1'),
               leg(shares=20, value=20, cost=18, realized=1, event='e1'),
               leg(shares=30, value=30, cost=24, realized=4, event='e2')]
    out = tra.cluster_totals(records)
    assert out['e1'] == [30.0, 4.0, 3.0, 2], out
    assert out['e2'] == [30.0, 6.0, 4.0, 1], out


def test_event_bootstrap_reports_event_clustered_interval():
    records = []
    for i in range(20):
        records.append(leg(shares=10, value=10, cost=9, realized=1,
                           event=f'e{i}'))
    out = tra.event_bootstrap(records, n_boot=200)
    assert out['clusters'] == 20, out
    assert out['shares'] == 200.0, out
    assert abs(out['settle_c'] - 10.0) < 1e-9, out
    assert abs(out['realized_c'] - 10.0) < 1e-9, out
    assert out['settle_ci'][0] <= out['settle_c'] <= out['settle_ci'][1], out


def test_activity_lead_and_size_buckets():
    assert [tra.lead_bucket(x) for x in (0, 3, 6, 12, 24, 48)] == [
        '0-3h', '3-6h', '6-12h', '12-24h', '24-48h', '48h+']
    assert [tra.size_bucket(x) for x in (1, 5, 10, 20, 50)] == [
        '<5', '5-10', '10-20', '20-50', '50+']


def test_activity_win_requires_strict_outcome_not_mark():
    outcomes = {'yes': (True, 'settled'), 'no': (False, 'settled')}
    assert tra.settled_no_win(outcomes, 'no') == 1.0
    assert tra.settled_no_win(outcomes, 'yes') == 0.0
    assert tra.settled_no_win(outcomes, 'missing') is None


def test_fine_lead_bucket_boundaries():
    assert tra.lead_bucket_3h(0.1) == 0
    assert tra.lead_bucket_3h(3.0) == 3
    assert tra.lead_bucket_3h(47.9) == 45
    assert tra.lead_bucket_3h(72.0) == 69
    assert tra.lead_bucket_3h(72.1) is None


if __name__ == '__main__':
    raise SystemExit('run with pytest')
