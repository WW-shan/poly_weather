use crate::model::{MarketMetadata, TimestampMs};
use rust_decimal::prelude::ToPrimitive;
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
        toml::from_str(raw).map_err(|error| CatalogError::Profile(error.to_string()))
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CatalogPage {
    pub observed_at_ms: TimestampMs,
    pub source_sha256: Option<String>,
    pub markets: Vec<MarketMetadata>,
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
    let events = page
        .as_array()
        .ok_or_else(|| CatalogError::Catalog("catalog page must be an array".to_string()))?;
    let mut by_condition = std::collections::BTreeMap::new();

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
            if !active || (!profile.include_closed && closed) {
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
            if let Some(existing) = by_condition.insert(condition_id.clone(), metadata) {
                if existing != by_condition[&condition_id] {
                    return Err(CatalogError::Catalog(format!(
                        "conflicting duplicate condition {condition_id}"
                    )));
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
    })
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
