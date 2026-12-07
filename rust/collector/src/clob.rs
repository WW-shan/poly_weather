use crate::journal::EventPayload;
use crate::model::{
    BookDelta, BookSnapshot, Level, LevelChange, PublicTrade, Side, TickSizeChange, TimestampMs,
};
use rust_decimal::Decimal;
use serde_json::Value;
use std::collections::BTreeMap;
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParsedMarketEvent {
    pub exchange_ts_ms: TimestampMs,
    pub payload: EventPayload,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct ParsedMarketFrame {
    pub events: Vec<ParsedMarketEvent>,
    pub rejected: Vec<String>,
}

#[derive(Debug, Error)]
pub enum ClobParseError {
    #[error("clob json error: {0}")]
    Json(String),
    #[error("clob protocol error: {0}")]
    Protocol(String),
}

pub fn parse_market_frame(
    raw: &str,
    received_at_ms: TimestampMs,
) -> Result<ParsedMarketFrame, ClobParseError> {
    let _ = received_at_ms;
    let trimmed = raw.trim();
    if trimmed.is_empty()
        || trimmed.eq_ignore_ascii_case("PING")
        || trimmed.eq_ignore_ascii_case("PONG")
    {
        return Ok(ParsedMarketFrame::default());
    }
    let value: Value =
        serde_json::from_str(trimmed).map_err(|error| ClobParseError::Json(error.to_string()))?;
    let mut frame = ParsedMarketFrame::default();
    match value {
        Value::Array(items) => {
            for (index, item) in items.into_iter().enumerate() {
                match parse_market_value(&item) {
                    Ok(events) => frame.events.extend(events),
                    Err(error) => frame.rejected.push(format!("item {index}: {error}")),
                }
            }
        }
        _ => frame.events.extend(parse_market_value(&value)?),
    }
    Ok(frame)
}

fn parse_market_value(value: &Value) -> Result<Vec<ParsedMarketEvent>, ClobParseError> {
    let object = value
        .as_object()
        .ok_or_else(|| ClobParseError::Protocol("market event must be an object".to_string()))?;
    let event_type = object
        .get("event_type")
        .or_else(|| object.get("type"))
        .and_then(Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_ascii_lowercase();
    match event_type.as_str() {
        "book" => Ok(vec![parse_book(object)?]),
        "price_change" => parse_price_change(object),
        "last_trade_price" => Ok(vec![parse_trade(object)?]),
        "tick_size_change" => Ok(vec![parse_tick_size_change(object)?]),
        "error" => Err(ClobParseError::Protocol(
            object
                .get("message")
                .and_then(Value::as_str)
                .unwrap_or("market stream returned error")
                .to_string(),
        )),
        _ => Ok(Vec::new()),
    }
}

fn parse_book(
    object: &serde_json::Map<String, Value>,
) -> Result<ParsedMarketEvent, ClobParseError> {
    let token_id = required_string(object, &["asset_id", "token_id"], "book asset_id")?;
    let exchange_ts_ms = required_timestamp(object.get("timestamp"), "book timestamp")?;
    let mut bids = parse_levels(object.get("bids"), "book bids")?;
    let mut asks = parse_levels(object.get("asks"), "book asks")?;
    for level in &mut bids {
        if level.size.is_zero() {
            level.size = Decimal::ZERO;
        }
    }
    for level in &mut asks {
        if level.size.is_zero() {
            level.size = Decimal::ZERO;
        }
    }
    Ok(ParsedMarketEvent {
        exchange_ts_ms,
        payload: EventPayload::BookSnapshot(BookSnapshot {
            token_id,
            exchange_ts_ms,
            sequence: optional_u64(object.get("sequence")),
            hash: optional_string(object.get("hash")),
            market: optional_string(object.get("market"))
                .or_else(|| optional_string(object.get("condition_id"))),
            neg_risk: object
                .get("neg_risk")
                .and_then(Value::as_bool)
                .or_else(|| object.get("negRisk").and_then(Value::as_bool)),
            version: optional_string(object.get("version")),
            last_trade_price: optional_raw_string(object.get("last_trade_price"))
                .or_else(|| optional_raw_string(object.get("lastTradePrice"))),
            bids,
            asks,
            tick_size: optional_decimal(object.get("tick_size"), "book tick_size")?,
            min_order_size: optional_decimal(object.get("min_order_size"), "book min_order_size")?,
        }),
    })
}

fn parse_price_change(
    object: &serde_json::Map<String, Value>,
) -> Result<Vec<ParsedMarketEvent>, ClobParseError> {
    let exchange_ts_ms = required_timestamp(object.get("timestamp"), "price_change timestamp")?;
    let changes = object
        .get("price_changes")
        .and_then(Value::as_array)
        .ok_or_else(|| ClobParseError::Protocol("price_change lacks price_changes".to_string()))?;
    #[derive(Default)]
    struct DeltaBuilder {
        changes: Vec<LevelChange>,
        hash: Option<String>,
        best_bid: Option<Decimal>,
        best_ask: Option<Decimal>,
    }

    let mut by_token: BTreeMap<String, DeltaBuilder> = BTreeMap::new();
    for change in changes {
        let change = change.as_object().ok_or_else(|| {
            ClobParseError::Protocol("price change must be an object".to_string())
        })?;
        let token_id = required_string(change, &["asset_id", "token_id"], "price change asset_id")?;
        let price = required_decimal(change.get("price"), "price change price")?;
        let size = required_decimal(change.get("size"), "price change size")?;
        if price < Decimal::ZERO || price > Decimal::ONE || size < Decimal::ZERO {
            return Err(ClobParseError::Protocol(
                "price change price/size outside valid range".to_string(),
            ));
        }
        let side = parse_side(
            change
                .get("side")
                .and_then(Value::as_str)
                .ok_or_else(|| ClobParseError::Protocol("price change lacks side".to_string()))?,
        )?;
        let builder = by_token.entry(token_id).or_default();
        if let Some(hash) = optional_string(change.get("hash")) {
            builder.hash = Some(hash);
        }
        if let Some(best_bid) = optional_decimal(change.get("best_bid"), "best_bid")? {
            builder.best_bid = Some(best_bid);
        }
        if let Some(best_ask) = optional_decimal(change.get("best_ask"), "best_ask")? {
            builder.best_ask = Some(best_ask);
        }
        builder.changes.push(LevelChange { price, size, side });
    }
    Ok(by_token
        .into_iter()
        .map(|(token_id, builder)| ParsedMarketEvent {
            exchange_ts_ms,
            payload: EventPayload::BookDelta(BookDelta {
                token_id,
                exchange_ts_ms,
                sequence: optional_u64(object.get("sequence")),
                hash: builder.hash,
                best_bid: builder.best_bid,
                best_ask: builder.best_ask,
                changes: builder.changes,
            }),
        })
        .collect())
}

fn parse_trade(
    object: &serde_json::Map<String, Value>,
) -> Result<ParsedMarketEvent, ClobParseError> {
    let token_id = required_string(object, &["asset_id", "token_id"], "trade asset_id")?;
    let exchange_ts_ms = required_timestamp(object.get("timestamp"), "trade timestamp")?;
    let price = required_decimal(object.get("price"), "trade price")?;
    let size = required_decimal(object.get("size"), "trade size")?;
    if price < Decimal::ZERO || price > Decimal::ONE || size <= Decimal::ZERO {
        return Err(ClobParseError::Protocol(
            "trade price/size outside valid range".to_string(),
        ));
    }
    let side = parse_side(
        object
            .get("side")
            .and_then(Value::as_str)
            .ok_or_else(|| ClobParseError::Protocol("trade lacks side".to_string()))?,
    )?;
    Ok(ParsedMarketEvent {
        exchange_ts_ms,
        payload: EventPayload::PublicTrade(PublicTrade {
            token_id,
            exchange_ts_ms,
            price,
            size,
            side,
            trade_id: optional_string(object.get("trade_id"))
                .or_else(|| optional_string(object.get("transaction_hash"))),
            source: crate::model::PublicTradeSource::ClobWs,
        }),
    })
}

fn parse_tick_size_change(
    object: &serde_json::Map<String, Value>,
) -> Result<ParsedMarketEvent, ClobParseError> {
    let token_id = required_string(object, &["asset_id", "token_id"], "tick asset_id")?;
    let exchange_ts_ms = required_timestamp(object.get("timestamp"), "tick timestamp")?;
    let new_tick_size = required_decimal(object.get("new_tick_size"), "new_tick_size")?;
    if new_tick_size <= Decimal::ZERO || new_tick_size > Decimal::ONE {
        return Err(ClobParseError::Protocol(
            "new_tick_size must be within (0, 1]".to_string(),
        ));
    }
    Ok(ParsedMarketEvent {
        exchange_ts_ms,
        payload: EventPayload::TickSizeChange(TickSizeChange {
            token_id,
            exchange_ts_ms,
            old_tick_size: optional_decimal(object.get("old_tick_size"), "old_tick_size")?,
            new_tick_size,
        }),
    })
}

fn parse_levels(value: Option<&Value>, field: &str) -> Result<Vec<Level>, ClobParseError> {
    let Some(value) = value else {
        return Ok(Vec::new());
    };
    let rows = value
        .as_array()
        .ok_or_else(|| ClobParseError::Protocol(format!("{field} must be an array")))?;
    let mut levels = Vec::with_capacity(rows.len());
    for row in rows {
        let object = row
            .as_object()
            .ok_or_else(|| ClobParseError::Protocol(format!("{field} level must be an object")))?;
        let price = required_decimal(object.get("price"), &format!("{field} price"))?;
        let size = required_decimal(object.get("size"), &format!("{field} size"))?;
        if price < Decimal::ZERO || price > Decimal::ONE || size < Decimal::ZERO {
            return Err(ClobParseError::Protocol(format!(
                "{field} level price/size outside valid range"
            )));
        }
        levels.push(Level { price, size });
    }
    Ok(levels)
}

fn required_string(
    object: &serde_json::Map<String, Value>,
    aliases: &[&str],
    field: &str,
) -> Result<String, ClobParseError> {
    for alias in aliases {
        if let Some(value) = object.get(*alias).and_then(Value::as_str) {
            if !value.trim().is_empty() {
                return Ok(value.trim().to_string());
            }
        }
    }
    Err(ClobParseError::Protocol(format!("{field} is required")))
}

fn optional_raw_string(value: Option<&Value>) -> Option<String> {
    value.and_then(Value::as_str).map(ToString::to_string)
}

fn optional_string(value: Option<&Value>) -> Option<String> {
    value
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|value| !value.is_empty())
        .map(ToString::to_string)
}

fn required_timestamp(value: Option<&Value>, field: &str) -> Result<TimestampMs, ClobParseError> {
    let value = value.ok_or_else(|| ClobParseError::Protocol(format!("{field} is required")))?;
    match value {
        Value::Number(number) => number.as_i64().filter(|value| *value > 0).ok_or_else(|| {
            ClobParseError::Protocol(format!("{field} is not a positive millisecond"))
        }),
        Value::String(raw) => raw
            .parse::<i64>()
            .ok()
            .filter(|value| *value > 0)
            .ok_or_else(|| {
                ClobParseError::Protocol(format!("{field} is not a positive millisecond"))
            }),
        _ => Err(ClobParseError::Protocol(format!(
            "{field} must be integer milliseconds"
        ))),
    }
}

fn optional_u64(value: Option<&Value>) -> Option<u64> {
    value.and_then(|value| match value {
        Value::Number(number) => number.as_u64(),
        Value::String(raw) => raw.parse().ok(),
        _ => None,
    })
}

fn required_decimal(value: Option<&Value>, field: &str) -> Result<Decimal, ClobParseError> {
    let text = match value {
        Some(Value::String(value)) => value.clone(),
        Some(value @ Value::Number(_)) => value.to_string(),
        _ => {
            return Err(ClobParseError::Protocol(format!("{field} is required")));
        }
    };
    Decimal::from_str_exact(&text)
        .map_err(|error| ClobParseError::Protocol(format!("{field} is invalid: {error}")))
}

fn optional_decimal(value: Option<&Value>, field: &str) -> Result<Option<Decimal>, ClobParseError> {
    match value {
        None | Some(Value::Null) => Ok(None),
        Some(_) => required_decimal(value, field).map(Some),
    }
}

fn parse_side(value: &str) -> Result<Side, ClobParseError> {
    match value.trim().to_ascii_uppercase().as_str() {
        "BUY" => Ok(Side::Buy),
        "SELL" => Ok(Side::Sell),
        other => Err(ClobParseError::Protocol(format!("unknown side {other}"))),
    }
}
