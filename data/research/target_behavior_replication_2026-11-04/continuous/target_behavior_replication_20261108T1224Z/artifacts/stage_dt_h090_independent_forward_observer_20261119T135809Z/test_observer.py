from __future__ import annotations

import json
from pathlib import Path

import pytest

import observer


def _receipt(**overrides):
    row = {
        "complete": True,
        "published": True,
        "cap_hit": False,
        "errors": [],
        "cross_page_duplicate_count": 0,
        "floor": 100,
        "end": 200,
        "row_count": 3,
        "data_sha256": "a" * 64,
    }
    row.update(overrides)
    return row


def test_activity_receipt_accepts_only_complete_bound_window():
    assert observer.activity_receipt_ok(_receipt(), 100, 200)
    assert not observer.activity_receipt_ok(_receipt(complete=False), 100, 200)
    assert not observer.activity_receipt_ok(_receipt(published=False), 100, 200)


def test_activity_receipt_rejects_cap_duplicate_error_or_boundary_mismatch():
    assert not observer.activity_receipt_ok(_receipt(cap_hit=True), 100, 200)
    assert not observer.activity_receipt_ok(_receipt(cross_page_duplicate_count=1), 100, 200)
    assert not observer.activity_receipt_ok(_receipt(errors=["x"]), 100, 200)
    assert not observer.activity_receipt_ok(_receipt(floor=99), 100, 200)
    assert not observer.activity_receipt_ok(_receipt(end=201), 100, 200)


def test_extract_active_temperature_rows_filters_non_temperature_and_inactive():
    events = [
        {
            "slug": "highest-temperature-in-london-on-november-16-2026",
            "markets": [
                {"active": True, "closed": False, "acceptingOrders": True,
                 "conditionId": "0xabc", "clobTokenIds": json.dumps(["yes", "no"]),
                 "groupItemTitle": "18C", "orderPriceMinTickSize": "0.01",
                 "orderMinSize": "5", "endDate": "2026-11-16T12:00:00Z"},
                {"active": False, "closed": False, "acceptingOrders": True,
                 "conditionId": "0xoff", "clobTokenIds": json.dumps(["x", "y"])},
            ],
        },
        {
            "slug": "where-will-2026-rank-among-hottest-years-on-record",
            "markets": [{"active": True, "closed": False, "acceptingOrders": True,
                         "conditionId": "0xother", "clobTokenIds": json.dumps(["a", "b"])}],
        },
    ]
    rows, digest = observer.extract_active_temperature_rows(events)
    assert [row["token"] for row in rows] == ["no", "yes"]
    assert digest == observer.canonical_digest(rows)
    assert {row["condition_id"] for row in rows} == {"0xabc"}


def test_snapshot_records_missing_books_as_partial_and_keeps_present_rows():
    requested = ["a", "b", "c"]
    payload = [
        {"asset_id": "a", "market": "0x1", "timestamp": "1000",
         "bids": [{"price": "0.4", "size": "5"}],
         "asks": [{"price": "0.5", "size": "7"}]},
        {"asset_id": "c", "market": "0x3", "timestamp": "1000",
         "bids": [], "asks": []},
    ]
    result = observer.normalize_book_snapshot(requested, payload)
    assert result["status"] == "PARTIAL_EMPTY_OR_MISSING"
    assert result["returned"] == 2
    assert result["missing"] == ["b"]
    assert [row["asset_id"] for row in result["rows"]] == ["a", "c"]
    assert result["rows"][0]["best_bid"] == "0.4"
    assert result["rows"][1]["best_bid"] is None


def test_resource_guard_blocks_low_disk_or_high_rss():
    assert observer.resource_guard(observed_disk_free=51 * 1024**3, observed_rss=100 * 1024**2,
                                   min_disk=50 * 1024**3, max_rss=1024 * 1024**2) is None
    assert observer.resource_guard(observed_disk_free=49 * 1024**3, observed_rss=100 * 1024**2,
                                   min_disk=50 * 1024**3, max_rss=1024 * 1024**2) == "DISK_FLOOR"
    assert observer.resource_guard(observed_disk_free=51 * 1024**3, observed_rss=1025 * 1024**2,
                                   min_disk=50 * 1024**3, max_rss=1024 * 1024**2) == "RSS_CEILING"


def test_snapshot_schedule_uses_periodic_and_activity_triggers_with_a_minimum():
    assert observer.snapshot_due(1000, None, False, 300, 60) is True
    assert observer.snapshot_due(1059, 1000, False, 300, 60) is False
    assert observer.snapshot_due(1060, 1000, True, 300, 60) is True
    assert observer.snapshot_due(1299, 1000, False, 300, 60) is False
    assert observer.snapshot_due(1300, 1000, False, 300, 60) is True


def test_next_analysis_end_is_bounded_and_monotone():
    assert observer.next_analysis_end(100, 500, 99) is None
    assert observer.next_analysis_end(100, 500, 101) == 101
    assert observer.next_analysis_end(100, 500, 999) == 500
    assert observer.next_analysis_end(500, 500, 999) is None


def test_boot_windows_are_chunked_at_the_boundary():
    assert observer.next_boot_end(100, 1000, 36000) == 1000
    assert observer.next_boot_end(100, 1000, 100) == 200
    assert observer.next_boot_end(1000, 1000, 100) is None


def test_forward_is_blocked_until_start_and_boot_completion():
    assert observer.forward_ready(now=999, start=1000, boot_complete=True) is False
    assert observer.forward_ready(now=1000, start=1000, boot_complete=False) is False
    assert observer.forward_ready(now=1001, start=1000, boot_complete=False) is False
    assert observer.forward_ready(now=1001, start=1000, boot_complete=True) is True


def test_terminal_marker_blocks_every_restart(tmp_path):
    terminal = tmp_path / "TERMINAL.json"
    observer.write_terminal(terminal, status="COMPLETE", stop_reason="TIME_LIMIT_REACHED")

    assert observer.terminal_blocks_start(terminal) is True
    assert json.loads(terminal.read_text()) == {
        "schema": "poly_weather.independent_observer_terminal.v1",
        "status": "COMPLETE",
        "stop_reason": "TIME_LIMIT_REACHED",
        "pid": None,
    }


def test_terminal_marker_is_absent_on_first_start(tmp_path):
    assert observer.terminal_blocks_start(tmp_path / "TERMINAL.json") is False


def test_data_incomplete_terminal_marker_blocks_restart(tmp_path):
    terminal = tmp_path / "TERMINAL.json"
    observer.write_terminal(terminal, status="DATA_INCOMPLETE", stop_reason="UNION_GAP")

    assert observer.terminal_blocks_start(terminal) is True


def test_single_instance_lock_rejects_a_concurrent_observer(tmp_path):
    lock_path = tmp_path / "OBSERVER.lock"
    with observer.single_instance_lock(lock_path):
        with pytest.raises(RuntimeError, match="already running"):
            with observer.single_instance_lock(lock_path):
                pass


def test_main_is_a_noop_after_terminal_marker(monkeypatch, tmp_path):
    terminal = tmp_path / "TERMINAL.json"
    observer.write_terminal(terminal, status="COMPLETE", stop_reason="TIME_LIMIT_REACHED")
    monkeypatch.setattr(observer, "TERMINAL_PATH", terminal)
    monkeypatch.setattr(observer, "LOCK_PATH", tmp_path / "OBSERVER.lock")

    assert observer.main() == 0
    assert not (tmp_path / "OBSERVER_EVENTS.jsonl").exists()


def _activity_row(ts, tx, condition="0xcond", action="TRADE", asset="yes", side="BUY"):
    return {
        "timestamp": ts,
        "transactionHash": tx,
        "conditionId": condition,
        "type": action,
        "asset": asset,
        "side": side,
        "size": 5.0,
        "price": 0.4,
        "outcomeIndex": 1,
        "outcome": "Yes",
        "eventSlug": "event",
    }


def _window_file(artifact, floor, end, rows, stem=None):
    path = artifact / "raw/activity" / f"{stem or f'W_{floor}_{end}'}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return {
        "status": "COMPLETE",
        "floor": floor,
        "end": end,
        "data_path": str(path.relative_to(artifact)),
        "data_sha256": observer.sha(path),
        "row_count": len(rows),
        "receipt": _receipt(floor=floor, end=end, row_count=len(rows)),
    }


def test_activity_union_deduplicates_inclusive_window_boundaries(tmp_path):
    shared = _activity_row(200, "0xshared")
    windows = [
        _window_file(tmp_path, 100, 200, [_activity_row(150, "0xa"), shared]),
        _window_file(tmp_path, 200, 300, [shared, _activity_row(250, "0xb")]),
    ]

    union, audit = observer.build_activity_union(
        windows, artifact=tmp_path, lookback_start_ts=100, max_end_ts=300)

    assert [row["transactionHash"] for row in union] == ["0xa", "0xshared", "0xb"]
    assert audit["status"] == "COMPLETE"
    assert audit["raw_row_occurrences"] == 4
    assert audit["boundary_duplicate_occurrences"] == 1
    assert audit["deduplicated_rows"] == 3


def test_activity_union_keeps_distinct_fills_with_same_coarse_identity(tmp_path):
    first = _activity_row(150, "0xsame", action="TRADE", asset="yes", side="BUY")
    second = dict(first, size=7.0, price=0.5, usdcSize=3.5)
    windows = [
        _window_file(tmp_path, 100, 200, [first, second]),
    ]

    union, audit = observer.build_activity_union(
        windows, artifact=tmp_path, lookback_start_ts=100, max_end_ts=200)

    assert len(union) == 2
    assert audit["deduplicated_rows"] == 2
    assert audit["metadata_conflict_occurrences"] == 0


def test_activity_union_rejects_a_coverage_gap(tmp_path):
    windows = [
        _window_file(tmp_path, 100, 200, [_activity_row(150, "0xa")]),
        _window_file(tmp_path, 201, 300, [_activity_row(250, "0xb")]),
    ]

    with pytest.raises(ValueError, match="coverage gap"):
        observer.build_activity_union(
            windows, artifact=tmp_path, lookback_start_ts=100, max_end_ts=300)


def test_activity_union_uses_complete_retry_after_failed_attempt(tmp_path):
    complete = _window_file(tmp_path, 100, 200, [_activity_row(150, "0xa")])
    failed = dict(complete)
    failed["status"] = "DATA_INCOMPLETE"
    failed["receipt"] = _receipt(complete=False, floor=100, end=200)

    union, audit = observer.build_activity_union(
        [failed, complete], artifact=tmp_path, lookback_start_ts=100, max_end_ts=200)

    assert [row["transactionHash"] for row in union] == ["0xa"]
    assert audit["complete_windows"] == 1
    assert audit["ignored_incomplete_attempts"] == 1


def test_finalize_activity_union_writes_rows_and_audit(tmp_path):
    windows = [
        _window_file(tmp_path, 100, 200, [_activity_row(150, "0xa")]),
        _window_file(tmp_path, 200, 300, [_activity_row(250, "0xb")]),
    ]
    union_path = tmp_path / "ACTIVITY_UNION.jsonl"
    audit_path = tmp_path / "ACTIVITY_UNION_AUDIT.json"

    audit = observer.finalize_activity_union(
        windows, artifact=tmp_path, lookback_start_ts=100, max_end_ts=300,
        union_path=union_path, audit_path=audit_path)

    rows = [json.loads(line) for line in union_path.read_text().splitlines()]
    assert [row["transactionHash"] for row in rows] == ["0xa", "0xb"]
    assert json.loads(audit_path.read_text()) == audit
    assert audit["status"] == "COMPLETE"
