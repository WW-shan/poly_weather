from __future__ import annotations

import json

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
