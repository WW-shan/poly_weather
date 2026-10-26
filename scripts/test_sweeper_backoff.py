#!/usr/bin/env python3
"""Regression: the sweeper must not spin while pmlib's breaker is open."""
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sweeper


def test_cycle_delay_has_minimum():
    assert sweeper.cycle_delay(5.0, cooldown=0.0) == 5.0
    assert sweeper.cycle_delay(5.0, cooldown=-1.0) == 5.0
    print('sweeper minimum cycle delay          : OK')


def test_cycle_delay_waits_for_breaker():
    assert sweeper.cycle_delay(5.0, cooldown=120.0) == 120.0
    print('sweeper waits out fetch breaker      : OK')


def test_sweep_market_temp_paths_are_unique(monkeypatch):
    seen = []

    def fake_fetch(url, out=None, **kw):
        seen.append(out)
        with open(out, 'w') as fh:
            fh.write('[]')
        return []

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e')
    sweeper.sweep_market(row, 0, 0)
    sweeper.sweep_market(row, 0, 0)
    assert len(seen) == 2 and seen[0] != seen[1], seen
    assert all(not os.path.exists(p) for p in seen), seen
    print('sweeper temp path unique + cleaned    : OK')


def test_sweep_market_rejects_foreign_asset(monkeypatch):
    def fake_fetch(url, out=None, **kw):
        return [
            dict(timestamp=200, asset='ours', price=0.5, size=5, side='BUY',
                 proxyWallet='w1'),
            dict(timestamp=200, asset='foreign', price=0.5, size=5,
                 side='BUY', proxyWallet='w2'),
        ]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert [t['asset'] for t in trades] == ['ours'], trades
    print('sweeper rejects foreign asset         : OK')


def test_sweep_market_skips_malformed_rows(monkeypatch):
    def fake_fetch(url, out=None, **kw):
        return [
            dict(timestamp=200, asset='ours', price=0.5, size=5, side='BUY',
                 proxyWallet='w1'),
            dict(timestamp=200, asset='ours', price='bad', size=5, side='BUY',
                 proxyWallet='w2'),
            dict(timestamp=200, asset='ours', price=0.5, size=0, side='BUY',
                 proxyWallet='w3'),
            dict(timestamp=200, asset='ours', price=0.5, size=5, side='NOPE',
                 proxyWallet='w4'),
            'not-a-row',
        ]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert len(trades) == 1 and trades[0]['wallet'] == 'w1', trades
    print('sweeper skips malformed rows          : OK')


def _raw_row(ts, wallet):
    return dict(timestamp=ts, asset='ours', price=0.5, size=5, side='BUY',
                proxyWallet=wallet)


def test_sweep_market_paginates_past_500(monkeypatch):
    urls = []

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        if 'offset=0' in url:
            return [_raw_row(1000 + i, f'w{i}') for i in range(500)]
        return [_raw_row(500 + i, f'w{500 + i}') for i in range(18)]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert len(trades) == 518, len(trades)
    assert [('offset=0' in u) for u in urls] == [True, False]
    assert 'offset=500' in urls[1]
    print('sweeper paginates past 500 trades     : OK')


def test_sweep_market_stops_after_cutoff_page(monkeypatch):
    urls = []

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        # Newest-first full page.  The oldest row is below the cutoff; a
        # second request would only return even older rows.
        return [_raw_row(1499 - i, f'w{i}') for i in range(500)]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 1200)
    assert len(trades) == 300, len(trades)
    assert len(urls) == 1, urls
    print('sweeper stops after cutoff page       : OK')


def test_sweep_market_does_not_stop_on_unsorted_page(monkeypatch):
    urls = []

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        if len(urls) == 1:
            # Deliberately unsorted: the cutoff is crossed, but this order
            # cannot prove that a later page has no fresh prints.
            ts = [1499, 1000] + [1200] * 498
            return [_raw_row(t, f'w{i}') for i, t in enumerate(ts)]
        return [_raw_row(1300, 'last')]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 1200)
    assert len(urls) == 2, urls
    assert len(trades) == 500, len(trades)
    print('sweeper does not stop on unsorted page: OK')


def test_sweep_market_deduplicates_page_overlap(monkeypatch):
    shared = _raw_row(1000, 'same')

    def fake_fetch(url, out=None, **kw):
        if 'offset=0' in url:
            return [shared] * 500
        return [shared]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert len(trades) == 1, len(trades)
    print('sweeper deduplicates page overlap     : OK')


def test_sweep_market_fails_closed_on_truncation(monkeypatch):
    monkeypatch.setattr(sweeper, 'MAX_PAGES', 2)

    def fake_fetch(url, out=None, **kw):
        return [_raw_row(1000 + i, f'w{i}') for i in range(500)]

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    try:
        sweeper.sweep_market(row, 0, 0)
    except RuntimeError as exc:
        assert 'truncated sweep' in str(exc)
    else:
        raise AssertionError('truncated sweep must fail closed')
    print('sweeper fails closed at page limit    : OK')


def test_sweep_market_fails_closed_on_fetch_error(monkeypatch):
    monkeypatch.setattr(sweeper, 'fetch', lambda *a, **k: None)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    try:
        sweeper.sweep_market(row, 0, 0)
    except RuntimeError as exc:
        assert 'trade fetch failed' in str(exc)
    else:
        raise AssertionError('failed fetch must not look like zero trades')
    print('sweeper fails closed on fetch error   : OK')


def test_run_cycle_stamps_ingest_ts(monkeypatch):
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    trade = dict(ts=200, cond='0xabc', asset='ours', price=0.5, size=5,
                 side='BUY', wallet='w1', bucket='b', event='e')
    monkeypatch.setattr(sweeper, 'sweep_market',
                        lambda *args, **kwargs: (row, [dict(trade)]))
    a = type('Args', (), dict(hours=6.0, workers=1))()
    fh = io.StringIO()
    with ThreadPoolExecutor(max_workers=1) as ex:
        added, _done, errs, _dt = sweeper.run_cycle(
            ex, [row], fh, set(), a)
    assert (added, errs) == (1, 0)
    out = json.loads(fh.getvalue())
    assert out['ingest_ts'] > 0


if __name__ == '__main__':
    test_cycle_delay_has_minimum()
    test_cycle_delay_waits_for_breaker()
