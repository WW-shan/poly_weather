#!/usr/bin/env python3
"""Daily pre-registration freeze, unsupervised.

The 4g model-vs-market test needs the model's p_yes frozen BEFORE the priced
cohort closes (FINDINGS 64.3).  `preregister_settle.py` is write-once per UTC
date; this watcher only makes sure the freeze actually happens, once a day, as
soon as the local hour passes --at (default 21, i.e. shortly after the 12:00Z
daily close, while the NEXT day's cohort is opening).  Rows whose cohort had
already closed at freeze time are excluded at scoring time (FINDINGS 77.1), so
a late run (machine asleep, reboot) degrades gracefully instead of corrupting
the sample; a present file is never rewritten.

  python3 scripts/prereg_watch.py --minutes 1440 [--at 21] [--interval 900]
"""
import os, sys, time, hashlib, subprocess, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
PREREG_DIR = 'data/prereg'
B_STATE = ('data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095/'
           'state.json')
DEFAULT_ARMS = ['data/shadow/state.json', 'data/shadow_vg/state.json',
                B_STATE]


def arm_name(state):
    """Same arm label preregister_settle.write() puts in the filename."""
    return (os.path.basename(state.split('/')[0]) + '_' +
            os.path.basename(os.path.dirname(state)))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(path, manifest=None):
    manifest = manifest or os.path.join(PREREG_DIR, 'SHA256SUMS.txt')
    """Append-only audit trail: the hash of a freshly frozen registration.

    Registrations are write-once by design; the manifest is the tamper check
    for tomorrow's verdict (`shasum -a 256 -c data/prereg/SHA256SUMS.txt`).
    Entries are only appended, never rewritten, so an earlier file's hash
    cannot be silently replaced."""
    rel = os.path.relpath(path, ROOT)
    digest = sha256(path)
    line = f"{digest}  {rel}\n"
    try:
        if os.path.exists(manifest) and any(
                l.split('  ', 1)[-1].strip() == rel for l in open(manifest)):
            return None
        with open(manifest, 'a') as fh:
            fh.write(line)
    except OSError:
        return None
    return digest


def missing_arms(arms, day, prereg_dir=PREREG_DIR):
    return [s for s in arms
            if not os.path.exists(os.path.join(
                prereg_dir, f'prereg_{day}_{arm_name(s)}.json'))]


def tick(arms=DEFAULT_ARMS, prereg_dir=PREREG_DIR, at_hour=21, hour=None,
         day=None, run=None):
    """One check.  Returns 'present' | 'waiting' | 'frozen'."""
    run = run or subprocess.run
    day = day or time.strftime('%Y-%m-%d', time.gmtime())
    hour = time.localtime().tm_hour if hour is None else hour
    miss = missing_arms(arms, day, prereg_dir)
    if not miss:
        return 'present'
    if hour < at_hour:
        return 'waiting'
    r = run([sys.executable, 'scripts/preregister_settle.py', '--clob'],
            capture_output=True, text=True, timeout=1800)
    out = (r.stdout or '').strip()
    if out:
        print(out[-1200:], flush=True)
    if r.returncode != 0:
        print(f"  freeze failed [exit {r.returncode}]: {r.stderr[-400:]}", flush=True)
    else:
        for s in arms:
            path = os.path.join(prereg_dir, f'prereg_{day}_{arm_name(s)}.json')
            if os.path.exists(path):
                d = fingerprint(path, manifest=os.path.join(prereg_dir,
                                                            'SHA256SUMS.txt'))
                if d:
                    print(f"  fingerprinted {os.path.basename(path)}  sha256 {d[:12]}",
                          flush=True)
    return 'frozen'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--interval', type=int, default=900)
    ap.add_argument('--at', type=int, default=21,
                    help='local hour after which the daily freeze may run')
    ap.add_argument('--arms', nargs='+', default=DEFAULT_ARMS)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    t_end = time.time() + a.minutes * 60
    last = None
    while time.time() < t_end:
        day = time.strftime('%Y-%m-%d', time.gmtime())
        status = tick(a.arms, at_hour=a.at)
        if status != last:
            print(f"[{time.strftime('%m-%d %H:%M:%S')}] prereg {day}: {status}",
                  flush=True)
            last = status
        time.sleep(a.interval)


if __name__ == '__main__':
    main()
