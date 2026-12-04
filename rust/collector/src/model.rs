use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};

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
    pub fee_schedule: Option<FeeSchedule>,
    pub outcomes: Vec<OutcomeLeg>,
    pub observed_at_ms: TimestampMs,
    pub source: String,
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

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SettlementEvent {
    pub condition_id: String,
    pub winning_token_id: String,
    pub resolved_at_ms: TimestampMs,
    pub source: String,
}

fn is_false(value: &bool) -> bool {
    !*value
}

/// Stable identity of one public trade, used for both write-side and read-side
/// deduplication.
///
/// A public trade can legitimately be observed more than once: the REST repair
/// sweep overlaps its previous window by 120s, a reconnect can replay frames,
/// and two journal shards can both carry the same fill. None of those repeats
/// share a journal `sequence`, so the sequence chain cannot catch them. This
/// key is derived from the trade payload itself, so a repeat of the same fill
/// produces the same key while a genuinely different fill does not.
pub fn trade_identity_key(trade: &PublicTrade) -> String {
    format!(
        "{}|{}|{}|{}|{:?}|{}",
        trade.token_id,
        trade.exchange_ts_ms,
        trade.price.normalize(),
        trade.size.normalize(),
        trade.side,
        trade.trade_id.as_deref().unwrap_or("")
    )
}
