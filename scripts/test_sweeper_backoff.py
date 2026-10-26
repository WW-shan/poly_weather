#!/usr/bin/env python3
"""Regression: the sweeper must not spin while pmlib's breaker is open."""
import os
import sys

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


if __name__ == '__main__':
    test_cycle_delay_has_minimum()
    test_cycle_delay_waits_for_breaker()
