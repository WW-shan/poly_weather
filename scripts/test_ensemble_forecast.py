#!/usr/bin/env python3
"""Tests for archived ensemble weather probability helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ensemble_forecast as ef
import ensemble_maker as em


def test_event_date_and_daily_maxima():
    assert ef.event_date('highest-temperature-in-amsterdam-on-october-14-2026') == '2026-10-14'
    payload = {'hourly': {
        'time': ['2026-10-14T00:00', '2026-10-14T06:00', '2026-10-14T12:00'],
        'temperature_2m_previous_day1_ecmwf_ifs025': [8.0, 12.0, 10.0],
        'temperature_2m_previous_day1_gfs025': [9.0, None, 11.0],
    }}
    out = ef.daily_maxima(payload, lead=1)
    assert out['ecmwf_ifs025']['2026-10-14'] == 12.0
    assert out['gfs025']['2026-10-14'] == 11.0
    print('ensemble daily maxima                  : OK')


def test_bucket_probability_modes():
    assert ef.bucket_probability([10.0, 12.0, 14.0], (10.5, 12.5), mode='raw') == 1 / 3
    assert ef.bucket_probability([10.0, 12.0, 14.0], (10.5, 12.5), mode='raw') < \
        ef.bucket_probability([12.0, 12.0, 12.0], (10.5, 12.5), mode='raw')
    p = ef.bucket_probability([12.0], (10.5, 12.5), mode='gauss', sigma=1.0)
    assert 0.55 < p < 0.70
    print('ensemble bucket probability            : OK')


def test_maker_fill_direct_and_mint():
    prints = {
        'yes': [(100, 'BUY', 0.50, 5), (110, 'SELL', 0.40, 7)],
        'no': [(100, 'BUY', 0.70, 4)],
    }
    assert em.first_maker_fill(prints, 105, 120, 'yes', 'no', 0.40, 5) == (110, 5)
    prints2 = {'yes': [(100, 'BUY', 0.50, 5), (110, 'SELL', 0.50, 7)],
               'no': [(105, 'BUY', 0.60, 4)]}
    assert em.first_maker_fill(prints2, 100, 120, 'yes', 'no', 0.40, 5) == (105, 4)
    print('ensemble maker fill                    : OK')


if __name__ == '__main__':
    test_event_date_and_daily_maxima()
    test_bucket_probability_modes()
    test_maker_fill_direct_and_mint()
