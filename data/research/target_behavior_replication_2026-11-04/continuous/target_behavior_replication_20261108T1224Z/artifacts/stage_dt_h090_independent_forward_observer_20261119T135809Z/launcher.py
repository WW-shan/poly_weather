#!/usr/bin/env python3
"""Start the H-090 observer without launchd auto-restart semantics."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pid_running(pid: int) -> bool:
    """Return whether pid is live, treating a reaped/zoombie child as stopped."""
    try:
        waited, _status = os.waitpid(int(pid), os.WNOHANG)
        if waited == int(pid):
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def launch(artifact: Path, *, observer_path: Path | None = None,
           python_path: str | None = None) -> dict:
    artifact = Path(artifact).resolve()
    terminal = artifact / "TERMINAL.json"
    if terminal.exists():
        raise RuntimeError(f"artifact has a terminal marker: {terminal}")
    observer = (Path(observer_path) if observer_path else artifact / "observer.py").resolve()
    if not observer.is_file():
        raise FileNotFoundError(observer)
    stdout_path = artifact / "OBSERVER.launch.stdout.log"
    stderr_path = artifact / "OBSERVER.launch.stderr.log"
    command = [python_path or sys.executable, str(observer)]
    with stdout_path.open("ab") as stdout, stderr_path.open("ab") as stderr:
        proc = subprocess.Popen(
            command,
            cwd=artifact,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
            close_fds=True,
        )
    receipt = {
        "schema": "poly_weather.h090_launch.v1",
        "status": "STARTED",
        "created_utc": utc_now(),
        "launch_method": "detached_popen_no_launchd",
        "start_new_session": True,
        "pid": int(proc.pid),
        "pgid": os.getpgid(int(proc.pid)),
        "cwd": str(artifact),
        "command": command,
        "stdout_path": stdout_path.name,
        "stderr_path": stderr_path.name,
        "credentials_read": 0,
        "orders_submitted": 0,
        "live_account_orders_signed": 0,
    }
    tmp = artifact / "LAUNCH.json.tmp"
    tmp.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, artifact / "LAUNCH.json")
    return receipt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--observer", default=None)
    parser.add_argument("--python", default=None)
    args = parser.parse_args(argv)
    receipt = launch(Path(args.artifact),
                     observer_path=Path(args.observer) if args.observer else None,
                     python_path=args.python)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
