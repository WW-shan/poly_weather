#!/usr/bin/env python3
"""Run the pre-registered 10-23 -> 10-24 full-settlement diagnostic once
settlement coverage reaches 95%.

The low sleeve can buy markets with 24-48h remaining anywhere in the 24h
trading window, so its final settlement cohort can be 2026-10-25T12Z even
though the replay itself ends at 2026-10-24T12Z.  The watcher therefore
requires both cohorts to reach 95% before running the frozen 1x/2x true
shared-inventory replays for base5, base10 and q8892.  It writes a marker only
after every replay succeeds; no marks or near-0/1 outcomes are used.

This is a hold-to-settlement diagnostic, not the strict 24h end-horizon gate:
the future cutoff is accepted only because the frozen resolution-time sidecar
is supplied, and the active result marker is intentionally quarantined.  Use
the full highest-temperature universe, matching the live desk.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import cohort_coverage as cc


COHORT = '2026-10-24T12:00:00Z'
REQUIRED_COHORTS = (COHORT, '2026-10-25T12:00:00Z')
START = '2026-10-23T12:00:00Z'
END = '2026-10-24T12:00:00Z'
SETTLE_CUTOFF = '2026-10-27T12:00:00Z'
DEFAULT_THRESHOLD = 0.95
FROZEN_TAPE = 'data/research/_frozen/tape_20261025T1850Z'
FROZEN_RESOLUTION = 'data/research/_frozen/resolution_20261026T2042Z'


def coverage_ready(rows, cohorts, threshold):
    """True only when every required settlement cohort clears the threshold.

    ``cohorts`` may be one ISO string (legacy callers/tests) or a sequence.
    Missing rows fail closed so a partial coverage report cannot unlock OOS.
    """
    required = (cohorts,) if isinstance(cohorts, str) else tuple(cohorts)
    by_end = {row.get('end'): row for row in rows if row.get('end')}
    return bool(required) and all(
        end in by_end and
        float(by_end[end].get('coverage') or 0.0) >= float(threshold)
        for end in required)


def common_args():
    return ['--start', START, '--end', END,
            '--q-min-hours', '3', '--q-max-hours', '12',
            '--low-min-leg', '0.80', '--low-max-leg', '0.85',
            '--low-size', '300', '--low-min-edge', '0.03',
            '--exposure', '7500', '--max-event', '1000',
            '--max-quotes', '300', '--sleeve-priority', 'low-q',
            '--settle-cutoff', SETTLE_CUTOFF,
            '--resolution-times', os.path.join(
                FROZEN_RESOLUTION, 'resolution_times.json'),
            '--settled-file', os.path.join(
                FROZEN_RESOLUTION, 'settled_cache.json'),
            '--books-file', os.path.join(FROZEN_TAPE, 'books.jsonl'),
            '--gt-file', os.path.join(FROZEN_TAPE, 'gt.jsonl'),
            '--trades-file', os.path.join(FROZEN_TAPE, 'trades.jsonl'),
            '--pyes-file', os.path.join(FROZEN_TAPE, 'pyes_ledger.jsonl'),
            '--universe-file', os.path.join(FROZEN_TAPE, 'universe.json'),
            '--universe-hist-file', os.path.join(
                FROZEN_TAPE, 'universe_hist.jsonl'),
            '--universe-old-file', os.path.join(
                FROZEN_TAPE, 'universe_old.json'),
            '--print-dedup-ts-cond', '--paper-arrival-filter',
            '--mid-hist-mode', 'cycle', '--settle-during', '--gate']


def arm_args(name):
    if name == 'base5':
        return ['--q-base-size', '5', '--q-fav-size', '200',
                '--q-fav-size-min', '0.88', '--q-premium-size', '67',
                '--q-premium-size-min', '0.90', '--q-min-leg', '0.85',
                '--q-max-leg', '0.92']
    if name == 'base10':
        return ['--q-base-size', '10', '--q-fav-size', '200',
                '--q-fav-size-min', '0.88', '--q-premium-size', '67',
                '--q-premium-size-min', '0.90', '--q-min-leg', '0.85',
                '--q-max-leg', '0.92']
    if name == 'q8892':
        return ['--q-size', '200', '--q-premium-size', '67',
                '--q-premium-size-min', '0.90', '--q-min-leg', '0.88',
                '--q-max-leg', '0.92']
    raise ValueError(name)


def build_commands(out_dir):
    out = []
    for name in ('base5', 'base10', 'q8892'):
        for mult, suffix in ((1, 'q1'), (2, 'q2')):
            argv = [sys.executable, 'scripts/combined_historical_replay.py']
            argv += common_args() + arm_args(name)
            if mult != 1:
                argv += ['--queue-mult', str(mult)]
            argv += ['--out', os.path.join(out_dir, f'{name}_{suffix}.json')]
            out.append((f'{name}_{suffix}', argv))
    return out


def load_coverage(cohort=COHORT):
    cache = json.load(open('data/settled_cache.json')) if os.path.exists(
        'data/settled_cache.json') else {}
    due = cc.load_due('data/tape/universe_hist.jsonl', 'highest')
    return cc.coverage_for(due, cache, cohort)


def refresh_resolutions():
    cmd = [sys.executable, 'scripts/fetch_resolutions.py', '--family',
           'highest', '--cutoff', REQUIRED_COHORTS[-1], '--workers', '4']
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       timeout=900)
    print(p.stdout.strip(), flush=True)
    if p.returncode != 0:
        print(p.stderr[-1000:], flush=True)
    return p.returncode


def summarize_outputs(commands):
    arms = {}
    for label, _argv in commands:
        path = _argv[_argv.index('--out') + 1]
        data = json.load(open(path, encoding='utf-8'))
        s = data['summary']
        arms[label] = {
            'fills': s['fills'], 'buy_usd': s['buy_cost'],
            'shares': s['buy_sh'], 'realized_usd': s['realized_total'],
            'edge_c': (s['realized_total'] / s['buy_sh'] * 100.0
                       if s['buy_sh'] else 0.0),
            'settle_pnl': s['settle_pnl'], 'merge_pnl': s['merge_pnl'],
            'unresolved_cost_usd': s['unresolved_cost'],
            'max_inv_usd': s['max_inv'], 'max_event_usd': s['max_event_inv'],
        }
    return arms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--poll', type=float, default=600.0)
    ap.add_argument('--once', action='store_true')
    ap.add_argument('--no-refresh', action='store_true')
    ap.add_argument('--threshold', type=float, default=DEFAULT_THRESHOLD)
    ap.add_argument('--out-dir',
                    default='data/research/end_horizon/oos_1023_1024_2026-10-25')
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    marker = os.path.join(a.out_dir, 'done.json')
    if os.path.exists(marker):
        print('already done:', marker)
        return 0
    while True:
        if not a.no_refresh:
            refresh_resolutions()
        rows = [load_coverage(cohort) for cohort in REQUIRED_COHORTS]
        print(dt.datetime.now(dt.timezone.utc).isoformat(), rows, flush=True)
        if coverage_ready(rows, REQUIRED_COHORTS, a.threshold):
            commands = build_commands(a.out_dir)
            logs = {}
            for label, cmd in commands:
                log_path = os.path.join(a.out_dir, label + '.log')
                print('running', label, flush=True)
                with open(log_path, 'w', encoding='utf-8') as fh:
                    p = subprocess.run(cmd, cwd=ROOT, stdout=fh,
                                       stderr=subprocess.STDOUT, timeout=1800)
                logs[label] = {'returncode': p.returncode, 'log': log_path}
                if p.returncode != 0:
                    print('failed', label, 'rc', p.returncode, flush=True)
                    return 1
            payload = {
                'cohort': COHORT, 'window_start': START,
                'window_end': END, 'settle_cutoff': SETTLE_CUTOFF,
                'required_cohorts': list(REQUIRED_COHORTS),
                'coverage': rows, 'threshold': a.threshold,
                'arms': summarize_outputs(commands), 'logs': logs,
                'generated_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
            }
            with open(marker, 'w', encoding='utf-8') as fh:
                json.dump(payload, fh, indent=1)
                fh.write('\n')
            print(json.dumps(payload['arms'], indent=1), flush=True)
            print('wrote', marker, flush=True)
            return 0
        if a.once:
            return 2
        time.sleep(max(30.0, a.poll))


if __name__ == '__main__':
    sys.exit(main())
