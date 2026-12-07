use polyweather_collector::book::BookCache;
use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::clob::parse_market_frame;
use polyweather_collector::journal::EventPayload;
use polyweather_collector::model::{
    BookDelta, BookSnapshot, Level, LevelChange, RestRepair, Side, TickSizeChange,
};
use rust_decimal::Decimal;
use serde_json::json;
use std::str::FromStr;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

fn snapshot() -> BookSnapshot {
    BookSnapshot {
        token_id: "token".to_string(),
        exchange_ts_ms: 1_000,
        sequence: None,
        // SHA-1 of the canonical orderbook summary payload with the hash
        // field cleared. This is the same server-compatible shape used by
        // the exchange's book hash.
        hash: Some("136b14ab13391e3d70772d444d1474bd332deb45".to_string()),
        market: Some("0xabc".to_string()),
        neg_risk: Some(false),
        version: None,
        last_trade_price: Some(String::new()),
        bids: vec![
            Level {
                price: d("0.39"),
                size: d("7"),
            },
            Level {
                price: d("0.40"),
                size: d("5"),
            },
        ],
        asks: vec![
            Level {
                price: d("0.46"),
                size: d("9"),
            },
            Level {
                price: d("0.45"),
                size: d("8"),
            },
        ],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
    }
}

fn delta(ts: i64, hash: &str, price: &str, size: &str) -> BookDelta {
    BookDelta {
        token_id: "token".to_string(),
        exchange_ts_ms: ts,
        sequence: None,
        hash: Some(hash.to_string()),
        best_bid: Some(d("0.41")),
        best_ask: Some(d("0.45")),
        changes: vec![LevelChange {
            price: d(price),
            size: d(size),
            side: Side::Buy,
        }],
    }
}

#[test]
fn verifies_exchange_orderbook_summary_hash_for_snapshot_and_delta() {
    let mut books = BookCache::new(10);
    books.register("token", 0, 1, None, None, None);
    let result = books
        .apply_snapshot(&snapshot(), 1_000, 0, 1)
        .expect("snapshot");
    assert!(result.applied);
    assert!(!result
        .reason
        .as_deref()
        .is_some_and(|reason| reason == "snapshot_hash_mismatch"));
    let stats = books.stats();
    assert_eq!(stats.hash_verified_snapshots, 1);
    assert_eq!(stats.hash_unverified_snapshots, 0);
    assert_eq!(stats.hash_mismatches, 0);

    let result = books
        .apply_delta(
            &delta(
                1_100,
                "c505a9bd9656ecf310acee60d3086aa259c69cc3",
                "0.41",
                "3",
            ),
            1_100,
            0,
            1,
        )
        .expect("verified delta");
    assert!(result.applied);
    assert_eq!(result.reason.as_deref(), None);
    let stats = books.stats();
    assert_eq!(stats.hash_verified_deltas, 1);
    assert_eq!(stats.hash_unverified_deltas, 0);
    assert_eq!(stats.bbo_verified_deltas, 1);
    assert_eq!(stats.hash_mismatches, 0);

    let result = books
        .apply_delta(&delta(1_200, "deadbeef", "0.42", "1"), 1_200, 0, 1)
        .expect("mismatching delta");
    assert!(result.applied);
    assert_eq!(result.reason.as_deref(), Some("hash_mismatch"));
    let stats = books.stats();
    assert_eq!(stats.hash_mismatches, 1);
    assert!(books.snapshot("token").expect("view").repair_required);
}

#[test]
fn a_snapshot_without_hash_context_is_unverified_not_verified() {
    let mut books = BookCache::new(10);
    books.register("token", 0, 1, None, None, None);
    let mut snapshot = snapshot();
    snapshot.market = None;
    let result = books
        .apply_snapshot(&snapshot, 1_000, 0, 1)
        .expect("snapshot");
    assert!(result.applied);
    let stats = books.stats();
    assert_eq!(stats.hash_verified_snapshots, 0);
    assert_eq!(stats.hash_unverified_snapshots, 1);
}

#[test]
fn parses_and_verifies_a_real_shaped_book_event_without_persisting_min_size() {
    let raw = json!({
        "event_type": "book",
        "asset_id": "token",
        "market": "0xabc",
        "timestamp": "1000",
        "hash": "2e78d36bbc77a9ac9796dcc386003683d8b8cd88",
        "last_trade_price": "",
        "tick_size": "0.01",
        "version": "v2",
        "bids": [
            {"price": "0.39", "size": "7"},
            {"price": "0.40", "size": "5"}
        ],
        "asks": [
            {"price": "0.46", "size": "9"},
            {"price": "0.45", "size": "8"}
        ]
    })
    .to_string();
    let frame = parse_market_frame(&raw, 1_000).expect("frame");
    let EventPayload::BookSnapshot(snapshot) = &frame.events[0].payload else {
        panic!("expected snapshot");
    };
    let mut books = BookCache::new(10);
    books.register("token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    books.set_market_context("token", "0xabc", Some(true));
    let result = books
        .apply_snapshot(snapshot, 1_000, 0, 1)
        .expect("snapshot");
    assert!(result.applied);
    assert_eq!(books.stats().hash_verified_snapshots, 1);
    assert_eq!(books.stats().hash_unverified_snapshots, 0);
}

#[test]
fn coverage_accumulates_verified_hash_and_bbo_denominators() {
    use polyweather_collector::coverage::scan_journal;
    use polyweather_collector::journal::{read_journal, JournalWriter};
    use polyweather_collector::membership::{MembershipJournal, MembershipReason};
    use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg};
    use tempfile::tempdir;

    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&path, "hash-coverage").expect("writer");
    let mut membership = MembershipJournal::new("hash-coverage", 100);
    let market = MarketMetadata {
        condition_id: "0xabc".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: Some(true),
        fee_schedule: Some(FeeSchedule {
            rate: d("0.01"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: "token".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    };
    let epoch = membership
        .append(100, None, None, MembershipReason::Startup, vec![market])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(BookSnapshot {
                token_id: "token".to_string(),
                exchange_ts_ms: 1_000,
                sequence: None,
                hash: Some("2e78d36bbc77a9ac9796dcc386003683d8b8cd88".to_string()),
                market: Some("0xabc".to_string()),
                neg_risk: None,
                version: Some("v2".to_string()),
                last_trade_price: Some(String::new()),
                bids: vec![
                    Level {
                        price: d("0.39"),
                        size: d("7"),
                    },
                    Level {
                        price: d("0.40"),
                        size: d("5"),
                    },
                ],
                asks: vec![
                    Level {
                        price: d("0.46"),
                        size: d("9"),
                    },
                    Level {
                        price: d("0.45"),
                        size: d("8"),
                    },
                ],
                tick_size: Some(d("0.01")),
                min_order_size: Some(d("5")),
            }),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(BookDelta {
                token_id: "token".to_string(),
                exchange_ts_ms: 1_100,
                sequence: None,
                hash: Some("1f3ee8eea478f6b53c51e441fc899f93606c896b".to_string()),
                best_bid: Some(d("0.41")),
                best_ask: Some(d("0.45")),
                changes: vec![LevelChange {
                    price: d("0.41"),
                    size: d("3"),
                    side: Side::Buy,
                }],
            }),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("delta");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("records");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("coverage");
    let continuity = scan.facts.sequence_continuity;
    assert_eq!(continuity.hash_verified_snapshots, 1);
    assert_eq!(continuity.hash_verified_deltas, 1);
    assert_eq!(continuity.bbo_verified_deltas, 1);
    assert_eq!(continuity.hash_mismatches, 0);
}

#[test]
fn a_trade_updates_the_last_trade_price_for_every_leg_in_the_condition() {
    let mut books = BookCache::new(10);
    for token in ["a", "b"] {
        books.register(token, 0, 1, Some(d("0.01")), Some(d("5")), None);
        books.set_market_context(token, "0xabc", Some(true));
    }
    let mut snapshot = snapshot();
    snapshot.token_id = "b".to_string();
    snapshot.hash = Some("d421736a6f00455b28b557ef9a04df080f3b1c46".to_string());
    snapshot.neg_risk = Some(true);
    snapshot.version = Some("v2".to_string());
    snapshot.last_trade_price = Some("0.500".to_string());
    let result = books
        .apply_snapshot(&snapshot, 1_000, 0, 1)
        .expect("snapshot");
    assert!(result.applied);
    assert_eq!(books.stats().hash_verified_snapshots, 1);

    books.set_last_trade_price("a", d("0.600"), 1_100);
    let result = books
        .apply_delta(
            &BookDelta {
                token_id: "b".to_string(),
                exchange_ts_ms: 1_200,
                sequence: None,
                hash: Some("3cdcdc1e5767a6ae9b6950a0d7b15ce71c4634e4".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![LevelChange {
                    price: d("0.40"),
                    size: d("3"),
                    side: Side::Buy,
                }],
            },
            1_200,
            0,
            1,
        )
        .expect("delta");
    assert!(result.applied);
    assert_eq!(result.reason.as_deref(), None);
    assert_eq!(books.stats().hash_verified_deltas, 1);
}

#[test]
fn unverified_hash_book_is_not_execution_ready_under_public_hash_policy() {
    let mut books = BookCache::new(10);
    books.set_require_hash_verification(true);
    books.register("token", 0, 1, None, None, None);
    let mut unverified = snapshot();
    unverified.hash = None;
    let result = books
        .apply_snapshot(&unverified, 1_000, 0, 1)
        .expect("unverified snapshot");
    assert!(result.applied);
    let view = books.snapshot("token").expect("view");
    assert!(view.ready);
    assert!(
        view.repair_required,
        "a missing hash must fail closed when the public hash policy is active"
    );
    assert_eq!(result.reason.as_deref(), Some("snapshot_hash_unverified"));

    let result = books
        .apply_snapshot(&snapshot(), 1_000, 0, 1)
        .expect("verified replacement");
    assert!(result.applied);
    let view = books.snapshot("token").expect("view");
    assert!(view.ready);
    assert!(
        !view.repair_required,
        "a verified full-depth snapshot must restore execution readiness"
    );
}

#[test]
fn tick_change_requires_a_later_verified_event() {
    let mut books = BookCache::new(10);
    books.set_require_hash_verification(true);
    books.register("token", 0, 1, None, None, None);
    books
        .apply_snapshot(&snapshot(), 1_000, 0, 1)
        .expect("snapshot");
    assert_eq!(books.stats().hash_context_pending_tokens, 0);

    let change = TickSizeChange {
        token_id: "token".to_string(),
        exchange_ts_ms: 1_000,
        old_tick_size: Some(d("0.01")),
        new_tick_size: d("0.001"),
    };
    let result = books
        .apply_tick_size_change(&change, 1_000, 0, 1)
        .expect("tick change");
    assert!(result.applied);
    assert_eq!(books.stats().hash_context_pending_tokens, 1);
    assert!(
        books.snapshot("token").expect("view").repair_required,
        "the tick change changes the hash context and must fail closed until re-proven"
    );

    let mut replacement = snapshot();
    replacement.tick_size = Some(d("0.001"));
    replacement.hash = Some("b852a7722ce7bd19d7f92965511fb534fc17448f".to_string());
    let result = books
        .apply_snapshot(&replacement, 1_000, 0, 1)
        .expect("verified snapshot after tick change");
    assert!(result.applied, "{result:?}");
    assert_eq!(books.stats().hash_context_pending_tokens, 0);
    assert!(!books.snapshot("token").expect("view").repair_required);
}

#[test]
fn empty_rest_repair_success_is_not_continuity_evidence() {
    use polyweather_collector::coverage::scan_journal;
    use polyweather_collector::journal::{read_journal, JournalWriter};
    use polyweather_collector::membership::{MembershipJournal, MembershipReason};
    use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg};
    use tempfile::tempdir;

    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&path, "rest-repair-evidence").expect("writer");
    let mut membership = MembershipJournal::new("rest-repair-evidence", 100);
    let market = MarketMetadata {
        condition_id: "0xabc".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: Some(false),
        fee_schedule: Some(FeeSchedule {
            rate: d("0.01"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: "token".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    };
    let epoch = membership
        .append(100, None, None, MembershipReason::Startup, vec![market])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::RestRepair(RestRepair {
                shard: 0,
                token_ids: vec!["token".to_string()],
                received_at_ms: 200,
                trigger: Some("periodic_resync".to_string()),
                ok: true,
                error: None,
                returned_token_ids: Vec::new(),
                applied_token_ids: Vec::new(),
            }),
            200,
            200,
            Some(0),
            1,
        )
        .expect("empty repair");
    writer
        .append(
            EventPayload::BookSnapshot(BookSnapshot {
                token_id: "token".to_string(),
                exchange_ts_ms: 300,
                sequence: Some(1),
                hash: None,
                market: Some("0xabc".to_string()),
                neg_risk: Some(false),
                version: None,
                last_trade_price: None,
                bids: Vec::new(),
                asks: Vec::new(),
                tick_size: Some(d("0.01")),
                min_order_size: Some(d("5")),
            }),
            300,
            300,
            Some(0),
            1,
        )
        .expect("repair snapshot");
    writer
        .append(
            EventPayload::RestRepair(RestRepair {
                shard: 0,
                token_ids: vec!["token".to_string()],
                received_at_ms: 300,
                trigger: Some("periodic_resync".to_string()),
                ok: true,
                error: None,
                returned_token_ids: vec!["token".to_string()],
                applied_token_ids: vec!["token".to_string()],
            }),
            300,
            300,
            Some(0),
            1,
        )
        .expect("applied repair");
    writer
        .append(
            EventPayload::RestRepair(RestRepair {
                shard: 0,
                token_ids: vec!["token".to_string()],
                received_at_ms: 400,
                trigger: Some("periodic_resync".to_string()),
                ok: true,
                error: None,
                returned_token_ids: vec!["token".to_string()],
                applied_token_ids: vec!["token".to_string()],
            }),
            400,
            400,
            Some(0),
            1,
        )
        .expect("unbacked repair claim");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("records");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("coverage");
    assert_eq!(scan.rest_repair_events, 3);
    assert_eq!(scan.rest_repair_failed_events, 0);
    assert_eq!(scan.rest_repair_returned_token_events, 2);
    assert_eq!(scan.rest_repair_applied_token_events, 1);
    assert_eq!(scan.rest_repair_periodic_applied_token_events, 1);
    assert_eq!(scan.rest_repair_unbacked_applied_token_events, 1);
}

#[test]
fn execution_simulator_refuses_unverified_hash_book_under_public_policy() {
    use polyweather_collector::execution::{ExecutionSimulator, OrderIntent, QueueModel};
    use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg};

    let market = MarketMetadata {
        condition_id: "0xabc".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: Some(false),
        fee_schedule: Some(FeeSchedule {
            rate: d("0.01"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: "token".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    };
    let mut simulator =
        ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(Decimal::ONE));
    simulator.set_continuity_policy(ContinuityPolicy::PublicHashBboResyncV1);
    simulator.register_market(&market);
    let mut unverified = snapshot();
    unverified.hash = None;
    simulator
        .apply_snapshot(&unverified, 1_000, 0, 1)
        .expect("unverified snapshot");
    let error = simulator
        .submit_order(OrderIntent {
            order_id: "order".to_string(),
            condition_id: "0xabc".to_string(),
            token_id: "token".to_string(),
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            created_at_ms: 1_000,
            latency_ms: 0,
            cancel_at_ms: None,
        })
        .expect_err("execution must refuse an unverified book");
    assert!(error.to_string().contains("repair"));
}

#[test]
fn rest_parser_preserves_lexical_scale_for_hash_inputs() {
    use polyweather_collector::public_api::parse_books_response;
    let payload = json!([{
        "asset_id": "token",
        "timestamp": "1000",
        "hash": "30931e8cf4f37680368fbd4bc8e3a20cee2dc0ef",
        "market": "0xabc",
        "neg_risk": false,
        "version": "v2",
        "last_trade_price": "0.630",
        "bids": [{"price": "0.390", "size": "7.00"}],
        "asks": [{"price": "0.450", "size": "8.00"}],
        "tick_size": "0.010",
        "min_order_size": "5.00"
    }]);
    let books = parse_books_response(&payload).expect("parse books");
    assert_eq!(books.len(), 1);
    let mut cache = BookCache::new(10);
    cache.register("token", 0, 1, None, None, None);
    let result = cache
        .apply_snapshot(&books[0], 1_000, 0, 1)
        .expect("snapshot");
    assert!(result.applied);
    assert_eq!(
        cache.stats().hash_verified_snapshots,
        1,
        "the exact server strings, including trailing zeros and raw last_trade_price, must survive parsing"
    );
}

#[test]
fn verifies_a_current_rest_sample_that_includes_version() {
    use polyweather_collector::public_api::parse_books_response;
    // Captured from the public CLOB `/book` endpoint on 2026-12-08. The
    // exchange hash matches only when the payload includes `version`.
    let payload = json!([{
        "market": "0x010ac50908a8663039a217e3c0b3ba1447000000000000000000000000000000",
        "asset_id": "471341206812661712241547185831859866947958511748816921468378271699404062720",
        "timestamp": "1796672018815",
        "hash": "fd3687b55b9a12da3db4bc20389229044c7cb604",
        "bids": [],
        "asks": [],
        "min_order_size": "5",
        "tick_size": "0.001",
        "neg_risk": false,
        "last_trade_price": "0.001",
        "version": "v2"
    }]);
    let books = parse_books_response(&payload).expect("parse books");
    let mut cache = BookCache::new(10);
    cache.register(&books[0].token_id, 0, 1, None, None, None);
    let result = cache
        .apply_snapshot(&books[0], 1_796_672_018_815, 0, 1)
        .expect("snapshot");
    assert!(result.applied);
    assert_eq!(cache.stats().hash_verified_snapshots, 1);
    assert_eq!(cache.stats().hash_mismatches, 0);
}

#[test]
fn metadata_hash_context_changes_require_a_verified_event() {
    let mut books = BookCache::new(10);
    books.set_require_hash_verification(true);
    books.register("token", 0, 1, None, None, None);
    books
        .apply_snapshot(&snapshot(), 1_000, 0, 1)
        .expect("snapshot");
    assert_eq!(books.stats().hash_context_pending_tokens, 0);

    books.register("token", 0, 1, Some(d("0.001")), Some(d("6")), None);
    books.set_market_context("token", "0xabc", Some(true));
    assert_eq!(
        books.stats().hash_context_pending_tokens,
        1,
        "metadata tick/min/neg-risk changes must invalidate hash context"
    );
    assert!(
        books.snapshot("token").expect("view").repair_required,
        "unverified metadata context must fail closed for execution"
    );

    let mut replacement = snapshot();
    replacement.tick_size = Some(d("0.001"));
    replacement.min_order_size = Some(d("6"));
    replacement.neg_risk = Some(true);
    replacement.hash = Some("4acca795937b9b3d1fa1f57f23751463e3f29f04".to_string());
    let result = books
        .apply_snapshot(&replacement, 1_000, 0, 1)
        .expect("verified metadata snapshot");
    assert!(result.applied);
    assert_eq!(books.stats().hash_context_pending_tokens, 0);
    assert!(!books.snapshot("token").expect("view").repair_required);
}

#[test]
fn replay_cli_applies_the_profile_hash_continuity_policy() {
    use polyweather_collector::journal::JournalWriter;
    use polyweather_collector::membership::{MembershipJournal, MembershipReason};
    use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg};
    use serde_json::Value;
    use std::path::PathBuf;
    use tempfile::tempdir;

    let dir = tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&journal, "replay-policy").expect("writer");
    let market = MarketMetadata {
        condition_id: "0xabc".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: Some(false),
        fee_schedule: Some(FeeSchedule {
            rate: d("0"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: false,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: "token".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    };
    let epoch = MembershipJournal::new("replay-policy", 100)
        .append(100, None, None, MembershipReason::Startup, vec![market])
        .expect("membership")
        .expect("new epoch");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    let mut unverified = snapshot();
    unverified.hash = None;
    writer
        .append(
            EventPayload::BookSnapshot(unverified),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot record");
    writer.finish("test").expect("finish");

    let profile = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../profiles/weather.toml")
        .canonicalize()
        .expect("profile path");
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_polyweather-collector"))
        .arg("replay")
        .arg("--events")
        .arg(&journal)
        .arg("--token")
        .arg("token")
        .arg("--profile")
        .arg(&profile)
        .output()
        .expect("run replay");
    assert!(
        output.status.success(),
        "replay failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report: Value = serde_json::from_slice(&output.stdout).expect("replay JSON");
    assert_eq!(
        report["continuity_policy"],
        Value::String("public_hash_bbo_resync_v1".to_string())
    );
    assert_eq!(report["journal_verified"], Value::Bool(true));
    assert_eq!(report["hash_verification_required"], Value::Bool(true));
    assert_eq!(
        report["snapshots"]["token"]["repair_required"],
        Value::Bool(true),
        "an unverified book must not look replay/execution-ready under the profile policy"
    );
    assert_eq!(
        report["snapshots"]["token"]["execution_ready"],
        Value::Bool(false),
        "the report must expose execution readiness separately from structural book readiness"
    );
    assert_eq!(
        report["summary"]["execution_ready_tokens"],
        Value::from(0),
        "an unverified book must not be counted as execution-ready"
    );
    assert_eq!(
        report["summary"]["hash_unverified_snapshots"],
        Value::from(1),
        "the replay report must carry the unverified snapshot denominator"
    );
    assert_eq!(report["summary"]["hash_mismatches"], Value::from(0));
}

#[test]
fn library_replay_entry_points_apply_hash_verification() {
    use polyweather_collector::journal::{read_journal, JournalWriter};
    use polyweather_collector::membership::{MembershipJournal, MembershipReason};
    use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg};
    use polyweather_collector::replay::{replay_journal_path, replay_records, ReplayClock};
    use tempfile::tempdir;

    let dir = tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&journal, "replay-policy-library").expect("writer");
    let market = MarketMetadata {
        condition_id: "0xabc".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: Some(false),
        fee_schedule: Some(FeeSchedule {
            rate: d("0"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: false,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: "token".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    };
    let epoch = MembershipJournal::new("replay-policy-library", 100)
        .append(100, None, None, MembershipReason::Startup, vec![market])
        .expect("membership")
        .expect("new epoch");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    let mut unverified = snapshot();
    unverified.hash = None;
    writer
        .append(
            EventPayload::BookSnapshot(unverified),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot record");
    writer.finish("test").expect("finish");

    let journal_engine = replay_journal_path(
        ReplayClock::Receive,
        &journal,
        100,
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect("journal replay");
    assert!(
        journal_engine
            .snapshot("token")
            .expect("journal view")
            .repair_required
    );

    let records = read_journal(&journal).expect("read journal");
    let record_engine = replay_records(
        ReplayClock::Receive,
        &records,
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect("record replay");
    assert!(
        record_engine
            .snapshot("token")
            .expect("record view")
            .repair_required
    );
}

#[test]
fn unverified_snapshot_cannot_back_a_rest_repair_applied_claim() {
    use polyweather_collector::coverage::scan_journal_with_postrun;
    use polyweather_collector::journal::{read_journal, JournalWriter};
    use polyweather_collector::membership::{MembershipJournal, MembershipReason};
    use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg, RestRepair};
    use tempfile::tempdir;

    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&path, "unverified-repair-backing").expect("writer");
    let market = MarketMetadata {
        condition_id: "0xabc".to_string(),
        event_slug: "event".to_string(),
        slug: "market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: Some(false),
        fee_schedule: Some(FeeSchedule {
            rate: d("0"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: false,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: "token".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    };
    let epoch = MembershipJournal::new("unverified-repair-backing", 100)
        .append(100, None, None, MembershipReason::Startup, vec![market])
        .expect("membership")
        .expect("new epoch");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    let mut unverified = snapshot();
    unverified.hash = None;
    writer
        .append(EventPayload::BookSnapshot(unverified), 300, 300, Some(0), 1)
        .expect("snapshot record");
    writer
        .append(
            EventPayload::RestRepair(RestRepair {
                shard: 0,
                token_ids: vec!["token".to_string()],
                received_at_ms: 300,
                trigger: Some("periodic_resync".to_string()),
                ok: true,
                error: None,
                returned_token_ids: vec!["token".to_string()],
                applied_token_ids: vec!["token".to_string()],
            }),
            300,
            300,
            Some(0),
            1,
        )
        .expect("repair record");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read journal");
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        None,
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect("strict scan");
    assert_eq!(scan.rest_repair_returned_token_events, 1);
    assert_eq!(
        scan.rest_repair_applied_token_events, 0,
        "a hash-unverified snapshot must not back an applied repair claim"
    );
    assert_eq!(
        scan.rest_repair_unbacked_applied_token_events, 1,
        "the repair claim must be visible as unbacked"
    );
}
