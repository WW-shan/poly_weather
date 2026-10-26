#!/usr/bin/env python3
"""Regression test for the events-log write-ahead protocol in shadow.py.

The bug it prevents (2026-10-14 13:34-13:37): a crash after the cycle's events
were flushed but before state.json was saved left duplicate fill events on
disk; the watchdog restarted the desk, the same tape prints were replayed and
the duplicate was written again, while the state kept a single booking.

reconcile_events_file() must
  * adopt the current size for legacy states (no ev_size),
  * truncate an uncommitted tail (file larger than the committed size),
  * leave an exact match alone.
Run: python3 scripts/test_shadow_wal.py
"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow

def put(d, content):
    with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
        fh.write(content)

def main():
    with tempfile.TemporaryDirectory() as tmp:
        shadow.SHADOW = tmp
        p = os.path.join(tmp, 'events.jsonl')

        # 1) legacy state (no ev_size) adopts the current size
        put(tmp, '{"ev":"fill"}\n')
        st = {}
        kind, n = shadow.reconcile_events_file(st)
        assert kind == 'migrated' and st['ev_size'] == os.path.getsize(p), (kind, st)
        print("legacy -> migrated  OK")

        # 2) uncommitted tail gets truncated
        put(tmp, '{"ev":"fill"}\n{"ev":"fill","dup":1}\n{"ev":"fill","dup":2}\n')
        st = dict(ev_size=len('{"ev":"fill"}\n'))
        kind, n = shadow.reconcile_events_file(st)
        assert kind == 'truncated' and n == len('{"ev":"fill","dup":1}\n{"ev":"fill","dup":2}\n'), (kind, n)
        assert open(p).read() == '{"ev":"fill"}\n'
        print("uncommitted tail truncated  OK")

        # 3) exact match: untouched
        st = dict(ev_size=os.path.getsize(p))
        kind, n = shadow.reconcile_events_file(st)
        assert kind == 'ok' and n == 0, (kind, n)
        assert open(p).read() == '{"ev":"fill"}\n'
        print("committed match untouched  OK")

        # 4) missing committed events: refuse to start; do not silently
        #    re-anchor the state to a shorter file.
        st = dict(ev_size=os.path.getsize(p) + 100)
        old_size = st['ev_size']
        try:
            shadow.reconcile_events_file(st)
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('short events file must fail closed')
        assert st['ev_size'] == old_size, st
        print("short file refuses restart  OK")

        # 5) no events file at all -> size 0
        os.remove(p)
        st = {}
        kind, n = shadow.reconcile_events_file(st)
        assert kind == 'migrated' and st['ev_size'] == 0, (kind, st)
        print("missing file handled  OK")

        # 6) malformed ev_size must migrate instead of crashing the restart
        put(tmp, '{"ev":"fill"}\n')
        for bad in ('bad', -1, True):
            st = dict(ev_size=bad)
            kind, n = shadow.reconcile_events_file(st)
            assert kind == 'migrated' and st['ev_size'] == os.path.getsize(p), (
                bad, kind, st)
        print("malformed ev_size migrates  OK")

        # 7) a legacy torn tail is uncommitted; adopt only complete lines.
        put(tmp, '{"ev":"fill"}\n{"ev":"torn')
        st = {}
        kind, n = shadow.reconcile_events_file(st)
        assert kind == 'migrated' and st['ev_size'] == len('{"ev":"fill"}\n')
        assert open(p).read() == '{"ev":"fill"}\n'
        print("legacy torn tail dropped  OK")

        # 8) state cannot commit in the middle of an event line.
        put(tmp, '{"ev":"fill"}\n{"ev":"extra"}\n')
        st = dict(ev_size=6)
        try:
            shadow.reconcile_events_file(st)
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('mid-line ev_size must fail closed')
        assert open(p).read() == '{"ev":"fill"}\n{"ev":"extra"}\n'
        print("mid-line ev_size refused  OK")

        # 9) even an exact-size state cannot vouch for a torn final line.
        put(tmp, '{"ev":"fill"}\n{"ev":"torn')
        st = dict(ev_size=os.path.getsize(p))
        try:
            shadow.reconcile_events_file(st)
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('torn committed tail must fail closed')
        print("torn committed tail refused  OK")

        # 10) replay-guard seeding must not skip malformed events silently.
        put(tmp, '{bad}\n')
        try:
            shadow.seed_processed_prints({})
        except ValueError:
            pass
        else:
            raise AssertionError('malformed event line must fail seed')
        print("malformed event seed refused  OK")
    print("test_shadow_wal: all checks passed")

if __name__ == '__main__':
    main()
