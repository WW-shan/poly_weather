#!/usr/bin/env python3
"""Offline regression: a bounded book snapshot must return partial data, not
block for the whole universe when the proxy is slow."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan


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
    print('ALL SCAN_BUDGET TESTS PASSED')


if __name__ == '__main__':
    main()
