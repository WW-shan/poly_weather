"""Integrity regressions for the one-shot edge scanner."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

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


def test_books_reuses_a_supplied_executor_across_snapshots(monkeypatch):
    monkeypatch.setattr(scan, 'BATCH', 1)
    threads = []

    def fake_fetch(url, **kwargs):
        threads.append(threading.current_thread().ident)
        token = json.loads(kwargs['post'])[0]['token_id']
        return [{'asset_id': token, 'bids': [], 'asks': []}]

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        scan.books(['a'], budget=10, workers=2, strict=True, executor=executor)
        first = set(threads)
        threads.clear()
        scan.books(['b'], budget=10, workers=2, strict=True, executor=executor)
        assert threads
        assert set(threads) == first
    finally:
        executor.shutdown(wait=True)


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


def test_books_retries_a_transient_chunk_failure_within_budget(monkeypatch):
    calls = []

    def flaky_fetch(url, **kwargs):
        calls.append(dict(kwargs))
        if len(calls) == 1:
            return None
        return [{'asset_id': 'y', 'bids': [], 'asks': []}]

    monkeypatch.setattr(scan, 'fetch', flaky_fetch)
    out = scan.books(['y'], budget=10, workers=1, strict=True)
    assert set(out) == {'y'}
    assert len(calls) == 2, calls


def test_books_budget_mode_allows_twenty_second_chunk_timeout(monkeypatch):
    seen = []

    def fake_fetch(url, **kwargs):
        seen.append(kwargs.get('timeout'))
        return [{'asset_id': 'y', 'bids': [], 'asks': []}]

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    scan.books(['y'], budget=100, workers=1, strict=True)
    assert seen == [20]


def test_books_strict_splits_a_failed_chunk_after_two_retries(monkeypatch):
    import json
    monkeypatch.setattr(scan, 'BATCH', 30)
    calls = []

    def fake_fetch(url, **kwargs):
        tokens = [row['token_id'] for row in json.loads(kwargs['post'])]
        calls.append(len(tokens))
        if len(tokens) > 10:
            return None
        return [{'asset_id': token, 'bids': [], 'asks': []}
                for token in tokens]

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    out = scan.books([f't{i}' for i in range(30)], budget=10,
                     workers=1, strict=True)
    assert set(out) == {f't{i}' for i in range(30)}
    assert any(size > 10 for size in calls)
    assert any(size <= 10 for size in calls)


def test_get_events_default_pages_past_six_full_pages(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        page = len(calls)
        if page <= 7:
            return [{'slug': f'e{page}_{i}'} for i in range(100)]
        return [{'slug': 'last'}]

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    out = scan.get_events()
    assert len(out) == 701
    assert len(calls) == 8


def test_get_events_never_silently_truncates_at_cap(monkeypatch):
    def fake_fetch(url, **kwargs):
        return [{'slug': f'e{url}_{i}'} for i in range(100)]

    monkeypatch.setattr(scan, 'fetch', fake_fetch)
    with pytest.raises(RuntimeError, match='pagination'):
        scan.get_events(pages=2)
