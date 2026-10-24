#!/usr/bin/env python3
"""Watchdog must rebuild a stale prewarm before restarting stable3h arms."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog


def test_prewarm_only_for_prewarm_arms(tmp_path):
    p = tmp_path / 'prewarm.json'
    p.write_text('{}')
    calls = []
    assert watchdog.ensure_prewarm(['python3', 'shadow.py'], path=str(p),
                                   runner=lambda *a, **k: calls.append(a)) is False
    assert calls == []


def test_prewarm_skips_fresh_file(tmp_path):
    p = tmp_path / 'prewarm.json'
    p.write_text('{}')
    calls = []
    now = os.path.getmtime(p) + 10
    assert watchdog.ensure_prewarm(
        ['python3', 'shadow.py', '--prewarm-mid'], path=str(p), now=now,
        runner=lambda *a, **k: calls.append(a)) is False
    assert calls == []


def test_prewarm_rebuilds_stale_file(tmp_path):
    p = tmp_path / 'prewarm.json'
    p.write_text('{}')
    calls = []

    class Result:
        returncode = 0
        stdout = 'wrote 10 conditions'
        stderr = ''

    def run(*a, **k):
        calls.append((a, k))
        return Result()

    now = os.path.getmtime(p) + 3600
    assert watchdog.ensure_prewarm(
        ['python3', 'shadow.py', '--prewarm-mid'], path=str(p), now=now,
        runner=run) is True
    assert len(calls) == 1
    argv = calls[0][0][0]
    assert argv[-1].endswith('scripts/build_mid_hist.py'), argv
    print('watchdog refreshes stale prewarm before restart : OK')


def test_combined_shadow_uses_prewarm_without_shadow_flag(tmp_path):
    p = tmp_path / 'prewarm.json'
    p.write_text('{}')
    calls = []

    class Result:
        returncode = 0
        stdout = 'wrote 10 conditions'
        stderr = ''

    def run(*a, **k):
        calls.append((a, k))
        return Result()

    now = os.path.getmtime(p) + 3600
    assert watchdog.ensure_prewarm(
        ['python3', 'scripts/combined_shadow.py'], path=str(p), now=now,
        runner=run) is True
    assert len(calls) == 1


if __name__ == '__main__':
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        test_prewarm_only_for_prewarm_arms(root)
        test_prewarm_skips_fresh_file(root)
        test_prewarm_rebuilds_stale_file(root)
        test_combined_shadow_uses_prewarm_without_shadow_flag(root)
    print('\nALL WATCHDOG-PREWARM TESTS PASSED')
