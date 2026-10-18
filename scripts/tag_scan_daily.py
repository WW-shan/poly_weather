#!/usr/bin/env python3
"""C1 step 2 prerequisite: run the cross-category tag scan once per day.

The 2026-10-17 scan (FINDINGS §88) is one snapshot; migration decisions need
persistence.  This loop re-runs scan_tags.py every 24h, dropping a fresh
data/snapshots/tags_scan_*.json each time, so after 3 days we can see whether
the crypto threshold-ladder candidates (and the others) survive.

Run: python3 scripts/tag_scan_daily.py
"""
import os, sys, time, subprocess, fcntl, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
LOCK_PATH = os.path.join(ROOT, '.watchdog.lock')


def watchdog_alive(path=LOCK_PATH):
    """Return True when another process holds the watchdog singleton lock."""
    fh = open(path, 'a+')
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return True
    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    fh.close()
    return False

def caffeinate_keepalive():
    """Keep at least one caffeinate window alive (re-arm 72h when none left)."""
    import subprocess
    if sys.platform != 'darwin':
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] caffeinate skipped "
              f"(non-macOS: {sys.platform})", flush=True)
        return
    try:
        out = subprocess.run(['pgrep', '-x', 'caffeinate'], capture_output=True, text=True)
        n = len([x for x in out.stdout.split() if x.strip().isdigit()])
        if n == 0:
            log = open('logs_caffeinate.txt', 'a')
            subprocess.Popen(['caffeinate', '-s', '-t', '259200'], start_new_session=True,
                             stdout=log, stderr=subprocess.STDOUT)
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] caffeinate re-armed (72h)", flush=True)
        else:
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] caffeinate windows alive: {n}", flush=True)
    except Exception as e:
        print(f"caffeinate keepalive failed: {e}", flush=True)


def watchdog_keepalive():
    """Re-arm the supervisor itself (daily backstop).

    watchdog.py exits after --minutes (24h by default) and nothing supervises
    the supervisor: on 2026-10-18 it expired at 03:58 and adjudicate stayed
    down for ~4.5h.  Launch it with a long horizon; the pgrep guard makes a
    daily re-check harmless."""
    try:
        if watchdog_alive():
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] watchdog alive (lock held)",
                  flush=True)
            return
        log = open('logs_watchdog.txt', 'a')
        p = subprocess.Popen(['python3', 'scripts/watchdog.py', '--interval', '60',
                              '--minutes', '100000'],
                             stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True)
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] watchdog re-armed pid {p.pid}",
              flush=True)
    except Exception as e:
        print(f"watchdog keepalive failed: {e}", flush=True)


def disk_check():
    """D-item: daily disk-watermark warning (data/ growth + free space)."""
    import shutil
    try:
        du = shutil.disk_usage('.')
        free_gb = du.free / 1e9
        total = 0
        for root, _dirs, files in os.walk('data'):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        data_gb = total / 1e9
        warn = []
        if free_gb < 20:
            warn.append(f'LOW DISK {free_gb:.0f}GB free')
        if data_gb > 10:
            warn.append(f'data/ {data_gb:.1f}GB > 10GB')
        tag = ('WARN: ' + '; '.join(warn)) if warn else 'ok'
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] disk: {free_gb:.0f}GB free, "
              f"data/ {data_gb:.2f}GB -> {tag}", flush=True)
    except Exception as e:
        print(f"disk check failed: {e}", flush=True)


def write_tape_health(day, tape_ok, worst, ages, path=None):
    """Write the daily tape-health snapshot and return its path."""
    path = path or f'data/snapshots/tape_health_{day}.json'
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    payload = dict(ok=tape_ok, worst_age_s=worst, ages=ages,
                   ts=time.strftime('%Y-%m-%d %H:%M:%S'))
    with open(path, 'w') as fh:
        json.dump(payload, fh, indent=1)
    return path


def tape_age_s(path):
    try:
        return max(0.0, time.time() - os.path.getmtime(path))
    except OSError:
        return None


def tape_health(max_age=1800):
    """(ok, worst_age, ages).  A stale tape means the wedge/outage window would
    poison print-derived snapshots (2026-10-18: fill_audit recorded expected=0
    for every arm because the tape had stopped at 00:43)."""
    paths = ['data/tape/gt.jsonl', 'data/tape/books.jsonl',
             'data/tape/nonweather_trades.jsonl']
    ages = {p: tape_age_s(p) for p in paths}
    vals = [a for a in ages.values() if a is not None]
    worst = max(vals) if vals else None
    ok = worst is not None and worst <= max_age
    return ok, worst, ages


def run_once():
    t0 = time.time()
    try:
        r = subprocess.run(['python3', 'scripts/scan_tags.py'],
                           capture_output=True, text=True, timeout=1800)
        tail = (r.stdout or '').strip().splitlines()
        line = tail[-1] if tail else ''
        st = 'ok' if r.returncode == 0 else f'rc={r.returncode}'
    except Exception as e:
        st, line = f'error: {e}', ''
    print(f"[{time.strftime('%m-%d %H:%M:%S')}] daily tag scan {st} "
          f"({time.time()-t0:.0f}s) {line[:100]}", flush=True)
    # C1: refresh the non-weather tracking list from the fresh snapshot
    try:
        r = subprocess.run(['python3', 'scripts/nonweather_universe.py', '--cap', '100'],
                           capture_output=True, text=True, timeout=600)
        line = (r.stdout or '').strip().splitlines()
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] nonweather list: "
              f"{(line[0] if line else 'rc=' + str(r.returncode))[:90]}", flush=True)
    except Exception as e:
        print(f"nonweather list failed: {e}", flush=True)
    # §90 reward-pool time series: one dated snapshot a day
    try:
        day = time.strftime('%Y-%m-%d')
        subprocess.run(['python3', 'scripts/rewards_yield.py', '--json',
                        f'data/snapshots/rewards_{day}.json'],
                       capture_output=True, timeout=600)
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] rewards snapshot -> "
              f"data/snapshots/rewards_{day}.json", flush=True)
    except Exception as e:
        print(f"rewards snapshot failed: {e}", flush=True)
    # §95 C6/C1 readout time series: all-arm states + blocked-capital fractions
    try:
        day = time.strftime('%Y-%m-%d')
        subprocess.run(['python3', 'scripts/arms_readout.py', '--json',
                        f'data/snapshots/arms_{day}.json'],
                       capture_output=True, timeout=600)
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] arms snapshot -> "
              f"data/snapshots/arms_{day}.json", flush=True)
    except Exception as e:
        print(f"arms snapshot failed: {e}", flush=True)
    # Tape-health gate for print-derived snapshots.  State-based readouts
    # (arms) are fine; anything that replays prints/books must not record a
    # snapshot during an outage window.
    tape_ok, worst, ages = tape_health()
    day = time.strftime('%Y-%m-%d')
    try:
        write_tape_health(day, tape_ok, worst, ages)
    except Exception as e:
        print(f"tape health write failed: {e}", flush=True)
    if not tape_ok:
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] WARN tape stale "
              f"(worst {worst/60:.0f}min) -> skipping print-derived snapshots",
              flush=True)
    if tape_ok:
      try:
        subprocess.run(['python3', 'scripts/queue_survival.py', '--json',
                        f'data/snapshots/queue_survival_{day}.json'],
                       capture_output=True, timeout=600)
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] queue_survival -> "
              f"data/snapshots/queue_survival_{day}.json", flush=True)
      except Exception as e:
        print(f"queue_survival failed: {e}", flush=True)
    # §94 daily series: expected-vs-booked fill audit for all arms
    if tape_ok:
      try:
        subprocess.run(['python3', 'scripts/fill_audit.py', '--window', '86400',
                        '--json', f'data/snapshots/fill_audit_{day}.json'],
                       capture_output=True, timeout=600)
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] fill_audit -> "
              f"data/snapshots/fill_audit_{day}.json", flush=True)
      except Exception as e:
        print(f"fill_audit failed: {e}", flush=True)
    # C4 daily series: nowcast-vs-forecast Brier summary (empty until outcomes land)
    try:
        day = time.strftime('%Y-%m-%d')
        subprocess.run(['python3', 'scripts/nowcast_gain.py', '--pages', '4',
                        '--summary-json', f'data/snapshots/nowcast_gain_{day}.json'],
                       capture_output=True, timeout=900)
        print(f"[{time.strftime('%m-%d %H:%M:%S')}] nowcast summary -> "
              f"data/snapshots/nowcast_gain_{day}.json", flush=True)
    except Exception as e:
        print(f"nowcast summary failed: {e}", flush=True)
    # §63/§91 rolling counterfactual: FIFO replay, join-vs-improve, both arms.
    # Rows carry `shift=None` (baseline) or `[n_shifted, ...]` (counterfactual).
    for d in ('data/shadow', 'data/shadow_vg'):
        for extra in ([], ['--shift-joins']):
            try:
                subprocess.run(['python3', 'scripts/queue_replay.py',
                                '--state-dir', d, '--mode', 'queue', '--quiet',
                                '--ledger', 'data/snapshots/queue_replay_ledger.jsonl',
                                *extra], capture_output=True, timeout=600)
            except Exception as e:
                print(f"queue_replay ledger failed ({d} {extra}): {e}", flush=True)
    print(f"[{time.strftime('%m-%d %H:%M:%S')}] queue_replay ledger rows appended",
          flush=True)

def main():
    print('tag_scan_daily starting (24h cadence)', flush=True)
    while True:
        run_once()
        disk_check()
        caffeinate_keepalive()
        watchdog_keepalive()
        time.sleep(86400)

if __name__ == '__main__':
    main()
