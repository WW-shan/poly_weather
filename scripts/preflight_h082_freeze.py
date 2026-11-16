#!/usr/bin/env python3
"""Check H-082 amendment-2 code hashes before the one-use evaluator run."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def check(prereg_path: Path, repo_root: Path) -> dict:
    doc = json.loads(prereg_path.read_text(encoding='utf-8'))
    frozen = doc.get('frozen_code') or {}
    rows = []
    for name, item in sorted(frozen.items()):
        path = repo_root / str(item.get('path') or '')
        expected = str(item.get('sha256') or '').lower()
        actual = sha256_file(path) if path.is_file() else None
        rows.append({
            'name': name,
            'path': str(item.get('path') or ''),
            'expected_sha256': expected,
            'actual_sha256': actual,
            'match': bool(actual and expected and actual == expected),
        })
    prereg_expected = prereg_path.with_name('PREREG_SHA256')
    prereg_match = None
    if prereg_expected.is_file():
        expected = prereg_expected.read_text(encoding='utf-8').strip().lower()
        prereg_match = expected == sha256_file(prereg_path)
    return {
        'schema': 'poly_weather.h082.code_freeze_preflight.v1',
        'prereg_path': str(prereg_path),
        'prereg_sha256': sha256_file(prereg_path),
        'prereg_sidecar_match': prereg_match,
        'files': rows,
        'all_match': bool(rows) and all(row['match'] for row in rows)
        and prereg_match is not False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prereg', required=True)
    parser.add_argument('--repo-root', default='.')
    args = parser.parse_args(argv)
    result = check(Path(args.prereg), Path(args.repo_root))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['all_match'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
