use polyweather_collector::book::BookCache;
use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::catalog::{parse_catalog_page, ProfileSpec};
use polyweather_collector::coverage::{
    DeliveryLatency, LifecycleDenominatorBasis, TradeDenominatorBasis,
};
use polyweather_collector::execution::{
    fee_for_fill, simulate_journal_path, simulate_records, simulate_records_with_queue_model,
    ExecutionSimulator, OrderIntent, QueueModel, SimulationSpec,
};
use polyweather_collector::journal::{
    read_journal, EventPayload, JournalOrder, JournalWriter, OrderedJournalReader,
};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookDelta, BookSnapshot, FeeSchedule, Heartbeat, Level, LevelChange, LifecycleEvent,
    LifecycleState, MarketMetadata, OutcomeLeg, PublicTrade, SettlementEvent, Side, TickSizeChange,
    TradeSweepEvent,
};
use polyweather_collector::readiness::{
    evaluate_readiness, CoverageFacts, ReadinessPolicy, ReadinessStatus, SequenceContinuity,
    StorageMetrics,
};
use polyweather_collector::replay::{
    replay_journal_path_for_tokens, replay_records, ReplayClock, ReplayEngine,
};
use rust_decimal::Decimal;
use serde_json::json;
use std::process::Command;
use std::str::FromStr;
use tempfile::tempdir;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("valid decimal")
}

fn market(condition: &str, token: &str) -> MarketMetadata {
    MarketMetadata {
        condition_id: condition.to_string(),
        event_slug: "weather-event".to_string(),
        slug: "highest-temperature-test".to_string(),
        question: "Will the test pass?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: Some(2_000_000),
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: None,
        fee_schedule: Some(FeeSchedule {
            rate: d("0.05"),
            exponent: 1,
            taker_only: true,
            rebate_rate: Some(d("0.25")),
            fees_enabled: true,
            source: "gamma".to_string(),
        }),
        outcomes: vec![
            OutcomeLeg {
                token_id: token.to_string(),
                outcome_index: 0,
                label: "YES".to_string(),
            },
            OutcomeLeg {
                token_id: format!("{token}-no"),
                outcome_index: 1,
                label: "NO".to_string(),
            },
        ],
        observed_at_ms: 100,
        source: "test".to_string(),
    }
}

fn snapshot(token: &str, ts: i64, seq: Option<u64>) -> BookSnapshot {
    BookSnapshot {
        token_id: token.to_string(),
        exchange_ts_ms: ts,
        sequence: seq,
        hash: Some(format!("hash-{ts}")),
        bids: vec![
            Level {
                price: d("0.40"),
                size: d("5"),
            },
            Level {
                price: d("0.39"),
                size: d("7"),
            },
        ],
        asks: vec![
            Level {
                price: d("0.45"),
                size: d("8"),
            },
            Level {
                price: d("0.46"),
                size: d("9"),
            },
        ],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    }
}

fn book(token: &str, ts: i64) -> BookSnapshot {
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

fn delta(token: &str, ts: i64, seq: Option<u64>) -> BookDelta {
    BookDelta {
        token_id: token.to_string(),
        exchange_ts_ms: ts,
        sequence: seq,
        hash: None,
        best_bid: None,
        best_ask: None,
        changes: vec![polyweather_collector::model::LevelChange {
            price: d("0.45"),
            size: d("3"),
            side: Side::Sell,
        }],
    }
}

#[test]
fn profile_parses_generic_outcome_legs_and_never_infers_missing_fees() {
    let profile = ProfileSpec::from_toml_str(include_str!("../../profiles/weather.toml"))
        .expect("profile parses");
    assert_eq!(profile.name, "weather");
    assert_eq!(profile.book_resync_seconds, 240);

    let page = json!([{
        "slug": "weather-event",
        "markets": [{
            "conditionId": "0xcondition",
            "slug": "highest-temperature-test",
            "question": "Will the test pass?",
            "active": true,
            "closed": false,
            "acceptingOrders": true,
            "endDate": "2026-12-04T00:00:00Z",
            "orderPriceMinTickSize": "0.01",
            "orderMinSize": "5",
            "feesEnabled": true,
            "feeSchedule": {"rate": "0.05", "exponent": 1, "takerOnly": true, "rebateRate": "0.25"},
            "outcomes": "[\"YES\", \"NO\"]",
            "clobTokenIds": "[\"yes-token\", \"no-token\"]"
        }]
    }]);
    let parsed = parse_catalog_page(&profile, &page, 1_000, "source-hash").expect("catalog parses");
    assert_eq!(parsed.markets.len(), 1);
    assert_eq!(parsed.markets[0].outcomes.len(), 2);
    assert_eq!(parsed.markets[0].outcomes[0].token_id, "yes-token");
    assert_eq!(parsed.markets[0].outcomes[1].label, "NO");
    assert_eq!(
        parsed.markets[0].fee_schedule.as_ref().unwrap().rate,
        d("0.05")
    );

    let missing_fee = json!([{
        "slug": "weather-event",
        "markets": [{
            "conditionId": "0xmissing",
            "slug": "highest-temperature-test",
            "active": true,
            "closed": false,
            "acceptingOrders": true,
            "orderPriceMinTickSize": "0.01",
            "orderMinSize": "5",
            "outcomes": ["YES", "NO"],
            "clobTokenIds": ["a", "b"]
        }]
    }]);
    let parsed = parse_catalog_page(&profile, &missing_fee, 1_001, "source-hash")
        .expect("missing fee is retained as unknown");
    assert!(parsed.markets[0].fee_schedule.is_none());

    let disabled_fee = json!([{
        "slug": "weather-event",
        "markets": [{
            "conditionId": "0xdisabled",
            "slug": "highest-temperature-test",
            "active": true,
            "closed": false,
            "acceptingOrders": true,
            "feesEnabled": false,
            "outcomes": ["YES", "NO"],
            "clobTokenIds": ["c", "d"]
        }]
    }]);
    let parsed = parse_catalog_page(&profile, &disabled_fee, 1_002, "source-hash")
        .expect("explicit disabled fees are a zero schedule");
    let schedule = parsed.markets[0]
        .fee_schedule
        .as_ref()
        .expect("explicit zero");
    assert!(!schedule.fees_enabled);
    assert_eq!(schedule.rate, Decimal::ZERO);
}

#[test]
fn catalog_requires_explicit_active_closed_and_defaults_missing_accepting_orders_to_false() {
    let profile = ProfileSpec::from_toml_str(include_str!("../../profiles/weather.toml"))
        .expect("profile parses");
    let base = json!({
        "conditionId": "0xambiguity",
        "slug": "highest-temperature-test",
        "question": "Will the test pass?",
        "active": true,
        "closed": false,
        "acceptingOrders": true,
        "outcomes": ["YES", "NO"],
        "clobTokenIds": ["yes-token", "no-token"]
    });
    for missing in ["active", "closed"] {
        let mut market = base.clone();
        market.as_object_mut().expect("object").remove(missing);
        let page = json!([{ "slug": "weather-event", "markets": [market] }]);
        let parsed =
            parse_catalog_page(&profile, &page, 1_000, "source-hash").expect("page still parses");
        assert!(
            parsed.markets.is_empty(),
            "a market missing {missing} must not be silently admitted"
        );
        assert!(
            !parsed.conflicting_conditions.is_empty(),
            "a market missing {missing} must be quarantined, not dropped"
        );
    }

    let mut missing_accepting = base;
    missing_accepting
        .as_object_mut()
        .expect("object")
        .remove("acceptingOrders");
    let page = json!([{ "slug": "weather-event", "markets": [missing_accepting] }]);
    let parsed = parse_catalog_page(&profile, &page, 1_001, "source-hash").expect("page parses");
    assert_eq!(parsed.markets.len(), 1);
    assert!(
        !parsed.markets[0].accepting_orders,
        "missing acceptingOrders is unknown and must fail closed for execution"
    );
}

#[test]
fn a_non_weather_profile_parses_and_admits_all_outcome_legs() {
    let profile = ProfileSpec::from_toml_str(
        r#"
name = "compute"
category = "compute"
tag_slug = "compute"
include_active = true
include_closed = false
min_volume_24h = "0"
catalog_poll_seconds = 10
trade_poll_seconds = 30
shard_size = 50
ready_timeout_seconds = 90
pilot_min_hours = 24
full_min_days = 7
full_min_active_events = 1
full_min_public_trades = 1
full_min_settled_legs = 1
min_leg_ready_fraction = "0.99"
max_unresolved_gap_seconds = 60
min_trade_coverage = "0.90"
queue_model = "public_l2_touch_conservative_v1"
"#,
    )
    .expect("generic compute profile parses");
    let page = json!([{
        "slug": "compute-event",
        "markets": [{
            "conditionId": "0xcompute",
            "slug": "compute-market",
            "question": "Which compute outcome?",
            "active": true,
            "closed": false,
            "acceptingOrders": true,
            "outcomes": ["A", "B", "C"],
            "clobTokenIds": ["a-token", "b-token", "c-token"]
        }]
    }]);

    let parsed =
        parse_catalog_page(&profile, &page, 2_000, "compute-hash").expect("compute catalog parses");

    assert_eq!(profile.tag_slug, "compute");
    assert_eq!(parsed.markets.len(), 1);
    assert_eq!(parsed.markets[0].outcomes.len(), 3);
}

fn minimal_profile_toml(queue_model: &str, min_leg_ready_fraction: &str) -> String {
    format!(
        r#"
name = "compute"
category = "compute"
tag_slug = "compute"
include_active = true
include_closed = false
min_volume_24h = "0"
catalog_poll_seconds = 10
trade_poll_seconds = 30
shard_size = 50
ready_timeout_seconds = 90
pilot_min_hours = 24
full_min_days = 7
full_min_active_events = 1
full_min_public_trades = 1
full_min_settled_legs = 1
min_leg_ready_fraction = "{min_leg_ready_fraction}"
max_unresolved_gap_seconds = 60
min_trade_coverage = "0.90"
queue_model = "{queue_model}"
"#
    )
}

#[test]
fn profile_rejects_an_unknown_queue_model_instead_of_ignoring_it() {
    let error = ProfileSpec::from_toml_str(&minimal_profile_toml("some_other_queue_model", "0.99"))
        .expect_err("an unsupported queue model must not be silently accepted");
    assert!(error.to_string().contains("queue_model"));
}

#[test]
fn profile_rejects_out_of_range_readiness_fractions() {
    let error = ProfileSpec::from_toml_str(&minimal_profile_toml(
        "public_l2_touch_conservative_v1",
        "0",
    ))
    .expect_err("a zero ready-fraction gate would silently disable the gate");
    assert!(error.to_string().contains("min_leg_ready_fraction"));
}

#[test]
fn membership_is_append_only_and_point_in_time() {
    let mut journal = MembershipJournal::new("session-1", 100);
    let first = market("c1", "t1");
    let epoch = journal
        .append(
            110,
            Some(105),
            Some("hash-1".to_string()),
            MembershipReason::Startup,
            vec![first],
        )
        .expect("first epoch")
        .expect("new condition");
    assert_eq!(epoch.sequence, 1);
    assert_eq!(journal.conditions_at(109), Vec::<String>::new());
    assert_eq!(journal.conditions_at(110), vec!["c1".to_string()]);

    let second = market("c2", "t2");
    journal
        .append(
            120,
            Some(118),
            None,
            MembershipReason::CatalogNew,
            vec![second],
        )
        .expect("second epoch")
        .expect("new condition");
    assert_eq!(journal.conditions_at(119), vec!["c1".to_string()]);
    assert_eq!(
        journal.conditions_at(120),
        vec!["c1".to_string(), "c2".to_string()]
    );

    assert!(journal
        .append(
            119,
            None,
            None,
            MembershipReason::CatalogNew,
            vec![market("c3", "t3")]
        )
        .is_err());
    assert!(journal
        .append(
            130,
            None,
            None,
            MembershipReason::CatalogNew,
            vec![market("c1", "t1")]
        )
        .expect("duplicate is idempotent")
        .is_none());
}

#[test]
fn book_requires_a_snapshot_and_full_depth_is_retained() {
    let mut cache = BookCache::new(8);
    cache.register("yes-token", 0, 1, Some(d("0.01")), Some(d("5")), None);

    let gap = cache
        .apply_delta(&delta("yes-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("delta before snapshot is represented as a gap");
    assert!(gap.gap.is_some());
    assert!(!cache.snapshot("yes-token").expect("registered").ready);

    let applied = cache
        .apply_snapshot(&snapshot("yes-token", 1_010, Some(10)), 1_010, 0, 1)
        .expect("snapshot repairs the token");
    assert!(applied.applied);
    let view = cache.snapshot("yes-token").expect("snapshot");
    assert!(view.ready);
    assert_eq!(view.bids.len(), 2);
    assert_eq!(view.asks.len(), 2);
    assert_eq!(view.best_bid, Some(d("0.40")));
    assert_eq!(view.best_ask, Some(d("0.45")));
    assert_eq!(view.exchange_sequence, Some(10));

    let gap = cache
        .apply_delta(&delta("yes-token", 1_020, Some(12)), 1_020, 0, 1)
        .expect("sequence discontinuity is a gap");
    assert!(gap.gap.is_some());
    assert!(!cache.snapshot("yes-token").expect("snapshot").ready);
    assert_eq!(cache.stats().gaps, 2);
}

#[test]
fn cheap_book_health_views_match_the_full_snapshot_and_stats() {
    let mut cache = BookCache::new(8);
    cache.register("health-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("health-token", 1_000, Some(10)), 1_000, 0, 1)
        .expect("snapshot");

    let status = cache.book_status("health-token").expect("status");
    let view = cache.snapshot("health-token").expect("view");
    assert_eq!(status.ready, view.ready);
    assert_eq!(status.repair_required, view.repair_required);

    let counters = cache.counters();
    let stats = cache.stats();
    assert_eq!(counters.gaps, stats.gaps);
    assert_eq!(counters.touch_mismatches, stats.touch_mismatches);
    assert_eq!(
        counters.hash_verified_snapshots,
        stats.hash_verified_snapshots
    );
    assert_eq!(
        counters.hash_unverified_deltas,
        stats.hash_unverified_deltas
    );
}

#[test]
fn duplicate_feed_from_a_non_owning_shard_is_ignored_without_a_gap() {
    let mut cache = BookCache::new(8);
    cache.register("dup-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("dup-token", 1_000, Some(10)), 1_000, 44, 1)
        .expect("owner snapshot");
    assert_eq!(cache.snapshot("dup-token").expect("view").shard, 44);

    // The public market feed can deliver the same asset on more than one
    // connection. A delayed copy from a non-owning shard must not invalidate
    // the owning book or create a readiness gap.
    let stale_copy = delta("dup-token", 900, None);
    let result = cache
        .apply_delta(&stale_copy, 1_010, 8, 1)
        .expect("cross-shard delta");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("stale_delta"));
    assert!(cache.snapshot("dup-token").expect("view").ready);
    assert_eq!(cache.stats().cross_shard_deltas, 1);
    assert_eq!(cache.stats().cross_shard_deferred_deltas, 0);

    let duplicate_snapshot = snapshot("dup-token", 1_000, Some(10));
    let result = cache
        .apply_snapshot(&duplicate_snapshot, 1_100, 8, 1)
        .expect("cross-shard snapshot");
    assert!(!result.applied);
    assert_eq!(result.reason.as_deref(), Some("cross_shard_snapshot"));
    assert_eq!(cache.snapshot("dup-token").expect("view").shard, 44);
    assert_eq!(cache.stats().cross_shard_snapshots, 1);
}

// ---------------------------------------------------------------------------
// `generation` is a PER-SHARD websocket reconnect counter (`collector.rs`
// increments it inside each shard's own `while !stop` loop), so two shards'
// generation numbers are independent and not comparable. Comparing them
// across shards permanently wedges a book: once a book is invalidated, its
// stale owner is retained, and every repair snapshot from the real owner is
// rejected as `stale_generation_snapshot` forever.
//
// Measured on the 24h pilot journal (232,452,444 records): this rejected all
// 212 repair snapshots for one token whose real owner was shard 2 generation
// 2-3 while the stale owner was shard 40 generation 4, leaving it unready for
// 50,280 s while the journal carried continuous book data for it. Fixing it
// recovers 14 tokens and eliminates 533,614 s of final-unready time with zero
// regressions.
// ---------------------------------------------------------------------------

#[test]
fn a_lower_generation_snapshot_from_a_different_shard_repairs_an_invalidated_book() {
    let mut cache = BookCache::new(8);
    cache.register("wedge-token", 0, 1, Some(d("0.01")), Some(d("5")), None);

    // Shard 40 establishes the book at generation 4.
    cache
        .apply_snapshot(&snapshot("wedge-token", 1_000, Some(10)), 1_000, 40, 4)
        .expect("owner snapshot");
    assert!(cache.snapshot("wedge-token").expect("view").ready);

    // A generation bump on the owning shard invalidates it. Ownership is
    // retained at shard 40 / generation 4.
    let bumped = delta("wedge-token", 1_100, Some(11));
    let result = cache
        .apply_delta(&bumped, 1_100, 40, 5)
        .expect("generation change");
    assert!(
        result.gap.is_some(),
        "a generation change must invalidate the book and report a gap"
    );
    assert!(!cache.snapshot("wedge-token").expect("view").ready);

    // The real owner is shard 2, whose own reconnect counter is only at 2.
    // Its generation is numerically lower but NOT older: the two counters are
    // independent, so this snapshot is the legitimate repair and must apply.
    let repair = snapshot("wedge-token", 2_000, Some(20));
    let result = cache
        .apply_snapshot(&repair, 2_000, 2, 2)
        .expect("cross-shard repair");
    assert!(
        result.applied,
        "a lower-generation snapshot from a different shard must be able to \
         repair an invalidated book: generation counters are per-shard and \
         not comparable across shards (got reason {:?})",
        result.reason
    );
    assert!(result.gap.is_none());
    assert_eq!(result.reason, None);

    let view = cache.snapshot("wedge-token").expect("view");
    assert!(view.ready, "the book must be usable after the repair");
    assert_eq!(view.shard, 2, "ownership must move to the repairing shard");
    assert_eq!(view.generation, 2);
    assert_eq!(view.exchange_sequence, Some(20));
    assert_eq!(cache.stats().stale_updates, 0);
}

#[test]
fn a_lower_generation_snapshot_from_the_owning_shard_is_still_rejected() {
    let mut cache = BookCache::new(8);
    cache.register("own-token", 0, 1, Some(d("0.01")), Some(d("5")), None);

    cache
        .apply_snapshot(&snapshot("own-token", 1_000, Some(10)), 1_000, 40, 4)
        .expect("owner snapshot");
    let bumped = delta("own-token", 1_100, Some(11));
    cache
        .apply_delta(&bumped, 1_100, 40, 5)
        .expect("generation change");
    assert!(!cache.snapshot("own-token").expect("view").ready);

    // Same shard, lower generation: that IS a genuinely older reconnect of the
    // same connection, and it must still be refused. The cross-shard fix must
    // not weaken same-shard monotonicity.
    let older = snapshot("own-token", 2_000, Some(20));
    let result = cache
        .apply_snapshot(&older, 2_000, 40, 2)
        .expect("stale same-shard snapshot");
    assert!(!result.applied);
    assert_eq!(result.reason.as_deref(), Some("stale_generation_snapshot"));
    assert!(
        !cache.snapshot("own-token").expect("view").ready,
        "a stale same-shard snapshot must not restore readiness"
    );
    assert_eq!(cache.stats().stale_updates, 1);
}

#[test]
fn register_does_not_raise_a_ready_books_generation_from_a_different_shard() {
    let mut cache = BookCache::new(8);
    cache.register("reg-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("reg-token", 1_000, Some(10)), 1_000, 2, 2)
        .expect("owner snapshot");

    // A market-metadata record for the same token arrives, journaled with the
    // shard of a different connection whose counter is already at 9. It must
    // not raise this book's generation, or every later snapshot from its real
    // owner (shard 2, generation 2) would be rejected as stale.
    cache.register("reg-token", 40, 9, Some(d("0.01")), Some(d("5")), None);

    let view = cache.snapshot("reg-token").expect("view");
    assert_eq!(view.shard, 2, "a ready book must keep its owning shard");
    assert_eq!(
        view.generation, 2,
        "a ready book's generation must not be raised by a different shard"
    );
}

#[test]
fn a_cross_shard_delta_arriving_before_the_owner_copy_is_buffered_not_merged() {
    let mut cache = BookCache::new(8);
    cache.register("takeover-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("takeover-token", 1_000, Some(10)), 1_000, 44, 1)
        .expect("initial owner snapshot");

    let mut fresh = delta("takeover-token", 1_100, Some(11));
    fresh.changes[0].price = d("0.45");
    fresh.changes[0].size = d("3");
    let result = cache
        .apply_delta(&fresh, 1_101, 8, 2)
        .expect("cross-shard delta");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("cross_shard_deferred"));

    let view = cache.snapshot("takeover-token").expect("view");
    assert!(view.ready);
    assert_eq!(
        view.asks
            .iter()
            .find(|level| level.price == d("0.45"))
            .map(|level| level.size),
        Some(d("8")),
        "a cross-shard copy must not be applied before the owner copy"
    );
    assert_eq!(cache.stats().cross_shard_deltas, 1);
    assert_eq!(cache.stats().cross_shard_deferred_deltas, 1);

    // The owner copy arrives and is authoritative. The buffered cross-shard
    // copy is then removed as a duplicate, not applied a second time.
    let result = cache
        .apply_delta(&fresh, 1_102, 44, 1)
        .expect("owner delta");
    assert!(result.applied);
    let view = cache.snapshot("takeover-token").expect("view");
    assert_eq!(view.shard, 44);
    assert_eq!(view.generation, 1);
    assert_eq!(view.exchange_sequence, Some(11));
    assert_eq!(
        view.asks
            .iter()
            .find(|level| level.price == d("0.45"))
            .map(|level| level.size),
        Some(d("3"))
    );
    assert_eq!(cache.stats().cross_shard_duplicate_deltas, 1);
}

#[test]
fn a_cross_shard_delta_without_an_owner_copy_expires_to_repair_required() {
    let mut cache = BookCache::new(8);
    cache.register("orphan-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("orphan-token", 1_000, Some(10)), 1_000, 44, 1)
        .expect("owner snapshot");

    let mut orphan = delta("orphan-token", 1_100, Some(11));
    orphan.changes[0].size = d("3");
    let result = cache
        .apply_delta(&orphan, 1_100, 8, 2)
        .expect("cross-shard delta");
    assert_eq!(result.reason.as_deref(), Some("cross_shard_deferred"));

    // A later owner delta advances the reorder clock past the 60-second
    // window. The buffered copy never appeared on the owner stream and must
    // force a full-depth repair instead of being applied out of order.
    let result = cache
        .apply_delta(&delta("orphan-token", 70_000, Some(11)), 70_000, 44, 1)
        .expect("owner delta");
    assert!(result.applied);
    let view = cache.snapshot("orphan-token").expect("view");
    assert!(view.ready);
    assert!(view.repair_required);
    assert_eq!(cache.stats().cross_shard_unmatched_deltas, 1);
}

#[test]
fn an_identical_cross_shard_delta_is_dropped_by_content_key() {
    let mut cache = BookCache::new(8);
    cache.register("dup-key-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("dup-key-token", 1_000, Some(10)), 1_000, 44, 1)
        .expect("owner snapshot");

    let mut update = delta("dup-key-token", 1_010, Some(11));
    update.changes[0].price = d("0.45");
    update.changes[0].size = d("3");
    assert!(
        cache
            .apply_delta(&update, 1_010, 44, 1)
            .expect("owner applies")
            .applied
    );
    let duplicate = cache
        .apply_delta(&update, 1_011, 8, 2)
        .expect("cross-shard duplicate");
    assert!(!duplicate.applied);
    assert!(duplicate.gap.is_none());
    assert_eq!(duplicate.reason.as_deref(), Some("cross_shard_duplicate"));
    assert_eq!(cache.stats().cross_shard_duplicate_deltas, 1);
    assert_eq!(cache.stats().cross_shard_deferred_deltas, 0);
}

#[test]
fn a_newer_cross_shard_snapshot_can_take_ownership_after_reassignment() {
    let mut cache = BookCache::new(8);
    cache.register("reassign-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("reassign-token", 1_000, Some(10)), 1_000, 44, 1)
        .expect("old owner");

    // A new shard delivers a provably newer full-depth book. A snapshot is a
    // complete state, so accepting it cannot double-count like a duplicate
    // delta can; this is the legitimate reassignment path.
    let result = cache
        .apply_snapshot(&snapshot("reassign-token", 1_100, Some(11)), 1_100, 8, 2)
        .expect("new owner snapshot");
    assert!(result.applied);
    assert!(result.gap.is_none());
    let view = cache.snapshot("reassign-token").expect("view");
    assert!(view.ready);
    assert_eq!(view.shard, 8);
    assert_eq!(view.generation, 2);
    assert_eq!(view.exchange_sequence, Some(11));
}

#[test]
fn a_cross_shard_snapshot_with_only_a_higher_sequence_cannot_overwrite_newer_state() {
    let mut cache = BookCache::new(8);
    cache.register(
        "sequence-authority-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("sequence-authority-token", 1_000, Some(10)),
            1_000,
            44,
            1,
        )
        .expect("owner snapshot");

    // Sequence numbers are connection/owner evidence. A different shard's
    // higher number is not proof that an older exchange timestamp is newer
    // state; accepting it would let stale depth overwrite the owning book.
    let result = cache
        .apply_snapshot(
            &snapshot("sequence-authority-token", 900, Some(11)),
            1_100,
            8,
            2,
        )
        .expect("cross-shard candidate");
    assert!(!result.applied);
    assert_eq!(result.reason.as_deref(), Some("cross_shard_snapshot"));
    let view = cache.snapshot("sequence-authority-token").expect("view");
    assert_eq!(view.shard, 44);
    assert_eq!(view.exchange_ts_ms, Some(1_000));
    assert_eq!(view.exchange_sequence, Some(10));
}

#[test]
fn a_lower_generation_delta_from_the_owner_is_stale_not_a_gap() {
    let mut cache = BookCache::new(8);
    cache.register("old-gen-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("old-gen-token", 1_000, Some(10)), 1_000, 40, 4)
        .expect("owner snapshot");

    let result = cache
        .apply_delta(&delta("old-gen-token", 1_010, Some(11)), 1_010, 40, 3)
        .expect("old generation delta");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("stale_generation_delta"));
    assert!(cache.snapshot("old-gen-token").expect("view").ready);
    assert_eq!(cache.stats().stale_updates, 1);
}

#[test]
fn a_stale_delta_from_a_different_shard_does_not_steal_book_ownership() {
    let mut cache = BookCache::new(8);
    cache.register(
        "stale-cross-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("stale-cross-token", 1_000, Some(10)),
            1_000,
            40,
            4,
        )
        .expect("owner snapshot");

    let stale_copy = delta("stale-cross-token", 900, None);
    let result = cache
        .apply_delta(&stale_copy, 1_000, 8, 5)
        .expect("stale cross-shard delta");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("stale_delta"));
    let view = cache.snapshot("stale-cross-token").expect("view");
    assert!(view.ready);
    assert_eq!(view.shard, 40);
    assert_eq!(view.generation, 4);
    assert_eq!(cache.stats().cross_shard_deltas, 1);

    let legitimate = snapshot("stale-cross-token", 2_000, Some(11));
    let result = cache
        .apply_snapshot(&legitimate, 2_000, 40, 4)
        .expect("legitimate owner snapshot");
    assert!(
        result.applied,
        "ownership must remain with the original shard, got {:?}",
        result.reason
    );
    assert!(result.gap.is_none());
    let view = cache.snapshot("stale-cross-token").expect("view");
    assert!(view.ready);
    assert_eq!(view.shard, 40);
    assert_eq!(view.exchange_sequence, Some(11));
}

#[test]
fn a_queued_delta_from_another_shard_is_not_blended_into_a_fresh_snapshot() {
    let mut cache = BookCache::new(8);
    cache.register("blend-token", 8, 5, Some(d("0.01")), Some(d("5")), None);
    let queued = delta("blend-token", 1_100, Some(11));
    let result = cache
        .apply_delta(&queued, 1_100, 8, 5)
        .expect("queued delta");
    assert_eq!(result.reason.as_deref(), Some("delta_before_snapshot"));
    assert_eq!(cache.stats().gaps, 1);

    let result = cache
        .apply_snapshot(&snapshot("blend-token", 1_000, Some(10)), 1_000, 40, 4)
        .expect("fresh snapshot");
    assert!(result.applied);
    assert!(result.gap.is_none());

    let view = cache.snapshot("blend-token").expect("view");
    assert!(view.ready);
    assert_eq!(view.shard, 40);
    assert_eq!(view.generation, 4);
    assert_eq!(view.exchange_sequence, Some(10));
    assert_eq!(
        view.bids,
        vec![
            Level {
                price: d("0.40"),
                size: d("5"),
            },
            Level {
                price: d("0.39"),
                size: d("7"),
            },
        ]
    );
    assert_eq!(
        view.asks,
        vec![
            Level {
                price: d("0.45"),
                size: d("8"),
            },
            Level {
                price: d("0.46"),
                size: d("9"),
            },
        ],
        "a queued cross-shard delta must not be blended into the snapshot"
    );
    assert_eq!(
        cache.stats().gaps,
        1,
        "the pre-snapshot delta gap remains the only gap"
    );
    assert_eq!(cache.stats().cross_shard_deltas, 1);
    assert_eq!(cache.stats().cross_shard_deferred_deltas, 1);
}

#[test]
fn a_queued_delta_from_a_superseded_generation_cannot_invalidate_a_fresh_snapshot() {
    let mut cache = BookCache::new(8);
    cache.register(
        "superseded-token",
        8,
        5,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    let queued = delta("superseded-token", 1_100, Some(11));
    let result = cache
        .apply_delta(&queued, 1_100, 8, 5)
        .expect("queued delta");
    assert_eq!(result.reason.as_deref(), Some("delta_before_snapshot"));
    assert_eq!(cache.stats().gaps, 1);

    let result = cache
        .apply_snapshot(&snapshot("superseded-token", 1_000, Some(10)), 1_000, 8, 6)
        .expect("fresh snapshot");
    assert!(
        result.applied,
        "a pending delta from a superseded generation must be discarded, got {:?}",
        result.reason
    );
    assert!(result.gap.is_none());
    let view = cache.snapshot("superseded-token").expect("view");
    assert!(view.ready);
    assert_eq!(view.generation, 6);
    assert_eq!(cache.stats().gaps, 1);
    assert_eq!(
        cache.stats().cross_shard_deltas,
        0,
        "a same-shard superseded generation is stale, not cross-shard"
    );
    assert_eq!(cache.stats().stale_updates, 1);
}

#[test]
fn a_stale_snapshot_from_a_different_shard_cannot_re_ready_an_invalidated_book() {
    let mut cache = BookCache::new(8);
    cache.register(
        "cross-stale-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("cross-stale-token", 1_000, Some(30)),
            1_000,
            40,
            4,
        )
        .expect("owner snapshot");

    let bumped = delta("cross-stale-token", 1_100, Some(31));
    let result = cache
        .apply_delta(&bumped, 1_100, 40, 5)
        .expect("generation change");
    assert_eq!(result.reason.as_deref(), Some("generation_change"));
    assert!(result.gap.is_some());
    assert!(!cache.snapshot("cross-stale-token").expect("view").ready);

    let stale = snapshot("cross-stale-token", 900, Some(20));
    let result = cache
        .apply_snapshot(&stale, 900, 2, 2)
        .expect("stale cross-shard snapshot");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(
        result.reason.as_deref(),
        Some("repair_sequence_floor_unmet"),
        "the stale cross-shard snapshot is rejected by the generation repair floor"
    );
    let view = cache.snapshot("cross-stale-token").expect("view");
    assert!(!view.ready, "a stale snapshot must not restore readiness");
    assert_eq!(view.shard, 40);
    assert_eq!(view.generation, 5);
}

#[test]
fn register_does_not_lower_an_unready_books_generation_high_water_mark() {
    let mut cache = BookCache::new(8);
    cache.register(
        "register-hwm-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("register-hwm-token", 1_000, Some(30)),
            1_000,
            0,
            5,
        )
        .expect("owner snapshot");

    let bumped = delta("register-hwm-token", 1_100, Some(31));
    let result = cache
        .apply_delta(&bumped, 1_100, 0, 6)
        .expect("generation change");
    assert_eq!(result.reason.as_deref(), Some("generation_change"));
    assert!(!cache.snapshot("register-hwm-token").expect("view").ready);

    cache.register(
        "register-hwm-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    let view = cache.snapshot("register-hwm-token").expect("view");
    assert_eq!(
        view.generation, 6,
        "an unready book must retain the newest generation high-water mark"
    );

    let old = snapshot("register-hwm-token", 900, Some(40));
    let result = cache.apply_snapshot(&old, 900, 0, 2).expect("old snapshot");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("stale_generation_snapshot"));
    assert!(!cache.snapshot("register-hwm-token").expect("view").ready);
}

#[test]
fn delta_bbo_must_match_the_reconstructed_touch() {
    let mut cache = BookCache::new(8);
    cache.register("bbo-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("bbo-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("snapshot");

    let mut matching = delta("bbo-token", 1_010, None);
    matching.changes[0].price = d("0.45");
    matching.changes[0].size = d("10");
    matching.best_bid = Some(d("0.40"));
    matching.best_ask = Some(d("0.45"));
    let result = cache
        .apply_delta(&matching, 1_010, 0, 1)
        .expect("matching touch applies");
    assert!(result.applied);
    assert!(result.gap.is_none());

    let mut mismatched = delta("bbo-token", 1_020, None);
    mismatched.changes[0].price = d("0.45");
    mismatched.changes[0].size = d("11");
    mismatched.best_bid = Some(d("0.40"));
    mismatched.best_ask = Some(d("0.44"));
    let result = cache
        .apply_delta(&mismatched, 1_020, 0, 1)
        .expect("mismatched touch is retained as repair evidence");
    assert!(result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("touch_mismatch"));
    // A single frame only opens the debounce window; a mismatch that persists
    // for 250 ms is promoted to repair_required.
    assert!(
        !cache.snapshot("bbo-token").expect("view").repair_required,
        "one frame is not proof of a persistent divergence"
    );
    let mut persistent = delta("bbo-token", 1_300, None);
    persistent.changes[0].price = d("0.45");
    persistent.changes[0].size = d("12");
    persistent.best_bid = Some(d("0.40"));
    persistent.best_ask = Some(d("0.44"));
    let result = cache
        .apply_delta(&persistent, 1_300, 0, 1)
        .expect("persistent mismatch");
    assert!(result.applied);
    assert_eq!(result.reason.as_deref(), Some("touch_mismatch"));
    let view = cache.snapshot("bbo-token").expect("view");
    assert!(view.ready);
    assert!(view.repair_required);
    assert_eq!(cache.stats().touch_mismatches, 2);
}

#[test]
fn a_transient_touch_mismatch_is_debounced() {
    let mut cache = BookCache::new(8);
    cache.register("debounce-token", 0, 1, Some(d("0.001")), Some(d("5")), None);
    let mut initial = snapshot("debounce-token", 1_000, Some(1));
    initial.bids = vec![
        Level {
            price: d("0.187"),
            size: d("40"),
        },
        Level {
            price: d("0.186"),
            size: d("40"),
        },
        Level {
            price: d("0.183"),
            size: d("8"),
        },
    ];
    initial.asks = vec![Level {
        price: d("0.908"),
        size: d("40"),
    }];
    cache
        .apply_snapshot(&initial, 1_000, 0, 1)
        .expect("snapshot");

    // Frame 1 removes 0.186 but already declares the final best bid 0.183.
    let mut first = delta("debounce-token", 1_010, None);
    first.changes = vec![polyweather_collector::model::LevelChange {
        price: d("0.186"),
        size: Decimal::ZERO,
        side: Side::Buy,
    }];
    first.best_bid = Some(d("0.183"));
    first.best_ask = Some(d("0.908"));
    cache.apply_delta(&first, 1_010, 0, 1).expect("first frame");
    assert!(
        !cache
            .snapshot("debounce-token")
            .expect("view")
            .repair_required
    );

    // Frame 2 removes 0.187 and the reconstructed touch now matches the
    // declared final BBO, so the pending mismatch is cancelled.
    let mut second = delta("debounce-token", 1_020, None);
    second.changes = vec![polyweather_collector::model::LevelChange {
        price: d("0.187"),
        size: Decimal::ZERO,
        side: Side::Buy,
    }];
    second.best_bid = Some(d("0.183"));
    second.best_ask = Some(d("0.908"));
    cache
        .apply_delta(&second, 1_020, 0, 1)
        .expect("second frame");
    let view = cache.snapshot("debounce-token").expect("view");
    assert!(view.ready);
    assert!(
        !view.repair_required,
        "a mismatch resolved within the debounce window must not require a repair"
    );
    assert_eq!(cache.stats().touch_mismatches, 1);
}

#[test]
fn end_of_stream_promotes_an_unexpired_touch_mismatch() {
    let mut cache = BookCache::new(8);
    cache.register("eof-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("eof-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("snapshot");
    let mut mismatched = delta("eof-token", 1_010, None);
    mismatched.changes[0].price = d("0.45");
    mismatched.changes[0].size = d("11");
    mismatched.best_bid = Some(d("0.40"));
    mismatched.best_ask = Some(d("0.44"));
    cache
        .apply_delta(&mismatched, 1_010, 0, 1)
        .expect("mismatch");
    let view = cache.snapshot("eof-token").expect("view");
    assert!(view.pending_mismatch);
    assert!(!view.execution_ready);

    // The journal ends before the 250 ms debounce expires. There is no later
    // event that could confirm the touch, so the final scan must fail closed.
    cache.flush_pending_mismatches(1_050);
    let view = cache.snapshot("eof-token").expect("view");
    assert!(
        view.repair_required,
        "an unexpired mismatch at end of stream must become repair-required"
    );
    assert!(!view.execution_ready);
}

#[test]
fn a_fresh_snapshot_clears_a_pending_touch_mismatch() {
    let mut cache = BookCache::new(8);
    cache.register("pending-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("pending-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("snapshot");
    let mut mismatched = delta("pending-token", 1_010, None);
    mismatched.changes[0].price = d("0.45");
    mismatched.changes[0].size = d("11");
    mismatched.best_bid = Some(d("0.40"));
    mismatched.best_ask = Some(d("0.44"));
    cache
        .apply_delta(&mismatched, 1_010, 0, 1)
        .expect("mismatch");
    // A fresh snapshot arrives before the debounce expires and proves the
    // current full-depth book; the pending mismatch must not survive it.
    cache
        .apply_snapshot(&snapshot("pending-token", 1_050, Some(2)), 1_050, 0, 1)
        .expect("fresh snapshot");
    cache.flush_pending_mismatches(2_000);
    let view = cache.snapshot("pending-token").expect("view");
    assert!(!view.repair_required);
}

#[test]
fn a_delta_older_than_a_full_snapshot_is_stale_not_a_server_time_regression() {
    let mut cache = BookCache::new(8);
    cache.register("regress-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("regress-token", 10_000, Some(10)), 10_000, 44, 1)
        .expect("snapshot");

    // The public feed can deliver a late delta after the REST snapshot that
    // already contains a newer full-depth state. The older delta is stale
    // duplicate data; it cannot invalidate the authoritative snapshot.
    let late_copy = delta("regress-token", 5_000, None);
    let result = cache
        .apply_delta(&late_copy, 10_100, 44, 1)
        .expect("regressed delta");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("stale_delta"));
    let view = cache.snapshot("regress-token").expect("view");
    assert!(view.ready);
    assert!(!view.repair_required);
    assert_eq!(cache.stats().server_time_regressions, 0);
    assert_eq!(cache.stats().gaps, 0);
}

#[test]
fn a_delta_older_than_a_live_delta_remains_a_server_time_regression() {
    let mut cache = BookCache::new(8);
    cache.register("regress-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("regress-token", 10_000, Some(10)), 10_000, 44, 1)
        .expect("snapshot");
    let newer = delta("regress-token", 12_000, None);
    cache
        .apply_delta(&newer, 12_000, 44, 1)
        .expect("newer delta");

    let mut late_copy = delta("regress-token", 5_000, None);
    late_copy.changes[0].size = d("4");
    let result = cache
        .apply_delta(&late_copy, 12_100, 44, 1)
        .expect("regressed delta");
    assert!(!result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("server_time_regression"));
    assert!(
        cache
            .snapshot("regress-token")
            .expect("view")
            .repair_required
    );
    assert_eq!(cache.stats().server_time_regressions, 1);
}

#[test]
fn empty_side_bbo_sentinels_do_not_create_false_gaps() {
    let mut cache = BookCache::new(8);
    cache.register("sentinel-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    let mut initial = snapshot("sentinel-token", 1_000, Some(1));
    initial.bids = vec![Level {
        price: d("0.40"),
        size: d("5"),
    }];
    initial.asks = vec![Level {
        price: d("0.45"),
        size: d("5"),
    }];
    cache
        .apply_snapshot(&initial, 1_000, 0, 1)
        .expect("snapshot");

    let mut clear_bid = delta("sentinel-token", 1_010, None);
    clear_bid.changes[0].side = Side::Buy;
    clear_bid.changes[0].price = d("0.40");
    clear_bid.changes[0].size = Decimal::ZERO;
    clear_bid.best_bid = Some(Decimal::ZERO);
    clear_bid.best_ask = Some(d("0.45"));
    let result = cache
        .apply_delta(&clear_bid, 1_010, 0, 1)
        .expect("empty bid sentinel");
    assert!(result.applied);
    assert!(result.gap.is_none());
}

#[test]
fn zero_one_bbo_sentinels_clear_both_empty_sides() {
    let mut cache = BookCache::new(8);
    cache.register("empty-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("empty-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("snapshot");

    let mut empty = delta("empty-token", 1_010, None);
    empty.changes[0].side = Side::Buy;
    empty.changes[0].price = d("0.40");
    empty.changes[0].size = Decimal::ZERO;
    empty.best_bid = Some(Decimal::ZERO);
    empty.best_ask = Some(Decimal::ONE);
    let result = cache
        .apply_delta(&empty, 1_010, 0, 1)
        .expect("empty book sentinel");
    assert!(result.applied);
    assert!(result.gap.is_none());
    let view = cache.snapshot("empty-token").expect("view");
    assert!(!view.repair_required);
    assert!(view.bids.is_empty());
    assert!(view.asks.is_empty());
}

#[test]
fn repair_snapshot_can_replace_a_diverged_book_even_with_an_older_exchange_timestamp() {
    let mut cache = BookCache::new(8);
    cache.register("repair-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("repair-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("initial snapshot");

    let mut divergent = delta("repair-token", 2_000, None);
    divergent.changes[0].price = d("0.45");
    divergent.changes[0].size = d("8");
    divergent.best_bid = Some(d("0.40"));
    divergent.best_ask = Some(d("0.46"));
    let result = cache
        .apply_delta(&divergent, 2_000, 0, 1)
        .expect("divergent delta");
    assert!(result.gap.is_none());
    assert!(
        !cache
            .snapshot("repair-token")
            .expect("view")
            .repair_required,
        "one divergent frame only opens the debounce window"
    );
    let mut persistent = delta("repair-token", 2_100, None);
    persistent.changes[0].price = d("0.44");
    persistent.changes[0].size = d("1");
    persistent.best_bid = Some(d("0.40"));
    persistent.best_ask = Some(d("0.46"));
    cache
        .apply_delta(&persistent, 2_300, 0, 1)
        .expect("persistent divergence");
    assert!(
        cache
            .snapshot("repair-token")
            .expect("view")
            .repair_required
    );

    let mut repaired = snapshot("repair-token", 1_500, Some(2));
    repaired.bids = vec![Level {
        price: d("0.41"),
        size: d("4"),
    }];
    repaired.asks = vec![Level {
        price: d("0.46"),
        size: d("6"),
    }];
    let result = cache
        .apply_snapshot(&repaired, 3_000, 0, 1)
        .expect("repair snapshot");
    assert!(result.applied);
    let view = cache.snapshot("repair-token").expect("view");
    assert!(view.ready);
    assert!(!view.repair_required);
    assert_eq!(view.best_bid, Some(d("0.41")));
    assert_eq!(view.best_ask, Some(d("0.46")));
}

#[test]
fn tick_size_changes_update_tick_metadata_and_are_replayable() {
    let mut cache = BookCache::new(8);
    cache.register("tick-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("tick-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("snapshot");
    let result = cache
        .apply_tick_size_change(
            &TickSizeChange {
                token_id: "tick-token".to_string(),
                exchange_ts_ms: 1_010,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.001"),
            },
            1_011,
            0,
            1,
        )
        .expect("tick change");
    assert!(result.applied);
    let view = cache.snapshot("tick-token").expect("view");
    assert_eq!(view.tick_size, Some(d("0.001")));
    assert_eq!(view.exchange_ts_ms, Some(1_010));
    assert_eq!(view.received_ts_ms, Some(1_011));

    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("tick-replay.jsonl");
    let mut writer = JournalWriter::create(&path, "tick-replay-session").expect("writer");
    let epoch = MembershipJournal::new("tick-replay-session", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-tick", "tick-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("tick-token", 1_000, Some(1))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::TickSizeChange(TickSizeChange {
                token_id: "tick-token".to_string(),
                exchange_ts_ms: 1_010,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.001"),
            }),
            1_011,
            1_010,
            Some(0),
            1,
        )
        .expect("tick change");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");
    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay");
    }
    let view = replay.snapshot("tick-token").expect("replayed view");
    assert_eq!(view.tick_size, Some(d("0.001")));
}

#[test]
fn tick_size_change_flags_unaligned_levels_without_dropping_them() {
    let mut cache = BookCache::new(8);
    cache.register(
        "unaligned-tick-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    let mut initial = snapshot("unaligned-tick-token", 1_000, Some(1));
    initial.bids = vec![
        Level {
            price: d("0.40"),
            size: d("5"),
        },
        Level {
            price: d("0.39"),
            size: d("7"),
        },
    ];
    initial.asks = vec![
        Level {
            price: d("0.45"),
            size: d("8"),
        },
        Level {
            price: d("0.46"),
            size: d("9"),
        },
    ];
    cache
        .apply_snapshot(&initial, 1_000, 0, 1)
        .expect("initial snapshot");

    let result = cache
        .apply_tick_size_change(
            &TickSizeChange {
                token_id: "unaligned-tick-token".to_string(),
                exchange_ts_ms: 1_010,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.05"),
            },
            1_011,
            0,
            1,
        )
        .expect("tick change");

    assert!(result.applied);
    assert!(result.gap.is_none());
    assert_eq!(result.reason.as_deref(), Some("tick_size_unaligned_levels"));
    let view = cache.snapshot("unaligned-tick-token").expect("view");
    assert!(view.ready);
    assert!(view.repair_required);
    assert_eq!(view.tick_size, Some(d("0.05")));
    assert_eq!(
        view.bids
            .iter()
            .map(|level| (level.price, level.size))
            .collect::<Vec<_>>(),
        vec![(d("0.40"), d("5")), (d("0.39"), d("7"))]
    );
    assert_eq!(
        view.asks
            .iter()
            .map(|level| (level.price, level.size))
            .collect::<Vec<_>>(),
        vec![(d("0.45"), d("8")), (d("0.46"), d("9"))]
    );
}

#[test]
fn a_tick_size_change_from_a_non_owning_shard_cannot_advance_the_book_clock() {
    let mut cache = BookCache::new(8);
    cache.register(
        "tick-owner-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(&snapshot("tick-owner-token", 1_000, Some(1)), 1_000, 40, 4)
        .expect("owner snapshot");
    // Shard 2 also sees the global tick change and carries a numerically
    // higher generation. It must not advance the owner's book clock: the
    // owner's next delta at 1_005 would otherwise look stale.
    let result = cache
        .apply_tick_size_change(
            &TickSizeChange {
                token_id: "tick-owner-token".to_string(),
                exchange_ts_ms: 1_010,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.001"),
            },
            1_011,
            2,
            9,
        )
        .expect("cross-shard tick change");
    assert!(!result.applied);
    assert_eq!(result.reason.as_deref(), Some("cross_shard_tick_change"));
    let view = cache.snapshot("tick-owner-token").expect("view");
    assert_eq!(view.shard, 40);
    assert_eq!(view.generation, 4);
    assert_eq!(view.tick_size, Some(d("0.01")));
    assert_eq!(view.exchange_ts_ms, Some(1_000));
    assert_eq!(view.received_ts_ms, Some(1_000));
}

#[test]
fn wal_is_sequence_checked_and_tamper_evident() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("events.jsonl");
    let mut writer = JournalWriter::create(&path, "session-wal").expect("create wal");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c1".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 100,
                source: "test".to_string(),
            }),
            101,
            100,
            Some(0),
            1,
        )
        .expect("append lifecycle");
    writer
        .append(
            EventPayload::Gap(polyweather_collector::model::Gap {
                token_id: "t1".to_string(),
                shard: 0,
                generation: 1,
                reason: "test gap".to_string(),
                exchange_ts_ms: 110,
                expected_sequence: None,
                observed_sequence: None,
            }),
            111,
            110,
            Some(0),
            1,
        )
        .expect("append gap");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read valid wal");
    // Two appended records plus the terminal SessionEnd marker.
    assert_eq!(records.len(), 3);
    assert_eq!(records[0].sequence, 1);
    assert_eq!(records[1].sequence, 2);
    assert!(records[1].prev_hash.is_some());

    let original = std::fs::read_to_string(&path).expect("read text");
    let tampered = original.replacen("\"reason\":\"test gap\"", "\"reason\":\"tampered\"", 1);
    assert_ne!(original, tampered);
    std::fs::write(&path, tampered).expect("tamper file");
    assert!(read_journal(&path).is_err());
}

#[test]
fn compressed_journal_round_trips_hash_chain() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("events.jsonl.gz");
    let mut writer = JournalWriter::create_compressed(&path, "session-gzip").expect("writer");
    for ts in [100, 101] {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("c{ts}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: ts,
                    source: "test".to_string(),
                }),
                ts + 1,
                ts,
                Some(0),
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    let bytes = std::fs::read(&path).expect("read bytes");
    assert_eq!(&bytes[..2], &[0x1f, 0x8b]);
    let records = read_journal(&path).expect("read gzip journal");
    assert_eq!(records.len(), 3, "two records plus the SessionEnd marker");
    assert_eq!(records[1].prev_hash, Some(records[0].record_hash.clone()));
}

#[test]
fn compressed_writer_sequence_is_the_streamed_record_count_for_large_finalization() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("finalization-count.jsonl.gz");
    let mut writer =
        JournalWriter::create_compressed(&path, "finalization-session").expect("writer");
    let total = 4_000u64;
    for sequence in 1..=total {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("condition-{sequence}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: sequence as i64,
                    source: "finalization-test".to_string(),
                }),
                sequence as i64,
                sequence as i64,
                Some(0),
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    // The finalizer reports `writer.sequence()` instead of materializing the
    // journal. That is only sound if it matches the streamed record count
    // across every flushed gzip member.
    // finish() appends the terminal marker, so the final sequence is total+1.
    assert_eq!(writer.sequence(), total + 1);
    let streamed = read_journal(&path).expect("stream journal").len() as u64;
    assert_eq!(
        streamed,
        total + 1,
        "streamed records plus the SessionEnd marker"
    );
}

#[test]
fn compressed_writer_tracks_logical_bytes_across_flushed_members() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("logical-bytes.jsonl.gz");
    let mut writer =
        JournalWriter::create_compressed(&path, "logical-bytes-session").expect("writer");
    for sequence in 1..=4_000u64 {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("condition-{sequence}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: sequence as i64,
                    source: "logical-bytes-test".to_string(),
                }),
                sequence as i64,
                sequence as i64,
                None,
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    let measured = polyweather_collector::coverage::measure_storage(
        std::slice::from_ref(&path),
        writer.sequence(),
        1_000,
    )
    .expect("measure");
    assert_eq!(writer.logical_bytes(), measured.logical_bytes);
    assert!(writer.logical_bytes() > 256 * 1024);
}

#[test]
fn ordered_reader_sorts_a_bounded_receive_time_window() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("ordered.jsonl");
    let mut writer = JournalWriter::create(&path, "ordered-session").expect("writer");
    for received in [200, 100, 150] {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("c{received}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: received,
                    source: "test".to_string(),
                }),
                received,
                received,
                None,
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");
    let ordered = OrderedJournalReader::open(&path, JournalOrder::Receive, 10)
        .expect("reader")
        .collect::<Result<Vec<_>, _>>()
        .expect("ordered records");
    let times = ordered
        .iter()
        .map(|record| record.received_at_ms)
        .collect::<Vec<_>>();
    // The terminal marker is placed at the latest observed receive time so it
    // never sorts ahead of a real record.
    assert_eq!(times, vec![100, 150, 200, 200]);
}

#[test]
fn replay_never_uses_future_membership() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("replay.jsonl");
    let mut writer = JournalWriter::create(&path, "session-replay").expect("create wal");
    let first = market("c1", "t1");
    let mut membership = MembershipJournal::new("session-replay", 100);
    let epoch = membership
        .append(110, None, None, MembershipReason::Startup, vec![first])
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 110, 110, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("t1", 1_000, Some(1))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("book before future membership");
    let future = market("c2", "t2");
    let future_epoch = membership
        .append(
            2_000,
            None,
            None,
            MembershipReason::CatalogNew,
            vec![future],
        )
        .expect("future epoch")
        .expect("new");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("t2", 1_500, Some(1))),
            1_500,
            1_500,
            Some(0),
            1,
        )
        .expect("book for future membership");
    writer
        .append(
            EventPayload::Membership(future_epoch),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("future membership");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay record");
    }
    assert!(replay.snapshot("t1").is_some());
    assert!(replay.snapshot("t2").is_none());
    assert_eq!(replay.summary().out_of_scope_events, 1);
}

#[test]
fn a_duplicate_public_trade_is_counted_once() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("duplicate-public-trade.jsonl");
    let mut writer = JournalWriter::create(&path, "duplicate-public-trade").expect("writer");
    let epoch = MembershipJournal::new("duplicate-public-trade", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-duplicate", "duplicate-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    let trade = PublicTrade {
        token_id: "duplicate-token".to_string(),
        exchange_ts_ms: 1_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Sell,
        trade_id: Some("duplicate-trade-1".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    writer
        .append(
            EventPayload::PublicTrade(trade.clone()),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("first trade");
    writer
        .append(EventPayload::PublicTrade(trade), 1_000, 1_000, Some(0), 1)
        .expect("duplicate trade");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay record");
    }
    assert_eq!(replay.trades().len(), 1);
    assert_eq!(replay.summary().duplicate_public_trades, 1);
}

#[test]
fn a_duplicate_public_trade_with_different_sequence_still_dedups() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("duplicate-public-trade-sequence.jsonl");
    let mut writer =
        JournalWriter::create(&path, "duplicate-public-trade-sequence").expect("writer");
    let epoch = MembershipJournal::new("duplicate-public-trade-sequence", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-sequence", "sequence-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    let trade = PublicTrade {
        token_id: "sequence-token".to_string(),
        exchange_ts_ms: 2_000,
        price: d("0.42"),
        size: d("7"),
        side: Side::Buy,
        trade_id: Some("sequence-trade-1".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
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
        .append(
            EventPayload::PublicTrade(trade.clone()),
            2_001,
            2_000,
            Some(0),
            1,
        )
        .expect("duplicate trade");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let trades = records
        .iter()
        .filter_map(|record| match &record.payload {
            EventPayload::PublicTrade(trade) => Some((record.sequence, trade)),
            _ => None,
        })
        .collect::<Vec<_>>();
    assert_eq!(trades.len(), 2);
    assert_ne!(trades[0].0, trades[1].0);
    assert_eq!(trades[0].1, trades[1].1);

    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay record");
    }
    assert_eq!(replay.trades().len(), 1);
    assert_eq!(replay.summary().duplicate_public_trades, 1);
}

#[test]
fn a_public_trade_with_different_price_is_not_a_duplicate() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("different-price-public-trade.jsonl");
    let mut writer = JournalWriter::create(&path, "different-price-public-trade").expect("writer");
    let epoch = MembershipJournal::new("different-price-public-trade", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-price", "price-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    let first = PublicTrade {
        token_id: "price-token".to_string(),
        exchange_ts_ms: 3_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Sell,
        trade_id: Some("price-trade-1".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    let second = PublicTrade {
        price: d("0.41"),
        ..first.clone()
    };
    writer
        .append(EventPayload::PublicTrade(first), 3_000, 3_000, Some(0), 1)
        .expect("first trade");
    writer
        .append(EventPayload::PublicTrade(second), 3_000, 3_000, Some(0), 1)
        .expect("different price trade");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay record");
    }
    assert_eq!(replay.trades().len(), 2);
    assert_eq!(replay.summary().duplicate_public_trades, 0);
}

#[test]
fn indistinguishable_public_trades_without_ids_are_both_replayed() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("ambiguous-public-trades.jsonl");
    let mut writer = JournalWriter::create(&path, "ambiguous-public-trades").expect("writer");
    let epoch = MembershipJournal::new("ambiguous-public-trades", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-ambiguous", "ambiguous-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    let trade = PublicTrade {
        token_id: "ambiguous-token".to_string(),
        exchange_ts_ms: 1_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Buy,
        trade_id: None,
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    for received_at in [1_000, 1_001] {
        writer
            .append(
                EventPayload::PublicTrade(trade.clone()),
                received_at,
                1_000,
                Some(0),
                1,
            )
            .expect("trade");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 900,
                ended_at_ms: 1_100,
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
            1_100,
            1_100,
            None,
            1,
        )
        .expect("sweep");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay record");
    }
    assert_eq!(
        replay.trades().len(),
        2,
        "two identical rows without a trade id are two fills, not one"
    );
    assert_eq!(replay.summary().duplicate_public_trades, 0);
}

#[test]
fn an_overlapping_sweep_does_not_replay_ambiguous_trades_twice() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("overlapping-ambiguous-trades.jsonl");
    let mut writer = JournalWriter::create(&path, "overlapping-ambiguous-trades").expect("writer");
    let epoch = MembershipJournal::new("overlapping-ambiguous-trades", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-overlap", "overlap-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    let trade = PublicTrade {
        token_id: "overlap-token".to_string(),
        exchange_ts_ms: 1_000,
        price: d("0.40"),
        size: d("10"),
        side: Side::Buy,
        trade_id: None,
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    for received_at in [1_000, 1_001] {
        writer
            .append(
                EventPayload::PublicTrade(trade.clone()),
                received_at,
                1_000,
                Some(0),
                1,
            )
            .expect("first sweep trade");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 900,
                ended_at_ms: 1_100,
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
            1_100,
            1_100,
            None,
            1,
        )
        .expect("first sweep");
    for received_at in [1_200, 1_201] {
        writer
            .append(
                EventPayload::PublicTrade(trade.clone()),
                received_at,
                1_000,
                Some(0),
                1,
            )
            .expect("overlap trade");
    }
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 1_150,
                ended_at_ms: 1_300,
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
            1_300,
            1_300,
            None,
            1,
        )
        .expect("second sweep");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut replay = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        replay.process(record).expect("replay record");
    }
    assert_eq!(replay.trades().len(), 2);
    assert_eq!(replay.summary().duplicate_public_trades, 2);
}

#[test]
fn disk_reserve_gate_stops_before_exhausting_the_filesystem() {
    assert!(polyweather_collector::collector::disk_reserve_breached(
        10_000, 20_000
    ));
    assert!(!polyweather_collector::collector::disk_reserve_breached(
        20_000, 20_000
    ));
    assert!(!polyweather_collector::collector::disk_reserve_breached(
        30_000, 20_000
    ));
}

#[cfg(unix)]
#[test]
fn available_bytes_reports_a_positive_value_for_a_writable_directory() {
    let dir = tempdir().expect("tempdir");
    let free = polyweather_collector::collector::available_bytes(dir.path())
        .expect("statvfs should report free bytes");
    assert!(free > 0);
}

fn healthy_delivery(samples: u64) -> DeliveryLatency {
    let mut latency = DeliveryLatency::default();
    for index in 0..samples {
        latency.observe(200 + ((index % 8) * 50) as i64);
    }
    latency
}

#[test]
fn readiness_distinguishes_pilot_from_full_mm_readiness() {
    let policy = ReadinessPolicy {
        pilot_min_hours: 24,
        max_catalog_gap_seconds: 120,
        full_min_days: 7,
        full_min_active_events: 20,
        full_min_public_trades: 500,
        full_min_settled_legs: 100,
        min_leg_ready_fraction: d("0.995"),
        min_leg_ready_active_seconds: 4 * 60 * 60,
        max_startup_latency_seconds: 90,
        max_unresolved_gap_seconds: 300,
        max_short_leg_unready_seconds: 300,
        min_trade_coverage: d("0.95"),
        max_touch_mismatch_fraction: d("0.005"),
        max_delivery_p90_ms: 5_000,
        max_delivery_ge_60s_fraction: d("0.001"),
        queue_model: "public_l2_touch_conservative_v1".to_string(),
        continuity_policy: "exchange_sequence_required".to_string(),
    };
    let storage = StorageMetrics {
        logical_bytes: 1_000_000,
        compressed_bytes: 250_000,
        events: 10_000,
        bytes_per_event: d("100"),
        growth_bytes_per_day: 1_000_000,
        projected_7d_bytes: 7_000_000,
        projected_14d_bytes: 14_000_000,
    };
    let pilot = CoverageFacts {
        session_started_at_ms: 0,
        session_ended_at_ms: 24 * 60 * 60 * 1_000,
        admitted_legs: 10,
        metadata_complete_legs: 10,
        leg_active_ms: 10 * 24 * 60 * 60 * 1_000,
        leg_ready_ms: 10 * 24 * 60 * 60 * 1_000,
        minimum_leg_ready_fraction: d("1"),
        max_short_leg_unready_ms: 0,
        max_startup_latency_ms: 0,
        never_ready_legs: 0,
        unready_at_end_legs: 0,
        out_of_scope_events: 0,
        collector_append_errors: Some(0),
        collector_parse_errors: Some(0),
        unresolved_gap_seconds: 0,
        book_delta_events: 10_000,
        rest_repair_events: 10,
        rest_repair_failed_events: 0,
        rest_repair_returned_token_events: 10,
        rest_repair_applied_token_events: 10,
        rest_repair_periodic_applied_token_events: 10,
        rest_repair_unbacked_applied_token_events: 0,
        hash_context_pending_tokens: 0,
        sequence_continuity: SequenceContinuity {
            applied_snapshots: 10,
            sequenced_snapshots: 10,
            applied_deltas: 10_000,
            sequenced_deltas: 10_000,
            sequence_gaps: 0,
            hash_present_deltas: 10_000,
            bbo_present_deltas: 10_000,
            hash_verified_snapshots: 10,
            hash_unverified_snapshots: 0,
            hash_verified_deltas: 10_000,
            hash_unverified_deltas: 0,
            hash_mismatches: 0,
            bbo_verified_deltas: 10_000,
        },
        touch_mismatch_events: 0,
        public_trades: 100,
        expected_public_trades: 100,
        trade_sweeps_total: 2,
        trade_sweeps_complete: 2,
        settled_legs: 10,
        active_event_clusters: 5,
        lifecycle_closes_expected: 5,
        lifecycle_closes_observed: 5,
        replay_pass: true,
        replay_fidelity_pass: true,
        membership_monotonic: true,
        catalog_complete: true,
        catalog_max_gap_ms: 10_000,
        resolution_evidence_complete: true,
        shard_capacity_ok: true,
        storage: Some(storage),
        trade_denominator_basis: TradeDenominatorBasis::IndependentSupplied,
        lifecycle_denominator_basis: LifecycleDenominatorBasis::IndependentSupplied,
        delivery_latency: healthy_delivery(10_000),
    };
    let report = evaluate_readiness(&policy, &pilot);
    assert_eq!(report.status, ReadinessStatus::DataComplete);
    assert_eq!(report.pnl_status, "PNL_PENDING");
    assert_eq!(report.production, "NO-GO");

    let overcounted_trade = CoverageFacts {
        public_trades: 101,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &overcounted_trade);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("public trade coverage") && reason.contains("exceeds 1.0")));

    let overcounted_lifecycle = CoverageFacts {
        lifecycle_closes_observed: 6,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &overcounted_lifecycle);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("lifecycle coverage") && reason.contains("exceeds 1.0")));

    let excessive_short_leg_unready = CoverageFacts {
        max_short_leg_unready_ms: 300_001,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &excessive_short_leg_unready);
    assert_eq!(
        report.status,
        ReadinessStatus::DataIncomplete,
        "a short-leg absolute unready bound must be part of the pass predicate, not only the reason list"
    );
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("maximum short-leg unready time")));

    // A stream where 15% of deltas arrive more than 5 s late fails the p90
    // gate: only 85% are within the bound, so p90 exceeds 5 s.
    let mut backlogged = DeliveryLatency::default();
    for _ in 0..8_500 {
        backlogged.observe(300);
    }
    for _ in 0..1_500 {
        backlogged.observe(20_000);
    }
    let backlogged = CoverageFacts {
        delivery_latency: backlogged,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &backlogged);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("delivery latency p90 exceeds 5000ms")));

    // A frame stamped ahead of its local receipt is invalid clock evidence,
    // not a zero-latency success.
    let mut negative_latency = DeliveryLatency::default();
    negative_latency.observe(-10);
    let negative_latency = CoverageFacts {
        book_delta_events: 1,
        delivery_latency: negative_latency,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &negative_latency);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("negative delivery latency")));

    // A collector that admitted every leg but exceeded the measured
    // websocket connection budget must not be labelled MM-ready.
    let capacity_over_budget = CoverageFacts {
        shard_capacity_ok: false,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &capacity_over_budget);
    assert_eq!(report.status, ReadinessStatus::DataBlocked);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("websocket shard capacity was exceeded")));

    // Exactly 90% within the bound passes the p90 gate, and a share of
    // >=60 s frames at the limit passes the second gate.
    let mut at_limit = DeliveryLatency::default();
    for _ in 0..18_990 {
        at_limit.observe(300);
    }
    for _ in 0..1_999 {
        at_limit.observe(20_000);
    }
    at_limit.observe(90_000);
    let at_limit = CoverageFacts {
        delivery_latency: at_limit,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &at_limit);
    assert!(
        !report
            .reasons
            .iter()
            .any(|reason| reason.contains("delivery latency")),
        "p90 exactly at the bound and a 1/20990 late share must pass: {:?}",
        report.reasons
    );

    // Enough >=60 s frames to tip the share over 0.1% (21 of 20991 would
    // already be 0.1%; add 30 so the comparison is unambiguous).
    let mut over_limit = at_limit.delivery_latency;
    for _ in 0..30 {
        over_limit.observe(90_000);
    }
    let over_limit = CoverageFacts {
        delivery_latency: over_limit,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &over_limit);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("at least 60s late")));

    let incomplete_catalog = CoverageFacts {
        catalog_complete: false,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &incomplete_catalog);
    assert_eq!(report.status, ReadinessStatus::DataBlocked);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("no complete catalog observation")));

    let stale_catalog = CoverageFacts {
        catalog_max_gap_ms: 120_001,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &stale_catalog);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("catalog observation gap")));

    let incomplete_resolution_evidence = CoverageFacts {
        resolution_evidence_complete: false,
        ..pilot.clone()
    };
    let report = evaluate_readiness(&policy, &incomplete_resolution_evidence);
    assert_eq!(report.status, ReadinessStatus::DataBlocked);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("post-run resolution evidence")));

    let full = CoverageFacts {
        session_ended_at_ms: 7 * 24 * 60 * 60 * 1_000,
        active_event_clusters: 20,
        public_trades: 500,
        expected_public_trades: 500,
        settled_legs: 100,
        ..pilot
    };
    assert_eq!(
        evaluate_readiness(&policy, &full).status,
        ReadinessStatus::MmBacktestReady
    );

    let just_under_seven_days = CoverageFacts {
        session_ended_at_ms: 7 * 24 * 60 * 60 * 1_000 - 1,
        ..full
    };
    assert_eq!(
        evaluate_readiness(&policy, &just_under_seven_days).status,
        ReadinessStatus::DataComplete
    );

    let blocked = CoverageFacts {
        metadata_complete_legs: 9,
        ..full
    };
    assert_eq!(
        evaluate_readiness(&policy, &blocked).status,
        ReadinessStatus::DataBlocked
    );

    let missing_denominators = CoverageFacts {
        expected_public_trades: 0,
        lifecycle_closes_expected: 0,
        ..pilot
    };
    assert_eq!(
        evaluate_readiness(&policy, &missing_denominators).status,
        ReadinessStatus::DataBlocked
    );

    let noisy_touch = CoverageFacts {
        touch_mismatch_events: 100,
        ..pilot
    };
    let report = evaluate_readiness(&policy, &noisy_touch);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("touch mismatch fraction")));

    let no_delta_evidence = CoverageFacts {
        book_delta_events: 0,
        ..pilot
    };
    let report = evaluate_readiness(&policy, &no_delta_evidence);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("book delta denominator")));

    let late_startup = CoverageFacts {
        max_startup_latency_ms: 90_001,
        ..pilot.clone()
    };
    assert_eq!(
        evaluate_readiness(&policy, &late_startup).status,
        ReadinessStatus::DataIncomplete
    );

    let one_bad_leg = CoverageFacts {
        minimum_leg_ready_fraction: d("0.98"),
        ..pilot
    };
    let report = evaluate_readiness(&policy, &one_bad_leg);
    assert_eq!(report.status, ReadinessStatus::DataIncomplete);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("minimum leg ready fraction")));

    let out_of_scope = CoverageFacts {
        out_of_scope_events: 1,
        ..pilot
    };
    assert_eq!(
        evaluate_readiness(&policy, &out_of_scope).status,
        ReadinessStatus::DataBlocked
    );
}

#[test]
fn public_hash_readiness_requires_applied_rest_repair_and_no_pending_tick_change() {
    let mut policy = denominator_policy();
    policy.continuity_policy = "public_hash_bbo_resync_v1".to_string();
    let mut facts = denominator_facts();
    facts.sequence_continuity.sequenced_snapshots = 0;
    facts.sequence_continuity.sequenced_deltas = 0;
    facts.rest_repair_events = 1;
    facts.rest_repair_failed_events = 0;
    facts.rest_repair_returned_token_events = 1;
    facts.rest_repair_applied_token_events = 0;
    facts.rest_repair_periodic_applied_token_events = 0;
    facts.rest_repair_unbacked_applied_token_events = 0;
    let report = evaluate_readiness(&policy, &facts);
    assert_eq!(report.status, ReadinessStatus::DataBlocked);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("public hash/BBO continuity is incomplete")));

    facts.rest_repair_applied_token_events = 1;
    facts.rest_repair_periodic_applied_token_events = 1;
    facts.hash_context_pending_tokens = 1;
    let report = evaluate_readiness(&policy, &facts);
    assert_eq!(report.status, ReadinessStatus::DataBlocked);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("hash-context change")));

    facts.hash_context_pending_tokens = 0;
    let report = evaluate_readiness(&policy, &facts);
    assert_eq!(report.status, ReadinessStatus::DataComplete);
    assert_eq!(report.continuity_basis, "public_hash_bbo_resync_v1");
}

#[test]
fn readiness_policy_serializes_every_configured_gate_for_evidence() {
    let value = serde_json::to_value(denominator_policy()).expect("policy serializes");
    let object = value.as_object().expect("policy object");
    for key in [
        "pilot_min_hours",
        "max_catalog_gap_seconds",
        "full_min_days",
        "full_min_active_events",
        "full_min_public_trades",
        "full_min_settled_legs",
        "min_leg_ready_fraction",
        "max_unresolved_gap_seconds",
        "min_trade_coverage",
        "max_touch_mismatch_fraction",
        "queue_model",
    ] {
        assert!(object.contains_key(key), "missing policy field {key}");
    }
}

#[test]
fn execution_queue_model_consumes_visible_ahead_before_filling() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    sim.apply_snapshot(&snapshot("yes-token", 1_000, Some(1)), 1_000, 1, 1_000)
        .expect("book");
    let order = OrderIntent {
        order_id: "o1".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    };
    sim.submit_order(order).expect("order accepted");

    let first = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_020,
        price: d("0.40"),
        size: d("5"),
        side: Side::Sell,
        trade_id: Some("trade-1".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    assert!(sim
        .on_public_trade(&first, 1_020)
        .expect("first trade")
        .is_empty());

    let second = PublicTrade {
        exchange_ts_ms: 1_021,
        size: d("4"),
        trade_id: Some("trade-2".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
        ..first
    };
    let fills = sim.on_public_trade(&second, 1_021).expect("second trade");
    assert_eq!(fills.len(), 1);
    assert_eq!(fills[0].size, d("4"));
    assert!(!fills[0].own_fill_exact);
    assert_eq!(sim.inventory("yes-token"), d("4"));
    assert_eq!(fills[0].fee, Decimal::ZERO);

    let report = sim.report();
    assert_eq!(report.pnl_status, "PNL_PENDING");
    assert_eq!(report.production, "NO-GO");
}

#[test]
fn execution_rejects_orders_for_a_closed_market() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    let mut closed = market("c-closed", "closed-token");
    closed.closed = true;
    sim.register_market(&closed);
    sim.apply_snapshot(&snapshot("closed-token", 1_000, Some(1)), 1_000, 1, 1_000)
        .expect("book");
    let result = sim.submit_order(OrderIntent {
        order_id: "closed-order".to_string(),
        condition_id: "c-closed".to_string(),
        token_id: "closed-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    });

    assert!(result.is_err());
}

#[test]
fn execution_rejects_orders_for_a_non_accepting_market() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    let mut blocked = market("c-blocked", "blocked-token");
    blocked.accepting_orders = false;
    sim.register_market(&blocked);
    sim.apply_snapshot(&snapshot("blocked-token", 1_000, Some(1)), 1_000, 1, 1_000)
        .expect("book");
    let result = sim.submit_order(OrderIntent {
        order_id: "blocked-order".to_string(),
        condition_id: "c-blocked".to_string(),
        token_id: "blocked-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    });

    assert!(result.is_err());
}

#[test]
fn execution_enforces_public_min_size_and_tick_alignment() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-rules", "rules-token"));
    sim.apply_snapshot(&snapshot("rules-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    let base = OrderIntent {
        order_id: "rules-order".to_string(),
        condition_id: "c-rules".to_string(),
        token_id: "rules-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("4"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    };
    assert!(sim.submit_order(base.clone()).is_err());
    let mut off_tick = base;
    off_tick.size = d("5");
    off_tick.price = d("0.405");
    assert!(sim.submit_order(off_tick).is_err());
}

#[test]
fn marketable_orders_are_rejected_by_the_maker_queue_model() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-marketable", "marketable-token"));
    sim.apply_snapshot(&snapshot("marketable-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    let base = OrderIntent {
        order_id: "marketable".to_string(),
        condition_id: "c-marketable".to_string(),
        token_id: "marketable-token".to_string(),
        side: Side::Buy,
        price: d("0.46"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    };
    assert!(sim.submit_order(base.clone()).is_err());
    let sell_through = OrderIntent {
        side: Side::Sell,
        price: d("0.39"),
        ..base
    };
    assert!(sim.submit_order(sell_through).is_err());
}

#[test]
fn missing_fee_schedule_blocks_execution_and_taker_fee_uses_public_curve() {
    let schedule = FeeSchedule {
        rate: d("0.05"),
        exponent: 1,
        taker_only: false,
        rebate_rate: Some(d("0.25")),
        fees_enabled: true,
        source: "test".to_string(),
    };
    assert_eq!(
        fee_for_fill(&schedule, d("0.40"), d("10"), false),
        d("0.12000")
    );
    assert_eq!(
        fee_for_fill(&schedule, d("0.40"), d("10"), true),
        d("0.12000")
    );

    let maker_only = FeeSchedule {
        taker_only: true,
        ..schedule.clone()
    };
    assert_eq!(
        fee_for_fill(&maker_only, d("0.40"), d("10"), true),
        Decimal::ZERO
    );
    assert_eq!(
        fee_for_fill(&maker_only, d("0.40"), d("10"), false),
        d("0.12000")
    );

    let mut missing = market("c-missing", "missing-token");
    missing.fee_schedule = None;
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&missing);
    sim.apply_snapshot(&snapshot("missing-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    let result = sim.submit_order(OrderIntent {
        order_id: "missing-fee".to_string(),
        condition_id: "c-missing".to_string(),
        token_id: "missing-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    });
    assert!(result.is_err());
}

#[test]
fn two_resting_orders_on_one_token_are_rejected_instead_of_double_consuming_a_print() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-one-order", "one-order-token"));
    sim.apply_snapshot(&snapshot("one-order-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    let order = |order_id: &str| OrderIntent {
        order_id: order_id.to_string(),
        condition_id: "c-one-order".to_string(),
        token_id: "one-order-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    };
    sim.submit_order(order("first")).expect("first order");
    let error = sim
        .submit_order(order("second"))
        .expect_err("a second resting order on the same token must not share one print");
    assert!(error
        .to_string()
        .contains("one resting simulated order per token"));
}

#[test]
fn execution_uses_only_authoritative_data_api_prints() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-source", "source-token"));
    sim.apply_snapshot(&snapshot("source-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "source-order".to_string(),
        condition_id: "c-source".to_string(),
        token_id: "source-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order");
    let ws_fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "source-token".to_string(),
                exchange_ts_ms: 1_020,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: None,
                source: polyweather_collector::model::PublicTradeSource::ClobWs,
            },
            1_020,
        )
        .expect("ws trade");
    assert!(ws_fills.is_empty());
    let api_fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "source-token".to_string(),
                exchange_ts_ms: 1_021,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("api-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            },
            1_021,
        )
        .expect("api trade");
    assert_eq!(api_fills.len(), 1);
}

#[test]
fn settlement_requires_an_exact_public_source_before_clearing_inventory() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-settle", "settle-token"));
    sim.apply_snapshot(&snapshot("settle-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "settle-order".to_string(),
        condition_id: "c-settle".to_string(),
        token_id: "settle-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order");
    let fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "settle-token".to_string(),
                exchange_ts_ms: 1_020,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("settle-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            },
            1_020,
        )
        .expect("fill");
    assert_eq!(fills.len(), 1);
    assert_eq!(sim.report().unresolved_positions, 1);

    let error = sim
        .settle(&SettlementEvent {
            condition_id: "c-settle".to_string(),
            winning_token_id: "settle-token".to_string(),
            resolved_at_ms: 2_000,
            source: "gamma".to_string(),
        })
        .expect_err("a non-exact public source must not clear inventory");
    assert!(error.to_string().contains("exact public"), "{error}");
    assert_eq!(sim.inventory("settle-token"), d("5"));

    sim.settle(&SettlementEvent {
        condition_id: "c-settle".to_string(),
        winning_token_id: "settle-token".to_string(),
        resolved_at_ms: 2_000,
        source: "gamma_closedTime_uma_resolved".to_string(),
    })
    .expect("exact public settlement");
    assert_eq!(sim.inventory("settle-token"), Decimal::ZERO);
    assert_eq!(sim.report().unresolved_positions, 0);
    assert_eq!(sim.report().pnl_status, "PNL_PENDING");
}

#[test]
fn multi_leg_inventory_is_carried_then_cleared_by_exact_settlement() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-multi", "yes-token"));
    for token in ["yes-token", "yes-token-no"] {
        sim.apply_snapshot(&snapshot(token, 1_000, Some(1)), 1_000, 0, 1)
            .expect("book");
        sim.submit_order(OrderIntent {
            order_id: format!("order-{token}"),
            condition_id: "c-multi".to_string(),
            token_id: token.to_string(),
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            created_at_ms: 1_010,
            latency_ms: 0,
            cancel_at_ms: None,
        })
        .expect("order");
    }
    for token in ["yes-token", "yes-token-no"] {
        let fills = sim
            .on_public_trade(
                &PublicTrade {
                    token_id: token.to_string(),
                    exchange_ts_ms: 1_020,
                    price: d("0.40"),
                    size: d("10"),
                    side: Side::Sell,
                    trade_id: Some(format!("trade-{token}")),
                    source: polyweather_collector::model::PublicTradeSource::DataApi,
                },
                1_020,
            )
            .expect("fill");
        assert_eq!(fills.len(), 1);
    }
    let report = sim.report();
    assert_eq!(report.inventory.get("yes-token"), Some(&d("5")));
    assert_eq!(report.inventory.get("yes-token-no"), Some(&d("5")));
    assert_eq!(report.unresolved_positions, 2);

    sim.settle(&SettlementEvent {
        condition_id: "c-multi".to_string(),
        winning_token_id: "yes-token".to_string(),
        resolved_at_ms: 2_000,
        source: "gamma_closedTime_uma_resolved".to_string(),
    })
    .expect("settlement");
    let report = sim.report();
    assert_eq!(report.inventory.get("yes-token"), Some(&Decimal::ZERO));
    assert_eq!(report.inventory.get("yes-token-no"), Some(&Decimal::ZERO));
    assert_eq!(report.unresolved_positions, 0);
    assert_eq!(report.settled_positions, 2);
    assert_eq!(report.settlement_events.len(), 1);
    assert!(report.portfolio_complete);
    assert_eq!(report.cash, d("1"));
    assert_eq!(report.pnl_status, "PNL_PENDING");
}

#[test]
fn exact_settlement_clears_inventory_in_an_old_outcome_token() {
    use polyweather_collector::execution::ExecutionSimulator;
    use polyweather_collector::execution::OrderIntent;
    use polyweather_collector::execution::QueueModel;

    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    let old_market = market("condition-shift", "old-token");
    sim.register_market(&old_market);
    sim.apply_snapshot(&snapshot("old-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("old book");
    sim.submit_order(OrderIntent {
        order_id: "old-order".to_string(),
        condition_id: "condition-shift".to_string(),
        token_id: "old-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("old order");
    let fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "old-token".to_string(),
                exchange_ts_ms: 1_020,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("old-fill".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            },
            1_020,
        )
        .expect("old fill");
    assert_eq!(fills.len(), 1);
    assert_eq!(sim.inventory("old-token"), d("5"));

    // The catalog's outcome list changes before exact settlement. The older
    // token is no longer in the current outcomes but its inventory is real.
    let new_market = market("condition-shift", "new-token");
    sim.register_market(&new_market);
    sim.settle(&SettlementEvent {
        condition_id: "condition-shift".to_string(),
        winning_token_id: "old-token".to_string(),
        resolved_at_ms: 2_000,
        source: "gamma_closedTime_uma_resolved".to_string(),
    })
    .expect("settle old token");

    let report = sim.report();
    assert_eq!(report.inventory.get("old-token"), Some(&Decimal::ZERO));
    assert_eq!(report.unresolved_positions, 0);
    assert_eq!(report.settled_positions, 1);
    assert!(report.portfolio_complete);
}

#[test]
fn cancel_time_removes_a_simulated_order_before_later_prints() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-cancel", "cancel-token"));
    sim.apply_snapshot(&snapshot("cancel-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "cancel-order".to_string(),
        condition_id: "c-cancel".to_string(),
        token_id: "cancel-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: Some(1_020),
    })
    .expect("order");
    assert!(!sim.cancel_order("cancel-order", 1_019));
    assert!(sim.cancel_order("cancel-order", 1_020));
    let fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "cancel-token".to_string(),
                exchange_ts_ms: 1_021,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("after-cancel".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            },
            1_021,
        )
        .expect("trade");
    assert!(fills.is_empty());
    assert_eq!(sim.inventory("cancel-token"), Decimal::ZERO);
}

#[test]
fn execution_stops_filling_after_a_gap_invalidates_the_book() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-gap", "gap-token"));
    sim.apply_snapshot(&snapshot("gap-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "gap-order".to_string(),
        condition_id: "c-gap".to_string(),
        token_id: "gap-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order");
    sim.invalidate_token("gap-token", "test gap");
    let fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "gap-token".to_string(),
                exchange_ts_ms: 1_020,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: None,
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            },
            1_020,
        )
        .expect("trade");
    assert!(fills.is_empty());
}

#[test]
fn portfolio_execution_streams_multiple_legs_and_clears_by_exact_settlement() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("portfolio-execution.jsonl.gz");
    let mut writer =
        JournalWriter::create_compressed(&path, "portfolio-execution-session").expect("writer");
    let mut membership = MembershipJournal::new("portfolio-execution-session", 100_000);
    let epoch = membership
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-1", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    for token in ["token-1", "token-1-no"] {
        writer
            .append(
                EventPayload::BookSnapshot(snapshot(token, 110_000, Some(1))),
                110_000,
                110_000,
                Some(0),
                1,
            )
            .expect("snapshot");
    }
    for token in ["token-1", "token-1-no"] {
        writer
            .append(
                EventPayload::PublicTrade(PublicTrade {
                    token_id: token.to_string(),
                    exchange_ts_ms: 120_000,
                    price: d("0.40"),
                    size: d("10"),
                    side: Side::Sell,
                    trade_id: Some(format!("portfolio-trade-{token}")),
                    source: polyweather_collector::model::PublicTradeSource::DataApi,
                }),
                120_000,
                120_000,
                Some(0),
                1,
            )
            .expect("trade");
    }
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "condition-1".to_string(),
                winning_token_id: "token-1".to_string(),
                resolved_at_ms: 200_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            200_000,
            200_000,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");

    let orders = [
        polyweather_collector::execution::SimulationOrderSpec {
            order_id: "leg-1".to_string(),
            token_id: "token-1".to_string(),
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            cancel_at_ms: None,
            replace_at_ms: None,
            replace_price: None,
            replace_size: None,
        },
        polyweather_collector::execution::SimulationOrderSpec {
            order_id: "leg-2".to_string(),
            token_id: "token-1-no".to_string(),
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            cancel_at_ms: None,
            replace_at_ms: None,
            replace_price: None,
            replace_size: None,
        },
    ];
    let report = polyweather_collector::execution::simulate_journal_path_orders(
        &path,
        &orders,
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("portfolio simulate");
    assert_eq!(
        report.session_id.as_deref(),
        Some("portfolio-execution-session"),
        "a streaming portfolio report must name the journal session it replayed"
    );
    assert_eq!(report.submitted_orders, 2);
    assert_eq!(report.partial_fill_orders, 0);
    assert_eq!(report.cancelled_orders, 0);
    assert_eq!(report.replaced_orders, 0);
    assert_eq!(report.fee_schedule_orders, 2);
    assert_eq!(report.order_latencies_ms, vec![0]);
    assert_eq!(
        report.queue_model,
        polyweather_collector::execution::PUBLIC_L2_TOUCH_CONSERVATIVE_V1
    );
    assert_eq!(report.fills.len(), 2);
    assert_eq!(report.inventory.get("token-1"), Some(&Decimal::ZERO));
    assert_eq!(report.inventory.get("token-1-no"), Some(&Decimal::ZERO));
    assert_eq!(report.unresolved_positions, 0);
    assert_eq!(report.cash, d("1"));
    assert_eq!(report.pnl_status, "PNL_PENDING");
}

#[test]
fn execution_report_exposes_partial_fill_cancel_replace_latency_and_fee_evidence() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-actions", "actions-token"));
    for token in ["actions-token", "actions-token-no"] {
        sim.apply_snapshot(&snapshot(token, 1_000, Some(1)), 1_000, 0, 1)
            .expect("book");
    }

    sim.submit_order(OrderIntent {
        order_id: "partial-order".to_string(),
        condition_id: "c-actions".to_string(),
        token_id: "actions-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 250,
        cancel_at_ms: None,
    })
    .expect("partial order");
    let fills = sim
        .on_public_trade(
            &PublicTrade {
                token_id: "actions-token".to_string(),
                exchange_ts_ms: 1_300,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("partial-fill".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            },
            1_300,
        )
        .expect("partial trade");
    assert_eq!(fills.len(), 1);
    sim.replace_order("partial-order", d("0.39"), d("10"), 1_400)
        .expect("replace");

    sim.submit_order(OrderIntent {
        order_id: "cancel-order".to_string(),
        condition_id: "c-actions".to_string(),
        token_id: "actions-token-no".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_410,
        latency_ms: 500,
        cancel_at_ms: Some(2_000),
    })
    .expect("cancel order");
    assert!(sim.cancel_order("cancel-order", 2_000));

    let report = sim.report();
    assert_eq!(report.submitted_orders, 2);
    assert_eq!(report.partial_fill_orders, 1);
    assert_eq!(report.cancelled_orders, 1);
    assert_eq!(report.replaced_orders, 1);
    assert_eq!(report.fee_schedule_orders, 2);
    assert_eq!(report.order_latencies_ms, vec![250, 500]);
}

#[test]
fn portfolio_execution_applies_a_timed_replace_before_the_next_trade() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("portfolio-replace.jsonl");
    let session = "portfolio-replace-session";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-1", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token-1", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 2,
                ready_tokens: 1,
            }),
            130_000,
            130_000,
            None,
            1,
        )
        .expect("clock advance");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 130_000,
                price: d("0.42"),
                size: d("5"),
                side: Side::Sell,
                trade_id: Some("replace-fill".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            130_000,
            120_000,
            Some(0),
            1,
        )
        .expect("trade");
    writer.finish("test").expect("finish");

    let orders = [polyweather_collector::execution::SimulationOrderSpec {
        order_id: "replace-order".to_string(),
        token_id: "token-1".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        cancel_at_ms: None,
        replace_at_ms: Some(130_000),
        replace_price: Some(d("0.42")),
        replace_size: Some(d("5")),
    }];
    let report = polyweather_collector::execution::simulate_journal_path_orders(
        &path,
        &orders,
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("timed replace simulation");

    assert_eq!(report.fills.len(), 1);
    assert_eq!(report.fills[0].price, d("0.42"));
    assert_eq!(report.inventory.get("token-1"), Some(&d("5")));
    assert!(report.execution_complete);
    assert!(!report.portfolio_complete);
}

#[test]
fn portfolio_execution_cancels_before_a_trade_received_after_the_cancel() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("portfolio-cancel.jsonl");
    let session = "portfolio-cancel-session";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-1", "token-1")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token-1", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Heartbeat(Heartbeat {
                received_at_ms: 130_000,
                registered_tokens: 2,
                ready_tokens: 1,
            }),
            130_000,
            130_000,
            None,
            1,
        )
        .expect("clock advance");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "token-1".to_string(),
                exchange_ts_ms: 120_000,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("late-arriving-before-cancel".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            130_000,
            120_000,
            Some(0),
            1,
        )
        .expect("late trade");
    writer.finish("test").expect("finish");

    let orders = [polyweather_collector::execution::SimulationOrderSpec {
        order_id: "cancel-order".to_string(),
        token_id: "token-1".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        cancel_at_ms: Some(130_000),
        replace_at_ms: None,
        replace_price: None,
        replace_size: None,
    }];
    let report = polyweather_collector::execution::simulate_journal_path_orders(
        &path,
        &orders,
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("timed cancel simulation");

    assert!(report.fills.is_empty());
    assert!(report.open_orders.is_empty());
    assert!(report.execution_complete);
    assert!(!report.portfolio_complete);
}

#[test]
fn replay_execution_streams_a_journal_path_without_materializing_all_records() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("stream-execution.jsonl.gz");
    let mut writer =
        JournalWriter::create_compressed(&path, "stream-execution-session").expect("writer");
    let mut membership = MembershipJournal::new("stream-execution-session", 100_000);
    let epoch = membership
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-stream", "stream-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("stream-token", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "stream-token".to_string(),
                exchange_ts_ms: 120_000,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("stream-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("trade");
    writer.finish("test").expect("finish");

    let report = simulate_journal_path(
        &path,
        "stream-token",
        Side::Buy,
        d("0.40"),
        d("5"),
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("stream simulate");
    assert_eq!(report.fills.len(), 1);
    assert_eq!(report.fills[0].size, d("5"));
    assert_eq!(report.inventory.get("stream-token").copied(), Some(d("5")));
    assert_eq!(report.pnl_status, "PNL_PENDING");
}

#[test]
fn execution_replay_rejects_quotes_after_a_public_lifecycle_close() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("closed-execution.jsonl");
    let mut writer = JournalWriter::create(&path, "closed-execution-session").expect("writer");
    let epoch = MembershipJournal::new("closed-execution-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-life", "life-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-life".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 105_000,
                source: "test".to_string(),
            }),
            105_000,
            105_000,
            None,
            1,
        )
        .expect("lifecycle close");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("life-token", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer.finish("test").expect("finish");

    let result = simulate_journal_path(
        &path,
        "life-token",
        Side::Buy,
        d("0.40"),
        d("5"),
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    );

    assert!(result.is_err());
}

#[test]
fn execution_replay_does_not_fill_after_a_public_lifecycle_close() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("closed-after-submit.jsonl");
    let mut writer = JournalWriter::create(&path, "closed-after-submit-session").expect("writer");
    let epoch = MembershipJournal::new("closed-after-submit-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-after", "after-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("after-token", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-after".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 115_000,
                source: "test".to_string(),
            }),
            115_000,
            115_000,
            None,
            1,
        )
        .expect("lifecycle close");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "after-token".to_string(),
                exchange_ts_ms: 120_000,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("late-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("trade");
    writer.finish("test").expect("finish");

    let report = simulate_journal_path(
        &path,
        "after-token",
        Side::Buy,
        d("0.40"),
        d("5"),
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("simulation should complete without fill");

    assert!(report.fills.is_empty());
    assert_eq!(
        report
            .inventory
            .get("after-token")
            .copied()
            .unwrap_or(Decimal::ZERO),
        Decimal::ZERO
    );
}

#[test]
fn replay_execution_submits_after_snapshot_and_consumes_visible_queue() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("execution.jsonl");
    let mut writer = JournalWriter::create(&path, "execution-session").expect("writer");
    let mut membership = MembershipJournal::new("execution-session", 100_000);
    let epoch = membership
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-exec", "yes-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("yes-token", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "yes-token".to_string(),
                exchange_ts_ms: 120_000,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("exec-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("trade");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");
    let report = simulate_records(
        SimulationSpec {
            records: &records,
            token_id: "yes-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("simulate");
    assert_eq!(report.fills.len(), 1);
    assert_eq!(report.fills[0].size, d("5"));
    assert_eq!(report.inventory.get("yes-token").copied(), Some(d("5")));
    assert_eq!(report.pnl_status, "PNL_PENDING");
}

#[test]
fn execution_replay_rejects_metadata_only_target_without_membership_admission() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("metadata-only-execution.jsonl");
    let session = "metadata-only-execution";
    let mut writer = JournalWriter::create(&path, session).expect("writer");

    writer
        .append(
            EventPayload::MarketMetadata(market("c-phantom", "phantom-token")),
            500,
            500,
            None,
            1,
        )
        .expect("metadata-only market");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("phantom-token", 1_000, Some(1))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(delta("phantom-token", 1_100, Some(2))),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("delta");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "phantom-token".to_string(),
                exchange_ts_ms: 1_200,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("phantom-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            1_200,
            1_200,
            Some(0),
            1,
        )
        .expect("trade");
    writer
        .append(
            EventPayload::TickSizeChange(TickSizeChange {
                token_id: "phantom-token".to_string(),
                exchange_ts_ms: 1_300,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.005"),
            }),
            1_300,
            1_300,
            Some(0),
            1,
        )
        .expect("tick change");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "c-phantom".to_string(),
                winning_token_id: "phantom-token".to_string(),
                resolved_at_ms: 1_400,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            1_400,
            1_400,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read");
    let error = simulate_records(
        SimulationSpec {
            records: &records,
            token_id: "phantom-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("metadata without a membership epoch must not create an executable target");
    assert!(
        error.to_string().contains("phantom-token"),
        "the rejection must identify the unadmitted target: {error}"
    );
}

#[test]
fn execution_replay_accepts_membership_admitted_target_events() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("membership-admitted-execution.jsonl");
    let session = "membership-admitted-execution";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-admitted", "admitted-token");

    writer
        .append(
            EventPayload::MarketMetadata(market("c-admitted", "admitted-token")),
            500,
            500,
            None,
            1,
        )
        .expect("metadata");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("admitted-token", 1_000, Some(1))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(delta("admitted-token", 1_100, Some(2))),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("delta");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "admitted-token".to_string(),
                exchange_ts_ms: 1_200,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("admitted-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            1_200,
            1_200,
            Some(0),
            1,
        )
        .expect("trade");
    writer
        .append(
            EventPayload::TickSizeChange(TickSizeChange {
                token_id: "admitted-token".to_string(),
                exchange_ts_ms: 1_300,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.005"),
            }),
            1_300,
            1_300,
            Some(0),
            1,
        )
        .expect("tick change");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "c-admitted".to_string(),
                winning_token_id: "admitted-token".to_string(),
                resolved_at_ms: 1_400,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            1_400,
            1_400,
            None,
            1,
        )
        .expect("settlement");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("read");
    let report = simulate_records(
        SimulationSpec {
            records: &records,
            token_id: "admitted-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("membership-admitted target remains executable");
    assert_eq!(report.fills.len(), 1);
    assert_eq!(report.fills[0].token_id, "admitted-token");
    assert_eq!(
        report.inventory.get("admitted-token").copied(),
        Some(Decimal::ZERO)
    );
}

#[test]
fn execution_rejects_unknown_configured_queue_model_instead_of_using_default() {
    let dir = tempdir().expect("tempdir");
    let path = dir.path().join("unknown-queue-model.jsonl");
    let mut writer = JournalWriter::create(&path, "unknown-queue-model-session").expect("writer");
    let epoch = MembershipJournal::new("unknown-queue-model-session", 100_000)
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-queue", "queue-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("queue-token", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::PublicTrade(PublicTrade {
                token_id: "queue-token".to_string(),
                exchange_ts_ms: 120_000,
                price: d("0.40"),
                size: d("10"),
                side: Side::Sell,
                trade_id: Some("queue-trade".to_string()),
                source: polyweather_collector::model::PublicTradeSource::DataApi,
            }),
            120_000,
            120_000,
            Some(0),
            1,
        )
        .expect("trade");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");

    let error = simulate_records_with_queue_model(
        SimulationSpec {
            records: &records,
            token_id: "queue-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        "unknown_queue_model",
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("an unknown configured queue model must not fall back to the default");
    let message = error.to_string();
    assert!(message.contains("unsupported queue_model"));
    assert!(message.contains("unknown_queue_model"));
    assert!(message.contains("public_l2_touch_conservative_v1"));
}

fn denominator_policy() -> ReadinessPolicy {
    ReadinessPolicy {
        pilot_min_hours: 24,
        max_catalog_gap_seconds: 120,
        full_min_days: 7,
        full_min_active_events: 20,
        full_min_public_trades: 500,
        full_min_settled_legs: 100,
        min_leg_ready_fraction: d("0.995"),
        min_leg_ready_active_seconds: 4 * 60 * 60,
        max_startup_latency_seconds: 90,
        max_unresolved_gap_seconds: 300,
        max_short_leg_unready_seconds: 300,
        min_trade_coverage: d("0.95"),
        max_touch_mismatch_fraction: d("0.005"),
        max_delivery_p90_ms: 5_000,
        max_delivery_ge_60s_fraction: d("0.001"),
        queue_model: "public_l2_touch_conservative_v1".to_string(),
        continuity_policy: "exchange_sequence_required".to_string(),
    }
}

fn denominator_facts() -> CoverageFacts {
    CoverageFacts {
        session_started_at_ms: 0,
        session_ended_at_ms: 24 * 60 * 60 * 1_000,
        admitted_legs: 10,
        metadata_complete_legs: 10,
        leg_active_ms: 10 * 24 * 60 * 60 * 1_000,
        leg_ready_ms: 10 * 24 * 60 * 60 * 1_000,
        minimum_leg_ready_fraction: d("1"),
        max_short_leg_unready_ms: 0,
        max_startup_latency_ms: 0,
        never_ready_legs: 0,
        unready_at_end_legs: 0,
        out_of_scope_events: 0,
        collector_append_errors: Some(0),
        collector_parse_errors: Some(0),
        unresolved_gap_seconds: 0,
        book_delta_events: 10_000,
        rest_repair_events: 10,
        rest_repair_failed_events: 0,
        rest_repair_returned_token_events: 10,
        rest_repair_applied_token_events: 10,
        rest_repair_periodic_applied_token_events: 10,
        rest_repair_unbacked_applied_token_events: 0,
        hash_context_pending_tokens: 0,
        sequence_continuity: SequenceContinuity {
            applied_snapshots: 10,
            sequenced_snapshots: 10,
            applied_deltas: 10_000,
            sequenced_deltas: 10_000,
            sequence_gaps: 0,
            hash_present_deltas: 10_000,
            bbo_present_deltas: 10_000,
            hash_verified_snapshots: 10,
            hash_unverified_snapshots: 0,
            hash_verified_deltas: 10_000,
            hash_unverified_deltas: 0,
            hash_mismatches: 0,
            bbo_verified_deltas: 10_000,
        },
        touch_mismatch_events: 0,
        public_trades: 100,
        expected_public_trades: 100,
        trade_sweeps_total: 2,
        trade_sweeps_complete: 2,
        settled_legs: 10,
        active_event_clusters: 5,
        lifecycle_closes_expected: 5,
        lifecycle_closes_observed: 5,
        replay_pass: true,
        replay_fidelity_pass: true,
        membership_monotonic: true,
        catalog_complete: true,
        catalog_max_gap_ms: 10_000,
        resolution_evidence_complete: true,
        shard_capacity_ok: true,
        storage: Some(StorageMetrics {
            logical_bytes: 1_000_000,
            compressed_bytes: 250_000,
            events: 10_000,
            bytes_per_event: d("100"),
            growth_bytes_per_day: 1_000_000,
            projected_7d_bytes: 7_000_000,
            projected_14d_bytes: 14_000_000,
        }),
        trade_denominator_basis: TradeDenominatorBasis::IndependentSupplied,
        lifecycle_denominator_basis: LifecycleDenominatorBasis::IndependentSupplied,
        delivery_latency: healthy_delivery(10_000),
    }
}

#[test]
fn collector_append_error_evidence_is_required_for_readiness() {
    let policy = denominator_policy();
    let mut facts = denominator_facts();

    facts.collector_append_errors = None;
    let missing = evaluate_readiness(&policy, &facts);
    assert!(!missing.pilot_pass);
    assert_eq!(missing.status, ReadinessStatus::DataBlocked);
    assert!(missing
        .reasons
        .iter()
        .any(|reason| reason.contains("append-error evidence is missing")));

    facts.collector_append_errors = Some(2);
    let failed = evaluate_readiness(&policy, &facts);
    assert_eq!(failed.status, ReadinessStatus::DataBlocked);
    assert!(failed
        .reasons
        .iter()
        .any(|reason| reason.contains("2 journal append error")));
}

#[test]
fn collector_parse_error_evidence_is_required_for_readiness() {
    let policy = denominator_policy();
    let mut facts = denominator_facts();

    facts.collector_parse_errors = None;
    let missing = evaluate_readiness(&policy, &facts);
    assert!(!missing.pilot_pass);
    assert_eq!(missing.status, ReadinessStatus::DataBlocked);
    assert!(missing
        .reasons
        .iter()
        .any(|reason| reason.contains("parse-error evidence is missing")));

    facts.collector_parse_errors = Some(1);
    let failed = evaluate_readiness(&policy, &facts);
    assert_eq!(failed.status, ReadinessStatus::DataBlocked);
    assert!(failed
        .reasons
        .iter()
        .any(|reason| reason.contains("1 journal parse error")));

    facts.collector_parse_errors = Some(0);
    assert_eq!(
        evaluate_readiness(&policy, &facts).status,
        ReadinessStatus::DataComplete
    );
}

#[test]
fn unsequenced_public_l2_evidence_cannot_support_mm_readiness() {
    let policy = denominator_policy();
    let mut facts = denominator_facts();
    facts.sequence_continuity = SequenceContinuity {
        applied_snapshots: 10,
        sequenced_snapshots: 10,
        applied_deltas: 1_000,
        sequenced_deltas: 999,
        hash_present_deltas: 1_000,
        bbo_present_deltas: 1_000,
        hash_verified_snapshots: 10,
        hash_unverified_snapshots: 0,
        hash_verified_deltas: 1_000,
        hash_unverified_deltas: 0,
        hash_mismatches: 0,
        bbo_verified_deltas: 1_000,
        sequence_gaps: 0,
    };

    let report = evaluate_readiness(&policy, &facts);

    assert_eq!(report.status, ReadinessStatus::DataBlocked);
    assert!(report
        .reasons
        .iter()
        .any(|reason| reason.contains("exchange-sequence continuity")));
}

#[test]
fn public_hash_bbo_resync_continuity_requires_verified_hashes() {
    let mut policy = denominator_policy();
    policy.continuity_policy = "public_hash_bbo_resync_v1".to_string();
    let mut facts = denominator_facts();
    facts.session_ended_at_ms = 7 * 24 * 60 * 60 * 1_000;
    facts.leg_active_ms = 10 * 7 * 24 * 60 * 60 * 1_000;
    facts.leg_ready_ms = facts.leg_active_ms;
    facts.active_event_clusters = 20;
    facts.public_trades = 500;
    facts.expected_public_trades = 500;
    facts.settled_legs = 100;
    facts.sequence_continuity = SequenceContinuity {
        applied_snapshots: 10,
        sequenced_snapshots: 0,
        applied_deltas: 10_000,
        sequenced_deltas: 0,
        hash_present_deltas: 10_000,
        bbo_present_deltas: 10_000,
        hash_verified_snapshots: 10,
        hash_unverified_snapshots: 0,
        hash_verified_deltas: 10_000,
        hash_unverified_deltas: 0,
        hash_mismatches: 0,
        bbo_verified_deltas: 10_000,
        sequence_gaps: 0,
    };

    let ready = evaluate_readiness(&policy, &facts);
    assert_eq!(ready.status, ReadinessStatus::MmBacktestReady);
    assert_eq!(ready.continuity_basis, "public_hash_bbo_resync_v1");
    assert!(ready.mm_pass);

    // Presence alone is not proof: a delta that merely carried a hash but
    // could not be verified must block the fallback.
    facts.sequence_continuity.hash_verified_deltas = 9_999;
    facts.sequence_continuity.hash_unverified_deltas = 1;
    let blocked = evaluate_readiness(&policy, &facts);
    assert_eq!(blocked.status, ReadinessStatus::DataBlocked);
    assert!(blocked
        .reasons
        .iter()
        .any(|reason| reason.contains("hash/BBO fallback is unavailable")));

    facts.sequence_continuity.hash_verified_deltas = 10_000;
    facts.sequence_continuity.hash_unverified_deltas = 0;
    facts.rest_repair_returned_token_events = 0;
    let no_returned_repair = evaluate_readiness(&policy, &facts);
    assert_eq!(
        no_returned_repair.status,
        ReadinessStatus::DataBlocked,
        "an applied repair claim without a returned full-depth book must not satisfy continuity"
    );
    facts.rest_repair_returned_token_events = 10;
    facts.rest_repair_failed_events = 1;
    let incomplete = evaluate_readiness(&policy, &facts);
    assert_eq!(incomplete.status, ReadinessStatus::DataIncomplete);
    assert!(incomplete
        .reasons
        .iter()
        .any(|reason| reason.contains("public hash/BBO continuity is incomplete")));
}

#[test]
fn a_self_derived_trade_denominator_cannot_satisfy_the_trade_gate() {
    // expected_public_trades defaults to sweep_trades_written.max(trade_count)
    // from the same journal, so trade_coverage is 1.0 by construction no
    // matter how many public trades were actually missed. A gate that can
    // never fail is not evidence.
    let policy = denominator_policy();
    let mut facts = denominator_facts();
    facts.expected_public_trades = facts.public_trades;
    facts.trade_denominator_basis = TradeDenominatorBasis::DerivedObserved;

    let report = evaluate_readiness(&policy, &facts);
    assert!(
        report
            .reasons
            .iter()
            .any(|reason| reason.contains("independent")),
        "a self-derived trade denominator must be reported, got {:?}",
        report.reasons
    );
    assert!(
        !report.pilot_pass,
        "trade coverage must not pass on a self-derived denominator"
    );
}

#[test]
fn an_independent_trade_denominator_can_satisfy_the_trade_gate() {
    let policy = denominator_policy();
    let mut facts = denominator_facts();
    facts.expected_public_trades = facts.public_trades;
    facts.trade_denominator_basis = TradeDenominatorBasis::IndependentSupplied;

    let report = evaluate_readiness(&policy, &facts);
    assert!(
        !report
            .reasons
            .iter()
            .any(|reason| reason.contains("independent")),
        "an independent denominator must not be flagged, got {:?}",
        report.reasons
    );
}

#[test]
fn a_metadata_record_does_not_steal_shard_ownership_of_a_ready_book() {
    // MarketMetadata records are journaled with shard=None, so register() moved
    // a live ready book to shard 0. Every later snapshot and delta from the
    // real owning shard was then rejected as cross-shard, freezing the book
    // while it was still reported ready.
    use polyweather_collector::book::BookCache;

    let mut books = BookCache::new(10);
    let token = "token-1";
    books.register(token, 3, 1, None, None, None);

    let snapshot = BookSnapshot {
        token_id: token.to_string(),
        exchange_ts_ms: 1_000,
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
    };
    let applied = books
        .apply_snapshot(&snapshot, 1_000, 3, 1)
        .expect("snapshot from the owning shard");
    assert!(applied.applied, "the owning shard must establish the book");

    // A metadata update arrives with shard=None -> unwrap_or(0).
    books.register(token, 0, 1, None, None, None);

    let later = BookSnapshot {
        exchange_ts_ms: 2_000,
        ..snapshot.clone()
    };
    let result = books
        .apply_snapshot(&later, 2_000, 3, 1)
        .expect("later snapshot from the owning shard");
    assert!(
        result.applied,
        "the owning shard must keep the book after a metadata record, got {:?}",
        result.reason
    );
}

#[test]
fn an_older_snapshot_cannot_repair_a_diverged_book() {
    // The stale-timestamp guard was skipped whenever repair_required was true,
    // so the one case that most needs a fresh snapshot accepted an older one.
    // A delayed REST snapshot could then clear the repair flag with stale data
    // and the book was reported ready again.
    use polyweather_collector::book::BookCache;

    let mut books = BookCache::new(10);
    let token = "token-1";
    books.register(token, 1, 1, None, None, None);

    let snapshot = |ts: i64, bid: &str| BookSnapshot {
        token_id: token.to_string(),
        exchange_ts_ms: ts,
        sequence: None,
        hash: None,
        bids: vec![Level {
            price: d(bid),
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
    };

    books
        .apply_snapshot(&snapshot(2_000, "0.40"), 2_000, 1, 1)
        .expect("fresh snapshot");
    books.invalidate(token, "sequence_gap").expect("invalidate");

    // An older snapshot arrives while the book needs repair.
    let result = books
        .apply_snapshot(&snapshot(1_000, "0.30"), 1_000, 1, 1)
        .expect("older snapshot");
    assert!(
        !result.applied,
        "an older snapshot must not repair a diverged book, got {:?}",
        result.reason
    );
    let view = books.snapshot(token).expect("view");
    assert!(
        view.repair_required,
        "the book must still require repair after a stale snapshot"
    );
}

/// A lifecycle close is written with the market's historical `closedTime` as
/// `exchange_ts_ms` and the moment the collector actually observed it as
/// `received_at_ms`. Under `--clock exchange` the replay sorts by
/// `exchange_ts_ms`, so a close observed hours late would be applied at a
/// decision time long before it was knowable — backfilling the past with a
/// future observation. That is exactly the point-in-time violation the data
/// contract forbids: a book that was genuinely tradable at `at_ms` must stay
/// tradable at `at_ms`.
#[test]
fn a_late_observed_lifecycle_close_cannot_invalidate_a_book_in_the_past() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("late-close.jsonl");
    let mut writer = JournalWriter::create(&path, "late-close-session").expect("writer");
    let epoch = MembershipJournal::new("late-close-session", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-late", "late-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("late-token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");

    // Observed at 900_000, but the exchange says the market closed at 2_000.
    // At decision time 3_000 nobody knew the market had closed.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-late".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 2_000,
                source: "gamma_closedTime".to_string(),
            }),
            900_000,
            2_000,
            None,
            1,
        )
        .expect("late close");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    for record in records.iter().filter(|record| {
        !matches!(
            record.payload,
            polyweather_collector::journal::EventPayload::SessionEnd(_)
        )
    }) {
        engine.process(record).expect("replay record");
    }

    let view = engine
        .snapshot("late-token")
        .expect("book must survive a close that was not yet observed");
    assert!(
        view.ready,
        "a close observed at 900_000 must not invalidate the book at exchange time 2_000"
    );
    assert!(
        !engine.lifecycle().contains_key("c-late"),
        "the close is deferred, not applied before it was observed"
    );
    engine.finish(900_000).expect("finish deferred replay");
    assert!(
        engine.lifecycle().contains_key("c-late"),
        "the deferred close must become visible at its observation time"
    );
    assert!(
        engine.snapshot("late-token").is_none(),
        "once the close is observed, the book must leave the usable state"
    );
}

/// The same violation for settlement: an exact settlement observed late must
/// not be replayed into the past.
#[test]
fn a_late_observed_settlement_is_not_replayed_into_the_past() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("late-settlement.jsonl");
    let mut writer = JournalWriter::create(&path, "late-settlement-session").expect("writer");
    let epoch = MembershipJournal::new("late-settlement-session", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-settle", "settle-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(book("settle-token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Settlement(polyweather_collector::model::SettlementEvent {
                condition_id: "c-settle".to_string(),
                winning_token_id: "settle-token".to_string(),
                resolved_at_ms: 2_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            900_000,
            2_000,
            None,
            1,
        )
        .expect("late settlement");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    for record in records.iter().filter(|record| {
        !matches!(
            record.payload,
            polyweather_collector::journal::EventPayload::SessionEnd(_)
        )
    }) {
        engine.process(record).expect("replay record");
    }

    assert!(
        engine.settlements().is_empty(),
        "a settlement observed at 900_000 must not be applied at exchange time 2_000"
    );
    engine.finish(900_000).expect("finish deferred replay");
    assert_eq!(
        engine.settlements().len(),
        1,
        "the deferred settlement must be applied when it becomes observable"
    );
    assert!(
        engine.snapshot("settle-token").is_none(),
        "a deferred settlement must invalidate the book at knowledge time"
    );
}

#[test]
fn replay_report_exposes_dedup_and_future_observation_counters() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("replay-summary.jsonl");
    let mut writer = JournalWriter::create(&path, "replay-summary").expect("writer");
    writer
        .append(
            EventPayload::Heartbeat(polyweather_collector::model::Heartbeat {
                received_at_ms: 1_000,
                registered_tokens: 1,
                ready_tokens: 1,
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("heartbeat");
    writer.finish("test").expect("finish");

    let output = Command::new(env!("CARGO_BIN_EXE_polyweather-collector"))
        .args([
            "replay",
            "--events",
            path.to_str().expect("path"),
            "--clock",
            "receive",
        ])
        .output()
        .expect("run replay");
    assert!(
        output.status.success(),
        "replay failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report: serde_json::Value = serde_json::from_slice(&output.stdout).expect("replay JSON");
    let summary = report.get("summary").expect("summary object");
    assert_eq!(
        summary.get("duplicate_public_trades"),
        Some(&json!(0)),
        "the replay summary must expose the dedup counter: {summary}"
    );
    assert_eq!(
        summary.get("future_observed_events"),
        Some(&json!(0)),
        "the replay summary must expose the future-observation counter: {summary}"
    );
}

#[test]
fn latency_delays_the_first_fill_until_the_order_has_arrived() {
    // A maker order is only live at the venue after created_at_ms + latency_ms.
    // To make latency the ONLY gate, the order must sit at a price with no
    // visible queue ahead, so an early print would otherwise fill immediately.
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    // Bids 0.40/0.39, asks 0.45/0.46. A buy at 0.38 has no visible quantity at
    // its own price, so use a book with a single bid below the order.
    let flat = BookSnapshot {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_000,
        sequence: Some(1),
        hash: Some("hash-1000".to_string()),
        bids: vec![Level {
            price: d("0.30"),
            size: d("5"),
        }],
        asks: vec![Level {
            price: d("0.90"),
            size: d("5"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    };
    sim.apply_snapshot(&flat, 1_000, 1, 1_000).expect("book");
    // Buy at 0.38: no bid shares the order's price, so queue_ahead == 0.
    sim.submit_order(OrderIntent {
        order_id: "o-latency".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Buy,
        price: d("0.38"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 500,
        cancel_at_ms: None,
    })
    .expect("order accepted");

    // Arrival is 1_010 + 500 = 1_510. This print at 1_100 predates it and would
    // fill immediately if latency were ignored.
    let early = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_100,
        price: d("0.38"),
        size: d("5"),
        side: Side::Sell,
        trade_id: Some("early".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    assert!(
        sim.on_public_trade(&early, 1_100)
            .expect("early trade")
            .is_empty(),
        "a print before the order arrives must not fill"
    );
    assert_eq!(sim.inventory("yes-token"), Decimal::ZERO);

    // The public API can be called directly with a local observation that
    // predates the order's arrival even when the exchange timestamp is later.
    // It must not fill: both clocks are necessary conditions for delivery.
    let skew = PublicTrade {
        exchange_ts_ms: 1_600,
        trade_id: Some("skew".to_string()),
        ..early.clone()
    };
    assert!(
        sim.on_public_trade(&skew, 1_400)
            .expect("clock-skew trade")
            .is_empty(),
        "a trade observed before local arrival must not fill"
    );

    // The same print after arrival must fill, proving latency was the only gate.
    let late = PublicTrade {
        exchange_ts_ms: 1_600,
        trade_id: Some("late".to_string()),
        ..early
    };
    let fills = sim.on_public_trade(&late, 1_600).expect("late trade");
    assert_eq!(fills.len(), 1, "a print after arrival must fill");
    assert!(!fills[0].own_fill_exact);
    assert!(sim.inventory("yes-token") > Decimal::ZERO);
}

#[test]
fn queue_ahead_counts_only_the_buy_orders_price_level() {
    // Better-priced bids have exchange priority, but a trade print at the
    // order's price does not consume them. Counting them as queue ahead at the
    // order price makes the conservative model systematically underfill.
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    let book = BookSnapshot {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_000,
        sequence: Some(1),
        hash: Some("queue-level-buy".to_string()),
        bids: vec![
            Level {
                price: d("0.40"),
                size: d("100"),
            },
            Level {
                price: d("0.38"),
                size: d("2"),
            },
        ],
        asks: vec![Level {
            price: d("0.45"),
            size: d("100"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    };
    sim.apply_snapshot(&book, 1_000, 1, 1).expect("book");
    sim.submit_order(OrderIntent {
        order_id: "buy-queue-level".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Buy,
        price: d("0.38"),
        size: d("10"),
        created_at_ms: 1_000,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order accepted");

    let trade = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_100,
        price: d("0.38"),
        size: d("5"),
        side: Side::Sell,
        trade_id: Some("trade-at-order-level".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    let fills = sim.on_public_trade(&trade, 1_100).expect("trade");
    assert_eq!(
        fills.len(),
        1,
        "the trade should exhaust the 0.38 queue and fill"
    );
    assert_eq!(fills[0].size, d("3"));
    assert_eq!(fills[0].queue_ahead_consumed, d("2"));
}

#[test]
fn queue_ahead_counts_only_the_sell_orders_price_level() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    let book = BookSnapshot {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_000,
        sequence: Some(1),
        hash: Some("queue-level-sell".to_string()),
        bids: vec![Level {
            price: d("0.40"),
            size: d("100"),
        }],
        asks: vec![
            Level {
                price: d("0.45"),
                size: d("100"),
            },
            Level {
                price: d("0.46"),
                size: d("2"),
            },
        ],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    };
    sim.apply_snapshot(&book, 1_000, 1, 1).expect("book");
    sim.submit_order(OrderIntent {
        order_id: "sell-queue-level".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Sell,
        price: d("0.46"),
        size: d("10"),
        created_at_ms: 1_000,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order accepted");

    let trade = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_100,
        price: d("0.46"),
        size: d("5"),
        side: Side::Buy,
        trade_id: Some("trade-at-sell-level".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    let fills = sim.on_public_trade(&trade, 1_100).expect("trade");
    assert_eq!(
        fills.len(),
        1,
        "the trade should exhaust the 0.46 queue and fill"
    );
    assert_eq!(fills[0].size, d("3"));
    assert_eq!(fills[0].queue_ahead_consumed, d("2"));
}

#[test]
fn queue_participation_must_be_a_probability() {
    let error = simulate_records_with_queue_model(
        SimulationSpec {
            records: &[],
            token_id: "unused-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1.1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        "public_l2_touch_conservative_v1",
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("a participation above one must not create fills larger than the public trade");
    assert!(
        error.to_string().contains("participation"),
        "the error must identify the queue model input: {error}"
    );

    let error = simulate_records_with_queue_model(
        SimulationSpec {
            records: &[],
            token_id: "unused-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("-0.1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        "public_l2_touch_conservative_v1",
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("negative participation is not a valid queue model");
    assert!(error.to_string().contains("participation"));
}

#[test]
fn execution_replay_fails_instead_of_ignoring_an_invalid_book_delta() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("invalid-delta.jsonl");
    let session = "invalid-delta";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c1", "yes-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("yes-token", 1_000, Some(1))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::BookDelta(BookDelta {
                token_id: "yes-token".to_string(),
                exchange_ts_ms: 1_100,
                sequence: Some(2),
                hash: None,
                best_bid: None,
                best_ask: None,
                changes: vec![LevelChange {
                    price: d("1.01"),
                    size: d("1"),
                    side: Side::Buy,
                }],
            }),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("invalid delta");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");

    let error = simulate_records_with_queue_model(
        SimulationSpec {
            records: &records,
            token_id: "yes-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        "public_l2_touch_conservative_v1",
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("an invalid delta must fail the execution replay");
    assert!(
        error.to_string().contains("price"),
        "the execution error must identify the invalid level: {error}"
    );
}

#[test]
fn execution_replay_fails_instead_of_ignoring_an_invalid_tick_change() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("invalid-tick.jsonl");
    let session = "invalid-tick";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let epoch = MembershipJournal::new(session, 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c1", "yes-token")],
        )
        .expect("membership")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("yes-token", 1_000, Some(1))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::TickSizeChange(TickSizeChange {
                token_id: "yes-token".to_string(),
                exchange_ts_ms: 1_100,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("1.01"),
            }),
            1_100,
            1_100,
            Some(0),
            1,
        )
        .expect("invalid tick");
    writer.finish("test").expect("finish");
    let records = read_journal(&path).expect("read");

    let error = simulate_records_with_queue_model(
        SimulationSpec {
            records: &records,
            token_id: "yes-token",
            side: Side::Buy,
            price: d("0.40"),
            size: d("5"),
            participation: d("1"),
            latency_ms: 0,
            entry_at_ms: None,
        },
        "public_l2_touch_conservative_v1",
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("an invalid tick change must fail the execution replay");
    assert!(
        error.to_string().contains("tick"),
        "the execution error must identify the invalid tick: {error}"
    );
    let replay_error = replay_records(
        ReplayClock::Receive,
        &records,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("invalid tick changes must also fail the event-time replay");
    assert!(
        replay_error.to_string().contains("tick"),
        "the replay error must identify the invalid tick: {replay_error}"
    );
}

#[test]
fn replace_moves_a_resting_order_and_recomputes_queue_position() {
    // cancel/replace is core MM behaviour: the strategy reprices a resting
    // order. A replace that kept the old queue position at a new price would
    // invent queue priority the venue never grants, so the visible queue ahead
    // must be recomputed at the new price.
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    sim.apply_snapshot(&snapshot("yes-token", 1_000, Some(1)), 1_000, 1, 1_000)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "o-replace".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order accepted");

    // Reprice down to 0.39. A buy's queue ahead is only the visible size at its
    // own price: 0.39 (7). The better-priced 0.40 bid has exchange priority but
    // does not consume the 0.39 queue. At the original 0.40 the queue was 5, so
    // the replace must raise it to 7; inheriting 5 would invent priority.
    sim.replace_order("o-replace", d("0.39"), d("10"), 1_020)
        .expect("replace accepted");

    // A size-7 print must NOT fill: it is fully absorbed by the recomputed
    // queue of 7. If the replace had inherited the old queue of 5, this print
    // would leave 2 available and produce a fill, so this assertion is what
    // distinguishes recomputed from inherited queue position.
    let inherited_probe = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_025,
        price: d("0.39"),
        size: d("7"),
        side: Side::Sell,
        trade_id: Some("inherited-probe".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    assert!(
        sim.on_public_trade(&inherited_probe, 1_025)
            .expect("inherited probe")
            .is_empty(),
        "an inherited queue of 5 would have filled here; the queue must be 7"
    );

    // The queue is now empty, so a further print fills at the replaced price.
    let probe = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_030,
        price: d("0.39"),
        size: d("5"),
        side: Side::Sell,
        trade_id: Some("probe".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    let fills = sim.on_public_trade(&probe, 1_030).expect("probe");
    assert_eq!(
        fills.len(),
        1,
        "after the queue drains the replaced order fills"
    );
    assert_eq!(
        fills[0].price,
        d("0.39"),
        "fill must use the replaced price"
    );
    assert!(!fills[0].own_fill_exact);
}

#[test]
fn replace_rejects_a_marketable_new_price_instead_of_filling_as_a_taker() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    sim.apply_snapshot(&snapshot("yes-token", 1_000, Some(1)), 1_000, 1, 1_000)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "o-cross".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order accepted");

    // Best ask is 0.45; repricing a buy to 0.45 would cross it.
    let error = sim
        .replace_order("o-cross", d("0.45"), d("10"), 1_020)
        .expect_err("a marketable replace must be rejected");
    let message = error.to_string();
    assert!(
        message.contains("cross") || message.contains("marketable"),
        "unexpected error: {message}"
    );
}

#[test]
fn replace_of_an_unknown_order_is_an_error_not_a_silent_no_op() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    sim.apply_snapshot(&snapshot("yes-token", 1_000, Some(1)), 1_000, 1, 1_000)
        .expect("book");

    let error = sim
        .replace_order("does-not-exist", d("0.39"), d("10"), 1_020)
        .expect_err("replacing an unknown order must fail");
    assert!(
        error.to_string().contains("unknown order"),
        "unexpected error: {error}"
    );
}

#[test]
fn replace_preserves_filled_quantity_and_cannot_resurrect_a_filled_order() {
    // A replace must not silently discard already-filled size, and a fully
    // filled order has nothing left to replace.
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c1", "yes-token"));
    let flat = BookSnapshot {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_000,
        sequence: Some(1),
        hash: Some("hash-1000".to_string()),
        bids: vec![Level {
            price: d("0.30"),
            size: d("5"),
        }],
        asks: vec![Level {
            price: d("0.90"),
            size: d("5"),
        }],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        market: None,
        neg_risk: None,
        version: None,
        last_trade_price: None,
    };
    sim.apply_snapshot(&flat, 1_000, 1, 1_000).expect("book");
    sim.submit_order(OrderIntent {
        order_id: "o-partial".to_string(),
        condition_id: "c1".to_string(),
        token_id: "yes-token".to_string(),
        side: Side::Buy,
        price: d("0.38"),
        size: d("10"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order accepted");

    // Fill 4 of 10.
    let trade = PublicTrade {
        token_id: "yes-token".to_string(),
        exchange_ts_ms: 1_020,
        price: d("0.38"),
        size: d("4"),
        side: Side::Sell,
        trade_id: Some("t1".to_string()),
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    let fills = sim.on_public_trade(&trade, 1_020).expect("trade");
    assert_eq!(fills.len(), 1);
    assert_eq!(sim.inventory("yes-token"), d("4"));

    // Replace to a new total size of 10; the already-filled 4 must be retained,
    // so at most 6 remains.
    sim.replace_order("o-partial", d("0.38"), d("10"), 1_030)
        .expect("replace accepted");
    let after = PublicTrade {
        exchange_ts_ms: 1_040,
        size: d("10"),
        trade_id: Some("t2".to_string()),
        ..trade
    };
    let more = sim.on_public_trade(&after, 1_040).expect("trade 2");
    assert_eq!(more.len(), 1);
    assert_eq!(
        more[0].size,
        d("6"),
        "replace must not resurrect already-filled size"
    );
    assert_eq!(sim.inventory("yes-token"), d("10"));
}

/// An exact settlement terminates the condition just as a lifecycle close
/// does. Once it has been observed, the condition's books are no longer
/// tradable and its legs leave replay scope, so later book traffic for them
/// must be counted out of scope rather than silently replayed. Before the
/// fix the settlement arm applied only the point-in-time guard and pushed the
/// settlement, leaving every book ready and every token in scope for the rest
/// of the session.
#[test]
fn a_settlement_invalidates_its_condition_books_and_drops_replay_scope() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("settlement-invalidate.jsonl");
    let mut writer = JournalWriter::create(&path, "settlement-invalidate-session").expect("writer");
    let epoch = MembershipJournal::new("settlement-invalidate-session", 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-settle", "settle-token")],
        )
        .expect("epoch")
        .expect("new");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership");
    for token in ["settle-token", "settle-token-no"] {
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
    // Observed at the same instant it resolved, so the point-in-time guard
    // does not short-circuit it under either clock.
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "c-settle".to_string(),
                winning_token_id: "settle-token".to_string(),
                resolved_at_ms: 2_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("settlement");
    // Post-settlement book traffic must land outside replay scope.
    writer
        .append(
            EventPayload::BookSnapshot(book("settle-token", 3_000)),
            3_000,
            3_000,
            Some(0),
            1,
        )
        .expect("post-settlement snapshot");
    writer
        .append(
            EventPayload::BookDelta(delta("settle-token", 3_100, Some(3_100))),
            3_100,
            3_100,
            Some(0),
            1,
        )
        .expect("post-settlement delta");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert_eq!(engine.settlements().len(), 1);
    // `ReplayEngine::snapshot` only surfaces ready books, so an invalidated
    // book is observable as `None`. Asserting `!view.ready` on an
    // `expect`-ed view is unsatisfiable by construction.
    for token in ["settle-token", "settle-token-no"] {
        assert!(
            engine.snapshot(token).is_none(),
            "a settlement must invalidate the book for {token}; a ready book would still be visible"
        );
    }
    assert_eq!(
        engine.summary().ready_tokens,
        0,
        "no settled leg may remain ready after its condition settles"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        2,
        "post-settlement snapshot and delta must both be out of scope"
    );
}

fn append_replay_membership(
    writer: &mut JournalWriter,
    session_id: &str,
    condition_id: &str,
    token_id: &str,
) {
    let epoch = MembershipJournal::new(session_id, 100)
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market(condition_id, token_id)],
        )
        .expect("membership epoch")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
}

#[test]
fn a_lifecycle_close_removes_all_condition_tokens_from_receive_scope() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("lifecycle-close-receive-scope.jsonl");
    let session = "lifecycle-close-receive-scope";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-close", "close-token");

    for token in ["close-token", "close-token-no"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 1_000)),
                1_000,
                1_000,
                Some(0),
                1,
            )
            .expect("initial snapshot");
    }
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-close".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 2_000,
                source: "gamma_closedTime".to_string(),
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("lifecycle close");
    for token in ["close-token", "close-token-no"] {
        writer
            .append(
                EventPayload::BookSnapshot(book(token, 3_000)),
                3_000,
                3_000,
                Some(0),
                1,
            )
            .expect("post-close snapshot");
    }
    writer
        .append(
            EventPayload::BookDelta(delta("close-token", 3_100, Some(3_001))),
            3_100,
            3_100,
            Some(0),
            1,
        )
        .expect("post-close delta");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert_eq!(
        engine.lifecycle().get("c-close").map(|event| event.state),
        Some(LifecycleState::Closed)
    );
    for token in ["close-token", "close-token-no"] {
        assert!(
            engine.snapshot(token).is_none(),
            "a lifecycle close must keep {token} out of replay scope so post-close book traffic cannot re-ready it"
        );
    }
    assert_eq!(
        engine.summary().out_of_scope_events,
        3,
        "both post-close snapshots and the post-close delta must be out of scope"
    );
}

#[test]
fn exchange_clock_rejects_post_close_book_events_for_terminal_tokens() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("lifecycle-close-exchange-scope.jsonl");
    let session = "lifecycle-close-exchange-scope";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-exchange", "exchange-token");

    writer
        .append(
            EventPayload::BookSnapshot(book("exchange-token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-exchange".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 2_000,
                source: "gamma_closedTime".to_string(),
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("lifecycle close");
    writer
        .append(
            EventPayload::BookSnapshot(book("exchange-token", 3_000)),
            3_000,
            3_000,
            Some(0),
            1,
        )
        .expect("post-close snapshot");
    writer
        .append(
            EventPayload::BookDelta(delta("exchange-token", 3_100, Some(3_001))),
            3_100,
            3_100,
            Some(0),
            1,
        )
        .expect("post-close delta");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert!(
        engine.snapshot("exchange-token").is_none(),
        "exchange replay must reject post-close book traffic for a terminal condition"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        2,
        "post-close snapshot and delta must both be out of exchange scope"
    );
}

#[test]
fn a_lifecycle_close_invalidates_the_same_timestamp_exchange_scope_cache() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("lifecycle-cache-exchange-scope.jsonl");
    let session = "lifecycle-cache-exchange-scope";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-cache", "cache-token");

    // Warm the exchange scope cache at 1_000 before the terminal transition.
    writer
        .append(
            EventPayload::BookSnapshot(book("cache-token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-cache".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_000,
                source: "gamma_closedTime".to_string(),
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("lifecycle close");
    // Same exchange-ms key as the warmed cache, but a newer sequence that
    // would repair the invalidated book if the stale cached token set admitted
    // it.
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("cache-token", 1_000, Some(1_001))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("post-close snapshot");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert!(
        engine.snapshot("cache-token").is_none(),
        "a lifecycle close must invalidate the same-timestamp exchange scope cache"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        1,
        "the stale cache must not admit a post-close snapshot at the terminal timestamp"
    );
}

#[test]
fn a_settlement_invalidates_the_same_timestamp_exchange_scope_cache() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("settlement-cache-exchange-scope.jsonl");
    let session = "settlement-cache-exchange-scope";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-settle-cache", "settle-cache-token");

    writer
        .append(
            EventPayload::BookSnapshot(book("settle-cache-token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "c-settle-cache".to_string(),
                winning_token_id: "settle-cache-token".to_string(),
                resolved_at_ms: 1_000,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("settlement");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("settle-cache-token", 1_000, Some(1_001))),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("post-settlement snapshot");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert_eq!(engine.settlements().len(), 1);
    assert!(
        engine.snapshot("settle-cache-token").is_none(),
        "a settlement must invalidate the same-timestamp exchange scope cache"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        1,
        "the stale cache must not admit a post-settlement snapshot at the terminal timestamp"
    );
}

#[test]
fn point_in_time_guard_keeps_a_late_observed_close_out_of_earlier_exchange_scope() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("late-close-exchange-scope.jsonl");
    let session = "late-close-exchange-scope";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-guard", "guard-token");

    writer
        .append(
            EventPayload::BookSnapshot(book("guard-token", 1_000)),
            1_000,
            1_000,
            Some(0),
            1,
        )
        .expect("initial snapshot");
    // The exchange timestamp says 1_000, but the collector did not observe the
    // close until 2_000. A decision at exchange time 1_000 must not know it.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-guard".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_000,
                source: "gamma_closedTime".to_string(),
            }),
            2_000,
            1_000,
            None,
            1,
        )
        .expect("late lifecycle close");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("guard-token", 1_000, Some(1_001))),
            2_000,
            1_000,
            Some(0),
            1,
        )
        .expect("book at the earlier exchange time");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    let split = records
        .iter()
        .position(|record| record.received_at_ms >= 2_000)
        .expect("observation boundary");
    for record in &records[..split] {
        engine
            .process(record)
            .expect("replay record before observation");
    }

    assert_eq!(
        engine.summary().future_observed_events,
        0,
        "the late close has not been processed yet"
    );
    assert!(
        !engine.lifecycle().contains_key("c-guard"),
        "a close observed later must not be applied retroactively"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        0,
        "the token must remain in scope for decisions before the close was observed"
    );
    assert!(
        engine.snapshot("guard-token").is_some(),
        "a late-observed close must not invalidate the book at the earlier exchange time"
    );

    for record in &records[split..] {
        engine
            .process(record)
            .expect("replay record at observation time");
    }
    assert_eq!(
        engine.summary().future_observed_events,
        1,
        "the late-observed close must be counted and deferred"
    );
    assert!(
        engine.lifecycle().contains_key("c-guard"),
        "the close must become visible at its receive time, not be dropped"
    );
    assert!(
        engine.snapshot("guard-token").is_none(),
        "after the observation time, the closed book must not remain usable"
    );
    assert_eq!(
        engine.summary().out_of_scope_events,
        1,
        "the post-close snapshot must be out of scope once the close is known"
    );
}

#[test]
fn a_small_owner_timestamp_lag_does_not_block_a_repair_snapshot() {
    let mut cache = BookCache::new(8);
    cache.register("lag-token", 1, 1, Some(d("0.01")), Some(d("5")), None);
    cache
        .apply_snapshot(&snapshot("lag-token", 2_000, None), 2_000, 1, 1)
        .expect("initial snapshot");
    cache
        .invalidate("lag-token", "disconnected")
        .expect("invalidate");

    // The REST book's last-update timestamp trails the last websocket delta by
    // 10ms. This is a timestamp lag, not stale content: a full-depth snapshot
    // from the owning shard must be able to repair the book.
    let mut repaired = snapshot("lag-token", 1_990, None);
    repaired.bids = vec![Level {
        price: d("0.41"),
        size: d("4"),
    }];
    let result = cache
        .apply_snapshot(&repaired, 2_100, 1, 1)
        .expect("repair snapshot");
    assert!(result.applied, "got {:?}", result.reason);
    let view = cache.snapshot("lag-token").expect("view");
    assert!(view.ready);
    assert!(!view.repair_required);
    assert_eq!(view.best_bid, Some(d("0.41")));
}

#[test]
fn deferred_terminal_events_respect_same_receive_time_sequence_order() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("deferred-sequence.jsonl");
    let session = "deferred-sequence";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-seq", "seq-token");
    writer
        .append(
            EventPayload::BookSnapshot(book("seq-token", 900)),
            900,
            900,
            Some(0),
            1,
        )
        .expect("snapshot");

    // Appended first (sequence 3), received at 2_000, exchange 2_500.
    let mut update = delta("seq-token", 2_500, Some(2_500));
    update.changes[0].size = d("4");
    writer
        .append(EventPayload::BookDelta(update), 2_500, 2_500, Some(0), 1)
        .expect("delta");

    // Appended second (higher sequence 4), received at the same instant, but
    // with an earlier exchange time, so exchange order visits it first.
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-seq".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_000,
                source: "gamma_closedTime".to_string(),
            }),
            2_000,
            1_000,
            None,
            1,
        )
        .expect("late close");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Exchange);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert_eq!(
        engine.summary().out_of_scope_events,
        0,
        "the delta was received before the close at the same knowledge time and must remain in scope"
    );
    assert!(
        engine.lifecycle().contains_key("c-seq"),
        "the close is applied once its sequence position is reached"
    );
    assert!(engine.snapshot("seq-token").is_none());
}

#[test]
fn metadata_only_conditions_cannot_create_replay_lifecycle_or_settlement() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("metadata-only.jsonl");
    let session = "metadata-only";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-admitted", "admitted-token");

    writer
        .append(
            EventPayload::MarketMetadata(market("c-phantom", "phantom-token")),
            500,
            500,
            None,
            1,
        )
        .expect("metadata-only market");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-phantom".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 1_000,
                source: "test".to_string(),
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("phantom close");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "c-phantom".to_string(),
                winning_token_id: "phantom-token".to_string(),
                resolved_at_ms: 1_100,
                source: "test".to_string(),
            }),
            1_100,
            1_100,
            None,
            1,
        )
        .expect("phantom settlement");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    assert!(!engine.lifecycle().contains_key("c-phantom"));
    assert!(engine.settlements().is_empty());
    assert!(engine.snapshot("phantom-token").is_none());
    assert_eq!(
        engine.summary().out_of_scope_events,
        2,
        "the phantom lifecycle and settlement are both out of scope"
    );
}

#[test]
fn an_active_lifecycle_reopens_an_admitted_condition_for_receive_clock_replay() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("lifecycle-reopen.jsonl");
    let session = "lifecycle-reopen";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-reopen", "reopen-token");
    writer
        .append(
            EventPayload::BookSnapshot(book("reopen-token", 900)),
            900,
            900,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-reopen".to_string(),
                state: LifecycleState::Inactive,
                exchange_ts_ms: 1_000,
                source: "test".to_string(),
            }),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("inactive");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "c-reopen".to_string(),
                state: LifecycleState::Active,
                exchange_ts_ms: 2_000,
                source: "test".to_string(),
            }),
            2_000,
            2_000,
            None,
            1,
        )
        .expect("active again");
    writer
        .append(
            EventPayload::BookSnapshot(book("reopen-token", 2_100)),
            2_100,
            2_100,
            Some(0),
            1,
        )
        .expect("post-reopen snapshot");
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("records");
    let mut engine = ReplayEngine::new(ReplayClock::Receive);
    for record in &records {
        engine.process(record).expect("replay record");
    }

    let view = engine
        .snapshot("reopen-token")
        .expect("an active lifecycle must put the condition back in scope");
    assert!(view.ready);
    assert!(engine.summary().out_of_scope_events <= 1);
}

#[test]
fn token_filtered_replay_keeps_trade_sweep_boundaries_for_ambiguous_dedup() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("filtered-sweeps.jsonl");
    let session = "filtered-sweeps";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    append_replay_membership(&mut writer, session, "c-sweep", "sweep-token");

    let trade = PublicTrade {
        token_id: "sweep-token".to_string(),
        exchange_ts_ms: 1_000,
        price: d("0.45"),
        size: d("5"),
        side: Side::Buy,
        trade_id: None,
        source: polyweather_collector::model::PublicTradeSource::DataApi,
    };
    writer
        .append(
            EventPayload::PublicTrade(trade.clone()),
            1_000,
            1_000,
            None,
            1,
        )
        .expect("sweep1 trade");
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 900,
                ended_at_ms: 1_100,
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
            1_100,
            1_100,
            None,
            1,
        )
        .expect("sweep1");
    // The overlapping next sweep returns the same ambiguous row. The writer's
    // per-payload high-water mark would suppress it; a filtered replay must
    // retain the sweep boundary to make the same decision.
    writer
        .append(EventPayload::PublicTrade(trade), 2_000, 2_000, None, 1)
        .expect("sweep2 duplicate");
    writer
        .append(
            EventPayload::TradeSweep(TradeSweepEvent {
                started_at_ms: 1_900,
                ended_at_ms: 2_100,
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
            2_100,
            2_100,
            None,
            1,
        )
        .expect("sweep2");
    writer.finish("test").expect("finish");

    let (engine, _) = replay_journal_path_for_tokens(
        ReplayClock::Receive,
        &path,
        &["sweep-token".to_string()],
        100,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("filtered replay");
    assert_eq!(
        engine.trades().len(),
        1,
        "a duplicate ambiguous row in an overlapping sweep must be suppressed"
    );
    assert_eq!(engine.summary().duplicate_public_trades, 1);
}

#[test]
fn a_sequence_gap_cannot_be_repaired_by_an_older_sequence_snapshot() {
    let mut cache = BookCache::new(8);
    cache.register(
        "sequence-repair-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("sequence-repair-token", 1_000, Some(10)),
            1_000,
            0,
            1,
        )
        .expect("initial snapshot");
    let gap = cache
        .apply_delta(
            &delta("sequence-repair-token", 1_013, Some(13)),
            1_013,
            0,
            1,
        )
        .expect("sequence gap");
    assert!(gap.gap.is_some());

    let stale_repair = cache
        .apply_snapshot(
            &snapshot("sequence-repair-token", 1_010, Some(10)),
            1_020,
            0,
            1,
        )
        .expect("stale repair attempt");
    assert!(
        !stale_repair.applied,
        "a snapshot at an already-applied sequence cannot fill sequences 11..=13"
    );
    let view = cache.snapshot("sequence-repair-token").expect("view");
    assert!(
        view.repair_required,
        "the cached book must remain execution-blocked until a later sequence snapshot arrives"
    );

    let repaired = cache
        .apply_snapshot(
            &snapshot("sequence-repair-token", 1_014, Some(14)),
            1_030,
            0,
            1,
        )
        .expect("sequence repair");
    assert!(repaired.applied);
    assert!(
        !cache
            .snapshot("sequence-repair-token")
            .expect("view")
            .repair_required
    );
}

#[test]
fn a_generation_change_cannot_be_repaired_by_an_older_sequence_snapshot() {
    let mut cache = BookCache::new(8);
    cache.register(
        "generation-repair-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("generation-repair-token", 1_000, Some(10)),
            1_000,
            0,
            1,
        )
        .expect("initial snapshot");
    let gap = cache
        .apply_delta(
            &delta("generation-repair-token", 1_020, Some(20)),
            1_020,
            0,
            2,
        )
        .expect("generation gap");
    assert!(gap.gap.is_some());
    let stale = cache
        .apply_snapshot(
            &snapshot("generation-repair-token", 1_012, Some(12)),
            1_030,
            0,
            2,
        )
        .expect("stale generation repair");
    assert!(
        !stale.applied,
        "a generation change must not accept a snapshot behind its observed sequence"
    );
    assert!(
        cache
            .snapshot("generation-repair-token")
            .expect("view")
            .repair_required
    );
    let repaired = cache
        .apply_snapshot(
            &snapshot("generation-repair-token", 1_021, Some(20)),
            1_040,
            0,
            2,
        )
        .expect("generation repair");
    assert!(repaired.applied);
}

#[test]
fn a_delta_before_snapshot_is_rechecked_after_the_snapshot() {
    let mut cache = BookCache::new(8);
    cache.register(
        "pre-snapshot-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    let gap = cache
        .apply_delta(&delta("pre-snapshot-token", 1_020, Some(20)), 1_020, 0, 1)
        .expect("delta before snapshot");
    assert!(gap.gap.is_some());
    let result = cache
        .apply_snapshot(
            &snapshot("pre-snapshot-token", 1_012, Some(12)),
            1_030,
            0,
            1,
        )
        .expect("snapshot then queued delta");
    assert!(
        result.gap.is_some(),
        "replaying the queued delta after the snapshot must expose the missing 13..=19 sequences"
    );
    assert!(
        cache
            .snapshot("pre-snapshot-token")
            .expect("view")
            .repair_required,
        "the final book must remain blocked until a sequence-complete snapshot arrives"
    );
    let repaired = cache
        .apply_snapshot(
            &snapshot("pre-snapshot-token", 1_020, Some(20)),
            1_040,
            0,
            1,
        )
        .expect("pre-snapshot repair");
    assert!(repaired.applied);
}

#[test]
fn future_feed_timestamps_are_rejected_before_they_can_move_the_book_clock() {
    let mut cache = BookCache::new(8);
    cache.register("future-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    let error = cache
        .apply_snapshot(&snapshot("future-token", 9_000, Some(1)), 1_000, 0, 1)
        .expect_err("future snapshot must fail closed");
    assert!(error.to_string().contains("exceeds local receipt"));

    let error = cache
        .apply_delta(&delta("future-token", 9_000, Some(2)), 1_000, 0, 1)
        .expect_err("future delta must fail closed");
    assert!(error.to_string().contains("exceeds local receipt"));

    let error = cache
        .apply_tick_size_change(
            &TickSizeChange {
                token_id: "future-token".to_string(),
                exchange_ts_ms: 9_000,
                old_tick_size: Some(d("0.01")),
                new_tick_size: d("0.001"),
            },
            1_000,
            0,
            1,
        )
        .expect_err("future tick change must fail closed");
    assert!(error.to_string().contains("exceeds local receipt"));
}

#[test]
fn invalid_journal_metadata_fails_membership_before_mutation() {
    let mut journal = MembershipJournal::new("metadata-validation", 100);
    let mut bad_tick = market("bad-tick", "bad-tick-token");
    bad_tick.tick_size = Some(d("1.5"));
    let error = journal
        .append(110, None, None, MembershipReason::Startup, vec![bad_tick])
        .expect_err("invalid tick in a journal epoch must fail closed");
    assert!(error.to_string().contains("tick size"), "{error}");
    assert!(
        journal.epochs().is_empty(),
        "a rejected epoch must not mutate membership state"
    );

    let mut bad_fee = market("bad-fee", "bad-fee-token");
    bad_fee.fee_schedule = Some(FeeSchedule {
        rate: d("-0.01"),
        exponent: 1,
        taker_only: true,
        rebate_rate: None,
        fees_enabled: true,
        source: "gamma".to_string(),
    });
    let error = journal
        .append(120, None, None, MembershipReason::Startup, vec![bad_fee])
        .expect_err("invalid fee in a journal epoch must fail closed");
    assert!(error.to_string().contains("fee rate"), "{error}");
}

#[test]
fn a_rejected_membership_epoch_does_not_poison_later_valid_state() {
    let mut source = MembershipJournal::new("membership-atomicity", 100);
    let first = source
        .append(
            110,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-one", "token-one")],
        )
        .expect("first epoch")
        .expect("new market");
    let second = source
        .append(
            120,
            None,
            None,
            MembershipReason::CatalogNew,
            vec![market("condition-two", "token-two")],
        )
        .expect("second epoch")
        .expect("new market");

    let mut mixed = second.clone();
    mixed.markets.push(first.markets[0].clone());

    let mut replay = MembershipJournal::new("membership-atomicity", 100);
    replay.apply_epoch(&first).expect("valid first epoch");
    let error = replay
        .apply_epoch(&mixed)
        .expect_err("an epoch must contain exactly the newly changed markets");
    assert!(error.to_string().contains("inconsistent"), "{error}");
    replay
        .apply_epoch(&second)
        .expect("a rejected epoch must not mutate later market state");
    assert_eq!(
        replay.conditions_at(120),
        vec!["condition-one".to_string(), "condition-two".to_string()]
    );
}

#[test]
fn portfolio_execution_rejects_a_settlement_timestamp_ahead_of_its_receipt() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("future-settlement-execution.jsonl");
    let session = "future-settlement-execution";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let mut membership = MembershipJournal::new(session, 100);
    let epoch = membership
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-future", "token-future")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token-future", 110, Some(1))),
            110,
            110,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Settlement(SettlementEvent {
                condition_id: "condition-future".to_string(),
                winning_token_id: "token-future".to_string(),
                resolved_at_ms: 900,
                source: "gamma_closedTime_uma_resolved".to_string(),
            }),
            200,
            900,
            None,
            1,
        )
        .expect("future settlement");
    writer.finish("test").expect("finish");

    let orders = [polyweather_collector::execution::SimulationOrderSpec {
        order_id: "future-settlement-order".to_string(),
        token_id: "token-future".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        cancel_at_ms: None,
        replace_at_ms: None,
        replace_price: None,
        replace_size: None,
    }];
    let error = polyweather_collector::execution::simulate_journal_path_orders(
        &path,
        &orders,
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("execution cannot observe a terminal before its local receipt");
    assert!(error.to_string().contains("future settlement"), "{error}");
}

#[test]
fn portfolio_execution_rejects_a_lifecycle_timestamp_ahead_of_its_receipt() {
    let dir = tempdir().expect("temp dir");
    let path = dir.path().join("future-lifecycle-execution.jsonl");
    let session = "future-lifecycle-execution";
    let mut writer = JournalWriter::create(&path, session).expect("writer");
    let mut membership = MembershipJournal::new(session, 100);
    let epoch = membership
        .append(
            100,
            None,
            None,
            MembershipReason::Startup,
            vec![market("condition-future", "token-future")],
        )
        .expect("membership")
        .expect("new condition");
    writer
        .append(EventPayload::Membership(epoch), 100, 100, None, 1)
        .expect("membership record");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("token-future", 110, Some(1))),
            110,
            110,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer
        .append(
            EventPayload::Lifecycle(LifecycleEvent {
                condition_id: "condition-future".to_string(),
                state: LifecycleState::Closed,
                exchange_ts_ms: 900,
                source: "gamma_closedTime".to_string(),
            }),
            200,
            900,
            None,
            1,
        )
        .expect("future lifecycle");
    writer.finish("test").expect("finish");

    let orders = [polyweather_collector::execution::SimulationOrderSpec {
        order_id: "future-lifecycle-order".to_string(),
        token_id: "token-future".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        cancel_at_ms: None,
        replace_at_ms: None,
        replace_price: None,
        replace_size: None,
    }];
    let error = polyweather_collector::execution::simulate_journal_path_orders(
        &path,
        &orders,
        d("1"),
        0,
        None,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("execution cannot observe a lifecycle before its local receipt");
    assert!(error.to_string().contains("future lifecycle"), "{error}");
}

#[test]
fn book_rejects_invalid_snapshot_tick_and_minimum_sizes() {
    let mut cache = BookCache::new(8);
    cache.register("metadata-token", 0, 1, Some(d("0.01")), Some(d("5")), None);
    let mut invalid_tick = snapshot("metadata-token", 1_000, Some(1));
    invalid_tick.tick_size = Some(Decimal::ZERO);
    let error = cache
        .apply_snapshot(&invalid_tick, 1_000, 0, 1)
        .expect_err("zero tick size must not become a ready book");
    assert!(error.to_string().contains("tick"), "{error}");

    let mut invalid_minimum = snapshot("metadata-token", 1_000, Some(1));
    invalid_minimum.min_order_size = Some(d("-1"));
    let error = cache
        .apply_snapshot(&invalid_minimum, 1_000, 0, 1)
        .expect_err("negative minimum size must not become a ready book");
    assert!(error.to_string().contains("minimum"), "{error}");
}

#[test]
fn tick_change_rejects_an_old_tick_that_does_not_match_the_book() {
    let mut cache = BookCache::new(8);
    cache.register(
        "tick-consistency-token",
        0,
        1,
        Some(d("0.01")),
        Some(d("5")),
        None,
    );
    cache
        .apply_snapshot(
            &snapshot("tick-consistency-token", 1_000, Some(1)),
            1_000,
            0,
            1,
        )
        .expect("initial snapshot");
    let error = cache
        .apply_tick_size_change(
            &TickSizeChange {
                token_id: "tick-consistency-token".to_string(),
                exchange_ts_ms: 1_100,
                old_tick_size: Some(d("0.001")),
                new_tick_size: d("0.005"),
            },
            1_100,
            0,
            1,
        )
        .expect_err("a tick transition must chain from the current public tick");
    assert!(error.to_string().contains("old tick"), "{error}");
    assert_eq!(
        cache
            .snapshot("tick-consistency-token")
            .expect("view")
            .tick_size,
        Some(d("0.01"))
    );
}

#[test]
fn execution_report_exposes_orders_that_remain_resting() {
    let mut sim = ExecutionSimulator::new(QueueModel::public_l2_touch_conservative(d("1")));
    sim.register_market(&market("c-open", "open-token"));
    sim.apply_snapshot(&snapshot("open-token", 1_000, Some(1)), 1_000, 0, 1)
        .expect("book");
    sim.submit_order(OrderIntent {
        order_id: "open-order".to_string(),
        condition_id: "c-open".to_string(),
        token_id: "open-token".to_string(),
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        created_at_ms: 1_010,
        latency_ms: 0,
        cancel_at_ms: None,
    })
    .expect("order");
    let report = sim.report();
    assert_eq!(report.open_orders.len(), 1);
    assert_eq!(report.open_orders[0].order_id, "open-order");
    assert_eq!(report.open_orders[0].remaining, d("5"));
    assert!(!report.execution_complete);
}
