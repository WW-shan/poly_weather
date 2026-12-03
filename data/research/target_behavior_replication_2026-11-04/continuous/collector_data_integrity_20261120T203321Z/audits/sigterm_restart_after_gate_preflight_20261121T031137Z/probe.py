#!/usr/bin/env python3
"""Perform one real SIGTERM test against the launchd collector and record it."""
import csv
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent
DOMAIN = 'gui/501/com.polyweather.research-collector'
POLL = 0.10


def utc():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def run(args, timeout=10):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def launchd_pid():
    r = run(['launchctl', 'print', DOMAIN])
    m = re.search(r'^\s*pid = (\d+)\s*$', r.stdout, re.M)
    return int(m.group(1)) if m else None


def ps_rows():
    r = run(['ps', '-axo', 'pid=,ppid=,pgid=,state=,etime=,rss=,command='])
    rows = []
    for line in r.stdout.splitlines():
        parts = line.strip().split(None, 6)
        if len(parts) != 7:
            continue
        try:
            pid, ppid, pgid, rss = map(int, parts[:3] + [parts[5]])
        except ValueError:
            continue
        rows.append({
            'pid': pid, 'ppid': ppid, 'pgid': pgid, 'state': parts[3],
            'etime': parts[4], 'rss_kb': rss, 'command': parts[6],
        })
    return rows


def descendants(parent, rows):
    by_parent = {}
    for row in rows:
        by_parent.setdefault(row['ppid'], []).append(row)
    out = []
    stack = list(by_parent.get(parent, []))
    while stack:
        row = stack.pop()
        out.append(row)
        stack.extend(by_parent.get(row['pid'], []))
    return out


def alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def snapshot(parent):
    rows = ps_rows()
    child_rows = descendants(parent, rows) if parent else []
    return {
        'utc': utc(),
        'launchd_pid': launchd_pid(),
        'parent_alive': alive(parent),
        'children': child_rows,
        'parent_row': next((r for r in rows if r['pid'] == parent), None),
    }


def collector_parents(rows):
    """Return live launchd collector parents, excluding this probe."""
    return [r for r in rows
            if 'scripts/research_collector.py run' in r.get('command', '')
            and r.get('ppid') == 1]

# Preflight: require a single launchd-owned collector tree and no duplicate parent.
first = launchd_pid()
if not first:
    raise SystemExit('no launchd collector pid')
pre = snapshot(first)
pre['paths'] = {
    p: str((Path('/Users/ww/Project/poly_weather') / p).resolve())
    for p in ['data/lake/STATE.json', 'data/lake/l2_status.json',
              'data/lake/COLLECTOR.lock', 'data/lake/HEARTBEAT']
}
(OUT / 'pre.json').write_text(json.dumps(pre, indent=2, sort_keys=True) + '\n')
rows = []
started = time.monotonic()
try:
    os.kill(first, signal.SIGTERM)
    sent = True
    send_error = None
except OSError as exc:
    sent = False
    send_error = f'{type(exc).__name__}: {exc}'

parent_exit_at = None
new_pid = None
last = None
while time.monotonic() - started < 45:
    now = time.monotonic()
    current = launchd_pid()
    parent_alive = alive(first)
    old_children = [c for c in pre['children'] if alive(c['pid'])]
    row = {
        'utc': utc(),
        'elapsed_s': round(now - started, 3),
        'launchd_pid': current,
        'old_parent_alive': parent_alive,
        'old_children_alive': len(old_children),
        'old_children_pids': ' '.join(str(c['pid']) for c in old_children),
    }
    rows.append(row)
    if not parent_alive and parent_exit_at is None:
        parent_exit_at = now - started
    if current and current != first:
        new_pid = current
    if new_pid and not parent_alive and not old_children:
        break
    if new_pid and parent_exit_at is not None and now - parent_exit_at >= 2:
        # One final reconciliation sample before stopping.
        last = snapshot(current)
    time.sleep(POLL)

final = snapshot(launchd_pid())
settle_deadline = time.monotonic() + 10.0
while time.monotonic() < settle_deadline:
    final = snapshot(launchd_pid())
    old_children = [c for c in pre['children'] if alive(c['pid'])]
    if (new_pid and final['launchd_pid'] == new_pid
            and final['parent_alive'] and len(final['children']) >= 3
            and not old_children):
        break
    time.sleep(POLL)

final_parents = collector_parents(ps_rows())
old_children_remaining = [c for c in pre['children'] if alive(c['pid'])]
single_family = (
    new_pid is not None
    and final['launchd_pid'] == new_pid
    and final['parent_alive']
    and len(final_parents) == 1
    and final_parents[0]['pid'] == new_pid
    and not old_children_remaining
)
result = {
    'schema': 'collector_sigterm_probe_v1',
    'started_at_utc': rows[0]['utc'] if rows else utc(),
    'sent': sent,
    'send_error': send_error,
    'old_parent_pid': first,
    'parent_exit_seconds': round(parent_exit_at, 3) if parent_exit_at is not None else None,
    'new_parent_pid': new_pid,
    'new_parent_alive': alive(new_pid),
    'old_children_remaining': old_children_remaining,
    'post': final,
    'timeline_rows': len(rows),
    'current_collector_parents': final_parents,
    'new_children_started': len(final['children']),
    'launchd_single_family': single_family,
    'verdict': 'PASS' if sent and parent_exit_at is not None and single_family else 'FAIL',
}
with (OUT / 'timeline.csv').open('w', newline='', encoding='utf-8') as fh:
    writer = csv.DictWriter(fh, fieldnames=rows[0].keys() if rows else ['utc'])
    writer.writeheader()
    writer.writerows(rows)
(OUT / 'summary.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps(result, indent=2, sort_keys=True))
