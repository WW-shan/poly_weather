#!/usr/bin/env python3
"""Regression tests for recorder print de-duplication."""
import io
import json
import os
import signal
import sys
import pytest
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recorder


def test_recorder_cli_book_fetch_defaults():
    args = recorder.parse_args([])
    assert args.book_budget == 90
    assert args.book_workers == 8
    assert args.extra_book_budget == 60
    assert args.extra_book_workers == 4


def test_recorder_cli_accepts_book_fetch_overrides():
    args = recorder.parse_args([
        '--book-budget', '120', '--book-workers', '12',
        '--extra-book-budget', '45', '--extra-book-workers', '3',
    ])
    assert args.book_budget == 120
    assert args.book_workers == 12
    assert args.extra_book_budget == 45
    assert args.extra_book_workers == 3


@pytest.mark.parametrize('flag', ['--book-budget', '--extra-book-budget'])
def test_recorder_cli_rejects_nonfinite_budgets(flag):
    with pytest.raises(SystemExit):
        recorder.parse_args([flag, 'nan'])
    with pytest.raises(SystemExit):
        recorder.parse_args([flag, 'inf'])


def _row(ts, wallet, asset='A1'):
    return dict(timestamp=ts, conditionId='C1', asset=asset, price=0.5,
                size=10, side='BUY', proxyWallet=wallet)


def _v2_row(ts, wallet, asset='A1'):
    return dict(timestamp=ts, condition_id='C1', token_id=asset, price=0.5,
                size=10, side='BUY', proxy_wallet=wallet)


def _v2_page(rows, next_cursor=None):
    return {
        'data': rows,
        'pagination': {
            'limit': len(rows),
            'offset': 0,
            'has_more': next_cursor is not None,
            'next_cursor': next_cursor,
        },
    }


def test_normalize_trade_maps_v2_fields():
    row = recorder.normalize_trade(_v2_row(200, '0xW1'))
    assert row is not None
    assert row['ts'] == 200
    assert row['asset'] == 'A1'
    assert row['conditionId'] == 'C1'
    assert row['wallet'] == '0xW1'


def test_poll_trades_uses_v2_cursor_envelope(monkeypatch):
    now = int(time.time())
    urls = []
    pages = [
        _v2_page([_v2_row(now, '0xW1')], next_cursor='cursor-2'),
        _v2_page([_v2_row(now, '0xW2')]),
    ]

    def fake_fetch(url, *args, **kwargs):
        urls.append(url)
        return pages.pop(0)

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=2) == 2
    assert [row['wallet'] for row in map(json.loads, fh.getvalue().splitlines())] == [
        '0xW1', '0xW2']
    assert '/v2/trades?' in urls[0], urls[0]
    assert 'offset=' not in ' '.join(urls), urls
    assert 'takerOnly=false' in urls[0], urls[0]
    assert 'takerOnly=false' in urls[1], urls[1]
    assert 'cursor=cursor-2' in urls[1], urls[1]


def test_poll_trades_retries_transient_null_page(monkeypatch):
    """A transient null fetch must be retried, not surfaced as a trade error."""
    now = int(time.time())
    pages = [None, _v2_page([_v2_row(now, '0xW1')])]
    calls = []

    def fake_fetch(url, *args, **kwargs):
        calls.append(url)
        return pages.pop(0)

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 1
    assert len(calls) == 2
    assert len(fh.getvalue().splitlines()) == 1


def test_poll_trades_does_not_raise_after_persistent_transient_null(monkeypatch):
    """A failed supplemental poll is retried and skipped; the next poll resumes."""
    calls = []

    def fake_fetch(url, *args, **kwargs):
        calls.append(url)
        return None

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 0
    assert len(calls) >= 2
    assert fh.getvalue() == ''


def test_poll_trades_records_successful_empty_page_liveness(monkeypatch):
    """A valid empty envelope proves the feed is alive without a fake trade."""
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page([]))
    fh = io.StringIO()
    state = {}
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]

    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 0
    assert state['trade_poll_result']['ok'] is True
    assert state['trade_poll_result']['pages_fetched'] == 1
    assert state['trade_poll_result']['error'] is None
    assert fh.getvalue() == ''


def test_publish_trade_feed_status_preserves_last_success_on_failure(tmp_path):
    path = tmp_path / 'trade_feed_status.json'
    state = {}

    recorder.publish_trade_feed_status(path, {
        'ok': True,
        'pages_fetched': 1,
        'rows_added': 0,
        'error': None,
    }, state, now=1000)
    recorder.publish_trade_feed_status(path, {
        'ok': False,
        'pages_fetched': 0,
        'rows_added': 0,
        'error': 'temporary network failure',
    }, state, now=1005)

    receipt = json.loads(path.read_text())
    assert receipt['status'] == 'failed'
    assert receipt['consecutive_failures'] == 1
    assert receipt['last_success_epoch'] == 1000
    assert receipt['last_attempt_epoch'] == 1005
    assert receipt['last_error'] == 'temporary network failure'


def test_poll_extra_trades_uses_v2_condition_envelope(monkeypatch):
    now = int(time.time())
    urls = []

    def fake_fetch(url, *args, **kwargs):
        urls.append(url)
        return _v2_page([_v2_row(now, '0xW1')])

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    fh = io.StringIO()
    extra = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_extra_trades(extra, fh, {}) == 1
    assert '/v2/trades?' in urls[0], urls[0]
    assert 'condition=C1' in urls[0], urls[0]
    assert 'market=' not in urls[0], urls[0]
    assert 'takerOnly=false' in urls[0], urls[0]


def test_poll_trades_keeps_distinct_wallets(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1'), _row(now, '0xW2')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    state = {}
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 2
    assert len(fh.getvalue().splitlines()) == 2
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 0


def test_poll_trades_keeps_both_counterparties(monkeypatch):
    now = int(time.time())
    rows = [
        _v2_row(now, '0xBUYER'),
        _v2_row(now, '0xSELLER'),
    ]
    rows[0]['side'] = 'BUY'
    rows[1]['side'] = 'SELL'
    rows[1]['transaction_hash'] = rows[0].get('transaction_hash') or '0xTX'
    rows[0]['transaction_hash'] = rows[1]['transaction_hash']
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 2
    out = [json.loads(line) for line in fh.getvalue().splitlines()]
    assert {(row['wallet'], row['side']) for row in out} == {
        ('0xBUYER', 'BUY'), ('0xSELLER', 'SELL')}


def test_poll_trades_keeps_distinct_transactions_with_same_economics(monkeypatch):
    now = int(time.time())
    rows = [
        dict(_v2_row(now, '0xSAME'), transaction_hash='0xTX1'),
        dict(_v2_row(now, '0xSAME'), transaction_hash='0xTX2'),
    ]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    state = {}
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 2
    out = [json.loads(line) for line in fh.getvalue().splitlines()]
    assert [row['transactionHash'] for row in out] == ['0xTX1', '0xTX2']


def test_poll_trades_stamps_ingest_ts(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    before = int(time.time())
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 1
    after = int(time.time())
    row = json.loads(fh.getvalue())
    assert before <= row['ingest_ts'] <= after


def test_poll_extra_trades_keeps_distinct_wallets(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1'), _row(now, '0xW2')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    state = {}
    extra = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_extra_trades(extra, fh, state) == 2
    assert len(fh.getvalue().splitlines()) == 2
    assert recorder.poll_extra_trades(extra, fh, state) == 0


def test_restart_seed_prevents_raw_duplicates(tmp_path, monkeypatch):
    now = int(time.time())
    path = tmp_path / 'trades.jsonl'
    rows = [_row(now, '0xW1'), _row(now, '0xW2')]
    with open(path, 'w') as fh:
        for row in rows:
            fh.write(json.dumps(row) + '\n')
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    state = {'seen': recorder.seed_seen(str(path), 1800)}
    fh = io.StringIO()
    assert recorder.poll_trades([dict(conditionId='C1', bucket='b', yes='A1', no='A2')], fh,
                                state, max_pages=1) == 0
    assert fh.getvalue() == ''

    # The extra-market feed has its own key shape (no condition id).
    extra_path = tmp_path / 'extra.jsonl'
    with open(extra_path, 'w') as fh:
        for row in rows:
            fh.write(json.dumps(row) + '\n')
    state2 = {'seen_extra': recorder.seed_seen(
        str(extra_path), 86400, include_cond=False)}
    fh2 = io.StringIO()
    assert recorder.poll_extra_trades(
        [dict(conditionId='C1', bucket='b', yes='A1', no='A2')], fh2, state2) == 0
    assert fh2.getvalue() == ''


def test_poll_trades_rejects_foreign_asset(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1', asset='A1'),
            _row(now, '0xW2', asset='FOREIGN')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 1
    assert [json.loads(x)['asset'] for x in fh.getvalue().splitlines()] == ['A1']


def test_poll_extra_trades_rejects_foreign_asset(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1', asset='A1'),
            _row(now, '0xW2', asset='FOREIGN')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    extra = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_extra_trades(extra, fh, {}) == 1
    assert [json.loads(x)['asset'] for x in fh.getvalue().splitlines()] == ['A1']


def test_poll_trades_skips_malformed_rows(monkeypatch):
    now = int(time.time())
    rows = [
        _row(now, '0xW1'),
        dict(timestamp=now, conditionId='C1', asset='A1', price='bad',
             size=10, side='BUY', proxyWallet='0xW2'),
        dict(timestamp=now, conditionId='C1', asset='A1', price=0.5,
             size=-1, side='BUY', proxyWallet='0xW3'),
        dict(timestamp=now, conditionId='C1', asset='A1', price=0.5,
             size=10, side='NOPE', proxyWallet='0xW4'),
        dict(timestamp=now, conditionId='C1', asset='A1', price=0.5,
             size=float('inf'), side='BUY', proxyWallet='0xW5'),
        'not-a-row',
    ]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page(rows))
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 1
    assert len(fh.getvalue().splitlines()) == 1


def test_snap_books_rejects_crossed_and_nonfinite(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]

    def fake_books(_toks, **_kw):
        return {
            'Y': {'bids': [dict(price='0.10', size='10')],
                  'asks': [dict(price='0.20', size='10')]},
            'N': {'bids': [dict(price='0.80', size='10')],
                  'asks': [dict(price='0.90', size='10')]},
        }

    monkeypatch.setattr(recorder, 'books', fake_books)
    fh = io.StringIO()
    assert recorder.snap_books(uni, fh) == 1
    assert json.loads(fh.getvalue())['yes_bid'] == 0.10

    crossed = fake_books(None)
    crossed['Y']['bids'][0]['price'] = '0.30'
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: crossed)
    assert recorder.snap_books(uni, io.StringIO()) == 0

    nan = fake_books(None)
    nan['Y']['bids'][0]['price'] = 'nan'
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: nan)
    assert recorder.snap_books(uni, io.StringIO()) == 0


def test_snap_books_preserves_per_leg_server_timestamp_and_hash(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]

    def fake_books(_toks, **_kw):
        return {
            'Y': {'bids': [dict(price='0.10', size='10')],
                  'asks': [dict(price='0.20', size='10')],
                  'timestamp': '1700000000123', 'hash': 'a' * 40},
            'N': {'bids': [dict(price='0.80', size='10')],
                  'asks': [dict(price='0.90', size='10')],
                  'timestamp': '1700000000456', 'hash': 'b' * 40},
        }

    monkeypatch.setattr(recorder, 'books', fake_books)
    fh = io.StringIO()
    assert recorder.snap_books(uni, fh, require_book_provenance=True) == 1
    row = json.loads(fh.getvalue())
    assert row['yes_book_ts_ms'] == 1_700_000_000_123
    assert row['no_book_ts_ms'] == 1_700_000_000_456
    assert row['yes_book_hash'] == 'a' * 40
    assert row['no_book_hash'] == 'b' * 40
    assert row['observed_ts_ms'] >= max(
        row['yes_book_ts_ms'], row['no_book_ts_ms'])


def test_snap_books_fails_closed_without_required_book_provenance(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]

    def fake_books(_toks, **_kw):
        return {
            'Y': {'bids': [dict(price='0.10', size='10')],
                  'asks': [dict(price='0.20', size='10')]},
            'N': {'bids': [dict(price='0.80', size='10')],
                  'asks': [dict(price='0.90', size='10')]},
        }

    monkeypatch.setattr(recorder, 'books', fake_books)
    fh = io.StringIO()
    with pytest.raises(RuntimeError, match='server timestamp/hash'):
        recorder.snap_books(uni, fh, require_book_provenance=True)
    assert fh.getvalue() == ''


def test_snap_books_ignores_expired_markets(monkeypatch):
    uni = [
        dict(conditionId='ACTIVE', yes='Y', no='N', slug='active',
             tick=0.001, end='2999-01-01T00:00:00Z'),
        dict(conditionId='EXPIRED', yes='Y2', no='N2', slug='expired',
             tick=0.001, end='2000-01-01T00:00:00Z'),
    ]
    seen = []

    def fake_books(toks, **kwargs):
        seen.extend(toks)
        return {
            'Y': {'bids': [dict(price='0.10', size='10')],
                  'asks': [dict(price='0.20', size='10')]},
            'N': {'bids': [dict(price='0.80', size='10')],
                  'asks': [dict(price='0.90', size='10')]},
        }

    monkeypatch.setattr(recorder, 'books', fake_books)
    fh = io.StringIO()
    assert recorder.snap_books(uni, fh) == 1
    assert set(seen) == {'Y', 'N'}
    assert json.loads(fh.getvalue())['cond'] == 'ACTIVE'


def test_snap_books_fails_closed_on_incomplete_fetch(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    calls = {}

    def partial_books(_toks, **kwargs):
        calls.update(kwargs)
        return {
            'Y': {'bids': [dict(price='0.10', size='10')],
                  'asks': [dict(price='0.20', size='10')]},
        }

    monkeypatch.setattr(recorder, 'books', partial_books)
    fh = io.StringIO()
    with pytest.raises(RuntimeError, match='incomplete'):
        recorder.snap_books(uni, fh)
    assert calls.get('strict') is True
    assert fh.getvalue() == ''


def test_snap_books_retries_missing_tokens_before_failing(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    responses = [
        {'Y': {'bids': [dict(price='0.10', size='10')],
               'asks': [dict(price='0.20', size='10')]}},
        {'N': {'bids': [dict(price='0.80', size='10')],
               'asks': [dict(price='0.90', size='10')]}},
    ]
    calls = []

    def flaky_books(toks, **kwargs):
        calls.append((list(toks), kwargs))
        return responses.pop(0)

    monkeypatch.setattr(recorder, 'books', flaky_books)
    fh = io.StringIO()
    assert recorder.snap_books(uni, fh, budget=90, workers=8) == 1
    assert len(calls) == 2
    assert 89 < calls[0][1]['budget'] <= 90
    assert calls[0][1]['workers'] == 8
    assert calls[1][0] == ['N']
    assert calls[1][1]['strict'] is True


def test_snap_books_passes_a_reusable_executor_to_scan(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    executor = object()
    calls = []

    def fake_books(_toks, **kwargs):
        calls.append(kwargs)
        return {
            'Y': {'bids': [dict(price='0.10', size='10')],
                  'asks': [dict(price='0.20', size='10')]},
            'N': {'bids': [dict(price='0.80', size='10')],
                  'asks': [dict(price='0.90', size='10')]},
        }

    monkeypatch.setattr(recorder, 'books', fake_books)
    assert recorder.snap_books(uni, io.StringIO(), executor=executor) == 1
    assert calls[0]['executor'] is executor


def test_snap_books_reuses_executor_for_empty_retry(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    executor = object()
    calls = []

    def fake_books(toks, **kwargs):
        toks = list(toks)
        calls.append((toks, kwargs))
        if toks == ['Y', 'N']:
            return {'Y': {'bids': [dict(price='0.10', size='10')],
                          'asks': [dict(price='0.20', size='10')]}}
        if toks == ['N']:
            return {'N': {'bids': [], 'asks': [],
                          'timestamp': '1700000000000',
                          'hash': 'n' * 40}}
        raise AssertionError(f'unexpected tokens {toks}')

    monkeypatch.setattr(recorder, 'books', fake_books)
    assert recorder.snap_books(
        uni, io.StringIO(), allow_empty=True, executor=executor,
        tombstone_fh=io.StringIO()) == 0
    assert len(calls) >= 2
    assert all(call[1]['executor'] is executor for call in calls)


def test_snap_books_can_accept_confirmed_empty_extra_books(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    calls = []

    def books_with_empty_side(toks, **kwargs):
        calls.append(list(toks))
        if toks == ['Y', 'N']:
            return {'Y': {'bids': [dict(price='0.10', size='10')],
                          'asks': [dict(price='0.20', size='10')]}}
        if toks == ['N']:
            return {'N': {'bids': [], 'asks': [],
                          'timestamp': '1700000000000',
                          'hash': 'n' * 40}}
        raise AssertionError(f'unexpected tokens {toks}')

    monkeypatch.setattr(recorder, 'books', books_with_empty_side)
    fh = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_books(uni, fh, allow_empty=True,
                               tombstone_fh=side) == 0
    assert calls == [['Y', 'N'], ['N']]
    assert fh.getvalue() == ''
    tombstone = json.loads(side.getvalue())
    assert tombstone['cond'] == 'C1' and tombstone['empty'] is True
    assert tombstone['empty_tokens'] == ['N']


def test_snap_main_books_accepts_confirmed_empty_weather_tokens(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    responses = [
        {'Y': {'bids': [dict(price='0.10', size='10')],
               'asks': [dict(price='0.20', size='10')]}},
        {'N': {'bids': [], 'asks': [],
               'timestamp': '1700000000000', 'hash': 'n' * 40}},
    ]

    def books_with_empty_side(toks, **kwargs):
        return responses.pop(0)

    monkeypatch.setattr(recorder, 'books', books_with_empty_side)
    fh = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_main_books(uni, fh, tombstone_fh=side) == 0
    assert fh.getvalue() == ''
    tombstone = json.loads(side.getvalue())
    assert tombstone['cond'] == 'C1' and tombstone['empty'] is True
    assert tombstone['empty_tokens'] == ['N']


def test_snap_books_tombstones_returned_but_unquotable_side(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    books = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: books)
    fh = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_books(uni, fh, allow_empty=True,
                               tombstone_fh=side) == 0
    tombstone = json.loads(side.getvalue())
    assert tombstone['cond'] == 'C1' and tombstone['empty'] is True
    assert tombstone['empty_tokens'] == ['N']


def test_snap_books_main_feed_can_tombstone_unquotable_side(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    books = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: books)
    fh = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_books(uni, fh, write_tombstones=True,
                               tombstone_fh=side) == 0
    assert fh.getvalue() == ''
    tombstone = json.loads(side.getvalue())
    assert tombstone['cond'] == 'C1' and tombstone['empty_tokens'] == ['N']


def test_snap_books_refuses_tombstone_without_sidecar(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    books = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: books)
    with pytest.raises(recorder.BookCommitError, match='sidecar'):
        recorder.snap_books(uni, io.StringIO(), write_tombstones=True)


class _TraceHandle:
    def __init__(self, name, events, fd, fail=None):
        self.label = name
        self.name = None
        self.events = events
        self.fd = fd
        self.fail = fail

    def write(self, value):
        self.events.append(('write', self.label))

    def flush(self):
        if self.fail == 'flush':
            raise OSError('flush failed')
        self.events.append(('flush', self.label))

    def fileno(self):
        return self.fd


def test_snap_books_commits_tombstones_before_normal_rows(monkeypatch):
    uni = [
        dict(conditionId='GOOD', yes='GY', no='GN', slug='good', tick=0.001),
        dict(conditionId='EMPTY', yes='EY', no='EN', slug='empty', tick=0.001),
    ]
    payload = {
        'GY': {'bids': [dict(price='0.10', size='10')],
               'asks': [dict(price='0.20', size='10')]},
        'GN': {'bids': [dict(price='0.80', size='10')],
               'asks': [dict(price='0.90', size='10')]},
        'EY': {'bids': [], 'asks': []},
        'EN': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    events = []
    main = _TraceHandle('main', events, 22)
    side = _TraceHandle('side', events, 11)
    monkeypatch.setattr(recorder.os, 'fsync',
                        lambda fd: events.append(('fsync', fd)))
    assert recorder.snap_books(uni, main, write_tombstones=True,
                               tombstone_fh=side) == 1
    assert events == [
        ('write', 'side'), ('flush', 'side'), ('fsync', 11),
        ('write', 'main'), ('flush', 'main'), ('fsync', 22),
    ], events


def test_snap_books_sidecar_failure_does_not_publish_normal_rows(monkeypatch):
    uni = [
        dict(conditionId='GOOD', yes='GY', no='GN', slug='good', tick=0.001),
        dict(conditionId='EMPTY', yes='EY', no='EN', slug='empty', tick=0.001),
    ]
    payload = {
        'GY': {'bids': [dict(price='0.10', size='10')],
               'asks': [dict(price='0.20', size='10')]},
        'GN': {'bids': [dict(price='0.80', size='10')],
               'asks': [dict(price='0.90', size='10')]},
        'EY': {'bids': [], 'asks': []},
        'EN': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    events = []
    main = _TraceHandle('main', events, 22)
    side = _TraceHandle('side', events, 11, fail='flush')
    with pytest.raises(recorder.BookCommitError, match='tombstone sidecar'):
        recorder.snap_books(uni, main, write_tombstones=True,
                            tombstone_fh=side)
    assert not any(event == ('write', 'main') for event in events), events


def test_snap_books_touches_sidecar_without_tombstones(tmp_path, monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    payload = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [dict(price='0.80', size='10')],
              'asks': [dict(price='0.90', size='10')]},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    side_path = tmp_path / 'books_empty.jsonl'
    side_path.write_text('')
    os.utime(side_path, (1000, 1000))
    with open(side_path, 'a') as side:
        assert recorder.snap_books(
            uni, io.StringIO(), write_tombstones=True,
            tombstone_fh=side) == 1
    assert os.path.getmtime(side_path) > 1000.5


def test_snap_books_writes_atomic_commit_receipt(tmp_path, monkeypatch):
    uni = [
        dict(conditionId='GOOD', yes='GY', no='GN', slug='good', tick=0.001),
        dict(conditionId='EMPTY', yes='EY', no='EN', slug='empty', tick=0.001),
    ]
    payload = {
        'GY': {'bids': [dict(price='0.10', size='10')],
               'asks': [dict(price='0.20', size='10')]},
        'GN': {'bids': [dict(price='0.80', size='10')],
               'asks': [dict(price='0.90', size='10')]},
        'EY': {'bids': [], 'asks': []},
        'EN': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    main_path = tmp_path / 'books.jsonl'
    side_path = tmp_path / 'books_empty.jsonl'
    commit_path = tmp_path / 'books_commit.json'
    main_path.write_text('')
    side_path.write_text('')
    with open(main_path, 'a') as main, open(side_path, 'a') as side:
        assert recorder.snap_books(
            uni, main, write_tombstones=True, tombstone_fh=side,
            commit_path=str(commit_path)) == 1
    receipt = json.loads(commit_path.read_text())
    assert receipt['normal_rows'] == 1
    assert receipt['tombstone_rows'] == 1
    assert receipt['expected_conditions'] == 2
    assert receipt['main_after'] > receipt['main_before']
    assert receipt['sidecar_after'] > receipt['sidecar_before']
    assert receipt['committed_at'] > 0


def test_snap_books_receipt_failure_is_fatal(tmp_path, monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    payload = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [dict(price='0.80', size='10')],
              'asks': [dict(price='0.90', size='10')]},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    monkeypatch.setattr(recorder, 'atomic_write_json',
                        lambda *a, **k: (_ for _ in ()).throw(OSError('disk')))
    with pytest.raises(recorder.BookCommitError, match='commit receipt'):
        recorder.snap_books(
            uni, io.StringIO(), write_tombstones=True,
            tombstone_fh=io.StringIO(),
            commit_path=str(tmp_path / 'books_commit.json'))


def test_snap_books_can_write_tombstones_to_sidecar(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    books = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [], 'asks': []},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: books)
    main = io.StringIO()
    sidecar = io.StringIO()
    assert recorder.snap_books(uni, main, write_tombstones=True,
                               tombstone_fh=sidecar) == 0
    assert main.getvalue() == ''
    tombstone = json.loads(sidecar.getvalue())
    assert tombstone['cond'] == 'C1' and tombstone['empty_tokens'] == ['N']


def test_snap_books_rejects_foreign_probe_for_empty_side(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]

    def books_with_foreign_probe(toks, **kwargs):
        if list(toks) == ['Y', 'N']:
            return {'Y': {'bids': [dict(price='0.10', size='10')],
                          'asks': [dict(price='0.20', size='10')]}}
        if list(toks) == ['N']:
            # The second call is the batch retry; the third is the probe.
            return {} if kwargs.get('workers') != 1 else {
                'UNEXPECTED': {'bids': [], 'asks': []}}
        return {}

    monkeypatch.setattr(recorder, 'books', books_with_foreign_probe)
    with pytest.raises(RuntimeError, match='foreign'):
        recorder.snap_books(uni, io.StringIO(), allow_empty=True)


def test_snap_books_enforces_one_snapshot_deadline(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    calls = []
    clock = {'now': 1000.0}

    def slow_partial(toks, **kwargs):
        calls.append((list(toks), kwargs))
        clock['now'] += 0.03
        if list(toks) == ['Y', 'N']:
            return {'Y': {'bids': [dict(price='0.10', size='10')],
                          'asks': [dict(price='0.20', size='10')]}}
        return {}

    monkeypatch.setattr(recorder, 'books', slow_partial)
    monkeypatch.setattr(recorder.time, 'monotonic', lambda: clock['now'])
    fh = io.StringIO()
    with pytest.raises(RuntimeError, match='budget exhausted'):
        recorder.snap_books(uni, fh, budget=0.05, workers=1,
                            allow_empty=True)
    # Initial fetch plus one missing-token retry; the shared deadline must stop
    # the per-token probe and prevent any tape write.
    assert len(calls) == 2
    assert calls[1][1]['budget'] < calls[0][1]['budget']
    assert fh.getvalue() == ''


def test_snap_books_rejects_late_complete_response(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    full = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [dict(price='0.80', size='10')],
              'asks': [dict(price='0.90', size='10')]},
    }

    def late_books(toks, **kwargs):
        time.sleep(0.04)
        return full

    monkeypatch.setattr(recorder, 'books', late_books)
    fh = io.StringIO()
    with pytest.raises(RuntimeError, match='budget exhausted'):
        recorder.snap_books(uni, fh, budget=0.03)
    assert fh.getvalue() == ''


def test_snap_books_uses_conservative_completion_timestamp(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    full = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [dict(price='0.80', size='10')],
              'asks': [dict(price='0.90', size='10')]},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: dict(full))
    clock = iter([1000.0, 1005.0])
    monkeypatch.setattr(recorder.time, 'time', lambda: next(clock))
    fh = io.StringIO()
    assert recorder.snap_books(uni, fh) == 1
    row = json.loads(fh.getvalue())
    assert row['ts'] == 1005
    assert row['request_ts'] == 1000


def test_snap_books_keeps_expired_rows_still_accepting_orders(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001,
                end='2020-01-01T00:00:00Z', accepting=True)]
    full = {
        'Y': {'bids': [dict(price='0.10', size='10')],
              'asks': [dict(price='0.20', size='10')]},
        'N': {'bids': [dict(price='0.80', size='10')],
              'asks': [dict(price='0.90', size='10')]},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: dict(full))
    monkeypatch.setattr(recorder.time, 'time', lambda: 2_000_000_000.0)
    fh = io.StringIO()
    assert recorder.snap_books(uni, fh) == 1


if __name__ == '__main__':
    raise SystemExit('run with pytest')


def test_snap_books_labels_returned_unquotable_book_as_rest_evidence(monkeypatch):
    uni = [{
        'conditionId': 'C1', 'yes': 'Y', 'no': 'N', 'slug': 's', 'tick': 0.001,
    }]
    payload = {
        'Y': {'bids': [{'price': '0.10', 'size': '10'}],
              'asks': [{'price': '0.20', 'size': '10'}],
              'timestamp': '1700000000000', 'hash': 'y' * 40},
        'N': {'bids': [], 'asks': [],
              'timestamp': '1700000000001', 'hash': 'n' * 40},
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    side = io.StringIO()
    assert recorder.snap_books(
        uni, io.StringIO(), allow_empty=True, tombstone_fh=side) == 0
    row = json.loads(side.getvalue())
    assert row['empty_evidence'] == 'rest_returned_book_without_touch'


def test_snap_books_requires_explicit_rest_empty_book(monkeypatch):
    """Omitted tokens are retried, but only a returned empty object is proof."""
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    calls = []

    def responses(toks, **_kwargs):
        toks = list(toks)
        calls.append(toks)
        if toks == ['Y', 'N']:
            return {'Y': {
                'bids': [dict(price='0.10', size='10')],
                'asks': [dict(price='0.20', size='10')],
            }}
        if toks == ['N']:
            return {'N': {
                'bids': [], 'asks': [],
                'timestamp': '1700000000000', 'hash': 'n' * 40,
            }}
        raise AssertionError(f'unexpected probe: {toks}')

    monkeypatch.setattr(recorder, 'books', responses)
    main = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_books(
        uni, main, allow_empty=True, workers=4, budget=120,
        tombstone_fh=side) == 0
    assert calls == [['Y', 'N'], ['N']]
    tombstone = json.loads(side.getvalue())
    assert tombstone['empty_tokens'] == ['N']
    assert tombstone['empty_evidence'] == 'rest_returned_book_without_touch'
    assert main.getvalue() == ''


def test_snap_books_accepts_repeated_omission_as_explicit_empty(monkeypatch):
    """A repeated empty-array probe is explicit empty evidence, not a quote."""
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    calls = []

    def responses(toks, **_kwargs):
        toks = list(toks)
        calls.append(toks)
        if toks == ['Y', 'N']:
            return {'Y': {
                'bids': [dict(price='0.10', size='10')],
                'asks': [dict(price='0.20', size='10')],
            }}
        if toks == ['N']:
            return {}
        raise AssertionError(f'unexpected probe: {toks}')

    monkeypatch.setattr(recorder, 'books', responses)
    main = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_books(
        uni, main, allow_empty=True, workers=4, budget=120,
        tombstone_fh=side) == 0
    assert calls == [['Y', 'N'], ['N'], ['N']]
    row = json.loads(side.getvalue())
    assert row['empty_tokens'] == ['N']
    assert row['empty_evidence'] == 'rest_omitted_empty_confirmation'
    assert main.getvalue() == ''


def test_universe_uses_strict_pagination_and_preserves_fee_metadata(monkeypatch):
    seen = {}
    future = '2099-01-01T00:00:00Z'
    event = {
        'slug': 'weather',
        'markets': [{
            'active': True, 'closed': False, 'conditionId': 'C1',
            'clobTokenIds': json.dumps(['Y1', 'N1']),
            'groupItemTitle': 'Moscow 1C',
                'slug': 'highest-temperature-in-moscow-on-november-23-2026-1c',
            'volume24hr': 600, 'orderPriceMinTickSize': 0.01,
            'endDate': future, 'acceptingOrders': True,
            'feesEnabled': True, 'makerBaseFee': 0,
            'takerBaseFee': 500,
            'feeSchedule': {'rate': 0.05, 'takerOnly': True,
                            'exponent': 1, 'rebateRate': 0.1},
            'orderMinSize': 5,
        }],
    }

    def fake_get_events(**kwargs):
        seen.update(kwargs)
        return [event]

    monkeypatch.setattr(recorder, 'get_events', fake_get_events)
    rows = recorder.universe(min_vol=0, force=True)

    assert seen['strict'] is True
    assert len(rows) == 1
    row = rows[0]
    assert row['feesEnabled'] is True
    assert row['makerBaseFee'] == 0
    assert row['takerBaseFee'] == 500
    assert row['feeSchedule']['rate'] == 0.05
    assert row['orderMinSize'] == 5


def test_refresh_missing_fee_schedules_uses_authoritative_market_payload(monkeypatch):
    rows = [{
        'conditionId': 'C1', 'slug': 'weather-market', 'yes': 'Y1', 'no': 'N1',
        'accepting': True,
    }]
    calls = []

    def fake_fetch(url, *args, **kwargs):
        calls.append(url)
        return [{
            'conditionId': 'C1',
            'feesEnabled': True,
            'makerBaseFee': 0,
            'takerBaseFee': 500,
            'feeSchedule': {
                'rate': 0.05, 'takerOnly': True,
                'exponent': 1, 'rebateRate': 0.1,
            },
            'orderMinSize': 5,
        }]

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    result = recorder.refresh_missing_fee_schedules(rows)
    assert result['complete'] is True
    assert result['updated_conditions'] == ['C1']
    assert rows[0]['feesEnabled'] is True
    assert rows[0]['feeSchedule']['rate'] == 0.05
    assert rows[0]['orderMinSize'] == 5
    assert len(calls) == 1


def test_refresh_missing_fee_schedules_never_infers_zero(monkeypatch):
    rows = [{'conditionId': 'C1', 'slug': 'weather-market',
             'yes': 'Y1', 'no': 'N1', 'accepting': True}]

    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: [{
        'conditionId': 'C1', 'feesEnabled': None, 'feeSchedule': None,
    }])
    result = recorder.refresh_missing_fee_schedules(rows)
    assert result['complete'] is False
    assert result['updated_conditions'] == []
    assert result['unknown_conditions'] == ['C1']
    assert 'feeSchedule' not in rows[0]


def test_poll_extra_trades_follows_cursor_until_terminal(monkeypatch):
    now = int(time.time())
    pages = [
        _v2_page([_v2_row(now, '0xW1')], next_cursor='cursor-2'),
        _v2_page([_v2_row(now, '0xW2')]),
    ]
    calls = []

    def fake_fetch(url, *args, **kwargs):
        calls.append(url)
        return pages.pop(0)

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    fh = io.StringIO()
    extra = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_extra_trades(extra, fh, {}) == 2
    assert len(calls) == 2
    assert 'cursor=cursor-2' in calls[1]


def test_poll_extra_trades_fails_closed_at_page_cap(monkeypatch):
    now = int(time.time())

    def fake_fetch(url, *args, **kwargs):
        return _v2_page([_v2_row(now, '0xW1')], next_cursor='more')

    monkeypatch.setattr(recorder, 'fetch', fake_fetch)
    extra = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    with pytest.raises(RuntimeError, match='non-weather trade pagination'):
        recorder.poll_extra_trades(extra, io.StringIO(), {}, max_pages=1)


def test_trade_tape_preserves_transaction_and_outcome_provenance(monkeypatch):
    now = int(time.time())
    raw = _v2_row(now, '0xW1')
    raw.update({
        'transactionHash': '0xabc',
        'outcome': 'No',
        'outcomeIndex': 1,
        'makerAddress': '0xmaker',
        'takerAddress': '0xtaker',
    })
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: _v2_page([raw]))
    fh = io.StringIO()
    outer = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(outer, fh, {}, max_pages=1) == 1
    row = json.loads(fh.getvalue())
    assert row['transactionHash'] == '0xabc'
    assert row['outcome'] == 'No'
    assert row['outcomeIndex'] == 1
    assert row['makerAddress'] == '0xmaker'
    assert row['takerAddress'] == '0xtaker'


def test_recorder_installs_both_stop_signals(monkeypatch):
    calls = []
    monkeypatch.setattr(
        recorder.signal, 'signal',
        lambda signum, handler: calls.append((signum, handler)))

    recorder._install_stop_handlers()

    assert calls == [
        (signal.SIGINT, recorder._handle_stop),
        (signal.SIGTERM, recorder._handle_stop),
    ]


def test_recorder_stop_handler_handles_sigterm(monkeypatch):
    monkeypatch.setattr(recorder, 'STOP', False)

    recorder._handle_stop(signal.SIGTERM, None)

    assert recorder.STOP is True


def test_universe_refresh_schedule_backs_off_after_failure():
    last_success, next_attempt = recorder._schedule_universe_refresh(
        1_000.0, last_success=900.0, interval=1_800.0, succeeded=False)

    assert last_success == 900.0
    assert next_attempt == 1_060.0
    assert next_attempt > 1_000.0

    last_success, next_attempt = recorder._schedule_universe_refresh(
        1_001.0, last_success=900.0, interval=1_800.0, succeeded=True)

    assert last_success == 1_001.0
    assert next_attempt == 2_801.0

def test_collection_universe_replaces_legacy_rows_with_backtest_filter(monkeypatch):
    now = int(time.time())
    old = [
        {'conditionId': 'legacy-lowvol',
         'slug': 'highest-temperature-in-city-on-november-23-2026-19c',
         'yes': 'Y0', 'no': 'N0', 'accepting': True, 'end': '2999-01-01T00:00:00Z',
         'vol24': 50, 'seen': now, 'tick': 0.01},
        {'conditionId': 'legacy-lowest',
         'slug': 'lowest-temperature-in-city-on-november-23-2026-19c',
         'yes': 'Y1', 'no': 'N1', 'accepting': True, 'end': '2999-01-01T00:00:00Z',
         'vol24': 5000, 'seen': now, 'tick': 0.01},
    ]
    monkeypatch.setattr(recorder, 'get_events', lambda force=False, **kwargs: [{
        'slug': 'highest-temperature-in-city-on-november-23-2026',
        'markets': [{
            'active': True, 'closed': False, 'acceptingOrders': True,
            'conditionId': 'keep', 'slug': 'highest-temperature-in-city-on-november-23-2026-20c',
            'volume24hr': 500, 'endDate': '2999-01-01T00:00:00Z',
            'clobTokenIds': json.dumps(['Y2', 'N2']),
            'orderPriceMinTickSize': 0.01, 'groupItemTitle': '20C',
        }],
    }])
    rows = recorder.collection_universe(old)
    assert [r['conditionId'] for r in rows] == ['keep']
    assert rows[0]['policy'] == 'highest-temperature>=500'


def test_collection_universe_retains_admitted_market_after_volume_dip(monkeypatch):
    now = int(time.time())
    admitted = {
        'conditionId': 'admitted',
        'slug': 'highest-temperature-in-city-on-november-23-2026-20c',
        'yes': 'Y', 'no': 'N', 'accepting': True,
        'end': '2999-01-01T00:00:00Z', 'vol24': 100,
        'seen': now, 'tick': 0.01, 'policy': 'highest-temperature>=500',
    }
    legacy = {
        'conditionId': 'legacy',
        'slug': 'highest-temperature-in-city-on-november-23-2026-21c',
        'yes': 'Y2', 'no': 'N2', 'accepting': True,
        'end': '2999-01-01T00:00:00Z', 'vol24': 100,
        'seen': now, 'tick': 0.01,
    }
    monkeypatch.setattr(recorder, 'get_events', lambda force=False, **kwargs: [])
    rows = recorder.collection_universe([admitted, legacy])
    assert [row['conditionId'] for row in rows] == ['admitted']


def _full_book(token, *, timestamp, digest, bids, asks):
    return {
        'asset_id': token, 'timestamp': str(timestamp), 'hash': digest,
        'bids': [dict(price=str(price), size=str(size))
                 for price, size in bids],
        'asks': [dict(price=str(price), size=str(size))
                 for price, size in asks],
    }


def test_snap_books_persists_complete_yes_no_rest_depth(monkeypatch):
    """A REST response is already a full snapshot; do not discard its levels."""
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.01)]
    payload = {
        'Y': _full_book(
            'Y', timestamp=1_700_000_000_123, digest='a' * 40,
            bids=[('0.40', '10'), ('0.39', '20')],
            asks=[('0.45', '7'), ('0.50', '30')]),
        'N': _full_book(
            'N', timestamp=1_700_000_000_456, digest='b' * 40,
            bids=[('0.55', '11'), ('0.50', '21')],
            asks=[('0.60', '8'), ('0.65', '31')]),
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    fh = io.StringIO()
    assert recorder.snap_books(
        uni, fh, require_book_provenance=True) == 1
    row = json.loads(fh.getvalue())
    assert row['yes_bid_levels'] == [
        {'price': '0.40', 'size': '10'},
        {'price': '0.39', 'size': '20'},
    ]
    assert row['yes_ask_levels'] == [
        {'price': '0.45', 'size': '7'},
        {'price': '0.50', 'size': '30'},
    ]
    assert row['no_bid_levels'] == [
        {'price': '0.55', 'size': '11'},
        {'price': '0.50', 'size': '21'},
    ]
    assert row['no_ask_levels'] == [
        {'price': '0.60', 'size': '8'},
        {'price': '0.65', 'size': '31'},
    ]
    assert row['book_depth_source'] == 'rest_same_response'
    assert row['yes_book_ts_ms'] == 1_700_000_000_123
    assert row['no_book_hash'] == 'b' * 40


def test_snap_books_fails_closed_on_invalid_deep_rest_level(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.01)]
    payload = {
        'Y': _full_book(
            'Y', timestamp=1_700_000_000_123, digest='a' * 40,
            bids=[('0.40', '10')],
            asks=[('0.45', '7'), ('nan', '30')]),
        'N': _full_book(
            'N', timestamp=1_700_000_000_456, digest='b' * 40,
            bids=[('0.55', '11')],
            asks=[('0.60', '8')]),
    }
    monkeypatch.setattr(recorder, 'books', lambda *a, **k: payload)
    fh = io.StringIO()
    with pytest.raises(RuntimeError, match='invalid depth level'):
        recorder.snap_books(uni, fh, require_book_provenance=True)
    assert fh.getvalue() == ''


def test_closure_audit_prunes_rows_after_accepting_end_grace():
    now = 2_000_000_000
    stale = {
        'conditionId': 'STALE', 'slug': 'highest-temperature-x',
        'policy': 'highest-temperature>=500', 'accepting': True,
        'seen': now - 60,
        'end': '2000-01-01T00:00:00Z',
    }
    recent = dict(
        stale,
        conditionId='RECENT',
        end=__import__('datetime').datetime.fromtimestamp(
            now - 11 * 3600, __import__('datetime').timezone.utc).strftime(
                '%Y-%m-%dT%H:%M:%SZ'),
    )
    rows = recorder.apply_closure_audit(
        [stale, recent], closed=set(), now=now)
    assert [row['conditionId'] for row in rows] == ['RECENT']


def test_target_active_supplement_keeps_low_volume_temperature_rows(tmp_path):
    path = tmp_path / 'target_active.json'
    now = int(time.time())
    path.write_text(json.dumps([
        {'conditionId': 'keep-high', 'slug': 'highest-temperature-in-x-20c',
         'yes': 'y1', 'no': 'n1', 'accepting': True, 'vol24': 0,
         'seen': now, 'end': '2999-01-01T00:00:00Z',
         'policy': 'target-active-temperature-v1'},
        {'conditionId': 'keep-low', 'slug': 'lowest-temperature-in-x-5c',
         'yes': 'y2', 'no': 'n2', 'accepting': True, 'vol24': 0,
         'seen': now, 'end': '2999-01-01T00:00:00Z',
         'policy': 'target-active-temperature-v1'},
        {'conditionId': 'drop', 'slug': 'highest-temperature-in-x-21c',
         'yes': 'y3', 'no': 'n3', 'accepting': True, 'vol24': 0,
         'seen': now, 'end': '2999-01-01T00:00:00Z'},
        {'conditionId': 'closed', 'slug': 'lowest-temperature-in-x-6c',
         'yes': 'y4', 'no': 'n4', 'accepting': False, 'vol24': 0,
         'seen': now, 'end': '2999-01-01T00:00:00Z',
         'policy': 'target-active-temperature-v1'},
    ]))
    rows = recorder.load_target_active_supplement(str(path), now=now)
    assert [row['conditionId'] for row in rows] == ['keep-high', 'keep-low']


def test_effective_trade_universe_unions_supplement_without_mutating_base():
    now = int(time.time())
    base = [{'conditionId': 'base', 'slug': 'highest-temperature-in-base',
             'yes': 'by', 'no': 'bn', 'accepting': True,
             'policy': 'highest-temperature>=500', 'seen': now,
             'end': '2999-01-01T00:00:00Z'}]
    supplement = [{'conditionId': 'low', 'slug': 'lowest-temperature-in-x',
                   'yes': 'ly', 'no': 'ln', 'accepting': True,
                   'policy': 'target-active-temperature-v1', 'seen': now,
                   'vol24': 0, 'end': '2999-01-01T00:00:00Z'}]
    merged = recorder.effective_trade_universe(
        base, supplement, now=now)
    assert [row['conditionId'] for row in merged] == ['base', 'low']
    assert [row['conditionId'] for row in base] == ['base']
