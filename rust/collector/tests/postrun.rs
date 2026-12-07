use polyweather_collector::journal::{EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{FeeSchedule, MarketMetadata, OutcomeLeg, TimestampMs};
use polyweather_collector::postrun::{
    read_membership_snapshot, resolution_from_gamma, PostrunResolution, PostrunResolutionEvidence,
    PostrunResolutionStatus, POSTRUN_SCHEMA,
};
use polyweather_collector::public_api::{GammaMarketResolution, GammaResolutionOutcome};
use rust_decimal::Decimal;
use std::str::FromStr;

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
        observed_at_ms: 1_000,
        source: "test".to_string(),
    }
}

fn gamma(condition_id: &str, token_ids: [&str; 2]) -> GammaMarketResolution {
    GammaMarketResolution {
        condition_id: condition_id.to_string(),
        closed: true,
        closed_time_ms: Some(5_000),
        uma_resolution_status: Some("resolved".to_string()),
        outcomes: token_ids
            .into_iter()
            .map(|token_id| GammaResolutionOutcome {
                token_id: token_id.to_string(),
                label: "outcome".to_string(),
                price: Some(Decimal::ZERO),
            })
            .collect(),
        winning_token_id: None,
        exact_settlement: false,
    }
}

#[test]
fn postrun_resolution_maps_exact_gamma_settlement() {
    let mut row = gamma("condition-1", ["token-1", "token-2"]);
    row.outcomes[0].price = Some(Decimal::ONE);
    row.outcomes[1].price = Some(Decimal::ZERO);
    row.winning_token_id = Some("token-1".to_string());
    row.exact_settlement = true;

    let resolution = resolution_from_gamma(&market(), Some(&row), 9_000 as TimestampMs);

    assert_eq!(resolution.status, PostrunResolutionStatus::Settled);
    assert!(resolution.closed);
    assert!(resolution.exact_settlement);
    assert_eq!(resolution.closed_time_ms, Some(5_000));
    assert_eq!(resolution.winning_token_id.as_deref(), Some("token-1"));
    assert_eq!(resolution.observed_at_ms, 9_000);
}

#[test]
fn postrun_resolution_rejects_a_token_mismatch() {
    let row = gamma("condition-1", ["token-1", "other-token"]);

    let resolution = resolution_from_gamma(&market(), Some(&row), 9_000);

    assert_eq!(resolution.status, PostrunResolutionStatus::Invalid);
    assert!(!resolution.closed);
    assert!(!resolution.exact_settlement);
    assert!(resolution
        .note
        .as_deref()
        .is_some_and(|note| note.contains("token")));
}

#[test]
fn postrun_resolution_marks_a_missing_gamma_row() {
    let resolution = resolution_from_gamma(&market(), None, 9_000);

    assert_eq!(resolution.status, PostrunResolutionStatus::Missing);
    assert!(!resolution.closed);
    assert!(!resolution.exact_settlement);
    assert_eq!(resolution.token_ids, vec!["token-1", "token-2"]);
}

#[test]
fn postrun_resolution_keeps_a_closed_unresolved_row_as_closed() {
    let mut row = gamma("condition-1", ["token-1", "token-2"]);
    row.uma_resolution_status = Some("unresolved".to_string());

    let resolution = resolution_from_gamma(&market(), Some(&row), 9_000);

    assert_eq!(resolution.status, PostrunResolutionStatus::Closed);
    assert!(resolution.closed);
    assert!(!resolution.exact_settlement);
}

#[test]
fn postrun_resolution_does_not_settle_without_a_closed_time() {
    let mut row = gamma("condition-1", ["token-1", "token-2"]);
    row.closed = false;
    row.closed_time_ms = None;
    row.exact_settlement = true;
    row.winning_token_id = Some("token-1".to_string());

    let resolution = resolution_from_gamma(&market(), Some(&row), 9_000);

    assert_eq!(resolution.status, PostrunResolutionStatus::Unresolved);
    assert!(!resolution.exact_settlement);
    assert_eq!(resolution.winning_token_id.as_deref(), Some("token-1"));
}

#[test]
fn postrun_resolution_ignores_a_closed_time_without_a_closed_flag() {
    let mut row = gamma("condition-1", ["token-1", "token-2"]);
    row.closed = false;

    let resolution = resolution_from_gamma(&market(), Some(&row), 9_000);

    assert_eq!(resolution.status, PostrunResolutionStatus::Unresolved);
    assert!(!resolution.closed);
    assert_eq!(resolution.closed_time_ms, None);
}

#[test]
fn postrun_evidence_helpers_do_not_count_an_unclosed_row() {
    let evidence = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 9_000,
        source_journal: "journal".to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "session".to_string(),
        postrun: true,
        conditions: vec![PostrunResolution {
            condition_id: "condition-1".to_string(),
            slug: None,
            token_ids: vec!["token-1".to_string(), "token-2".to_string()],
            status: PostrunResolutionStatus::Unresolved,
            closed: false,
            closed_time_ms: Some(5_000),
            uma_resolution_status: None,
            exact_settlement: true,
            winning_token_id: Some("token-1".to_string()),
            observed_at_ms: 9_000,
            source: "gamma_postrun".to_string(),
            note: None,
        }],
        note: "postrun".to_string(),
        admitted_conditions: 1,
        swept_conditions: 1,
        sweep_complete: true,
    };

    assert_eq!(evidence.closed_within(1_000, 10_000), 0);
    assert_eq!(evidence.settled_within(1_000, 10_000), 0);
}

#[test]
fn membership_snapshot_reads_a_compressed_append_only_journal() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("membership.jsonl.gz");
    let mut writer = JournalWriter::create_compressed(&path, "membership-session").expect("writer");
    let epoch = MembershipJournal::new("membership-session", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("append");
    writer.finish("test").expect("finish");

    let (session_id, markets) = read_membership_snapshot(&path).expect("snapshot");

    assert_eq!(session_id, "membership-session");
    assert_eq!(markets.len(), 1);
    assert_eq!(markets["condition-1"].outcomes.len(), 2);
}

#[test]
fn postrun_evidence_load_rejects_a_non_postrun_document() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("not-postrun.json");
    std::fs::write(
        &path,
        serde_json::to_vec(&serde_json::json!({
            "schema": POSTRUN_SCHEMA,
            "generated_at_ms": 1_000,
            "source_journal": "journal",
            "session_id": "session",
            "postrun": false,
            "conditions": [],
            "note": "not postrun",
        }))
        .expect("json"),
    )
    .expect("write");

    assert!(PostrunResolutionEvidence::load(&path).is_err());
}

#[test]
fn membership_snapshot_rejects_mixed_session_ids() {
    let dir = tempfile::tempdir().expect("tempdir");
    let first_path = dir.path().join("first.jsonl");
    let second_path = dir.path().join("second.jsonl");
    let mixed_path = dir.path().join("mixed.jsonl");
    let mut first = JournalWriter::create(&first_path, "session-a").expect("first writer");
    let first_epoch = MembershipJournal::new("session-a", 1_000)
        .append(1_000, None, None, MembershipReason::Startup, vec![market()])
        .expect("membership")
        .expect("new");
    first
        .append(EventPayload::Membership(first_epoch), 1_000, 1_000, None, 1)
        .expect("first append");
    first.sync().expect("first sync");
    let mut second = JournalWriter::create(&second_path, "session-b").expect("second writer");
    let mut second_market = market();
    second_market.condition_id = "condition-2".to_string();
    second_market.outcomes[0].token_id = "token-3".to_string();
    second_market.outcomes[1].token_id = "token-4".to_string();
    let second_epoch = MembershipJournal::new("session-b", 2_000)
        .append(
            2_000,
            None,
            None,
            MembershipReason::Startup,
            vec![second_market],
        )
        .expect("membership")
        .expect("new");
    second
        .append(
            EventPayload::Membership(second_epoch),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("second append");
    second.sync().expect("second sync");
    std::fs::write(
        &mixed_path,
        format!(
            "{}{}",
            std::fs::read_to_string(&first_path).expect("first read"),
            std::fs::read_to_string(&second_path).expect("second read")
        ),
    )
    .expect("mixed write");

    assert!(read_membership_snapshot(&mixed_path).is_err());
}

#[test]
fn postrun_evidence_records_that_a_sweep_covered_only_a_subset_of_conditions() {
    // `--max-conditions` truncates the admitted list. Without an explicit
    // coverage record, the resulting evidence looks like a complete sweep of
    // every admitted condition, so a reader cannot tell that conditions were
    // never queried. This must be visible in the evidence itself, not only in
    // the command line.
    let evidence = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 5_000,
        source_journal: "journal.jsonl.gz".to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "session".to_string(),
        postrun: true,
        conditions: vec![],
        note: "postrun=true".to_string(),
        admitted_conditions: 10,
        swept_conditions: 3,
        sweep_complete: false,
    };

    let value = serde_json::to_value(&evidence).expect("serialize");
    assert_eq!(value["admitted_conditions"], 10);
    assert_eq!(value["swept_conditions"], 3);
    assert_eq!(
        value["sweep_complete"], false,
        "a truncated sweep must not claim completeness"
    );

    // The loaded form must preserve the same fields, so a downstream coverage
    // report cannot lose the truncation marker.
    let round_trip: PostrunResolutionEvidence = serde_json::from_value(value).expect("deserialize");
    assert_eq!(round_trip.admitted_conditions, 10);
    assert_eq!(round_trip.swept_conditions, 3);
    assert!(!round_trip.sweep_complete);
}

#[test]
fn postrun_evidence_marks_a_full_sweep_complete() {
    let evidence = PostrunResolutionEvidence {
        schema: POSTRUN_SCHEMA.to_string(),
        generated_at_ms: 5_000,
        source_journal: "journal.jsonl.gz".to_string(),
        source_journal_sha256: None,
        source_journal_bytes: None,
        session_id: "session".to_string(),
        postrun: true,
        conditions: vec![],
        note: "postrun=true".to_string(),
        admitted_conditions: 4,
        swept_conditions: 4,
        sweep_complete: true,
    };
    let value = serde_json::to_value(&evidence).expect("serialize");
    assert_eq!(value["sweep_complete"], true);
    assert_eq!(value["admitted_conditions"], value["swept_conditions"]);
}
