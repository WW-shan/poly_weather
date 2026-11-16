#!/usr/bin/env python3
"""Resume the frozen H-073 observer with one explicitly amended input hash.

The original observer remains byte-for-byte frozen.  This wrapper imports it,
replaces only its input-admission validator, and records the one transport fix
that was made after launch.  It does not alter observation logic or windows.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import observer

BASE = Path(__file__).resolve().parent
AMENDMENT_PATH = BASE / 'PREREG_AMENDMENT_3.json'
ALLOWED_REPLACEMENTS = {'fetch_activity_window'}


def _sha(path: Path) -> str:
    return observer.sha(path)


def check_inputs(prereg: dict[str, Any], *, root: Path,
                 amendment: dict[str, Any],
                 sha_fn: Callable[[Path], str] = _sha) -> None:
    """Validate every frozen input, allowing only the amended fetcher swap."""
    changes = amendment.get('changes') or {}
    replacements = changes.get('input_replacements') or {}
    unsupported = set(replacements) - ALLOWED_REPLACEMENTS
    if unsupported:
        raise RuntimeError(f'unsupported input replacement: {sorted(unsupported)}')

    for name, item in (prereg.get('inputs') or {}).items():
        path = Path(str(item.get('path') or ''))
        if not path.is_absolute():
            path = Path(root) / path
        expected = str(item.get('sha256') or '').lower()
        replacement = replacements.get(name)
        if replacement is not None:
            old = str(replacement.get('old_sha256') or '').lower()
            if expected != old:
                raise RuntimeError(f'input replacement old hash mismatch: {path}')
            expected = str(replacement.get('new_sha256') or '').lower()
        if not path.is_file() or not expected or sha_fn(path) != expected:
            raise RuntimeError(f'input hash mismatch: {path}')


def main() -> int:
    amendment = json.loads(AMENDMENT_PATH.read_text(encoding='utf-8'))
    if amendment.get('schema') != 'poly_weather.h073_prereg_amendment.v1':
        raise RuntimeError('unsupported H-073 amendment schema')
    if int(amendment.get('amendment') or 0) != 3:
        raise RuntimeError('unexpected H-073 amendment number')
    expected_wrapper = str(
        (amendment.get('changes') or {}).get('resume_wrapper_sha256') or '').lower()
    if not expected_wrapper or _sha(Path(__file__)) != expected_wrapper:
        raise RuntimeError('resume wrapper hash mismatch')
    prereg = observer._load_prereg()
    check_inputs(prereg, root=observer.ROOT, amendment=amendment)
    observer._check_inputs = lambda _prereg: check_inputs(
        _prereg, root=observer.ROOT, amendment=amendment)
    return observer.main()


if __name__ == '__main__':
    raise SystemExit(main())
