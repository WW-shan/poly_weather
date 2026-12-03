"""Small inter-process lock for append-only tape writers.

The collector supervises long-lived workers, but a supervisor crash must not
leave two writers appending to the same tape.  Each worker owns one advisory
lock for its whole lifetime; a second worker fails closed instead of
interleaving JSONL lines.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class WorkerLocked(RuntimeError):
    """Raised when another worker already owns the requested tape lock."""


def _utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


@contextmanager
def exclusive_worker_lock(path: str | Path,
                          label: str) -> Iterator[object]:
    """Hold an advisory writer lock and publish its owner for diagnostics."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = target.open('a+', encoding='utf-8')
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            handle.seek(0)
            owner = handle.read().strip() or 'unknown owner'
            raise WorkerLocked(
                f'{label} already running: {owner}') from exc
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps({
            'label': label,
            'pid': os.getpid(),
            'acquired_at_utc': _utc(),
        }, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
        yield handle
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


__all__ = ['WorkerLocked', 'exclusive_worker_lock']
