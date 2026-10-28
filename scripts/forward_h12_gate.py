#!/usr/bin/env python3
"""Run the pre-registered 120h/30-day gates for the h12 arms.

The official start is each arm's first nonzero quote in start.json, not the
process start.  This tool refuses to run before the arm is old enough and
never substitutes marks for settlement.  Default is dry-run; pass --run to
execute carry_gate and save its output.

The B arm uses a 72h settlement lag in the coverage test because its low-band
positions end 24-48h after entry and the observed p99 resolution lag is 46.1h
(max 63.0h).  This changes only the coverage denominator; the 4c unit edge,
200-fill, $2K buy, equity and drawdown gates are unchanged.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Per-arm 120h unit-edge floors.  Most h12 arms were registered with the
# original 3.83c survival floor; the B arm's own preregistration
# (prereg_combined_q200_tail5_low_m3_s150_lowfirst_2026-10-25.json) explicitly
# requires 4.0c.  The runner must not silently apply the looser default to it.
UNIT_C_BY_ARM = {
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': 4.0,
    'shadow_combined_lowonly_m3_s250_atcap3c_8095': 4.0,
}

# B holds low-band positions for 24-48h.  The observed settlement lag for the
# frozen fill set is p95=44.6h, p99=46.1h, max=63.0h.  A 72h lag is therefore
# a safety margin that excludes only positions whose market has not had a fair
# chance to resolve.  It does not relax the edge/fill/equity/drawdown gates.
SETTLE_LAG_H_BY_ARM = {
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': 72.0,
    'shadow_combined_lowonly_m3_s250_atcap3c_8095': 72.0,
}


def unit_c_for(name):
    return float(UNIT_C_BY_ARM.get(name, 3.83))


def settle_lag_hours_for(name):
    return float(SETTLE_LAG_H_BY_ARM.get(name, 0.0))


def parse_utc(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def load_arms(path):
    data = json.load(open(path, encoding='utf-8'))
    return data.get('arms') or {}, data.get('pending') or []


def age_hours(first, now):
    return (parse_utc(now) - parse_utc(first)).total_seconds() / 3600.0


def stages_for(first, now, min_age=120.0, long_days=30.0):
    age = age_hours(first, now)
    out = []
    if age >= min_age:
        out.append('120h')
    if age >= long_days * 24.0:
        out.append('30d')
    return out, age


def gate_cmd(state_dir, first, min_unit_c=3.83, settle_lag_hours=0.0):
    cmd = [sys.executable, os.path.join(ROOT, 'scripts/carry_gate.py'),
           state_dir, '--since', first, '--min-age', '120',
           '--min-unit-c', f'{float(min_unit_c):g}', '--min-fills', '200',
           '--min-buy', '2000', '--long-term-days', '30']
    if float(settle_lag_hours) > 0:
        cmd += ['--settle-lag-hours', f'{float(settle_lag_hours):g}']
    return cmd


def band_cmd(state_dir, first, out_json):
    return [sys.executable, os.path.join(ROOT, 'scripts/forward_band_report.py'),
            state_dir, '--since', first, '--json', out_json]


ROW_RE = re.compile(
    r'\s(\d+(?:\.\d+)?%)\s+(PASS|FAIL:\S+)'
    r'(?:\s+(PASS|FAIL:\S+|LT_WAIT \([^)]*\)))?\s*$')


def verdict_from_output(output, arm_name, stage):
    """Extract the requested stage verdict from carry_gate's table row.

    carry_gate exits 0 even when its verdict is FAIL, so the runner must parse
    the row rather than treating the subprocess return code as success.
    """
    prefix = arm_name[:24]
    for line in output.splitlines():
        if not line.startswith(prefix):
            continue
        match = ROW_RE.search(line)
        if not match:
            continue
        carry, longterm = match.group(2), match.group(3)
        if stage == '120h':
            return carry
        if stage == '30d':
            return longterm or 'LT_MISSING'
    return 'UNDETERMINED'


def marker_paths(out_dir, name, stage):
    base = os.path.join(out_dir, f'{name}_{stage}')
    return base + '.done', base + '.fail'


def terminal_marker(out_dir, name, stage):
    done, fail = marker_paths(out_dir, name, stage)
    done_exists, fail_exists = os.path.exists(done), os.path.exists(fail)
    if done_exists == fail_exists:
        return None
    return done if done_exists else fail


def write_terminal_marker(out_dir, name, stage, verdict, output_path, first_quote):
    done, fail = marker_paths(out_dir, name, stage)
    if verdict == 'PASS':
        path, opposite = done, fail
    elif verdict.startswith('FAIL:'):
        path, opposite = fail, done
    else:
        raise ValueError(f'not a terminal gate verdict: {verdict!r}')

    try:
        os.unlink(opposite)
    except FileNotFoundError:
        pass
    temp_path = path + '.tmp'
    with open(temp_path, 'w', encoding='utf-8') as fh:
        fh.write(f'{verdict}\n{output_path}\n{first_quote}\n')
    os.replace(temp_path, path)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--start-file', default='data/forward_h12/start.json')
    ap.add_argument('--out-dir', default='data/forward_h12/gate')
    ap.add_argument('--now', default=None, help='ISO UTC override (testing)')
    ap.add_argument('--min-age', type=float, default=120.0)
    ap.add_argument('--long-days', type=float, default=30.0)
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--no-band', action='store_true',
                    help='skip the per-price-band settlement report')
    a = ap.parse_args(argv)
    start_file = os.path.join(ROOT, a.start_file)
    if not os.path.exists(start_file):
        print(f'no start file yet: {start_file}')
        return 0
    arms, pending = load_arms(start_file)
    now = a.now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    print('now', now, 'pending', pending)
    print('LIVE AUTHORITY: shadow_h12q200m3c500_8095 (queue1+sticky); '
          'the seven original arms are no-queue upper-bound controls.')
    os.makedirs(os.path.join(ROOT, a.out_dir), exist_ok=True)
    marker_dir = os.path.join(ROOT, a.out_dir)
    rc = 0
    for name, info in sorted(arms.items()):
        first = info.get('first_nonzero_quotes_utc')
        if not first:
            continue
        stages, age = stages_for(first, now, a.min_age, a.long_days)
        print(f'{name}: first={first} age={age:.2f}h due={stages or "none"}')
        for stage in stages:
            done_marker, fail_marker = marker_paths(marker_dir, name, stage)
            marker = terminal_marker(marker_dir, name, stage)
            if marker and not a.force:
                print(f'  {stage}: already evaluated ({marker})')
                continue
            unit_c = unit_c_for(name)
            cmd = gate_cmd(f'data/{name}', first, unit_c,
                           settle_lag_hours_for(name))
            print('  ', ' '.join(cmd))
            if not a.run:
                continue
            out = os.path.join(ROOT, a.out_dir, f'{name}_{stage}_{now.replace(":", "").replace("-", "")}.txt')
            with open(out, 'w', encoding='utf-8') as fh:
                p = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
            if p.returncode != 0:
                print(f'  {stage}: FAILED rc={p.returncode}; see {out}')
                rc = p.returncode or 1
                continue
            if not a.no_band:
                band_json = out.replace('.txt', '_bands.json')
                with open(out, 'a', encoding='utf-8') as fh:
                    fh.write('\n\n=== PRICE BAND REPORT ===\n')
                    bp = subprocess.run(band_cmd(f'data/{name}', first, band_json),
                                        cwd=ROOT, stdout=fh,
                                        stderr=subprocess.STDOUT)
                if bp.returncode != 0:
                    print(f'  {stage}: band report FAILED rc={bp.returncode}; see {out}')
                    rc = bp.returncode or 1
                    continue
            verdict = verdict_from_output(open(out, encoding='utf-8').read(), name, stage)
            if verdict == 'PASS':
                write_terminal_marker(marker_dir, name, stage, verdict, out, first)
                print(f'  {stage}: PASS; wrote {out}')
            elif verdict.startswith('FAIL:'):
                write_terminal_marker(marker_dir, name, stage, verdict, out, first)
                print(f'  {stage}: {verdict}; wrote {out}')
                rc = 1
            else:
                print(f'  {stage}: {verdict}; not marking terminal; see {out}')
                rc = 1
    return rc


if __name__ == '__main__':
    sys.exit(main())
