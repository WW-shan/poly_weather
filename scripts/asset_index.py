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


class AssetIndex:
    """Small dict-like lookup backed by SQLite; .get() is the shadow contract."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=30)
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
        vals = []
        for r in rows or ():
            c = r.get('conditionId')
            if not c:
                continue
            if r.get('yes'):
                vals.append((str(r['yes']), c, 'yes'))
            if r.get('no'):
                vals.append((str(r['no']), c, 'no'))
        if not vals:
            return 0
        self.conn.executemany(
            'INSERT OR IGNORE INTO tokens(token,cond,leg) VALUES (?,?,?)', vals)
        self.conn.commit()
        return len(vals)

    def count(self):
        return self.conn.execute('SELECT COUNT(*) FROM tokens').fetchone()[0]

    def close(self):
        self.conn.close()


def _iter_rows(path):
    if not os.path.exists(path):
        return
    if path.endswith('.jsonl'):
        for line in open(path, errors='ignore'):
            try:
                d = json.loads(line)
            except Exception:
                continue
            for r in d.get('rows') or ():
                yield r
    else:
        try:
            d = json.load(open(path))
        except Exception:
            return
        rows = d.get('rows') if isinstance(d, dict) else d
        for r in rows or ():
            yield r


def build_asset_index(path=DEFAULT_PATH, inputs=DEFAULT_INPUTS, force=False):
    inputs = [p for p in inputs if os.path.exists(p)]
    newest = max((os.path.getmtime(p) for p in inputs), default=0)
    if not force and os.path.exists(path) and os.path.getmtime(path) >= newest:
        return path
    tmp = path + '.tmp'
    try:
        os.remove(tmp)
    except OSError:
        pass
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(tmp)
    _create(conn)
    batch = []
    n = 0
    for p in inputs:
        for r in _iter_rows(p):
            c = r.get('conditionId')
            if not c:
                continue
            if r.get('yes'):
                batch.append((str(r['yes']), c, 'yes'))
            if r.get('no'):
                batch.append((str(r['no']), c, 'no'))
            if len(batch) >= 10000:
                conn.executemany(
                    'INSERT OR IGNORE INTO tokens(token,cond,leg) VALUES (?,?,?)',
                    batch)
                n += len(batch)
                batch = []
    if batch:
        conn.executemany(
            'INSERT OR IGNORE INTO tokens(token,cond,leg) VALUES (?,?,?)', batch)
        n += len(batch)
    conn.commit()
    conn.close()
    os.replace(tmp, path)
    return path


def ensure_asset_index(path=DEFAULT_PATH, inputs=DEFAULT_INPUTS):
    """Build under an exclusive lock so simultaneous arm starts cannot race."""
    lock_path = path + '.lock'
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(lock_path, 'w') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        build_asset_index(path, inputs, force=False)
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
