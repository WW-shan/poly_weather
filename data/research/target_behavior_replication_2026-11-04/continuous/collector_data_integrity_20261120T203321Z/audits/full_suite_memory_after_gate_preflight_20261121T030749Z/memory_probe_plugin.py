"""Record pytest process max RSS after each test without changing test behavior."""
from __future__ import annotations

import os
import resource
import subprocess

OUT = os.path.join(os.path.dirname(__file__), 'per_test_maxrss.csv')
_fh = open(OUT, 'w', encoding='utf-8', buffering=1)
_fh.write('nodeid,maxrss_kb,delta_kb,current_rss_kb\n')
_last = 0


def _current_rss_kb() -> int | None:
    try:
        value = subprocess.check_output(
            ['ps', '-o', 'rss=', '-p', str(os.getpid())], text=True,
            timeout=2).strip()
        return int(value.splitlines()[0])
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        return None


def pytest_runtest_logreport(report):
    global _last
    if report.when != 'teardown':
        return
    maxrss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    delta = maxrss - _last
    if delta >= 65_536 or report.failed:
        current = _current_rss_kb()
        _fh.write('{},{},{},{}\n'.format(report.nodeid, maxrss, delta, current or ''))
    _last = maxrss


def pytest_sessionfinish(session, exitstatus):
    _fh.close()
