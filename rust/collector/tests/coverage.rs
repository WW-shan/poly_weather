use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::coverage::{
    measure_storage, scan_journal, scan_journal_path, scan_journal_with_postrun,
    IndependentDenominators, TradeDenominatorBasis,
};
use polyweather_collector::denominators::DenominatorWindow;
use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookDelta, BookSnapshot, CatalogPollEvent, FeeSchedule, Gap, Heartbeat, Level, LevelChange,
    LifecycleEvent, LifecycleState, MarketMetadata, OutcomeLeg, PublicTrade, PublicTradeSource,
    SettlementEvent, Side, TickSizeChange, TimestampMs, TradeSweepEvent,
};
use polyweather_collector::postrun::{
    PostrunResolution, PostrunResolutionEvidence, PostrunResolutionStatus, POSTRUN_SCHEMA,
};
use rust_decimal::Decimal;
use std::path::PathBuf;
use std::str::FromStr;
use tempfile::tempdir;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

fn market() -> MarketMetadata {
    MarketMetadata {
        condition_id: "condition-1".to_string(),
        event_slug: "weather-event".to_string(),
        slug: "weather-market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: None,
        fee_schedule: Some(FeeSchedule {
            rate: d("0.05"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: vec![
            OutcomeLeg {
                token_id: "token-1".to_string(),
                outcome_index: 0,
                label: "YES".to_string(),
            },
            OutcomeLeg {
                token_id: "token-2".to_string(),
                outcome_index: 1,
                label: "NO".to_string(),
            },
        ],
        observed_at_ms: 100,
        source: "test".to_string(),
    }
}

fn book(token: &str, ts: TimestampMs) -> BookSnapshot {
    BookSnapshot {
        token_id: token.to_string(),
        exchange_ts_ms: ts,
        sequence: Some(ts as u64),
        hash: Some(format!("h-{ts}")),
        bids: vec![Level {
            price: d("0.40"),
            size: d("5"),
        }],
        asks: vec![Level {
            price: d("0.45"),
            size: d("5"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    }
}

fn one_leg_market(condition_id: &str, event_slug: &str, token_id: &str) -> MarketMetadata {
    MarketMetadata {
        condition_id: condition_id.to_string(),
        event_slug: event_slug.to_string(),
        slug: format!("{condition_id}-slug"),
        question: format!("{condition_id} question?"),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: None,
        fee_schedule: Some(FeeSchedule {
            rate: d("0.05"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: vec![OutcomeLeg {
            token_id: token_id.to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        }],
        observed_at_ms: 100,
        source: "test".to_string(),
    }
}

#[test]
fn coverage_measures_ready_and_gap_intervals_per_leg() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&path, "coverage-session").expect("writer");
    let mut membership = MembershipJournal::new("coverage-session", 100_000);
    let epoch = membership
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot 1a");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-2", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot 1b");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::Gap(Gap {
                    token_id: token.to_string(),
                    shard: 0,
                    generation: 1,
                    reason: "test".to_string(),
                    exchange_ts_ms: 120_000,
                    // Synthetic gap, not a sequence jump: no exchange
                    // sequence to report for either end of the hole.
                    expected_sequence: None,
                    observed_sequence: None,
                }),
                120_000,
                120_000,
                Some(0),
                1,
            )
            .expect("gap");
    }
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 130_000)),
            130_000,
            130_000,
            Some(0),
            1,
        )
        .expect("snapshot 2a");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-2", 130_000)),
            130_000,
            130_000,
            Some(0),
            1,
        )
        .expect("snapshot 2b");
    writer
        .append(
            EventPayload::PublicTrade(polyweather_collector::model::PublicTrade {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 140_000,
                price: d("0.40"),
                size: d("1"),
                side: Side::Sell,
                trade_id: None,
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            140_000,
            140_000,
            Some(0),
            1,
        )
        .expect("trade");
    writer
        .append(
            EventPayload::PublicTrade(polyweather_collector::model::PublicTrade {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 141_000,
                price: d("0.41"),
                size: d("2"),
                side: Side::Buy,
                trade_id: None,
                source: polyweather_collector::model::PublicTradeSource::ClobWs,
            }),
            141_000,
            141_000,
            Some(0),
            1,
        )
        .expect("ws signal trade");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 150_000,
                source: "test".to_string(),
            }),
            150_000,
            150_000,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Settlement(polyweather_collector::model::SettlementEvent {
                condition_id: "condition-1".to_string(),
                winning_token_id: "token-1".to_string(),
                resolved_at_ms: 150_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            150_001,
            150_000,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let denominators = IndependentDenominators::new(
        1,
        1,
        "independent public Data API condition re-sweep test".to_string(),
        "a".repeat(64),
        150_002,
        "coverage-session".to_string(),
        DenominatorWindow {
            started_at_ms: 100_000,
            ended_at_ms: 150_001,
        },
    )
    .expect("denominators");
    let scan = scan_journal(
        &records,
        Some(&denominators),
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.admitted_legs, 2);
    assert_eq!(scan.facts.metadata_complete_legs, 2);
    assert_eq!(scan.facts.public_trades, 1);
    assert_eq!(scan.facts.settled_legs, 2);
    assert_eq!(scan.facts.active_event_clusters, 0);
    assert_eq!(scan.facts.lifecycle_closes_observed, 1);
    assert_eq!(scan.facts.lifecycle_closes_expected, 1);
    assert_eq!(scan.facts.leg_active_ms, 100_000);
    assert_eq!(scan.facts.leg_ready_ms, 60_000);
    assert_eq!(scan.facts.unresolved_gap_seconds, 10);
    assert!(scan.facts.replay_pass);
    assert!(scan.facts.membership_monotonic);
    assert_eq!(
        scan.trade_denominator_basis,
        TradeDenominatorBasis::IndependentSupplied
    );
    let streamed = scan_journal_path(
        &path,
        Some(&denominators),
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("streaming scan");
    assert_eq!(streamed.facts, scan.facts);
}

#[test]
fn coverage_reports_unsequenced_book_events_without_claiming_continuity() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("unsequenced-book.jsonl");
    let session = "unsequenced-book-session";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: None,
                hash: Some("unsequenced-delta".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![LevelChange {
                    price: d("0.40"),
                    size: d("4"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("unsequenced delta");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(scan.facts.sequence_continuity.applied_snapshots, 1);
    assert_eq!(scan.facts.sequence_continuity.sequenced_snapshots, 1);
    assert_eq!(scan.facts.sequence_continuity.applied_deltas, 1);
    assert_eq!(scan.facts.sequence_continuity.sequenced_deltas, 0);
    assert!(!scan.facts.sequence_continuity.proven());
}

#[test]
fn coverage_counts_a_queued_delta_applied_while_the_snapshot_lands() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("queued-delta.jsonl");
    let session = "queued-delta-session";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    // This delta arrives before its snapshot and is therefore queued, then
    // applied when the snapshot lands. It has no exchange sequence.
    writer
        .append(
            EventPayload::BookDelta(BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: None,
                hash: Some("queued-unsequenced".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![LevelChange {
                    price: d("0.40"),
                    size: d("4"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("queued delta");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            130_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 140_000,
                sequence: Some(110_001),
                hash: Some("later-sequenced".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![LevelChange {
                    price: d("0.40"),
                    size: d("3"),
                    side: Side::Buy,
                }],
            }),
            140_000,
            140_000,
            Some(0),
            1,
        )
        .expect("later sequenced delta");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.sequence_continuity.applied_snapshots, 1);
    assert_eq!(scan.facts.sequence_continuity.sequenced_snapshots, 1);
    assert_eq!(scan.facts.sequence_continuity.applied_deltas, 2);
    assert_eq!(scan.facts.sequence_continuity.sequenced_deltas, 1);
    assert_eq!(
        scan.facts.sequence_continuity.sequence_gaps, 1,
        "a delta-before-snapshot hole is a continuity gap even without a sequence number"
    );
    assert!(!scan.facts.sequence_continuity.proven());
}

#[test]
fn coverage_counts_a_sequence_jump_even_without_a_separate_gap_record() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("sequence-jump.jsonl");
    let session = "sequence-jump-session";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: Some(110_002),
                hash: Some("jump".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![LevelChange {
                    price: d("0.40"),
                    size: d("4"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("sequence jump");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(scan.facts.sequence_continuity.sequence_gaps, 1);
    assert!(!scan.facts.sequence_continuity.proven());
}

#[test]
fn settled_legs_require_exact_settlement_not_a_closed_lifecycle_alone() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("exact-settlement.jsonl");
    let mut writer = JournalWriter::create(&path, "exact-settlement-session").expect("writer");
    let mut second = market();
    second.condition_id = "condition-2".to_string();
    second.event_slug = "weather-event-2".to_string();
    second.slug = "weather-market-2".to_string();
    second.outcomes[0].token_id = "token-3".to_string();
    second.outcomes[1].token_id = "token-4".to_string();
    let epoch = MembershipJournal::new("exact-settlement-session", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market(), second],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    // A public close is lifecycle evidence, but it is not an exact winner.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-2".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 150,
                source: "test".to_string(),
            }),
            150,
            150,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 160,
                source: "test".to_string(),
            }),
            160,
            160,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Settlement(polyweather_collector::model::SettlementEvent {
                condition_id: "condition-1".to_string(),
                winning_token_id: "token-1".to_string(),
                resolved_at_ms: 160,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            161,
            160,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.lifecycle_closes_observed, 2);
    assert_eq!(scan.facts.settled_legs, 2);
}

#[test]
fn active_event_clusters_exclude_a_market_closed_during_the_window() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("active-event-clusters.jsonl");
    let mut writer = JournalWriter::create(&path, "active-event-clusters-session").expect("writer");
    let epoch = MembershipJournal::new("active-event-clusters-session", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![
                market(),
                one_leg_market("condition-2", "second-event", "token-3"),
            ],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-2".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 200,
                source: "test".to_string(),
            }),
            200,
            200,
            None,
            1,
        )
        .expect("close");
    writer.finish("test").expect("finish");

    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(scan.facts.active_event_clusters, 1);
}

#[test]
fn storage_measurement_reports_gzip_ratio_and_growth() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("sample.jsonl");
    std::fs::write(&path, "{\"a\":1}\n".repeat(2000)).expect("write");
    let storage =
        measure_storage(&[PathBuf::from(&path)], 2, 24 * 60 * 60 * 1_000).expect("measure");
    assert!(storage.logical_bytes > 1_000);
    assert!(storage.compressed_bytes > 0);
    assert!(storage.compressed_bytes < storage.logical_bytes);
    assert!(storage.growth_bytes_per_day >= storage.compressed_bytes);
    assert_eq!(storage.projected_7d_bytes, storage.growth_bytes_per_day * 7);
    assert_eq!(
        storage.projected_14d_bytes,
        storage.growth_bytes_per_day * 14
    );
}

#[test]
fn completed_trade_sweep_supplies_the_self_audit_denominator() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("trade-sweep.jsonl");
    let mut writer = JournalWriter::create(&path, "trade-sweep-session").expect("writer");
    let epoch = MembershipJournal::new("trade-sweep-session", 100)
        .append(100, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    for (ts, size) in [(200, "1"), (201, "2")] {
        writer
            .append(
                EventPayload::PublicTrade(PublicTrade {
                    token_id: "token-1".to_string(),
                    exchange_ts_ms: ts,
                    price: d("0.4"),
                    size: d(size),
                    side: Side::Sell,
                    trade_id: Some(format!("trade-{ts}")),
                    source: PublicTradeSource::DataApi,
                }),
                ts,
                ts,
                None,
                1,
            )
            .expect("trade");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 100,
                ended_at_ms: 220,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 1,
                trades_written: 2,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 0,
                out_of_scope_rows: 0,
            }),
            220,
            220,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.public_trades, 2);
    assert_eq!(scan.facts.expected_public_trades, 2);
    assert_eq!(scan.facts.trade_sweeps_total, 1);
    assert_eq!(scan.facts.trade_sweeps_complete, 1);
    assert_eq!(
        scan.trade_denominator_basis,
        TradeDenominatorBasis::DerivedObserved
    );
}

#[test]
fn false_truncated_field_is_omitted_to_preserve_old_journal_hashes() {
    let event = TradeSweepEvent {
        started_at_ms: 100,
        ended_at_ms: 220,
        conditions: 1,
        succeeded: 1,
        failed: 0,
        pages: 1,
        trades_written: 2,
        invalid_rows: 0,
        complete: true,
        truncated: false,
        interrupted: false,
        dropped_below_since_ms: 0,
        dedup_suppressed: 0,
        ambiguous_identity_rows: 0,
        out_of_scope_rows: 0,
    };
    let encoded = serde_json::to_string(&event).expect("serialize");
    assert!(!encoded.contains("truncated"));
    let truncated = TradeSweepEvent {
        truncated: true,
        interrupted: false,
        ..event
    };
    let encoded = serde_json::to_string(&truncated).expect("serialize truncated");
    assert!(encoded.contains("\"truncated\":true"));
}

#[test]
fn zero_dropped_below_since_is_omitted_to_preserve_old_journal_hashes() {
    let event = TradeSweepEvent {
        started_at_ms: 100,
        ended_at_ms: 220,
        conditions: 1,
        succeeded: 1,
        failed: 0,
        pages: 1,
        trades_written: 2,
        invalid_rows: 0,
        complete: true,
        truncated: false,
        interrupted: false,
        dropped_below_since_ms: 0,
        dedup_suppressed: 0,
        ambiguous_identity_rows: 0,
        out_of_scope_rows: 0,
    };
    let encoded = serde_json::to_string(&event).expect("serialize");
    assert!(
        !encoded.contains("dropped_below_since_ms"),
        "a zero drop count must not change the canonical encoding of an old record"
    );
    let dropped = TradeSweepEvent {
        dropped_below_since_ms: 7,
        ..event
    };
    let encoded = serde_json::to_string(&dropped).expect("serialize dropped");
    assert!(encoded.contains("\"dropped_below_since_ms\":7"));
    // A journal written before the field existed must still deserialize.
    let legacy: TradeSweepEvent = serde_json::from_str(
        r#"{"started_at_ms":100,"ended_at_ms":220,"conditions":1,"succeeded":1,"failed":0,"pages":1,"trades_written":2,"invalid_rows":0,"complete":true}"#,
    )
    .expect("legacy record without the new field must deserialize");
    assert_eq!(legacy.dropped_below_since_ms, 0);
    assert!(!legacy.truncated);
}

/// Wire-format only: this proves the field survives serialization. The
/// production wiring that populates it is covered by
/// `a_page_capped_pass_does_not_erase_an_earlier_below_since_drop`.
#[test]
fn a_recorded_below_since_drop_round_trips_through_the_journal() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("dropped-below-since.jsonl");
    let mut writer = JournalWriter::create(&path, "dropped-below-since-session").expect("writer");
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 100,
                ended_at_ms: 220,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 3,
                trades_written: 2,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 4,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 0,
                out_of_scope_rows: 0,
            }),
            220,
            220,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let recovered = records
        .iter()
        .filter_map(|record| match &record.payload {
            EventPayload::TradeSweep(event) => Some(event.dropped_below_since_ms),
            _ => None,
        })
        .collect::<Vec<_>>();
    assert_eq!(
        recovered,
        vec![4],
        "the drop count must survive the journal round trip"
    );
}

#[test]
fn truncated_trade_sweep_never_counts_as_complete() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("truncated-sweep.jsonl");
    let mut writer = JournalWriter::create(&path, "truncated-sweep-session").expect("writer");
    let epoch = MembershipJournal::new("truncated-sweep-session", 100)
        .append(100, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 100,
                ended_at_ms: 220,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 2,
                trades_written: 2_000,
                invalid_rows: 0,
                complete: true,
                truncated: true,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 0,
                out_of_scope_rows: 0,
            }),
            220,
            220,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.trade_sweeps_total, 1);
    assert_eq!(scan.facts.trade_sweeps_complete, 0);
}

#[test]
fn storage_measurement_calculates_ratio_for_compressed_journal() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    let mut writer = JournalWriter::create_compressed(&path, "gzip-storage").expect("writer");
    for n in 0..50 {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("condition-{n}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: 100 + n,
                    source: "test".to_string(),
                }),
                100 + n,
                100 + n,
                None,
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    let storage = measure_storage(&[path], 50, 24 * 60 * 60 * 1_000).expect("measure gzip");
    assert!(storage.logical_bytes > storage.compressed_bytes);
    assert!(storage.compressed_bytes > 0);
    assert!(storage.growth_bytes_per_day > 0);
}

#[test]
fn streaming_coverage_scan_reports_logical_bytes_without_a_second_pass() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("scan-bytes.jsonl.gz");
    let mut writer = JournalWriter::create_compressed(&path, "scan-bytes-session").expect("writer");
    for n in 0..300 {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("condition-{n}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: 100 + n,
                    source: "scan-bytes".to_string(),
                }),
                100 + n,
                100 + n,
                None,
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    let scan = scan_journal_path(
        &path,
        None,
        None,
        100_000,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    let measured =
        measure_storage(std::slice::from_ref(&path), writer.sequence(), 1_000).expect("measure");
    assert_eq!(scan.logical_bytes, measured.logical_bytes);
}

#[test]
fn fast_storage_measurement_matches_full_scan_on_a_gzip_journal() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("fast-storage.jsonl.gz");
    let mut writer =
        JournalWriter::create_compressed(&path, "fast-storage-session").expect("writer");
    for n in 0..200 {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("condition-{n}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: 100 + n,
                    source: "fast-storage".to_string(),
                }),
                100 + n,
                100 + n,
                None,
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    let full = measure_storage(std::slice::from_ref(&path), 200, 3_600_000).expect("full");
    let fast = polyweather_collector::coverage::measure_storage_fast(
        &[path],
        200,
        3_600_000,
        writer.logical_bytes(),
    )
    .expect("fast");
    assert_eq!(fast, full);
}

#[test]
fn coverage_ignores_duplicate_cross_shard_feed_deltas() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("cross-shard.jsonl");
    let mut writer = JournalWriter::create(&path, "cross-shard-session").expect("writer");
    let epoch = MembershipJournal::new("cross-shard-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 2_000)),
                2_000,
                2_000,
                Some(44),
                1,
            )
            .expect("snapshot");
    }
    // A duplicate feed from shard 8 carries an older exchange timestamp for
    // the same token. It must not turn the ready book into a gap.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 500,
                sequence: None,
                hash: None,
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.44"),
                    size: d("1"),
                    side: Side::Sell,
                }],
            }),
            3_000,
            1_000,
            Some(8),
            1,
        )
        .expect("cross-shard delta");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 1,
            }),
            10_000,
            10_000,
            Some(8),
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.unresolved_gap_seconds, 0);
    assert_eq!(scan.facts.leg_active_ms, 18_000);
    assert_eq!(scan.facts.leg_ready_ms, 16_000);
    assert_eq!(scan.facts.touch_mismatch_events, 0);
}

/// Delivery latency is measured from applied owner book deltas: the frames
/// that actually advance the replay book.
#[test]
fn coverage_reports_the_delivery_latency_distribution() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("latency.jsonl");
    let mut writer = JournalWriter::create(&path, "latency-session").expect("writer");
    let epoch = MembershipJournal::new("latency-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 2_000)),
            2_000,
            2_000,
            Some(1),
            1,
        )
        .expect("snapshot");
    // (receive time, exchange timestamp) pairs: 300 ms, 700 ms, 2 s, 20 s.
    // A future exchange timestamp is rejected before it can advance the book,
    // so it is not part of the applied-owner latency distribution.
    let samples: [(TimestampMs, TimestampMs); 4] = [
        (10_300, 10_000),
        (20_700, 20_000),
        (32_000, 30_000),
        (70_000, 50_000),
    ];
    for (index, (received, exchange)) in samples.into_iter().enumerate() {
        writer
            .append(
                EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                    token_id: "token-1".to_string(),
                    exchange_ts_ms: exchange,
                    sequence: None,
                    hash: None,
                    best_bid: Some(d("0.40")),
                    best_ask: Some(d("0.45")),
                    changes: vec![polyweather_collector::model::LevelChange {
                        price: d("0.41"),
                        size: d("1"),
                        side: Side::Buy,
                    }],
                }),
                received,
                exchange,
                Some(1),
                1,
            )
            .unwrap_or_else(|error| panic!("delta {index}: {error}"));
    }
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    let latency = &scan.facts.delivery_latency;
    assert_eq!(latency.samples, 4);
    assert_eq!(latency.negative, 0);
    assert_eq!(latency.max_ms, 20_000);
    assert_eq!(latency.le_100ms, 0);
    assert_eq!(latency.le_500ms, 1);
    assert_eq!(latency.le_1s, 2);
    assert_eq!(latency.le_5s, 3);
    assert_eq!(latency.ge_1s, 2);
    assert_eq!(latency.ge_10s, 1);
    assert_eq!(latency.ge_60s, 0);
    assert_eq!(latency.within_fraction(1_000), d("0.5"));
    assert_eq!(latency.at_least_fraction(10_000), d("0.25"));
}

#[test]
fn coverage_ignores_duplicate_cross_shard_feed_snapshots() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("cross-shard-snapshot.jsonl");
    let mut writer = JournalWriter::create(&path, "cross-shard-snapshot-session").expect("writer");
    let epoch = MembershipJournal::new("cross-shard-snapshot-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 2_000)),
            2_000,
            2_000,
            Some(44),
            1,
        )
        .expect("snapshot");
    // The same public book arrives from a non-owning shard. It is a duplicate
    // delivery, not a data hole; it must not close the ready interval.
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 1_500)),
            3_000,
            1_500,
            Some(8),
            1,
        )
        .expect("cross-shard snapshot");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            10_000,
            10_000,
            Some(8),
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.unresolved_gap_seconds, 0);
    assert_eq!(scan.cross_shard_snapshots, 1);
    assert_eq!(scan.facts.leg_ready_ms, 8_000);
}

#[test]
fn short_leg_startup_latency_is_separate_from_post_first_book_ready_fraction() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("short-startup.jsonl");
    let mut writer = JournalWriter::create(&path, "short-startup-session").expect("writer");
    let epoch = MembershipJournal::new("short-startup-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    // The first usable book arrives 37 seconds after membership. That is a
    // startup-latency fact, not a 37-second hole in the post-first-book
    // ready fraction.
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 137_000)),
            137_000,
            137_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 200_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            200_000,
            200_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.leg_active_ms, 100_000);
    assert_eq!(scan.facts.leg_ready_ms, 63_000);
    assert_eq!(scan.facts.minimum_leg_ready_fraction, Decimal::ONE);
    assert_eq!(scan.facts.max_startup_latency_ms, 37_000);
}

#[test]
fn readiness_uses_the_longest_gap_segment_not_the_sum_of_short_gaps() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("gap-segments.jsonl");
    let mut writer = JournalWriter::create(&path, "gap-segments-session").expect("writer");
    let epoch = MembershipJournal::new("gap-segments-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 100_000)),
                100_000,
                100_000,
                Some(0),
                1,
            )
            .expect("initial snapshot");
    }
    for (gap_at, repaired_at) in [(102_000, 104_000), (106_000, 110_000)] {
        writer
            .append(
                EventPayload::Gap(Gap {
                    token_id: "token-1".to_string(),
                    shard: 0,
                    generation: 1,
                    reason: "test".to_string(),
                    exchange_ts_ms: gap_at,
                    // Synthetic gap, not a sequence jump: no exchange
                    // sequence to report for either end of the hole.
                    expected_sequence: None,
                    observed_sequence: None,
                }),
                gap_at,
                gap_at,
                Some(0),
                1,
            )
            .expect("gap");
        writer
            .append(
                EventPayload::BookSnapshot(book("token-1", repaired_at)),
                repaired_at,
                repaired_at,
                Some(0),
                1,
            )
            .expect("repair");
    }
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 120_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            120_000,
            120_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    // token-1 had two repaired outages: 2s and 4s. The readiness metric is the
    // longest single outage, not the 6s sum; overall unavailability is already
    // represented by the ready fraction.
    assert_eq!(scan.facts.unresolved_gap_seconds, 4);
    assert_eq!(scan.facts.leg_ready_ms, 34_000);
    assert_eq!(scan.gap_reason_counts.get("test"), Some(&2));
    assert!(scan.unready_tokens.is_empty());
}

#[test]
fn postrun_exact_resolution_closes_coverage_without_backdating_book_state() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 2_000)),
                2_000,
                2_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: Some("weather-market".to_string()),
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Settled,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: Some("resolved".to_string()),
            exact_settlement: true,
            winning_token_id: Some("token-1".to_string()),
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.lifecycle_closes_observed, 1);
    assert_eq!(scan.facts.lifecycle_closes_expected, 1);
    assert_eq!(scan.facts.settled_legs, 2);
    assert_eq!(scan.facts.leg_active_ms, 8_000);
    assert_eq!(scan.facts.leg_ready_ms, 6_000);
    assert_eq!(scan.postrun_closes_applied, 1);
    assert_eq!(scan.postrun_settlements_applied, 1);
}

#[test]
fn postrun_resolution_after_the_window_is_not_applied_to_window_coverage() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-after.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-after-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-after-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 30_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-after-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Closed,
            closed: true,
            closed_time_ms: Some(20_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 30_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
    assert_eq!(scan.postrun_closes_applied, 0);
    assert_eq!(scan.postrun_settlements_applied, 0);
}

#[test]
fn incomplete_postrun_evidence_is_refused() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-incomplete.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-incomplete-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-incomplete-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-incomplete-session".to_string(),
        postrun: true,
        conditions: Vec::new(),
        note: "incomplete".to_string(),
        admitted_conditions: 1,
        swept_conditions: 0,
        sweep_complete: false,
    };
    let error = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("incomplete post-run evidence must be refused");
    assert!(
        error.to_string().contains("incomplete or inconsistent"),
        "unexpected error: {error}"
    );
}

#[test]
fn postrun_evidence_must_cover_the_journals_full_admitted_condition_set() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-subset.jsonl");
    let mut other = market();
    other.condition_id = "condition-2".to_string();
    other.outcomes = vec![
        OutcomeLeg {
            token_id: "token-3".to_string(),
            outcome_index: 0,
            label: "YES".to_string(),
        },
        OutcomeLeg {
            token_id: "token-4".to_string(),
            outcome_index: 1,
            label: "NO".to_string(),
        },
    ];
    let mut writer = JournalWriter::create(&path, "postrun-subset-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-subset-session", 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market(), other],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 4,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-subset-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Closed,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "subset".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let error = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("post-run subset must not be accepted");
    assert!(
        error.to_string().contains("journal membership has 2"),
        "unexpected error: {error}"
    );
}

#[test]
fn postrun_close_for_a_non_admitted_condition_is_not_applied() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-non-admitted.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-non-admitted-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-non-admitted-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-non-admitted-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-not-admitted".to_string(),
            slug: None,
            token_ids: vec!["token-x".to_string(), "token-y".to_string()],
            status: PostrunResolutionStatus::Closed,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
    assert_eq!(scan.postrun_closes_applied, 0);
    assert_eq!(scan.postrun_settlements_applied, 0);
}

#[test]
fn postrun_close_does_not_double_count_an_event_time_close() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-duplicate-close.jsonl");
    let mut writer =
        JournalWriter::create(&path, "postrun-duplicate-close-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-duplicate-close-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 5_000,
                source: "test".to_string(),
            }),
            5_000,
            5_000,
            None,
            1,
        )
        .expect("lifecycle close");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-duplicate-close-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Closed,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.lifecycle_closes_observed, 1);
    assert_eq!(scan.postrun_closes_applied, 0);
    assert_eq!(scan.postrun_settlements_applied, 0);
}

#[test]
fn coverage_rejects_postrun_evidence_from_a_different_session() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-wrong-session.jsonl");
    let mut writer = JournalWriter::create(&path, "right-session").expect("writer");
    let epoch = MembershipJournal::new("right-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "wrong-session".to_string(),
        postrun: true,
        conditions: vec![],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    assert!(scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired
    )
    .is_err());
}

#[test]
fn coverage_ignores_postrun_close_without_a_closed_flag() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-not-closed.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-not-closed-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-not-closed-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-not-closed-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Unresolved,
            closed: false,
            closed_time_ms: Some(5_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
    assert_eq!(scan.postrun_closes_applied, 0);
}

#[test]
fn coverage_ignores_postrun_close_with_an_invalid_status() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-invalid.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-invalid-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-invalid-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            10_000,
            10_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-invalid-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Invalid,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
    assert_eq!(scan.postrun_closes_applied, 0);
}

#[test]
fn stale_deltas_do_not_invalidate_an_existing_book() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stale-delta.jsonl");
    let mut writer = JournalWriter::create(&path, "stale-delta-session").expect("writer");
    let epoch = MembershipJournal::new("stale-delta-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 110_000)),
                110_000,
                110_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 109_000,
                sequence: None,
                hash: Some("stale".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.40"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            109_000,
            Some(0),
            1,
        )
        .expect("stale delta");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            130_000,
            130_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.leg_ready_ms, 40_000);
    assert!(scan.gap_reason_counts.is_empty());
    assert!(scan.unready_tokens.is_empty());
}

#[test]
fn touch_mismatch_is_a_repair_signal_not_a_data_readiness_gap() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("touch-repair.jsonl");
    let mut writer = JournalWriter::create(&path, "touch-repair-session").expect("writer");
    let epoch = MembershipJournal::new("touch-repair-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 110_000)),
                110_000,
                110_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: Some(110_001),
                hash: Some("mismatch".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.50"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("delta");
    // A single frame only opens the debounce window. The same mismatch
    // persisting for 250 ms promotes it to repair_required.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_250,
                sequence: Some(110_002),
                hash: Some("mismatch-2".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.50"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_250,
            120_250,
            Some(0),
            1,
        )
        .expect("second delta");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 125_000)),
            125_000,
            125_000,
            Some(0),
            1,
        )
        .expect("repair snapshot");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            130_000,
            130_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.touch_mismatch_events, 2);
    // token-1 has full-depth data [110_000, 130_000] = 20s and token-2 has
    // [110_000, 130_000] = 20s. The 120_250..125_000 `repair_required` span is
    // execution-unusable but not missing data; it is reported separately as
    // `leg_repair_required_ms`. The 250 ms debounce window remains part of
    // data-ready time because the persistent divergence was not known yet.
    assert_eq!(
        scan.facts.leg_ready_ms, 40_000,
        "full-depth data remains ready while repair_required is set"
    );
    assert_eq!(
        scan.leg_repair_required_ms, 4_750,
        "the repair window starts when the debounce promotes the persistent mismatch"
    );
    // The repair snapshot at 125_000 cleared `repair_required`, so token-1 ends
    // the window usable and must not appear in `unready_tokens`.
    assert!(
        scan.unready_tokens.is_empty(),
        "a leg whose repair flag was cleared by a snapshot is usable at the end"
    );
    // The touch mismatch is a repair signal, not a data hole: the full-depth
    // book and every delta are present throughout.
    assert!(
        scan.gap_reason_counts.is_empty(),
        "a repair-required book is not a missing-data gap"
    );
}

#[test]
fn stale_snapshot_is_ignored_instead_of_creating_a_coverage_gap() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stale-snapshot.jsonl");
    let mut writer = JournalWriter::create(&path, "stale-snapshot-session").expect("writer");
    let epoch = MembershipJournal::new("stale-snapshot-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 100_000)),
                100_000,
                100_000,
                Some(0),
                1,
            )
            .expect("initial snapshot");
    }
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 99_000)),
            100_100,
            99_000,
            Some(0),
            1,
        )
        .expect("stale snapshot");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 100_200,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            100_200,
            100_200,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.unresolved_gap_seconds, 0);
    assert_eq!(scan.facts.leg_ready_ms, 400);
}

#[test]
fn replay_fidelity_fails_when_legs_never_became_ready() {
    // `replay_pass` only meant "no membership or book-apply error and at
    // least one record", so committed evidence reported it true alongside
    // 15,194 gaps and thousands of never-ready legs. A journal that cannot be
    // replayed into a coherent book must not satisfy a replay gate.
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("unready.jsonl");
    let mut writer = JournalWriter::create(&path, "session-unready").expect("writer");
    writer
        .append(
            EventPayload::Membership(
                MembershipJournal::new("session-unready", 100)
                    .append(100, None, None, MembershipReason::Startup, vec![market()])
                    .expect("epoch")
                    .expect("new"),
            ),
            100,
            100,
            None,
            1,
        )
        .expect("membership");
    // A gap with no following snapshot: the leg never becomes ready.
    writer
        .append(
            EventPayload::Gap(Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "disconnected".to_string(),
                exchange_ts_ms: 200,
                // Synthetic gap, not a sequence jump: no exchange
                // sequence to report for either end of the hole.
                expected_sequence: None,
                observed_sequence: None,
            }),
            200,
            200,
            Some(0),
            1,
        )
        .expect("gap");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert!(
        !scan.facts.replay_fidelity_pass,
        "a leg that never became ready must not pass replay fidelity"
    );
    assert!(
        !scan.unready_tokens.is_empty(),
        "the unready leg must be reported"
    );
}

#[test]
fn replay_fidelity_passes_for_a_fully_ready_journal() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("ready.jsonl");
    let mut writer = JournalWriter::create(&path, "session-ready").expect("writer");
    writer
        .append(
            EventPayload::Membership(
                MembershipJournal::new("session-ready", 100)
                    .append(100, None, None, MembershipReason::Startup, vec![market()])
                    .expect("epoch")
                    .expect("new"),
            ),
            100,
            100,
            None,
            1,
        )
        .expect("membership");
    for (token, index) in [("token-1", 0u32), ("token-2", 1u32)] {
        writer
            .append(
                EventPayload::BookSnapshot(BookSnapshot {
                    token_id: token.to_string(),
                    exchange_ts_ms: 150,
                    sequence: Some(1),
                    hash: None,
                    tick_size: None,
                    min_order_size: None,
                    bids: vec![Level {
                        price: d("0.40"),
                        size: d("10"),
                    }],
                    asks: vec![Level {
                        price: d("0.60"),
                        size: d("10"),
                    }],
                    market: None,
                    neg_risk: None,
                    version: None,
                    last_trade_price: None,
                }),
                150,
                150,
                Some(index),
                1,
            )
            .expect("snapshot");
    }
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert!(
        scan.facts.replay_fidelity_pass,
        "a journal where every admitted leg is ready must pass replay fidelity"
    );
}

#[test]
fn a_closed_leg_that_never_became_ready_fails_fidelity_and_worst_leg_fraction() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("closed-never-ready.jsonl");
    let mut writer = JournalWriter::create(&path, "closed-never-ready-session").expect("writer");
    let epoch = MembershipJournal::new("closed-never-ready-session", 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![
                market(),
                one_leg_market("condition-2", "second-event", "token-3"),
            ],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 1_000)),
                1_000,
                1_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    // token-3 is admitted and closes after one second without ever receiving
    // a usable book. Its short lifetime must not let the pooled ready-time
    // ratio dilute it out of replay fidelity.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-2".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 2_000,
                source: "gamma".to_string(),
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 1_001_000,
                registered_tokens: 3,
                ready_tokens: 2,
            }),
            1_001_000,
            1_001_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.leg_ready_ms, 2_000_000);
    assert_eq!(scan.facts.leg_active_ms, 2_001_000);
    assert_eq!(scan.facts.minimum_leg_ready_fraction, Decimal::ZERO);
    assert_eq!(scan.facts.never_ready_legs, 1);
    assert_eq!(scan.facts.unready_at_end_legs, 1);
    assert_eq!(scan.unready_tokens, vec!["token-3"]);
    assert!(!scan.facts.replay_fidelity_pass);
}

#[test]
fn out_of_scope_feed_events_do_not_inflate_readiness_denominators() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("out-of-scope.jsonl");
    let mut writer = JournalWriter::create(&path, "out-of-scope-session").expect("writer");
    let epoch = MembershipJournal::new("out-of-scope-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "not-admitted".to_string(),
                exchange_ts_ms: 2_000,
                sequence: None,
                hash: None,
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.40"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            2_000,
            2_000,
            Some(0),
            1,
        )
        .expect("out-of-scope delta");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "not-admitted".to_string(),
                exchange_ts_ms: 3_000,
                price: d("0.50"),
                size: d("1"),
                side: Side::Buy,
                trade_id: Some("trade-1".to_string()),
                source: PublicTradeSource::DataApi,
            }),
            3_000,
            3_000,
            Some(0),
            1,
        )
        .expect("out-of-scope trade");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.replay.out_of_scope_events, 2);
    assert_eq!(scan.facts.out_of_scope_events, 2);
    assert_eq!(scan.facts.book_delta_events, 0);
    assert_eq!(scan.facts.public_trades, 0);
}

#[test]
fn out_of_scope_metadata_and_terminal_events_cannot_create_admitted_legs() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("out-of-scope-terminal.jsonl");
    let mut writer = JournalWriter::create(&path, "out-of-scope-terminal-session").expect("writer");
    let epoch = MembershipJournal::new("out-of-scope-terminal-session", 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::MarketMetadata(one_leg_market(
                "condition-2",
                "not-admitted-event",
                "token-2",
            )),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("out-of-scope metadata");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-2".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 3_000,
                source: "test".to_string(),
            }),
            3_000,
            3_000,
            None,
            1,
        )
        .expect("out-of-scope lifecycle");
    writer
        .append(
            EventPayload::Settlement(polyweather_collector::model::SettlementEvent {
                condition_id: "condition-2".to_string(),
                winning_token_id: "token-2".to_string(),
                resolved_at_ms: 3_000,
                source: "test".to_string(),
            }),
            3_000,
            3_000,
            None,
            1,
        )
        .expect("out-of-scope settlement");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.admitted_legs, 1);
    assert_eq!(scan.facts.settled_legs, 0);
    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
    assert_eq!(scan.replay.out_of_scope_events, 3);
    assert_eq!(scan.facts.out_of_scope_events, 3);
}

#[test]
fn a_late_event_after_close_cannot_add_ready_time() {
    // mark_ready/mark_gap did not check active_end_ms, so a snapshot or delta
    // arriving after a condition closed kept accruing ready_ms while
    // active_ms had already stopped. That inflates the ready fraction.
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("late.jsonl");
    let mut writer = JournalWriter::create(&path, "session-late").expect("writer");
    writer
        .append(
            EventPayload::Membership(
                MembershipJournal::new("session-late", 100)
                    .append(100, None, None, MembershipReason::Startup, vec![market()])
                    .expect("epoch")
                    .expect("new"),
            ),
            100,
            100,
            None,
            1,
        )
        .expect("membership");
    // Both legs become ready at 150.
    for (token, index) in [("token-1", 0u32), ("token-2", 1u32)] {
        writer
            .append(
                EventPayload::BookSnapshot(BookSnapshot {
                    token_id: token.to_string(),
                    exchange_ts_ms: 150,
                    sequence: None,
                    hash: None,
                    bids: vec![Level {
                        price: d("0.40"),
                        size: d("10"),
                    }],
                    asks: vec![Level {
                        price: d("0.60"),
                        size: d("10"),
                    }],
                    tick_size: None,
                    min_order_size: None,
                    market: None,
                    neg_risk: None,
                    version: None,
                    last_trade_price: None,
                }),
                150,
                150,
                Some(index),
                1,
            )
            .expect("snapshot");
    }
    // The condition closes at 200.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 200,
                source: "test".to_string(),
            }),
            200,
            200,
            None,
            1,
        )
        .expect("lifecycle close");
    // A late snapshot arrives at 500, well after the close.
    writer
        .append(
            EventPayload::BookSnapshot(BookSnapshot {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 500,
                sequence: None,
                hash: None,
                bids: vec![Level {
                    price: d("0.41"),
                    size: d("10"),
                }],
                asks: vec![Level {
                    price: d("0.61"),
                    size: d("10"),
                }],
                tick_size: None,
                min_order_size: None,
                market: None,
                neg_risk: None,
                version: None,
                last_trade_price: None,
            }),
            500,
            500,
            Some(0),
            1,
        )
        .expect("late snapshot");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert!(
        scan.facts.leg_ready_ms <= scan.facts.leg_active_ms,
        "ready time must never exceed active time: ready={} active={}",
        scan.facts.leg_ready_ms,
        scan.facts.leg_active_ms
    );
    // 2 legs x 50ms of ready time (150 -> 200) = 100ms.
    assert_eq!(
        scan.facts.leg_ready_ms, 100,
        "the late snapshot must not add ready time after the close"
    );
}

/// The readiness gate reads its own scan loop, not `ReplayEngine`. A duplicate
/// public trade there would inflate `public_trades` and, because the derived
/// denominator is `sweep_trades_written.max(trade_count)`, could make a
/// self-derived `trade_coverage` look better than it is. The duplicate must be
/// excluded from the counted numerator.
#[test]
fn a_duplicate_public_trade_does_not_inflate_the_coverage_trade_count() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("duplicate-trade.jsonl");
    let mut writer = JournalWriter::create(&path, "duplicate-trade-session").expect("writer");
    let epoch = MembershipJournal::new("duplicate-trade-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");

    let trade = PublicTrade {
        token_id: "token-1".to_string(),
        exchange_ts_ms: 2_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Buy,
        trade_id: Some("trade-1".to_string()),
        source: PublicTradeSource::DataApi,
    };
    // Written twice under two different journal sequences, exactly as the
    // overlapping REST repair sweep and a reconnect frame replay would.
    writer
        .append(
            EventPayload::PublicTrade(trade.clone()),
            2_000,
            2_000,
            Some(0),
            1,
        )
        .expect("first trade");
    writer
        .append(EventPayload::PublicTrade(trade), 2_000, 2_000, Some(0), 1)
        .expect("duplicate trade");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.public_trades, 1,
        "the duplicate must not be counted as a second public trade"
    );
    assert_eq!(scan.replay.duplicate_public_trades, 1);
}

/// A genuinely different fill at the same timestamp must survive: dedup keyed
/// on price/size would silently delete real trades.
#[test]
fn a_distinct_public_trade_at_the_same_timestamp_is_not_deduplicated() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("distinct-trades.jsonl");
    let mut writer = JournalWriter::create(&path, "distinct-trades-session").expect("writer");
    let epoch = MembershipJournal::new("distinct-trades-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");

    let first = PublicTrade {
        token_id: "token-1".to_string(),
        exchange_ts_ms: 2_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Buy,
        trade_id: Some("trade-1".to_string()),
        source: PublicTradeSource::DataApi,
    };
    let second = PublicTrade {
        price: d("0.41"),
        ..first.clone()
    };
    writer
        .append(EventPayload::PublicTrade(first), 2_000, 2_000, Some(0), 1)
        .expect("first trade");
    writer
        .append(EventPayload::PublicTrade(second), 2_000, 2_000, Some(0), 1)
        .expect("second trade");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.public_trades, 2);
    assert_eq!(scan.replay.duplicate_public_trades, 0);
}

#[test]
fn a_postrun_close_earlier_than_the_last_book_event_cannot_make_ready_time_exceed_active_time() {
    // Regression: applying real post-run Gamma evidence to the 24h pilot
    // produced `ready leg time 460596354112 exceeds active leg time
    // 455872978882` and a pooled ready fraction of 1.0104. `close()` settles
    // ready time up to `last_accounted_ms` (a receive-time stamp) and then
    // caps active time at `closed_time_ms` (an earlier exchange-time stamp),
    // so ready time accrued after the true close was credited while the
    // matching active time was not.
    //
    // The fixture deliberately has TWO ready intervals separated by a real gap
    // *inside* the active window, plus an over-extended final interval. A
    // single-interval fixture cannot distinguish the correct retroactive clip
    // from a wrong aggregate clamp, because clamping the whole leg to the full
    // active window produces the same number as clipping the one interval.
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-early-close.jsonl");
    let mut writer = JournalWriter::create(&path, "early-close-session").expect("writer");
    let epoch = MembershipJournal::new("early-close-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");

    // Receive-time timeline per leg (both legs see the same shape):
    //   2_000  snapshot  -> ready
    //   3_000  gap       -> not ready
    //   4_000  snapshot  -> ready
    //   9_000  snapshot  -> post-close, must be ignored entirely
    // True exchange-side close is 5_000.
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 2_000)),
                2_000,
                2_000,
                Some(0),
                1,
            )
            .expect("first snapshot");
    }
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::Gap(Gap {
                    token_id: token.to_string(),
                    shard: 0,
                    generation: 1,
                    reason: "sequence_gap".to_string(),
                    exchange_ts_ms: 3_000,
                    expected_sequence: None,
                    observed_sequence: None,
                }),
                3_000,
                3_000,
                Some(0),
                1,
            )
            .expect("mid-window gap");
    }
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 4_000)),
                4_000,
                4_000,
                Some(0),
                1,
            )
            .expect("second snapshot");
    }
    // A book event arrives at receive time 9_000, well after the condition's
    // true exchange-side close at 5_000. This is the normal shape of the real
    // journal: the public feed keeps delivering after a market closes.
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 9_000)),
                9_000,
                9_000,
                Some(0),
                1,
            )
            .expect("late snapshot");
    }
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "early-close-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: Some("weather-market".to_string()),
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Settled,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: Some("resolved".to_string()),
            exact_settlement: true,
            winning_token_id: Some("token-1".to_string()),
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.postrun_closes_applied, 1);
    assert_eq!(scan.postrun_settlements_applied, 1);

    // Ready time is a subset of active time by construction, and here it is
    // pinned to exact numbers so a wrong clamp cannot hide behind a `<=`.
    //
    // Each leg is active from the membership epoch (1_000) to the true
    // exchange-side close (5_000) = 4_000 ms, so pooled active = 8_000.
    //
    // Each leg held a usable book for [2_000, 3_000] = 1_000 ms and
    // [4_000, 5_000] = 1_000 ms, so 2_000 ms per leg and 4_000 ms pooled. The
    // tail interval opens at 4_000 and the next event is the post-close
    // snapshot at 9_000, so an unclipped implementation credits 5_000 ms for
    // that interval instead of 1_000.
    assert_eq!(
        scan.facts.leg_active_ms, 8_000,
        "pooled active leg time must stop at the true close for both legs"
    );
    assert_eq!(
        scan.facts.leg_ready_ms, 4_000,
        "pooled ready leg time must stop at the true close, not the last receive time"
    );
    // These legs are shorter than the four-hour fraction denominator, so
    // their percentage field is neutral and the absolute short-leg unready
    // bound carries the verdict. Each leg is unready for 2_000 ms
    // (membership 1_000 -> first book 2_000 plus the 1_000 ms mid-window gap),
    // with a 1_000 ms startup latency.
    assert_eq!(scan.facts.minimum_leg_ready_fraction, Decimal::ONE);
    assert_eq!(scan.facts.max_short_leg_unready_ms, 2_000);
    assert_eq!(scan.facts.max_startup_latency_ms, 1_000);
    // The 1_000 ms mid-window gap is a real, in-window hole and must be
    // reported. The post-close event must not register as a second gap.
    assert_eq!(
        scan.facts.unresolved_gap_seconds, 1,
        "only the in-window gap may count; a post-close book event is not a hole"
    );
    assert_eq!(scan.facts.never_ready_legs, 0);
}

#[test]
fn a_post_close_book_event_cannot_rescue_a_leg_that_was_never_ready() {
    // A leg that never held a usable book while it was active must stay in
    // `never_ready_legs`. The public feed keeps delivering book events after a
    // condition closes, so a post-close snapshot would otherwise flip
    // `ever_ready` and silently drop the leg out of the replay-fidelity gate.
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-never-ready.jsonl");
    let mut writer = JournalWriter::create(&path, "never-ready-session").expect("writer");
    let epoch = MembershipJournal::new("never-ready-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    // No book event at all while the leg is active: only a post-close one.
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 9_000)),
                9_000,
                9_000,
                Some(0),
                1,
            )
            .expect("post-close snapshot");
    }
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 20_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "never-ready-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: Some("weather-market".to_string()),
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Settled,
            closed: true,
            closed_time_ms: Some(5_000),
            uma_resolution_status: Some("resolved".to_string()),
            exact_settlement: true,
            winning_token_id: Some("token-1".to_string()),
            observed_at_ms: 20_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.postrun_closes_applied, 1);
    assert_eq!(
        scan.facts.never_ready_legs, 2,
        "a post-close book event must not make a never-usable leg count as ready"
    );
    assert_eq!(scan.facts.unready_at_end_legs, 2);
    assert_eq!(
        scan.facts.leg_ready_ms, 0,
        "no ready time may be credited outside the active window"
    );
    assert_eq!(scan.facts.leg_active_ms, 8_000);
}

/// A condition can be closed by an exact settlement observation alone: the
/// journal carries only 106 lifecycle records against 7439 settlement records
/// in the 24h pilot, so settlement-only closes are the common case, not an
/// edge case. Such a condition must stop accruing active and ready leg time at
/// the settlement observation. Before the fix the settlement arm only updated
/// the condition bookkeeping sets and left every leg's `active_end_ms` unset,
/// so both `leg_active_ms` and `leg_ready_ms` ran to the end of the session and
/// a leg that was never tradable after settlement was credited as if it were.
#[test]
fn a_settlement_alone_closes_coverage_for_its_condition() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("settlement-only-close.jsonl");
    let mut writer = JournalWriter::create(&path, "settlement-only-session").expect("writer");
    let epoch = MembershipJournal::new("settlement-only-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot before settlement");
    // The exact settlement is the only terminal observation for this
    // condition. There is deliberately no lifecycle close.
    writer
        .append(
            EventPayload::Settlement(polyweather_collector::model::SettlementEvent {
                condition_id: "condition-1".to_string(),
                winning_token_id: "token-1".to_string(),
                resolved_at_ms: 150_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            150_000,
            150_000,
            None,
            1,
        )
        .expect("settlement");
    // A post-settlement snapshot arrives while the leg still looks open. It
    // must not be credited with ready time, and it must not rescue the leg's
    // readiness after the close.
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 190_000)),
            190_000,
            190_000,
            Some(0),
            1,
        )
        .expect("snapshot after settlement");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.admitted_legs, 1);
    // Active window is [100_000, 150_000]: the settlement ends it.
    assert_eq!(
        scan.facts.leg_active_ms, 50_000,
        "a settlement-only close must bound the active window at the settlement"
    );
    // Ready time is [110_000, 150_000]: the post-settlement snapshot is outside
    // the active window and must contribute nothing.
    assert_eq!(
        scan.facts.leg_ready_ms, 40_000,
        "no ready time may be credited after a settlement close"
    );
    assert_eq!(scan.facts.never_ready_legs, 0);
    assert_eq!(scan.facts.unready_at_end_legs, 0);
    assert_eq!(scan.facts.unresolved_gap_seconds, 0);
    assert_eq!(scan.facts.settled_legs, 1);
    assert_eq!(scan.facts.active_event_clusters, 0);
    assert!(
        scan.facts.leg_ready_ms <= scan.facts.leg_active_ms,
        "ready leg time {} must never exceed active leg time {}",
        scan.facts.leg_ready_ms,
        scan.facts.leg_active_ms
    );
}

// ---------------------------------------------------------------------------
// A book that execution refuses (`repair_required`) must not be credited as
// ready time. `ExecutionSimulator::submit_order` rejects such a book outright,
// and the fill loop skips it, so ready time that includes it is not replayable
// for MM execution. The mismatch ratio gate is a separate, weaker signal.
// ---------------------------------------------------------------------------

/// A touch mismatch sets `repair_required` while the book stays `ready`. The
/// leg must stop accruing ready time at that moment and only resume after a
/// fresh full-depth snapshot clears the repair flag.
#[test]
fn a_repair_required_book_keeps_data_ready_and_reports_repair_time() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("repair-required.jsonl");
    let mut writer = JournalWriter::create(&path, "repair-required-session").expect("writer");
    let epoch = MembershipJournal::new("repair-required-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-2", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // Ready from 110_000. This delta's declared best bid (0.50) disagrees with
    // the book it produces (0.40), so the book becomes repair_required.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: Some(110_001),
                hash: Some("mismatch".to_string()),
                // The book produced by `changes` keeps its best bid at 0.40
                // (the snapshot level), but the delta declares 0.50. That
                // disagreement is what sets repair_required. Adding a 0.50
                // level here would make the book agree and never mismatch.
                best_bid: Some(d("0.50")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.39"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("delta");
    // A single frame only opens the debounce window. The same mismatch
    // persisting for 250 ms promotes it to repair_required.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_250,
                sequence: Some(110_002),
                hash: Some("mismatch-2".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.50"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_250,
            120_250,
            Some(0),
            1,
        )
        .expect("second delta");
    // A fresh full-depth snapshot clears the repair flag at 130_000.
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 130_000)),
            130_000,
            130_000,
            Some(0),
            1,
        )
        .expect("repair snapshot");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 140_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            140_000,
            140_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    // token-1: full-depth data is present 110_000..140_000 (30s), even while
    // its touch mismatch makes execution refuse the book. token-2 is ready
    // for 30s. The repair interval is reported separately below.
    assert_eq!(
        scan.facts.touch_mismatch_events, 2,
        "the fixture must trigger two mismatching frames"
    );
    assert_eq!(
        scan.facts.leg_ready_ms, 60_000,
        "full-depth data remains ready while repair_required is set"
    );
    assert_eq!(
        scan.leg_repair_required_ms, 9_750,
        "the repair window starts when the debounce promotes the persistent mismatch"
    );
}

/// `unready_tokens` / `never_ready_legs` / `replay_fidelity_pass` must reflect
/// a leg that is unusable at the end of the window, not merely one that was
/// never ready at all. A leg that became ready and then degraded into
/// `repair_required` and stayed there cannot be replayed for execution.
#[test]
fn a_leg_that_ends_the_window_unusable_fails_replay_fidelity() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("ends-unusable.jsonl");
    let mut writer = JournalWriter::create(&path, "ends-unusable-session").expect("writer");
    let epoch = MembershipJournal::new("ends-unusable-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-2", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // token-1 degrades into repair_required at 120_000 and never recovers.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: Some(110_001),
                hash: Some("mismatch".to_string()),
                // The book produced by `changes` keeps its best bid at 0.40
                // (the snapshot level), but the delta declares 0.50. That
                // disagreement is what sets repair_required. Adding a 0.50
                // level here would make the book agree and never mismatch.
                best_bid: Some(d("0.50")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.39"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("delta");
    // A single frame only opens the debounce window. The same mismatch
    // persisting for 250 ms promotes it to repair_required.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_250,
                sequence: Some(110_002),
                hash: Some("mismatch-2".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.50"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_250,
            120_250,
            Some(0),
            1,
        )
        .expect("second delta");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 140_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            140_000,
            140_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(
        scan.unready_tokens,
        vec!["token-1".to_string()],
        "a leg whose book is unusable at the end of the window must be reported unready"
    );
    assert_eq!(
        scan.facts.never_ready_legs, 0,
        "token-1 was usable earlier, so it never became the never-ready count"
    );
    assert_eq!(
        scan.facts.unready_at_end_legs, 1,
        "token-1 is unusable at the end of the window and must fail fidelity"
    );
    assert!(
        !scan.facts.replay_fidelity_pass,
        "replay fidelity must fail when an admitted leg ends the window without a usable book"
    );
}

/// `unresolved_gap_seconds` must round UP. Flooring lets a 300_999 ms gap
/// report as 300 s and pass a 300 s policy limit.
#[test]
fn unresolved_gap_seconds_rounds_up_so_a_sub_second_overshoot_cannot_pass() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("gap-ceil.jsonl");
    let mut writer = JournalWriter::create(&path, "gap-ceil-session").expect("writer");
    let epoch = MembershipJournal::new("gap-ceil-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-2", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // Gap opens at 120_000 and never resolves, so it runs to the session end at
    // 420_999. That is 300_999 ms: 300 whole seconds plus 999 ms.
    writer
        .append(
            EventPayload::Gap(Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "sequence_gap".to_string(),
                exchange_ts_ms: 120_000,
                expected_sequence: None,
                observed_sequence: None,
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("gap");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 420_999,
                registered_tokens: 2,
                ready_tokens: 1,
            }),
            420_999,
            420_999,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(
        scan.facts.unresolved_gap_seconds, 301,
        "a 300_999 ms gap must report 301 s, not 300 s, so it cannot pass a 300 s limit"
    );
}

// ---------------------------------------------------------------------------
// Exchange-time coverage accounting.
//
// Ready time is only replayable *inside* the window in which the leg could
// actually be traded. A lifecycle/settlement observation routinely arrives
// after the exchange timestamp it reports, and a book event received in that
// gap must not keep crediting ready time past the true close. The same rule
// applies to `repair_required` windows and unresolved gaps.
// ---------------------------------------------------------------------------

#[test]
fn a_tick_size_change_to_an_unaligned_tick_keeps_data_ready() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("tick-size-repair.jsonl");
    let mut writer = JournalWriter::create(&path, "tick-size-repair-session").expect("writer");
    let epoch = MembershipJournal::new("tick-size-repair-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // 0.40 and 0.45 are not multiples of 0.03, so the existing levels become
    // unaligned and the executor must refuse the book until a fresh snapshot.
    writer
        .append(
            EventPayload::TickSizeChange(TickSizeChange {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.03"),
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("tick change");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 200_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            200_000,
            200_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.leg_ready_ms, 90_000,
        "the full-depth book remains data-ready after an unaligned tick change; execution is separate"
    );
    assert_eq!(
        scan.leg_repair_required_ms, 80_000,
        "the unaligned-tick window must be measured as repair-required time"
    );
}

#[test]
fn a_server_time_regression_delta_keeps_data_ready() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("server-time-regression.jsonl");
    let mut writer =
        JournalWriter::create(&path, "server-time-regression-session").expect("writer");
    let epoch = MembershipJournal::new("server-time-regression-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // A live delta first advances the exchange clock. The next delta then
    // regresses by 20s, far beyond the 1s causal window. The change is not
    // idempotent, so BookCache returns applied=false with gap=None and
    // reason=server_time_regression, setting repair_required.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                sequence: None,
                hash: Some("live".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.40"),
                    size: d("2"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("live delta");
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 100_000,
                sequence: None,
                hash: Some("regression".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.39"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            100_000,
            Some(0),
            1,
        )
        .expect("regression delta");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 200_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            200_000,
            200_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.server_time_regressions, 1);
    assert_eq!(
        scan.facts.leg_ready_ms, 90_000,
        "a server-time regression keeps the full-depth data ready; execution is reported separately"
    );
    assert_eq!(scan.leg_repair_required_ms, 80_000);
    assert_eq!(
        scan.facts.unresolved_gap_seconds, 0,
        "a repair signal is not a data hole"
    );
}

#[test]
fn a_delta_older_than_a_fresh_snapshot_does_not_close_the_ready_interval() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stale-after-snapshot.jsonl");
    let mut writer = JournalWriter::create(&path, "stale-after-snapshot-session").expect("writer");
    let epoch = MembershipJournal::new("stale-after-snapshot-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // This late delta is older than the full-depth snapshot, so the snapshot
    // already contains its state. It is a stale duplicate, not a fresh feed
    // regression; it must not close ready time or open a repair window.
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 100_000,
                sequence: None,
                hash: Some("late-copy".to_string()),
                best_bid: Some(d("0.40")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.39"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            120_000,
            100_000,
            Some(0),
            1,
        )
        .expect("stale delta");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 200_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            200_000,
            200_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.server_time_regressions, 0);
    assert_eq!(
        scan.facts.leg_ready_ms, 90_000,
        "a stale delta after a snapshot must not stop ready credit"
    );
    assert_eq!(scan.leg_repair_required_ms, 0);
}

#[test]
fn a_lifecycle_close_bounds_coverage_at_its_exchange_time_not_its_receive_time() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("close-exchange-time.jsonl");
    let mut writer = JournalWriter::create(&path, "close-exchange-time-session").expect("writer");
    let epoch = MembershipJournal::new("close-exchange-time-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    // This book event is received before the close record but is stamped after
    // the exchange-side close. It must be clipped away retroactively.
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 116_000)),
            116_000,
            116_000,
            Some(0),
            1,
        )
        .expect("late-ish snapshot");
    // Close happened on the exchange at 115_000 but is only observed at
    // 120_000.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 115_000,
                source: "gamma".to_string(),
            }),
            120_000,
            115_000,
            None,
            1,
        )
        .expect("lifecycle close");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            130_000,
            130_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.leg_active_ms, 15_000,
        "the active window must end at the exchange close, not the observation time"
    );
    assert_eq!(
        scan.facts.leg_ready_ms, 5_000,
        "book events received before a late close observation are clipped to the close time"
    );
}

#[test]
fn a_settlement_bounds_coverage_at_its_resolution_time_not_its_receive_time() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("settlement-exchange-time.jsonl");
    let mut writer =
        JournalWriter::create(&path, "settlement-exchange-time-session").expect("writer");
    let epoch = MembershipJournal::new("settlement-exchange-time-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 116_000)),
            116_000,
            116_000,
            Some(0),
            1,
        )
        .expect("snapshot after true resolution");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "condition-1".to_string(),
                winning_token_id: "token-1".to_string(),
                resolved_at_ms: 115_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            120_000,
            115_000,
            None,
            1,
        )
        .expect("settlement");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            130_000,
            130_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.leg_active_ms, 15_000);
    assert_eq!(scan.facts.leg_ready_ms, 5_000);
    assert_eq!(scan.facts.settled_legs, 1);
}

#[test]
fn postrun_close_tightens_an_event_time_close_that_was_observed_late() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-tighten.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-tighten-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-tighten-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 105_000)),
                105_000,
                105_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 120_000,
                source: "gamma".to_string(),
            }),
            130_000,
            120_000,
            None,
            1,
        )
        .expect("lifecycle close");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 140_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            140_000,
            140_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 200_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-tighten-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: Some("weather-market".to_string()),
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Closed,
            closed: true,
            closed_time_ms: Some(110_000),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 200_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    // Two legs: 2 x (100_000 -> 110_000) and 2 x (105_000 -> 110_000).
    assert_eq!(
        scan.facts.leg_active_ms, 20_000,
        "post-run evidence must tighten an already-closed leg to the earlier true close"
    );
    assert_eq!(scan.facts.leg_ready_ms, 10_000);
    assert_eq!(scan.postrun_closes_applied, 1);
    assert_eq!(scan.facts.lifecycle_closes_observed, 1);
}

#[test]
fn postrun_close_removes_closed_books_from_the_ready_count() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-ready-count.jsonl");
    let mut writer = JournalWriter::create(&path, "postrun-ready-count-session").expect("writer");
    let epoch = MembershipJournal::new("postrun-ready-count-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market()],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 110_000)),
                110_000,
                110_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 140_000,
                registered_tokens: 2,
                ready_tokens: 2,
            }),
            140_000,
            140_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 200_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "postrun-ready-count-session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: Some("weather-market".to_string()),
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Settled,
            closed: true,
            closed_time_ms: Some(120_000),
            uma_resolution_status: Some("resolved".to_string()),
            exact_settlement: true,
            winning_token_id: Some("token-1".to_string()),
            observed_at_ms: 200_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.replay.ready_tokens, 0,
        "a condition resolved mid-window must not leave its books counted ready at the end"
    );
    // Two legs, each ready from 110_000 until the 120_000 close.
    assert_eq!(scan.facts.leg_ready_ms, 20_000);
    assert_eq!(scan.facts.settled_legs, 2);
}

// ---------------------------------------------------------------------------
// Public-trade identity.
//
// `trade_identity_key` is payload+id when a canonical id exists, but only the
// payload tuple when it does not. Two genuinely distinct fills can share every
// payload field, so the read side must mirror the writer's occurrence
// accounting instead of putting the payload-only key into a permanent set.
// ---------------------------------------------------------------------------

#[test]
fn identical_public_trades_without_ids_are_counted_separately() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("ambiguous-trades.jsonl");
    let mut writer = JournalWriter::create(&path, "ambiguous-trades-session").expect("writer");
    let epoch = MembershipJournal::new("ambiguous-trades-session", 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    let first = PublicTrade {
        token_id: "token-1".to_string(),
        exchange_ts_ms: 2_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Buy,
        trade_id: None,
        source: PublicTradeSource::DataApi,
    };
    writer
        .append(
            EventPayload::PublicTrade(first.clone()),
            2_000,
            2_000,
            Some(0),
            1,
        )
        .expect("first occurrence");
    writer
        .append(
            EventPayload::PublicTrade(first.clone()),
            2_001,
            2_000,
            Some(0),
            1,
        )
        .expect("second occurrence");
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 1_900,
                ended_at_ms: 2_100,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 1,
                trades_written: 2,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 2,
                out_of_scope_rows: 0,
            }),
            2_100,
            2_100,
            None,
            1,
        )
        .expect("first sweep");
    let mut third = first.clone();
    third.price = d("0.41");
    writer
        .append(EventPayload::PublicTrade(third), 2_200, 2_000, Some(0), 1)
        .expect("third trade");
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 2_150,
                ended_at_ms: 2_300,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 1,
                trades_written: 1,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 1,
                out_of_scope_rows: 0,
            }),
            2_300,
            2_300,
            None,
            1,
        )
        .expect("second sweep");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.public_trades, 3,
        "two same-payload fills without a trade id are two fills, not one"
    );
    assert_eq!(scan.replay.duplicate_public_trades, 0);
    assert_eq!(scan.facts.expected_public_trades, 3);
    assert_eq!(scan.facts.trade_coverage(), Decimal::ONE);
}

#[test]
fn a_repeated_ambiguous_trade_in_an_overlapping_sweep_is_suppressed() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("ambiguous-overlap.jsonl");
    let mut writer = JournalWriter::create(&path, "ambiguous-overlap-session").expect("writer");
    let epoch = MembershipJournal::new("ambiguous-overlap-session", 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    let trade = PublicTrade {
        token_id: "token-1".to_string(),
        exchange_ts_ms: 2_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Buy,
        trade_id: None,
        source: PublicTradeSource::DataApi,
    };
    for received_at in [2_000, 2_001] {
        writer
            .append(
                EventPayload::PublicTrade(trade.clone()),
                received_at,
                2_000,
                Some(0),
                1,
            )
            .expect("sweep one row");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 1_900,
                ended_at_ms: 2_100,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 1,
                trades_written: 2,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 2,
                out_of_scope_rows: 0,
            }),
            2_100,
            2_100,
            None,
            1,
        )
        .expect("first sweep");
    // A synthetic overlapping sweep re-delivers the same two rows. A real
    // writer would have suppressed them, but the read side must be safe if it
    // ever reads a journal from a writer that did not.
    for received_at in [2_200, 2_201] {
        writer
            .append(
                EventPayload::PublicTrade(trade.clone()),
                received_at,
                2_000,
                Some(0),
                1,
            )
            .expect("overlap row");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 2_150,
                ended_at_ms: 2_300,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 1,
                trades_written: 0,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 2,
                ambiguous_identity_rows: 2,
                out_of_scope_rows: 0,
            }),
            2_300,
            2_300,
            None,
            1,
        )
        .expect("second sweep");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.public_trades, 2,
        "an overlapping sweep must not re-count rows already recorded"
    );
    assert_eq!(scan.replay.duplicate_public_trades, 2);
}

#[test]
fn worst_leg_diagnostic_names_the_lowest_fraction_leg() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("worst-leg.jsonl");
    let mut writer = JournalWriter::create(&path, "worst-leg-session").expect("writer");
    let epoch = MembershipJournal::new("worst-leg-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![
                market(),
                one_leg_market("condition-2", "second-event", "token-3"),
            ],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-2", "token-3"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 100_000)),
                100_000,
                100_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    writer
        .append(
            EventPayload::Gap(Gap {
                token_id: "token-3".to_string(),
                shard: 0,
                generation: 1,
                reason: "disconnected".to_string(),
                exchange_ts_ms: 110_000,
                expected_sequence: None,
                observed_sequence: None,
            }),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("gap");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 200_000,
                registered_tokens: 3,
                ready_tokens: 2,
            }),
            200_000,
            200_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.minimum_leg_ready_fraction, Decimal::ONE);
    assert_eq!(scan.facts.max_short_leg_unready_ms, 90_000);
    assert_eq!(scan.worst_leg_token, Some("token-3".to_string()));
    assert_eq!(scan.worst_leg_active_ms, 100_000);
    assert_eq!(scan.worst_leg_ready_ms, 10_000);
}

#[test]
fn a_gap_invalidates_the_cache_so_a_lagging_repair_snapshot_can_close_it() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("gap-lag-repair.jsonl");
    let mut writer = JournalWriter::create(&path, "gap-lag-repair-session").expect("writer");
    let epoch = MembershipJournal::new("gap-lag-repair-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 110_000)),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Gap(Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "disconnected".to_string(),
                exchange_ts_ms: 120_000,
                expected_sequence: None,
                observed_sequence: None,
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("gap");
    // The REST book's last-update timestamp trails the pre-gap snapshot by
    // 10ms. The gap invalidated the cache, so the owning-shard repair snapshot
    // is accepted and the coverage gap closes.
    let mut repaired = book("token-1", 119_990);
    repaired.bids = vec![Level {
        price: d("0.41"),
        size: d("5"),
    }];
    writer
        .append(
            EventPayload::BookSnapshot(repaired),
            120_000,
            119_990,
            Some(0),
            1,
        )
        .expect("repair snapshot");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            130_000,
            130_000,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.unresolved_gap_seconds, 0,
        "the lagging repair snapshot must close the gap"
    );
    assert_eq!(scan.facts.leg_ready_ms, 20_000);
    assert_eq!(scan.facts.leg_active_ms, 30_000);
    assert!(scan.facts.replay_fidelity_pass);
}

#[test]
fn public_trades_before_the_session_window_do_not_inflate_the_numerator() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("pre-window-trade.jsonl");
    let mut writer = JournalWriter::create(&path, "pre-window-session").expect("writer");
    let epoch = MembershipJournal::new("pre-window-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 500,
                price: d("0.40"),
                size: d("10"),
                side: Side::Buy,
                trade_id: Some("trade-before-window".to_string()),
                source: PublicTradeSource::DataApi,
            }),
            1_100,
            500,
            Some(0),
            1,
        )
        .expect("pre-window trade");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.public_trades, 0);
    assert_eq!(scan.public_trades_before_window, 1);
}

#[test]
fn pre_window_sweep_rows_do_not_inflate_the_self_audit_trade_denominator() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("pre-window-sweep.jsonl");
    let mut writer = JournalWriter::create(&path, "pre-window-sweep-session").expect("writer");
    let epoch = MembershipJournal::new("pre-window-sweep-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    for (trade_id, exchange_ts_ms) in [("before", 500), ("inside", 1_200)] {
        writer
            .append(
                EventPayload::PublicTrade(PublicTrade {
                    token_id: "token-1".to_string(),
                    exchange_ts_ms,
                    price: d("0.40"),
                    size: d("10"),
                    side: Side::Buy,
                    trade_id: Some(trade_id.to_string()),
                    source: PublicTradeSource::DataApi,
                }),
                exchange_ts_ms.max(1_000),
                exchange_ts_ms,
                Some(0),
                1,
            )
            .expect("trade");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 1_000,
                ended_at_ms: 1_300,
                conditions: 1,
                succeeded: 1,
                failed: 0,
                pages: 1,
                trades_written: 2,
                invalid_rows: 0,
                complete: true,
                truncated: false,
                interrupted: false,
                dropped_below_since_ms: 0,
                dedup_suppressed: 0,
                ambiguous_identity_rows: 0,
                out_of_scope_rows: 0,
            }),
            1_300,
            1_300,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.facts.public_trades, 1);
    assert_eq!(scan.public_trades_before_window, 1);
    assert_eq!(
        scan.facts.expected_public_trades, 1,
        "the self-audit denominator must exclude the pre-window overlap row"
    );
}

#[test]
fn a_final_pending_touch_mismatch_invalidates_replay_fidelity() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("final-mismatch.jsonl");
    let session = "final-mismatch";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(polyweather_collector::model::BookDelta {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 1_100,
                sequence: Some(1_001),
                hash: None,
                best_bid: Some(d("0.41")),
                best_ask: Some(d("0.45")),
                changes: vec![polyweather_collector::model::LevelChange {
                    price: d("0.45"),
                    size: d("3"),
                    side: Side::Sell,
                }],
            }),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("mismatching delta");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 2_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.facts.touch_mismatch_events, 1,
        "the single mismatching delta is diagnosed"
    );
    assert_eq!(
        scan.facts.unready_at_end_legs, 1,
        "a mismatch promoted at the scan boundary must count as end-unready"
    );
    assert!(
        !scan.facts.replay_fidelity_pass,
        "a silent final repair-required book cannot pass replay fidelity"
    );
    assert!(
        scan.leg_repair_required_ms >= 650,
        "the repair span must start when the debounce expired, not at the scan end: {}",
        scan.leg_repair_required_ms
    );
}

#[test]
fn postrun_evidence_with_a_mismatched_token_set_is_rejected() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("postrun-token-set.jsonl");
    let session = "postrun-token-set";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(100, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 1_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");

    let postrun = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 2_000,
        source_journal: path.to_string_lossy().to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: session.to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            // The journal admitted token-1 and token-2; this evidence claims
            // only one token and therefore describes a different market.
            token_ids: vec!["token-1".to_string()],
            status: PostrunResolutionStatus::Closed,
            closed: true,
            closed_time_ms: Some(500),
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 2_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let error = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&postrun),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("mismatched token set must fail closed");
    assert!(
        error.to_string().contains("token set"),
        "unexpected error: {error}"
    );
}

#[test]
fn independent_denominators_are_typed_and_journal_scoped() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("typed-denominators.jsonl");
    let session = "typed-denominators";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(100, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 1_000,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");

    assert!(IndependentDenominators::new(
        1,
        0,
        "".to_string(),
        "a".repeat(64),
        2_000,
        session.to_string(),
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 1_000,
        },
    )
    .is_err());
    assert!(IndependentDenominators::new(
        1,
        0,
        "independent public Data API condition re-sweep test".to_string(),
        "not-a-hash".to_string(),
        2_000,
        session.to_string(),
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 1_000,
        },
    )
    .is_err());

    let correct = IndependentDenominators::new(
        1,
        0,
        "independent public Data API condition re-sweep test".to_string(),
        "a".repeat(64),
        2_000,
        session.to_string(),
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 1_000,
        },
    )
    .expect("valid typed denominator");
    let scan = scan_journal(
        &records,
        Some(&correct),
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("matching scope");
    assert_eq!(
        scan.trade_denominator_basis,
        TradeDenominatorBasis::IndependentSupplied
    );
    assert_eq!(
        scan.denominator_source.as_deref(),
        Some(correct.source.as_str())
    );

    let wrong_session = IndependentDenominators::new(
        1,
        0,
        "independent public Data API condition re-sweep test".to_string(),
        "a".repeat(64),
        2_000,
        "other-session".to_string(),
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 1_000,
        },
    )
    .expect("valid typed denominator");
    let error = scan_journal(
        &records,
        Some(&wrong_session),
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("wrong session must fail");
    assert!(error.to_string().contains("session"), "{error}");

    let wrong_window = IndependentDenominators::new(
        1,
        0,
        "independent public Data API condition re-sweep test".to_string(),
        "a".repeat(64),
        2_000,
        session.to_string(),
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 1_001,
        },
    )
    .expect("valid typed denominator");
    let error = scan_journal(
        &records,
        Some(&wrong_window),
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("wrong window must fail");
    assert!(error.to_string().contains("window"), "{error}");

    let stale_observed = IndependentDenominators::new(
        1,
        0,
        "independent public Data API condition re-sweep test".to_string(),
        "a".repeat(64),
        500,
        session.to_string(),
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 1_000,
        },
    )
    .expect("typed denominator with stale observation time");
    let error = scan_journal(
        &records,
        Some(&stale_observed),
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("denominator observed before journal end must fail");
    assert!(
        error.to_string().contains("predates journal end"),
        "{error}"
    );
}

#[test]
fn a_gap_observed_after_close_with_in_window_exchange_time_is_counted_as_a_limitation() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("late-gap.jsonl");
    let session = "late-gap";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "weather-event", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 5_000,
                source: "test".to_string(),
            }),
            5_000,
            5_000,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Gap(Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "late_detected".to_string(),
                exchange_ts_ms: 4_000,
                expected_sequence: None,
                observed_sequence: None,
            }),
            6_000,
            4_000,
            Some(0),
            1,
        )
        .expect("late gap");
    writer.finish("test").expect("finish");

    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(
        scan.late_gaps_after_close, 1,
        "a gap detected after close but with an in-window exchange time must be visible as a limitation"
    );
}

#[test]
fn mixed_session_records_are_rejected_instead_of_merged() {
    let dir = tempdir().expect("tempdir");
    let path_a = dir.path().join("session-a.jsonl");
    let path_b = dir.path().join("session-b.jsonl");
    let mut writer_a = JournalWriter::create(&path_a, "session-a").expect("writer a");
    writer_a
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 1_000,
                registered_tokens: 0,
                ready_tokens: 0,
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("heartbeat a");
    writer_a.finish("test").expect("finish a");
    let mut writer_b = JournalWriter::create(&path_b, "session-b").expect("writer b");
    writer_b
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 2_000,
                registered_tokens: 0,
                ready_tokens: 0,
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("heartbeat b");
    writer_b.finish("test").expect("finish b");

    let mut records = read_journal(&path_a).expect("read a");
    records.extend(read_journal(&path_b).expect("read b"));
    let error = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("mixed session records must not produce a synthetic coverage report");
    assert!(
        error.to_string().contains("session"),
        "the error must identify the session mismatch: {error}"
    );
}

#[test]
fn an_incomplete_catalog_poll_survives_into_coverage_facts() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("catalog-incomplete.jsonl");
    let session = "catalog-incomplete";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    writer
        .append(
            EventPayload::CatalogPoll(CatalogPollEvent {
                observed_at_ms: 100,
                source_sha256: Some("catalog-sha".to_string()),
                admitted_markets: 1,
                admitted_legs: 2,
                conflicting_conditions: 1,
                truncated: false,
                error: None,
                complete: false,
                pagination: Some("offset_fallback".to_string()),
            }),
            100,
            100,
            None,
            1,
        )
        .expect("catalog poll");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 200,
                registered_tokens: 0,
                ready_tokens: 0,
            }),
            200,
            200,
            None,
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");

    assert_eq!(scan.catalog_polls, 1);
    assert_eq!(scan.catalog_incomplete_polls, 1);
    assert_eq!(
        scan.catalog_offset_fallback_polls, 1,
        "the coverage report must retain that the page came from the non-PIT offset fallback"
    );
    assert!(!scan.facts.catalog_complete);
    assert_eq!(
        scan.event_types.get("catalog_poll"),
        Some(&1),
        "catalog polling must be visible in the event inventory"
    );
}

#[test]
fn coverage_hash_policy_marks_unverified_books_unusable() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("strict-policy.jsonl");
    let mut writer = JournalWriter::create(&path, "strict-policy").expect("writer");
    let mut membership = MembershipJournal::new("strict-policy", 1_000);
    let epoch = membership
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![one_leg_market("condition-1", "event-1", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 2_000)),
            2_000,
            2_000,
            Some(1),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 10_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            10_000,
            10_000,
            Some(1),
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");
    let default_scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("default scan");
    let strict_scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        None,
        ContinuityPolicy::PublicHashBboResyncV1,
    )
    .expect("strict scan");
    assert!(
        default_scan.facts.leg_ready_ms > 0,
        "default diagnostic scanning preserves data-readability"
    );
    assert_eq!(
        strict_scan.facts.leg_ready_ms, default_scan.facts.leg_ready_ms,
        "ready-time accounting measures full-depth presence, not execution eligibility"
    );
    assert_eq!(default_scan.facts.unready_at_end_legs, 0);
    assert_eq!(
        strict_scan.facts.unready_at_end_legs, 1,
        "public hash policy must make an unverified book fail replay fidelity"
    );
    assert!(!strict_scan.facts.replay_fidelity_pass);
}

#[test]
fn contradictory_catalog_poll_evidence_is_not_counted_as_complete() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("catalog-contradictory.jsonl");
    let mut writer = JournalWriter::create(&path, "catalog-contradictory").expect("writer");
    writer
        .append(
            EventPayload::CatalogPoll(CatalogPollEvent {
                observed_at_ms: 100,
                source_sha256: Some("catalog-sha".to_string()),
                admitted_markets: 1,
                admitted_legs: 2,
                conflicting_conditions: 1,
                truncated: true,
                error: None,
                complete: true,
                pagination: Some("offset_fallback".to_string()),
            }),
            100,
            100,
            None,
            1,
        )
        .expect("catalog poll");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 200,
                registered_tokens: 0,
                ready_tokens: 0,
            }),
            200,
            200,
            None,
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read");
    let scan = scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan");
    assert_eq!(scan.catalog_polls, 1);
    assert_eq!(scan.catalog_incomplete_polls, 1);
    assert!(
        !scan.facts.catalog_complete,
        "a contradictory complete=true poll must not satisfy catalog completeness"
    );
    assert!(
        !scan.facts.replay_pass,
        "invalid catalog evidence must fail the replay integrity gate"
    );
}
