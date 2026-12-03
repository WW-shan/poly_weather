#!/usr/bin/env python3
import datetime as dt
import re
import subprocess
import time
from pathlib import Path

OUT = Path('/tmp/poly_weather_memory_soak_20261121.csv')
DOMAIN = 'gui/501/com.polyweather.research-collector'
DURATION = 60 * 60
INTERVAL = 10


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=15)


def parent_pid():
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


def classify(cmd):
    if '/scripts/clob_l2_recorder.py' in cmd:
        return 'l2'
    if '/scripts/recorder.py' in cmd:
        return 'recorder'
    if '/scripts/sweeper.py' in cmd:
        return 'sweeper'
    if '/scripts/fetch_resolution_times.py' in cmd:
        return 'resolution'
    if '/scripts/weather.py' in cmd:
        return 'weather'
    if '/scripts/research_collector.py sync-wallet' in cmd:
        return 'wallet'
    return 'other'


header = [
    'utc', 'parent_pid', 'parent_rss_kb', 'recorder_pid', 'recorder_rss_kb',
    'recorder_threads', 'sweeper_pid', 'sweeper_rss_kb', 'l2_pid', 'l2_rss_kb',
    'resolution_pid', 'resolution_rss_kb', 'weather_pid', 'weather_rss_kb',
    'wallet_rss_kb', 'child_count', 'child_rss_sum_kb', 'task_rss_sum_kb',
    'free_pct', 'swap_used_mb'
]
OUT.write_text(','.join(header) + '\n')
end = time.monotonic() + DURATION
while time.monotonic() < end:
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    ppid = parent_pid()
    rows = processes()
    by_pid = {pid: (parent, rss, cmd) for pid, parent, rss, cmd in rows}
    parent_rss = by_pid.get(ppid, (None, 0, ''))[1] if ppid else 0
    children = [(pid, rss, cmd) for pid, parent, rss, cmd in rows if parent == ppid]
    grouped = {}
    for pid, rss, cmd in children:
        grouped.setdefault(classify(cmd), []).append((pid, rss))
    def get(kind):
        vals = grouped.get(kind, [])
        return vals[0] if vals else (None, 0)
    recorder_pid, recorder_rss = get('recorder')
    sweeper_pid, sweeper_rss = get('sweeper')
    l2_pid, l2_rss = get('l2')
    resolution_pid, resolution_rss = get('resolution')
    weather_pid, weather_rss = get('weather')
    wallet_rss = sum(rss for _pid, rss in grouped.get('wallet', []))
    task_kinds = {'resolution', 'weather', 'wallet', 'other'}
    task_rss = sum(rss for kind, vals in grouped.items() if kind in task_kinds for _pid, rss in vals)
    values = [
        now, ppid or '', parent_rss, recorder_pid or '', recorder_rss,
        thread_count(recorder_pid), sweeper_pid or '', sweeper_rss,
        l2_pid or '', l2_rss, resolution_pid or '', resolution_rss,
        weather_pid or '', weather_rss, wallet_rss, len(children),
        sum(rss for _pid, rss, _cmd in children), task_rss,
        free_pct(), swap_mb(),
    ]
    with OUT.open('a') as fh:
        fh.write(','.join(str(v) for v in values) + '\n')
    time.sleep(INTERVAL)
