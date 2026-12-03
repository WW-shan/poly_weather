#!/usr/bin/env python3
"""Tests for the on-chain target fill latency probe."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_chain_signal_latency as chain


def _fill(**updates):
    fill = {
        'order_hash': '0xorder',
        'role': 'taker',
        'event_role': 'maker',
        'order_role': 'taker',
        'target_order': True,
        'side': 'buy',
        'token': 't1',
        'maker_amount': 500000,
        'taker_amount': 5000000,
        'fee': 0,
        'implied_price': .10,
        'block_number': 100,
        'tx': '0xtx',
        'log_index': 1,
    }
    fill.update(updates)
    return fill


def test_normalise_fill_filters_buys_and_maps_leg():
    row = chain.normalise_decoded_fill(
        _fill(), token_map={'t1': ('c1', 'yes')})
    assert row['cond'] == 'c1'
    assert row['leg'] == 'yes'
    assert row['side'] == 'buy'
    assert row['price'] == .10
    assert row['size'] == 5.0
    assert row['cheap_yes'] is True
    assert row['taker_cheap_yes'] is True
    assert chain.normalise_decoded_fill(
        _fill(side='sell'), token_map={'t1': ('c1', 'yes')}) is None
    assert chain.normalise_decoded_fill(
        _fill(token='missing'), token_map={}) is None


def test_book_copyability_uses_five_shares_and_one_cent_budget():
    row = {
        'cond': 'c1', 'leg': 'yes', 'price': .03, 'size': 5.0,
        'tx': '0xtx', 'token': 't1', 'activity_ts': 100.0,
    }
    good = {'timestamp': '100000', 'tick_size': '.01',
            'bids': [{'price': '.02', 'size': '10'}],
            'asks': [{'price': '.03', 'size': '5'}]}
    bad = {'timestamp': '100000', 'tick_size': '.01',
           'bids': [{'price': '.02', 'size': '10'}],
           'asks': [{'price': '.04', 'size': '5'}]}
    assert chain.annotate_book(row, good, detected_ts=101.0)['copyable_5shares_1c'] is True
    assert chain.annotate_book(row, bad, detected_ts=101.0)['copyable_5shares_1c'] is False


def test_signal_breakdowns_separate_event_role_from_target_order_role():
    rows = [
        {'role': 'maker', 'order_role': 'maker', 'target_order': True,
         'leg': 'yes', 'cheap_yes': True, 'taker_cheap_yes': False,
         'copyable_5shares_1c': False, 'tx': 'a', 'cond': 'c1',
         'book_timestamp_age_seconds': 1.0},
        {'role': 'taker', 'order_role': 'taker', 'target_order': True,
         'leg': 'yes', 'cheap_yes': True, 'taker_cheap_yes': True,
         'copyable_5shares_1c': True, 'tx': 'b', 'cond': 'c2',
         'book_timestamp_age_seconds': 2.0},
        {'role': 'taker', 'order_role': None, 'target_order': False,
         'leg': 'yes', 'cheap_yes': True, 'taker_cheap_yes': False,
         'copyable_5shares_1c': False, 'tx': 'c', 'cond': 'c3',
         'book_timestamp_age_seconds': -1.0},
    ]
    got = chain.signal_breakdowns(rows)
    assert got['by_event_role']['maker']['signals'] == 1
    assert got['by_event_role']['taker']['signals'] == 2
    assert got['by_target_order_role']['maker']['signals'] == 1
    assert got['by_target_order_role']['taker']['signals'] == 1
    assert got['by_target_order_role']['not_target_order']['signals'] == 1
    assert got['taker_cheap_yes']['copyable'] == 1
    assert got['copyable_book_after_block'] == 1
    assert got['copyable_book_before_block'] == 0
