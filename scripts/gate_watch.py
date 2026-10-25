#!/usr/bin/env python3
"""Poll the frozen forward gate runner and evaluate newly due stages.

The underlying ``forward_h12_gate.py`` already owns the arm list, start times,
thresholds and terminal markers.  This wrapper only provides a persistent
polling loop so a 120h/30d deadline is not missed when nobody is manually
 watching the clock.  It never changes an arm's parameters or gate thresholds.
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def gate_command(start_file, out_dir):
    return [sys.executable, 'scripts/forward_h12_gate.py', '--run',
            '--no-band', '--start-file', start_file, '--out-dir', out_dir]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--start-file', default='data/forward_h12/start.json')
    ap.add_argument('--out-dir', default='data/forward_h12/gate')
    ap.add_argument('--poll', type=float, default=600.0)
    ap.add_argument('--once', action='store_true')
    a = ap.parse_args(argv)
    while True:
        stamp = dt.datetime.now(dt.timezone.utc).isoformat()
        print(f'gate_watch {stamp} running frozen gate pass', flush=True)
        p = subprocess.run(gate_command(a.start_file, a.out_dir),
                           cwd=ROOT, text=True)
        print(f'gate_watch {stamp} rc={p.returncode}', flush=True)
        if a.once:
            return p.returncode
        time.sleep(max(30.0, a.poll))


if __name__ == '__main__':
    sys.exit(main())
