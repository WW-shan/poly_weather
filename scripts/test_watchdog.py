#!/usr/bin/env python3
"""Regression tests for the watchdog's supervision logic (no real processes).

Covers the three failure modes that matter for an unattended desk:
  * a dead daemon must be restarted with its canonical argv, appended to the
    SAME log file;
  * `.pids` must track the REAL pid (it drifts after every restart, and a stale
    entry is how a dead supervisor stays invisible);
  * DUPLICATES must be collapsed -- two shadow desks share one state file and
    silently overwrite each other's fills/P&L.
Run: python3 scripts/test_watchdog.py
"""
import json, os, sys, tempfile
import pytest
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import watchdog
import tag_scan_daily


class FakeProc:
    _next = 9000
    def __init__(self, argv, **kw):
        self.argv = argv
        FakeProc._next += 1
        self.pid = FakeProc._next


PY_EXE = '/usr/local/bin/Python3'


def test_child_argv_uses_watchdog_interpreter():
    argv = ['python3', 'scripts/shadow.py', '--minutes', '1440']
    got = watchdog.child_argv(argv)
    assert got[0] == sys.executable, got
    assert got[1:] == argv[1:], got
    assert watchdog.child_argv(['/usr/bin/foo', 'x']) == ['/usr/bin/foo', 'x']
    print("child daemons use watchdog python : OK")


def test_identity_check():
    """A stranger whose command line merely MENTIONS the script must never be
    treated as (or killed like) a daemon."""
    argv = ['python3', 'scripts/shadow.py', '--minutes', '1440']
    cases = {
        f'{PY_EXE} scripts/shadow.py --minutes 1440': True,          # the real thing
        f'{PY_EXE} -u scripts/shadow.py --minutes 1440': True,       # unbuffered launch
        'sleep 600 scripts/shadow.py --minutes 1440': False,          # decoy
        'zsh -c grep scripts/shadow.py --minutes 1440': False,        # shell/grep
        '/usr/local/bin/python3 scripts/shadow.py --minutes 999': False,  # other flags
        '/usr/local/bin/python3 scripts/sweeper.py --minutes 1440': False,  # other script
        '': False,
    }
    orig = watchdog.cmdline
    try:
        for cl, want in cases.items():
            watchdog.cmdline = lambda pid, _cl=cl: _cl
            got = watchdog.is_daemon(1, argv)
            assert got is want, (cl, got, want)
    finally:
        watchdog.cmdline = orig
    print("strict daemon identity check    : OK")


def test_zombie_is_not_alive():
    """A defunct recorder must not block the missing-daemon restart."""
    orig = watchdog.cmdline
    try:
        watchdog.cmdline = lambda pid: '<defunct>'
        argv = ['python3', 'scripts/recorder.py', '--minutes', '1440']
        assert watchdog.is_daemon(1, argv) is False
        assert watchdog.same_script(1, argv) is False
    finally:
        watchdog.cmdline = orig
    print("zombie is not a live daemon     : OK")


def test_startup_grace():
    """A daemon restarted seconds ago must not be killed by the stale-tape
    fallback before it can write its first books snapshot."""
    old = watchdog.STARTED_AT
    try:
        watchdog.STARTED_AT = {'recorder': 1000.0}
        assert watchdog.in_startup_grace('recorder', 1100.0) is True
        assert watchdog.in_startup_grace('recorder', 1400.0) is False
        assert watchdog.in_startup_grace('sweeper', 1100.0) is False
    finally:
        watchdog.STARTED_AT = old
    print("startup grace prevents kill       : OK")


def run(procs, pids=None, table=None, only=None):
    """Run one tick with faked pgrep/terminate/Popen; return (pids, starts, kills).

    save_pids/load_pids are redirected to a throw-away directory: a test must
    NEVER touch the repository's real `.pids` (that file is the only record of
    which daemons are running).
    """
    starts, kills = [], []
    tmpdir = tempfile.mkdtemp()
    orig = (watchdog.PROCS, watchdog.pgrep_pids, watchdog.terminate,
            watchdog.subprocess.Popen, watchdog.save_pids, watchdog.is_daemon,
            watchdog.same_script)
    watchdog.save_pids = lambda d_: open(os.path.join(tmpdir, 'pids'), 'w').write(
        "\n".join(f"{k} {v}" for k, v in d_.items()) + "\n")
    watchdog.PROCS = table or {'main': ('/tmp/t.log', ['x'], 'pat-main'),
                               'vg': ('/tmp/t.log', ['y'], 'pat-vg')}
    watchdog.pgrep_pids = lambda pat: list(procs.get(pat, []))
    watchdog.is_daemon = lambda pid, argv: pid in (procs.get('__real__') or [])
    watchdog.same_script = lambda pid, argv: pid in (procs.get('__script__') or [])
    watchdog.terminate = lambda pid, grace=8.0: kills.append(pid)
    class P(FakeProc):
        def __init__(self, argv, **kw):
            super().__init__(argv, **kw)
            starts.append(self.pid)
    watchdog.subprocess.Popen = P
    try:
        watchdog.tick(pids if pids is not None else {}, only=only)
        return pids, starts, kills
    finally:
        (watchdog.PROCS, watchdog.pgrep_pids, watchdog.terminate,
         watchdog.subprocess.Popen, watchdog.save_pids, watchdog.is_daemon,
         watchdog.same_script) = orig


def test_restart_when_missing():
    pids = {}
    _, starts, kills = run({}, pids)
    assert len(starts) == 2 and not kills, (starts, kills)
    assert pids['main'] == str(starts[0]) and pids['vg'] == str(starts[1]), pids
    print("missing daemon -> restarted      : OK", pids)


def test_pids_track_reality():
    pids = {'main': '111', 'vg': '222'}          # stale after an external restart
    _, starts, kills = run({'pat-main': [555], 'pat-vg': [666],
                            '__script__': [555, 666]}, pids)
    assert not starts and not kills, (starts, kills)
    assert pids == {'main': '555', 'vg': '666'}, pids
    print(".pids follows the real pids     : OK", pids)


def test_duplicate_is_collapsed():
    # the pid we recorded is still alive -> keep it, stop the intruder
    pids = {'main': '555'}
    _, starts, kills = run({'pat-main': [555, 777], 'pat-vg': [900],
                            '__real__': [555, 777, 900],
                            '__script__': [555, 777, 900]}, pids)
    assert kills == [777], kills
    assert pids['main'] == '555' and pids['vg'] == '900', pids
    print("duplicate -> keep recorded pid   : OK", kills)
    # recorded pid is gone -> keep the oldest instance
    pids2 = {'main': 'none'}
    _, _, kills2 = run({'pat-main': [900, 700], 'pat-vg': [],
                        '__real__': [900, 700], '__script__': [900, 700]}, pids2)
    assert kills2 == [900], kills2
    assert pids2['main'] == '700', pids2
    print("duplicate -> keep oldest pid     : OK", kills2)


def test_stranger_is_left_alone():
    """A shell/grep/decoy whose command line merely MENTIONS the pattern is
    neither killed nor treated as an instance -- and, unlike a same-script
    process, it must NOT block a restart (observed live: a dead sweeper stayed
    down because the watchdog kept seeing an operator's `pgrep -f` command
    line that contained its pattern)."""
    pids = {'main': '1'}
    _, starts, kills = run({'pat-main': [4242], 'pat-vg': [],
                            '__real__': [], '__script__': []}, pids)
    assert kills == [], kills
    assert len(starts) == 2, starts          # both main and vg restarted
    assert pids['main'] == str(starts[0]), pids
    print("stranger does not block restart : OK")


def test_same_script_blocks_restart():
    """A python process running the SAME script with different flags may be a
    stateful desk (custom A/B run): never double-start it, never kill it."""
    pids = {'main': '1'}
    _, starts, kills = run({'pat-main': [4242], 'pat-vg': [],
                            '__real__': [], '__script__': [4242]}, pids)
    assert kills == [], kills
    assert len(starts) == 1, starts          # only the genuinely missing 'vg'
    assert pids['main'] == '4242', pids
    print("same-script instance blocks start: OK")


def test_main_records_own_pid():
    seen = {}
    orig_save = watchdog.save_pids
    watchdog.save_pids = lambda d_: seen.update(d_)
    try:
        pids = watchdog.load_pids()
        pids['watchdog'] = 'self'
        watchdog.save_pids(pids)
        assert seen.get('watchdog') == 'self'
        print("watchdog pid written to .pids   : OK")
    finally:
        watchdog.save_pids = orig_save


def test_tick_only_supervises_active_set():
    """Inactive historical arms must not be started by the production loop."""
    _, starts, kills = run({'pat-main': [], 'pat-vg': []},
                           pids={}, only=frozenset({'main'}))
    assert kills == [], kills
    assert len(starts) == 1, starts
    print("inactive arms are not supervised  : OK")


def test_preflight_requires_only_active_daemons():
    """Historical PROCS stay for reproduction; preflight must not demand them."""
    import verdict_preflight as vp
    old_procs = watchdog.PROCS
    old_active = watchdog.ACTIVE_DAEMONS
    old_pgrep = watchdog.pgrep_pids
    old_is = watchdog.is_daemon
    try:
        watchdog.PROCS = {
            'recorder': ('x', ['python3', 'scripts/recorder.py'], 'recorder'),
            'retired': ('x', ['python3', 'scripts/retired.py'], 'retired'),
        }
        watchdog.ACTIVE_DAEMONS = frozenset({'recorder'})
        watchdog.pgrep_pids = lambda pat: [1] if 'recorder' in pat else []
        watchdog.is_daemon = lambda pid, argv: True
        ok, detail = vp.check_supervision()
        assert ok, detail
    finally:
        watchdog.PROCS = old_procs
        watchdog.ACTIVE_DAEMONS = old_active
        watchdog.pgrep_pids = old_pgrep
        watchdog.is_daemon = old_is
    print("preflight checks active daemons  : OK")


def test_preflight_skips_completed_one_shot_jobs():
    """A completed oos_watch must not be treated as a dead resident daemon."""
    import verdict_preflight as vp
    old_procs = watchdog.PROCS
    old_active = watchdog.ACTIVE_DAEMONS
    old_pgrep = watchdog.pgrep_pids
    old_done = watchdog.supervision_done
    try:
        watchdog.PROCS = {
            'recorder': ('x', ['python3', 'scripts/recorder.py'], 'recorder'),
            'oos_watch': ('x', ['python3', 'scripts/oos_watch.py'], 'oos_watch'),
        }
        watchdog.ACTIVE_DAEMONS = frozenset({'recorder', 'oos_watch'})
        watchdog.pgrep_pids = lambda pat: [1] if 'recorder' in pat else []
        watchdog.is_daemon = lambda pid, argv: True
        watchdog.supervision_done = lambda name: name == 'oos_watch'
        ok, detail = vp.check_supervision()
        assert ok, detail
    finally:
        watchdog.PROCS = old_procs
        watchdog.ACTIVE_DAEMONS = old_active
        watchdog.pgrep_pids = old_pgrep
        watchdog.supervision_done = old_done
    print("preflight skips completed one-shots: OK")


def test_preflight_reports_noncanonical_argv():
    """A live process with the wrong flags is not a canonical daemon."""
    import verdict_preflight as vp
    old_procs = watchdog.PROCS
    old_active = watchdog.ACTIVE_DAEMONS
    old_pgrep = watchdog.pgrep_pids
    old_is = watchdog.is_daemon
    old_same = watchdog.same_script
    old_done = watchdog.supervision_done
    try:
        watchdog.PROCS = {
            'desk': ('x', ['python3', 'scripts/desk.py', '--canonical'], 'desk'),
        }
        watchdog.ACTIVE_DAEMONS = frozenset({'desk'})
        watchdog.pgrep_pids = lambda pat: [42]
        watchdog.is_daemon = lambda pid, argv: False
        watchdog.same_script = lambda pid, argv: True
        watchdog.supervision_done = lambda name: False
        ok, detail = vp.check_supervision()
        assert not ok and 'noncanonical' in detail, detail
    finally:
        watchdog.PROCS = old_procs
        watchdog.ACTIVE_DAEMONS = old_active
        watchdog.pgrep_pids = old_pgrep
        watchdog.is_daemon = old_is
        watchdog.same_script = old_same
        watchdog.supervision_done = old_done
    print("preflight reports noncanonical argv : OK")


def test_main_desks_are_supervised_with_specific_patterns():
    """The main/vg desks back settlement coverage; a generic pgrep pattern let
    another shadow arm mask a dead main desk."""
    assert {'shadow', 'shadow_vg'} <= set(watchdog.ACTIVE_DAEMONS)
    _log, _argv, pattern = watchdog.PROCS['shadow']
    assert pattern == 'scripts/shadow.py --minutes 1440 --cycle 90', pattern
    print("main/vg desks supervised           : OK")


def test_done_marker_skips_restart():
    with tempfile.TemporaryDirectory() as td:
        marker = os.path.join(td, 'done.json')
        open(marker, 'w').write('{}')
        assert watchdog.supervision_done('job', {'job': marker}) is True
        assert watchdog.supervision_done('job', {'job': marker + '.nope'}) is False
        assert watchdog.supervision_done('other', {'job': marker}) is False
    print("done marker stops one-shot restart: OK")


def test_watchdog_singleton_lock():
    """Only one watchdog may hold the singleton lock at a time."""
    tmpdir = tempfile.mkdtemp()
    lock_path = os.path.join(tmpdir, 'watchdog.lock')
    first = watchdog.acquire_lock(lock_path)
    assert first is not None
    try:
        second = watchdog.acquire_lock(lock_path)
        assert second is None, 'second watchdog acquired the singleton lock'
    finally:
        first.close()
    third = watchdog.acquire_lock(lock_path)
    assert third is not None, 'lock was not released when the owner closed it'
    third.close()
    print("watchdog singleton lock         : OK")


def test_keepalive_sees_singleton_lock():
    """tag_scan_daily must not re-arm a watchdog while the lock is held."""
    tmpdir = tempfile.mkdtemp()
    lock_path = os.path.join(tmpdir, 'watchdog.lock')
    first = watchdog.acquire_lock(lock_path)
    assert first is not None
    try:
        assert tag_scan_daily.watchdog_alive(lock_path) is True
    finally:
        first.close()
    assert tag_scan_daily.watchdog_alive(lock_path) is False
    print("keepalive sees watchdog lock    : OK")


def test_tape_health_snapshot_written():
    """The daily health snapshot must serialize instead of failing on a
    missing json import (observed live: name 'json' is not defined)."""
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, 'tape_health.json')
    tag_scan_daily.write_tape_health(
        '2026-10-19', True, 12.5, {'books': 12.5}, path=path)
    got = json.load(open(path))
    assert got['ok'] is True
    assert got['worst_age_s'] == 12.5
    assert got['ages'] == {'books': 12.5}
    assert got['ts']
    print("tape-health snapshot writes     : OK")


def test_status_filter_ignores_pgrep_self():
    """status.py must not count its own `pgrep -fl` command as a daemon."""
    text = (
        '6085 pgrep -fl recorder.py|sweeper.py|shadow.py\n'
        '2131 /usr/bin/python3 scripts/recorder.py --minutes 1440\n'
        '2133 /usr/bin/python3 scripts/sweeper.py --minutes 1440\n'
    )
    got = watchdog.visible_daemon_lines(text)
    assert got == [
        '2131 /usr/bin/python3 scripts/recorder.py --minutes 1440',
        '2133 /usr/bin/python3 scripts/sweeper.py --minutes 1440',
    ], got
    print("status ignores pgrep self       : OK")


def test_caffeinate_skips_non_macos():
    """Linux VPS has no caffeinate; the daily keepalive must skip cleanly."""
    orig_platform = tag_scan_daily.sys.platform
    orig_run = tag_scan_daily.subprocess.run
    orig_popen = tag_scan_daily.subprocess.Popen
    called = []
    try:
        tag_scan_daily.sys.platform = 'linux'
        tag_scan_daily.subprocess.run = lambda *a, **k: called.append(('run', a))
        tag_scan_daily.subprocess.Popen = lambda *a, **k: called.append(('popen', a))
        tag_scan_daily.caffeinate_keepalive()
        assert called == [], called
    finally:
        tag_scan_daily.sys.platform = orig_platform
        tag_scan_daily.subprocess.run = orig_run
        tag_scan_daily.subprocess.Popen = orig_popen
    print("caffeinate skipped on Linux     : OK")


def test_log_rotation():
    """OFFLINE: a daemon log that grows past the cap must be rotated with
    copytruncate (the writer holds the fd open in append mode, so rename-only
    rotation would leave the new file empty until the next restart)."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        log = os.path.join(td, 'x.txt')
        with open(log, 'w') as fh:
            fh.write('A' * 1000)
        # under the cap: untouched
        assert watchdog.rotate_log(log, max_bytes=2000) is False
        assert open(log).read() == 'A' * 1000
        # over the cap: rotated to .1, original truncated
        assert watchdog.rotate_log(log, max_bytes=500) is True
        assert open(log).read() == ''
        assert open(log + '.1').read() == 'A' * 1000
        # a second rotation shifts .1 -> .2 (keep=2)
        with open(log, 'w') as fh:
            fh.write('B' * 1000)
        assert watchdog.rotate_log(log, max_bytes=500, keep=2) is True
        assert open(log + '.1').read() == 'B' * 1000
        assert open(log + '.2').read() == 'A' * 1000
        # missing file: no-op
        assert watchdog.rotate_log(os.path.join(td, 'nope.txt'), max_bytes=1) is False
    print("log rotation (copytruncate + shift)  : OK")


def test_b_paper_watchdog_uses_evidence_queue_stress():
    argv = watchdog.PROCS[
        'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'][1]
    assert '--queue-mult' in argv
    assert argv[argv.index('--queue-mult') + 1] == '2.0'
    print("B paper watchdog queue_mult=2.0     : OK")


def test_low200_candidate_is_registered_without_changing_b():
    b = 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'
    cand = 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[cand] == f'data/{cand}'
    argv = watchdog.PROCS[cand][1]
    assert argv[argv.index('--low-size') + 1] == '200'
    assert argv[argv.index('--queue-mult') + 1] == '2.0'
    assert argv[argv.index('--max-event') + 1] == '500'
    assert watchdog.PROCS[b][1][watchdog.PROCS[b][1].index('--low-size') + 1] == '150'
    print("low200 A/B registered, B unchanged  : OK")


def test_low250_candidate_is_registered_without_changing_b():
    b = 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'
    cand = 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[cand] == f'data/{cand}'
    argv = watchdog.PROCS[cand][1]
    assert argv[argv.index('--low-size') + 1] == '250'
    assert argv[argv.index('--queue-mult') + 1] == '2.0'
    assert argv[argv.index('--max-event') + 1] == '500'
    assert watchdog.PROCS[b][1][watchdog.PROCS[b][1].index('--low-size') + 1] == '150'
    print("low250 A/B registered, B unchanged  : OK")


def test_low300_candidate_is_registered_without_changing_b():
    b = 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'
    cand = 'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[cand] == f'data/{cand}'
    argv = watchdog.PROCS[cand][1]
    assert argv[argv.index('--low-size') + 1] == '300'
    assert argv[argv.index('--queue-mult') + 1] == '2.0'
    assert argv[argv.index('--max-event') + 1] == '500'
    assert watchdog.PROCS[b][1][watchdog.PROCS[b][1].index('--low-size') + 1] == '150'
    print("low300 A/B registered, B unchanged  : OK")


def test_atcap_candidate_is_registered_without_changing_s250():
    base = 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'
    cand = 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[cand] == f'data/{cand}'
    argv = watchdog.PROCS[cand][1]
    assert argv[argv.index('--low-size') + 1] == '250'
    assert '--low-pair-at-cap' in argv
    assert argv[argv.index('--low-pair-min-edge') + 1] == '0.03'
    assert '--low-pair-at-cap' not in watchdog.PROCS[base][1]
    print("at-cap A/B registered, s250 unchanged : OK")


def test_lowonly_candidate_is_registered_without_changing_combined():
    combined = 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095'
    cand = 'shadow_combined_lowonly_m3_s250_atcap3c_8095'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[cand] == f'data/{cand}'
    argv = watchdog.PROCS[cand][1]
    assert argv[argv.index('--q-size') + 1] == '0'
    assert argv[argv.index('--q-min-hours') + 1] == '0'
    assert argv[argv.index('--q-max-hours') + 1] == '0'
    assert argv[argv.index('--low-size') + 1] == '250'
    assert argv[argv.index('--max-exposure') + 1] == '5000'
    assert '--low-pair-at-cap' in argv
    assert watchdog.PROCS[combined][1][watchdog.PROCS[combined][1].index('--q-size') + 1] == '200'
    print("low-only registered, combined unchanged : OK")


def test_target_like_candidate_is_registered_once_with_frozen_limits():
    cand = 'shadow_target_like_q8090_low5070_v4'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    argv = watchdog.PROCS[cand][1]
    expected = {
        '--max-exposure': '500', '--max-event': '20', '--max-city': '100',
        '--max-residual': '100', '--max-quotes': '200', '--q-size': '5',
        '--q-min-leg': '0.80', '--q-max-leg': '0.90',
        '--q-min-hours': '24', '--q-max-hours': '48',
        '--low-size': '5', '--low-min-leg': '0.50',
        '--low-max-leg': '0.70', '--low-pair-min-edge': '0',
        '--q-pair-min-edge': '0', '--combined-min-edge': '0',
        '--queue-mult': '2.0', '--books-file': 'data/tape/books.jsonl',
        '--empty-books-file': 'data/tape/books_empty.jsonl',
        '--prints-files': 'data/tape/gt.jsonl,data/tape/trades.jsonl',
    }
    for flag, value in expected.items():
        assert argv[argv.index(flag) + 1] == value, flag
    for flag in ('--q-single-leg', '--q-no-only', '--q-pair-at-cap',
                 '--low-single-leg', '--low-no-only', '--low-pair-at-cap',
                 '--no-weather-gate'):
        assert flag in argv, flag


@pytest.mark.skipif(not Path('data/research/target_replication_2026-10-30').is_dir(), reason='historical target-replication artifacts were purged')
def test_target_like_v4_argv_binds_state_config_without_prereg():
    import target_replication_gate as gate
    cand = 'shadow_target_like_q8090_low5070_v4'
    argv = watchdog.PROCS[cand][1]
    with open('data/research/target_replication_2026-10-30/'
              'P2_STATE_CONFIG_V4.json') as fh:
        config = json.load(fh)
    limits = gate._validate_hard_limits(dict(
        total_exposure_usd=500.0, residual_peak_usd=100.0,
        city_cost_usd=100.0, city_date_event_cost_usd=20.0,
        pair_completion_max_cost=1.0, fresh_yes_initiation=False,
        max_quotes=200))
    gate._verify_argv_risk_bindings(argv, config, limits)
    assert argv[argv.index('--prints-files') + 1] == (
        'data/tape/gt.jsonl,data/tape/trades.jsonl')


@pytest.mark.skipif(not Path('data/research/target_replication_2026-10-30').is_dir(), reason='historical target-replication artifacts were purged')
def test_target_like_prereg_is_byte_locked_to_watchdog_argv():
    import target_replication_gate as gate
    cand = 'shadow_target_like_q8090_low5070_v4'
    prereg_path = ('data/research/target_replication_2026-10-30/'
                   'P2_PREREG.json')
    prereg = json.load(open(prereg_path))
    assert prereg['name'] == cand
    assert prereg['argv'] == watchdog.PROCS[cand][1]
    assert prereg['gate_sha256'] == gate.file_sha256(
        'scripts/target_replication_gate.py')
    config = json.load(open('data/research/target_replication_2026-10-30/'
                            'P2_STATE_CONFIG_V4.json'))
    assert prereg['state_config_sha256'] == gate.config_sha256(config)


def test_cap1000_atcap_candidate_is_registered_independently():
    cand = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    assert cand in watchdog.PROCS
    assert cand in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[cand] == f'data/{cand}'
    argv = watchdog.PROCS[cand][1]
    assert argv[argv.index('--max-exposure') + 1] == '1000'
    assert argv[argv.index('--max-event') + 1] == '67'
    assert argv[argv.index('--max-quotes') + 1] == '75'
    assert argv[argv.index('--q-base-size') + 1] == '25'
    assert argv[argv.index('--q-fav-size') + 1] == '25'
    assert argv[argv.index('--q-premium-size') + 1] == '10'
    assert argv[argv.index('--low-size') + 1] == '20'
    assert argv[argv.index('--queue-mult') + 1] == '2.0'
    assert '--low-pair-at-cap' in argv
    print("1K at-cap profile registered            : OK")


def main():
    test_restart_when_missing()
    test_pids_track_reality()
    test_identity_check()
    test_zombie_is_not_alive()
    test_startup_grace()
    test_duplicate_is_collapsed()
    test_stranger_is_left_alone()
    test_same_script_blocks_restart()
    test_main_records_own_pid()
    test_tick_only_supervises_active_set()
    test_preflight_requires_only_active_daemons()
    test_low200_candidate_is_registered_without_changing_b()
    test_low250_candidate_is_registered_without_changing_b()
    test_low300_candidate_is_registered_without_changing_b()
    test_atcap_candidate_is_registered_without_changing_s250()
    test_lowonly_candidate_is_registered_without_changing_combined()
    test_cap1000_atcap_candidate_is_registered_independently()
    test_preflight_skips_completed_one_shot_jobs()
    test_preflight_reports_noncanonical_argv()
    test_main_desks_are_supervised_with_specific_patterns()
    test_done_marker_skips_restart()
    test_watchdog_singleton_lock()
    test_keepalive_sees_singleton_lock()
    test_tape_health_snapshot_written()
    test_status_filter_ignores_pgrep_self()
    test_caffeinate_skips_non_macos()
    test_log_rotation()
    test_b_paper_watchdog_uses_evidence_queue_stress()
    print("\nALL WATCHDOG TESTS PASSED")


if __name__ == '__main__':
    main()
