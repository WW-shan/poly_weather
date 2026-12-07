use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookSnapshot, FeeSchedule, Gap, Level, LifecycleEvent, LifecycleState, MarketMetadata,
    OutcomeLeg, PublicTrade, PublicTradeSource, SettlementEvent, ShardRebalance, Side,
};
use polyweather_collector::replay::{
    replay_journal_path, replay_journal_path_for_tokens, ReplayClock, ReplayEngine,
};
use rust_decimal::Decimal;
use std::collections::BTreeMap;
use std::str::FromStr;
use tempfile::tempdir;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("valid decimal")
}

fn market(condition_id: &str, token_id: &str) -> MarketMetadata {
    MarketMetadata {
        condition_id: condition_id.to_string(),
        event_slug: "weather-event".to_string(),
        slug: "market".to_string(),
        question: "question".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("1")),
        neg_risk: None,
        fee_schedule: Some(FeeSchedule {
            rate: Decimal::ZERO,
            exponent: 0,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: false,
            source: "test".to_string(),
        }),
        outcomes: vec![
            OutcomeLeg {
                token_id: token_id.to_string(),
                outcome_index: 0,
                label: "YES".to_string(),
            },
            OutcomeLeg {
                token_id: format!("{token_id}-no"),
                outcome_index: 1,
                label: "NO".to_string(),
            },
        ],
        observed_at_ms: 1_000,
        source: "test".to_string(),
    }
}

fn snapshot(token_id: &str, timestamp_ms: i64) -> BookSnapshot {
    BookSnapshot {
        token_id: token_id.to_string(),
        exchange_ts_ms: timestamp_ms,
        sequence: Some(timestamp_ms as u64),
        hash: Some(format!("snapshot-{timestamp_ms}")),
        bids: vec![Level {
            price: d("0.40"),
            size: d("5"),
        }],
        asks: vec![Level {
            price: d("0.45"),
            size: d("5"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("1")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    }
}

fn append_membership_after_terminal(
    writer: &mut JournalWriter,
    session_id: &str,
    condition_id: &str,
    token_id: &str,
) {
    let epoch = MembershipJournal::new(session_id, 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market(condition_id, token_id)],
        )
        .expect("membership epoch")
        .expect("new membership");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership record");
}

fn assert_terminal_before_membership_is_preserved(engine: ReplayEngine) {
    assert!(
        engine.lifecycle().contains_key("condition"),
        "a lifecycle observed after its exchange timestamp but before membership must not be lost"
    );
    assert_eq!(
        engine.settlements().len(),
        1,
        "a settlement observed after its exchange timestamp but before membership must not be lost"
    );
    assert_eq!(
        engine.summary().future_observed_events,
        2,
        "both terminal observations must be counted as future-observed deferrals"
    );
    assert!(
        engine.snapshot("token").is_none(),
        "the deferred terminal must close the condition before the later book event is applied"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        1,
        "the post-terminal book event must be out of scope after the terminal is applied"
    );
}

fn run_terminal_before_membership(scoped: bool) {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("terminal-before-membership.jsonl");
    let session = "terminal-before-membership";
    let mut writer = JournalWriter::create(&path, session).expect("writer");

    // Exchange order puts both terminal records before the membership that
    // admits their condition, even though the collector received them earlier.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 500,
                source: "gamma_closedTime".to_string(),
            }),
            900,
            500,
            None,
            1,
        )
        .expect("closed lifecycle");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "condition".to_string(),
                winning_token_id: "token".to_string(),
                resolved_at_ms: 600,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            950,
            600,
            None,
            1,
        )
        .expect("settlement");
    append_membership_after_terminal(&mut writer, session, "condition", "token");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token", 1_100)),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("book after membership");
    writer.finish("test").expect("finish");

    let engine = if scoped {
        let tokens = vec!["token".to_string()];
        replay_journal_path_for_tokens(
            ReplayClock::Exchange,
            &path,
            &tokens,
            100,
            ContinuityPolicy::ExchangeSequenceRequired,
        )
        .expect("scoped replay")
        .0
    } else {
        replay_journal_path(
            ReplayClock::Exchange,
            &path,
            100,
            ContinuityPolicy::ExchangeSequenceRequired,
        )
        .expect("full replay")
    };
    assert_terminal_before_membership_is_preserved(engine);
}

#[test]
fn full_exchange_replay_preserves_terminal_before_admission() {
    run_terminal_before_membership(false);
}

#[test]
fn scoped_exchange_replay_preserves_terminal_before_target_admission() {
    run_terminal_before_membership(true);
}

#[test]
fn scoped_exchange_replay_counts_never_admitted_terminal_as_out_of_scope() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("never-admitted-terminal.jsonl");
    let mut writer = JournalWriter::create(&path, "never-admitted-terminal").expect("writer");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "missing-condition".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 500,
                source: "test".to_string(),
            }),
            900,
            500,
            None,
            1,
        )
        .expect("unadmitted lifecycle");
    writer.finish("test").expect("finish");

    let tokens = vec!["missing-token".to_string()];
    let (engine, _) = replay_journal_path_for_tokens(
        ReplayClock::Exchange,
        &path,
        &tokens,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scoped replay");
    assert!(engine.membership().epochs().is_empty());
    assert!(
        engine.lifecycle().is_empty(),
        "a terminal whose condition is never admitted must never alter lifecycle state"
    );
    assert_eq!(engine.summary().future_observed_events, 1);
    assert_eq!(
        engine.summary().out_of_scope_events,
        1,
        "the deferred terminal must be counted instead of silently disappearing"
    );
}

#[test]
fn scoped_exchange_replay_keeps_shard_rebalance_evidence_visible() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("shard-rebalance.jsonl");
    let mut writer = JournalWriter::create(&path, "shard-rebalance").expect("writer");
    writer
        .append(
            EventPayload::ShardRebalance(ShardRebalance {
                observed_at_ms: 500,
                token_weights: [("token".to_string(), 7)].into(),
                max_weight_per_shard: 10,
                retired_shards: vec![0],
                created_shards: vec![1],
                plan: vec![vec!["token".to_string()]],
                reason: Some("activity".to_string()),
                retired_tokens: Vec::new(),
                condition_ids: Vec::new(),
                max_tokens_per_shard: Some(1),
                activity_bucket_ms: Some(100),
                activity_window_buckets: Some(3),
            }),
            500,
            500,
            None,
            1,
        )
        .expect("rebalance");
    writer.finish("test").expect("finish");

    let tokens = vec!["token".to_string()];
    let (engine, _) = replay_journal_path_for_tokens(
        ReplayClock::Exchange,
        &path,
        &tokens,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("scoped replay");
    assert_eq!(engine.shard_rebalances(), 1);
    assert_eq!(engine.last_shard_rebalance_observed_at_ms(), Some(500));
    assert_eq!(engine.summary().shard_rebalances, 1);
    assert_eq!(
        engine.summary().last_shard_rebalance_observed_at_ms,
        Some(500),
        "replay reports must expose the causal rebalance evidence, not only an accessor"
    );
}

#[test]
fn retired_leg_remains_in_membership_and_pit_replay_but_leaves_live_scope() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("retired-membership.jsonl");
    let session = "retired-membership";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let retired = market("condition-retired", "retired");
    let open = market("condition-open", "open");
    let epoch = MembershipJournal::new(session, 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![retired.clone(), open.clone()],
        )
        .expect("membership epoch")
        .expect("new membership");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("retired", 1_010)),
            1_010,
            1_010,
            Some(0),
            1,
        )
        .expect("retired snapshot before close");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("open", 1_010)),
            1_010,
            1_010,
            Some(0),
            1,
        )
        .expect("open snapshot before close");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-retired".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_020,
                source: "test".to_string(),
            }),
            1_020,
            1_020,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::ShardRebalance(ShardRebalance {
                observed_at_ms: 1_025,
                token_weights: BTreeMap::from([("retired".to_string(), 10)]),
                max_weight_per_shard: 100,
                retired_shards: vec![0],
                created_shards: vec![1],
                plan: vec![vec!["open".to_string(), "open-no".to_string()]],
                reason: Some("lifecycle_retire".to_string()),
                retired_tokens: vec!["retired".to_string(), "retired-no".to_string()],
                condition_ids: vec!["condition-retired".to_string()],
                max_tokens_per_shard: Some(25),
                activity_bucket_ms: Some(100),
                activity_window_buckets: Some(3),
            }),
            1_025,
            1_025,
            None,
            1,
        )
        .expect("rebalance");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("retired", 1_030)),
            1_030,
            1_030,
            Some(1),
            2,
        )
        .expect("retired snapshot after close");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("open", 1_030)),
            1_030,
            1_030,
            Some(1),
            2,
        )
        .expect("open snapshot after close");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut exchange = ReplayEngine::new(ReplayClock::Exchange);
    let mut saw_retired_before_close = false;
    for record in &records {
        exchange.process(record).expect("exchange replay");
        if matches!(
            &record.payload,
            EventPayload::BookSnapshot(book) if book.token_id == "retired"
        ) && record.exchange_ts_ms == 1_010
        {
            assert!(
                exchange.snapshot("retired").is_some(),
                "the retired leg must remain replayable at a decision time before its close"
            );
            saw_retired_before_close = true;
        }
    }
    assert!(saw_retired_before_close);
    assert!(
        exchange
            .membership()
            .tokens_at(9_999)
            .iter()
            .any(|token| token == "retired"),
        "retirement must not remove a token from append-only membership"
    );
    assert!(
        exchange.snapshot("retired").is_none(),
        "the retired leg must leave the live replay scope after its exact close"
    );
    assert!(exchange.snapshot("open").is_some());
    assert_eq!(exchange.summary().shard_rebalances, 1);

    let mut receive = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        receive.process(record).expect("receive replay");
    }
    assert!(
        receive.summary().out_of_scope_events >= 1,
        "post-retirement book traffic must be out of scope"
    );
    assert!(receive
        .membership()
        .tokens_at(9_999)
        .iter()
        .any(|token| token == "retired"));
}

#[test]
fn replay_rejects_a_settlement_winner_outside_the_admitted_condition() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("bad-settlement-winner.jsonl");
    let session = "bad-settlement-winner";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_membership_after_terminal(&mut writer, session, "condition", "token");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "condition".to_string(),
                winning_token_id: "not-an-outcome".to_string(),
                resolved_at_ms: 1_100,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            1_100,
            1_100,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Receive);
    let error = records
        .iter()
        .find_map(|record| engine.process(record).err())
        .expect("a settlement winner outside the admitted condition must fail replay");
    assert!(error.to_string().contains("winner"), "{error}");
    assert!(engine.settlements().is_empty());
}

#[test]
fn stale_active_lifecycle_cannot_reopen_a_closed_condition() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("stale-active.jsonl");
    let session = "stale-active";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_membership_after_terminal(&mut writer, session, "condition", "token");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token", 1_100)),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_200,
                source: "gamma_closedTime".to_string(),
            }),
            1_200,
            1_200,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 1_100,
                source: "stale-catalog".to_string(),
            }),
            1_300,
            1_100,
            None,
            1,
        )
        .expect("stale active");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token", 1_400)),
            1_400,
            1_400,
            Some(0),
            1,
        )
        .expect("post-close snapshot");
    writer.finish("test").expect("finish");

    let engine = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("replay");
    assert!(
        engine.snapshot("token").is_none(),
        "a stale Active record carries an exchange time before the confirmed close and must not reopen the book"
    );
}

#[test]
fn a_terminal_timestamp_ahead_of_its_local_observation_is_rejected() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("future-terminal.jsonl");
    let session = "future-terminal";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_membership_after_terminal(&mut writer, session, "condition", "token");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 9_000,
                source: "bad-clock".to_string(),
            }),
            2_000,
            9_000,
            None,
            1,
        )
        .expect("future lifecycle");
    writer.finish("test").expect("finish");

    let error = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("a close stamped ahead of its local receipt must fail replay closed");
    assert!(error.to_string().contains("future"));
}

#[test]
fn replay_rejects_a_nonexact_public_settlement_source() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("nonexact-settlement.jsonl");
    let session = "nonexact-settlement";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition", "token")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "condition".to_string(),
                winning_token_id: "token".to_string(),
                resolved_at_ms: 2_000,
                source: "gamma".to_string(),
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");

    let error = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("only exact public settlement evidence may terminate replay");
    assert!(error.to_string().contains("exact public"), "{error}");
}

#[test]
fn equal_timestamp_active_lifecycle_cannot_reopen_a_closed_condition() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("equal-active.jsonl");
    let session = "equal-active";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let mut membership = MembershipJournal::new(session, 100);
    let epoch = membership
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition", "token")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token", 1_100)),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_200,
                source: "gamma_closedTime".to_string(),
            }),
            1_200,
            1_200,
            None,
            1,
        )
        .expect("close");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 1_200,
                source: "stale-catalog".to_string(),
            }),
            1_300,
            1_200,
            None,
            1,
        )
        .expect("equal timestamp active");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token", 1_400)),
            1_400,
            1_400,
            Some(0),
            1,
        )
        .expect("post-close snapshot");
    writer.finish("test").expect("finish");

    let engine = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("replay");
    assert!(
        engine.snapshot("token").is_none(),
        "an Active record at the terminal timestamp cannot reopen the condition"
    );
}

#[test]
fn replay_gap_payload_preserves_the_sequence_repair_floor() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("journal-sequence-gap.jsonl");
    let session = "journal-sequence-gap";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let mut membership = MembershipJournal::new(session, 100);
    let epoch = membership
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition", "token")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    let mut initial = snapshot("token", 1_000);
    initial.sequence = Some(10);
    writer
        .append(
            EventPayload::BookSnapshot(initial),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Gap(Gap {
                token_id: "token".to_string(),
                shard: 0,
                generation: 1,
                reason: "sequence_gap".to_string(),
                exchange_ts_ms: 1_013,
                expected_sequence: Some(11),
                observed_sequence: Some(13),
            }),
            1_013,
            1_013,
            Some(0),
            1,
        )
        .expect("sequence gap");
    let mut stale_repair = snapshot("token", 1_010);
    stale_repair.sequence = Some(10);
    writer
        .append(
            EventPayload::BookSnapshot(stale_repair),
            1_020,
            1_010,
            Some(0),
            1,
        )
        .expect("stale repair snapshot");
    writer.finish("test").expect("finish");

    let engine = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("replay");
    assert!(
        engine.snapshot("token").is_none(),
        "a snapshot at the already-applied sequence cannot recover the journalled missing range"
    );
}

#[test]
fn exchange_replay_clears_its_scope_cache_after_membership() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("scope-cache-membership.jsonl");
    let session = "scope-cache-membership";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let mut before = snapshot("token", 100);
    before.sequence = Some(1);
    writer
        .append(EventPayload::BookSnapshot(before), 90, 100, Some(0), 1)
        .expect("pre-membership snapshot");

    let mut membership = MembershipJournal::new(session, 1);
    let epoch = membership
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition", "token")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");

    let mut after = snapshot("token", 100);
    after.sequence = Some(2);
    writer
        .append(EventPayload::BookSnapshot(after), 101, 100, Some(0), 1)
        .expect("post-membership snapshot");
    writer.finish("test").expect("finish");

    let engine = replay_journal_path(
        ReplayClock::Exchange,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("exchange replay");
    assert!(
        engine.snapshot("token").is_some(),
        "membership must invalidate an exchange-time scope cache built before admission"
    );
}

#[test]
fn replay_rejects_a_public_trade_stamped_after_receipt() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("future-trade.jsonl");
    let mut writer = JournalWriter::create(&path, "future-trade-session").expect("writer");
    let epoch = MembershipJournal::new("future-trade-session", 1_000)
        .append(
            1_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-trade", "trade-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 1_000, 1_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "trade-token".to_string(),
                exchange_ts_ms: 9_000,
                price: d("0.50"),
                size: d("1"),
                side: Side::Buy,
                trade_id: None,
                source: PublicTradeSource::DataApi,
            }),
            1_000,
            9_000,
            None,
            1,
        )
        .expect("future trade");
    writer.finish("test").expect("finish");
    let error = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("future public trade must fail replay");
    assert!(
        error.to_string().contains("public trade timestamp"),
        "{error}"
    );
}

#[test]
fn replay_rejects_a_membership_observation_ahead_of_its_journal_record() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("future-membership.jsonl");
    let session = "future-membership";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let mut membership = MembershipJournal::new(session, 1);
    let epoch = membership
        .append(
            2_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition", "token")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 1_900, 1_900, None, 1)
        .expect("membership record");
    writer.finish("test").expect("finish");

    let error = replay_journal_path(
        ReplayClock::Receive,
        &path,
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("membership cannot be observed after the local record that carries it");
    assert!(error.to_string().contains("membership"), "{error}");
}
