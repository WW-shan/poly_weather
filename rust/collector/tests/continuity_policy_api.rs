//! Every evidence-producing library entry point must require an explicit
//! continuity policy. These tests pin the typed boundary that replaced the
//! former silent `false`/`exchange_sequence_required` defaults.

use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::coverage::scan_journal;
use polyweather_collector::execution::{simulate_records, SimulationSpec};
use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookSnapshot, FeeSchedule, Level, LevelChange, MarketMetadata, OutcomeLeg, Side,
};
use polyweather_collector::replay::{replay_records, ReplayClock};
use rust_decimal::Decimal;
use std::str::FromStr;
use tempfile::tempdir;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

fn market() -> MarketMetadata {
    MarketMetadata {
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
    }
}

fn book_records(sequence: Option<u64>) -> Vec<polyweather_collector::journal::JournalRecord> {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&path, "continuity-policy-api").expect("writer");
    let epoch = MembershipJournal::new("continuity-policy-api", 100)
        .append(100, None, None, MembershipReason::Startup, vec![market()])
        .expect("epoch")
        .expect("new epoch");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(BookSnapshot {
                token_id: "token".to_string(),
                exchange_ts_ms: 1_000,
                sequence,
                hash: None,
                bids: vec![Level {
                    price: d("0.40"),
                    size: d("10"),
                }],
                asks: vec![Level {
                    price: d("0.60"),
                    size: d("10"),
                }],
                tick_size: Some(d("0.01")),
                min_order_size: Some(d("5")),
                market: Some("0xabc".to_string()),
                neg_risk: Some(false),
                version: None,
                last_trade_price: None,
            }),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer.finish("test").expect("finish");
    read_journal(&path).expect("records")
}

#[test]
fn replay_applies_the_explicit_public_hash_policy() {
    let records = book_records(Some(1));

    let diagnostic = replay_records(
        ReplayClock::Receive,
        &records,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("diagnostic replay");
    assert_eq!(diagnostic.execution_ready_tokens(), 1);

    let strict = replay_records(
        ReplayClock::Receive,
        &records,
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect("strict replay");
    assert_eq!(
        strict.execution_ready_tokens(),
        0,
        "an unverified public hash must not be execution-ready under the profile policy"
    );
    assert_eq!(
        strict.continuity_policy(),
        ContinuityPolicy::PublicHashBboResyncV1,
        "the replay engine derives its policy from the required argument"
    );
}

#[test]
fn exchange_sequence_policy_rejects_an_unsequenced_book() {
    let records = book_records(None);
    let engine = replay_records(
        ReplayClock::Receive,
        &records,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("sequence-policy replay");
    assert_eq!(
        engine.execution_ready_tokens(),
        0,
        "an unsequenced snapshot must not be execution-ready when exchange sequence is required"
    );
    let view = engine.snapshot("token").expect("snapshot view");
    assert!(view.repair_required);
    assert!(!view.execution_ready);
}

#[test]
fn debounced_touch_mismatch_is_not_execution_ready() {
    use polyweather_collector::book::BookCache;
    use polyweather_collector::model::BookDelta;

    let mut books = BookCache::new(10);
    books.register("token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    let snapshot = BookSnapshot {
        token_id: "token".to_string(),
        exchange_ts_ms: 1_000,
        sequence: Some(1),
        hash: None,
        bids: vec![Level {
            price: d("0.40"),
            size: d("10"),
        }],
        asks: vec![Level {
            price: d("0.60"),
            size: d("10"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: Some("0xabc".to_string()),
        neg_risk: Some(false),
        version: None,
        last_trade_price: None,
    };
    assert!(
        books
            .apply_snapshot(&snapshot, 1_000, 0, 1)
            .expect("snapshot")
            .applied
    );
    let delta = BookDelta {
        token_id: "token".to_string(),
        exchange_ts_ms: 1_100,
        sequence: Some(2),
        hash: None,
        best_bid: Some(d("0.39")),
        best_ask: Some(d("0.60")),
        changes: vec![LevelChange {
            side: Side::Buy,
            price: d("0.40"),
            size: d("9"),
        }],
    };
    assert!(
        books
            .apply_delta(&delta, 1_100, 0, 1)
            .expect("delta")
            .applied
    );
    let view = books.snapshot("token").expect("view");
    assert!(
        view.pending_mismatch,
        "the mismatching touch must be pending"
    );
    assert!(
        !view.execution_ready,
        "execution must not consume a debounced but unconfirmed touch"
    );
}

#[test]
fn coverage_applies_the_explicit_public_hash_policy() {
    let records = book_records(Some(1));

    let diagnostic = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("diagnostic scan");
    assert!(diagnostic.facts.replay_fidelity_pass);

    let strict = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect("strict scan");
    assert_eq!(strict.facts.unready_at_end_legs, 1);
    assert!(!strict.facts.replay_fidelity_pass);
    assert_eq!(strict.continuity_policy, "public_hash_bbo_resync_v1");
    assert!(strict.hash_verification_required);
}

#[test]
fn execution_refuses_an_unverified_book_under_the_public_hash_policy() {
    let records = book_records(Some(1));

    let error = simulate_records(
        SimulationSpec {
            records: &records,
            token_id: "token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect_err("an unverified book must not support a simulated fill");
    assert!(
        error.to_string().contains("repair"),
        "the refusal must name the unusable book, got: {error}"
    );
}
