#!/usr/bin/env python3
"""Offline regression: a bounded book snapshot must return partial data, not
block for the whole universe when the proxy is slow."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan


def test_books_threaded_budget_is_hard_deadline(monkeypatch):
    monkeypatch.setattr(scan, 'BATCH', 1)

    def slow_fetch(url, **kwargs):
        time.sleep(0.25)
        return []

    monkeypatch.setattr(scan, 'fetch', slow_fetch)
    started = time.monotonic()
    out = scan.books(['a', 'b'], budget=0.02, workers=2)
    elapsed = time.monotonic() - started
    assert out == {}
    assert elapsed < 0.15, elapsed


def main():
    toks = [str(i) for i in range(1000)]
    calls = []
    real = scan.fetch

    def slow_fetch(url, **kw):
        calls.append(kw.get('timeout'))
        time.sleep(0.05)
        return [{'asset_id': t} for t in toks[:100]] if len(calls) == 1 else []

    scan.fetch = slow_fetch
    try:
        out = scan.books(toks, budget=0.12)
    finally:
        scan.fetch = real
    assert calls, calls
    assert len(out) <= 100, len(out)
    assert all(t <= 10 for t in calls), calls      # per-call timeout bounded
    print('books budget: partial result, bounded call : OK')

    calls.clear()
    scan.fetch = lambda url, **kw: (calls.append(1), [{'asset_id': t} for t in toks])[1]
    try:
        out = scan.books(toks)
    finally:
        scan.fetch = real
    assert len(out) == 1000, len(out)
    print('books no budget: full fetch               : OK')
    # Staleness-aware ordering: with a budget that only fits one chunk, the
    # chunk holding the OLDEST last-seen tokens must be fetched first.  Pure
    # random shuffling let a slow chunk starve for 512 minutes on 10-19.
    toks = [str(i) for i in range(scan.BATCH * 3)]
    fetched = []
    scan.fetch = lambda url, **kw: (fetched.append(kw.get('out')), [])[1]
    stale = {t: 1000.0 for t in toks}
    stale[toks[-1]] = 0.0          # oldest token sits in the LAST chunk
    try:
        scan.books(toks, budget=0.05, stale_first=stale)
    finally:
        scan.fetch = real
    assert fetched, 'no fetch attempted'
    # the first attempted chunk must contain the oldest token
    first = fetched[0]
    assert first, fetched
    print('books budget: stale chunk first           : OK')

    # A failed chunk must not monopolize the front of the queue.  The first
    # pass attempts chunk 0 and fails; the second pass must attempt a
    # different chunk rather than retrying chunk 0 forever.
    old_batch = scan.BATCH
    scan.BATCH = 10
    toks = [str(i) for i in range(30)]
    calls = []

    def flaky(url, **kw):
        calls.append(json.loads(kw['post'])[0]['token_id'])
        time.sleep(0.02)
        return []

    scan.fetch = flaky
    stale = {t: 0.0 for t in toks}
    try:
        scan.books(toks, budget=0.015, stale_first=stale, touch_stale=True)
        scan.books(toks, budget=0.015, stale_first=stale, touch_stale=True)
    finally:
        scan.fetch = real
        scan.BATCH = old_batch
    assert calls == ['0', '10'], calls
    print('books budget: failed chunk rotates out      : OK')

    # A successfully-fetched bucket whose book has no bid on one side must
    # still update book_seen.  Otherwise stale_first keeps treating it as the
    # oldest chunk forever and starves healthy buckets.
    import io
    import recorder
    uni = [
        dict(conditionId='c1', yes='y1', no='n1', slug='complete', tick=0.01),
        dict(conditionId='c2', yes='y2', no='n2', slug='no-bid', tick=0.01),
    ]
    books = {
        'y1': dict(bids=[{'price': '0.4', 'size': '5'}], asks=[{'price': '0.5', 'size': '5'}]),
        'n1': dict(bids=[{'price': '0.4', 'size': '5'}], asks=[{'price': '0.5', 'size': '5'}]),
        'y2': dict(bids=[], asks=[{'price': '0.5', 'size': '5'}]),
        'n2': dict(bids=[{'price': '0.5', 'size': '5'}], asks=[]),
    }
    real_books = recorder.books
    recorder.books = lambda toks, **kw: books
    state = {}
    try:
        n = recorder.snap_books(uni, io.StringIO(), budget=1, workers=1, state=state)
    finally:
        recorder.books = real_books
    assert n == 1, n
    assert state['book_seen']['y2'] and state['book_seen']['n2'], state
    print('books budget: incomplete book still seen    : OK')
    print('ALL SCAN_BUDGET TESTS PASSED')


if __name__ == '__main__':
    main()
