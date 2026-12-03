#!/usr/bin/env python3
"""Observe the live collector tree without changing its state.

This is intentionally a read-only sampler.  It follows the launchd PID rather
than assuming the observed PID remains valid across a clean restart.
"""
import csv
import datetime as dt
import json
import re
import statistics
import subprocess
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent
DOMAIN = 'gui/501/com.polyweather.research-collector'
DURATION = 15 * 60
INTERVAL = 10
CSV_PATH = OUT / 'samples.csv'
SUMMARY_PATH = OUT / 'summary.json'


def run(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=20)


def utc_now():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def launchd_pid():
    r = run(['launchctl', 'print', DOMAIN])
    m = re.search(r'^\s*pid = (\d+)\s*$', r.stdout, re.M)
    return int(m.group(1)) if m else None


def processes():
    r = run(['ps', '-axo', 'pid=,ppid=,rss=,command='])
    rows = []
    for line in r.stdout.splitlines():
        parts = line.strip().split(None, 3)
        if len(parts) != 4:
            continue
        try:
            pid, ppid, rss = map(int, parts[:3])
        except ValueError:
            continue
        rows.append((pid, ppid, rss, parts[3]))
    return rows


def descendants(parent, rows):
    by_parent = {}
    for row in rows:
        by_parent.setdefault(row[1], []).append(row)
    out = []
    stack = list(by_parent.get(parent, []))
    while stack:
        row = stack.pop()
        out.append(row)
        stack.extend(by_parent.get(row[0], []))
    return out


def classify(command):
    if '/scripts/clob_l2_recorder.py' in command:
        return 'l2'
    if '/scripts/recorder.py' in command:
        return 'recorder'
    if '/scripts/sweeper.py' in command:
        return 'sweeper'
    if '/scripts/fetch_resolution_times.py' in command:
        return 'resolution'
    if '/scripts/weather.py' in command:
        return 'weather'
    if '/scripts/research_collector.py sync-wallet' in command:
        return 'wallet'
    return 'other'


def thread_count(pid):
    if not pid:
        return 0
    r = run(['ps', '-M', '-p', str(pid)])
    return max(0, len(r.stdout.splitlines()) - 1)


def free_pct():
    r = run(['memory_pressure'])
    m = re.search(r'System-wide memory free percentage:\s*(\d+)%', r.stdout)
    return int(m.group(1)) if m else ''


def swap_mb():
    r = run(['sysctl', '-n', 'vm.swapusage'])
    m = re.search(r'used = ([\d.]+)M', r.stdout)
    return float(m.group(1)) if m else ''


def footprint_mb(pid):
    if not pid:
        return None
    r = run(['footprint', str(pid)])
    values = {}
    for key, pattern in (
            ('phys_footprint_mb', r'phys_footprint:\s*([0-9.]+)\s*MB'),
            ('phys_footprint_peak_mb', r'phys_footprint_peak:\s*([0-9.]+)\s*MB')):
        m = re.search(pattern, r.stdout)
        if m:
            values[key] = float(m.group(1))
    return values or None


def read_l2_status():
    try:
        value = json.loads(Path('data/lake/l2_status.json').read_text())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


fields = [
    'utc', 'parent_pid', 'parent_rss_kb', 'parent_threads',
    'recorder_pid', 'recorder_rss_kb', 'recorder_threads',
    'sweeper_pid', 'sweeper_rss_kb', 'sweeper_threads',
    'l2_pid', 'l2_rss_kb', 'l2_threads',
    'resolution_pid', 'resolution_rss_kb',
    'weather_pid', 'weather_rss_kb', 'wallet_rss_kb',
    'child_count', 'descendant_rss_sum_kb', 'tree_rss_sum_kb',
    'free_pct', 'swap_used_mb',
    'l2_status', 'l2_ready_tokens', 'l2_registered_tokens',
    'l2_pending_total', 'l2_buffer_drops',
]
with CSV_PATH.open('w', newline='', encoding='utf-8') as fh:
    writer = csv.DictWriter(fh, fieldnames=fields)
    writer.writeheader()

observed_parents = []
parent_footprints = {}
samples = []
started = time.monotonic()
while time.monotonic() - started < DURATION:
    now = utc_now()
    ppid = launchd_pid()
    if ppid and ppid not in observed_parents:
        observed_parents.append(ppid)
        parent_footprints[str(ppid)] = footprint_mb(ppid)
    rows = processes()
    by_pid = {pid: (parent, rss, command) for pid, parent, rss, command in rows}
    tree = descendants(ppid, rows) if ppid else []
    grouped = {}
    for pid, parent, rss, command in tree:
        grouped.setdefault(classify(command), []).append((pid, rss))
    def one(kind):
        values = grouped.get(kind, [])
        return values[0] if values else (None, 0)
    recorder_pid, recorder_rss = one('recorder')
    sweeper_pid, sweeper_rss = one('sweeper')
    l2_pid, l2_rss = one('l2')
    resolution_pid, resolution_rss = one('resolution')
    weather_pid, weather_rss = one('weather')
    wallet_rss = sum(rss for _pid, rss in grouped.get('wallet', []))
    child_rss = sum(rss for _pid, _p, rss, _cmd in tree)
    parent_rss = by_pid.get(ppid, (None, 0, ''))[1] if ppid else 0
    l2_status = read_l2_status()
    cache = l2_status.get('cache_stats') if isinstance(l2_status.get('cache_stats'), dict) else {}
    row = {
        'utc': now,
        'parent_pid': ppid or '',
        'parent_rss_kb': parent_rss,
        'parent_threads': thread_count(ppid),
        'recorder_pid': recorder_pid or '',
        'recorder_rss_kb': recorder_rss,
        'recorder_threads': thread_count(recorder_pid),
        'sweeper_pid': sweeper_pid or '',
        'sweeper_rss_kb': sweeper_rss,
        'sweeper_threads': thread_count(sweeper_pid),
        'l2_pid': l2_pid or '',
        'l2_rss_kb': l2_rss,
        'l2_threads': thread_count(l2_pid),
        'resolution_pid': resolution_pid or '',
        'resolution_rss_kb': resolution_rss,
        'weather_pid': weather_pid or '',
        'weather_rss_kb': weather_rss,
        'wallet_rss_kb': wallet_rss,
        'child_count': len(tree),
        'descendant_rss_sum_kb': child_rss,
        'tree_rss_sum_kb': parent_rss + child_rss,
        'free_pct': free_pct(),
        'swap_used_mb': swap_mb(),
        'l2_status': l2_status.get('status', ''),
        'l2_ready_tokens': l2_status.get('ready_tokens', ''),
        'l2_registered_tokens': l2_status.get('registered_tokens', ''),
        'l2_pending_total': cache.get('buffer_pending_total', ''),
        'l2_buffer_drops': cache.get('buffer_drops', ''),
    }
    with CSV_PATH.open('a', newline='', encoding='utf-8') as fh:
        csv.DictWriter(fh, fieldnames=fields).writerow(row)
    samples.append(row)
    time.sleep(max(1, INTERVAL))

# Final observations are made even when the parent changes during the soak.
final_parent = launchd_pid()
if final_parent:
    parent_footprints[str(final_parent)] = footprint_mb(final_parent)
numeric_cols = [
    'parent_rss_kb', 'recorder_rss_kb', 'sweeper_rss_kb', 'l2_rss_kb',
    'resolution_rss_kb', 'tree_rss_sum_kb', 'free_pct', 'swap_used_mb',
    'l2_pending_total', 'l2_buffer_drops',
]
summary = {
    'schema': 'collector_memory_soak_v2',
    'generated_at_utc': utc_now(),
    'duration_seconds': round(time.monotonic() - started, 1),
    'interval_seconds': INTERVAL,
    'sample_count': len(samples),
    'observed_parent_pids': observed_parents,
    'parent_footprint': parent_footprints,
    'pid_changes': {
        'parent': sorted({str(row['parent_pid']) for row in samples if row['parent_pid']}),
        'recorder': sorted({str(row['recorder_pid']) for row in samples if row['recorder_pid']}),
        'sweeper': sorted({str(row['sweeper_pid']) for row in samples if row['sweeper_pid']}),
        'l2': sorted({str(row['l2_pid']) for row in samples if row['l2_pid']}),
        'resolution': sorted({str(row['resolution_pid']) for row in samples if row['resolution_pid']}),
    },
    'metrics': {},
    'l2_last': read_l2_status(),
    'verdict': 'observed; no unbounded-growth conclusion until deltas are reviewed',
}
for col in numeric_cols:
    vals = []
    for row in samples:
        try:
            vals.append(float(row[col]))
        except (TypeError, ValueError):
            pass
    if vals:
        summary['metrics'][col] = {
            'first': vals[0], 'last': vals[-1], 'min': min(vals),
            'max': max(vals), 'median': statistics.median(vals),
        }
SUMMARY_PATH.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
