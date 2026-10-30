#!/usr/bin/env python3
"""Regression tests for recorder print de-duplication."""
import io
import json
import os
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


def test_poll_trades_keeps_distinct_wallets(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1'), _row(now, '0xW2')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
    fh = io.StringIO()
    state = {}
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 2
    assert len(fh.getvalue().splitlines()) == 2
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 0


def test_poll_trades_stamps_ingest_ts(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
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
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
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
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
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
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 1
    assert [json.loads(x)['asset'] for x in fh.getvalue().splitlines()] == ['A1']


def test_poll_extra_trades_rejects_foreign_asset(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1', asset='A1'),
            _row(now, '0xW2', asset='FOREIGN')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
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
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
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


def test_snap_books_can_accept_confirmed_empty_extra_books(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    calls = []

    def books_with_empty_side(toks, **kwargs):
        calls.append(list(toks))
        if toks == ['Y', 'N']:
            return {'Y': {'bids': [dict(price='0.10', size='10')],
                          'asks': [dict(price='0.20', size='10')]}}
        return {}

    monkeypatch.setattr(recorder, 'books', books_with_empty_side)
    fh = io.StringIO()
    side = io.StringIO()
    assert recorder.snap_books(uni, fh, allow_empty=True,
                               tombstone_fh=side) == 0
    assert calls == [['Y', 'N'], ['N'], ['N']]
    assert fh.getvalue() == ''
    tombstone = json.loads(side.getvalue())
    assert tombstone['cond'] == 'C1' and tombstone['empty'] is True
    assert tombstone['empty_tokens'] == ['N']


def test_snap_main_books_accepts_confirmed_empty_weather_tokens(monkeypatch):
    uni = [dict(conditionId='C1', yes='Y', no='N', slug='s', tick=0.001)]
    responses = [
        {'Y': {'bids': [dict(price='0.10', size='10')],
               'asks': [dict(price='0.20', size='10')]}},
        {},
        {},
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


def test_snap_books_uses_snapshot_start_timestamp(monkeypatch):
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
    assert json.loads(fh.getvalue())['ts'] == 1000


if __name__ == '__main__':
    raise SystemExit('run with pytest')
