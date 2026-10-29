#!/usr/bin/env python3
"""Refresh weather probability snapshots outside the quote loop.

The shadow desks used to call ``weather.annotate()`` synchronously whenever the
latest probs file was older than 45 minutes.  All 15 official arms blocked for
105-125s when that condition hit (observed 2026-10-24 12:02:22-12:04:48 CST).

This daemon performs one refresh at a time and leaves the desks to read the
last complete snapshot.  It never changes strategy parameters or settlement
data.
"""
import argparse
import os
import re
import subprocess
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def refresh_once(timeout=900, runner=None):
    """Run one weather annotation pass. Return (ok, elapsed_seconds)."""
    runner = runner or subprocess.run
    started = time.time()
    cmd = [sys.executable, os.path.join(ROOT, 'scripts/weather.py')]
    try:
        res = runner(cmd, cwd=ROOT, capture_output=True, text=True,
                     timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f'weather refresh TIMEOUT after {timeout}s', flush=True)
        return False, time.time() - started
    elapsed = time.time() - started
    out = (res.stdout or '').strip().splitlines()
    err = (res.stderr or '').strip().splitlines()
    if out:
        print(f'weather refresh: {out[-1]} ({elapsed:.1f}s)', flush=True)
    if res.returncode != 0:
        print(f'weather refresh FAILED rc={res.returncode}: '
              f'{(err[-1] if err else "no stderr")[:300]}', flush=True)
        return False, elapsed
    match = re.search(r'annotated\s+(\d+)\s+buckets', res.stdout or '')
    if match and int(match.group(1)) <= 0:
        print('weather refresh FAILED: zero buckets annotated', flush=True)
        return False, elapsed
    return True, elapsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--interval', type=float, default=1200.0,
                    help='seconds between successful refreshes (default 1200)')
    ap.add_argument('--timeout', type=float, default=900.0,
                    help='hard timeout for one annotation pass')
    ap.add_argument('--minutes', type=float, default=1440.0,
                    help='daemon lifetime; watchdog restarts it afterwards')
    args = ap.parse_args()

    end = time.time() + args.minutes * 60.0
    while time.time() < end:
        ok, _ = refresh_once(timeout=args.timeout)
        if ok:
            time.sleep(max(1.0, args.interval))
        else:
            # Retry sooner after a transient proxy/upstream failure, but never
            # spin: the quote desks keep using the last complete snapshot.
            time.sleep(60.0)


if __name__ == '__main__':
    main()
