#!/usr/bin/env python3
"""Tests for the read-only combined live intent preview."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combined_live_preview as p


@pytest.fixture(autouse=True)
def _restore_combined_config():
    saved = (dict(p.cs.Q_CFG), dict(p.cs.LOW_CFG), dict(p.cs.YES_CFG),
             dict(p.cs.COMBINED_CFG), tuple(p.cs.SLEEVE_ORDER))
    try:
        yield
    finally:
        for cfg, old in ((p.cs.Q_CFG, saved[0]), (p.cs.LOW_CFG, saved[1]),
                         (p.cs.YES_CFG, saved[2]),
                         (p.cs.COMBINED_CFG, saved[3])):
            cfg.clear()
            cfg.update(old)
        p.cs.SLEEVE_ORDER = saved[4]


def test_configure_tail5():
    saved = (dict(p.cs.Q_CFG), dict(p.cs.LOW_CFG), dict(p.cs.YES_CFG),
             dict(p.cs.COMBINED_CFG), tuple(p.cs.SLEEVE_ORDER))
    try:
        p.cs.YES_CFG['enabled'] = True
        p.configure_tail5()
        assert p.cs.Q_CFG['tail_size'] == 5
        assert p.cs.Q_CFG['tail_size_min'] == 0.92
        assert p.cs.Q_CFG['max_hours_to_end'] == 12
        assert p.cs.Q_CFG['max_quotes'] == 300
        assert p.cs.LOW_CFG['size'] == 150
        assert p.cs.LOW_CFG['min_edge'] == 0.03
        assert p.cs.LOW_CFG['pair_complete_at_cap'] is False
        assert 'pair_complete_min_edge' not in p.cs.LOW_CFG
        assert p.cs.LOW_CFG['max_quotes'] == 300
        assert p.cs.COMBINED_CFG['max_quotes'] == 300
        assert p.cs.YES_CFG['enabled'] is False
        assert (p.cs.LOW_CFG['min_hours_to_end'],
                p.cs.LOW_CFG['max_hours_to_end']) == (24, 48)
        assert tuple(p.cs.SLEEVE_ORDER) == ('low', 'q')
    finally:
        for cfg, old in ((p.cs.Q_CFG, saved[0]), (p.cs.LOW_CFG, saved[1]),
                         (p.cs.YES_CFG, saved[2]),
                         (p.cs.COMBINED_CFG, saved[3])):
            cfg.clear()
            cfg.update(old)
        p.cs.SLEEVE_ORDER = saved[4]


def test_configure_b_profile():
    saved = (dict(p.cs.Q_CFG), dict(p.cs.LOW_CFG),
             dict(p.cs.COMBINED_CFG), tuple(p.cs.SLEEVE_ORDER))
    try:
        p.configure_tail5(p.B)
        assert p.cs.Q_CFG['size'] == 200.0
        assert p.cs.Q_CFG['fav_size'] == 200.0
        assert p.cs.Q_CFG['fav_size_min'] == 0.80
        assert p.cs.Q_CFG['min_leg_price'] == 0.80
        assert p.cs.Q_CFG['max_leg_price'] == 0.95
        assert p.cs.Q_CFG['premium_size'] == 67.0
        assert p.cs.Q_CFG['tail_size'] == 5.0
        assert p.cs.Q_CFG['tail_size_min'] == 0.92
        assert p.cs.Q_CFG['queue_mult'] == 2.0
        assert p.cs.LOW_CFG['queue_mult'] == 2.0
        assert p.cs.COMBINED_CFG['queue_mult'] == 2.0
        assert p.cs.Q_CFG['max_quotes'] == 300
        assert p.cs.LOW_CFG['max_quotes'] == 300
        assert p.cs.COMBINED_CFG['max_quotes'] == 300
        assert p.cs.LOW_CFG['size'] == 150.0
        assert p.cs.LOW_CFG['min_edge'] == 0.03
        assert tuple(p.cs.SLEEVE_ORDER) == ('low', 'q')
        assert p.profile_from_argv(['--profile', 'b']) == 'b'
        assert p.profile_from_argv(['--profile=b']) == 'b'
        assert p.profile_from_argv([]) == 'tail5'
        assert p.PROFILES['b250']['low_size'] == 250
        assert p.PROFILES['b300']['low_size'] == 300
        assert p.PROFILES['b250_atcap3c']['low_size'] == 250
        assert p.PROFILES['b250_atcap3c']['low_pair_at_cap'] is True
        assert p.PROFILES['b250_atcap3c']['low_pair_min_edge'] == 0.03
    finally:
        for cfg, old in ((p.cs.Q_CFG, saved[0]), (p.cs.LOW_CFG, saved[1]),
                         (p.cs.COMBINED_CFG, saved[2])):
            cfg.clear()
            cfg.update(old)
        p.cs.SLEEVE_ORDER = saved[3]


def test_configure_atcap_profile_propagates_to_engine():
    p.configure_tail5(p.B250_ATCAP3C)
    assert p.cs.LOW_CFG['size'] == 250.0
    assert p.cs.LOW_CFG['pair_complete_at_cap'] is True
    assert p.cs.LOW_CFG['pair_complete_min_edge'] == 0.03
    assert p.cs.Q_CFG['pair_complete_at_cap'] is False
    cfg = p.config_from_args(
        p.add_config_args(__import__('argparse').ArgumentParser(),
                          defaults=p.B250_ATCAP3C).parse_args([]),
        base=p.B250_ATCAP3C)
    assert cfg['low_pair_at_cap'] is True
    assert cfg['low_pair_min_edge'] == 0.03


def test_configure_lowonly_profile_disables_q_without_changing_low():
    cfg = p.configure_tail5(p.LOWONLY_S250_ATCAP3C)
    assert cfg['profile'] == 'lowonly_s250_atcap3c'
    assert cfg['exposure'] == 5000
    assert p.cs.Q_CFG['size'] == 0.0
    assert p.cs.Q_CFG['fav_size'] == 0.0
    assert (p.cs.Q_CFG['min_hours_to_end'],
            p.cs.Q_CFG['max_hours_to_end']) == (0.0, 0.0)
    assert p.cs.Q_CFG['tail_size'] is None
    assert p.cs.Q_CFG['tail_size_min'] is None
    assert p.cs.Q_CFG['premium_size'] == 67.0
    assert p.cs.LOW_CFG['size'] == 250.0
    assert p.cs.LOW_CFG['min_edge'] == 0.03
    assert (p.cs.LOW_CFG['min_leg_price'],
            p.cs.LOW_CFG['max_leg_price']) == (0.80, 0.85)
    assert (p.cs.LOW_CFG['min_hours_to_end'],
            p.cs.LOW_CFG['max_hours_to_end']) == (24.0, 48.0)
    assert p.cs.LOW_CFG['pair_complete_at_cap'] is True
    assert p.cs.LOW_CFG['pair_complete_min_edge'] == 0.03
    assert p.cs.COMBINED_CFG['max_exposure'] == 5000.0


def test_rows_to_intents_maps_tokens_and_filters():
    cond = '0xabc'
    rows = [
        dict(cond=cond, leg='no', price=0.921, size=5.0),
        dict(cond=cond, leg='yes', price=0.079, size=4.0),
    ]
    intents, off_grid, undersized, duplicates = p.rows_to_intents(
        rows, {cond: 0.001}, {cond: ('yes-token', 'no-token')})
    assert len(intents) == 1
    assert intents[0]['token'] == 'no-token'
    assert intents[0]['price'] == 0.921
    assert len(undersized) == 1
    assert not off_grid
    assert duplicates == 0


def test_rows_to_intents_dedupes_equal_levels():
    cond = '0xabc'
    rows = [
        dict(cond=cond, leg='no', price=0.92, size=100.0,
             sleeves=['q'], sleeve_sizes={'q': 100.0}),
        dict(cond=cond, leg='no', price=0.92, size=50.0,
             sleeves=['low'], sleeve_sizes={'low': 50.0}),
    ]
    intents, off_grid, undersized, duplicates = p.rows_to_intents(
        rows, {cond: 0.01}, {cond: ('yes-token', 'no-token')})
    assert len(intents) == 1
    assert intents[0]['size'] == 150.0
    assert intents[0]['sleeves'] == ['q', 'low']
    assert intents[0]['sleeve_sizes'] == {'q': 100.0, 'low': 50.0}
    assert duplicates == 1
    assert not off_grid and not undersized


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
    assert len(kept) == 2 and [x['cond'] for x in kept] == ['c2', 'c3']
    assert kept[0]['size'] == 120.0
    assert kept[1]['size'] == 80.0
    assert len(trimmed) == 1
    assert trimmed[0]['cond'] == 'c3' and trimmed[0]['reason'] == 'resized'
    assert trimmed[0]['kept_size'] == 80.0
    assert sum(x['price'] * x['size'] for x in kept) == 100.0


def test_event_cap_drops_remainder_below_exchange_minimum():
    books = {'c1': {'slug': 'highest-temperature-in-nyc-on-october-25-2026'},
             'c2': {'slug': 'highest-temperature-in-nyc-on-october-25-2026'}}
    positions = {'c1': dict(yes_cost=499.0, no_cost=0.0)}
    intents = [dict(cond='c2', leg='no', token='t2', price=0.5, size=100.0)]
    kept, trimmed = p.cap_intents_by_event(intents, positions, books, 500.0)
    assert not kept
    assert len(trimmed) == 1 and trimmed[0]['reason'] == 'dropped'


def test_event_cap_scales_shared_sleeve_ownership():
    books = {'c1': {'slug': 'highest-temperature-in-nyc-on-october-25-2026'}}
    positions = {'p1': dict(yes_cost=400.0, no_cost=0.0)}
    intents = [dict(cond='c1', leg='no', token='t1', price=0.50, size=300.0,
                    sleeves=['q', 'low'],
                    sleeve_sizes={'q': 200.0, 'low': 100.0})]
    kept, trimmed = p.cap_intents_by_event(
        intents, positions, books, 500.0,
        books_last={'p1': {'slug': books['c1']['slug']}})
    assert len(kept) == 1 and len(trimmed) == 1
    assert kept[0]['size'] == 200.0
    assert abs(kept[0]['sleeve_sizes']['q'] - 400.0 / 3) < 1e-9
    assert abs(kept[0]['sleeve_sizes']['low'] - 200.0 / 3) < 1e-9
    assert abs(sum(kept[0]['sleeve_sizes'].values()) - kept[0]['size']) < 1e-9


def test_order_size_is_floored_to_exchange_precision():
    cond = '0xabc'
    rows = [dict(cond=cond, leg='no', price=0.50, size=12.349)]
    intents, _off, _under, _dup = p.rows_to_intents(
        rows, {cond: 0.01}, {cond: ('y', 'n')})
    assert intents[0]['size'] == 12.34


def test_books_as_of_snapshot_are_causal():
    state = {'_books_last': {
        'old': {'ts': 90, 'no_bid': 0.9},
        'now': {'ts': 100, 'no_bid': 0.91},
        'future': {'ts': 101, 'no_bid': 0.92},
        'stale': {'ts': 0, 'no_bid': 0.8},
    }}
    books = p.books_as_of(state, snapshot_ts=100, keep=300)
    assert set(books) == {'old', 'now'}, books


def test_preview_rejects_duplicate_state_keys(tmp_path, monkeypatch):
    (tmp_path / 'state.json').write_text('{"intervals": [], "intervals": []}')
    monkeypatch.setattr(p.shadow, 'load_universe',
                        lambda: ([], {}, {}, {}))
    monkeypatch.setattr(p.shadow, 'load_pyes', lambda: ({}, {}))
    monkeypatch.setattr(p.cs, 'load_prewarm', lambda state: 0)
    with pytest.raises(ValueError):
        p.preview(str(tmp_path))


if __name__ == '__main__':
    test_configure_tail5()
    test_configure_b_profile()
    test_rows_to_intents_maps_tokens_and_filters()
    test_rows_to_intents_dedupes_equal_levels()
    test_shared_event_cap_before_orders()
    test_event_cap_drops_remainder_below_exchange_minimum()
    test_event_cap_scales_shared_sleeve_ownership()
    test_order_size_is_floored_to_exchange_precision()
    test_books_as_of_snapshot_are_causal()
    print('combined live preview: OK')
