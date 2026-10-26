#!/usr/bin/env python3
"""Offline regression for the daily pre-registration watcher (FINDINGS §78).

The watcher must (a) not freeze before the trigger hour, (b) freeze exactly
once when the day's files are missing, (c) never refreeze a present file
(pre-registrations are immutable), and (d) use the same arm labels the writer
puts in the filename.

Run: python3 scripts/test_prereg_watch.py
"""
import os, sys, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import prereg_watch as pw


def main():
    d = tempfile.mkdtemp(prefix='prereg_watch_test_')
    try:
        arms = ['data/shadow/state.json', 'data/shadow_vg/state.json']
        day = '2026-10-16'
        calls = []

        class R:
            returncode = 0
            stdout = 'wrote prereg\n'
            stderr = ''

        def fake_run(cmd, **kw):
            calls.append(cmd)
            for s in arms:      # emulate the writer: files now exist
                open(os.path.join(d, f'prereg_{day}_{pw.arm_name(s)}.json'),
                     'w').write('{}')
            return R()

        st = pw.tick(arms, prereg_dir=d, at_hour=21, hour=9, day=day, run=fake_run)
        assert st == 'waiting' and not calls, (st, calls)
        print("before trigger hour -> waiting    : OK")

        st = pw.tick(arms, prereg_dir=d, at_hour=21, hour=22, day=day, run=fake_run)
        assert st == 'frozen' and len(calls) == 1, (st, calls)
        assert calls[0][1] == 'scripts/preregister_settle.py' and '--clob' in calls[0], calls
        print("missing files -> freeze once      : OK")

        st = pw.tick(arms, prereg_dir=d, at_hour=21, hour=23, day=day, run=fake_run)
        assert st == 'present' and len(calls) == 1, (st, calls)
        print("present file -> never refreeze    : OK")

        # the freeze is fingerprinted into an APPEND-ONLY manifest (the tamper
        # check for the verdict); re-running must not duplicate or rewrite it
        man = os.path.join(d, 'SHA256SUMS.txt')
        lines = open(man).read().splitlines()
        assert len(lines) == 2, lines
        for s_ in arms:
            name = f'prereg_{day}_{pw.arm_name(s_)}.json'
            path = os.path.join(d, name)
            assert any(l.endswith(name) and l.startswith(pw.sha256(path))
                       for l in lines), (name, lines)
        blob = open(man).read()
        st = pw.tick(arms, prereg_dir=d, at_hour=21, hour=23, day=day, run=fake_run)
        assert open(man).read() == blob, "manifest must be append-only"
        # an existing entry is never re-appended even if the file reappears
        assert pw.fingerprint(os.path.join(d, 'prereg_' + day + '_' +
                                           pw.arm_name(arms[0]) + '.json'),
                              manifest=man) is None
        print("freeze fingerprinted (append-only): OK")

        assert pw.arm_name('data/shadow/state.json') == 'data_shadow'
        assert pw.arm_name('data/shadow_vg/state.json') == 'data_shadow_vg'
        assert pw.B_STATE in pw.DEFAULT_ARMS
        assert pw.arm_name(pw.B_STATE).startswith('data_shadow_combined_')
        print("arm labels match the writer       : OK")
    finally:
        shutil.rmtree(d)
    print("\nALL PREREG-WATCH TESTS PASSED")


if __name__ == '__main__':
    main()
