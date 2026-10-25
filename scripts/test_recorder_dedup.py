#!/usr/bin/env python3
"""Regression tests for recorder print de-duplication."""
import io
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
    uni = [dict(conditionId='C1', bucket='b')]
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 2
    assert len(fh.getvalue().splitlines()) == 2
    assert recorder.poll_trades(uni, fh, state, max_pages=1) == 0


def test_poll_extra_trades_keeps_distinct_wallets(monkeypatch):
    now = int(time.time())
    rows = [_row(now, '0xW1'), _row(now, '0xW2')]
    monkeypatch.setattr(recorder, 'fetch', lambda *a, **k: rows)
    fh = io.StringIO()
    state = {}
    extra = [dict(conditionId='C1', bucket='b')]
    assert recorder.poll_extra_trades(extra, fh, state) == 2
    assert len(fh.getvalue().splitlines()) == 2
    assert recorder.poll_extra_trades(extra, fh, state) == 0


if __name__ == '__main__':
    raise SystemExit('run with pytest')
