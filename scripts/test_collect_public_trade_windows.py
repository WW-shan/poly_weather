import json

import pytest

import collect_public_trade_windows as ctw


def _target(ts, side, price, *, cond='cond', asset='no', outcome='No'):
    return {
        'timestamp': ts, 'type': 'TRADE', 'conditionId': cond,
        'asset': asset, 'side': side, 'outcome': outcome,
        'size': 10, 'usdcSize': price * 10, 'price': price,
        'transactionHash': f'target-{ts}-{side}',
    }


def _print(ts, side, price, *, cond='cond', asset='no', tx=None):
    return {
        'timestamp': ts, 'condition_id': cond, 'token_id': asset,
        'side': side, 'price': price, 'size': 5,
        'transaction_hash': tx or f'public-{ts}-{side}',
    }


def test_build_condition_windows_filters_entries_and_merges_intervals():
    activity = [
        _target(100, 'BUY', .90),
        _target(105, 'SELL', .95),
        _target(200, 'BUY', .99),
        _target(300, 'BUY', .99, cond='other'),
    ]

    windows = ctw.build_condition_windows(
        activity, outcomes={'no'}, min_entry_price=.8,
        max_entry_price=.95, max_wait=30)

    assert list(windows) == ['cond']
    assert windows['cond'] == [[100, 135]]


def test_collect_condition_keeps_only_rows_after_signal_within_window():
    windows = [[100, 130]]

    def fetch_page(_condition, cursor):
        if cursor is None:
            return {
                'data': [
                    _print(140, 'SELL', .91),
                    _print(120, 'SELL', .90),
                    _print(99, 'SELL', .89),
                ],
                'pagination': {'has_more': True, 'next_cursor': 'next',
                               'limit': 3, 'offset': 0},
            }
        return {
            'data': [_print(90, 'SELL', .88)],
            'pagination': {'has_more': True, 'next_cursor': 'older',
                           'limit': 3, 'offset': 0},
        }

    record = ctw.collect_condition_windows(
        'cond', windows, fetch_page, max_pages=10)

    assert record['ok'] is True
    assert record['complete'] is True
    assert record['boundary_proof'] == 'below_window'
    assert [row['timestamp'] for row in record['rows']] == [120]


def test_collect_condition_failure_is_explicit():
    def fetch_page(_condition, _cursor):
        raise RuntimeError('boom')

    record = ctw.collect_condition_windows(
        'cond', [[100, 130]], fetch_page, max_pages=2)

    assert record['ok'] is False
    assert record['complete'] is False
    assert 'boom' in record['error']


def test_collect_all_requires_complete_condition_set():
    activity = [json.loads(json.dumps(_target(100, 'BUY', .9)))]

    def fetch(_condition, _cursor):
        return {
            'data': [_print(105, 'SELL', .9)],
            'pagination': {'has_more': False, 'next_cursor': None,
                           'limit': 1, 'offset': 0},
        }

    rows, receipt = ctw.collect_all(
        activity, outcomes={'no'}, min_entry_price=.8,
        max_entry_price=.95, max_wait=30, workers=1, max_pages=3,
        fetch_page=fetch)

    assert len(rows) == 1
    assert receipt['complete'] is True
    assert receipt['condition_count'] == 1
