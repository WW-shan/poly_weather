use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub type TimestampMs = i64;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct OutcomeLeg {
    pub token_id: String,
    pub outcome_index: u32,
    pub label: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct FeeSchedule {
    pub rate: Decimal,
    pub exponent: u32,
    pub taker_only: bool,
    pub rebate_rate: Option<Decimal>,
    pub fees_enabled: bool,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct MarketMetadata {
    pub condition_id: String,
    pub event_slug: String,
    pub slug: String,
    pub question: String,
    pub active: bool,
    pub closed: bool,
    pub accepting_orders: bool,
    pub end_time_ms: Option<TimestampMs>,
    pub tick_size: Option<Decimal>,
    pub min_order_size: Option<Decimal>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub neg_risk: Option<bool>,
    pub fee_schedule: Option<FeeSchedule>,
    pub outcomes: Vec<OutcomeLeg>,
    pub observed_at_ms: TimestampMs,
    pub source: String,
}

impl FeeSchedule {
    /// Validate public fee fields at a journal/API boundary. A malformed
    /// schedule is unknown, not a zero fee.
    pub fn validate(&self) -> Result<(), String> {
        if self.rate < Decimal::ZERO || self.rate > Decimal::ONE {
            return Err("fee rate must be within [0, 1]".to_string());
        }
        if self
            .rebate_rate
            .is_some_and(|rebate| rebate < Decimal::ZERO || rebate > Decimal::ONE)
        {
            return Err("fee rebate rate must be within [0, 1]".to_string());
        }
        if self.source.trim().is_empty() {
            return Err("fee schedule must name its source".to_string());
        }
        Ok(())
    }
}

impl MarketMetadata {
    /// Validate the public market fields that execution and readiness rely on.
    /// Missing tick/min/fee values remain unknown, but present invalid values
    /// are rejected before they can be labelled metadata-complete.
    pub fn validate(&self) -> Result<(), String> {
        if self.condition_id.trim().is_empty() {
            return Err("market condition id is empty".to_string());
        }
        if self.outcomes.is_empty() {
            return Err("market has no outcome legs".to_string());
        }
        let mut tokens = std::collections::BTreeSet::new();
        let mut indices = std::collections::BTreeSet::new();
        for leg in &self.outcomes {
            if leg.token_id.trim().is_empty() {
                return Err(format!(
                    "market {} has an empty outcome token id",
                    self.condition_id
                ));
            }
            if !tokens.insert(leg.token_id.as_str()) {
                return Err(format!(
                    "market {} has duplicate outcome token id {}",
                    self.condition_id, leg.token_id
                ));
            }
            if !indices.insert(leg.outcome_index) {
                return Err(format!(
                    "market {} has duplicate outcome index {}",
                    self.condition_id, leg.outcome_index
                ));
            }
        }
        if self
            .tick_size
            .is_some_and(|tick| tick <= Decimal::ZERO || tick > Decimal::ONE)
        {
            return Err("tick size must be within (0, 1]".to_string());
        }
        if self
            .min_order_size
            .is_some_and(|minimum| minimum < Decimal::ZERO)
        {
            return Err("minimum order size must be non-negative".to_string());
        }
        if let Some(fee_schedule) = &self.fee_schedule {
            fee_schedule.validate()?;
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum Side {
    Buy,
    Sell,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Level {
    pub price: Decimal,
    pub size: Decimal,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LevelChange {
    pub price: Decimal,
    pub size: Decimal,
    pub side: Side,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct BookSnapshot {
    pub token_id: String,
    pub exchange_ts_ms: TimestampMs,
    pub sequence: Option<u64>,
    pub hash: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub market: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub neg_risk: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub version: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_trade_price: Option<String>,
    pub bids: Vec<Level>,
    pub asks: Vec<Level>,
    pub tick_size: Option<Decimal>,
    pub min_order_size: Option<Decimal>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct BookDelta {
    pub token_id: String,
    pub exchange_ts_ms: TimestampMs,
    pub sequence: Option<u64>,
    #[serde(default)]
    pub hash: Option<String>,
    #[serde(default)]
    pub best_bid: Option<Decimal>,
    #[serde(default)]
    pub best_ask: Option<Decimal>,
    pub changes: Vec<LevelChange>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TickSizeChange {
    pub token_id: String,
    pub exchange_ts_ms: TimestampMs,
    pub old_tick_size: Option<Decimal>,
    pub new_tick_size: Decimal,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum PublicTradeSource {
    #[default]
    Unknown,
    ClobWs,
    DataApi,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PublicTrade {
    pub token_id: String,
    pub exchange_ts_ms: TimestampMs,
    pub price: Decimal,
    pub size: Decimal,
    pub side: Side,
    pub trade_id: Option<String>,
    #[serde(default)]
    pub source: PublicTradeSource,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Gap {
    pub token_id: String,
    pub shard: u32,
    pub generation: u64,
    pub reason: String,
    pub exchange_ts_ms: TimestampMs,
    /// Exchange sequence the book expected next, when the gap was detected by
    /// a sequence jump. `None` for gaps whose cause is not a sequence jump
    /// (for example `delta_before_snapshot`).
    ///
    /// `skip_serializing_if` is load-bearing: `JournalRecord::record_hash` is a
    /// SHA-256 over the canonical JSON of the record, so a field that
    /// serialized as `null` would change the bytes of every already-written
    /// gap record and invalidate the hash chain of the existing journals.
    /// Omitting the key keeps old records byte-identical.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub expected_sequence: Option<u64>,
    /// Exchange sequence actually observed, i.e. the first sequence that was
    /// received after the hole. `expected_sequence..observed_sequence` is the
    /// exact span that was lost, so a replay can quantify the missing depth
    /// and know whether a fill or inventory event fell inside the hole.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub observed_sequence: Option<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TradeSweepEvent {
    pub started_at_ms: TimestampMs,
    pub ended_at_ms: TimestampMs,
    pub conditions: usize,
    pub succeeded: usize,
    pub failed: usize,
    pub pages: u64,
    pub trades_written: u64,
    pub invalid_rows: u64,
    pub complete: bool,
    /// True when the per-condition page cap was reached before the checkpoint
    /// boundary. A truncated sweep cannot establish trade completeness.
    /// Omitted while false so old journal records keep their canonical hash.
    #[serde(default, skip_serializing_if = "is_false")]
    pub truncated: bool,
    /// True when at least one condition's sweep was aborted by the shutdown
    /// flag before it reached the checkpoint boundary. An interrupted sweep is
    /// not a truncation: nothing the API already delivered was lost, so this
    /// must not be counted toward `truncated` or force `complete` false for
    /// reasons unrelated to data loss. Omitted while false so old journal
    /// records keep their canonical hash.
    #[serde(default, skip_serializing_if = "is_false")]
    pub interrupted: bool,
    /// Pre-session trade rows the API returned for an in-scope token whose
    /// exchange timestamp predates the session start. They are outside the
    /// replay window and are excluded from this pass. An in-window row whose
    /// timestamp is below the checkpoint-overlap floor is *not* counted here;
    /// it is journaled and deduplicated by identity. The count is retained as
    /// evidence and omitted while zero so old records keep their canonical
    /// hash.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub dropped_below_since_ms: u64,
    /// Trade rows suppressed by the write-side deduplicator because the same
    /// canonical trade ID had already been journaled, or because a repeated
    /// ambiguous-identity occurrence was already covered by an earlier sweep.
    /// Omitted while zero so old journal records keep their canonical hash.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub dedup_suppressed: u64,
    /// In-scope trade rows that carried no canonical `trade_id`. Their
    /// identities are necessarily inferred from the payload tuple plus a
    /// per-sweep occurrence ordinal, so this count makes that ambiguity
    /// visible instead of silently treating the rows as canonical.
    /// Omitted while zero so old journal records keep their canonical hash.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub ambiguous_identity_rows: u64,
    /// Rows returned by a condition-scoped trade sweep for tokens outside that
    /// condition's token set. They are deliberately excluded from pagination
    /// boundaries, but the count is journaled so the filtering is auditable.
    /// Omitted while zero so old journal records keep their canonical hash.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub out_of_scope_rows: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Heartbeat {
    pub received_at_ms: TimestampMs,
    pub registered_tokens: usize,
    pub ready_tokens: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RestRepair {
    pub shard: u32,
    /// Requested token IDs. The historical field name is retained for serde
    /// compatibility with existing journals.
    pub token_ids: Vec<String>,
    pub received_at_ms: TimestampMs,
    #[serde(default)]
    pub trigger: Option<String>,
    pub ok: bool,
    pub error: Option<String>,
    /// Token IDs actually returned by the REST response, including any that
    /// could not be journaled. Omitted while empty to preserve old record
    /// hashes.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub returned_token_ids: Vec<String>,
    /// Token IDs whose returned full-depth snapshot was durably journaled and
    /// applied to the live ready set. This is the repair evidence readiness
    /// consumes; `ok=true` with no applied snapshot proves nothing.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub applied_token_ids: Vec<String>,
}

/// A reassignment of tokens to websocket shards while the session runs.
///
/// Shards are planned from measured per-token activity (ADR-069): a
/// connection that carries more than the per-connection throughput limit
/// falls into a backlog that reconnecting cannot clear, and traffic is
/// concentrated in a few markets, so equal-count shards still overload. This
/// record makes a reassignment visible in replay: the tokens that moved and
/// the plan that moved them, with the shard ids that were retired and
/// created. The gap and repair records that follow are the ordinary cost.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShardRebalance {
    pub observed_at_ms: TimestampMs,
    /// Per-token activity weight (peak websocket book-delta records in one
    /// activity bucket over the measurement window) that produced the plan.
    pub token_weights: BTreeMap<String, u64>,
    /// Weight ceiling the plan was built against.
    pub max_weight_per_shard: u64,
    /// Shard ids retired by this rebalance. Their connections are stopped;
    /// each records its own gap and reconnect/repair.
    pub retired_shards: Vec<u32>,
    /// Shard ids created by this rebalance, in plan order.
    pub created_shards: Vec<u32>,
    /// The plan itself: one entry per created shard, each listing its tokens.
    pub plan: Vec<Vec<String>>,
    /// Why the shards were retired: `connection_budget`, `activity`,
    /// `latency_split`, or `lifecycle_retire`. Omitted on older journals.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
    /// Tokens deliberately excluded from the replacement plan because their
    /// condition reached an exact terminal close. Omitted for ordinary
    /// activity/latency rebalances that keep every token subscribed.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub retired_tokens: Vec<String>,
    /// Conditions whose exact terminal close caused this retirement. Empty
    /// for ordinary activity/latency rebalances.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub condition_ids: Vec<String>,
    /// Token-count cap applied to the created shards. A latency split uses a
    /// smaller cap than ordinary activity packing. Omitted on older journals.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_tokens_per_shard: Option<usize>,
    /// Activity bucket width used for `token_weights`. Omitted on older
    /// journals, whose weights covered the whole rebalance interval.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activity_bucket_ms: Option<u64>,
    /// Number of buckets retained in the rolling peak window.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activity_window_buckets: Option<usize>,
}

/// One point-in-time catalog observation. This is deliberately separate from
/// an admitted `MembershipEpoch`: a poll can be incomplete because the page was
/// truncated, a row was malformed, or duplicate conditions disagreed. Keeping
/// the observation in the append-only journal makes that incompleteness
/// auditable even when the next poll recovers.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CatalogPollEvent {
    pub observed_at_ms: TimestampMs,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_sha256: Option<String>,
    pub admitted_markets: usize,
    pub admitted_legs: usize,
    pub conflicting_conditions: usize,
    pub truncated: bool,
    /// Present when the poll itself failed (transport, HTTP, decode, or
    /// timeout). Such a poll observed no catalog and can never be complete.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    /// True only when the complete fetched page parsed without quarantine and
    /// no configured market limit discarded rows.
    pub complete: bool,
    /// Which pagination path produced the catalog observation. Omitted for
    /// keyset records so existing journal bytes and hashes remain unchanged.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pagination: Option<String>,
}

impl CatalogPollEvent {
    /// A complete poll must not contradict its own completeness bit. The
    /// writer sets `complete=false` for failed, truncated, conflicting, or
    /// non-keyset pages; the reader re-checks these fields so a corrupt or
    /// legacy record cannot create a synthetic complete catalog observation.
    pub fn complete_evidence_consistent(&self) -> bool {
        self.complete
            && self.error.is_none()
            && !self.truncated
            && self.conflicting_conditions == 0
            && self.pagination.is_none()
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Reconnect {
    pub shard: u32,
    pub generation: u64,
    pub reason: String,
    pub received_at_ms: TimestampMs,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LifecycleState {
    Active,
    Closed,
    Inactive,
    Resolved,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LifecycleEvent {
    pub condition_id: String,
    pub state: LifecycleState,
    pub exchange_ts_ms: TimestampMs,
    pub source: String,
}

/// The only public event that may clear simulated inventory as an exact
/// settlement. A generic "gamma" or test label is not sufficient authority.
pub const EXACT_PUBLIC_SETTLEMENT_SOURCE: &str = "gamma_closedTime_uma_resolved";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SettlementEvent {
    pub condition_id: String,
    pub winning_token_id: String,
    pub resolved_at_ms: TimestampMs,
    pub source: String,
}

fn is_zero(value: &u64) -> bool {
    *value == 0
}

fn is_false(value: &bool) -> bool {
    !*value
}

/// Payload tuple that distinguishes an ambiguous trade row from other rows
/// with a different token, timestamp, price, size, or side.
///
/// This tuple is deliberately **not** a complete trade identity: without a
/// canonical `trade_id`, two genuinely distinct fills can share every field.
/// A deduplicator must pair this key with [`trade_occurrence_key`] and a
/// per-payload high-water mark across overlapping sweeps.
pub fn trade_payload_key(trade: &PublicTrade) -> String {
    format!(
        "{}|{}|{}|{}|{:?}",
        trade.token_id,
        trade.exchange_ts_ms,
        trade.price.normalize(),
        trade.size.normalize(),
        trade.side
    )
}

/// Stable identity of one public trade when a canonical `trade_id` exists.
///
/// A public trade can legitimately be observed more than once: the REST repair
/// sweep overlaps its previous window by 120s, a reconnect can replay frames,
/// and two journal shards can both carry the same fill. None of those repeats
/// share a journal `sequence`, so the sequence chain cannot catch them.
///
/// When `trade_id` is present this returns the payload tuple plus that
/// canonical ID, so a repeat of the same fill produces the same key. When it
/// is absent this returns only the non-unique payload tuple: callers must not
/// put that value directly into a permanent seen-set. They must use
/// [`trade_occurrence_key`] with the row's ordinal among identical payload
/// rows in the same sweep and suppress ordinals below a per-key high-water
/// mark. This keeps two distinct same-payload fills while still collapsing a
/// re-swept overlapping window.
pub fn trade_identity_key(trade: &PublicTrade) -> String {
    match trade.trade_id.as_deref() {
        Some(trade_id) => format!("{}|{trade_id}", trade_payload_key(trade)),
        None => trade_payload_key(trade),
    }
}

/// Identity for a row that has no canonical `trade_id`, using its ordinal
/// among rows with the same payload tuple inside one sweep.
pub fn trade_occurrence_key(trade: &PublicTrade, occurrence_index: u64) -> String {
    format!("{}#{occurrence_index}", trade_payload_key(trade))
}
