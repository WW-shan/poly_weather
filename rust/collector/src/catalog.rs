use crate::model::{MarketMetadata, TimestampMs};
use rust_decimal::prelude::ToPrimitive;
use rust_decimal::Decimal;
use serde::Deserialize;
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
    #[serde(default = "default_connect_concurrency")]
    pub connect_concurrency: usize,
    #[serde(default = "default_connect_stagger_ms")]
    pub connect_stagger_ms: u64,
    #[serde(default = "default_resolution_poll_seconds")]
    pub resolution_poll_seconds: u64,
    #[serde(default = "default_book_resync_seconds")]
    pub book_resync_seconds: u64,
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
    pub queue_model: String,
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

fn default_connect_concurrency() -> usize {
    4
}

fn default_connect_stagger_ms() -> u64 {
    100
}

fn default_resolution_poll_seconds() -> u64 {
    30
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

    fn validate(&self) -> Result<(), CatalogError> {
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

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CatalogPage {
    pub observed_at_ms: TimestampMs,
    pub source_sha256: Option<String>,
    pub markets: Vec<MarketMetadata>,
    /// Conditions dropped because the page described them two incompatible
    /// ways. Retained so a caller can surface the skip instead of losing it.
    pub conflicting_conditions: Vec<String>,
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

    for event in events {
        let event_slug = event
            .get("slug")
            .and_then(serde_json::Value::as_str)
            .unwrap_or_default()
            .to_string();
        let markets = event
            .get("markets")
            .and_then(serde_json::Value::as_array)
            .ok_or_else(|| CatalogError::Catalog("event lacks markets array".to_string()))?;
        for market in markets {
            let active = market
                .get("active")
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false);
            let closed = market
                .get("closed")
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false);
            let accepting = market
                .get("acceptingOrders")
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(true);
            if !market_is_admitted(profile, active, closed, accepting) {
                continue;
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
                continue;
            }
            if !profile.question_contains.is_empty()
                && !profile
                    .question_contains
                    .iter()
                    .any(|needle| question.contains(needle))
            {
                continue;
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
                continue;
            }
            let condition_id = market
                .get("conditionId")
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default()
                .trim()
                .to_ascii_lowercase();
            if condition_id.is_empty() {
                continue;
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
            let min_order_size = optional_decimal(market.get("orderMinSize"))
                .or_else(|| optional_decimal(market.get("minOrderSize")));
            let fee_schedule = parse_fee_schedule(market)?;
            let end_time_ms = market
                .get("endDate")
                .and_then(serde_json::Value::as_str)
                .and_then(|raw| chrono::DateTime::parse_from_rfc3339(raw).ok())
                .map(|value| value.timestamp_millis());
            let metadata = MarketMetadata {
                condition_id: condition_id.clone(),
                event_slug: event_slug.clone(),
                slug,
                question,
                active,
                closed,
                accepting_orders: accepting,
                end_time_ms,
                tick_size,
                min_order_size,
                fee_schedule,
                outcomes: legs,
                observed_at_ms,
                source: "gamma".to_string(),
            };
            // A conflicting duplicate is a per-condition defect, not a
            // page-level one. Failing the whole page would stop admitting every
            // other newly listed market and stop detecting absent markets, an
            // unbounded append-only membership hole that no readiness gate
            // observes. Quarantine only the conflicting condition and report
            // it so the skip is never silent.
            if let Some(existing) = by_condition.get(&condition_id) {
                if *existing == metadata {
                    continue;
                }
                conflicting_conditions.push(condition_id.clone());
                by_condition.remove(&condition_id);
                continue;
            }
            by_condition.insert(condition_id.clone(), metadata);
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
    })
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

fn market_is_admitted(
    profile: &ProfileSpec,
    active: bool,
    closed: bool,
    accepting_orders: bool,
) -> bool {
    if closed {
        profile.include_closed
    } else {
        profile.include_active && active && accepting_orders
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
    let exponent = raw
        .get("exponent")
        .and_then(|value| optional_decimal(Some(value)))
        .and_then(|value| value.trunc().to_i64())
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| CatalogError::Catalog("feeSchedule.exponent is required".to_string()))?;
    let taker_only = raw
        .get("takerOnly")
        .and_then(serde_json::Value::as_bool)
        .ok_or_else(|| CatalogError::Catalog("feeSchedule.takerOnly is required".to_string()))?;
    let rebate_rate = raw
        .get("rebateRate")
        .and_then(|value| optional_decimal(Some(value)));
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

#[cfg(test)]
mod tests {
    use super::*;

    fn profile() -> ProfileSpec {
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
            trade_poll_seconds: 30,
            trade_sweep_workers: 4,
            trade_page_limit: 1000,
            trade_max_pages_per_condition: 10,
            trade_overlap_seconds: 120,
            trade_requests_per_second: 8,
            shard_size: 100,
            connect_concurrency: 4,
            connect_stagger_ms: 100,
            resolution_poll_seconds: 10,
            book_resync_seconds: 240,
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
            queue_model: "public_l2_touch_conservative_v1".to_string(),
        }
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
                serde_json::json!([market("0xgood", "0.001"), market("0xgood", "0.01"),])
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
    }
}
