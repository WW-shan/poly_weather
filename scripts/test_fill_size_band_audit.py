#!/usr/bin/env python3
"""Tests for clean-NO price-band x fill-size summaries."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_size_band_audit as fsb


def row(price, size, event='e1'):
    return dict(cond=event, event=event, price=price, size=size, win=1.0,
                band=fsb.band_for(price), size_bucket=fsb.size_bucket(size),
                run='r1')


def test_band_and_size_boundaries():
    assert fsb.band_for(0.84) == 'low_0.80-0.85'
    assert fsb.band_for(0.85) == 'q_0.85-0.88'
    assert fsb.band_for(0.88) == 'q_0.88-0.90'
    assert fsb.band_for(0.92) == 'q_0.92-0.95'
    assert fsb.band_for(0.95) is None
    assert fsb.size_bucket(4.9) == '<5'
    assert fsb.size_bucket(5.0) == '5-10'
    assert fsb.size_bucket(10.0) == '10-20'
    assert fsb.size_bucket(100.0) == '100+'


def test_settle_no_win_requires_strict_0_1():
    assert fsb.settle_no_win({'no': True, 'yes': False}) == 1.0
    assert fsb.settle_no_win({'no': False, 'yes': True}) == 0.0
    assert fsb.settle_no_win({'no': True, 'yes': True}) is None
    assert fsb.settle_no_win({'no': False, 'yes': False}) is None
    assert fsb.settle_no_win(None) is None


def test_summarize_keeps_band_size_cells_separate():
    rows = [row(0.84, 5.0, 'e1'), row(0.86, 5.0, 'e2'),
            row(0.89, 10.0, 'e3')]
    out = fsb.summarize_rows(rows, bootstrap_n=0)
    assert out['overall']['fills'] == 3
    assert out['cells']['low_0.80-0.85|5-10']['fills'] == 1
    assert out['cells']['q_0.85-0.88|5-10']['fills'] == 1
    assert out['cells']['q_0.88-0.90|10-20']['fills'] == 1
    assert abs(out['bands']['low_0.80-0.85']['edge_c'] - 16.0) < 1e-9


def test_event_concentration_identifies_worst_event_cluster():
    rows = [row(0.85, 10.0, 'winner'), row(0.85, 10.0, 'winner'),
            row(0.85, 10.0, 'loser')]
    rows[2]['win'] = 0.0
    out = fsb.event_concentration(rows, bootstrap_n=0)
    assert out['events'] == 2
    assert out['positive_events'] == 1
    assert out['negative_events'] == 1
    assert out['worst_event'] == 'loser'
    assert abs(out['ex_worst_event_pnl_usd'] - 3.0) < 1e-12


if __name__ == '__main__':
    raise SystemExit('run with pytest')
