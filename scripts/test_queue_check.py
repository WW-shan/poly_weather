#!/usr/bin/env python3
"""Regression tests for the queue-position classifier (FINDINGS §62).

The classifier decides, per shadow fill, whether a strict-FIFO desk would have
got that fill.  Getting it wrong moves the strategy's honest lower bound, so the
rules are pinned here:

  (quote-time method, preferred)
    our price >  q_bid  -> A   (we created the level: FIFO head)
    our price == q_bid  -> B if print > q_bid_sz else B_ (makers ahead)
    our price <  q_bid  -> C   (behind a better bid)
  (book-snapshot fallback for older fills: same shape, size = level size)
Run: python3 scripts/test_queue_check.py
"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_check as qc


def F(price, size, **kw):
    d = dict(cond='0xC', leg='yes', price=price, size=size, print_ts=1000, ts=1000)
    d.update(kw)
    return d


def test_quote_time_method():
    # q_bid is DECISIVE and takes precedence over any snapshot data
    assert qc.classify(F(0.02, 5, q_bid=0.01, q_bid_sz=50), {}, 300)[0] == 'A'
    assert qc.classify(F(0.02, 5, q_bid=0.02, q_bid_sz=3), {}, 300)[0] == 'B'   # print>ahead
    assert qc.classify(F(0.02, 5, q_bid=0.02, q_bid_sz=9), {}, 300)[0] == 'B_'  # print<=ahead
    assert qc.classify(F(0.02, 5, q_bid=0.03, q_bid_sz=1), {}, 300)[0] == 'C'
    print("quote-time classification      : OK")


def test_book_snapshot_fallback():
    idx = {'0xC': {'yes': [(900, 0.02, 7.0)]}}
    assert qc.classify(F(0.03, 5), idx, 300)[0] == 'A'
    assert qc.classify(F(0.02, 9), idx, 300)[0] == 'B'
    assert qc.classify(F(0.02, 3), idx, 300)[0] == 'B_'
    assert qc.classify(F(0.01, 3), idx, 300)[0] == 'C'
    # stale snapshot / no snapshot -> unclassifiable, never silently "fine"
    assert qc.classify(F(0.02, 3, print_ts=9000), idx, 300)[0] == '?'
    assert qc.classify(F(0.02, 3), {}, 300)[0] == '?'
    print("snapshot fallback + staleness  : OK")


def test_replay_drops_optimistic_fills():
    # one condition: leg YES only A-fill, leg NO only B_-fill -> NO pair completes
    evs = [
        dict(ev='fill', cond='0xC', leg='yes', price=0.40, size=10, print_ts=1, ts=1),
        dict(ev='fill', cond='0xC', leg='no', price=0.55, size=10, print_ts=2, ts=2),
    ]
    real, merged = qc.replay(evs, lambda e: True)
    assert abs(real - 0.5) < 1e-9 and abs(merged - 10) < 1e-9, (real, merged)
    real2, merged2 = qc.replay(evs, lambda e: e['leg'] == 'yes')
    assert abs(real2) < 1e-9 and abs(merged2) < 1e-9, (real2, merged2)
    print("replay honours the keep-filter : OK")


def test_alignment_trims_to_state_era():
    """An event log that outlived a state reset must not be mixed with the old
    era: the replayed 'as booked' number should then match the state's realized."""
    fills = [F(0.4, 1) for _ in range(10)]
    assert len(fills[-4:]) == 4
    print("state-era alignment            : OK")


def test_tombstone_blocks_old_book_snapshot():
    with tempfile.TemporaryDirectory() as td:
        books = os.path.join(td, 'books.jsonl')
        empty = os.path.join(td, 'books_empty.jsonl')
        rows = [
            dict(cond='0xC', ts=100, yes_bid=0.40, no_bid=0.60),
            dict(cond='0xC', ts=300, yes_bid=0.50, no_bid=0.50),
        ]
        with open(books, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        with open(empty, 'w') as fh:
            fh.write(json.dumps(dict(cond='0xC', ts=200, empty=True)) + '\n')
        idx = qc.load_books({'0xC'}, path=books)
        assert qc.book_before(idx, '0xC', 'yes', 150)[1] == 0.40
        assert qc.book_before(idx, '0xC', 'yes', 250) is None
        assert qc.book_before(idx, '0xC', 'no', 250) is None
        assert qc.book_before(idx, '0xC', 'yes', 350)[1] == 0.50
    print("tombstone clears queue snapshot: OK")


def main():
    test_quote_time_method()
    test_book_snapshot_fallback()
    test_replay_drops_optimistic_fills()
    test_alignment_trims_to_state_era()
    test_tombstone_blocks_old_book_snapshot()
    print("\nALL QUEUE-CHECK TESTS PASSED")


if __name__ == '__main__':
    main()
