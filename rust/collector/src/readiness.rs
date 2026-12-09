use crate::catalog::ProfileSpec;
use crate::coverage::{DeliveryLatency, LifecycleDenominatorBasis, TradeDenominatorBasis};
use crate::model::TimestampMs;
use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ReadinessPolicy {
    pub pilot_min_hours: u64,
    pub max_catalog_gap_seconds: u64,
    pub full_min_days: u64,
    pub full_min_active_events: u64,
    pub full_min_public_trades: u64,
    pub full_min_settled_legs: u64,
    pub min_leg_ready_fraction: Decimal,
    /// The per-leg 0.995 fraction applies only to legs with at least this
    /// much post-first-book active time. Shorter legs are governed by the
    /// absolute short-leg unready bound below; a single 240-second repair
    /// cycle cannot be amortized over a 25-minute listing.
    pub min_leg_ready_active_seconds: u64,
    /// Maximum allowed delay from membership observation to the first usable
    /// full-depth book. This is a startup-latency gate, separate from the
    /// post-first-book ready fraction.
    pub max_startup_latency_seconds: u64,
    pub max_unresolved_gap_seconds: u64,
    /// Maximum total unready time for a leg shorter than the fraction
    /// denominator. This is an absolute bound, not a percentage that a
    /// short-lived leg can never satisfy.
    pub max_short_leg_unready_seconds: u64,
    pub min_trade_coverage: Decimal,
    pub max_touch_mismatch_fraction: Decimal,
    /// Maximum tolerated 90th-percentile websocket delivery latency
    /// (`received - exchange send timestamp`) over book deltas. Receive-time
    /// replay applies a frame when it arrives, so a large p90 means the
    /// replayed book is materially behind the market for a tenth of all
    /// updates. Measured healthy connections sit at 0.2-1 s; a backlogged
    /// connection reaches tens of seconds (ADR-068).
    pub max_delivery_p90_ms: u64,
    /// Maximum tolerated share of book deltas delivered at least 60 s late.
    /// Such a frame is useless for event-time replay of the moment it
    /// describes. The bound is a share, not a count, so it scales with
    /// activity.
    pub max_delivery_ge_60s_fraction: Decimal,
    pub queue_model: String,
    /// `exchange_sequence_required` or `public_hash_bbo_resync_v1`.
    pub continuity_policy: String,
}

impl ReadinessPolicy {
    pub fn from_profile(profile: &ProfileSpec) -> Self {
        Self {
            pilot_min_hours: profile.pilot_min_hours,
            max_catalog_gap_seconds: profile.max_catalog_gap_seconds,
            full_min_days: profile.full_min_days,
            full_min_active_events: profile.full_min_active_events,
            full_min_public_trades: profile.full_min_public_trades,
            full_min_settled_legs: profile.full_min_settled_legs,
            min_leg_ready_fraction: profile.min_leg_ready_fraction,
            min_leg_ready_active_seconds: 4 * 60 * 60,
            max_startup_latency_seconds: profile.ready_timeout_seconds,
            max_unresolved_gap_seconds: profile.max_unresolved_gap_seconds,
            max_short_leg_unready_seconds: 300,
            min_trade_coverage: profile.min_trade_coverage,
            max_touch_mismatch_fraction: profile.max_touch_mismatch_fraction,
            max_delivery_p90_ms: profile.max_delivery_p90_ms,
            max_delivery_ge_60s_fraction: profile.max_delivery_ge_60s_fraction,
            queue_model: profile.queue_model.clone(),
            continuity_policy: profile.continuity_policy.clone(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct StorageMetrics {
    pub logical_bytes: u64,
    pub compressed_bytes: u64,
    pub events: u64,
    pub bytes_per_event: Decimal,
    pub growth_bytes_per_day: u64,
    pub projected_7d_bytes: u64,
    pub projected_14d_bytes: u64,
}

/// Exchange-sequence evidence over the public L2 tape.
///
/// The public market channel has historically supplied `sequence: null` on
/// both snapshots and price changes. Counts are kept explicitly so readiness
/// cannot mistake a receive-time replay that merely ignores a missing sequence
/// for proof that every exchange update was observed.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize)]
pub struct SequenceContinuity {
    pub applied_snapshots: u64,
    pub sequenced_snapshots: u64,
    pub applied_deltas: u64,
    pub sequenced_deltas: u64,
    /// Applied deltas carrying the exchange-provided per-token hash.
    pub hash_present_deltas: u64,
    /// Applied deltas carrying both exchange best-bid and best-ask.
    pub bbo_present_deltas: u64,
    /// Applied snapshots whose reconstructed orderbook summary hash matched
    /// the exchange-provided hash.
    pub hash_verified_snapshots: u64,
    /// Applied snapshots carrying a hash that could not be verified.
    pub hash_unverified_snapshots: u64,
    /// Applied deltas whose reconstructed orderbook summary hash matched the
    /// exchange-provided hash after applying the delta.
    pub hash_verified_deltas: u64,
    /// Applied deltas carrying a hash that could not be verified.
    pub hash_unverified_deltas: u64,
    /// Applied deltas whose reconstructed hash disagreed with the exchange.
    pub hash_mismatches: u64,
    /// Applied deltas whose reconstructed touch matched exchange BBO.
    pub bbo_verified_deltas: u64,
    /// Continuity-invalidating gaps (sequence, pre-snapshot, generation,
    /// repair-floor, or rebalance intervals).
    pub sequence_gaps: u64,
}

impl SequenceContinuity {
    /// True only when every applied snapshot and owner delta carried an
    /// exchange sequence and no sequence discontinuity was observed. A gap can
    /// be repaired for current state, but it still leaves an interval whose
    /// order-book evolution cannot be reconstructed, so it cannot support an
    /// exact-sequence MM-readiness claim.
    pub fn exchange_sequence_proven(&self) -> bool {
        self.applied_snapshots > 0
            && self.sequenced_snapshots == self.applied_snapshots
            && self.applied_deltas > 0
            && self.sequenced_deltas == self.applied_deltas
            && self.sequence_gaps == 0
    }

    /// Conservative public-feed basis: every applied snapshot and delta was
    /// verified by reconstructing the exchange's orderbook summary hash, and
    /// every applied delta's BBO matched. Merely carrying a hash or BBO field
    /// is not evidence. Full-depth REST resync counts are checked separately
    /// by the evaluator.
    pub fn public_hash_bbo_evidence(&self) -> bool {
        self.applied_snapshots > 0
            && self.applied_deltas > 0
            && self.hash_verified_snapshots == self.applied_snapshots
            && self.hash_unverified_snapshots == 0
            && self.hash_verified_deltas == self.applied_deltas
            && self.hash_unverified_deltas == 0
            && self.bbo_verified_deltas == self.applied_deltas
            && self.hash_mismatches == 0
            && self.sequence_gaps == 0
    }

    /// Backwards-compatible strict predicate; callers that need the public
    /// fallback must consult `public_hash_bbo_evidence` and the policy.
    pub fn proven(&self) -> bool {
        self.exchange_sequence_proven()
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CoverageFacts {
    pub session_started_at_ms: TimestampMs,
    pub session_ended_at_ms: TimestampMs,
    pub admitted_legs: u64,
    pub metadata_complete_legs: u64,
    pub leg_active_ms: u64,
    pub leg_ready_ms: u64,
    /// Worst per-leg ready-time fraction after the first usable full-depth
    /// book, over legs with positive active time. Startup latency is measured
    /// separately by `max_startup_latency_ms`: a 25-minute leg should not fail
    /// a 99.5% post-first-book gate merely because its first REST snapshot
    /// arrived 37 seconds after admission. The pooled
    /// `leg_ready_ms / leg_active_ms` ratio is reported separately.
    pub minimum_leg_ready_fraction: Decimal,
    /// Largest total unready time among legs shorter than the fraction
    /// denominator. Shorter legs are gated by an absolute bound because a
    /// single repair cycle can be a large fraction of a short listing.
    pub max_short_leg_unready_ms: u64,
    /// Largest delay from membership observation to the first usable
    /// full-depth book. A never-ready leg is handled by replay fidelity.
    pub max_startup_latency_ms: u64,
    /// Admitted legs that never held a usable full-depth book inside their
    /// active window.
    pub never_ready_legs: u64,
    /// Admitted legs that cannot be replayed at the end of the window: either
    /// they never became usable, or they were usable and ended `repair_required`
    /// (or otherwise not ready) while still open. This is the count behind
    /// `replay_fidelity_pass`.
    pub unready_at_end_legs: u64,
    /// Feed events for tokens that were never admitted by membership.
    pub out_of_scope_events: u64,
    /// Collector manifest/status append-error count. `None` means no sibling
    /// health record was available, so a journal-only scan cannot prove that
    /// every intended event was persisted.
    pub collector_append_errors: Option<u64>,
    /// Collector-reported parse/protocol errors. A hash-valid journal can
    /// still be missing events the collector could not parse; missing or
    /// non-zero evidence blocks readiness.
    pub collector_parse_errors: Option<u64>,
    pub unresolved_gap_seconds: u64,
    pub book_delta_events: u64,
    /// Successful and failed periodic full-depth REST repairs. The public
    /// hash/BBO fallback is only credible when a successful repair history
    /// exists; failed repairs remain visible as incomplete evidence.
    pub rest_repair_events: u64,
    pub rest_repair_failed_events: u64,
    /// Successful repairs that returned at least one full-depth book.
    pub rest_repair_returned_token_events: u64,
    /// Successful repairs whose returned book was durably journaled and
    /// applied. At least one is required for the public hash/BBO basis.
    pub rest_repair_applied_token_events: u64,
    /// Applied repairs from a non-initial trigger. The initial anchor alone
    /// cannot prove ongoing full-depth reconciliation.
    pub rest_repair_periodic_applied_token_events: u64,
    /// Repairs claiming applied IDs without matching snapshot records.
    pub rest_repair_unbacked_applied_token_events: u64,
    /// Books whose last hash-context change (tick size, minimum size, or
    /// neg-risk) has not yet been covered by a verified snapshot/delta.
    pub hash_context_pending_tokens: u64,
    /// Exchange-sequence evidence over applied snapshots and owner deltas.
    /// No sequence proof means the tape is replayable but not complete enough
    /// for MM backtest readiness.
    pub sequence_continuity: SequenceContinuity,
    pub touch_mismatch_events: u64,
    pub public_trades: u64,
    pub expected_public_trades: u64,
    pub trade_sweeps_total: u64,
    pub trade_sweeps_complete: u64,
    pub settled_legs: u64,
    pub active_event_clusters: u64,
    pub lifecycle_closes_expected: u64,
    pub lifecycle_closes_observed: u64,
    /// The journal's hash chain, schema and sequence are intact and every
    /// record could be applied. This says nothing about whether the data can
    /// be replayed into a coherent market.
    pub replay_pass: bool,
    /// Every admitted leg ended the window with a usable book, so the journal
    /// can actually be replayed leg by leg at event time.
    pub replay_fidelity_pass: bool,
    pub membership_monotonic: bool,
    /// At least one durable catalog poll observed a complete, untruncated
    /// page with no quarantined/conflicting market rows.
    pub catalog_complete: bool,
    /// Longest gap between complete catalog observations (including the
    /// session boundaries). A failed poll is tolerated only inside this bound.
    pub catalog_max_gap_ms: u64,
    /// Post-run resolution evidence, when supplied, contains no missing or
    /// self-inconsistent condition rows. A sweep that queried every condition
    /// is not the same thing as one that resolved every condition it could
    /// see.
    pub resolution_evidence_complete: bool,
    pub storage: Option<StorageMetrics>,
    /// Where the public-trade denominator came from. A denominator derived
    /// from this same journal makes `trade_coverage` 1.0 by construction and
    /// therefore proves nothing.
    pub trade_denominator_basis: TradeDenominatorBasis,
    /// Where the lifecycle-close denominator came from, with the same caveat.
    pub lifecycle_denominator_basis: LifecycleDenominatorBasis,
    /// Whether the collector's recorded websocket shard plan stayed within
    /// the measured connection budget (`max_websocket_shards * shard_size`).
    /// A false value means every active leg may still have been admitted, but
    /// the per-connection load exceeded the measured safe layout; readiness
    /// must not call that window MM-ready.
    pub shard_capacity_ok: bool,
    /// Websocket book-delta delivery latency distribution. The evaluator
    /// derives an exact p90 from the cumulative buckets; no sample array is
    /// retained, so a seven-day journal scans in constant memory.
    pub delivery_latency: DeliveryLatency,
}

impl CoverageFacts {
    pub fn trade_coverage(&self) -> Decimal {
        if self.expected_public_trades == 0 {
            Decimal::ZERO
        } else {
            Decimal::from(self.public_trades) / Decimal::from(self.expected_public_trades)
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReadinessStatus {
    DataBlocked,
    DataIncomplete,
    DataComplete,
    MmBacktestReady,
}

impl ReadinessStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::DataBlocked => "DATA_BLOCKED",
            Self::DataIncomplete => "DATA_INCOMPLETE",
            Self::DataComplete => "DATA_COMPLETE",
            Self::MmBacktestReady => "MM_BACKTEST_READY",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReadinessReport {
    pub status: ReadinessStatus,
    pub pilot_pass: bool,
    pub mm_pass: bool,
    /// `exchange_sequence`, `public_hash_bbo_resync_v1`, or `none`.
    pub continuity_basis: String,
    pub reasons: Vec<String>,
    pub pnl_status: String,
    pub production: String,
}

pub fn evaluate_readiness(policy: &ReadinessPolicy, facts: &CoverageFacts) -> ReadinessReport {
    let mut reasons = Vec::new();
    let duration_ms = (facts.session_ended_at_ms - facts.session_started_at_ms).max(0) as u64;
    let pilot_min_ms = policy.pilot_min_hours.saturating_mul(60 * 60 * 1_000);
    let full_min_ms = policy.full_min_days.saturating_mul(24 * 60 * 60 * 1_000);

    let metadata_coverage = if facts.admitted_legs == 0 {
        Decimal::ZERO
    } else {
        Decimal::from(facts.metadata_complete_legs) / Decimal::from(facts.admitted_legs)
    };
    let trade_coverage = facts.trade_coverage();
    let lifecycle_coverage = if facts.lifecycle_closes_expected == 0 {
        Decimal::ONE
    } else {
        Decimal::from(facts.lifecycle_closes_observed)
            / Decimal::from(facts.lifecycle_closes_expected)
    };
    // An independent denominator is only useful if it is at least as large as
    // the observed population. A ratio above 1.0 means the denominator missed
    // conditions, legs, or closes; treating that as a pass would invert the
    // gate and let an under-counted denominator authorize MM readiness.
    if trade_coverage > Decimal::ONE {
        reasons.push(format!(
            "public trade coverage {trade_coverage} exceeds 1.0; the independent denominator is under-counted"
        ));
    }
    if lifecycle_coverage > Decimal::ONE {
        reasons.push(format!(
            "lifecycle coverage {lifecycle_coverage} exceeds 1.0; the independent denominator is under-counted"
        ));
    }
    // Ready time is a subset of active time. A ratio above 1 means the
    // accounting is wrong, so it must be reported rather than silently
    // producing a ready fraction above 100%.
    if facts.leg_ready_ms > facts.leg_active_ms {
        reasons.push(format!(
            "ready leg time {} exceeds active leg time {}",
            facts.leg_ready_ms, facts.leg_active_ms
        ));
    }
    let touch_mismatch_fraction = if facts.book_delta_events == 0 {
        Decimal::ZERO
    } else {
        Decimal::from(facts.touch_mismatch_events) / Decimal::from(facts.book_delta_events)
    };
    // Exact p90 is not recoverable from fixed buckets, so the gate uses the
    // published breakpoints: p90 <= bound holds exactly when at least 90% of
    // samples are within that bound. `within_fraction` is exact for the four
    // published bounds, so this is a true statement about the distribution and
    // not a bucket-centre approximation.
    let delivery_p90_ok = if facts.book_delta_events == 0 {
        false
    } else {
        facts
            .delivery_latency
            .within_fraction(policy.max_delivery_p90_ms as TimestampMs)
            >= Decimal::new(9, 1)
    };
    let delivery_ge_60s_fraction = facts.delivery_latency.at_least_fraction(60_000);
    let negative_delivery_ok = facts.delivery_latency.negative == 0;
    let exchange_sequence_proven = facts.sequence_continuity.exchange_sequence_proven();
    let public_hash_bbo_available = facts.sequence_continuity.public_hash_bbo_evidence()
        && facts.rest_repair_returned_token_events > 0
        && facts.rest_repair_applied_token_events > 0
        && facts.rest_repair_periodic_applied_token_events > 0
        && facts.rest_repair_unbacked_applied_token_events == 0
        && facts.hash_context_pending_tokens == 0
        && facts.rest_repair_failed_events < facts.rest_repair_events;
    let public_hash_bbo_complete = facts.sequence_continuity.public_hash_bbo_evidence()
        && facts.rest_repair_returned_token_events > 0
        && facts.rest_repair_applied_token_events > 0
        && facts.rest_repair_periodic_applied_token_events > 0
        && facts.rest_repair_unbacked_applied_token_events == 0
        && facts.hash_context_pending_tokens == 0
        && facts.rest_repair_failed_events == 0;
    let fallback_policy = policy.continuity_policy == "public_hash_bbo_resync_v1";
    let continuity_available =
        exchange_sequence_proven || (fallback_policy && public_hash_bbo_available);
    let continuity_proven =
        exchange_sequence_proven || (fallback_policy && public_hash_bbo_complete);
    let continuity_basis = if exchange_sequence_proven {
        "exchange_sequence"
    } else if fallback_policy && public_hash_bbo_available {
        "public_hash_bbo_resync_v1"
    } else {
        "none"
    };

    if facts.admitted_legs == 0 {
        reasons.push("no admitted outcome legs".to_string());
    }
    if metadata_coverage < Decimal::ONE {
        reasons.push(format!(
            "metadata coverage {metadata_coverage} is incomplete"
        ));
    }
    if !facts.membership_monotonic {
        reasons.push("membership journal is not monotonic".to_string());
    }
    if !facts.catalog_complete {
        reasons.push("no complete catalog observation was recorded".to_string());
    }
    if facts.catalog_max_gap_ms > policy.max_catalog_gap_seconds.saturating_mul(1_000) {
        reasons.push(format!(
            "maximum catalog observation gap {}ms exceeds {}s",
            facts.catalog_max_gap_ms, policy.max_catalog_gap_seconds
        ));
    }
    if !facts.resolution_evidence_complete {
        reasons.push(
            "post-run resolution evidence contains missing or inconsistent condition rows"
                .to_string(),
        );
    }
    match facts.collector_append_errors {
        Some(0) => {}
        Some(errors) => reasons.push(format!(
            "collector reported {errors} journal append error(s); the journal may be missing required events"
        )),
        None => reasons.push(
            "collector append-error evidence is missing; journal-only completeness is unverified"
                .to_string(),
        ),
    }
    match facts.collector_parse_errors {
        Some(0) => {}
        Some(errors) => reasons.push(format!(
            "collector reported {errors} journal parse error(s); events may be missing from the journal"
        )),
        None => reasons.push(
            "collector parse-error evidence is missing; journal-only completeness is unverified"
                .to_string(),
        ),
    }
    if !facts.shard_capacity_ok {
        reasons.push(
            "collector websocket shard capacity was exceeded: the peak subscribed-token count is above max_websocket_shards * shard_size, so the measured per-connection budget was not met"
                .to_string(),
        );
    }
    if !facts.replay_pass {
        reasons.push("replay gate failed".to_string());
    }
    if !facts.replay_fidelity_pass {
        reasons.push(format!(
            "replay fidelity failed: {} admitted leg(s) cannot be replayed at the end of the window ({} never held a usable book while active)",
            facts.unready_at_end_legs, facts.never_ready_legs
        ));
    }
    if duration_ms < pilot_min_ms {
        reasons.push(format!(
            "pilot duration {duration_ms}ms is below {}h",
            policy.pilot_min_hours
        ));
    }
    if facts.minimum_leg_ready_fraction < policy.min_leg_ready_fraction {
        reasons.push(format!(
            "minimum leg ready fraction {} is below {}",
            facts.minimum_leg_ready_fraction, policy.min_leg_ready_fraction
        ));
    }
    if facts.max_startup_latency_ms > policy.max_startup_latency_seconds.saturating_mul(1_000) {
        reasons.push(format!(
            "maximum startup latency {}ms exceeds {}s",
            facts.max_startup_latency_ms, policy.max_startup_latency_seconds
        ));
    }
    if facts.max_short_leg_unready_ms > policy.max_short_leg_unready_seconds.saturating_mul(1_000) {
        reasons.push(format!(
            "maximum short-leg unready time {}ms exceeds {}s",
            facts.max_short_leg_unready_ms, policy.max_short_leg_unready_seconds
        ));
    }
    if facts.unresolved_gap_seconds > policy.max_unresolved_gap_seconds {
        reasons.push(format!(
            "unresolved gap {}s exceeds {}s",
            facts.unresolved_gap_seconds, policy.max_unresolved_gap_seconds
        ));
    }
    if facts.book_delta_events == 0 {
        reasons.push("book delta denominator is missing".to_string());
    } else if touch_mismatch_fraction > policy.max_touch_mismatch_fraction {
        reasons.push(format!(
            "touch mismatch fraction {touch_mismatch_fraction} exceeds {}",
            policy.max_touch_mismatch_fraction
        ));
    }
    if !continuity_proven {
        if fallback_policy
            && (public_hash_bbo_available || facts.sequence_continuity.public_hash_bbo_evidence())
        {
            reasons.push(format!(
                "public hash/BBO continuity is incomplete: {} of {} applied snapshots and {} of {} applied deltas verified, {} hash mismatch(es), {} BBO-verified deltas, {} of {} REST repairs failed, {} repair event(s) returned books, {} applied one ({} periodic), {} unbacked",
                facts.sequence_continuity.hash_verified_snapshots,
                facts.sequence_continuity.applied_snapshots,
                facts.sequence_continuity.hash_verified_deltas,
                facts.sequence_continuity.applied_deltas,
                facts.sequence_continuity.hash_mismatches,
                facts.sequence_continuity.bbo_verified_deltas,
                facts.rest_repair_failed_events,
                facts.rest_repair_events,
                facts.rest_repair_returned_token_events,
                facts.rest_repair_applied_token_events,
                facts.rest_repair_periodic_applied_token_events,
                facts.rest_repair_unbacked_applied_token_events,
            ));
            if facts.hash_context_pending_tokens > 0 {
                reasons.push(format!(
                    "{} book(s) have a hash-context change (tick size, minimum size, or neg-risk) with no later verified snapshot/delta",
                    facts.hash_context_pending_tokens
                ));
            }
        } else {
            reasons.push(format!(
                "exchange-sequence continuity is unproven: {} of {} applied snapshots and {} of {} applied owner deltas carried a sequence, with {} sequence gap(s); hash/BBO fallback is unavailable or incomplete",
                facts.sequence_continuity.sequenced_snapshots,
                facts.sequence_continuity.applied_snapshots,
                facts.sequence_continuity.sequenced_deltas,
                facts.sequence_continuity.applied_deltas,
                facts.sequence_continuity.sequence_gaps,
            ));
        }
    }
    if facts.out_of_scope_events > 0 {
        reasons.push(format!(
            "{} feed event(s) referenced tokens absent from membership",
            facts.out_of_scope_events
        ));
    }
    if facts.trade_sweeps_total == 0 {
        reasons.push("no completed condition-scoped public trade sweep".to_string());
    } else if facts.trade_sweeps_complete == 0 {
        reasons.push("no fully successful condition-scoped public trade sweep".to_string());
    }
    if facts.expected_public_trades == 0 {
        reasons.push("public trade coverage denominator is missing".to_string());
    } else if facts.trade_denominator_basis != TradeDenominatorBasis::IndependentSupplied {
        reasons.push(
            "public trade coverage needs an independent denominator; the journal cannot audit itself"
                .to_string(),
        );
    } else if trade_coverage < policy.min_trade_coverage {
        reasons.push(format!(
            "public trade coverage {trade_coverage} is below {}",
            policy.min_trade_coverage
        ));
    }
    if facts.lifecycle_closes_expected == 0 {
        reasons.push("lifecycle close denominator is missing".to_string());
    } else if facts.lifecycle_denominator_basis != LifecycleDenominatorBasis::IndependentSupplied {
        reasons.push(
            "lifecycle close coverage needs an independent denominator; the journal cannot audit itself"
                .to_string(),
        );
    } else if lifecycle_coverage < Decimal::ONE {
        reasons.push(format!(
            "lifecycle coverage {lifecycle_coverage} is incomplete"
        ));
    }
    if facts.storage.is_none() {
        reasons.push("pilot storage metrics are missing".to_string());
    }
    if !delivery_p90_ok {
        reasons.push(format!(
            "delivery latency p90 exceeds {}ms ({} of {} book deltas within bound; {} delivered >=60s)",
            policy.max_delivery_p90_ms,
            facts.delivery_latency.within_fraction(policy.max_delivery_p90_ms as TimestampMs),
            facts.book_delta_events,
            facts.delivery_latency.ge_60s
        ));
    }
    if !negative_delivery_ok {
        reasons.push(format!(
            "negative delivery latency: {} of {} book-delta samples have an exchange timestamp ahead of local receipt",
            facts.delivery_latency.negative, facts.delivery_latency.samples
        ));
    }
    if delivery_ge_60s_fraction > policy.max_delivery_ge_60s_fraction {
        reasons.push(format!(
            "delivery latency: {delivery_ge_60s_fraction} of book deltas arrived at least 60s late, above {}",
            policy.max_delivery_ge_60s_fraction
        ));
    }

    let pilot_pass = duration_ms >= pilot_min_ms
        && metadata_coverage >= Decimal::ONE
        && facts.membership_monotonic
        && facts.catalog_complete
        && facts.catalog_max_gap_ms <= policy.max_catalog_gap_seconds.saturating_mul(1_000)
        && facts.resolution_evidence_complete
        && facts.collector_append_errors == Some(0)
        && facts.collector_parse_errors == Some(0)
        && facts.shard_capacity_ok
        && facts.replay_pass
        && facts.replay_fidelity_pass
        && facts.leg_ready_ms <= facts.leg_active_ms
        && facts.minimum_leg_ready_fraction >= policy.min_leg_ready_fraction
        && facts.max_startup_latency_ms <= policy.max_startup_latency_seconds.saturating_mul(1_000)
        && facts.max_short_leg_unready_ms
            <= policy.max_short_leg_unready_seconds.saturating_mul(1_000)
        && facts.unresolved_gap_seconds <= policy.max_unresolved_gap_seconds
        && facts.book_delta_events > 0
        && continuity_proven
        && touch_mismatch_fraction <= policy.max_touch_mismatch_fraction
        && delivery_p90_ok
        && delivery_ge_60s_fraction <= policy.max_delivery_ge_60s_fraction
        && negative_delivery_ok
        && facts.out_of_scope_events == 0
        && facts.trade_sweeps_complete > 0
        && facts.expected_public_trades > 0
        && facts.trade_denominator_basis == TradeDenominatorBasis::IndependentSupplied
        && trade_coverage >= policy.min_trade_coverage
        && trade_coverage <= Decimal::ONE
        && facts.lifecycle_closes_expected > 0
        && facts.lifecycle_denominator_basis == LifecycleDenominatorBasis::IndependentSupplied
        && lifecycle_coverage >= Decimal::ONE
        && lifecycle_coverage <= Decimal::ONE
        && facts.storage.is_some();

    if duration_ms < full_min_ms {
        reasons.push(format!(
            "full duration {duration_ms}ms is below {}d",
            policy.full_min_days
        ));
    }
    if facts.active_event_clusters < policy.full_min_active_events {
        reasons.push(format!(
            "active event clusters {} are below {}",
            facts.active_event_clusters, policy.full_min_active_events
        ));
    }
    if facts.public_trades < policy.full_min_public_trades {
        reasons.push(format!(
            "public trades {} are below {}",
            facts.public_trades, policy.full_min_public_trades
        ));
    }
    if facts.settled_legs < policy.full_min_settled_legs {
        reasons.push(format!(
            "settled legs {} are below {}",
            facts.settled_legs, policy.full_min_settled_legs
        ));
    }
    let mm_pass = pilot_pass
        && duration_ms >= full_min_ms
        && facts.active_event_clusters >= policy.full_min_active_events
        && facts.public_trades >= policy.full_min_public_trades
        && facts.settled_legs >= policy.full_min_settled_legs;

    // Missing source evidence is different from a measured shortfall. A
    // journal that lacks a complete catalog observation, post-run resolution
    // evidence, append-error health, or the independent denominators cannot
    // support any finite coverage claim; reporting it as merely INCOMPLETE
    // would imply the missing evidence could be recovered from the journal.
    // Threshold shortfalls (duration, ready fraction, catalog gap, latency,
    // storage size) remain DATA_INCOMPLETE.
    let missing_source_evidence = !facts.catalog_complete
        || !facts.resolution_evidence_complete
        || facts.collector_append_errors.is_none()
        || facts.collector_parse_errors.is_none()
        || facts.expected_public_trades == 0
        || facts.trade_denominator_basis != TradeDenominatorBasis::IndependentSupplied
        || facts.lifecycle_closes_expected == 0
        || facts.lifecycle_denominator_basis != LifecycleDenominatorBasis::IndependentSupplied;
    let blocked = facts.admitted_legs == 0
        || metadata_coverage < Decimal::ONE
        || !facts.membership_monotonic
        || !facts.replay_pass
        || !facts.replay_fidelity_pass
        || facts.out_of_scope_events > 0
        || facts
            .collector_append_errors
            .is_some_and(|errors| errors > 0)
        || facts
            .collector_parse_errors
            .is_some_and(|errors| errors > 0)
        || !facts.shard_capacity_ok
        || !continuity_available
        || missing_source_evidence;
    let status = if blocked {
        ReadinessStatus::DataBlocked
    } else if !pilot_pass {
        ReadinessStatus::DataIncomplete
    } else if !mm_pass {
        ReadinessStatus::DataComplete
    } else {
        ReadinessStatus::MmBacktestReady
    };

    ReadinessReport {
        status,
        pilot_pass,
        mm_pass,
        continuity_basis: continuity_basis.to_string(),
        reasons,
        pnl_status: crate::PNL_STATUS.to_string(),
        production: crate::PRODUCTION_STATUS.to_string(),
    }
}
