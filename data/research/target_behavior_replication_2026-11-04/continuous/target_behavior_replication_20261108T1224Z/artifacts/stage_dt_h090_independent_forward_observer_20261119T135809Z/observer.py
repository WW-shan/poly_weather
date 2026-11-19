#!/usr/bin/env python3
"""Bounded H-073 post-Stage-CJ public activity and weather-book observer.

This is a data collector only.  It never signs, submits, cancels, or modifies
any order and it does not read credentials.  Activity and book streams are
written independently so a failure in one stream remains visible in the other.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import resource
import shutil
import signal
import subprocess
import sys
import time
from collections import OrderedDict
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

BASE = Path(__file__).resolve().parent
ROOT = next(
    parent for parent in BASE.parents
    if (parent / ".git").is_dir()
    and (parent / "data/research/target_behavior_replication_2026-11-04").is_dir()
)
SCRIPTS = ROOT / "scripts"
RAW = BASE / "raw"
ACTIVITY_RAW = RAW / "activity"
UNIVERSE_RAW = RAW / "universe"
BOOK_RAW = RAW / "books"
WINDOWS = BASE / "windows"
LOGS = BASE / "logs"
STATE_PATH = BASE / "OBSERVER_STATE.json"
ACTIVITY_EVENTS = BASE / "ACTIVITY_WINDOWS.jsonl"
UNIVERSE_EVENTS = BASE / "UNIVERSE_SNAPSHOTS.jsonl"
BOOK_EVENTS = BASE / "BOOK_SNAPSHOT_ATTEMPTS.jsonl"
BOOK_ROWS = BASE / "BOOK_SNAPSHOTS.jsonl"
OBSERVER_EVENTS = BASE / "OBSERVER_EVENTS.jsonl"
TERMINAL_PATH = BASE / "TERMINAL.json"
ACTIVITY_UNION_PATH = BASE / "ACTIVITY_UNION.jsonl"
ACTIVITY_UNION_AUDIT_PATH = BASE / "ACTIVITY_UNION_AUDIT.json"
LOCK_PATH = BASE / "OBSERVER.lock"
STOP = False
WEATHER_RE = __import__("re").compile(r"^(highest|lowest)-temperature-in-")
PROXY = os.environ.get("PM_PROXY", "socks5h://127.0.0.1:10808")
MAX_PAGES = 10
BOOK_BATCH = 100


def iso(ts: int | float | None = None) -> str:
    value = dt.datetime.now(dt.timezone.utc) if ts is None else dt.datetime.fromtimestamp(
        float(ts), dt.timezone.utc)
    return value.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def write_json(path: Path, value: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def append_jsonl(path: Path, value: Any) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")


def write_terminal(path: Path, *, status: str, stop_reason: str,
                   pid: int | None = None) -> None:
    """Write a terminal marker atomically so a restart can fail closed."""
    if status not in {"COMPLETE", "DATA_INCOMPLETE", "STOPPED_BY_SIGNAL",
                      "STOPPED_RESOURCE_GUARD"}:
        raise ValueError(f"unsupported terminal status: {status}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "poly_weather.independent_observer_terminal.v1",
        "status": status,
        "stop_reason": stop_reason,
        "pid": pid,
    }
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def terminal_blocks_start(path: Path) -> bool:
    """A prior terminal marker makes every later observer start a no-op."""
    if not path.is_file():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("terminal marker is not an object")
    status = str(payload.get("status") or "")
    if status not in {"COMPLETE", "DATA_INCOMPLETE", "STOPPED_BY_SIGNAL",
                      "STOPPED_RESOURCE_GUARD"}:
        raise ValueError(f"invalid terminal status: {status}")
    return True


@contextmanager
def single_instance_lock(path: Path):
    """Hold a non-blocking process lock for the observer lifetime."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"observer already running: {path}") from exc
        yield handle
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


# Keep this key aligned with the frozen evaluator's action identity.  The
# coarse (timestamp, tx, condition, type, asset, side) tuple is not unique:
# a transaction can contain multiple fills at the same second/price level and
# the activity API exposes them as distinct size/price rows.  Collapsing those
# rows would silently lose inventory and trade evidence.
def _activity_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        row.get("timestamp"),
        str(row.get("type") or "").upper(),
        str(row.get("transactionHash") or "").lower(),
        str(row.get("conditionId") or "").lower(),
        str(row.get("asset") or ""),
        str(row.get("side") or ""),
        row.get("size"),
        row.get("usdcSize"),
        str(row.get("eventSlug") or ""),
        str(row.get("outcome") or "").upper(),
        row.get("outcomeIndex"),
    )


def _artifact_file(artifact: Path, data_path: Any) -> Path:
    if not data_path:
        raise ValueError("activity window lacks data_path")
    path = (artifact / str(data_path)).resolve()
    root = artifact.resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"activity path escapes artifact: {data_path}")
    return path


def build_activity_union(windows: Iterable[dict[str, Any]], *, artifact: Path,
                         lookback_start_ts: int, max_end_ts: int
                         ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build a sorted, boundary-deduplicated union from complete windows."""
    artifact = Path(artifact)
    candidates = [(index, row) for index, row in enumerate(windows)
                  if isinstance(row, dict)]
    candidates.sort(key=lambda item: (
        int(item[1].get("floor", -1)), int(item[1].get("end", -1)), item[0]))
    records = [row for _, row in candidates]
    if not records:
        raise ValueError("activity union has no windows")
    complete_by_interval: dict[tuple[int, int], dict[str, Any]] = {}
    ignored_incomplete_attempts = 0
    for record in records:
        floor = int(record.get("floor"))
        end = int(record.get("end"))
        if str(record.get("status") or "") != "COMPLETE":
            ignored_incomplete_attempts += 1
            continue
        complete_by_interval[(floor, end)] = record
    if not complete_by_interval:
        raise ValueError("activity union has no complete windows")
    covered_end = int(lookback_start_ts)
    union: dict[tuple[Any, ...], dict[str, Any]] = {}
    raw_occurrences = 0
    duplicate_occurrences = 0
    duplicate_metadata_occurrences = 0
    intervals: list[tuple[int, int]] = []
    for (floor, end), record in sorted(complete_by_interval.items()):
        if floor < int(lookback_start_ts) or end > int(max_end_ts):
            raise ValueError(f"activity window out of range: {floor}-{end}")
        if floor > covered_end:
            raise ValueError(f"coverage gap: {covered_end}-{floor}")
        if str(record.get("status") or "") != "COMPLETE":
            raise ValueError(f"activity window is incomplete: {floor}-{end}")
        if not activity_receipt_ok(record.get("receipt") or {}, floor, end):
            raise ValueError(f"activity receipt is not terminal: {floor}-{end}")
        path = _artifact_file(artifact, record.get("data_path"))
        if not path.is_file():
            raise ValueError(f"activity file is missing: {path}")
        if sha(path) != str(record.get("data_sha256") or "").lower():
            raise ValueError(f"activity hash mismatch: {path}")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        if len(rows) != int(record.get("row_count", len(rows))):
            raise ValueError(f"activity row-count mismatch: {path}")
        for row in rows:
            if not isinstance(row, dict) or "timestamp" not in row:
                raise ValueError(f"invalid activity row: {path}")
            timestamp = int(row["timestamp"])
            if timestamp < floor or timestamp > end:
                raise ValueError(f"activity timestamp outside window: {path}")
            key = _activity_key(row)
            raw_occurrences += 1
            if key in union:
                duplicate_occurrences += 1
                if union[key] != row:
                    duplicate_metadata_occurrences += 1
                union[key] = row
            else:
                union[key] = row
        intervals.append((floor, end))
        covered_end = max(covered_end, end)
    if covered_end < int(max_end_ts):
        raise ValueError(f"coverage gap: {covered_end}-{int(max_end_ts)}")
    rows = sorted(union.values(), key=lambda row: (
        int(row["timestamp"]), str(row.get("transactionHash") or ""),
        str(row.get("conditionId") or ""), str(row.get("type") or ""),
        str(row.get("asset") or ""), str(row.get("side") or "")))
    audit = {
        "schema": "poly_weather.independent_activity_union.v1",
        "status": "COMPLETE",
        "lookback_start_ts": int(lookback_start_ts),
        "max_end_ts": int(max_end_ts),
        "windows": len(intervals),
        "complete_windows": len(intervals),
        "ignored_incomplete_attempts": ignored_incomplete_attempts,
        "raw_row_occurrences": raw_occurrences,
        "deduplicated_rows": len(rows),
        "boundary_duplicate_occurrences": duplicate_occurrences,
        "metadata_conflict_occurrences": duplicate_metadata_occurrences,
        "first_ts": int(rows[0]["timestamp"]) if rows else None,
        "last_ts": int(rows[-1]["timestamp"]) if rows else None,
    }
    return rows, audit


def finalize_activity_union(windows: Iterable[dict[str, Any]], *, artifact: Path,
                            lookback_start_ts: int, max_end_ts: int,
                            union_path: Path, audit_path: Path) -> dict[str, Any]:
    """Persist the deduplicated activity union and its coverage audit."""
    rows, audit = build_activity_union(
        windows, artifact=artifact, lookback_start_ts=lookback_start_ts,
        max_end_ts=max_end_ts)
    union_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = union_path.with_name(union_path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, union_path)
    audit["union_sha256"] = sha(union_path)
    write_json(audit_path, audit)
    return audit


def activity_receipt_ok(receipt: dict[str, Any], floor: int, end: int) -> bool:
    """Accept only a complete, published, duplicate-free exact window."""
    try:
        return (
            receipt.get("complete") is True
            and receipt.get("published") is True
            and receipt.get("cap_hit") is False
            and receipt.get("errors") == []
            and int(receipt.get("cross_page_duplicate_count", -1)) == 0
            and int(receipt.get("floor")) == int(floor)
            and int(receipt.get("end")) == int(end)
        )
    except (AttributeError, TypeError, ValueError):
        return False


def _token_ids(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return []
    tokens = [str(item).strip() if item is not None else "" for item in value]
    return tokens if all(tokens) else []


def _decimal_text(value: Any, *, field: str) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field}") from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f"invalid {field}")
    return format(number.normalize(), "f") if number else "0"


def extract_active_temperature_rows(events: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Return both legs for active temperature ladders, without a volume gate."""
    rows_by_token: dict[str, dict[str, Any]] = {}
    for event in sorted((e for e in events if isinstance(e, dict)),
                        key=lambda item: str(item.get("slug") or "")):
        slug = str(event.get("slug") or "")
        if not WEATHER_RE.match(slug):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, dict):
                raise ValueError("market is not an object")
            if market.get("active") is not True or market.get("closed") is True:
                continue
            if market.get("acceptingOrders") is False:
                continue
            condition = str(market.get("conditionId") or "").strip().lower()
            if not condition:
                continue
            tokens = _token_ids(market.get("clobTokenIds"))
            if not tokens:
                continue
            tick = _decimal_text(
                market.get("orderPriceMinTickSize") or market.get("tick") or "0.01",
                field="tick_size",
            )
            min_size = _decimal_text(
                market.get("orderMinSize") or market.get("minOrderSize") or "0",
                field="min_order_size",
            )
            for leg, token in zip(("yes", "no"), tokens):
                row = {
                    "event": slug,
                    "condition_id": condition,
                    "token": token,
                    "leg": leg,
                    "market_slug": str(market.get("slug") or ""),
                    "bucket": str(market.get("groupItemTitle") or ""),
                    "tick_size": tick,
                    "min_order_size": min_size,
                    "end": str(market.get("endDate") or ""),
                    "source": "gamma_active_weather",
                }
                existing = rows_by_token.get(token)
                if existing is not None:
                    if (existing["condition_id"], existing["leg"]) != (condition, leg):
                        raise ValueError(f"conflicting token metadata for {token}")
                    continue
                rows_by_token[token] = row
    rows = [rows_by_token[token] for token in sorted(rows_by_token)]
    return rows, canonical_digest(rows)


def _level_rows(raw: Any) -> list[dict[str, str]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("book levels are not a list")
    out: list[dict[str, str]] = []
    for level in raw:
        if not isinstance(level, dict):
            raise ValueError("book level is not an object")
        price = Decimal(str(level.get("price")))
        size = Decimal(str(level.get("size")))
        if not price.is_finite() or not size.is_finite() or not (0 <= price <= 1) or size < 0:
            raise ValueError("invalid book level")
        out.append({
            "price": format(price.normalize(), "f") if price else "0",
            "size": format(size.normalize(), "f") if size else "0",
        })
    return out


def normalize_book_snapshot(requested: Iterable[str], payload: Any) -> dict[str, Any]:
    """Normalize one aggregate /books response and retain missingness explicitly."""
    request = list(OrderedDict.fromkeys(str(token) for token in requested))
    if not isinstance(payload, list):
        raise ValueError("/books response is not a list")
    by_token: dict[str, dict[str, Any]] = {}
    for book in payload:
        if not isinstance(book, dict):
            raise ValueError("/books row is not an object")
        token = str(book.get("asset_id") or book.get("token_id") or "")
        if not token:
            raise ValueError("/books row lacks asset_id")
        if token in by_token:
            raise ValueError(f"duplicate /books row for {token}")
        bids = _level_rows(book.get("bids"))
        asks = _level_rows(book.get("asks"))
        best_bid = max((Decimal(x["price"]) for x in bids), default=None)
        best_ask = min((Decimal(x["price"]) for x in asks), default=None)
        by_token[token] = {
            "asset_id": token,
            "condition_id": book.get("market", book.get("condition_id")),
            "timestamp": book.get("timestamp"),
            "tick_size": book.get("tick_size"),
            "min_order_size": book.get("min_order_size"),
            "bids": bids,
            "asks": asks,
            "best_bid": format(best_bid.normalize(), "f") if best_bid is not None else None,
            "best_ask": format(best_ask.normalize(), "f") if best_ask is not None else None,
            "best_bid_size": next((x["size"] for x in bids if Decimal(x["price"]) == best_bid), None),
            "best_ask_size": next((x["size"] for x in asks if Decimal(x["price"]) == best_ask), None),
        }
    rows = [by_token[token] for token in request if token in by_token]
    missing = [token for token in request if token not in by_token]
    return {
        "status": "COMPLETE" if not missing else "PARTIAL_EMPTY_OR_MISSING",
        "requested": len(request),
        "returned": len(rows),
        "missing": missing,
        "rows": rows,
    }


def resource_guard(*, observed_disk_free: int, observed_rss: int,
                   min_disk: int, max_rss: int) -> str | None:
    if observed_disk_free < int(min_disk):
        return "DISK_FLOOR"
    if observed_rss > int(max_rss):
        return "RSS_CEILING"
    return None


def snapshot_due(now: int, last_snapshot: int | None, activity_new: bool,
                 periodic_seconds: int, min_trigger_seconds: int) -> bool:
    if last_snapshot is None:
        return True
    elapsed = int(now) - int(last_snapshot)
    return elapsed >= int(periodic_seconds) or (
        bool(activity_new) and elapsed >= int(min_trigger_seconds))


def next_analysis_end(last_end: int, max_end: int, now: int) -> int | None:
    if int(last_end) >= int(max_end) or int(now) <= int(last_end):
        return None
    return min(int(max_end), int(now))


def next_boot_end(last_end: int, start: int, chunk_seconds: int) -> int | None:
    """Return the next bounded boot-window end, or None when boot is complete."""
    if int(last_end) >= int(start):
        return None
    if int(chunk_seconds) <= 0:
        raise ValueError("chunk_seconds must be positive")
    return min(int(start), int(last_end) + int(chunk_seconds))


def forward_ready(*, now: int, start: int, boot_complete: bool) -> bool:
    """Forward collection is legal only after the frozen start and complete boot."""
    return bool(boot_complete) and int(now) >= int(start)


def maxrss_bytes() -> int:
    value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # macOS reports bytes; Linux reports KiB.
    return value if sys.platform == "darwin" else value * 1024


def _curl_json(url: str, out_path: Path, *, post: Any = None,
               timeout: int = 60) -> tuple[Any | None, dict[str, Any]]:
    """Fetch one JSON document with gzip support and retain raw bytes on success."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "/usr/bin/curl", "-sS", "--compressed", "--max-time", str(int(timeout)),
        "-x", PROXY, "-H", "Accept: application/json",
        "-H", "Accept-Encoding: gzip",
    ]
    input_bytes = None
    if post is not None:
        command += ["-X", "POST", "-H", "Content-Type: application/json",
                    "--data-binary", "@-", url]
        input_bytes = json.dumps(post, separators=(",", ":")).encode()
    else:
        command += [url]
    completed = subprocess.run(command, input=input_bytes, capture_output=True,
                               timeout=int(timeout) + 10)
    meta = {
        "url": url,
        "attempted_utc": iso(),
        "returncode": completed.returncode,
        "stderr": completed.stderr.decode("utf-8", "replace")[:2000],
        "bytes": len(completed.stdout),
    }
    if completed.returncode != 0:
        return None, meta
    try:
        parsed = json.loads(completed.stdout)
    except Exception as exc:
        meta["parse_error"] = f"{type(exc).__name__}: {exc}"
        return None, meta
    if isinstance(parsed, dict) and parsed.get("error"):
        meta["api_error"] = str(parsed.get("error"))[:500]
        return None, meta
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_bytes(completed.stdout)
    os.replace(tmp, out_path)
    meta["raw_path"] = str(out_path.relative_to(BASE))
    meta["raw_sha256"] = sha(out_path)
    return parsed, meta


def handle_stop(_signum, _frame):
    global STOP
    STOP = True


def sleep_interruptible(seconds: float) -> None:
    deadline = time.time() + max(0.0, float(seconds))
    while not STOP:
        remaining = deadline - time.time()
        if remaining <= 0:
            return
        time.sleep(min(1.0, remaining))


def _load_prereg() -> dict[str, Any]:
    return json.loads((BASE / "PREREG.json").read_text())


def _check_inputs(prereg: dict[str, Any]) -> None:
    for item in prereg["inputs"].values():
        path = Path(item["path"])
        if not path.is_absolute():
            path = ROOT / path
        if not path.is_file() or sha(path) != item["sha256"]:
            raise RuntimeError(f"input hash mismatch: {path}")


def _run_activity_window(*, floor: int, end: int, label: str, pages: int,
                         state: dict[str, Any]) -> dict[str, Any]:
    hours = (int(end) - int(floor) + 0.5) / 3600.0
    attempt = int(state.get("activity_attempt_counter", 0)) + 1
    state["activity_attempt_counter"] = attempt
    stem = f"{label}_A{attempt}_{int(floor)}_{int(end)}"
    data_path = ACTIVITY_RAW / f"{stem}.jsonl"
    receipt_path = ACTIVITY_RAW / f"{stem}.receipt.json"
    stdout_path = LOGS / f"{stem}.stdout.log"
    stderr_path = LOGS / f"{stem}.stderr.log"
    time_path = LOGS / f"{stem}.time.log"
    exit_path = LOGS / f"{stem}.exit_code"
    command = [
        sys.executable, str(SCRIPTS / "fetch_activity_window.py"),
        "--end", iso(end), "--hours", repr(hours),
        "--out", str(data_path), "--receipt", str(receipt_path),
        "--pages", str(int(pages)),
    ]
    started = time.time()
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        try:
            completed = subprocess.run(
                ["/usr/bin/time", "-l", "-o", str(time_path)] + command,
                cwd=ROOT, stdout=out, stderr=err, timeout=900,
            )
            code = completed.returncode
        except subprocess.TimeoutExpired:
            code = 124
    exit_path.write_text(f"{code}\n")
    event = {
        "kind": "ACTIVITY_WINDOW",
        "label": label,
        "started_utc": iso(started),
        "finished_utc": iso(),
        "floor": int(floor),
        "floor_utc": iso(floor),
        "end": int(end),
        "end_utc": iso(end),
        "hours": hours,
        "command": command,
        "exit_code": code,
        "stdout_path": str(stdout_path.relative_to(BASE)),
        "stderr_path": str(stderr_path.relative_to(BASE)),
        "time_path": str(time_path.relative_to(BASE)),
        "data_path": str(data_path.relative_to(BASE)),
        "receipt_path": str(receipt_path.relative_to(BASE)),
    }
    receipt = None
    if code == 0 and receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text())
        event["receipt"] = receipt
        event["row_count"] = receipt.get("row_count")
        event["data_sha256"] = receipt.get("data_sha256")
        event["status"] = "COMPLETE" if activity_receipt_ok(
            receipt, floor, end) else "DATA_INCOMPLETE"
    else:
        event["status"] = "DATA_INCOMPLETE"
    append_jsonl(ACTIVITY_EVENTS, event)
    state["last_activity_attempt_utc"] = event["finished_utc"]
    state["last_activity_status"] = event["status"]
    if event["status"] == "COMPLETE":
        state["last_activity_end_ts"] = int(end)
        state["last_activity_end_utc"] = iso(end)
        state["activity_complete_windows"] = int(state.get("activity_complete_windows", 0)) + 1
        state["activity_failed_windows"] = int(state.get("activity_failed_windows", 0))
        state["activity_rows_total"] = int(state.get("activity_rows_total", 0)) + int(
            receipt.get("row_count") or 0)
        state["last_activity_new_rows"] = int(receipt.get("row_count") or 0)
    else:
        state["activity_failed_windows"] = int(state.get("activity_failed_windows", 0)) + 1
        state["last_activity_new_rows"] = 0
    write_json(STATE_PATH, state)
    return event


def _refresh_universe(state: dict[str, Any], refresh_seconds: int) -> dict[str, Any]:
    now = int(time.time())
    last = state.get("last_universe_refresh_ts")
    if last is not None and now - int(last) < int(refresh_seconds) and state.get("universe_rows"):
        return {"status": state.get("universe_status", "REUSED"), "rows": state["universe_rows"]}
    events: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    status = "COMPLETE"
    for page in range(MAX_PAGES):
        offset = page * 100
        url = (
            "https://gamma-api.polymarket.com/events?tag_slug=weather&closed=false"
            f"&limit=100&offset={offset}&order=volume24hr&ascending=false"
        )
        raw_path = UNIVERSE_RAW / f"UNIVERSE_{now}_PAGE_{page}.json"
        payload, meta = _curl_json(url, raw_path, timeout=60)
        pages.append({"page": page, "offset": offset, **meta})
        if payload is None:
            status = "DATA_INCOMPLETE"
            break
        if not isinstance(payload, list):
            pages[-1]["status"] = "INVALID_PAYLOAD"
            status = "DATA_INCOMPLETE"
            break
        events.extend(item for item in payload if isinstance(item, dict))
        if len(payload) < 100:
            break
    else:
        status = "DATA_INCOMPLETE"
        pages.append({"page": MAX_PAGES, "offset": MAX_PAGES * 100,
                      "status": "PAGE_CEILING_REACHED"})
    try:
        rows, digest = extract_active_temperature_rows(events)
    except Exception as exc:
        rows, digest = [], None
        status = "DATA_INCOMPLETE"
        pages.append({"status": "NORMALIZATION_ERROR", "error": f"{type(exc).__name__}: {exc}"})
    record = {
        "kind": "UNIVERSE_SNAPSHOT",
        "snapshot_ts": now,
        "snapshot_utc": iso(now),
        "status": status,
        "events": len(events),
        "rows": len(rows),
        "tokens": len({row["token"] for row in rows}),
        "universe_sha256": digest,
        "pages": pages,
    }
    append_jsonl(UNIVERSE_EVENTS, record)
    state["last_universe_refresh_ts"] = now
    state["last_universe_refresh_utc"] = iso(now)
    state["universe_status"] = status
    state["universe_rows"] = rows
    state["universe_sha256"] = digest
    write_json(BASE / "LATEST_UNIVERSE.json", {"record": record, "rows": rows})
    write_json(STATE_PATH, state)
    return {"status": status, "rows": rows, **record}


def _snapshot_books(state: dict[str, Any], *, trigger: str, config: dict[str, Any]) -> dict[str, Any]:
    universe = state.get("universe_rows") or []
    tokens = [str(row["token"]) for row in universe]
    now = int(time.time())
    started = time.time()
    snapshot_id = f"{now}_{int(started * 1000)}"
    all_books: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    for index in range(0, len(tokens), BOOK_BATCH):
        chunk = tokens[index:index + BOOK_BATCH]
        raw_path = BOOK_RAW / f"{snapshot_id}_CHUNK_{index // BOOK_BATCH}.json"
        payload, meta = _curl_json(
            "https://clob.polymarket.com/books", raw_path,
            post=[{"token_id": token} for token in chunk], timeout=90,
        )
        chunks.append({"index": index // BOOK_BATCH, "requested": len(chunk), **meta})
        if payload is None:
            chunks[-1]["status"] = "DATA_INCOMPLETE"
            continue
        if not isinstance(payload, list):
            chunks[-1]["status"] = "INVALID_PAYLOAD"
            continue
        chunks[-1]["status"] = "COMPLETE"
        all_books.extend(item for item in payload if isinstance(item, dict))
    try:
        normalized = normalize_book_snapshot(tokens, all_books)
    except Exception as exc:
        normalized = {"status": "INVALID", "requested": len(tokens), "returned": 0,
                      "missing": tokens, "rows": []}
        chunks.append({"status": "NORMALIZATION_ERROR", "error": f"{type(exc).__name__}: {exc}"})
    chunk_failures = sum(1 for row in chunks if row.get("status") != "COMPLETE")
    status = normalized["status"]
    if chunk_failures:
        status = "DATA_INCOMPLETE" if normalized["returned"] == 0 else "PARTIAL_DATA_INCOMPLETE"
    received = time.time()
    event = {
        "kind": "BOOK_SNAPSHOT",
        "snapshot_id": snapshot_id,
        "snapshot_ts": now,
        "snapshot_utc": iso(now),
        "started_utc": iso(started),
        "received_utc": iso(received),
        "duration_seconds": round(received - started, 3),
        "trigger": trigger,
        "status": status,
        "universe_sha256": state.get("universe_sha256"),
        "requested": normalized["requested"],
        "returned": normalized["returned"],
        "missing": normalized["missing"],
        "chunks": chunks,
        "rows_file": str(BOOK_ROWS.relative_to(BASE)),
    }
    for row in normalized["rows"]:
        append_jsonl(BOOK_ROWS, {
            "snapshot_id": snapshot_id,
            "snapshot_ts": now,
            "received_ts": received,
            "trigger": trigger,
            "universe_sha256": state.get("universe_sha256"),
            "book": row,
        })
    append_jsonl(BOOK_EVENTS, event)
    state["last_book_snapshot_ts"] = now
    state["last_book_snapshot_utc"] = iso(now)
    state["last_book_snapshot_status"] = status
    state["last_book_snapshot_returned"] = normalized["returned"]
    state["last_book_snapshot_requested"] = normalized["requested"]
    state["book_snapshot_count"] = int(state.get("book_snapshot_count", 0)) + 1
    write_json(STATE_PATH, state)
    return event


def main() -> int:
    """Launch the observer at most once; a terminal marker blocks every retry."""
    if terminal_blocks_start(TERMINAL_PATH):
        print(json.dumps({"status": "TERMINAL_ALREADY_PRESENT",
                          "terminal": str(TERMINAL_PATH)}, sort_keys=True))
        return 0
    try:
        with single_instance_lock(LOCK_PATH):
            if terminal_blocks_start(TERMINAL_PATH):
                print(json.dumps({"status": "TERMINAL_ALREADY_PRESENT",
                                  "terminal": str(TERMINAL_PATH)}, sort_keys=True))
                return 0
            return run_observer()
    except RuntimeError as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, sort_keys=True))
        return 2


def run_observer() -> int:
    global STOP
    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)
    for path in (ACTIVITY_RAW, UNIVERSE_RAW, BOOK_RAW, WINDOWS, LOGS):
        path.mkdir(parents=True, exist_ok=True)
    prereg = _load_prereg()
    _check_inputs(prereg)
    start_ts = int(prereg["window"]["start_ts"])
    max_end_ts = int(prereg["window"]["max_end_ts"])
    lookback_start_ts = int(prereg["window"]["lookback_start_ts"])
    poll_seconds = int(prereg["budget"]["activity_poll_seconds"])
    universe_seconds = int(prereg["budget"]["universe_refresh_seconds"])
    snapshot_seconds = int(prereg["budget"]["book_snapshot_seconds"])
    min_trigger_seconds = int(prereg["budget"]["activity_trigger_min_seconds"])
    pages = int(prereg["budget"]["activity_pages_per_window"])
    min_disk = int(prereg["budget"]["min_disk_free_gib"]) * 1024**3
    max_rss = int(prereg["budget"]["peak_rss_mib_ceiling"]) * 1024**2
    state = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {
        "schema": "poly_weather.h090_observer_state.v1",
        "status": "RUNNING",
        "started_utc": iso(),
        "start_ts": start_ts,
        "start_utc": iso(start_ts),
        "max_end_ts": max_end_ts,
        "max_end_utc": iso(max_end_ts),
        "lookback_start_ts": lookback_start_ts,
        "lookback_start_utc": iso(lookback_start_ts),
        "last_activity_end_ts": lookback_start_ts,
        "activity_complete_windows": 0,
        "activity_failed_windows": 0,
        "activity_rows_total": 0,
        "last_activity_new_rows": 0,
        "book_snapshot_count": 0,
        "last_book_snapshot_ts": None,
        "universe_rows": [],
        "universe_status": "NOT_STARTED",
    }
    state.update({"status": "RUNNING", "pid": os.getpid(), "updated_utc": iso()})
    write_json(STATE_PATH, state)
    append_jsonl(OBSERVER_EVENTS, {"kind": "START", "utc": iso(), "pid": os.getpid(),
                                   "start_ts": start_ts, "max_end_ts": max_end_ts})

    while not STOP and int(time.time()) < max_end_ts:
        now = int(time.time())
        # Boot phase: close the gap from the frozen Stage-CJ end to the new
        # analysis start in 12-hour chunks.  A single 77-hour request exceeded
        # the activity pagination cap; the failed partials remain preserved.
        if not state.get("boot_complete"):
            boot_end = next_boot_end(
                int(state.get("last_activity_end_ts", lookback_start_ts)),
                start_ts,
                int(prereg["budget"].get("boot_chunk_seconds", 43200)),
            )
            if boot_end is not None:
                boot = _run_activity_window(
                    floor=int(state.get("last_activity_end_ts", lookback_start_ts)),
                    end=boot_end, label="BOOT", pages=pages, state=state)
                state["boot_status"] = boot.get("status")
                state["boot_complete"] = (
                    boot.get("status") == "COMPLETE"
                    and int(state.get("last_activity_end_ts", lookback_start_ts)) >= start_ts
                )
                write_json(STATE_PATH, state)
                if boot.get("status") != "COMPLETE":
                    sleep_interruptible(60)
                continue
            state["boot_complete"] = True
            state["boot_status"] = "COMPLETE"
            write_json(STATE_PATH, state)
        if not forward_ready(now=now, start=start_ts, boot_complete=bool(state.get("boot_complete"))):
            sleep_interruptible(min(poll_seconds, max(1, start_ts - now)))
            continue
        if (not state.get("universe_rows")
                or state.get("last_universe_refresh_ts") is None
                or now - int(state.get("last_universe_refresh_ts")) >= universe_seconds):
            _refresh_universe(state, universe_seconds)
        end = next_analysis_end(int(state.get("last_activity_end_ts", start_ts)),
                                max_end_ts, now)
        activity_new = False
        if end is not None:
            event = _run_activity_window(
                floor=int(state.get("last_activity_end_ts", start_ts)),
                end=end, label="FORWARD", pages=pages, state=state)
            activity_new = event.get("status") == "COMPLETE" and int(event.get("row_count") or 0) > 0
        last_snapshot = state.get("last_book_snapshot_ts")
        if (int(time.time()) < max_end_ts
                and snapshot_due(now, last_snapshot, activity_new,
                                 snapshot_seconds, min_trigger_seconds)):
            guard = resource_guard(
                observed_disk_free=shutil.disk_usage(BASE).free,
                observed_rss=maxrss_bytes(), min_disk=min_disk, max_rss=max_rss)
            if guard:
                state["status"] = "STOPPED_RESOURCE_GUARD"
                state["stop_reason"] = guard
                state["stopped_utc"] = iso()
                write_json(STATE_PATH, state)
                append_jsonl(OBSERVER_EVENTS, {"kind": "RESOURCE_STOP", "utc": iso(),
                                               "reason": guard, "disk_free": shutil.disk_usage(BASE).free,
                                               "maxrss": maxrss_bytes()})
                write_terminal(TERMINAL_PATH, status="STOPPED_RESOURCE_GUARD",
                               stop_reason=guard, pid=os.getpid())
                return 0
            _snapshot_books(state, trigger="ACTIVITY" if activity_new else "PERIODIC",
                            config=prereg["budget"])
        state.update({"status": "RUNNING", "updated_utc": iso(),
                      "disk_free_bytes": shutil.disk_usage(BASE).free,
                      "maxrss_bytes": maxrss_bytes()})
        write_json(STATE_PATH, state)
        sleep_interruptible(min(poll_seconds, max(1, max_end_ts - int(time.time()))))

    if STOP:
        state.update({"status": "STOPPED_BY_SIGNAL", "stop_reason": "SIGNAL",
                      "stopped_utc": iso(), "updated_utc": iso()})
        append_jsonl(OBSERVER_EVENTS, {"kind": "STOP", "utc": iso(), "reason": "SIGNAL"})
        write_terminal(TERMINAL_PATH, status="STOPPED_BY_SIGNAL",
                       stop_reason="SIGNAL", pid=os.getpid())
    elif int(time.time()) >= max_end_ts:
        # Final activity close. No book write is permitted after the frozen end.
        last = int(state.get("last_activity_end_ts", max_end_ts))
        if last < max_end_ts:
            _run_activity_window(floor=last, end=max_end_ts, label="FINAL",
                                 pages=pages, state=state)
        windows = [json.loads(line) for line in ACTIVITY_EVENTS.read_text(
            encoding="utf-8").splitlines() if line.strip()]
        try:
            union_audit = finalize_activity_union(
                windows, artifact=BASE, lookback_start_ts=lookback_start_ts,
                max_end_ts=max_end_ts, union_path=ACTIVITY_UNION_PATH,
                audit_path=ACTIVITY_UNION_AUDIT_PATH)
            terminal_status = "COMPLETE"
            stop_reason = "TIME_LIMIT_REACHED"
        except Exception as exc:
            terminal_status = "DATA_INCOMPLETE"
            stop_reason = f"ACTIVITY_UNION_{type(exc).__name__}"
            union_audit = {
                "schema": "poly_weather.independent_activity_union.v1",
                "status": "DATA_INCOMPLETE",
                "error": str(exc)[:1000],
            }
            write_json(ACTIVITY_UNION_AUDIT_PATH, union_audit)
        state.update({"status": terminal_status, "stop_reason": stop_reason,
                      "stopped_utc": iso(), "updated_utc": iso(),
                      "disk_free_bytes": shutil.disk_usage(BASE).free,
                      "maxrss_bytes": maxrss_bytes(),
                      "activity_union_status": union_audit.get("status")})
        append_jsonl(OBSERVER_EVENTS, {"kind": terminal_status, "utc": iso(),
                                       "stop_reason": stop_reason})
        write_terminal(TERMINAL_PATH, status=terminal_status,
                       stop_reason=stop_reason, pid=os.getpid())
    write_json(STATE_PATH, state)
    print(json.dumps(state, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
