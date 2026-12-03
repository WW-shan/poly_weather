#!/usr/bin/env python3
"""Build a deterministic, additive SHA-256 snapshot of research files.

The manifest is an integrity record, not a truth or profitability claim.  A
previous archive can be supplied so unchanged byte-size/mtime pairs reuse the
old hash; new or changed files are hashed from disk.  Large local evidence is
excluded unless explicitly requested.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
from pathlib import Path
from typing import Iterable

DEFAULT_MAX_BYTES = 5 * 1024 * 1024
HASH_CHUNK = 1024 * 1024
COLUMNS = ('path', 'bytes', 'mtime_ns', 'mtime_utc', 'sha256', 'reused')


def utc_mtime(mtime_ns: int) -> str:
    return dt.datetime.fromtimestamp(
        mtime_ns / 1_000_000_000, tz=dt.timezone.utc
    ).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(HASH_CHUNK), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_previous(path: str | Path) -> dict[str, dict[str, object]]:
    """Load old archive rows, failing closed on duplicate or unsafe paths."""
    out: dict[str, dict[str, object]] = {}
    with Path(path).open(encoding='utf-8') as handle:
        header = handle.readline().rstrip('\n').split('\t')
        needed = ('path', 'bytes', 'mtime_ns', 'mtime_utc', 'sha256')
        positions = {name: header.index(name) for name in needed if name in header}
        if len(positions) != len(needed):
            raise ValueError('previous manifest is missing required columns')
        for lineno, line in enumerate(handle, 2):
            if not line.strip():
                continue
            fields = line.rstrip('\n').split('\t')
            relative = fields[positions['path']]
            candidate = Path(relative)
            if candidate.is_absolute() or '..' in candidate.parts:
                raise ValueError(f'unsafe previous path at line {lineno}: {relative!r}')
            if relative in out:
                raise ValueError(f'duplicate previous path at line {lineno}: {relative!r}')
            try:
                size = int(fields[positions['bytes']])
            except (IndexError, TypeError, ValueError) as exc:
                raise ValueError(f'invalid previous size at line {lineno}') from exc
            try:
                mtime_ns = int(fields[positions['mtime_ns']])
            except (IndexError, TypeError, ValueError) as exc:
                raise ValueError(f'invalid previous mtime_ns at line {lineno}') from exc
            out[relative] = {
                'bytes': size,
                'mtime_ns': mtime_ns,
                'mtime_utc': fields[positions['mtime_utc']],
                'sha256': fields[positions['sha256']].strip().lower(),
            }
    return out


def _relative_files(root: Path) -> Iterable[tuple[str, Path]]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.is_symlink() or not path.is_file():
                continue
            yield path.relative_to(root).as_posix(), path


def excluded_large(
    root: str | Path, *, max_bytes: int = DEFAULT_MAX_BYTES
) -> list[str]:
    root = Path(root)
    return [
        relative for relative, path in _relative_files(root)
        if path.stat().st_size > int(max_bytes)
    ]


def build_manifest(
    root: str | Path,
    *,
    previous: str | Path | None = None,
    include_large: bool = False,
    max_bytes: int = DEFAULT_MAX_BYTES,
    exclude_paths: Iterable[str | Path] = (),
    path_prefix: str = '',
    extra_files: Iterable[str | Path] = (),
) -> list[dict[str, object]]:
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f'manifest root is not a directory: {root}')
    prior = load_previous(previous) if previous is not None else {}
    excluded = {
        Path(item).resolve() for item in exclude_paths
    }
    prefix = str(path_prefix).strip('/')
    root_resolved = root.resolve()
    candidates: dict[str, Path] = {}
    for relative, path in _relative_files(root):
        manifest_path = f'{prefix}/{relative}' if prefix else relative
        candidates[manifest_path] = path
    cwd = Path.cwd().resolve()
    for item in extra_files:
        path = Path(item).resolve()
        if path in excluded or not path.is_file() or path.is_symlink():
            continue
        try:
            manifest_path = path.relative_to(root_resolved).as_posix()
            if prefix:
                manifest_path = f'{prefix}/{manifest_path}'
        except ValueError:
            try:
                manifest_path = path.relative_to(cwd).as_posix()
            except ValueError:
                raise ValueError(f'extra file is outside root and cwd: {path}')
        candidates[manifest_path] = path

    rows: list[dict[str, object]] = []
    for manifest_path, path in candidates.items():
        if path.resolve() in excluded:
            continue
        stat = path.stat()
        if not include_large and stat.st_size > int(max_bytes):
            continue
        mtime = utc_mtime(stat.st_mtime_ns)
        old = prior.get(manifest_path)
        reused = bool(
            old is not None
            and old.get('bytes') == stat.st_size
            and old.get('mtime_ns') == stat.st_mtime_ns
            and old.get('mtime_utc') == mtime
            and isinstance(old.get('sha256'), str)
            and len(str(old['sha256'])) == 64
        )
        digest = str(old['sha256']) if reused else sha256_file(path)
        rows.append({
            'path': manifest_path,
            'bytes': stat.st_size,
            'mtime_ns': stat.st_mtime_ns,
            'mtime_utc': mtime,
            'sha256': digest,
            'reused': reused,
        })
    rows.sort(key=lambda row: str(row['path']))
    return rows


def verify_manifest(path: str | Path, root: str | Path, *,
                    verify_hashes: bool = True) -> dict[str, object]:
    """Verify a manifest against the current tree and return explicit mismatches."""
    prior = load_previous(path)
    root = Path(root)
    out = {
        'rows': len(prior), 'verify_hashes': bool(verify_hashes),
        'missing': [], 'size_mismatch': [], 'mtime_mismatch': [],
        'hash_mismatch': [],
    }
    for relative, expected in prior.items():
        candidate = root / relative
        if not candidate.is_file():
            out['missing'].append(relative)
            continue
        stat = candidate.stat()
        if stat.st_size != int(expected['bytes']):
            out['size_mismatch'].append(relative)
        if stat.st_mtime_ns != int(expected['mtime_ns']):
            out['mtime_mismatch'].append(relative)
        if verify_hashes and sha256_file(candidate) != str(expected['sha256']):
            out['hash_mismatch'].append(relative)
    return out


def write_manifest(rows: Iterable[dict[str, object]], output: str | Path) -> None:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8', newline='') as handle:
        handle.write('\t'.join(COLUMNS) + '\n')
        for row in rows:
            handle.write('\t'.join([
                str(row['path']), str(row['bytes']), str(row['mtime_ns']),
                str(row['mtime_utc']), str(row['sha256']),
                'true' if row['reused'] else 'false',
            ]) + '\n')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True)
    parser.add_argument('--previous')
    parser.add_argument('--output', required=True)
    parser.add_argument('--include-large', action='store_true')
    parser.add_argument('--max-bytes', type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument('--path-prefix', default='')
    parser.add_argument('--include-file', action='append', default=[])
    args = parser.parse_args()
    rows = build_manifest(
        args.root, previous=args.previous, include_large=args.include_large,
        max_bytes=args.max_bytes, exclude_paths=[args.output],
        path_prefix=args.path_prefix, extra_files=args.include_file,
    )
    write_manifest(rows, args.output)
    reused = sum(bool(row['reused']) for row in rows)
    print(f'wrote {len(rows):,} rows ({reused:,} reused hashes) to {args.output}')


if __name__ == '__main__':
    main()
