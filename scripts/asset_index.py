#!/usr/bin/env python3
"""Compact token -> (condition, leg) index shared by shadow processes.

The old asset_map() parsed the 447MB universe_hist.jsonl into Python dicts in
every process.  A cold shadow arm spent >6 minutes and several GB before its
first cycle.  This module builds a small SQLite index once; each arm then does
indexed lookups with a small hot cache.

Build manually:
  python3 scripts/asset_index.py --build
"""
import argparse
import fcntl
import json
import os
import sqlite3
import time

import pmlib

DEFAULT_PATH = 'data/tape/asset_index.sqlite'
DEFAULT_INPUTS = (
    'data/tape/universe.json',
    'data/tape/universe_hist.jsonl',
    'data/tape/universe_old.json',
    'data/tape/nonweather_universe.json',
)


def _create(conn):
    conn.execute(
        'CREATE TABLE IF NOT EXISTS tokens ('
        'token TEXT PRIMARY KEY, cond TEXT NOT NULL, leg TEXT NOT NULL) WITHOUT ROWID')
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')


def _write_lock(path):
    lock_path = path + '.write.lock'
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    lf = open(lock_path, 'w')
    fcntl.flock(lf, fcntl.LOCK_EX)
    return lf


def _integrity_ok(path):
    if not os.path.exists(path):
        return False
    try:
        conn = sqlite3.connect(f'file:{os.path.abspath(path)}?mode=ro', uri=True,
                               timeout=10)
        try:
            row = conn.execute('PRAGMA quick_check').fetchone()
            return bool(row and row[0] == 'ok')
        finally:
            conn.close()
    except Exception:
        return False


class AssetIndex:
    """Small dict-like lookup backed by SQLite; .get() is the shadow contract."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=60)
        self.conn.execute('PRAGMA busy_timeout=60000')
        try:
            self.conn.execute('SELECT 1 FROM tokens LIMIT 1').fetchone()
        except sqlite3.OperationalError:
            _create(self.conn)
        self.cache = {}

    def get(self, token, default=None):
        key = str(token)
        if key in self.cache:
            return self.cache[key]
        row = self.conn.execute(
            'SELECT cond, leg FROM tokens WHERE token=?', (key,)).fetchone()
        val = (row[0], row[1]) if row else default
        if row:
            self.cache[key] = val
        return val

    def update_rows(self, rows):
        vals = _row_values(rows)
        if not vals:
            return 0
        lock = _write_lock(self.path)
        try:
            inserted = _insert_rows(self.conn, vals)
            for token, _cond, _leg in vals:
                self.cache.pop(token, None)
        finally:
            lock.close()
        return inserted

    def count(self):
        return self.conn.execute('SELECT COUNT(*) FROM tokens').fetchone()[0]

    def close(self):
        self.conn.close()


def _iter_rows(path):
    if not os.path.exists(path):
        return
    if path.endswith('.jsonl'):
        for lineno, d in pmlib.iter_jsonl(path, strict=True,
                                          require_object=True):
            rows = d.get('rows')
            if not isinstance(rows, list):
                raise ValueError(f'{path}:{lineno}: universe rows is not a list')
            for r in rows:
                if not isinstance(r, dict):
                    raise ValueError(f'{path}:{lineno}: universe row is not an object')
                yield r
    else:
        try:
            d = pmlib.load_json_strict(path)
        except Exception as exc:
            raise ValueError(f'{path}: unreadable universe file') from exc
        rows = d.get('rows') if isinstance(d, dict) else d
        if not isinstance(rows, list):
            raise ValueError(f'{path}: universe root is not a list')
        for r in rows:
            if not isinstance(r, dict):
                raise ValueError(f'{path}: universe row is not an object')
            yield r


def _row_values(rows):
    vals = []
    for r in rows or ():
        if not isinstance(r, dict):
            raise ValueError('universe row is not an object')
        c = r.get('conditionId')
        if not c:
            continue
        c = str(c)
        for leg in ('yes', 'no'):
            token = str(r.get(leg) or '')
            if not token:
                continue
            vals.append((token, c, leg))
    return vals


def _insert_rows(conn, vals):
    """Insert token mappings, refusing any silent remap.

    ``INSERT OR IGNORE`` used to keep whichever condition/leg reached the
    index first.  A later universe refresh that mapped the same token to a
    different condition was therefore invisible, and fill attribution could
    remain wrong forever.  Validate both within-batch and against the existing
    table, then insert only exact duplicates are ignored.
    """
    incoming = {}
    for token, cond, leg in vals:
        mapping = (cond, leg)
        previous = incoming.get(token)
        if previous is not None and previous != mapping:
            raise ValueError(
                f'asset token {token!r} maps to both {previous} and {mapping}')
        incoming[token] = mapping

    tokens = list(incoming)
    existing = {}
    for start in range(0, len(tokens), 900):
        chunk = tokens[start:start + 900]
        marks = ','.join('?' for _ in chunk)
        for token, cond, leg in conn.execute(
                f'SELECT token,cond,leg FROM tokens WHERE token IN ({marks})',
                chunk):
            existing[token] = (cond, leg)
    for token, mapping in incoming.items():
        previous = existing.get(token)
        if previous is not None and previous != mapping:
            raise ValueError(
                f'asset token {token!r} already maps to {previous}; '
                f'refusing conflicting mapping {mapping}')

    before = conn.total_changes
    conn.executemany(
        'INSERT OR IGNORE INTO tokens(token,cond,leg) VALUES (?,?,?)', vals)
    conn.commit()
    return conn.total_changes - before


def build_asset_index(path=DEFAULT_PATH, inputs=DEFAULT_INPUTS, force=False):
    inputs = [p for p in inputs if os.path.exists(p)]
    if not force and _integrity_ok(path):
        return path
    tmp = path + '.tmp'
    for p in (tmp, tmp + '-wal', tmp + '-shm'):
        try:
            os.remove(p)
        except OSError:
            pass
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(tmp)
    try:
        _create(conn)
        batch = []
        n = 0
        for p in inputs:
            for r in _iter_rows(p):
                batch.extend(_row_values([r]))
                if len(batch) >= 10000:
                    n += _insert_rows(conn, batch)
                    batch = []
        if batch:
            n += _insert_rows(conn, batch)
    except Exception:
        conn.close()
        for p in (tmp, tmp + '-wal', tmp + '-shm'):
            try:
                os.remove(p)
            except OSError:
                pass
        raise
    conn.close()
    # A closed builder should have checkpointed WAL into the main file.  Remove
    # empty sidecars before the atomic rename so a restart cannot pair a fresh
    # database with a stale WAL from the previous inode.
    for p in (tmp + '-wal', tmp + '-shm'):
        try:
            os.remove(p)
        except OSError:
            pass
    # --force is a maintenance operation; callers must stop all shadow arms
    # first.  Drop the old inode's sidecars so the next open cannot attach them
    # to the freshly replaced database.
    for p in (path + '-wal', path + '-shm'):
        try:
            os.remove(p)
        except OSError:
            pass
    os.replace(tmp, path)
    return path


def ensure_asset_index(path=DEFAULT_PATH, inputs=DEFAULT_INPUTS):
    """Build under an exclusive lock so simultaneous arm starts cannot race."""
    lock_path = path + '.lock'
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(lock_path, 'w') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        if not os.path.exists(path):
            build_asset_index(path, inputs, force=True)
        elif not _integrity_ok(path):
            raise RuntimeError(
                f'asset index is corrupt: {path}; stop all shadows, run '
                f'python3 scripts/asset_index.py --build --force, then restart')
    return path


def open_index(path=DEFAULT_PATH, inputs=DEFAULT_INPUTS):
    ensure_asset_index(path, inputs)
    return AssetIndex(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--path', default=DEFAULT_PATH)
    a = ap.parse_args()
    if a.build:
        t0 = time.time()
        p = build_asset_index(a.path, DEFAULT_INPUTS, force=a.force)
        idx = AssetIndex(p)
        print(f'built {p}: {idx.count():,} tokens in {time.time()-t0:.1f}s')


if __name__ == '__main__':
    main()
