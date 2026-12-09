use crate::model::{
    BookDelta, BookSnapshot, FeeSchedule, Gap, Level, LevelChange, Side, TickSizeChange,
    TimestampMs,
};
use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};
use sha1::{Digest, Sha1};
use std::collections::hash_map::DefaultHasher;
use std::collections::{BTreeMap, VecDeque};
use std::hash::{Hash, Hasher};
use thiserror::Error;

const MAX_CAUSAL_SERVER_REGRESSION_MS: i64 = 1_000;

/// Continuity evidence policy for public L2 books.
///
/// The type is deliberately explicit at every evidence-producing API
/// boundary. A caller must choose either the exchange-sequence requirement or
/// the verified public hash/BBO fallback; there is no silent "verification
/// off" default.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ContinuityPolicy {
    #[serde(rename = "exchange_sequence_required")]
    ExchangeSequenceRequired,
    #[serde(rename = "public_hash_bbo_resync_v1")]
    PublicHashBboResyncV1,
}

impl ContinuityPolicy {
    pub fn from_name(value: &str) -> Option<Self> {
        match value {
            "exchange_sequence_required" => Some(Self::ExchangeSequenceRequired),
            "public_hash_bbo_resync_v1" => Some(Self::PublicHashBboResyncV1),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ExchangeSequenceRequired => "exchange_sequence_required",
            Self::PublicHashBboResyncV1 => "public_hash_bbo_resync_v1",
        }
    }

    pub const fn requires_hash_verification(self) -> bool {
        matches!(self, Self::PublicHashBboResyncV1)
    }
}

impl std::fmt::Display for ContinuityPolicy {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.as_str())
    }
}

impl std::str::FromStr for ContinuityPolicy {
    type Err = String;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        Self::from_name(value).ok_or_else(|| {
            format!(
                "unsupported continuity_policy {value:?}; expected exchange_sequence_required or public_hash_bbo_resync_v1"
            )
        })
    }
}

/// A public `price_change` update can be split across several websocket
/// frames. Each frame carries the final touch, so the intermediate frames
/// legitimately disagree with the reconstructed book for a few milliseconds.
/// The 24h pilot's worst leg resolved 97.7% of its touch mismatches within
/// 500 ms (p99 = 42 ms); promoting only mismatches that persist for 250 ms
/// keeps the real divergence signal without turning every burst into a
/// 240-second `repair_required` window.
const MISMATCH_DEBOUNCE_MS: TimestampMs = 250;

/// A REST `/books` snapshot carries the book's last-update timestamp, which
/// can trail the last websocket delta by a few milliseconds. A full-depth
/// snapshot from the owning shard within this lag is a repair, not stale
/// content; rejecting it left an illiquid book invalidated for hours until a
/// new delta happened to arrive. A snapshot older than this remains stale.
const MAX_REPAIR_TIMESTAMP_LAG_MS: TimestampMs = 500;

/// Recent applied-delta content keys retained per token. The public market
/// feed can deliver the same `price_change` on more than one websocket
/// connection. Keys let the cache tell a duplicate delivery apart from a
/// genuinely new delta that only the non-owning connection saw, without
/// retaining full delta payloads. A duplicate arrives within a few frames of
/// its original, so a bounded ring is sufficient.
const MAX_APPLIED_DELTA_KEYS: usize = 4096;

/// Cross-shard copies can arrive before their owning-shard originals. The
/// measured owner-delta distance on the first 4M-record sample is -218..+217
/// records; a 60-second window covers slower shard delivery while the 4096-key
/// owner ring covers high-frequency bursts. A buffered cross-shard delta is
/// removed when the owner delivers the same content; only content that never
/// arrives on the owner stream expires as unmatched and forces repair.
const CROSS_SHARD_REORDER_MS: TimestampMs = 60_000;
const MAX_CROSS_SHARD_BUFFER: usize = 4096;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BookView {
    pub token_id: String,
    pub shard: u32,
    pub generation: u64,
    pub ready: bool,
    pub repair_required: bool,
    pub version: u64,
    pub bids: Vec<Level>,
    pub asks: Vec<Level>,
    pub best_bid: Option<Decimal>,
    pub best_ask: Option<Decimal>,
    pub exchange_sequence: Option<u64>,
    pub exchange_ts_ms: Option<TimestampMs>,
    pub received_ts_ms: Option<TimestampMs>,
    pub tick_size: Option<Decimal>,
    pub min_order_size: Option<Decimal>,
    pub fee_schedule: Option<FeeSchedule>,
    /// True when the current book state has an exchange BBO that matched the
    /// reconstructed touch (a verified full-depth snapshot counts).
    pub bbo_verified: bool,
    /// A touch mismatch is currently inside its debounce window. Execution is
    /// not allowed to consume a debounced but unconfirmed touch.
    pub pending_mismatch: bool,
    /// The cache's selected continuity policy allows this book to support a
    /// simulated fill right now.
    pub execution_ready: bool,
}

/// O(1) health view for high-volume scanners that do not need full depth.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BookStatus {
    pub ready: bool,
    pub repair_required: bool,
    pub execution_ready: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ApplyResult {
    pub applied: bool,
    pub gap: Option<Gap>,
    pub reason: Option<String>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct BookStats {
    pub registered_tokens: usize,
    pub ready_tokens: usize,
    pub gaps: u64,
    pub touch_mismatches: u64,
    pub reconnects: u64,
    pub pending_deltas: usize,
    pub stale_updates: u64,
    pub invalid_updates: u64,
    /// Deltas received from a shard that does not own the token's book.
    /// Most are duplicate public-feed deliveries; a small measured residual
    /// contains content only the non-owning connection received.
    pub cross_shard_deltas: u64,
    /// Cross-shard deltas whose content key matched an already-applied delta.
    pub cross_shard_duplicate_deltas: u64,
    /// Cross-shard deltas buffered awaiting their owning-shard duplicate.
    pub cross_shard_deferred_deltas: u64,
    /// Buffered cross-shard deltas that never appeared on the owner stream
    /// inside the reorder window. These force a full-depth repair.
    pub cross_shard_unmatched_deltas: u64,
    /// Snapshots received from a non-owning shard while the book is ready.
    pub cross_shard_snapshots: u64,
    /// Deltas whose exchange timestamp regressed beyond the causal window.
    /// These require a fresh snapshot before execution, but the existing
    /// full-depth book is still present for data-readiness accounting.
    pub server_time_regressions: u64,
    /// Deltas applied from the pre-snapshot queue while applying a snapshot.
    /// Coverage must count these in the sequence-continuity denominator too.
    pub applied_queued_deltas: u64,
    /// Applied queued deltas that had no exchange sequence.
    pub unsequenced_queued_deltas: u64,
    /// Applied queued deltas that carried an exchange per-token hash.
    pub hash_present_queued_deltas: u64,
    /// Applied queued deltas that carried both exchange best bid and ask.
    pub bbo_present_queued_deltas: u64,
    /// Full-depth snapshots whose exchange orderbook-summary hash matched
    /// the reconstructed state.
    pub hash_verified_snapshots: u64,
    /// Full-depth snapshots carrying a hash that could not be verified.
    pub hash_unverified_snapshots: u64,
    /// Applied deltas whose exchange orderbook-summary hash matched the
    /// reconstructed full-depth book after applying the delta.
    pub hash_verified_deltas: u64,
    /// Applied deltas that carried a hash but lacked enough metadata or
    /// could not be verified.
    pub hash_unverified_deltas: u64,
    /// Applied deltas whose exchange hash did not match the reconstructed
    /// book. These set `repair_required` and invalidate fallback readiness.
    pub hash_mismatches: u64,
    /// Applied deltas whose exchange best-bid/best-ask matched the
    /// reconstructed touch.
    pub bbo_verified_deltas: u64,
    /// Books whose most recent tick-size change has not yet been followed by
    /// a hash-verified snapshot or delta. A tick change alters the hash
    /// payload and therefore needs a verified event to close continuity.
    pub hash_context_pending_tokens: usize,
}

#[derive(Debug, Error)]
pub enum BookError {
    #[error("token is not registered: {0}")]
    Unregistered(String),
    #[error("invalid book: {0}")]
    Invalid(String),
    #[error("book has no ready snapshot: {0}")]
    NotReady(String),
}

#[derive(Debug, Clone)]
struct PendingMismatch {
    since_ms: TimestampMs,
    exchange_ts_ms: TimestampMs,
}

#[derive(Debug, Clone)]
struct BookState {
    token_id: String,
    shard: u32,
    generation: u64,
    ready: bool,
    repair_required: bool,
    /// Once a sequence gap is known, only a full snapshot at or beyond the
    /// observed sequence can prove that the missing range was recovered.
    repair_sequence_floor: Option<u64>,
    repair_sequence_gap_ts_ms: Option<TimestampMs>,
    pending_mismatch: Option<PendingMismatch>,
    /// True when the last accepted book state came from a full-depth
    /// snapshot. A delta older than that snapshot is a stale duplicate, not a
    /// live server-time regression: the snapshot already proves the complete
    /// newer state.
    last_update_from_snapshot: bool,
    /// Content keys of the most recent deltas applied to this book. Used only
    /// to suppress duplicate public-feed deliveries from non-owning shards.
    applied_delta_keys: VecDeque<u64>,
    /// Cross-shard deltas waiting briefly for their owner duplicate.
    cross_shard_pending: VecDeque<BufferedCrossShardDelta>,
    version: u64,
    bids: BTreeMap<Decimal, Decimal>,
    asks: BTreeMap<Decimal, Decimal>,
    exchange_sequence: Option<u64>,
    exchange_ts_ms: Option<TimestampMs>,
    received_ts_ms: Option<TimestampMs>,
    tick_size: Option<Decimal>,
    min_order_size: Option<Decimal>,
    fee_schedule: Option<FeeSchedule>,
    /// Fields required to reproduce the public exchange orderbook-summary
    /// hash. They are populated from a full-depth snapshot and are never
    /// synthesized from future metadata.
    market: Option<String>,
    neg_risk: Option<bool>,
    feed_version: Option<String>,
    last_trade_price: Option<String>,
    last_trade_ts_ms: Option<TimestampMs>,
    /// True only when the current full-depth state has been proven by a
    /// verified exchange orderbook hash (or hash verification is not
    /// required by the configured continuity policy).
    hash_verified: bool,
    /// A tick-size change occurred and no later verified snapshot/delta has
    /// covered the new hash context yet.
    hash_context_pending_verification: bool,
    /// True when the latest snapshot/delta supplied a matching exchange BBO
    /// (or a verified full-depth snapshot established the touch).
    bbo_verified: bool,
}

impl BookState {
    fn new(
        token_id: String,
        shard: u32,
        generation: u64,
        tick_size: Option<Decimal>,
        min_order_size: Option<Decimal>,
        fee_schedule: Option<FeeSchedule>,
    ) -> Self {
        Self {
            token_id,
            shard,
            generation,
            ready: false,
            repair_required: false,
            repair_sequence_floor: None,
            repair_sequence_gap_ts_ms: None,
            pending_mismatch: None,
            last_update_from_snapshot: false,
            applied_delta_keys: VecDeque::new(),
            cross_shard_pending: VecDeque::new(),
            version: 0,
            bids: BTreeMap::new(),
            asks: BTreeMap::new(),
            exchange_sequence: None,
            exchange_ts_ms: None,
            received_ts_ms: None,
            tick_size,
            min_order_size,
            fee_schedule,
            market: None,
            neg_risk: None,
            feed_version: None,
            last_trade_price: None,
            last_trade_ts_ms: None,
            hash_verified: false,
            hash_context_pending_verification: false,
            bbo_verified: false,
        }
    }
}

#[derive(Debug, Clone)]
struct BufferedCrossShardDelta {
    delta: BookDelta,
    received_ts_ms: TimestampMs,
}

#[derive(Debug, Clone)]
struct PendingDelta {
    delta: BookDelta,
    received_ts_ms: TimestampMs,
    shard: u32,
    generation: u64,
}

#[derive(Debug, Clone)]
pub struct BookCache {
    pending_limit: usize,
    /// When true, a book without a verified exchange hash is not
    /// execution-ready. Used by `public_hash_bbo_resync_v1`.
    require_hash_verification: bool,
    /// When true, a book without an exchange sequence on its snapshot/deltas
    /// is not execution-ready. Used by `exchange_sequence_required`.
    require_exchange_sequence: bool,
    states: BTreeMap<String, BookState>,
    pending: BTreeMap<String, VecDeque<PendingDelta>>,
    stats: BookStats,
}

impl BookCache {
    pub fn new(pending_limit: usize) -> Self {
        Self {
            pending_limit: pending_limit.max(1),
            require_hash_verification: false,
            require_exchange_sequence: false,
            states: BTreeMap::new(),
            pending: BTreeMap::new(),
            stats: BookStats::default(),
        }
    }

    /// Require every execution decision to rest on a verified exchange
    /// orderbook hash. Missing hash context is treated like a repair
    /// requirement instead of merely being counted as unverified evidence.
    pub fn set_require_hash_verification(&mut self, required: bool) {
        self.require_hash_verification = required;
    }

    /// Apply one typed continuity policy to the book cache. The two policy
    /// flags are independent: exchange-sequence enforcement must not be
    /// silently satisfied by the public hash fallback.
    pub fn set_continuity_policy(&mut self, policy: ContinuityPolicy) {
        self.require_hash_verification = policy.requires_hash_verification();
        self.require_exchange_sequence =
            matches!(policy, ContinuityPolicy::ExchangeSequenceRequired);
    }

    pub fn register(
        &mut self,
        token_id: &str,
        shard: u32,
        generation: u64,
        tick_size: Option<Decimal>,
        min_order_size: Option<Decimal>,
        fee_schedule: Option<FeeSchedule>,
    ) {
        let state = self.states.entry(token_id.to_string()).or_insert_with(|| {
            BookState::new(
                token_id.to_string(),
                shard,
                generation,
                tick_size,
                min_order_size,
                fee_schedule.clone(),
            )
        });
        // Registrations are not book authority. MarketMetadata / membership
        // records are journaled with shard=None (mapped to shard 0) and
        // generation 1, so assigning them here can move a live book to shard 0
        // and make every later snapshot and delta from the real owner look
        // cross-shard, freezing the book while it is still reported ready. The
        // same hazard applies while a book is invalidated: lowering a real
        // shard-0 book's generation high-water mark from 5 to 1 would let an
        // old generation-2 snapshot be accepted as fresh. Never lower or move
        // authority from a registration. Only a token that has never received
        // a book event may adopt the registration's shard and generation.
        if state.ready {
            if state.shard == shard {
                state.generation = state.generation.max(generation);
            }
        } else if state.shard == shard {
            state.generation = state.generation.max(generation);
        } else if state.version == 0 && state.exchange_ts_ms.is_none() {
            // Never-seen token: no authority to defend yet.
            state.shard = shard;
            state.generation = generation;
        }
        let require_hash = self.require_hash_verification;
        if let Some(tick) = tick_size {
            if state.tick_size.is_some_and(|current| current != tick) {
                state.hash_context_pending_verification = true;
                if require_hash {
                    state.hash_verified = false;
                }
            }
            state.tick_size = Some(tick);
        }
        if let Some(minimum) = min_order_size {
            if state
                .min_order_size
                .is_some_and(|current| current != minimum)
            {
                state.hash_context_pending_verification = true;
                if require_hash {
                    state.hash_verified = false;
                }
            }
            state.min_order_size = Some(minimum);
        }
        if fee_schedule.is_some() {
            state.fee_schedule = fee_schedule;
        }
    }

    /// Attach the public condition id and neg-risk flag to an existing book
    /// registration. These are hash-verification context only.
    pub fn set_market_context(&mut self, token_id: &str, market: &str, neg_risk: Option<bool>) {
        let require_hash = self.require_hash_verification;
        if let Some(state) = self.states.get_mut(token_id) {
            state.market = Some(market.to_string());
            if let Some(neg_risk) = neg_risk {
                if state.neg_risk.is_some_and(|current| current != neg_risk) {
                    state.hash_context_pending_verification = true;
                    if require_hash {
                        state.hash_verified = false;
                    }
                }
                state.neg_risk = Some(neg_risk);
            }
        }
    }

    /// Update the last public trade price used by the exchange orderbook
    /// hash. The public summary hash uses a market-level last trade price, so
    /// every token belonging to the same condition must receive it. Older
    /// trade observations cannot overwrite a newer snapshot/trade context.
    pub fn set_last_trade_price(
        &mut self,
        token_id: &str,
        price: Decimal,
        exchange_ts_ms: TimestampMs,
    ) {
        let market = self
            .states
            .get(token_id)
            .and_then(|state| state.market.clone());
        let price = price.to_string();
        let mut updated = false;
        if let Some(market) = market {
            for state in self.states.values_mut() {
                if state.market.as_deref() == Some(market.as_str())
                    && state
                        .last_trade_ts_ms
                        .is_none_or(|last| exchange_ts_ms >= last)
                {
                    state.last_trade_price = Some(price.clone());
                    state.last_trade_ts_ms = Some(exchange_ts_ms);
                    updated = true;
                }
            }
        }
        if !updated {
            if let Some(state) = self.states.get_mut(token_id) {
                if state
                    .last_trade_ts_ms
                    .is_none_or(|last| exchange_ts_ms >= last)
                {
                    state.last_trade_price = Some(price);
                    state.last_trade_ts_ms = Some(exchange_ts_ms);
                }
            }
        }
    }

    pub fn apply_snapshot(
        &mut self,
        snapshot: &BookSnapshot,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<ApplyResult, BookError> {
        validate_levels(&snapshot.bids, Side::Buy)?;
        validate_levels(&snapshot.asks, Side::Sell)?;
        if snapshot.exchange_ts_ms > received_ts_ms {
            return Err(BookError::Invalid(format!(
                "snapshot exchange timestamp {} exceeds local receipt {} for {}",
                snapshot.exchange_ts_ms, received_ts_ms, snapshot.token_id
            )));
        }
        if snapshot
            .tick_size
            .is_some_and(|tick| tick <= Decimal::ZERO || tick > Decimal::ONE)
        {
            return Err(BookError::Invalid(
                "snapshot tick size must be within (0, 1]".to_string(),
            ));
        }
        if snapshot
            .min_order_size
            .is_some_and(|minimum| minimum < Decimal::ZERO)
        {
            return Err(BookError::Invalid(
                "snapshot minimum order size must be non-negative".to_string(),
            ));
        }
        let state = self
            .states
            .get_mut(&snapshot.token_id)
            .ok_or_else(|| BookError::Unregistered(snapshot.token_id.clone()))?;

        // Freshness is judged by exchange timestamp and sequence, not by
        // generation: a generation is a per-shard reconnect counter and is not
        // comparable across shards. A full-depth snapshot replaces the book
        // wholesale, so it is safe to accept a provably newer snapshot from a
        // different shard. That is the path that recovers a token after the
        // public feed reassigns it without a generation bump.
        // A sequence is owner-connection evidence. Comparing it across shards
        // lets an older cross-shard snapshot with a numerically higher
        // per-connection sequence overwrite newer depth. Only a same-owner
        // sequence can prove freshness; cross-shard handoff requires a
        // strictly newer exchange timestamp.
        let provably_newer = shard == state.shard
            && match (state.exchange_sequence, snapshot.sequence) {
                (Some(last), Some(next)) => next > last,
                _ => false,
            };
        let newer_timestamp = state
            .exchange_ts_ms
            .is_some_and(|last| snapshot.exchange_ts_ms > last);
        let timestamp_lag = state.exchange_ts_ms.and_then(|last| {
            (snapshot.exchange_ts_ms < last).then_some(last - snapshot.exchange_ts_ms)
        });

        // A timestamp-only repair is insufficient after a known sequence gap.
        // The replacement snapshot must either come from the same owner at or
        // beyond the observed gap sequence, or be from a different owner at a
        // strictly newer exchange timestamp that proves a later full state.
        if let Some(floor) = state.repair_sequence_floor {
            let same_owner_sequence_proves =
                shard == state.shard && snapshot.sequence.is_some_and(|seq| seq >= floor);
            let newer_owner_timestamp_proves = shard != state.shard
                && state
                    .repair_sequence_gap_ts_ms
                    .is_some_and(|gap_ts| snapshot.exchange_ts_ms > gap_ts);
            if !same_owner_sequence_proves && !newer_owner_timestamp_proves {
                self.stats.stale_updates += 1;
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("repair_sequence_floor_unmet".to_string()),
                });
            }
        }

        // The public market feed can deliver the same asset on more than one
        // connection. A non-owning snapshot that is not newer is a duplicate
        // delivery, not a new authority. A provably newer one is a legitimate
        // owner handoff and must be able to recover the book.
        if state.ready && state.shard != shard && !provably_newer && !newer_timestamp {
            self.stats.cross_shard_snapshots += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("cross_shard_snapshot".to_string()),
            });
        }
        // A lower generation from the *owning* shard is a genuinely older
        // reconnect of the same connection and is refused. A different shard
        // is a different authority with its own counter, so it skips this
        // check and is judged by the cross-shard and stale-snapshot guards.
        if shard == state.shard && generation < state.generation {
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_generation_snapshot".to_string()),
            });
        }
        // A repair must not be older than the state it replaces. Skipping
        // this guard while repair_required was true meant the one case that
        // most needs a fresh snapshot accepted an older one, clearing the
        // repair flag with stale data. An equal timestamp is accepted because
        // a full-depth snapshot replaces the book wholesale and cannot be
        // applied twice like a delta can.
        let small_owner_lag = (!state.ready || state.repair_required)
            && shard == state.shard
            && timestamp_lag.is_some_and(|lag| lag <= MAX_REPAIR_TIMESTAMP_LAG_MS);
        if !provably_newer && !small_owner_lag && timestamp_lag.is_some() {
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_snapshot".to_string()),
            });
        }

        state.shard = shard;
        state.generation = generation;
        state.applied_delta_keys.clear();
        state.cross_shard_pending.clear();
        state.bids = levels_to_map(&snapshot.bids, Side::Buy)?;
        state.asks = levels_to_map(&snapshot.asks, Side::Sell)?;
        state.exchange_sequence = snapshot.sequence;
        state.exchange_ts_ms = Some(snapshot.exchange_ts_ms);
        state.received_ts_ms = Some(received_ts_ms);
        state.tick_size = snapshot.tick_size.or(state.tick_size);
        state.min_order_size = snapshot.min_order_size.or(state.min_order_size);
        state.market = snapshot.market.clone().or_else(|| state.market.clone());
        state.neg_risk = snapshot.neg_risk.or(state.neg_risk);
        state.feed_version = snapshot
            .version
            .clone()
            .or_else(|| state.feed_version.clone());
        state.last_trade_price = snapshot
            .last_trade_price
            .clone()
            .or_else(|| state.last_trade_price.clone());
        if snapshot.last_trade_price.is_some() {
            state.last_trade_ts_ms = Some(snapshot.exchange_ts_ms);
        }
        state.ready = true;
        state.repair_required = false;
        state.bbo_verified = false;
        state.repair_sequence_floor = None;
        state.repair_sequence_gap_ts_ms = None;
        state.pending_mismatch = None;
        state.last_update_from_snapshot = true;
        state.version += 1;
        let mut reason = None;
        match verify_snapshot_hash(state, snapshot) {
            Some(true) => {
                self.stats.hash_verified_snapshots =
                    self.stats.hash_verified_snapshots.saturating_add(1);
                state.hash_verified = true;
                state.hash_context_pending_verification = false;
                state.bbo_verified = true;
            }
            Some(false) => {
                self.stats.hash_mismatches = self.stats.hash_mismatches.saturating_add(1);
                state.hash_verified = false;
                state.repair_required = true;
                reason = Some("snapshot_hash_mismatch".to_string());
            }
            None => {
                self.stats.hash_unverified_snapshots =
                    self.stats.hash_unverified_snapshots.saturating_add(1);
                state.hash_verified = false;
                // A full-depth snapshot still establishes the touch even when
                // the exchange hash is unavailable; hash policy controls
                // whether that state can be execution-ready separately.
                state.bbo_verified = true;
                if self.require_hash_verification {
                    reason = Some("snapshot_hash_unverified".to_string());
                }
            }
        }
        if self.require_exchange_sequence && snapshot.sequence.is_none() {
            state.repair_required = true;
            reason = Some("snapshot_sequence_missing".to_string());
        }

        let pending = self.pending.remove(&snapshot.token_id).unwrap_or_default();
        for pending_delta in pending {
            let delta = pending_delta.delta;
            let newer_ts = delta.exchange_ts_ms > snapshot.exchange_ts_ms;
            let newer_seq = match (delta.sequence, snapshot.sequence) {
                (Some(delta_seq), Some(snapshot_seq)) => delta_seq > snapshot_seq,
                _ => false,
            };
            if !newer_ts && !newer_seq {
                // A queued delta at or before the snapshot is already part of
                // the snapshot's full-depth state. Cross-shard queued copies
                // are duplicate public deliveries; same-shard superseded
                // generations are stale reconnects. Neither is a gap.
                if pending_delta.shard != shard {
                    self.stats.cross_shard_deltas += 1;
                } else if pending_delta.generation != generation {
                    self.stats.stale_updates += 1;
                }
                continue;
            }
            if pending_delta.shard == shard && pending_delta.generation != generation {
                // Same shard, superseded reconnect. The fresh snapshot is
                // newer authority; the old queued delta is stale, not
                // cross-shard.
                self.stats.stale_updates += 1;
                continue;
            }
            // A newer queued delta from another shard is genuine content the
            // new owner observed after the snapshot was taken. Merge it by
            // content identity instead of discarding it blindly.
            let delta_had_sequence = delta.sequence.is_some();
            let delta_had_hash = delta.hash.is_some();
            let delta_had_bbo = delta.best_bid.is_some() && delta.best_ask.is_some();
            let result = self.apply_delta(
                &delta,
                pending_delta.received_ts_ms,
                pending_delta.shard,
                pending_delta.generation,
            )?;
            if result.applied {
                self.stats.applied_queued_deltas =
                    self.stats.applied_queued_deltas.saturating_add(1);
                if !delta_had_sequence {
                    self.stats.unsequenced_queued_deltas =
                        self.stats.unsequenced_queued_deltas.saturating_add(1);
                }
                if delta_had_hash {
                    self.stats.hash_present_queued_deltas =
                        self.stats.hash_present_queued_deltas.saturating_add(1);
                }
                if delta_had_bbo {
                    self.stats.bbo_present_queued_deltas =
                        self.stats.bbo_present_queued_deltas.saturating_add(1);
                }
            }
            if result.gap.is_some() {
                return Ok(result);
            }
        }

        Ok(ApplyResult {
            applied: true,
            gap: None,
            reason,
        })
    }

    /// Expire buffered cross-shard deltas whose owner copy did not arrive
    /// inside the reorder window. They indicate content missing from the
    /// owning stream; keep the existing full-depth state as data-readable but
    /// mark it `repair_required` so execution refuses it until a fresh
    /// full-depth snapshot arrives.
    fn expire_cross_shard_for_token(&mut self, token_id: &str, now_ms: TimestampMs) {
        let Some(state) = self.states.get_mut(token_id) else {
            return;
        };
        while let Some(front) = state.cross_shard_pending.front() {
            let expires_at = front.received_ts_ms.saturating_add(CROSS_SHARD_REORDER_MS);
            if now_ms < expires_at {
                break;
            }
            state.cross_shard_pending.pop_front();
            self.stats.cross_shard_unmatched_deltas += 1;
            state.repair_required = true;
        }
    }

    pub fn apply_delta(
        &mut self,
        delta: &BookDelta,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<ApplyResult, BookError> {
        if delta.exchange_ts_ms > received_ts_ms {
            return Err(BookError::Invalid(format!(
                "delta exchange timestamp {} exceeds local receipt {} for {}",
                delta.exchange_ts_ms, received_ts_ms, delta.token_id
            )));
        }
        self.expire_cross_shard_for_token(&delta.token_id, received_ts_ms);
        let state = self
            .states
            .get_mut(&delta.token_id)
            .ok_or_else(|| BookError::Unregistered(delta.token_id.clone()))?;

        // `generation` is a per-shard websocket reconnect counter, so numbers
        // from different shards are independent and are never compared.
        //
        // The public feed duplicates the same asset across connections. The
        // non-owning copy can arrive before or after the owner copy (measured
        // owner-delta distance -218..+217), so it is never applied directly.
        // A bounded reorder buffer holds it until the owner copy proves it a
        // duplicate; only content the owner never delivers expires as
        // unmatched and forces a full-depth repair. Applying interleaved
        // shard streams directly corrupted books and is expressly rejected.
        let cross_shard = state.shard != shard;
        let content_key = delta_content_key(delta);
        if cross_shard {
            self.stats.cross_shard_deltas += 1;
            if state.ready && state.applied_delta_keys.contains(&content_key) {
                self.stats.cross_shard_duplicate_deltas += 1;
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("cross_shard_duplicate".to_string()),
                });
            }
            if state.ready
                && state
                    .exchange_ts_ms
                    .is_some_and(|last| delta.exchange_ts_ms < last)
            {
                // A delayed cross-shard copy older than the owner's accepted
                // state is stale, not new content to buffer.
                self.stats.stale_updates += 1;
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("stale_delta".to_string()),
                });
            }
            if state
                .cross_shard_pending
                .iter()
                .any(|pending| delta_content_key(&pending.delta) == content_key)
            {
                self.stats.cross_shard_duplicate_deltas += 1;
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("cross_shard_duplicate".to_string()),
                });
            }
            if state.ready {
                if state.cross_shard_pending.len() >= MAX_CROSS_SHARD_BUFFER {
                    state.cross_shard_pending.pop_front();
                    self.stats.cross_shard_unmatched_deltas += 1;
                    state.repair_required = true;
                }
                state
                    .cross_shard_pending
                    .push_back(BufferedCrossShardDelta {
                        delta: delta.clone(),
                        received_ts_ms,
                    });
                self.stats.cross_shard_deferred_deltas += 1;
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("cross_shard_deferred".to_string()),
                });
            }
        } else if generation < state.generation {
            // A delayed frame from an older reconnect of the same shard is
            // stale, not a new gap.
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_generation_delta".to_string()),
            });
        } else if generation > state.generation {
            // Adopt the new generation before reporting the gap so later
            // frames from the reconnected socket queue against the new
            // authority instead of each producing another generation gap.
            state.shard = shard;
            state.generation = generation;
            let gap = invalidate_state(
                &mut self.stats,
                state,
                shard,
                generation,
                delta.exchange_ts_ms,
                "generation_change",
                None,
                delta.sequence,
            );
            return Ok(ApplyResult {
                applied: false,
                gap: Some(gap),
                reason: Some("generation_change".to_string()),
            });
        }

        if !cross_shard {
            // The owner copy proves every matching buffered cross-shard copy
            // is a duplicate. Remove it before applying the owner delta.
            if let Some(index) = state
                .cross_shard_pending
                .iter()
                .position(|pending| delta_content_key(&pending.delta) == content_key)
            {
                state.cross_shard_pending.remove(index);
                self.stats.cross_shard_duplicate_deltas += 1;
            }
        }

        if !state.ready {
            let queue = self.pending.entry(delta.token_id.clone()).or_default();
            if queue.len() >= self.pending_limit {
                queue.pop_front();
                self.stats.invalid_updates += 1;
            }
            queue.push_back(PendingDelta {
                delta: delta.clone(),
                received_ts_ms,
                shard,
                generation,
            });
            let gap = Gap {
                token_id: delta.token_id.clone(),
                shard,
                generation,
                reason: "delta_before_snapshot".to_string(),
                exchange_ts_ms: delta.exchange_ts_ms,
                // The book has no snapshot, so there is no expected sequence
                // to report; only the observed one is meaningful.
                expected_sequence: None,
                observed_sequence: delta.sequence,
            };
            self.stats.gaps += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: Some(gap),
                reason: Some("delta_before_snapshot".to_string()),
            });
        }

        // Sequence numbers belong to one connection's stream. A cross-shard
        // delta is supplemental content, so its sequence cannot be compared
        // with the owning shard's high-water mark; its content key and the
        // global exchange timestamp are the applicable guards.
        if !cross_shard {
            if let (Some(seq), Some(last_seq)) = (delta.sequence, state.exchange_sequence) {
                if seq <= last_seq {
                    if changes_are_idempotent(state, &delta.changes) {
                        return Ok(ApplyResult {
                            applied: false,
                            gap: None,
                            reason: Some("idempotent_delta".to_string()),
                        });
                    }
                    self.stats.stale_updates += 1;
                    return Ok(ApplyResult {
                        applied: false,
                        gap: None,
                        reason: Some("stale_delta".to_string()),
                    });
                }
                if seq > last_seq + 1 {
                    // `last_seq + 1` is the first sequence the book needed
                    // and did not get; `seq` is the first one it did get.
                    // Recording both turns "a gap happened" into "exactly
                    // sequences last_seq+1..seq-1 are missing", which is what
                    // a replay needs to know whether a fill or an inventory
                    // change fell inside the hole.
                    let gap = invalidate_state(
                        &mut self.stats,
                        state,
                        shard,
                        generation,
                        delta.exchange_ts_ms,
                        "sequence_gap",
                        Some(last_seq + 1),
                        Some(seq),
                    );
                    return Ok(ApplyResult {
                        applied: false,
                        gap: Some(gap),
                        reason: Some("sequence_gap".to_string()),
                    });
                }
            }
        }

        if let Some(last_ts) = state.exchange_ts_ms {
            if delta.exchange_ts_ms < last_ts {
                if changes_are_idempotent(state, &delta.changes) {
                    return Ok(ApplyResult {
                        applied: false,
                        gap: None,
                        reason: Some("idempotent_delta".to_string()),
                    });
                }
                self.stats.stale_updates += 1;
                if !state.last_update_from_snapshot
                    && last_ts - delta.exchange_ts_ms > MAX_CAUSAL_SERVER_REGRESSION_MS
                {
                    // A live delta that is far older than the last live delta
                    // is an out-of-order feed signal. A full-depth snapshot,
                    // however, is authoritative and may legitimately precede
                    // a late delta by more than the causal window; that delta
                    // is just stale duplicate content.
                    self.stats.server_time_regressions += 1;
                    state.repair_required = true;
                    return Ok(ApplyResult {
                        applied: false,
                        gap: None,
                        reason: Some("server_time_regression".to_string()),
                    });
                }
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("stale_delta".to_string()),
                });
            }
        }

        let (bids, asks) = (&mut state.bids, &mut state.asks);
        apply_changes_to_maps(bids, asks, &delta.changes)?;
        // The exchange uses bid=0 and ask=1 as the explicit empty-side
        // sentinels. A grouped price_change can contain removals that are
        // split across websocket frames, so trust the sentinel and clear the
        // side instead of leaving stale levels behind and creating a false
        // touch mismatch.
        if delta.best_bid == Some(Decimal::ZERO) {
            state.bids.clear();
        }
        if delta.best_ask == Some(Decimal::ONE) {
            state.asks.clear();
        }
        let hash_mismatch = match delta.hash.as_deref() {
            Some(_) => match verify_delta_hash(state, delta) {
                Some(true) => {
                    self.stats.hash_verified_deltas =
                        self.stats.hash_verified_deltas.saturating_add(1);
                    state.hash_verified = true;
                    state.hash_context_pending_verification = false;
                    false
                }
                Some(false) => {
                    self.stats.hash_mismatches = self.stats.hash_mismatches.saturating_add(1);
                    state.hash_verified = false;
                    state.repair_required = true;
                    true
                }
                None => {
                    self.stats.hash_unverified_deltas =
                        self.stats.hash_unverified_deltas.saturating_add(1);
                    state.hash_verified = false;
                    false
                }
            },
            None => {
                self.stats.hash_unverified_deltas =
                    self.stats.hash_unverified_deltas.saturating_add(1);
                state.hash_verified = false;
                false
            }
        };
        let mismatch = !touch_matches(state, delta.best_bid, delta.best_ask);
        state.bbo_verified = delta.best_bid.is_some() && delta.best_ask.is_some() && !mismatch;
        if self.require_exchange_sequence && delta.sequence.is_none() {
            state.repair_required = true;
        }
        if delta.best_bid.is_some() && delta.best_ask.is_some() && !mismatch {
            self.stats.bbo_verified_deltas = self.stats.bbo_verified_deltas.saturating_add(1);
        }
        if mismatch {
            // Count every mismatching delta for the diagnostic ratio, but do
            // not promote it to `repair_required` until it has survived the
            // debounce window. A single frame is not proof of divergence.
            self.stats.touch_mismatches += 1;
            if let Some(pending) = &state.pending_mismatch {
                if received_ts_ms.saturating_sub(pending.since_ms) >= MISMATCH_DEBOUNCE_MS {
                    state.repair_required = true;
                }
            } else {
                state.pending_mismatch = Some(PendingMismatch {
                    since_ms: received_ts_ms,
                    exchange_ts_ms: delta.exchange_ts_ms,
                });
            }
        } else {
            // The reconstructed touch agrees with the exchange again. Any
            // pending transient mismatch is resolved; a promoted repair still
            // requires a fresh full-depth snapshot.
            state.pending_mismatch = None;
        }
        if !cross_shard {
            state.exchange_sequence = delta.sequence.or(state.exchange_sequence);
        }
        state.exchange_ts_ms = Some(delta.exchange_ts_ms);
        state.received_ts_ms = Some(received_ts_ms);
        state.last_update_from_snapshot = false;
        state.version += delta.changes.len() as u64;
        state.applied_delta_keys.push_back(content_key);
        while state.applied_delta_keys.len() > MAX_APPLIED_DELTA_KEYS {
            state.applied_delta_keys.pop_front();
        }
        Ok(ApplyResult {
            applied: true,
            gap: None,
            reason: if hash_mismatch {
                Some("hash_mismatch".to_string())
            } else if mismatch {
                Some("touch_mismatch".to_string())
            } else {
                state.repair_required.then(|| "touch_mismatch".to_string())
            },
        })
    }

    pub fn apply_tick_size_change(
        &mut self,
        change: &TickSizeChange,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<ApplyResult, BookError> {
        if change.exchange_ts_ms > received_ts_ms {
            return Err(BookError::Invalid(format!(
                "tick change exchange timestamp {} exceeds local receipt {} for {}",
                change.exchange_ts_ms, received_ts_ms, change.token_id
            )));
        }
        if change.new_tick_size <= Decimal::ZERO || change.new_tick_size > Decimal::ONE {
            return Err(BookError::Invalid(
                "new tick size must be within (0, 1]".to_string(),
            ));
        }
        if change
            .old_tick_size
            .is_some_and(|tick| tick <= Decimal::ZERO || tick > Decimal::ONE)
        {
            return Err(BookError::Invalid(
                "old tick size must be within (0, 1]".to_string(),
            ));
        }
        let state = self
            .states
            .get_mut(&change.token_id)
            .ok_or_else(|| BookError::Unregistered(change.token_id.clone()))?;
        // Tick size is global market metadata, but only the owning shard may
        // advance the book's exchange clock. Applying a non-owning shard's
        // tick change would set `exchange_ts_ms` past deltas the real owner
        // is still delivering, turning genuine owner updates into
        // `stale_delta` drops. The owner receives the same global change, and
        // a repair snapshot carries `tick_size` itself.
        if change
            .old_tick_size
            .zip(state.tick_size)
            .is_some_and(|(old, current)| old != current)
        {
            return Err(BookError::Invalid(format!(
                "old tick size does not match the current public tick for {}",
                change.token_id
            )));
        }
        if state.shard != shard {
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("cross_shard_tick_change".to_string()),
            });
        }
        if generation < state.generation
            || state
                .exchange_ts_ms
                .is_some_and(|last| change.exchange_ts_ms < last)
        {
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_tick_change".to_string()),
            });
        }
        state.tick_size = Some(change.new_tick_size);
        state.exchange_ts_ms = Some(change.exchange_ts_ms);
        state.received_ts_ms = Some(received_ts_ms);
        state.last_update_from_snapshot = false;
        state.hash_context_pending_verification = true;
        if self.require_hash_verification {
            // The hash payload includes tick_size. Until a later snapshot or
            // delta proves the new context, the book is not execution-ready.
            state.hash_verified = false;
        }
        state.version += 1;
        let unaligned_levels = state
            .bids
            .keys()
            .chain(state.asks.keys())
            .any(|price| *price % change.new_tick_size != Decimal::ZERO);
        if unaligned_levels {
            state.repair_required = true;
        }
        Ok(ApplyResult {
            applied: true,
            gap: None,
            reason: unaligned_levels.then(|| "tick_size_unaligned_levels".to_string()),
        })
    }

    /// Promote any touch mismatch that has survived the debounce window.
    ///
    /// Called once at the end of a replay/coverage scan so a mismatch on a
    /// token that never receives another delta cannot remain a silent pending
    /// state forever. Returns the token and the exact time the debounce
    /// expired, so coverage accounting can open the repair interval at the
    /// correct point rather than at the end of the scan.
    /// Returns `(token, promotion_time, evidence_exchange_ts)`. The third
    /// value lets coverage decide whether the promoted defect existed inside
    /// an exchange-time active window even when promotion itself happens after
    /// a close.
    pub fn flush_pending_mismatches(
        &mut self,
        now_ms: TimestampMs,
    ) -> Vec<(String, TimestampMs, TimestampMs)> {
        let mut promoted = Vec::new();
        for state in self.states.values_mut() {
            let mut earliest_cross_expiry: Option<(TimestampMs, TimestampMs)> = None;
            while let Some(front) = state.cross_shard_pending.front() {
                let expires_at = front.received_ts_ms.saturating_add(CROSS_SHARD_REORDER_MS);
                if now_ms < expires_at {
                    break;
                }
                let evidence_exchange_ts = front.delta.exchange_ts_ms;
                state.cross_shard_pending.pop_front();
                self.stats.cross_shard_unmatched_deltas += 1;
                state.repair_required = true;
                earliest_cross_expiry = Some(match earliest_cross_expiry {
                    Some((earliest, _)) if earliest <= expires_at => {
                        (earliest, earliest_cross_expiry.unwrap().1)
                    }
                    _ => (expires_at, evidence_exchange_ts),
                });
            }
            if let Some((expires_at, evidence_exchange_ts)) = earliest_cross_expiry {
                promoted.push((state.token_id.clone(), expires_at, evidence_exchange_ts));
            }
            if let Some(pending) = state.pending_mismatch.take() {
                let promoted_at = pending.since_ms.saturating_add(MISMATCH_DEBOUNCE_MS);
                if now_ms >= promoted_at {
                    state.repair_required = true;
                    promoted.push((state.token_id.clone(), promoted_at, pending.exchange_ts_ms));
                } else {
                    // This is the end-of-stream flush: no later event can
                    // confirm or resolve the pending touch. Keeping the leg
                    // execution-ready would let coverage report replay
                    // fidelity while execution refuses the book. Promote the
                    // mismatch at the scan end instead.
                    state.repair_required = true;
                    promoted.push((state.token_id.clone(), now_ms, pending.exchange_ts_ms));
                }
            }
        }
        promoted
    }

    /// Invalidate a book from a persisted journal `Gap`, preserving the
    /// expected/observed sequence evidence needed to reject a stale snapshot
    /// repair during replay.
    pub fn invalidate_gap(&mut self, gap: &Gap) -> Result<(), BookError> {
        let state = self
            .states
            .get_mut(&gap.token_id)
            .ok_or_else(|| BookError::Unregistered(gap.token_id.clone()))?;
        invalidate_state(
            &mut self.stats,
            state,
            gap.shard,
            gap.generation,
            gap.exchange_ts_ms,
            &gap.reason,
            gap.expected_sequence,
            gap.observed_sequence,
        );
        Ok(())
    }

    pub fn invalidate(&mut self, token_id: &str, reason: &str) -> Result<(), BookError> {
        let state = self
            .states
            .get_mut(token_id)
            .ok_or_else(|| BookError::Unregistered(token_id.to_string()))?;
        let ts = state.exchange_ts_ms.unwrap_or(0);
        let shard = state.shard;
        let generation = state.generation;
        invalidate_state(
            &mut self.stats,
            state,
            shard,
            generation,
            ts,
            reason,
            state.exchange_sequence.map(|seq| seq + 1),
            None,
        );
        Ok(())
    }

    pub fn snapshot(&self, token_id: &str) -> Option<BookView> {
        let state = self.states.get(token_id)?;
        let bids = if state.ready {
            state
                .bids
                .iter()
                .rev()
                .map(|(price, size)| Level {
                    price: *price,
                    size: *size,
                })
                .collect()
        } else {
            Vec::new()
        };
        let asks = if state.ready {
            state
                .asks
                .iter()
                .map(|(price, size)| Level {
                    price: *price,
                    size: *size,
                })
                .collect()
        } else {
            Vec::new()
        };
        Some(BookView {
            token_id: state.token_id.clone(),
            shard: state.shard,
            generation: state.generation,
            ready: state.ready,
            repair_required: self.state_repair_required(state),
            version: state.version,
            best_bid: bids.first().map(|level| level.price),
            best_ask: asks.first().map(|level| level.price),
            bids,
            asks,
            exchange_sequence: state.exchange_sequence,
            exchange_ts_ms: state.exchange_ts_ms,
            received_ts_ms: state.received_ts_ms,
            tick_size: state.tick_size,
            min_order_size: state.min_order_size,
            fee_schedule: state.fee_schedule.clone(),
            bbo_verified: state.bbo_verified,
            pending_mismatch: state.pending_mismatch.is_some(),
            execution_ready: self.state_execution_ready(state),
        })
    }

    /// Cheap health projection used by the streaming coverage scan. Unlike
    /// [`Self::snapshot`], it does not clone the full bid/ask depth.
    pub fn book_status(&self, token_id: &str) -> Option<BookStatus> {
        let state = self.states.get(token_id)?;
        Some(BookStatus {
            ready: state.ready,
            repair_required: self.state_repair_required(state),
            execution_ready: self.state_execution_ready(state),
        })
    }

    /// O(1) copy of the aggregate counters. [`Self::stats`] additionally
    /// recomputes population gauges across every registered token.
    pub fn counters(&self) -> BookStats {
        self.stats.clone()
    }

    fn state_repair_required(&self, state: &BookState) -> bool {
        state.repair_required
            || (self.require_hash_verification && !state.hash_verified)
            || (self.require_exchange_sequence && state.exchange_sequence.is_none())
    }

    fn state_execution_ready(&self, state: &BookState) -> bool {
        state.ready
            && !state.repair_required
            && state.pending_mismatch.is_none()
            && (!self.require_hash_verification || (state.hash_verified && state.bbo_verified))
            && (!self.require_exchange_sequence || state.exchange_sequence.is_some())
    }

    /// Number of books that can actually be used by the execution simulator
    /// under the current policy. This is stricter than `ready_tokens`: a
    /// structurally complete book with a missing/unverified hash is not
    /// execution-usable when hash verification is required.
    pub fn execution_ready_tokens(&self) -> usize {
        self.states
            .values()
            .filter(|state| self.state_execution_ready(state))
            .count()
    }

    pub fn is_registered(&self, token_id: &str) -> bool {
        self.states.contains_key(token_id)
    }

    pub fn stats(&self) -> BookStats {
        BookStats {
            registered_tokens: self.states.len(),
            ready_tokens: self.states.values().filter(|state| state.ready).count(),
            pending_deltas: self.pending.values().map(VecDeque::len).sum(),
            hash_context_pending_tokens: self
                .states
                .values()
                .filter(|state| state.hash_context_pending_verification)
                .count(),
            ..self.stats
        }
    }
}

fn hash_decimal<H: Hasher>(value: Decimal, state: &mut H) {
    value.mantissa().hash(state);
    value.scale().hash(state);
}

fn hash_optional_decimal<H: Hasher>(value: Option<Decimal>, state: &mut H) {
    match value {
        Some(value) => {
            1u8.hash(state);
            hash_decimal(value, state);
        }
        None => 0u8.hash(state),
    }
}

/// Stable 64-bit content key for a public delta.
///
/// The public feed's own `hash` identifies the resulting book state when it
/// is present. When it is absent (the pilot journal has `sequence = null` and
/// no hash on most deltas) the key is derived from every payload field that
/// changes or validates the book, so an identical duplicate delivery produces
/// the same key while a genuinely new update does not.
fn delta_content_key(delta: &BookDelta) -> u64 {
    let mut hasher = DefaultHasher::new();
    delta.token_id.hash(&mut hasher);
    delta.exchange_ts_ms.hash(&mut hasher);
    delta.sequence.hash(&mut hasher);
    delta.hash.hash(&mut hasher);
    hash_optional_decimal(delta.best_bid, &mut hasher);
    hash_optional_decimal(delta.best_ask, &mut hasher);
    delta.changes.len().hash(&mut hasher);
    for change in &delta.changes {
        let side = match change.side {
            Side::Buy => 0u8,
            Side::Sell => 1u8,
        };
        side.hash(&mut hasher);
        hash_decimal(change.price, &mut hasher);
        hash_decimal(change.size, &mut hasher);
    }
    hasher.finish()
}

fn touch_matches(state: &BookState, best_bid: Option<Decimal>, best_ask: Option<Decimal>) -> bool {
    let bid_ok = match normalize_best_bid(best_bid) {
        Some(expected) => state.bids.keys().next_back().copied() == Some(expected),
        None => !(best_bid == Some(Decimal::ZERO) && !state.bids.is_empty()),
    };
    let ask_ok = match normalize_best_ask(best_ask) {
        Some(expected) => state.asks.keys().next().copied() == Some(expected),
        None => !(best_ask == Some(Decimal::ONE) && !state.asks.is_empty()),
    };
    bid_ok && ask_ok
}

#[allow(clippy::too_many_arguments)]
fn invalidate_state(
    stats: &mut BookStats,
    state: &mut BookState,
    shard: u32,
    generation: u64,
    exchange_ts_ms: TimestampMs,
    reason: &str,
    expected_sequence: Option<u64>,
    observed_sequence: Option<u64>,
) -> Gap {
    state.ready = false;
    state.repair_required = true;
    state.hash_verified = false;
    if let Some(evidence_sequence) = observed_sequence.or(expected_sequence) {
        state.repair_sequence_floor = Some(
            state
                .repair_sequence_floor
                .map_or(evidence_sequence, |floor| floor.max(evidence_sequence)),
        );
        state.repair_sequence_gap_ts_ms = Some(exchange_ts_ms);
    }
    state.pending_mismatch = None;
    state.last_update_from_snapshot = false;
    state.version += 1;
    stats.gaps += 1;
    Gap {
        token_id: state.token_id.clone(),
        shard,
        generation,
        reason: reason.to_string(),
        exchange_ts_ms,
        expected_sequence,
        observed_sequence,
    }
}

fn levels_to_map(levels: &[Level], side: Side) -> Result<BTreeMap<Decimal, Decimal>, BookError> {
    let mut out = BTreeMap::new();
    for level in levels {
        if level.size.is_zero() {
            continue;
        }
        if out.insert(level.price, level.size).is_some() {
            return Err(BookError::Invalid(format!(
                "duplicate {} price {}",
                side_name(side),
                level.price
            )));
        }
    }
    Ok(out)
}

fn side_name(side: Side) -> &'static str {
    match side {
        Side::Buy => "bid",
        Side::Sell => "ask",
    }
}

fn apply_changes_to_maps(
    bids: &mut BTreeMap<Decimal, Decimal>,
    asks: &mut BTreeMap<Decimal, Decimal>,
    changes: &[LevelChange],
) -> Result<(), BookError> {
    for change in changes {
        if change.price < Decimal::ZERO || change.price > Decimal::ONE {
            return Err(BookError::Invalid(
                "level price must be within [0, 1]".to_string(),
            ));
        }
        if change.size < Decimal::ZERO {
            return Err(BookError::Invalid(
                "level size must be non-negative".to_string(),
            ));
        }
        let side = match change.side {
            Side::Buy => &mut *bids,
            Side::Sell => &mut *asks,
        };
        if change.size.is_zero() {
            side.remove(&change.price);
        } else {
            side.insert(change.price, change.size);
        }
    }
    Ok(())
}

#[derive(Serialize)]
struct HashLevel {
    price: String,
    size: String,
}

/// Exact public CLOB orderbook summary hash payload. Field order is
/// load-bearing: the exchange's SHA-1 is computed over this compact JSON
/// object, with `hash` set to the empty string. Optional `version` is emitted
/// only when the exchange supplied it.
#[derive(Serialize)]
struct OrderbookHashPayload<'a> {
    market: &'a str,
    asset_id: &'a str,
    timestamp: String,
    hash: &'a str,
    bids: Vec<HashLevel>,
    asks: Vec<HashLevel>,
    min_order_size: String,
    tick_size: String,
    neg_risk: bool,
    last_trade_price: &'a str,
    #[serde(skip_serializing_if = "Option::is_none")]
    version: Option<&'a str>,
}

/// Reconstruct the exchange's server-compatible orderbook summary hash.
/// Returns `None` when any field required by the hash is unknown; callers
/// must never treat unknown as a pass.
#[allow(clippy::too_many_arguments)]
fn orderbook_summary_hash(
    market: &str,
    asset_id: &str,
    exchange_ts_ms: TimestampMs,
    bids: &[Level],
    asks: &[Level],
    min_order_size: Option<Decimal>,
    tick_size: Option<Decimal>,
    neg_risk: Option<bool>,
    last_trade_price: Option<&str>,
    version: Option<&str>,
) -> Option<String> {
    let (min_order_size, tick_size, neg_risk, last_trade_price) =
        (min_order_size?, tick_size?, neg_risk?, last_trade_price?);
    let mut bids = bids.to_vec();
    bids.sort_by_key(|level| level.price);
    let mut asks = asks.to_vec();
    asks.sort_by_key(|level| std::cmp::Reverse(level.price));
    let payload = OrderbookHashPayload {
        market,
        asset_id,
        timestamp: exchange_ts_ms.to_string(),
        hash: "",
        bids: bids
            .into_iter()
            .map(|level| HashLevel {
                price: level.price.to_string(),
                size: level.size.to_string(),
            })
            .collect(),
        asks: asks
            .into_iter()
            .map(|level| HashLevel {
                price: level.price.to_string(),
                size: level.size.to_string(),
            })
            .collect(),
        min_order_size: min_order_size.to_string(),
        tick_size: tick_size.to_string(),
        neg_risk,
        last_trade_price,
        version,
    };
    let encoded = serde_json::to_vec(&payload).ok()?;
    Some(hex::encode(Sha1::digest(encoded)))
}

fn state_levels(state: &BookState) -> (Vec<Level>, Vec<Level>) {
    let bids = state
        .bids
        .iter()
        .map(|(price, size)| Level {
            price: *price,
            size: *size,
        })
        .collect();
    let asks = state
        .asks
        .iter()
        .rev()
        .map(|(price, size)| Level {
            price: *price,
            size: *size,
        })
        .collect();
    (bids, asks)
}

fn verify_snapshot_hash(state: &BookState, snapshot: &BookSnapshot) -> Option<bool> {
    let expected = snapshot.hash.as_deref()?;
    let market = snapshot.market.as_deref().or(state.market.as_deref())?;
    let (bids, asks) = (&snapshot.bids, &snapshot.asks);
    let actual = orderbook_summary_hash(
        market,
        &snapshot.token_id,
        snapshot.exchange_ts_ms,
        bids,
        asks,
        snapshot.min_order_size.or(state.min_order_size),
        snapshot.tick_size.or(state.tick_size),
        snapshot.neg_risk.or(state.neg_risk),
        snapshot
            .last_trade_price
            .as_deref()
            .or(state.last_trade_price.as_deref()),
        snapshot
            .version
            .as_deref()
            .or(state.feed_version.as_deref()),
    )?;
    Some(actual.eq_ignore_ascii_case(expected))
}

fn verify_delta_hash(state: &BookState, delta: &BookDelta) -> Option<bool> {
    let expected = delta.hash.as_deref()?;
    let (bids, asks) = state_levels(state);
    let actual = orderbook_summary_hash(
        state.market.as_deref()?,
        &delta.token_id,
        delta.exchange_ts_ms,
        &bids,
        &asks,
        state.min_order_size,
        state.tick_size,
        state.neg_risk,
        state.last_trade_price.as_deref(),
        state.feed_version.as_deref(),
    )?;
    Some(actual.eq_ignore_ascii_case(expected))
}

fn normalize_best_bid(value: Option<Decimal>) -> Option<Decimal> {
    value.filter(|price| *price > Decimal::ZERO)
}

fn normalize_best_ask(value: Option<Decimal>) -> Option<Decimal> {
    value.filter(|price| *price < Decimal::ONE)
}

fn changes_are_idempotent(state: &BookState, changes: &[LevelChange]) -> bool {
    if changes.is_empty() {
        return false;
    }
    changes.iter().all(|change| {
        let side = match change.side {
            Side::Buy => &state.bids,
            Side::Sell => &state.asks,
        };
        match side.get(&change.price).copied() {
            Some(current) => current == change.size,
            None => change.size.is_zero(),
        }
    })
}

pub(crate) fn validate_levels(levels: &[Level], side: Side) -> Result<(), BookError> {
    let mut seen = std::collections::BTreeSet::new();
    for level in levels {
        if level.price < Decimal::ZERO || level.price > Decimal::ONE {
            return Err(BookError::Invalid(
                "level price must be within [0, 1]".to_string(),
            ));
        }
        if level.size < Decimal::ZERO {
            return Err(BookError::Invalid(
                "level size must be non-negative".to_string(),
            ));
        }
        if !seen.insert(level.price) {
            return Err(BookError::Invalid(format!(
                "duplicate {} price {}",
                side_name(side),
                level.price
            )));
        }
    }
    Ok(())
}
