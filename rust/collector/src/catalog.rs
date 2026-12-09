use crate::model::{MarketMetadata, TimestampMs};
use rust_decimal::prelude::ToPrimitive;
use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Debug, Clone, Deserialize)]
pub struct ProfileSpec {
    pub name: String,
    pub category: String,
    pub tag_slug: String,
    #[serde(default)]
    pub slug_contains: Vec<String>,
    #[serde(default)]
    pub question_contains: Vec<String>,
    pub include_active: bool,
    pub include_closed: bool,
    pub min_volume_24h: rust_decimal::Decimal,
    pub catalog_poll_seconds: u64,
    /// Maximum tolerated gap between complete catalog observations. A failed
    /// poll is a delayed observation, not automatically a lost condition; a
    /// persistent quarantine produces no complete poll and fails this bound.
    #[serde(default = "default_max_catalog_gap_seconds")]
    pub max_catalog_gap_seconds: u64,
    pub trade_poll_seconds: u64,
    #[serde(default = "default_trade_sweep_workers")]
    pub trade_sweep_workers: usize,
    #[serde(default = "default_trade_page_limit")]
    pub trade_page_limit: u32,
    #[serde(default = "default_trade_max_pages_per_condition")]
    pub trade_max_pages_per_condition: usize,
    #[serde(default = "default_trade_overlap_seconds")]
    pub trade_overlap_seconds: u64,
    #[serde(default = "default_trade_requests_per_second")]
    pub trade_requests_per_second: u64,
    pub shard_size: usize,
    /// Hard upper bound on concurrently maintained public websocket shards.
    /// Activity rebalancing may not grow the live connection count past the
    /// connection budget measured for this host and proxy.
    #[serde(default = "default_max_websocket_shards")]
    pub max_websocket_shards: usize,
    #[serde(default = "default_connect_concurrency")]
    pub connect_concurrency: usize,
    #[serde(default = "default_connect_stagger_ms")]
    pub connect_stagger_ms: u64,
    #[serde(default = "default_resolution_poll_seconds")]
    pub resolution_poll_seconds: u64,
    #[serde(default = "default_book_resync_seconds")]
    pub book_resync_seconds: u64,
    /// Continuity evidence policy for public L2. `exchange_sequence_required`
    /// refuses a feed without exchange sequence numbers;
    /// `public_hash_bbo_resync_v1` accepts an explicit hash/BBO plus
    /// full-depth REST-resync basis when the exchange does not expose a
    /// sequence. The latter never claims exact exchange sequence or own queue.
    #[serde(default = "default_continuity_policy")]
    pub continuity_policy: String,
    /// Reconnect a websocket shard whose delivery latency stays above this
    /// many milliseconds for `latency_watchdog_dwell_ms`. Zero disables the
    /// watchdog. See ADR-068: a minority of public connections enter a
    /// backlog state whose latency grows without bound until reconnect.
    #[serde(default = "default_latency_watchdog_ms")]
    pub latency_watchdog_ms: u64,
    /// Ceiling on a shard's summed per-token peak websocket book-delta
    /// records in one `ACTIVITY_BUCKET_MS` bucket (ADR-071). Because one
    /// multi-token frame can produce several records, this is a conservative
    /// upper bound on frames: 800 records per 10 s cannot exceed 80 frames/s.
    #[serde(default = "default_shard_activity_limit")]
    pub shard_activity_limit: u64,
    /// How often the live shard layout is compared with measured activity
    /// and rebalanced when a shard is over the ceiling. Zero disables it.
    #[serde(default = "default_rebalance_seconds")]
    pub rebalance_seconds: u64,
    /// Token-count cap applied when a shard is retired because it repeatedly
    /// tripped the latency watchdog. Ordinary activity packing still uses
    /// `shard_size`.
    #[serde(default = "default_latency_split_shard_size")]
    pub latency_split_shard_size: usize,
    #[serde(default = "default_latency_watchdog_dwell_ms")]
    pub latency_watchdog_dwell_ms: u64,
    pub ready_timeout_seconds: u64,
    pub pilot_min_hours: u64,
    pub full_min_days: u64,
    pub full_min_active_events: u64,
    pub full_min_public_trades: u64,
    pub full_min_settled_legs: u64,
    pub min_leg_ready_fraction: rust_decimal::Decimal,
    pub max_unresolved_gap_seconds: u64,
    pub min_trade_coverage: rust_decimal::Decimal,
    #[serde(default = "default_max_touch_mismatch_fraction")]
    pub max_touch_mismatch_fraction: rust_decimal::Decimal,
    /// Readiness bound on websocket delivery latency; see ADR-068.
    #[serde(default = "default_max_delivery_p90_ms")]
    pub max_delivery_p90_ms: u64,
    #[serde(default = "default_max_delivery_ge_60s_fraction")]
    pub max_delivery_ge_60s_fraction: rust_decimal::Decimal,
    pub queue_model: String,
}

/// Measured websocket capacity for a profile at a given token count.
///
/// The collector may continue admitting every active outcome leg when the
/// token population exceeds `max_websocket_shards * shard_size`, but it must
/// not silently claim that the measured per-connection budget was met. The
/// effective token cap rises only because the hard connection budget cannot
/// grow; readiness treats that state as blocked.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct ShardCapacity {
    /// True only when the producer wrote the ADR-076/078 capacity proof fields
    /// from a live collector. Missing legacy fields must not deserialize into a
    /// synthetic zero-token pass.
    #[serde(default)]
    pub evidence_complete: bool,
    /// Legacy field retained for status compatibility. It is the append-only
    /// membership count, matching older `registered_tokens` semantics. New
    /// readers use `membership_tokens` and `subscribed_tokens` explicitly.
    pub registered_tokens: usize,
    /// Append-only historical membership observed during this session.
    #[serde(default)]
    pub membership_tokens: usize,
    /// Tokens currently assigned to live websocket subscriptions.
    #[serde(default)]
    pub subscribed_tokens: usize,
    /// High-water mark of concurrently subscribed tokens. A session that ever
    /// exceeded the measured budget remains readiness-blocked even if later
    /// lifecycle retirement lowers the current population.
    #[serde(default)]
    pub peak_subscribed_tokens: usize,
    pub max_websocket_shards: usize,
    pub shard_size: usize,
    pub capacity_tokens: usize,
    pub effective_max_tokens_per_shard: usize,
    #[serde(default)]
    pub activity_infeasible: bool,
    /// A lifecycle retirement could not be journalled or its old shard could
    /// not be proven dropped. This is readiness-blocking even if the current
    /// token population later falls back under the budget.
    #[serde(default)]
    pub retirement_failed: bool,
    pub infeasible: bool,
}

impl ShardCapacity {
    /// Fold runtime activity-planning evidence into the token-budget result.
    pub fn with_activity_infeasible(mut self, activity_infeasible: bool) -> Self {
        self.activity_infeasible = activity_infeasible;
        self.infeasible |= activity_infeasible;
        self
    }

    pub fn with_retirement_failed(mut self, retirement_failed: bool) -> Self {
        self.retirement_failed = retirement_failed;
        self.infeasible |= retirement_failed;
        self
    }

    /// Recompute readiness from the recorded evidence instead of trusting a
    /// serialized `infeasible` bit. Any missing or internally contradictory
    /// field fails closed.
    pub fn readiness_ok(&self) -> bool {
        if !self.evidence_complete || self.max_websocket_shards == 0 || self.shard_size == 0 {
            return false;
        }
        let capacity_tokens = self.max_websocket_shards.saturating_mul(self.shard_size);
        let peak = self.peak_subscribed_tokens.max(self.subscribed_tokens);
        let recomputed_infeasible =
            peak > capacity_tokens || self.activity_infeasible || self.retirement_failed;
        self.capacity_tokens == capacity_tokens
            && self.membership_tokens == self.registered_tokens
            && self.membership_tokens >= self.subscribed_tokens
            && self.membership_tokens >= self.peak_subscribed_tokens
            && self.peak_subscribed_tokens >= self.subscribed_tokens
            && self.effective_max_tokens_per_shard
                == peak
                    .div_ceil(self.max_websocket_shards)
                    .max(self.shard_size)
            && self.infeasible == recomputed_infeasible
            && !recomputed_infeasible
    }
}

fn default_max_delivery_p90_ms() -> u64 {
    5_000
}

fn default_max_delivery_ge_60s_fraction() -> rust_decimal::Decimal {
    rust_decimal::Decimal::new(1, 3)
}

fn default_max_catalog_gap_seconds() -> u64 {
    120
}

fn default_continuity_policy() -> String {
    "exchange_sequence_required".to_string()
}

fn default_trade_sweep_workers() -> usize {
    4
}

fn default_trade_page_limit() -> u32 {
    1_000
}

fn default_trade_max_pages_per_condition() -> usize {
    2
}

fn default_trade_overlap_seconds() -> u64 {
    120
}

fn default_trade_requests_per_second() -> u64 {
    8
}

fn default_max_websocket_shards() -> usize {
    240
}

fn default_connect_concurrency() -> usize {
    4
}

fn default_connect_stagger_ms() -> u64 {
    100
}

fn default_resolution_poll_seconds() -> u64 {
    30
}

fn default_latency_watchdog_ms() -> u64 {
    10_000
}

fn default_latency_watchdog_dwell_ms() -> u64 {
    60_000
}

fn default_shard_activity_limit() -> u64 {
    800
}

fn default_rebalance_seconds() -> u64 {
    30
}

fn default_latency_split_shard_size() -> usize {
    5
}

fn default_book_resync_seconds() -> u64 {
    240
}

fn default_max_touch_mismatch_fraction() -> rust_decimal::Decimal {
    rust_decimal::Decimal::new(5, 3)
}

impl ProfileSpec {
    pub fn from_toml_str(raw: &str) -> Result<Self, CatalogError> {
        let profile: Self =
            toml::from_str(raw).map_err(|error| CatalogError::Profile(error.to_string()))?;
        profile.validate()?;
        Ok(profile)
    }

    /// Compute the per-connection token budget at the current subscription
    /// size. This compatibility entry point is used by callers that only have
    /// one population count; the collector uses
    /// [`Self::shard_capacity_for_population`] so historical membership and
    /// current subscriptions remain distinct.
    ///
    /// `capacity_tokens = max_websocket_shards * shard_size` is the measured
    /// safe budget. When membership exceeds it, the planner must pack more
    /// tokens into each allowed connection; `effective_max_tokens_per_shard`
    /// exposes the resulting overload instead of hiding it in the planner.
    pub fn shard_capacity(&self, registered_tokens: usize) -> ShardCapacity {
        self.shard_capacity_for_population(registered_tokens, registered_tokens, registered_tokens)
    }

    /// Compute capacity from the two populations that must never be
    /// conflated: append-only membership and the currently subscribed legs.
    ///
    /// `peak_subscribed_tokens` is a session high-water mark. Readiness uses
    /// it conservatively: a later close must not erase evidence that the
    /// process briefly overloaded the measured connection budget.
    pub fn shard_capacity_for_population(
        &self,
        membership_tokens: usize,
        subscribed_tokens: usize,
        peak_subscribed_tokens: usize,
    ) -> ShardCapacity {
        let max_shards = self.max_websocket_shards.max(1);
        let shard_size = self.shard_size.max(1);
        let capacity_tokens = max_shards.saturating_mul(shard_size);
        let peak_subscribed_tokens = peak_subscribed_tokens.max(subscribed_tokens);
        let effective_max_tokens_per_shard = if peak_subscribed_tokens == 0 {
            shard_size
        } else {
            peak_subscribed_tokens.div_ceil(max_shards).max(shard_size)
        };
        ShardCapacity {
            evidence_complete: true,
            registered_tokens: membership_tokens,
            membership_tokens,
            subscribed_tokens,
            peak_subscribed_tokens,
            max_websocket_shards: max_shards,
            shard_size,
            capacity_tokens,
            effective_max_tokens_per_shard,
            activity_infeasible: false,
            retirement_failed: false,
            infeasible: peak_subscribed_tokens > capacity_tokens,
        }
    }

    fn validate(&self) -> Result<(), CatalogError> {
        if self.max_catalog_gap_seconds == 0 {
            return Err(CatalogError::Profile(
                "max_catalog_gap_seconds must be positive".to_string(),
            ));
        }
        if self.catalog_poll_seconds == 0 {
            return Err(CatalogError::Profile(
                "catalog_poll_seconds must be positive".to_string(),
            ));
        }
        if self.shard_size == 0 || self.max_websocket_shards == 0 {
            return Err(CatalogError::Profile(
                "shard_size and max_websocket_shards must be positive".to_string(),
            ));
        }
        if !matches!(
            self.continuity_policy.as_str(),
            "exchange_sequence_required" | "public_hash_bbo_resync_v1"
        ) {
            return Err(CatalogError::Profile(format!(
                "unsupported continuity_policy {:?}",
                self.continuity_policy
            )));
        }
        if self.max_catalog_gap_seconds < self.catalog_poll_seconds {
            return Err(CatalogError::Profile(
                "max_catalog_gap_seconds must be at least catalog_poll_seconds".to_string(),
            ));
        }
        if self.pilot_min_hours == 0
            || self.full_min_days == 0
            || self.full_min_active_events == 0
            || self.full_min_public_trades == 0
            || self.full_min_settled_legs == 0
        {
            return Err(CatalogError::Profile(
                "readiness duration and full-window count gates must be positive".to_string(),
            ));
        }
        if self.min_leg_ready_fraction <= Decimal::ZERO
            || self.min_leg_ready_fraction > Decimal::ONE
        {
            return Err(CatalogError::Profile(
                "min_leg_ready_fraction must be in (0, 1]".to_string(),
            ));
        }
        if self.min_trade_coverage <= Decimal::ZERO || self.min_trade_coverage > Decimal::ONE {
            return Err(CatalogError::Profile(
                "min_trade_coverage must be in (0, 1]".to_string(),
            ));
        }
        if self.max_touch_mismatch_fraction < Decimal::ZERO
            || self.max_touch_mismatch_fraction > Decimal::ONE
        {
            return Err(CatalogError::Profile(
                "max_touch_mismatch_fraction must be in [0, 1]".to_string(),
            ));
        }
        if crate::execution::QueueModel::from_name(&self.queue_model, Decimal::ONE).is_none() {
            return Err(CatalogError::Profile(format!(
                "unsupported queue_model {:?}; expected {}",
                self.queue_model,
                crate::execution::PUBLIC_L2_TOUCH_CONSERVATIVE_V1
            )));
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CatalogPagination {
    Keyset,
    OffsetFallback,
}

impl CatalogPagination {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Keyset => "keyset",
            Self::OffsetFallback => "offset_fallback",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CatalogPage {
    pub observed_at_ms: TimestampMs,
    pub source_sha256: Option<String>,
    pub markets: Vec<MarketMetadata>,
    /// Conditions dropped because the page described them two incompatible
    /// ways. Retained so a caller can surface the skip instead of losing it.
    pub conflicting_conditions: Vec<String>,
    /// Which Gamma pagination path produced this snapshot. A failed keyset
    /// request may be recovered from the legacy offset route for availability,
    /// but that route cannot prove point-in-time completeness under concurrent
    /// mutation. The journal must preserve the distinction.
    pub pagination: CatalogPagination,
}

impl CatalogPage {
    pub fn pagination_complete(&self) -> bool {
        self.pagination == CatalogPagination::Keyset
    }
}

#[derive(Debug, Error)]
pub enum CatalogError {
    #[error("profile parse error: {0}")]
    Profile(String),
    #[error("catalog parse error: {0}")]
    Catalog(String),
}

pub fn parse_catalog_page(
    profile: &ProfileSpec,
    page: &serde_json::Value,
    observed_at_ms: TimestampMs,
    source_sha256: &str,
) -> Result<CatalogPage, CatalogError> {
    let events = catalog_events(page)?;
    let mut by_condition = std::collections::BTreeMap::new();
    let mut conflicting_conditions: Vec<String> = Vec::new();
    let mut conflicted_conditions = std::collections::BTreeSet::new();

    for event in events {
        let event_slug = event
            .get("slug")
            .and_then(serde_json::Value::as_str)
            .unwrap_or_default()
            .to_string();
        let markets = match event.get("markets").and_then(serde_json::Value::as_array) {
            Some(markets) => markets,
            None => {
                conflicting_conditions.push(format!(
                    "event:{}: missing markets array",
                    if event_slug.is_empty() {
                        "<unknown>"
                    } else {
                        event_slug.as_str()
                    }
                ));
                continue;
            }
        };
        for (index, market) in markets.iter().enumerate() {
            let condition_label = market
                .get("conditionId")
                .and_then(serde_json::Value::as_str)
                .map(str::trim)
                .filter(|value| !value.is_empty())
                .map(|value| value.to_ascii_lowercase());
            if condition_label
                .as_ref()
                .is_some_and(|condition_id| conflicted_conditions.contains(condition_id))
            {
                continue;
            }
            match parse_catalog_market(profile, &event_slug, observed_at_ms, market) {
                Ok(Some(metadata)) => {
                    let condition_id = metadata.condition_id.clone();
                    if conflicted_conditions.contains(&condition_id) {
                        continue;
                    }
                    if let Some(existing) = by_condition.get(&condition_id) {
                        if *existing == metadata {
                            continue;
                        }
                        conflicting_conditions.push(condition_id.clone());
                        conflicted_conditions.insert(condition_id.clone());
                        by_condition.remove(&condition_id);
                        continue;
                    }
                    by_condition.insert(condition_id, metadata);
                }
                Ok(None) => {}
                Err(error) => {
                    let label = condition_label
                        .clone()
                        .unwrap_or_else(|| format!("{event_slug}#market{index}"));
                    if condition_label.is_some() {
                        conflicted_conditions.insert(label.clone());
                    }
                    conflicting_conditions.push(format!("{label}: {error}"));
                }
            }
        }
    }

    Ok(CatalogPage {
        observed_at_ms,
        source_sha256: if source_sha256.is_empty() {
            None
        } else {
            Some(source_sha256.to_string())
        },
        markets: by_condition.into_values().collect(),
        conflicting_conditions,
        pagination: CatalogPagination::Keyset,
    })
}

/// Parse one Gamma market row in isolation. A malformed row is returned as an
/// error so the caller can quarantine just that condition instead of dropping
/// the entire catalog page.
fn parse_catalog_market(
    profile: &ProfileSpec,
    event_slug: &str,
    observed_at_ms: TimestampMs,
    market: &serde_json::Value,
) -> Result<Option<MarketMetadata>, CatalogError> {
    let condition_id = market
        .get("conditionId")
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_ascii_lowercase();
    if condition_id.is_empty() {
        // Gamma retains zombie "active" rows from long-expired events with no
        // condition id and no CLOB token list. They are not tradeable markets
        // and must not inflate the universe. A row that carries token ids but
        // no condition id is a different defect and is quarantined.
        let has_tokens = market.get("clobTokenIds").is_some_and(|value| match value {
            serde_json::Value::String(raw) => !raw.trim().is_empty() && raw.trim() != "[]",
            serde_json::Value::Array(items) => !items.is_empty(),
            _ => false,
        });
        if has_tokens {
            return Err(CatalogError::Catalog(
                "active market row lacks conditionId but carries clobTokenIds".to_string(),
            ));
        }
        return Ok(None);
    }
    // `active` and `closed` define whether the condition belongs in the
    // universe. Missing or mistyped values are unknown, not false: defaulting
    // them to false silently dropped real active conditions while the catalog
    // poll still looked complete.
    let active = market
        .get("active")
        .and_then(serde_json::Value::as_bool)
        .ok_or_else(|| {
            CatalogError::Catalog(format!(
                "condition {condition_id} lacks a boolean active field"
            ))
        })?;
    let closed = market
        .get("closed")
        .and_then(serde_json::Value::as_bool)
        .ok_or_else(|| {
            CatalogError::Catalog(format!(
                "condition {condition_id} lacks a boolean closed field"
            ))
        })?;
    // `acceptingOrders=false` is a point-in-time tradability state, not a
    // reason to omit an active condition. Missing evidence is unknown and
    // must fail closed for execution rather than defaulting to true.
    let accepting = market
        .get("acceptingOrders")
        .and_then(serde_json::Value::as_bool)
        .unwrap_or(false);
    if !market_is_admitted(profile, active, closed) {
        return Ok(None);
    }
    let slug = market
        .get("slug")
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default()
        .to_string();
    let question = market
        .get("question")
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default()
        .to_string();
    if !profile.slug_contains.is_empty()
        && !profile
            .slug_contains
            .iter()
            .any(|needle| slug.contains(needle))
    {
        return Ok(None);
    }
    if !profile.question_contains.is_empty()
        && !profile
            .question_contains
            .iter()
            .any(|needle| question.contains(needle))
    {
        return Ok(None);
    }
    let volume = market
        .get("volume24hr")
        .and_then(serde_json::Value::as_f64)
        .unwrap_or(0.0);
    if profile.min_volume_24h > rust_decimal::Decimal::ZERO
        && volume
            < profile
                .min_volume_24h
                .to_string()
                .parse::<f64>()
                .unwrap_or(0.0)
    {
        return Ok(None);
    }
    let token_ids = parse_string_list(market.get("clobTokenIds"), "clobTokenIds")?;
    let outcomes = parse_string_list(market.get("outcomes"), "outcomes")?;
    if token_ids.is_empty() || outcomes.is_empty() || token_ids.len() != outcomes.len() {
        return Err(CatalogError::Catalog(format!(
            "condition {condition_id} has mismatched/empty outcome legs"
        )));
    }
    let mut legs = Vec::with_capacity(token_ids.len());
    let mut seen_tokens = std::collections::BTreeSet::new();
    for (index, (token_id, label)) in token_ids.into_iter().zip(outcomes).enumerate() {
        if !seen_tokens.insert(token_id.clone()) {
            return Err(CatalogError::Catalog(format!(
                "condition {condition_id} has duplicate token {token_id}"
            )));
        }
        legs.push(crate::model::OutcomeLeg {
            token_id,
            outcome_index: index as u32,
            label,
        });
    }
    let tick_size = optional_decimal(market.get("orderPriceMinTickSize"))
        .or_else(|| optional_decimal(market.get("tick")));
    if tick_size.is_some_and(|tick| {
        tick <= rust_decimal::Decimal::ZERO || tick > rust_decimal::Decimal::ONE
    }) {
        return Err(CatalogError::Catalog(
            "orderPriceMinTickSize must be within (0, 1]".to_string(),
        ));
    }
    let min_order_size = optional_decimal(market.get("orderMinSize"))
        .or_else(|| optional_decimal(market.get("minOrderSize")));
    if min_order_size.is_some_and(|minimum| minimum < rust_decimal::Decimal::ZERO) {
        return Err(CatalogError::Catalog(
            "orderMinSize must be non-negative".to_string(),
        ));
    }
    let fee_schedule = parse_fee_schedule(market)?;
    let end_time_ms = market
        .get("endDate")
        .and_then(serde_json::Value::as_str)
        .and_then(|raw| chrono::DateTime::parse_from_rfc3339(raw).ok())
        .map(|value| value.timestamp_millis());
    Ok(Some(MarketMetadata {
        condition_id: condition_id.clone(),
        event_slug: event_slug.to_string(),
        slug,
        question,
        active,
        closed,
        accepting_orders: accepting,
        end_time_ms,
        tick_size,
        min_order_size,
        neg_risk: market.get("negRisk").and_then(serde_json::Value::as_bool),
        fee_schedule,
        outcomes: legs,
        observed_at_ms,
        source: "gamma".to_string(),
    }))
}

fn catalog_events(page: &serde_json::Value) -> Result<&[serde_json::Value], CatalogError> {
    match page {
        serde_json::Value::Array(events) => Ok(events),
        serde_json::Value::Object(object) => object
            .get("events")
            .and_then(serde_json::Value::as_array)
            .map(Vec::as_slice)
            .ok_or_else(|| {
                CatalogError::Catalog(
                    "keyset catalog page must contain an events array".to_string(),
                )
            }),
        _ => Err(CatalogError::Catalog(
            "catalog page must be a JSON array or a keyset object with events".to_string(),
        )),
    }
}

fn market_is_admitted(profile: &ProfileSpec, active: bool, closed: bool) -> bool {
    if closed {
        profile.include_closed
    } else {
        // `acceptingOrders=false` is a point-in-time tradability state, not a
        // reason to omit an active condition. Dropping it loses both the
        // universe membership and the metadata transition that must disable
        // execution until the market resumes accepting orders.
        profile.include_active && active
    }
}

fn parse_string_list(
    value: Option<&serde_json::Value>,
    field: &str,
) -> Result<Vec<String>, CatalogError> {
    let Some(value) = value else {
        return Ok(Vec::new());
    };
    let parsed = match value {
        serde_json::Value::Array(rows) => rows
            .iter()
            .map(|row| {
                row.as_str()
                    .map(ToString::to_string)
                    .ok_or_else(|| CatalogError::Catalog(format!("{field} entry is not a string")))
            })
            .collect::<Result<Vec<_>, _>>()?,
        serde_json::Value::String(raw) => {
            serde_json::from_str::<Vec<String>>(raw).map_err(|error| {
                CatalogError::Catalog(format!("{field} is not a JSON string array: {error}"))
            })?
        }
        _ => {
            return Err(CatalogError::Catalog(format!(
                "{field} must be an array or JSON string"
            )))
        }
    };
    Ok(parsed
        .into_iter()
        .map(|value| value.trim().to_string())
        .filter(|value| !value.is_empty())
        .collect())
}

fn optional_decimal(value: Option<&serde_json::Value>) -> Option<rust_decimal::Decimal> {
    let value = value?;
    let text = match value {
        serde_json::Value::String(text) => text.clone(),
        _ => value.to_string(),
    };
    rust_decimal::Decimal::from_str_exact(&text).ok()
}

fn parse_fee_schedule(
    market: &serde_json::Value,
) -> Result<Option<crate::model::FeeSchedule>, CatalogError> {
    let enabled = market
        .get("feesEnabled")
        .and_then(serde_json::Value::as_bool);
    let raw = market.get("feeSchedule");
    if raw.is_none() {
        if enabled == Some(false) {
            return Ok(Some(crate::model::FeeSchedule {
                rate: rust_decimal::Decimal::ZERO,
                exponent: 0,
                taker_only: true,
                rebate_rate: Some(rust_decimal::Decimal::ZERO),
                fees_enabled: false,
                source: "feesEnabled=false".to_string(),
            }));
        }
        return Ok(None);
    }
    let raw = raw
        .and_then(serde_json::Value::as_object)
        .ok_or_else(|| CatalogError::Catalog("feeSchedule must be an object".to_string()))?;
    let rate = raw
        .get("rate")
        .and_then(|value| optional_decimal(Some(value)))
        .ok_or_else(|| CatalogError::Catalog("feeSchedule.rate is required".to_string()))?;
    if !rate.is_sign_positive() && !rate.is_zero() {
        return Err(CatalogError::Catalog(
            "feeSchedule.rate must be non-negative".to_string(),
        ));
    }
    if rate > rust_decimal::Decimal::ONE {
        return Err(CatalogError::Catalog(
            "feeSchedule.rate must not exceed 1".to_string(),
        ));
    }
    let exponent_decimal = raw
        .get("exponent")
        .and_then(|value| optional_decimal(Some(value)))
        .ok_or_else(|| CatalogError::Catalog("feeSchedule.exponent is required".to_string()))?;
    if !exponent_decimal.fract().is_zero() {
        return Err(CatalogError::Catalog(
            "feeSchedule.exponent must be an integer".to_string(),
        ));
    }
    let exponent = exponent_decimal
        .to_i64()
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| CatalogError::Catalog("feeSchedule.exponent is out of range".to_string()))?;
    let taker_only = raw
        .get("takerOnly")
        .and_then(serde_json::Value::as_bool)
        .ok_or_else(|| CatalogError::Catalog("feeSchedule.takerOnly is required".to_string()))?;
    let rebate_rate = raw
        .get("rebateRate")
        .and_then(|value| optional_decimal(Some(value)));
    if let Some(rebate) = rebate_rate {
        if rebate.is_sign_negative() || rebate > rust_decimal::Decimal::ONE {
            return Err(CatalogError::Catalog(
                "feeSchedule.rebateRate must be within [0, 1]".to_string(),
            ));
        }
    }
    let effective_rate = if enabled == Some(false) {
        rust_decimal::Decimal::ZERO
    } else {
        rate
    };
    Ok(Some(crate::model::FeeSchedule {
        rate: effective_rate,
        exponent: if enabled == Some(false) { 0 } else { exponent },
        taker_only,
        rebate_rate,
        fees_enabled: enabled.unwrap_or(true),
        source: if enabled == Some(false) {
            "feesEnabled=false".to_string()
        } else {
            "gamma".to_string()
        },
    }))
}

impl ProfileSpec {
    /// A structurally valid profile for tests that need one without parsing
    /// a file. Values are placeholders; tests override what they assert on.
    #[cfg(test)]
    pub(crate) fn for_test() -> Self {
        ProfileSpec {
            name: "test".to_string(),
            category: "test".to_string(),
            tag_slug: "weather".to_string(),
            slug_contains: Vec::new(),
            question_contains: Vec::new(),
            include_active: true,
            include_closed: false,
            min_volume_24h: rust_decimal::Decimal::ZERO,
            catalog_poll_seconds: 10,
            max_catalog_gap_seconds: 120,
            trade_poll_seconds: 30,
            trade_sweep_workers: 4,
            trade_page_limit: 1000,
            trade_max_pages_per_condition: 10,
            trade_overlap_seconds: 120,
            trade_requests_per_second: 8,
            shard_size: 100,
            max_websocket_shards: 240,
            connect_concurrency: 4,
            latency_watchdog_ms: 0,
            latency_watchdog_dwell_ms: 0,
            shard_activity_limit: 800,
            rebalance_seconds: 0,
            latency_split_shard_size: 5,
            connect_stagger_ms: 100,
            resolution_poll_seconds: 10,
            book_resync_seconds: 240,
            continuity_policy: "exchange_sequence_required".to_string(),
            ready_timeout_seconds: 90,
            pilot_min_hours: 24,
            full_min_days: 7,
            full_min_active_events: 20,
            full_min_public_trades: 500,
            full_min_settled_legs: 100,
            min_leg_ready_fraction: rust_decimal::Decimal::ONE,
            max_unresolved_gap_seconds: 300,
            min_trade_coverage: rust_decimal::Decimal::ONE,
            max_touch_mismatch_fraction: rust_decimal::Decimal::ONE,
            max_delivery_p90_ms: 5_000,
            max_delivery_ge_60s_fraction: rust_decimal::Decimal::new(1, 3),
            queue_model: "public_l2_touch_conservative_v1".to_string(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn profile() -> ProfileSpec {
        ProfileSpec::for_test()
    }

    fn event(slug: &str, markets: serde_json::Value) -> serde_json::Value {
        serde_json::json!({ "slug": slug, "markets": markets })
    }

    fn market(condition_id: &str, tick: &str) -> serde_json::Value {
        serde_json::json!({
            "conditionId": condition_id,
            "slug": "slug",
            "question": "question",
            "active": true,
            "closed": false,
            "acceptingOrders": true,
            "orderPriceMinTickSize": tick,
            "orderMinSize": "5",
            "clobTokenIds": "[\"t1\",\"t2\"]",
            "outcomes": "[\"Yes\",\"No\"]",
        })
    }

    #[test]
    fn one_conflicting_duplicate_does_not_discard_the_whole_page() {
        // A conflicting duplicate is a per-condition defect. Failing the whole
        // page would stop admitting every other newly listed market and stop
        // detecting absent markets, which is an unbounded append-only
        // membership hole that no readiness gate observes.
        let page = serde_json::json!([
            event(
                "event-a",
                serde_json::json!([
                    market("0xgood", "0.001"),
                    market("0xgood", "0.01"),
                    market("0xgood", "0.001"),
                ])
            ),
            event("event-b", serde_json::json!([market("0xother", "0.001")])),
        ]);

        let parsed = parse_catalog_page(&profile(), &page, 1_000, "sha")
            .expect("a conflicting duplicate must not fail the whole page");

        let ids = parsed
            .markets
            .iter()
            .map(|m| m.condition_id.as_str())
            .collect::<Vec<_>>();
        assert!(
            ids.contains(&"0xother"),
            "unaffected markets must still be admitted, got {ids:?}"
        );
        assert!(
            !ids.contains(&"0xgood"),
            "the conflicting condition must be excluded rather than guessed"
        );
        assert!(
            parsed
                .conflicting_conditions
                .iter()
                .any(|row| row == "0xgood"),
            "the conflict must be surfaced"
        );
    }

    #[test]
    fn catalog_quarantines_invalid_tick_and_minimum_size_metadata() {
        let zero_tick = market("0xzero-tick", "0");
        let mut too_large_tick = market("0xlarge-tick", "1.5");
        let mut negative_minimum = market("0xnegative-minimum", "0.01");
        negative_minimum["orderMinSize"] = serde_json::json!("-1");
        too_large_tick["orderMinSize"] = serde_json::json!("5");
        let page = serde_json::json!([event(
            "event-a",
            serde_json::json!([zero_tick, too_large_tick, negative_minimum,])
        )]);

        let parsed = parse_catalog_page(&profile(), &page, 1_000, "sha")
            .expect("invalid rows are quarantined, not a whole-page parse failure");
        assert!(parsed.markets.is_empty());
        assert_eq!(parsed.conflicting_conditions.len(), 3);
    }

    #[test]
    fn profile_rejects_a_zero_websocket_shard_budget() {
        let mut invalid = profile();
        invalid.max_websocket_shards = 0;
        assert!(invalid.validate().is_err());
    }

    #[test]
    fn shard_capacity_reports_the_hard_budget_boundary() {
        let profile = profile();
        let at_limit = profile.shard_capacity(240 * 100);
        assert!(!at_limit.infeasible);
        assert_eq!(at_limit.capacity_tokens, 24_000);
        assert_eq!(at_limit.effective_max_tokens_per_shard, 100);
        assert_eq!(at_limit.membership_tokens, 24_000);
        assert_eq!(at_limit.subscribed_tokens, 24_000);
        assert_eq!(at_limit.peak_subscribed_tokens, 24_000);

        let over = profile.shard_capacity(24_001);
        assert!(over.infeasible);
        assert_eq!(over.effective_max_tokens_per_shard, 101);
        assert_eq!(over.capacity_tokens, 24_000);

        let activity_over = at_limit.with_activity_infeasible(true);
        assert!(activity_over.activity_infeasible);
        assert!(activity_over.infeasible);

        let retirement_over = at_limit.with_retirement_failed(true);
        assert!(retirement_over.retirement_failed);
        assert!(retirement_over.infeasible);
    }

    #[test]
    fn capacity_uses_current_subscriptions_not_append_only_membership() {
        let profile = ProfileSpec {
            shard_size: 25,
            max_websocket_shards: 240,
            ..profile()
        };
        let current = profile.shard_capacity_for_population(6_394, 5_708, 5_708);
        assert_eq!(current.membership_tokens, 6_394);
        assert_eq!(current.subscribed_tokens, 5_708);
        assert_eq!(current.registered_tokens, 6_394);
        assert!(
            !current.infeasible,
            "historical subscriptions that have since closed must not block a feasible current population"
        );

        let over = profile.shard_capacity_for_population(6_394, 6_001, 6_001);
        assert!(over.infeasible);
        assert_eq!(over.effective_max_tokens_per_shard, 26);

        let boundary = profile.shard_capacity_for_population(6_394, 6_000, 6_000);
        assert!(
            !boundary.infeasible,
            "exactly max_websocket_shards * shard_size must remain feasible"
        );

        let peaked = profile.shard_capacity_for_population(6_394, 5_708, 6_001);
        assert!(
            peaked.infeasible,
            "a session high-water mark above the budget must remain visible after retirement"
        );
        assert_eq!(peaked.subscribed_tokens, 5_708);
        assert_eq!(peaked.peak_subscribed_tokens, 6_001);
    }

    #[test]
    fn capacity_readiness_rejects_missing_or_inconsistent_evidence() {
        let profile = ProfileSpec {
            shard_size: 25,
            max_websocket_shards: 240,
            ..profile()
        };
        let valid = profile.shard_capacity_for_population(5_708, 5_708, 5_708);
        assert!(valid.readiness_ok());

        let missing: ShardCapacity = serde_json::from_value(serde_json::json!({
            "registered_tokens": 5_708,
            "membership_tokens": 5_708,
            "subscribed_tokens": 5_708,
            "peak_subscribed_tokens": 5_708,
            "max_websocket_shards": 240,
            "shard_size": 25,
            "capacity_tokens": 6_000,
            "effective_max_tokens_per_shard": 25,
            "activity_infeasible": false,
            "retirement_failed": false,
            "infeasible": false
        }))
        .expect("legacy capacity parses");
        assert!(
            !missing.readiness_ok(),
            "legacy capacity without evidence_complete must not pass"
        );

        let mut inconsistent = valid;
        inconsistent.peak_subscribed_tokens = 6_001;
        inconsistent.effective_max_tokens_per_shard = 26;
        inconsistent.infeasible = false;
        assert!(
            !inconsistent.readiness_ok(),
            "a contradictory infeasible=false flag must not hide an over-capacity peak"
        );

        let mut missing_membership = valid;
        missing_membership.membership_tokens = 0;
        assert!(
            !missing_membership.readiness_ok(),
            "membership_tokens must agree with the legacy registered_tokens field"
        );

        let mut impossible_population = valid;
        impossible_population.membership_tokens = 1;
        impossible_population.registered_tokens = 1;
        impossible_population.subscribed_tokens = 2;
        impossible_population.peak_subscribed_tokens = 2;
        impossible_population.effective_max_tokens_per_shard = 25;
        assert!(
            !impossible_population.readiness_ok(),
            "the append-only membership set cannot be smaller than the live subscription set"
        );

        let mut impossible_peak = valid;
        impossible_peak.membership_tokens = 5;
        impossible_peak.registered_tokens = 5;
        impossible_peak.subscribed_tokens = 5;
        impossible_peak.peak_subscribed_tokens = 9_000;
        impossible_peak.max_websocket_shards = 1_000;
        impossible_peak.shard_size = 100;
        impossible_peak.capacity_tokens = 100_000;
        impossible_peak.effective_max_tokens_per_shard = 100;
        impossible_peak.infeasible = false;
        assert!(
            !impossible_peak.readiness_ok(),
            "the historical membership set cannot be smaller than the session subscription peak"
        );
    }

    #[test]
    fn fee_schedule_rejects_negative_rate_and_fractional_exponent() {
        let negative = serde_json::json!({
            "feesEnabled": true,
            "feeSchedule": {"rate": -0.01, "exponent": 1, "takerOnly": true}
        });
        assert!(parse_fee_schedule(&negative).is_err());

        let fractional = serde_json::json!({
            "feesEnabled": true,
            "feeSchedule": {"rate": 0.01, "exponent": 1.5, "takerOnly": true}
        });
        assert!(parse_fee_schedule(&fractional).is_err());

        let negative_rebate = serde_json::json!({
            "feesEnabled": true,
            "feeSchedule": {
                "rate": 0.01, "exponent": 1, "takerOnly": true,
                "rebateRate": -0.25
            }
        });
        assert!(parse_fee_schedule(&negative_rebate).is_err());
    }

    #[test]
    fn a_zombie_active_row_without_condition_or_tokens_is_ignored() {
        let page = serde_json::json!([event(
            "event-a",
            serde_json::json!([
                market("0xgood", "0.001"),
                {
                    "conditionId": "",
                    "slug": "expired-zombie",
                    "question": "expired",
                    "active": true,
                    "closed": false,
                    "acceptingOrders": false,
                    "outcomes": "[\"Yes\",\"No\"]"
                }
            ])
        )]);

        let parsed = parse_catalog_page(&profile(), &page, 1_000, "sha").expect("page parses");
        assert_eq!(parsed.markets.len(), 1);
        assert!(parsed.conflicting_conditions.is_empty());
    }

    #[test]
    fn a_token_bearing_row_without_condition_id_is_quarantined() {
        let page = serde_json::json!([event(
            "event-a",
            serde_json::json!([
                {
                    "conditionId": "",
                    "slug": "broken",
                    "question": "broken",
                    "active": true,
                    "closed": false,
                    "acceptingOrders": true,
                    "clobTokenIds": "[\"t1\",\"t2\"]",
                    "outcomes": "[\"Yes\",\"No\"]"
                }
            ])
        )]);

        let parsed = parse_catalog_page(&profile(), &page, 1_000, "sha").expect("page parses");
        assert!(parsed.markets.is_empty());
        assert_eq!(parsed.conflicting_conditions.len(), 1);
    }

    #[test]
    fn malformed_market_row_is_quarantined_without_dropping_the_page() {
        let page = serde_json::json!([
            event(
                "event-a",
                serde_json::json!([
                    market("0xgood", "0.001"),
                    {
                        "conditionId": "0xbroken",
                        "slug": "broken",
                        "question": "broken",
                        "active": true,
                        "closed": false,
                        "acceptingOrders": true,
                        "orderPriceMinTickSize": "0.01",
                        "orderMinSize": "5",
                        "clobTokenIds": "[\"t1\"]",
                        "outcomes": "[\"Yes\",\"No\"]"
                    }
                ])
            ),
            event("event-b", serde_json::json!([market("0xother", "0.001")])),
        ]);

        let parsed = parse_catalog_page(&profile(), &page, 1_000, "sha")
            .expect("one malformed market must not drop the whole page");
        let ids = parsed
            .markets
            .iter()
            .map(|m| m.condition_id.as_str())
            .collect::<Vec<_>>();
        assert!(ids.contains(&"0xgood"));
        assert!(ids.contains(&"0xother"));
        assert!(!ids.contains(&"0xbroken"));
        assert!(parsed
            .conflicting_conditions
            .iter()
            .any(|row| row.starts_with("0xbroken:")));
    }
}
