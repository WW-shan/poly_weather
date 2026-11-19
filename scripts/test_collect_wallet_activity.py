import json

import pytest

import collect_wallet_activity as cwa


def _page(rows, *, has_more, cursor=None, limit=2, offset=0):
    return {
        'data': rows,
        'pagination': {
            'has_more': has_more,
            'next_cursor': cursor,
            'limit': limit,
            'offset': offset,
        },
    }


WALLET = '0x' + 'a' * 40


def _row(ts, tx, *, user=WALLET, side='BUY', price=.97):
    return {
        'proxy_wallet': user,
        'timestamp': ts,
        'condition_id': 'cond',
        'type': 'TRADE',
        'size': 5,
        'usdc_size': 5 * price,
        'transaction_hash': tx,
        'price': price,
        'token_id': 'token',
        'side': side,
        'outcome_index': 1,
        'title': 'Title',
        'slug': 'slug',
        'event_slug': 'event',
        'outcome': 'No',
    }


def test_collect_activity_follows_cursor_and_normalizes_rows():
    calls = []

    def fetch_page(cursor):
        calls.append(cursor)
        if cursor is None:
            return _page([
                _row(200, '0x2'),
                _row(100, '0x1'),
            ], has_more=True, cursor='next')
        return _page([_row(50, '0x0')], has_more=False)

    rows, receipt = cwa.collect_activity(
        fetch_page, user=WALLET, page_limit=2, max_pages=10)

    assert calls == [None, 'next']
    assert [row['transactionHash'] for row in rows] == ['0x0', '0x1', '0x2']
    assert rows[0]['conditionId'] == 'cond'
    assert receipt['complete'] is True
    assert receipt['next_offset_proof'] == 'cursor_exhausted'
    assert receipt['row_count'] == 3


def test_collect_activity_filters_start_and_deduplicates_exact_rows():
    duplicate = _row(150, '0x2')

    def fetch_page(_cursor):
        return _page([
            duplicate,
            duplicate,
            _row(99, '0x1'),
        ], has_more=True, cursor='unused')

    rows, receipt = cwa.collect_activity(
        fetch_page, user=WALLET, start=100, page_limit=3, max_pages=10)

    assert [row['transactionHash'] for row in rows] == ['0x2']
    assert receipt['unique_row_count'] == 1
    assert receipt['exact_duplicate_count'] == 1
    assert receipt['rows_outside_start'] == 1
    assert receipt['complete'] is True
    assert receipt['next_offset_proof'] == 'start_reached'


def test_collect_activity_is_incomplete_at_page_cap():
    def fetch_page(cursor):
        if cursor is None:
            return _page([_row(200, '0x2')], has_more=True, cursor='next', limit=1)
        return _page([_row(100, '0x1')], has_more=True, cursor='again', limit=1)

    rows, receipt = cwa.collect_activity(
        fetch_page, user=WALLET, page_limit=1, max_pages=2)

    assert len(rows) == 2
    assert receipt['complete'] is False
    assert receipt['next_offset_proof'] == 'page_cap'
    assert receipt['next_cursor'] == 'again'


def test_publish_keeps_canonical_files_absent_when_incomplete(tmp_path):
    out = tmp_path / 'activity.jsonl'
    receipt_path = tmp_path / 'activity.receipt.json'
    receipt = {'complete': False, 'row_count': 1}

    data_path, written = cwa.publish(
        out, receipt_path, [{'timestamp': 1}], receipt)

    assert data_path == str(out) + '.partial'
    assert receipt_path.exists() is False
    assert (tmp_path / 'activity.receipt.json.partial').exists()
    assert written['complete'] is False


def test_collect_activity_rejects_repeated_cursor():
    def fetch_page(cursor):
        return _page([_row(100, cursor or 'first')], has_more=True,
                     cursor='same', limit=1)

    with pytest.raises(RuntimeError, match='repeated cursor'):
        cwa.collect_activity(
            fetch_page, user=WALLET, page_limit=1, max_pages=3)


def test_collect_activity_rejects_malformed_pagination():
    def fetch_page(_cursor):
        return {'data': [], 'pagination': {'has_more': True}}

    with pytest.raises(ValueError, match='next_cursor'):
        cwa.collect_activity(
            fetch_page, user=WALLET, page_limit=1, max_pages=3)


def test_collect_activity_preserves_api_order_for_same_timestamp():
    def fetch_page(_cursor):
        return _page([
            _row(100, '0xb'),
            _row(100, '0xa'),
            _row(50, '0x0'),
        ], has_more=False)

    rows, _receipt = cwa.collect_activity(
        fetch_page, user=WALLET, page_limit=3, max_pages=2)

    assert [row['transactionHash'] for row in rows] == ['0x0', '0xb', '0xa']
