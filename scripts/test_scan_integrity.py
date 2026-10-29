"""Integrity regressions for the one-shot edge scanner."""
import time

import pytest

import scan


def _event(n=1):
    return {
        'slug': f'e{n}',
        'markets': [{
            'active': True, 'closed': False, 'conditionId': f'c{n}',
            'clobTokenIds': [f'y{n}', f'n{n}'], 'groupItemTitle': 'bucket',
            'slug': f'm{n}', 'liquidityNum': 100, 'volume24hr': 500,
            'orderMinSize': 5, 'orderPriceMinTickSize': 0.01,
            'rewardsMinSize': 5, 'rewardsMaxSpread': 0.02,
            'endDate': '2026-10-30T12:00:00Z',
        }],
    }


def _book(price=0.4, other=0.4):
    return {'bids': [{'price': str(price), 'size': '10'}],
            'asks': [{'price': str(price + 0.1), 'size': '10'}]}


def test_get_events_raises_when_a_page_fetch_fails(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return [{'slug': f'e{i}'} for i in range(100)]
        return None

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    with pytest.raises(RuntimeError, match='event page'):
        scan.get_events(pages=2, strict=True)


def test_books_strict_raises_when_a_chunk_fails(monkeypatch):
    monkeypatch.setattr(scan, 'fetch', lambda *a, **k: None)
    with pytest.raises(RuntimeError, match='book chunk'):
        scan.books(['y'], strict=True)


def test_books_strict_threaded_budget_timeout_fails_closed(monkeypatch):
    monkeypatch.setattr(scan, 'BATCH', 1)

    def slow_fetch(url, **kwargs):
        time.sleep(0.20)
        return []

    monkeypatch.setattr(scan, 'fetch', slow_fetch)
    with pytest.raises(RuntimeError, match='book'):
        scan.books(['y', 'n'], budget=0.02, workers=2, strict=True)


def test_get_events_strict_probes_past_full_final_page(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        if len(calls) <= 2:
            return [{'slug': f'e{len(calls)}_{i}'} for i in range(100)]
        return []

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    out = scan.get_events(pages=2, strict=True)
    assert len(out) == 200
    assert len(calls) == 3
    assert 'offset=200' in calls[-1]


def test_get_events_strict_rejects_page_cap_truncation(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        return [{'slug': f'e{len(calls)}_{i}'} for i in range(100)]

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    with pytest.raises(RuntimeError, match='pagination'):
        scan.get_events(pages=2, strict=True)


def test_scan_publishes_complete_snapshot_atomically(tmp_path, monkeypatch):
    event = _event()
    books = {'y1': _book(), 'n1': _book(0.4)}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(scan, 'get_events', lambda **kwargs: [event])
    monkeypatch.setattr(scan, 'books', lambda tokens, **kwargs: books)
    written = []
    monkeypatch.setattr(scan, 'atomic_write_json',
                        lambda path, payload: written.append((path, payload)))
    snap, path, n_ev, n_mkt, n_book = scan.scan(force=True)
    assert snap['complete'] is True
    assert len(written) == 1
    assert written[0][0] == path
    assert written[0][1]['complete'] is True
