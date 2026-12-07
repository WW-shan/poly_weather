use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::coverage::scan_journal_with_postrun;
use polyweather_collector::coverage::{scan_journal, CoverageScan};
use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookSnapshot, FeeSchedule, Heartbeat, Level, LifecycleEvent, LifecycleState, MarketMetadata,
    OutcomeLeg, SettlementEvent, TimestampMs,
};
use polyweather_collector::postrun::{
    PostrunResolution, PostrunResolutionEvidence, PostrunResolutionStatus, POSTRUN_SCHEMA,
};
use rust_decimal::Decimal;
use std::path::Path;
use std::str::FromStr;
use tempfile::tempdir;

const SESSION_ID: &str = "coverage-audit-session";
const EXACT_SETTLEMENT_SOURCE: &str = "gamma_closedTime_uma_resolved";

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("valid decimal")
}

fn market(condition_id: &str, token_ids: &[&str]) -> MarketMetadata {
    MarketMetadata {
        condition_id: condition_id.to_string(),
        event_slug: format!("event-{condition_id}"),
        slug: format!("slug-{condition_id}"),
        question: format!("question-{condition_id}"),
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
            taker_only: false,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: token_ids
            .iter()
            .enumerate()
            .map(|(index, token_id)| OutcomeLeg {
                token_id: (*token_id).to_string(),
                outcome_index: index as u32,
                label: format!("leg-{index}"),
            })
            .collect(),
        observed_at_ms: 1,
        source: "test".to_string(),
    }
}

fn book(token_id: &str, ts: TimestampMs) -> BookSnapshot {
    BookSnapshot {
        token_id: token_id.to_string(),
        exchange_ts_ms: ts,
        sequence: Some(ts as u64),
        hash: Some(format!("hash-{token_id}-{ts}")),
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

fn append_membership(
    writer: &mut JournalWriter,
    markets: Vec<MarketMetadata>,
    observed_at_ms: TimestampMs,
) {
    let epoch = MembershipJournal::new(SESSION_ID, observed_at_ms)
        .append(
            observed_at_ms,
            None,
            None,
            MembershipReason::Startup,
            markets,
        )
        .expect("membership epoch")
        .expect("new membership");
    writer
        .append(
            EventPayload::Membership(epoch),
            observed_at_ms,
            observed_at_ms,
            None,
            1,
        )
        .expect("membership record");
}

fn scan_written_journal(path: &Path) -> CoverageScan {
    let records = read_journal(path).expect("read journal");
    scan_journal(
        &records,
        None,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan journal")
}

fn settlement(condition_id: &str, winning_token_id: &str, source: &str) -> EventPayload {
    EventPayload::Settlement(SettlementEvent {
        condition_id: condition_id.to_string(),
        winning_token_id: winning_token_id.to_string(),
        resolved_at_ms: 200,
        source: source.to_string(),
    })
}

#[test]
fn settlement_with_a_non_exact_public_source_fails_closed_without_settling_legs() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("bad-source.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(
        &mut writer,
        vec![market("condition-1", &["token-1", "token-2"])],
        1,
    );
    writer
        .append(
            settlement("condition-1", "token-1", "gamma_closedTime"),
            201,
            200,
            None,
            1,
        )
        .expect("settlement");

    writer.finish("test").expect("finish");
    let scan = scan_written_journal(&path);
    assert!(
        !scan.facts.replay_pass,
        "invalid provenance must fail closed"
    );
    assert!(
        !scan.facts.replay_fidelity_pass,
        "invalid provenance must fail the fidelity gate too"
    );
    assert_eq!(
        scan.facts.settled_legs, 0,
        "an untrusted settlement must not increase settled legs"
    );
    assert_eq!(
        scan.facts.lifecycle_closes_observed, 0,
        "an untrusted settlement must not close the condition"
    );
}

#[test]
fn settlement_winner_from_another_condition_fails_closed() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("wrong-condition-winner.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(
        &mut writer,
        vec![
            market("condition-1", &["token-1", "token-2"]),
            market("condition-2", &["token-3", "token-4"]),
        ],
        1,
    );
    writer
        .append(
            settlement("condition-1", "token-3", EXACT_SETTLEMENT_SOURCE),
            201,
            200,
            None,
            1,
        )
        .expect("settlement");

    writer.finish("test").expect("finish");
    let scan = scan_written_journal(&path);
    assert!(
        !scan.facts.replay_pass,
        "cross-condition winners must fail closed"
    );
    assert_eq!(
        scan.facts.settled_legs, 0,
        "a winner belonging to another condition must settle no legs"
    );
    assert_eq!(scan.facts.lifecycle_closes_observed, 0);
}

#[test]
fn settlement_with_an_unknown_winner_fails_closed() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("unknown-winner.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(
        &mut writer,
        vec![market("condition-1", &["token-1", "token-2"])],
        1,
    );
    writer
        .append(
            settlement(
                "condition-1",
                "not-an-admitted-outcome",
                EXACT_SETTLEMENT_SOURCE,
            ),
            201,
            200,
            None,
            1,
        )
        .expect("settlement");

    writer.finish("test").expect("finish");
    let scan = scan_written_journal(&path);
    assert!(!scan.facts.replay_pass, "unknown winners must fail closed");
    assert_eq!(
        scan.facts.settled_legs, 0,
        "an unknown winner must settle no legs"
    );
}

#[test]
fn exact_public_settlement_with_an_admitted_winner_settles_all_condition_legs() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("valid-settlement.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(
        &mut writer,
        vec![market("condition-1", &["token-1", "token-2"])],
        1,
    );
    writer
        .append(
            settlement("condition-1", "token-1", EXACT_SETTLEMENT_SOURCE),
            201,
            200,
            None,
            1,
        )
        .expect("settlement");

    writer.finish("test").expect("finish");
    let scan = scan_written_journal(&path);
    assert!(
        scan.facts.replay_pass,
        "valid exact settlement must pass replay"
    );
    assert_eq!(scan.facts.settled_legs, 2);
    assert_eq!(scan.facts.lifecycle_closes_observed, 1);
}

#[test]
fn future_observed_terminal_events_are_exposed_in_replay_summary() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("future-observed.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(
        &mut writer,
        vec![market("condition-1", &["token-1", "token-2"])],
        1,
    );
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 200,
                source: "test".to_string(),
            }),
            300,
            200,
            None,
            1,
        )
        .expect("future lifecycle");
    writer
        .append(
            settlement("condition-1", "token-1", EXACT_SETTLEMENT_SOURCE),
            301,
            200,
            None,
            1,
        )
        .expect("future settlement");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 2,
                ready_tokens: 0,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("normal heartbeat");

    writer.finish("test").expect("finish");
    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.replay.future_observed_events, 2,
        "both terminal records were observed later than their exchange timestamps"
    );
}

#[test]
fn closed_condition_reopens_for_a_later_snapshot_and_excludes_closed_interval() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("reopen-snapshot.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 100,
                source: "test".to_string(),
            }),
            100,
            100,
            None,
            1,
        )
        .expect("closed");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 200,
                source: "test".to_string(),
            }),
            200,
            200,
            None,
            1,
        )
        .expect("reopened");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 220)),
            220,
            220,
            Some(0),
            1,
        )
        .expect("post-reopen snapshot");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("heartbeat");

    writer.finish("test").expect("finish");
    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.leg_active_ms, 399,
        "active time must exclude the closed interval [100, 200]"
    );
    assert_eq!(
        scan.facts.leg_ready_ms, 370,
        "ready time must retain both usable periods and exclude the closed interval"
    );
    assert_eq!(scan.facts.unready_at_end_legs, 0);
    assert!(
        scan.unready_tokens.is_empty(),
        "a post-reopen snapshot must make the leg usable again"
    );
    assert!(scan.facts.replay_fidelity_pass);
}

#[test]
fn a_stale_active_lifecycle_cannot_reopen_a_closed_leg() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stale-active.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("initial snapshot");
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
        .expect("closed");
    // This Active observation arrived later, but its exchange timestamp
    // predates the close. It is stale state, not a genuine reopening.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 100,
                source: "test".to_string(),
            }),
            300,
            100,
            None,
            1,
        )
        .expect("stale active");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 310)),
            310,
            310,
            Some(0),
            1,
        )
        .expect("post-stale snapshot");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.leg_active_ms, 199,
        "the closed window must remain bounded at the close"
    );
    assert_eq!(
        scan.facts.leg_ready_ms, 190,
        "a stale Active observation must not revive ready time after the close"
    );
}

#[test]
fn a_final_heartbeat_with_no_ready_books_cannot_be_washed_out_by_silence() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("silent-tail.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    let end_ms = 7 * 24 * 60 * 60 * 1_000;
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: end_ms,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            end_ms,
            end_ms,
            None,
            0,
        )
        .expect("final heartbeat");
    writer.finish("duration_complete").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(scan.final_heartbeat_ready_tokens, Some(0));
    assert!(
        scan.heartbeat_ready_mismatch,
        "coverage must not claim a live ready book when the collector's final heartbeat says none are ready"
    );
    assert!(
        !scan.facts.replay_fidelity_pass,
        "a silent tail contradicted by heartbeat readiness must fail fidelity"
    );
}

#[test]
fn journal_settlement_alone_is_not_independent_postrun_resolution_evidence() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("no-postrun.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(
        &mut writer,
        vec![market("condition-1", &["token-1", "token-2"])],
        1,
    );
    writer
        .append(
            settlement("condition-1", "token-1", EXACT_SETTLEMENT_SOURCE),
            201,
            200,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(scan.facts.settled_legs, 2);
    assert!(
        !scan.facts.resolution_evidence_complete,
        "an in-journal settlement cannot prove that every admitted condition received a post-run resolution sweep"
    );
}

#[test]
fn a_later_keyset_poll_cannot_retroactively_prove_an_offset_fallback_snapshot() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("fallback-then-keyset.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::CatalogPoll(polyweather_collector::model::CatalogPollEvent {
                observed_at_ms: 10,
                source_sha256: Some("offset".to_string()),
                admitted_markets: 1,
                admitted_legs: 1,
                conflicting_conditions: 0,
                truncated: false,
                error: None,
                complete: false,
                pagination: Some("offset_fallback".to_string()),
            }),
            10,
            10,
            None,
            1,
        )
        .expect("offset poll");
    writer
        .append(
            EventPayload::CatalogPoll(polyweather_collector::model::CatalogPollEvent {
                observed_at_ms: 20,
                source_sha256: Some("keyset".to_string()),
                admitted_markets: 1,
                admitted_legs: 1,
                conflicting_conditions: 0,
                truncated: false,
                error: None,
                complete: true,
                pagination: None,
            }),
            20,
            20,
            None,
            1,
        )
        .expect("keyset poll");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(scan.catalog_offset_fallback_polls, 1);
    assert!(
        !scan.facts.catalog_complete,
        "one unverifiable offset snapshot keeps the session's catalog coverage incomplete even if a later keyset poll succeeds"
    );
}

#[test]
fn a_leg_that_was_ready_then_lost_its_book_before_close_remains_unready() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("ready-gap-close.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Gap(polyweather_collector::model::Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "disconnected".to_string(),
                exchange_ts_ms: 20,
                expected_sequence: None,
                observed_sequence: None,
            }),
            20,
            20,
            Some(0),
            1,
        )
        .expect("gap");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 30,
                source: "test".to_string(),
            }),
            30,
            30,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 40,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            40,
            40,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.unready_at_end_legs, 1,
        "a leg that was ready, then lost its book before close, must retain that tail unusability"
    );
    assert!(!scan.facts.replay_fidelity_pass);
}

#[test]
fn a_tighter_exchange_close_does_not_invent_tail_unusability() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("tighter-close.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 100,
                source: "test-close".to_string(),
            }),
            100,
            100,
            None,
            1,
        )
        .expect("first close");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 90,
                source: "test-tighter-close".to_string(),
            }),
            110,
            90,
            None,
            1,
        )
        .expect("tighter close");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 120,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            120,
            120,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.unready_at_end_legs, 0,
        "the leg had a full-depth book at the tighter exchange close"
    );
    assert!(
        scan.facts.replay_fidelity_pass,
        "tightening a close earlier than a live ready interval must preserve that interval"
    );
}

#[test]
fn a_late_in_window_gap_after_close_keeps_the_leg_unready() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("late-in-window-gap.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 100,
                source: "test".to_string(),
            }),
            100,
            100,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Gap(polyweather_collector::model::Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "disconnected".to_string(),
                exchange_ts_ms: 50,
                expected_sequence: None,
                observed_sequence: None,
            }),
            150,
            50,
            Some(0),
            1,
        )
        .expect("late gap");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 200,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            200,
            200,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(scan.late_gaps_after_close, 1);
    assert_eq!(
        scan.facts.leg_ready_ms, 40,
        "a late in-window gap must trim ready credit from the gap timestamp to the close"
    );
    assert_eq!(
        scan.facts.unready_at_end_legs, 1,
        "a gap inside the active window remains readiness evidence even when it arrives after the close"
    );
    assert!(!scan.facts.replay_fidelity_pass);
}

#[test]
fn a_terminal_ahead_of_its_receipt_time_fails_coverage_closed() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("future-terminal.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 9_000,
                source: "bad-clock".to_string(),
            }),
            2_000,
            9_000,
            None,
            1,
        )
        .expect("future close");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 2_100,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            2_100,
            2_100,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert!(
        !scan.facts.replay_pass,
        "a terminal exchange timestamp ahead of its local receipt must fail replay closed"
    );
    assert!(!scan.facts.replay_fidelity_pass);
}

#[test]
fn postrun_evidence_generated_before_the_journal_end_is_not_complete() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stale-postrun.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 10);
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read journal");
    let ended = records
        .iter()
        .map(|record| record.received_at_ms)
        .max()
        .expect("records");
    let evidence = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: ended - 1,
        source_journal: "stale".to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: SESSION_ID.to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: Some("slug".to_string()),
            token_ids: vec!["token-1".to_string()],
            status: PostrunResolutionStatus::Unresolved,
            closed: false,
            closed_time_ms: None,
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: ended - 1,
            source: "gamma".to_string(),
            note: None,
        }],
        note: "stale".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };
    let scan = scan_journal_with_postrun(
        &records,
        None,
        None,
        Some(&evidence),
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scan with stale postrun evidence");
    assert!(
        !scan.facts.resolution_evidence_complete,
        "post-run evidence generated before the journal ended cannot prove a post-window sweep"
    );
}

#[test]
fn a_membership_epoch_from_another_session_cannot_admit_tokens() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("foreign-membership.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    let epoch = MembershipJournal::new("foreign-session", 10)
        .append(
            10,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-1", &["token-1"])],
        )
        .expect("inner membership")
        .expect("new membership");
    writer
        .append(EventPayload::Membership(epoch), 10, 10, None, 1)
        .expect("foreign membership payload");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert!(!scan.facts.membership_monotonic);
    assert!(!scan.facts.replay_pass);
    assert_eq!(
        scan.facts.admitted_legs, 0,
        "an invalid membership payload must not admit any leg"
    );
}

#[test]
fn an_equal_timestamp_active_lifecycle_cannot_reopen_a_closed_leg() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("equal-active.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("initial snapshot");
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
        .expect("closed");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 200,
                source: "stale-active".to_string(),
            }),
            300,
            200,
            None,
            1,
        )
        .expect("equal timestamp active");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 310)),
            310,
            310,
            Some(0),
            1,
        )
        .expect("post-close snapshot");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.leg_active_ms, 199,
        "an Active at the terminal timestamp must not erase the close"
    );
    assert_eq!(
        scan.facts.leg_ready_ms, 190,
        "an Active at the terminal timestamp must not revive ready time"
    );
}

#[test]
fn a_later_active_lifecycle_cannot_reopen_an_exactly_settled_condition() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("settled-active.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            settlement("condition-1", "token-1", "gamma_closedTime_uma_resolved"),
            200,
            200,
            None,
            1,
        )
        .expect("exact settlement");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 300,
                source: "stale-catalog".to_string(),
            }),
            310,
            300,
            None,
            1,
        )
        .expect("stale active");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 310)),
            310,
            310,
            Some(0),
            1,
        )
        .expect("post-settlement book");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let coverage = scan_written_journal(&path);
    assert_eq!(
        coverage.facts.leg_active_ms, 199,
        "an exact settlement is terminal and later catalog state cannot reopen the leg"
    );
}

#[test]
fn a_post_close_repair_cannot_erase_an_in_window_tail_gap() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("post-close-repair-tail-gap.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 10)),
            10,
            10,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Gap(polyweather_collector::model::Gap {
                token_id: "token-1".to_string(),
                shard: 0,
                generation: 1,
                reason: "disconnected".to_string(),
                exchange_ts_ms: 190,
                expected_sequence: None,
                observed_sequence: None,
            }),
            190,
            190,
            Some(0),
            1,
        )
        .expect("in-window gap");
    writer
        .append(
            EventPayload::BookSnapshot(book("token-1", 250)),
            250,
            250,
            Some(0),
            1,
        )
        .expect("post-close repair observed before delayed close");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 200,
                source: "gamma_closedTime".to_string(),
            }),
            260,
            200,
            None,
            1,
        )
        .expect("delayed close");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.unready_at_end_legs, 1,
        "a post-close snapshot must not erase the fact that the book was unready at the active close"
    );
    assert!(!scan.facts.replay_fidelity_pass);
}

#[test]
fn a_stale_closed_lifecycle_cannot_truncate_a_later_active_window() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stale-close.jsonl");
    let mut writer = JournalWriter::create(&path, SESSION_ID).expect("writer");
    append_membership(&mut writer, vec![market("condition-1", &["token-1"])], 1);
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 100,
                source: "catalog-active".to_string(),
            }),
            100,
            100,
            None,
            1,
        )
        .expect("active lifecycle");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-1".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 50,
                source: "stale-close".to_string(),
            }),
            200,
            50,
            None,
            1,
        )
        .expect("stale close");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 500,
                registered_tokens: 1,
                ready_tokens: 0,
            }),
            500,
            500,
            None,
            0,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let scan = scan_written_journal(&path);
    assert_eq!(
        scan.facts.leg_active_ms, 499,
        "a stale close must not truncate the window after a newer Active observation"
    );
    assert_eq!(
        scan.facts.lifecycle_closes_observed, 0,
        "a stale close is not a lifecycle close observation"
    );
}
