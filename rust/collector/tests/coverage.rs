use polyweather_collector::coverage::{
    measure_storage, scan_journal, scan_journal_path, scan_journal_with_postrun,
    TradeDenominatorBasis,
};
use polyweather_collector::journal::{EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookSnapshot, FeeSchedule, Gap, Level, LifecycleEvent, LifecycleState, MarketMetadata,
    OutcomeLeg, PublicTrade, PublicTradeSource, Side, TimestampMs, TradeSweepEvent,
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
                source: "test".to_string(),
            }),
            150_001,
            150_000,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(&records, 1, 0, None).expect("scan");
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
    let streamed = scan_journal_path(&path, 1, 0, None, 100).expect("streaming scan");
    assert_eq!(streamed.facts, scan.facts);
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
                source: "test".to_string(),
            }),
            161,
            160,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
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
    let scan = scan_journal(&records, 0, 0, None).expect("scan");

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
            }),
            220,
            220,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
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
    };
    let encoded = serde_json::to_string(&event).expect("serialize");
    assert!(!encoded.contains("truncated"));
    let truncated = TradeSweepEvent {
        truncated: true,
        ..event
    };
    let encoded = serde_json::to_string(&truncated).expect("serialize truncated");
    assert!(encoded.contains("\"truncated\":true"));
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
            }),
            220,
            220,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");
    let records = polyweather_collector::journal::read_journal(&path).expect("read");
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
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
    let scan = scan_journal_path(&path, 0, 0, None, 100_000).expect("scan");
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
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
    assert_eq!(scan.facts.unresolved_gap_seconds, 0);
    assert_eq!(scan.facts.leg_active_ms, 18_000);
    assert_eq!(scan.facts.leg_ready_ms, 16_000);
    assert_eq!(scan.facts.touch_mismatch_events, 0);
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
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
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
    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");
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
    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");
    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
    assert_eq!(scan.postrun_closes_applied, 0);
    assert_eq!(scan.postrun_settlements_applied, 0);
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
    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");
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
    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");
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
        session_id: "wrong-session".to_string(),
        postrun: true,
        conditions: vec![],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    assert!(scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).is_err());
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

    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");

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

    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");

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
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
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
                sequence: None,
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
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
    assert_eq!(scan.facts.touch_mismatch_events, 1);
    assert_eq!(scan.facts.leg_ready_ms, 40_000);
    assert_eq!(scan.leg_repair_required_ms, 5_000);
    assert!(scan.unready_tokens.is_empty());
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
    let scan = scan_journal(&records, 0, 0, None).expect("scan");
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

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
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
                    sequence: None,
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
                }),
                150,
                150,
                Some(index),
                1,
            )
            .expect("snapshot");
    }
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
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

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
    assert_eq!(scan.facts.leg_ready_ms, 2_000_000);
    assert_eq!(scan.facts.leg_active_ms, 2_001_000);
    assert_eq!(scan.facts.minimum_leg_ready_fraction, Decimal::ZERO);
    assert_eq!(scan.facts.never_ready_legs, 1);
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

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
    assert_eq!(scan.replay.out_of_scope_events, 2);
    assert_eq!(scan.facts.out_of_scope_events, 2);
    assert_eq!(scan.facts.book_delta_events, 0);
    assert_eq!(scan.facts.public_trades, 0);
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
            }),
            500,
            500,
            Some(0),
            1,
        )
        .expect("late snapshot");
    writer.finish("test").expect("finish");

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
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

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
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

    let scan = scan_journal_path(&path, 0, 0, None, 100).expect("scan");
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

    let scan = scan_journal_with_postrun(&records, 0, 0, None, Some(&postrun)).expect("scan");
    assert_eq!(scan.postrun_closes_applied, 1);
    assert_eq!(scan.postrun_settlements_applied, 1);

    // Ready time is a subset of active time by construction. If it is not, the
    // accounting is wrong and the ready fraction is meaningless.
    assert!(
        scan.facts.leg_ready_ms <= scan.facts.leg_active_ms,
        "ready leg time {} must never exceed active leg time {}",
        scan.facts.leg_ready_ms,
        scan.facts.leg_active_ms
    );
    // The worst single leg must also stay inside [0, 1]. This is the gate that
    // actually decides readiness, so a leg above 1 would silently pass it.
    assert!(
        scan.facts.minimum_leg_ready_fraction <= Decimal::ONE,
        "minimum leg ready fraction {} must not exceed 1",
        scan.facts.minimum_leg_ready_fraction
    );
}
