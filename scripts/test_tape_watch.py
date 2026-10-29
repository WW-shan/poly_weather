#!/usr/bin/env python3
"""Offline regression for the watchdog tape-freshness watch (§95 self-heal).

Run: python3 scripts/test_tape_watch.py
"""
import json, os, sys, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import watchdog as wd


def main():
    assert wd.BOOK_COMMIT_WATCH['data/tape/books_commit.json'] == (
        'recorder', 1200)
    p = tempfile.NamedTemporaryFile(suffix='.jsonl', delete=False).name
    assert not wd.stale_tape(p, 60)
    os.utime(p, (time.time() - 120, time.time() - 120))
    assert wd.stale_tape(p, 60)
    assert not wd.stale_tape('/nonexistent/tape.jsonl', 60)   # missing -> False
    print("stale_tape: mtime math, missing file      : OK")

    calls = []
    saved = (dict(wd.TAPE_WATCH), dict(wd.PROCS),
             dict(wd.BOOK_COMMIT_WATCH), wd.BOOK_MAIN_TAPE,
             wd.BOOK_EMPTY_TAPE)
    wd.TAPE_WATCH = {p: ('fake', 60)}
    wd.BOOK_COMMIT_WATCH = {}
    wd.PROCS = dict(wd.PROCS)
    wd.PROCS['fake'] = ('/dev/null', ['python3', 'x.py'], 'x.py')
    wd.pgrep_pids = lambda pat: [12345]
    wd.is_daemon = lambda pid, argv: True
    wd.terminate = lambda pid, grace=8.0: calls.append(pid)
    cd = {}
    try:
        assert wd.check_tape_freshness({}, 't', cd) is True
        assert calls == [12345], calls
        calls.clear()
        assert wd.check_tape_freshness({}, 't', cd) is False   # cooldown holds
        assert calls == [], calls
        os.utime(p, (time.time(), time.time()))                # fresh again
        cd.clear()
        assert wd.check_tape_freshness({}, 't', cd) is False
        assert calls == []
        # daemon NOT alive -> not this path's job
        os.utime(p, (time.time() - 120, time.time() - 120))
        wd.pgrep_pids = lambda pat: []
        cd.clear()
        assert wd.check_tape_freshness({}, 't', cd) is False
    finally:
        (wd.TAPE_WATCH, wd.PROCS, wd.BOOK_COMMIT_WATCH,
         wd.BOOK_MAIN_TAPE, wd.BOOK_EMPTY_TAPE) = saved
    print("check_tape_freshness: action + cooldown  : OK")

    td = tempfile.mkdtemp(prefix='book_receipt_')
    main = os.path.join(td, 'books.jsonl')
    side = os.path.join(td, 'books_empty.jsonl')
    commit = os.path.join(td, 'books_commit.json')
    with open(main, 'wb') as fh:
        fh.write(b'x' * 200)
    with open(side, 'wb') as fh:
        fh.write(b'y' * 100)
    receipt = dict(
        version=1, snapshot_ts=1000, committed_at=1000,
        expected_conditions=2, normal_rows=1, tombstone_rows=1,
        main_before=100, main_after=200,
        sidecar_before=50, sidecar_after=100)
    with open(commit, 'w') as fh:
        json.dump(receipt, fh)
    saved_receipt = (dict(wd.BOOK_COMMIT_WATCH), wd.BOOK_MAIN_TAPE,
                     wd.BOOK_EMPTY_TAPE, dict(wd.PROCS))
    try:
        wd.BOOK_MAIN_TAPE = main
        wd.BOOK_EMPTY_TAPE = side
        assert wd.book_receipt_problem(commit, now=1010, max_age=60) is None
        receipt['expected_conditions'] = 3
        with open(commit, 'w') as fh:
            json.dump(receipt, fh)
        assert 'row count' in wd.book_receipt_problem(
            commit, now=1010, max_age=60)
        receipt['expected_conditions'] = 2
        os.rename(side, side + '.gone')
        with open(commit, 'w') as fh:
            json.dump(receipt, fh)
        assert 'sidecar' in wd.book_receipt_problem(
            commit, now=1010, max_age=60)
        os.rename(side + '.gone', side)
        assert 'stale' in wd.book_receipt_problem(
            commit, now=1200, max_age=60)

        calls = []
        wd.BOOK_COMMIT_WATCH = {commit: ('fake', 60)}
        wd.TAPE_WATCH = {}
        wd.PROCS = dict(wd.PROCS)
        wd.PROCS['fake'] = ('/dev/null', ['python3', 'x.py'], 'x.py')
        wd.PGREP = [12345]
        wd.pgrep_pids = lambda pat: [12345]
        wd.is_daemon = lambda pid, argv: True
        wd.terminate = lambda pid, grace=8.0: calls.append(pid)
        wd.STARTED_AT = {}
        assert wd.check_tape_freshness({}, 't', {}, now=1200) is True
        assert calls == [12345], calls
    finally:
        (wd.BOOK_COMMIT_WATCH, wd.BOOK_MAIN_TAPE,
         wd.BOOK_EMPTY_TAPE, wd.PROCS) = saved_receipt
    print("book commit receipt: strict + restart   : OK")
    print("ALL TAPE_WATCH TESTS PASSED")


if __name__ == '__main__':
    main()
