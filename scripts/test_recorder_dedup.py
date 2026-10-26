#!/usr/bin/env python3
"""Regression tests for recorder print de-duplication."""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recorder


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
        'not-a-row',
    ]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
    fh = io.StringIO()
    uni = [dict(conditionId='C1', bucket='b', yes='A1', no='A2')]
    assert recorder.poll_trades(uni, fh, {}, max_pages=1) == 1
    assert len(fh.getvalue().splitlines()) == 1


if __name__ == '__main__':
    raise SystemExit('run with pytest')
