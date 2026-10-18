#!/usr/bin/env python3
"""Offline regression for the watchdog tape-freshness watch (§95 self-heal).

Run: python3 scripts/test_tape_watch.py
"""
import os, sys, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import watchdog as wd


def main():
    p = tempfile.NamedTemporaryFile(suffix='.jsonl', delete=False).name
    assert not wd.stale_tape(p, 60)
    os.utime(p, (time.time() - 120, time.time() - 120))
    assert wd.stale_tape(p, 60)
    assert not wd.stale_tape('/nonexistent/tape.jsonl', 60)   # missing -> False
    print("stale_tape: mtime math, missing file      : OK")

    calls = []
    saved = dict(wd.TAPE_WATCH), dict(wd.PROCS)
    wd.TAPE_WATCH = {p: ('fake', 60)}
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
        wd.TAPE_WATCH, wd.PROCS = saved
    print("check_tape_freshness: action + cooldown  : OK")
    print("ALL TAPE_WATCH TESTS PASSED")


if __name__ == '__main__':
    main()
