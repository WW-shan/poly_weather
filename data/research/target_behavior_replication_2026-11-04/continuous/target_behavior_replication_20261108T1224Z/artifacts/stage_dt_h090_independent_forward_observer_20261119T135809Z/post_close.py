#!/usr/bin/env python3
"""Fail-closed orchestration for one completed H-090 observer sample.

The observer itself is intentionally dumb: it collects public activity and
books, then writes a terminal marker.  This module is the separate, auditable
closeout gate.  It refuses to start the one-use behavior evaluator until:

* the observer terminal marker is ``COMPLETE``;
* the observer lock is released;
* two settled activity refetch passes have identical union hashes and produce
  a derived artifact whose revalidation manifest is authoritative;
* the derived artifact's book files contain no rows excluded at the freeze
  boundary;
* the conversion decoder produced an explicit JSON result;
* the H-082 input preflight is exactly 14/14 and ``ready`` is true.

The evaluator is claimed with an exclusive marker before it is invoked.  A
crash after the claim is therefore an attempted, non-repeatable run rather
than an invitation to run it again.  This module never signs, submits, cancels
or reads credentials.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

BASE = Path(__file__).resolve().parent
ROOT = next(
    parent for parent in BASE.parents
    if (parent / ".git").is_dir()
    and (parent / "data/research/target_behavior_replication_2026-11-04").is_dir()
)
SCRIPTS = ROOT / "scripts"
TERMINAL_NAME = "TERMINAL.json"
LOCK_NAME = "OBSERVER.lock"
EVALUATOR_CLAIM_NAME = "EVALUATOR_CLAIM.json"
EVALUATOR_DONE_NAME = "EVALUATOR_DONE.json"
STATUS_NAME = "POST_CLOSE_STATUS.json"
SETTLE_SECONDS = 300
PASSES = 2
PREFLIGHT_CHECKS = 14
REQUIRED_PREFLIGHT_CHECKS = {
    "activity_windows_readable",
    "forward_coverage_complete",
    "forward_terminal_proof_complete",
    "lookback_coverage_complete",
    "lookback_terminal_proof_complete",
    "forward_window_files",
    "lookback_window_files",
    "artifact_prereg_readable",
    "stage_cj_prior_hash_match",
    "stage_cj_prior_anchor_audit",
    "stage_cj_prior_anchor_source_binding",
    "universe_snapshots",
    "book_snapshots",
    "evaluator_code_freeze",
}

CommandRunner = Callable[[dict[str, Any]], subprocess.CompletedProcess]


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _write_status(path: Path, value: dict[str, Any]) -> None:
    try:
        _write_json(path, value)
    except OSError:
        # A status receipt must never hide the actual gate outcome.
        pass


def terminal_decision(path: Path) -> str:
    """Map a terminal marker to the only safe closeout decision."""
    path = Path(path)
    if not path.is_file():
        return "WAITING"
    try:
        payload = _load_json(path)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "INVALID"
    if not isinstance(payload, dict):
        return "INVALID"
    status = str(payload.get("status") or "")
    if status == "COMPLETE":
        return "READY"
    if status == "DATA_INCOMPLETE":
        return "DATA_INCOMPLETE"
    if status in {"STOPPED_BY_SIGNAL", "STOPPED_RESOURCE_GUARD"}:
        return status
    return "INVALID"


def _lock_is_available(path: Path) -> bool:
    """Return true when no observer holds the canonical single-instance lock."""
    path = Path(path)
    if not path.exists():
        return True
    handle = path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        finally:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        handle.close()
    return True


def _activity_path(stage_cj: Path) -> Path:
    path = Path(stage_cj)
    return path if path.is_file() else path / "ACTIVITY_ALL.jsonl"


def command_plan(*, artifact: Path, work_dir: Path, stage_cj: Path,
                 h088: Path, evaluator_prereg: Path,
                 lookback_start_ts: int, start_ts: int, max_end_ts: int,
                 evaluator_output: Path | None = None) -> list[dict[str, Any]]:
    """Return the frozen closeout command sequence as inspectable receipts."""
    artifact = Path(artifact).resolve()
    work_dir = Path(work_dir).resolve()
    stage_cj = Path(stage_cj).resolve()
    h088 = Path(h088).resolve()
    evaluator_prereg = Path(evaluator_prereg).resolve()
    evaluator_output = (Path(evaluator_output).resolve()
                        if evaluator_output is not None
                        else work_dir / "evaluator")
    settled = work_dir / "settled_artifact"
    prior = _activity_path(stage_cj)
    settle_work = work_dir / "settle"
    conversions = work_dir / "conversions.json"
    preflight = work_dir / "H082_INPUT_PREFLIGHT.json"
    anchor_audit = h088 / "H088_ANCHOR_AUDIT.json"

    def step(name: str, command: list[str], **extra: Any) -> dict[str, Any]:
        return {
            "name": name,
            "command": [str(part) for part in command],
            "work_dir": str(work_dir),
            "cwd": str(ROOT),
            "stdout": str(work_dir / f"{name}.stdout.log"),
            "stderr": str(work_dir / f"{name}.stderr.log"),
            **extra,
        }

    return [
        step(
            "settle",
            [sys.executable, str(SCRIPTS / "settle_forward_activity.py"),
             "--artifact", str(artifact),
             "--work-dir", str(settle_work),
             "--observer", str(artifact / "observer.py"),
             "--lookback-start-ts", str(int(lookback_start_ts)),
             "--max-end-ts", str(int(max_end_ts)),
             "--passes", str(PASSES),
             "--settle-seconds", str(SETTLE_SECONDS),
             "--build-artifact", str(settled)],
            settled_artifact=str(settled),
            summary_path=str(settle_work / "SETTLE_SUMMARY.json"),
        ),
        step(
            "book_freeze",
            [sys.executable, str(SCRIPTS / "freeze_h073_books.py"),
             "--artifact", str(settled),
             "--max-end-ts", str(int(max_end_ts)),
             "--manifest", str(settled / "BOOK_FREEZE.json")],
            settled_artifact=str(settled),
            manifest_path=str(settled / "BOOK_FREEZE.json"),
        ),
        step(
            "conversion_decode",
            [sys.executable, str(SCRIPTS / "target_conversions.py"),
             "--activity", str(prior),
             "--activity", str(settled / "ACTIVITY_UNION.jsonl"),
             "--from-ts", str(int(lookback_start_ts)),
             "--to-ts", str(int(max_end_ts) + 1),
             "--json", str(conversions),
             "--raw-output", str(work_dir / "conversion_tx_raw.jsonl")],
            settled_artifact=str(settled),
            conversions_path=str(conversions),
        ),
        step(
            "input_preflight",
            [sys.executable, str(SCRIPTS / "preflight_h082_inputs.py"),
             "--artifact", str(settled),
             "--prior-activity", str(prior),
             "--prereg", str(evaluator_prereg),
             "--start-ts", str(int(start_ts)),
             "--end-ts", str(int(max_end_ts)),
             "--lookback-start-ts", str(int(lookback_start_ts)),
             "--prior-anchor-audit", str(anchor_audit),
             "--prior-anchor-audit-dir", str(h088),
             "--output", str(preflight)],
            settled_artifact=str(settled),
            preflight_path=str(preflight),
        ),
        step(
            "evaluator",
            [sys.executable, str(SCRIPTS / "target_h073_forward_evaluator.py"),
             "--artifact", str(settled),
             "--prior-activity", str(prior),
             "--conversions", str(conversions),
             "--output", str(evaluator_output),
             "--start-ts", str(int(start_ts)),
             "--end-ts", str(int(max_end_ts)),
             "--lookback-start-ts", str(int(lookback_start_ts)),
             "--max-book-age-seconds", "1800",
             "--first-window-seconds", "1800",
             "--evaluator-prereg", str(evaluator_prereg)],
            settled_artifact=str(settled),
            evaluator_output=str(evaluator_output),
        ),
    ]


def prereg_sidecar_ready(path: Path) -> bool:
    """Require the sidecar that binds the evaluator prereg bytes."""
    path = Path(path)
    sidecar = path.with_name("PREREG_SHA256")
    if not path.is_file() or not sidecar.is_file():
        return False
    try:
        expected = sidecar.read_text(encoding="utf-8").strip().lower()
    except (OSError, UnicodeError):
        return False
    return bool(expected and expected == _sha256(path))


def preflight_ready(result: Any) -> bool:
    """Require the exact frozen preflight denominator, not merely a boolean."""
    if not isinstance(result, dict):
        return False
    try:
        passed = int(result.get("checks_passed"))
        total = int(result.get("checks_total"))
    except (TypeError, ValueError):
        return False
    checks = result.get("checks")
    if not isinstance(checks, list) or len(checks) != PREFLIGHT_CHECKS:
        return False
    names = {
        str(row.get("name") or "") for row in checks
        if isinstance(row, dict)
    }
    if names != REQUIRED_PREFLIGHT_CHECKS:
        return False
    if any(not isinstance(row, dict) or row.get("ok") is not True
           for row in checks):
        return False
    return (
        result.get("ready") is True
        and passed == PREFLIGHT_CHECKS
        and total == PREFLIGHT_CHECKS
    )


def settle_ready(summary: Any, settled_artifact: Path) -> bool:
    """Verify two identical complete refetch unions and a settled artifact."""
    if not isinstance(summary, dict) or summary.get("status") != "SETTLED":
        return False
    passes = summary.get("passes")
    if not isinstance(passes, list) or len(passes) < PASSES:
        return False
    hashes = []
    for row in passes[:PASSES]:
        if not isinstance(row, dict):
            return False
        digest = str(row.get("union_sha256") or "")
        if len(digest) != 64:
            return False
        try:
            int(digest, 16)
        except ValueError:
            return False
        hashes.append(digest.lower())
    if any(digest != hashes[0] for digest in hashes[1:]):
        return False
    settled_artifact = Path(settled_artifact).resolve()
    try:
        if Path(str(summary.get("revalidated_artifact") or "")).resolve() != settled_artifact:
            return False
        manifest = _load_json(settled_artifact / "REVALIDATION_MANIFEST.json")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return False
    return bool(
        isinstance(manifest, dict)
        and manifest.get("revalidated_artifact") is True
        and manifest.get("status") == "SETTLED"
    )


def book_freeze_ready(manifest: Any, cutoff_ts: int | None = None) -> bool:
    """Reject a derived artifact that had to hide any post-end book bytes."""
    if not isinstance(manifest, dict) or manifest.get("status") != "COMPLETE":
        return False
    books = manifest.get("books")
    attempts = manifest.get("attempts")
    if not isinstance(books, dict) or not isinstance(attempts, dict):
        return False
    try:
        if cutoff_ts is not None and int(manifest.get("cutoff_ts")) != int(cutoff_ts):
            return False
        return int(books.get("excluded_rows")) == 0 and int(
            attempts.get("excluded_rows")) == 0
    except (TypeError, ValueError):
        return False


def conversions_ready(path: Path) -> bool:
    """Require an explicit decoder output, including an empty conversion set."""
    try:
        value = _load_json(Path(path))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return isinstance(value, list)


def _default_runner(step: dict[str, Any]) -> subprocess.CompletedProcess:
    stdout_path = Path(step["stdout"])
    stderr_path = Path(step["stderr"])
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    with stdout_path.open("ab") as stdout, stderr_path.open("ab") as stderr:
        completed = subprocess.run(
            step["command"], cwd=step["cwd"], stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=stderr, check=False,
        )
    return completed


def _returncode(result: Any) -> int:
    if hasattr(result, "returncode"):
        return int(result.returncode)
    return int(result)


def _claim_evaluator(path: Path, payload: dict[str, Any]) -> bool:
    """Create the one-use evaluator claim without an overwrite race."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        os.write(fd, (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    return True


def _artifact_evaluator_files(artifact: Path) -> tuple[Path, Path]:
    return (Path(artifact) / EVALUATOR_CLAIM_NAME,
            Path(artifact) / EVALUATOR_DONE_NAME)


def _is_within(path: Path, parent: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
    except ValueError:
        return False
    return True


def run_post_close(*, artifact: Path, work_dir: Path, stage_cj: Path,
                   h088: Path, evaluator_prereg: Path,
                   evaluator_output: Path | None = None,
                   lookback_start_ts: int, start_ts: int, max_end_ts: int,
                   command_runner: CommandRunner | None = None,
                   require_observer_stopped: bool = True) -> dict[str, Any]:
    """Run all closeout gates; only the final gate invokes the evaluator."""
    artifact = Path(artifact).resolve()
    work_dir = Path(work_dir).resolve()
    evaluator_prereg = Path(evaluator_prereg).resolve()
    evaluator_output = (Path(evaluator_output).resolve()
                        if evaluator_output is not None
                        else work_dir / "evaluator")
    status_path = work_dir / STATUS_NAME
    status: dict[str, Any] = {
        "schema": "poly_weather.h090_post_close.v1",
        "created_utc": _utc_now(),
        "status": "WAITING",
        "evaluator_runs": 0,
        "credentials_read": 0,
        "orders_submitted": 0,
        "live_account_orders_signed": 0,
    }
    decision = terminal_decision(artifact / TERMINAL_NAME)
    if decision != "READY":
        status.update({"status": decision, "reason": "terminal_not_ready"})
        return status

    claim_path, done_path = _artifact_evaluator_files(artifact)
    if claim_path.exists() or done_path.exists():
        status.update({"status": "ALREADY_RUN", "reason": "evaluator_claim_exists",
                       "claim_path": str(claim_path)})
        return status
    if require_observer_stopped and not _lock_is_available(artifact / LOCK_NAME):
        status.update({"status": "WAITING", "reason": "observer_lock_still_held"})
        return status
    if not prereg_sidecar_ready(evaluator_prereg):
        status.update({"status": "BLOCKED_PREREG",
                       "reason": "evaluator_prereg_sidecar_missing_or_mismatch"})
        return status
    if _is_within(work_dir, artifact):
        status.update({"status": "REFUSED_WORK_DIR",
                       "reason": "work_dir_inside_source_artifact",
                       "work_dir": str(work_dir)})
        return status
    if work_dir.exists():
        status.update({"status": "REFUSED_WORK_DIR", "reason": "work_dir_exists",
                       "work_dir": str(work_dir)})
        return status

    work_dir.mkdir(parents=True, exist_ok=False)
    _write_status(status_path, status)
    runner = command_runner or _default_runner
    plan = command_plan(
        artifact=artifact, work_dir=work_dir, stage_cj=stage_cj, h088=h088,
        evaluator_prereg=evaluator_prereg,
        lookback_start_ts=lookback_start_ts, start_ts=start_ts,
        max_end_ts=max_end_ts, evaluator_output=evaluator_output,
    )
    completed: list[dict[str, Any]] = []
    preflight_result: Any = None
    evaluator_claimed = False
    for step in plan:
        name = step["name"]
        # The preflight receipt is the only authority that can unlock the
        # one-use evaluator.  Check it again immediately before claiming.
        if name == "evaluator":
            if not preflight_ready(preflight_result):
                status.update({
                    "status": "BLOCKED_PREFLIGHT",
                    "reason": "preflight_not_14_of_14_ready",
                    "steps": completed,
                })
                _write_status(status_path, status)
                return status
            if evaluator_output.exists():
                if not evaluator_output.is_dir() or any(evaluator_output.iterdir()):
                    status.update({"status": "REFUSED_EVALUATOR_OUTPUT",
                                   "reason": "evaluator_output_not_empty",
                                   "steps": completed})
                    _write_status(status_path, status)
                    return status
            claim = {
                "schema": "poly_weather.h090_evaluator_claim.v1",
                "status": "CLAIMED",
                "claimed_utc": _utc_now(),
                "prereg": str(evaluator_prereg),
                "prereg_sha256": _sha256(evaluator_prereg),
                "preflight": str(work_dir / "H082_INPUT_PREFLIGHT.json"),
            }
            if not _claim_evaluator(claim_path, claim):
                status.update({"status": "ALREADY_RUN", "reason": "evaluator_claim_exists",
                               "steps": completed})
                _write_status(status_path, status)
                return status
            evaluator_claimed = True
            status["evaluator_runs"] = 1
            status["evaluator_claim"] = str(claim_path)
            _write_status(status_path, status)

        try:
            result = runner(step)
            code = _returncode(result)
        except Exception as exc:
            status.update({
                "status": "COMMAND_ERROR",
                "reason": f"{type(exc).__name__}: {exc}",
                "failed_step": name,
                "steps": completed,
            })
            _write_status(status_path, status)
            return status
        completed.append({"name": name, "returncode": code,
                          "stdout": step.get("stdout"),
                          "stderr": step.get("stderr")})
        if code != 0:
            failure = "EVALUATOR_FAILED" if name == "evaluator" else f"BLOCKED_{name.upper()}"
            detail = {}
            # These two commands publish a structured failure receipt before
            # returning nonzero.  Preserve it in the closeout status instead
            # of reducing the reason to an opaque return code.
            if name == "settle":
                try:
                    detail["settle_summary"] = _load_json(Path(step["summary_path"]))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    pass
            elif name == "input_preflight":
                try:
                    detail["preflight"] = _load_json(Path(step["preflight_path"]))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    pass
            status.update({"status": failure, "failed_step": name,
                           "returncode": code, "steps": completed, **detail})
            _write_status(status_path, status)
            return status

        if name == "settle":
            try:
                summary = _load_json(Path(step["summary_path"]))
            except (OSError, UnicodeError, json.JSONDecodeError):
                summary = None
            if not settle_ready(summary, Path(step["settled_artifact"])):
                status.update({"status": "BLOCKED_SETTLE",
                               "reason": "settle_union_or_artifact_invalid",
                               "steps": completed})
                _write_status(status_path, status)
                return status
        elif name == "book_freeze":
            try:
                manifest = _load_json(Path(step["manifest_path"]))
            except (OSError, UnicodeError, json.JSONDecodeError):
                manifest = None
            if not book_freeze_ready(manifest, cutoff_ts=max_end_ts):
                status.update({"status": "BLOCKED_BOOK_FREEZE",
                               "reason": "post_end_book_rows_or_invalid_manifest",
                               "steps": completed})
                _write_status(status_path, status)
                return status
        elif name == "conversion_decode":
            if not conversions_ready(Path(step["conversions_path"])):
                status.update({"status": "BLOCKED_CONVERSIONS",
                               "reason": "conversion_output_missing_or_invalid",
                               "steps": completed})
                _write_status(status_path, status)
                return status
        elif name == "input_preflight":
            try:
                preflight_result = _load_json(Path(step["preflight_path"]))
            except (OSError, UnicodeError, json.JSONDecodeError):
                preflight_result = None
            if not preflight_ready(preflight_result):
                status.update({"status": "BLOCKED_PREFLIGHT",
                               "reason": "preflight_not_14_of_14_ready",
                               "steps": completed})
                _write_status(status_path, status)
                return status
        elif name == "evaluator":
            result_path = Path(step["evaluator_output"]) / "result.json"
            try:
                evaluator_result = _load_json(result_path)
            except (OSError, UnicodeError, json.JSONDecodeError):
                evaluator_result = None
            if not isinstance(evaluator_result, dict):
                status.update({"status": "EVALUATOR_FAILED",
                               "reason": "evaluator_result_missing_or_invalid",
                               "steps": completed})
                _write_status(status_path, status)
                return status

    status.update({
        "status": "COMPLETE",
        "evaluator_runs": 1,
        "evaluator_claimed": evaluator_claimed,
        "steps": completed,
        "completed_utc": _utc_now(),
    })
    _write_status(status_path, status)
    _write_json(done_path, {
        "schema": "poly_weather.h090_evaluator_done.v1",
        "status": "COMPLETE",
        "completed_utc": _utc_now(),
        "evaluator_claim": str(claim_path),
        "evaluator_result": str(evaluator_output / "result.json"),
    })
    return status


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--stage-cj", required=True)
    parser.add_argument("--h088", required=True)
    parser.add_argument("--evaluator-prereg", required=True)
    parser.add_argument("--evaluator-output", default=None)
    parser.add_argument("--lookback-start-ts", required=True, type=int)
    parser.add_argument("--start-ts", required=True, type=int)
    parser.add_argument("--max-end-ts", required=True, type=int)
    parser.add_argument("--ignore-observer-lock", action="store_true")
    args = parser.parse_args(argv)
    result = run_post_close(
        artifact=Path(args.artifact), work_dir=Path(args.work_dir),
        stage_cj=Path(args.stage_cj), h088=Path(args.h088),
        evaluator_prereg=Path(args.evaluator_prereg),
        evaluator_output=Path(args.evaluator_output) if args.evaluator_output else None,
        lookback_start_ts=args.lookback_start_ts, start_ts=args.start_ts,
        max_end_ts=args.max_end_ts,
        require_observer_stopped=not args.ignore_observer_lock,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") == "COMPLETE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
