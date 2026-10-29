#!/usr/bin/env python3
"""Run the pre-registered carry gates for the six forward3 arms.

forward3 starts at the clean 2026-10-23T12:30:00Z sample recorded in
``data/forward3/start.json``.  Unlike the legacy pair/favourite gate, these
arms use the NO-carry thresholds: 120h unit >=3.83c, fills >=200, buy >=$2K,
real settlement coverage >=95%, realized/eq_mkt >0, realized-cash cashDD <25%.

Default is dry-run; --run writes a timestamped carry_gate report and PASS/FAIL
marker.  A missing start or an arm younger than 120h never triggers a verdict.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import forward_h12_gate as h12


def load_start(path):
    data = json.load(open(path, encoding='utf-8'))
    arms = data.get('arms') or []
    since = data.get('since_utc')
    if not since:
        sidecar = os.path.join(os.path.dirname(path), 'since_utc.txt')
        if os.path.exists(sidecar):
            since = open(sidecar, encoding='utf-8').read().strip()
    if not since:
        raise ValueError(f'no since_utc in {path}')
    if not isinstance(arms, list):
        raise ValueError(f'forward3 arms must be a list in {path}')
    return list(arms), since


def gate_cmd(state_dir, since):
    return [sys.executable, os.path.join(ROOT, 'scripts/carry_gate.py'),
            state_dir, '--since', since, '--min-age', '120',
            '--min-unit-c', '3.83', '--min-fills', '200',
            '--min-buy', '2000']


def write_result_marker(out_dir, name, stage, verdict, output_path, start):
    """Write one terminal result while removing the stale opposite marker."""
    return h12.write_terminal_marker(out_dir, name, stage, verdict,
                                     output_path, start)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--start-file', default='data/forward3/start.json')
    ap.add_argument('--out-dir', default='data/forward3/gate')
    ap.add_argument('--now', default=None, help='ISO UTC override (testing)')
    ap.add_argument('--min-age', type=float, default=120.0)
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args(argv)
    start_file = os.path.join(ROOT, a.start_file)
    if not os.path.exists(start_file):
        print(f'no forward3 start file: {start_file}')
        return 0
    arms, since = load_start(start_file)
    now = a.now or dt.datetime.now(dt.timezone.utc).replace(
        microsecond=0).isoformat().replace('+00:00', 'Z')
    print(f'forward3 since={since} now={now} arms={len(arms)}')
    os.makedirs(os.path.join(ROOT, a.out_dir), exist_ok=True)
    rc = 0
    for name in sorted(arms):
        stages, age = h12.stages_for(since, now, a.min_age)
        print(f'{name}: age={age:.2f}h due={stages or "none"}')
        for stage in stages:
            out_dir = os.path.join(ROOT, a.out_dir)
            marker = h12.terminal_marker(out_dir, name, stage)
            if marker and not a.force:
                print(f'  {stage}: already evaluated ({marker})')
                continue
            cmd = gate_cmd(f'data/{name}', since)
            print('  ', ' '.join(cmd))
            if not a.run:
                continue
            stamp = now.replace(':', '').replace('-', '')
            out = os.path.join(out_dir, f'{name}_{stage}_{stamp}.txt')
            with open(out, 'w', encoding='utf-8') as fh:
                p = subprocess.run(cmd, cwd=ROOT, stdout=fh,
                                   stderr=subprocess.STDOUT)
            if p.returncode != 0:
                print(f'  {stage}: FAILED rc={p.returncode}; see {out}')
                rc = p.returncode or 1
                continue
            verdict = h12.verdict_from_output(
                open(out, encoding='utf-8').read(), name, stage)
            if verdict == 'PASS':
                write_result_marker(out_dir, name, stage, verdict, out, since)
                print(f'  {stage}: PASS; wrote {out}')
            elif verdict.startswith('FAIL:'):
                write_result_marker(out_dir, name, stage, verdict, out, since)
                print(f'  {stage}: {verdict}; wrote {out}')
                rc = 1
            else:
                print(f'  {stage}: {verdict}; not terminal; see {out}')
                rc = 1
    return rc


if __name__ == '__main__':
    sys.exit(main())
