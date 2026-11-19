from __future__ import annotations

import json
import sys
import time

import pytest

import launcher


def test_launcher_refuses_a_terminal_artifact(tmp_path):
    (tmp_path / "TERMINAL.json").write_text(json.dumps({"status": "COMPLETE"}))
    observer = tmp_path / "observer.py"
    observer.write_text("raise SystemExit(0)\n")

    with pytest.raises(RuntimeError, match="terminal marker"):
        launcher.launch(tmp_path, observer_path=observer)


def test_launcher_starts_a_detached_process_and_writes_receipt(tmp_path):
    observer = tmp_path / "observer.py"
    observer.write_text("import time\ntime.sleep(0.2)\n")

    receipt = launcher.launch(tmp_path, observer_path=observer)

    assert receipt["launch_method"] == "detached_popen_no_launchd"
    assert receipt["pid"] > 0
    assert receipt["start_new_session"] is True
    assert (tmp_path / "LAUNCH.json").is_file()
    deadline = time.time() + 5
    while time.time() < deadline and launcher.pid_running(receipt["pid"]):
        time.sleep(0.05)
    assert launcher.pid_running(receipt["pid"]) is False
