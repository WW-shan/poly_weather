#!/usr/bin/env python3
"""Tests for the read-only combined live intent preview."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combined_live_preview as p


def test_configure_tail5():
    saved = (dict(p.cs.Q_CFG), dict(p.cs.LOW_CFG),
             dict(p.cs.COMBINED_CFG), tuple(p.cs.SLEEVE_ORDER))
    try:
        p.configure_tail5()
        assert p.cs.Q_CFG['tail_size'] == 5
        assert p.cs.Q_CFG['tail_size_min'] == 0.92
        assert p.cs.Q_CFG['max_hours_to_end'] == 12
        assert p.cs.LOW_CFG['size'] == 150
        assert p.cs.LOW_CFG['min_edge'] == 0.03
        assert tuple(p.cs.SLEEVE_ORDER) == ('low', 'q')
    finally:
        for cfg, old in ((p.cs.Q_CFG, saved[0]), (p.cs.LOW_CFG, saved[1]),
                         (p.cs.COMBINED_CFG, saved[2])):
            cfg.clear()
            cfg.update(old)
        p.cs.SLEEVE_ORDER = saved[3]


def test_rows_to_intents_maps_tokens_and_filters():
    cond = '0xabc'
    rows = [
        dict(cond=cond, leg='no', price=0.921, size=5.0),
        dict(cond=cond, leg='yes', price=0.079, size=4.0),
    ]
    intents, off_grid, undersized = p.rows_to_intents(
        rows, {cond: 0.001}, {cond: ('yes-token', 'no-token')})
    assert len(intents) == 1
    assert intents[0]['token'] == 'no-token'
    assert intents[0]['price'] == 0.921
    assert len(undersized) == 1
    assert not off_grid


def test_shared_event_cap_before_orders():
    books = {'c1': {'slug': 'highest-temperature-in-nyc-on-october-25-2026'},
             'c2': {'slug': 'highest-temperature-in-nyc-on-october-25-2026'},
             'c3': {'slug': 'highest-temperature-in-nyc-on-october-25-2026'}}
    positions = {'c1': dict(yes_cost=400.0, no_cost=0.0)}
    intents = [
        dict(cond='c2', leg='no', token='t2', price=0.5, size=120.0),
        dict(cond='c3', leg='no', token='t3', price=0.5, size=120.0),
    ]
    kept, trimmed = p.cap_intents_by_event(intents, positions, books, 500.0)
    assert len(kept) == 1 and kept[0]['cond'] == 'c2'
    assert len(trimmed) == 1 and trimmed[0]['cond'] == 'c3'


if __name__ == '__main__':
    test_configure_tail5()
    test_rows_to_intents_maps_tokens_and_filters()
    test_shared_event_cap_before_orders()
    print('combined live preview: OK')
