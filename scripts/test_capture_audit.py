"""Regression tests for capture_audit dedup and ground-truth pagination."""
import json

import pytest

import capture_audit as ca


def test_dedup_key_includes_wallet():
    a = dict(timestamp=100, asset='a1', price=0.5, size=10, side='BUY',
             wallet='0xA')
    b = dict(timestamp=100, asset='a1', price=0.5, size=10, side='BUY',
             wallet='0xB')
    assert ca.dedup_key(a) != ca.dedup_key(b)
    assert ca.dedup_key(a)[-1] == '0xa'


def test_captured_keys_keep_distinct_wallets(tmp_path):
    path = tmp_path / 'x.jsonl'
    path.write_text(
        json.dumps(dict(ts=100, asset='a1', price=0.5, size=10, side='BUY',
                        wallet='0xA')) + '\n' +
        json.dumps(dict(ts=100, asset='a1', price=0.5, size=10, side='BUY',
                        wallet='0xB')) + '\n' +
        '{bad\n')
    keys = ca.captured_keys(str(path))
    assert len(keys) == 2
    assert {key[-1] for key in keys} == {'0xa', '0xb'}


def test_ground_truth_pages_until_short_page(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return [dict(timestamp=100 + i, asset='a', price=0.5, size=1,
                         side='BUY', wallet=f'w{i}') for i in range(500)]
        return [dict(timestamp=700, asset='a', price=0.5, size=1,
                     side='BUY', wallet='last')]

    monkeypatch.setattr(ca, 'fetch', fake_fetch)
    rows = ca.ground_truth('cond', since=0, limit=500)
    assert len(rows) == 501
    assert len(calls) == 2
    assert 'offset=500' in calls[1]


def test_ground_truth_fails_closed_on_fetch_failure(monkeypatch):
    monkeypatch.setattr(ca, 'fetch', lambda *a, **k: None)
    with pytest.raises(RuntimeError, match='ground truth'):
        ca.ground_truth('cond', since=0, limit=500)
