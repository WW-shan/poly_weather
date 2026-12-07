use crate::model::{BookSnapshot, Level, PublicTrade, Side, TimestampMs};
use rust_decimal::Decimal;
use serde_json::Value;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum PublicApiError {
    #[error("public api json error: {0}")]
    Json(String),
    #[error("public api protocol error: {0}")]
    Protocol(String),
    #[error("public api transport error: {0}")]
    Transport(String),
    #[error("public api HTTP status {status}: {message}")]
    HttpStatus { status: u16, message: String },
    #[error("public api incomplete books response: missing {missing_token_ids:?}")]
    IncompleteBooks {
        returned_token_ids: Vec<String>,
        missing_token_ids: Vec<String>,
    },
}

impl PublicApiError {
    pub(crate) fn returned_book_token_ids(&self) -> Option<&[String]> {
        match self {
            Self::IncompleteBooks {
                returned_token_ids, ..
            } => Some(returned_token_ids),
            Self::Json(_) | Self::Protocol(_) | Self::Transport(_) | Self::HttpStatus { .. } => {
                None
            }
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TradePage {
    pub rows: Vec<PublicTrade>,
    pub next_cursor: Option<String>,
    pub has_more: bool,
    pub invalid_rows: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GammaResolutionOutcome {
    pub token_id: String,
    pub label: String,
    pub price: Option<Decimal>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GammaMarketResolution {
    pub condition_id: String,
    pub closed: bool,
    pub closed_time_ms: Option<TimestampMs>,
    pub uma_resolution_status: Option<String>,
    pub outcomes: Vec<GammaResolutionOutcome>,
    pub winning_token_id: Option<String>,
    pub exact_settlement: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GammaResolutionPage {
    pub rows: Vec<GammaMarketResolution>,
    pub invalid_rows: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ClobMarketMetadata {
    pub condition_id: String,
    pub minimum_order_size: Option<Decimal>,
    pub minimum_tick_size: Option<Decimal>,
    pub accepting_orders: Option<bool>,
    pub active: Option<bool>,
    pub closed: Option<bool>,
}

pub fn parse_clob_market_metadata(
    payload: &serde_json::Value,
) -> Result<ClobMarketMetadata, PublicApiError> {
    let object = payload
        .as_object()
        .ok_or_else(|| PublicApiError::Protocol("CLOB market must be an object".to_string()))?;
    let condition_id = object
        .get("condition_id")
        .or_else(|| object.get("conditionId"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|value| !value.is_empty())
        .ok_or_else(|| PublicApiError::Protocol("CLOB market lacks condition id".to_string()))?
        .to_ascii_lowercase();
    Ok(ClobMarketMetadata {
        condition_id,
        minimum_order_size: optional_decimal(
            object.get("minimum_order_size"),
            "minimum_order_size",
        )?,
        minimum_tick_size: optional_decimal(object.get("minimum_tick_size"), "minimum_tick_size")?,
        accepting_orders: object.get("accepting_orders").and_then(Value::as_bool),
        active: object.get("active").and_then(Value::as_bool),
        closed: object.get("closed").and_then(Value::as_bool),
    })
}

pub fn parse_gamma_resolution_page(
    payload: &serde_json::Value,
) -> Result<GammaResolutionPage, PublicApiError> {
    let rows = payload
        .as_array()
        .ok_or_else(|| PublicApiError::Protocol("Gamma markets must be an array".to_string()))?;
    let mut resolutions = Vec::new();
    let mut invalid_rows = 0;
    for row in rows {
        match parse_gamma_resolution_row(row) {
            Ok(Some(resolution)) => resolutions.push(resolution),
            Ok(None) => invalid_rows += 1,
            Err(_) => invalid_rows += 1,
        }
    }
    Ok(GammaResolutionPage {
        rows: resolutions,
        invalid_rows,
    })
}

fn parse_gamma_resolution_row(
    value: &Value,
) -> Result<Option<GammaMarketResolution>, PublicApiError> {
    let Some(object) = value.as_object() else {
        return Ok(None);
    };
    let condition_id = object
        .get("conditionId")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|value| !value.is_empty())
        .map(|value| value.to_ascii_lowercase());
    let Some(condition_id) = condition_id else {
        return Ok(None);
    };
    let labels = parse_market_string_list(object.get("outcomes"), "outcomes")?;
    let tokens = parse_market_string_list(object.get("clobTokenIds"), "clobTokenIds")?;
    let prices = parse_market_decimal_list(object.get("outcomePrices"), "outcomePrices")?;
    if tokens.len() != labels.len() || prices.len() != labels.len() || tokens.is_empty() {
        return Ok(None);
    }
    let outcomes = tokens
        .into_iter()
        .zip(labels)
        .zip(prices)
        .enumerate()
        .map(
            |(index, ((token_id, label), price))| GammaResolutionOutcome {
                token_id,
                label: if label.is_empty() {
                    format!("outcome-{index}")
                } else {
                    label
                },
                price,
            },
        )
        .collect::<Vec<_>>();
    let closed = object
        .get("closed")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let closed_time_ms = object
        .get("closedTime")
        .and_then(Value::as_str)
        .and_then(parse_gamma_timestamp_ms);
    // Gamma's current market rows expose the public resolution state as
    // `resolutionStatus` and may carry an empty `umaResolutionStatuses`
    // array. Older rows exposed the singular `umaResolutionStatus`. Accept
    // both, but still require an exact 0/1 outcome vector below.
    let uma_resolution_status =
        ["umaResolutionStatus", "resolutionStatus"]
            .iter()
            .find_map(|key| {
                object
                    .get(*key)
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .filter(|value| !value.is_empty())
                    .map(|value| value.to_ascii_lowercase())
            });

    let winning = if closed
        && closed_time_ms.is_some()
        && uma_resolution_status.as_deref() == Some("resolved")
    {
        exact_single_winner(&outcomes).map(|index| outcomes[index].token_id.clone())
    } else {
        None
    };
    let exact_settlement = winning.is_some();
    Ok(Some(GammaMarketResolution {
        condition_id,
        closed,
        closed_time_ms,
        uma_resolution_status,
        outcomes,
        winning_token_id: winning,
        exact_settlement,
    }))
}

fn exact_single_winner(outcomes: &[GammaResolutionOutcome]) -> Option<usize> {
    let mut winner = None;
    for (index, outcome) in outcomes.iter().enumerate() {
        let price = outcome.price?;
        if price == Decimal::ONE {
            if winner.is_some() {
                return None;
            }
            winner = Some(index);
        } else if price != Decimal::ZERO {
            return None;
        }
    }
    winner
}

fn parse_market_string_list(
    value: Option<&Value>,
    field: &str,
) -> Result<Vec<String>, PublicApiError> {
    let Some(value) = value else {
        return Ok(Vec::new());
    };
    let rows = match value {
        Value::Array(rows) => rows.clone(),
        Value::String(raw) => serde_json::from_str::<Vec<Value>>(raw).map_err(|error| {
            PublicApiError::Protocol(format!("{field} is not a JSON array: {error}"))
        })?,
        _ => {
            return Err(PublicApiError::Protocol(format!(
                "{field} must be an array or JSON string"
            )))
        }
    };
    rows.into_iter()
        .map(|row| {
            row.as_str()
                .map(str::trim)
                .filter(|value| !value.is_empty())
                .map(ToString::to_string)
                .ok_or_else(|| PublicApiError::Protocol(format!("{field} contains a non-string")))
        })
        .collect()
}

fn parse_market_decimal_list(
    value: Option<&Value>,
    field: &str,
) -> Result<Vec<Option<Decimal>>, PublicApiError> {
    let Some(value) = value else {
        return Ok(Vec::new());
    };
    let rows = match value {
        Value::Array(rows) => rows.clone(),
        Value::String(raw) => serde_json::from_str::<Vec<Value>>(raw).map_err(|error| {
            PublicApiError::Protocol(format!("{field} is not a JSON array: {error}"))
        })?,
        _ => {
            return Err(PublicApiError::Protocol(format!(
                "{field} must be an array or JSON string"
            )))
        }
    };
    Ok(rows
        .iter()
        .map(|row| decimal_value(Some(row)))
        .collect::<Vec<_>>())
}

fn parse_gamma_timestamp_ms(raw: &str) -> Option<TimestampMs> {
    let text = raw.trim();
    if text.is_empty() {
        return None;
    }
    if let Ok(value) = chrono::DateTime::parse_from_rfc3339(text) {
        return Some(value.timestamp_millis());
    }
    for format in [
        "%Y-%m-%d %H:%M:%S%.f%:z",
        "%Y-%m-%dT%H:%M:%S%.f%:z",
        "%Y-%m-%d %H:%M:%S%.f%#z",
        "%Y-%m-%dT%H:%M:%S%.f%#z",
    ] {
        if let Ok(value) = chrono::DateTime::parse_from_str(text, format) {
            return Some(value.timestamp_millis());
        }
    }
    None
}

pub fn parse_books_response(
    payload: &serde_json::Value,
) -> Result<Vec<BookSnapshot>, PublicApiError> {
    let rows = if let Some(rows) = payload.as_array() {
        rows
    } else {
        payload
            .get("books")
            .and_then(Value::as_array)
            .ok_or_else(|| {
                PublicApiError::Protocol("CLOB /books response must be an array".to_string())
            })?
    };
    let mut books = Vec::with_capacity(rows.len());
    for row in rows {
        let object = row
            .as_object()
            .ok_or_else(|| PublicApiError::Protocol("book row must be an object".to_string()))?;
        let token_id = object
            .get("asset_id")
            .or_else(|| object.get("token_id"))
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .ok_or_else(|| PublicApiError::Protocol("book row lacks token id".to_string()))?
            .to_string();
        let exchange_ts_ms = required_timestamp(object.get("timestamp"), "book timestamp")?;
        let bids = parse_levels(object.get("bids"), "book bids")?;
        let asks = parse_levels(object.get("asks"), "book asks")?;
        books.push(BookSnapshot {
            token_id,
            exchange_ts_ms,
            sequence: optional_u64(object.get("sequence")),
            hash: optional_string(object.get("hash")),
            market: optional_string(object.get("market")),
            neg_risk: object.get("neg_risk").and_then(Value::as_bool),
            version: optional_string(object.get("version")),
            last_trade_price: optional_raw_string(object.get("last_trade_price")),
            bids,
            asks,
            tick_size: optional_decimal(object.get("tick_size"), "tick_size")?,
            min_order_size: optional_decimal(object.get("min_order_size"), "min_order_size")?,
        });
    }
    Ok(books)
}

pub fn parse_trade_page(payload: &serde_json::Value) -> Result<TradePage, PublicApiError> {
    let object = payload
        .as_object()
        .ok_or_else(|| PublicApiError::Protocol("trade page must be an object".to_string()))?;
    let rows = object
        .get("data")
        .and_then(Value::as_array)
        .ok_or_else(|| PublicApiError::Protocol("trade page lacks data array".to_string()))?;
    let pagination = object
        .get("pagination")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            PublicApiError::Protocol("trade page lacks pagination object".to_string())
        })?;
    let has_more = pagination
        .get("has_more")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            PublicApiError::Protocol("pagination.has_more must be boolean".to_string())
        })?;
    let next_cursor = pagination
        .get("next_cursor")
        .and_then(Value::as_str)
        .map(ToString::to_string)
        .filter(|value| !value.is_empty());
    if has_more && next_cursor.is_none() {
        return Err(PublicApiError::Protocol(
            "pagination.has_more is true but next_cursor is missing".to_string(),
        ));
    }
    if !has_more && next_cursor.is_some() {
        return Err(PublicApiError::Protocol(
            "terminal trade page unexpectedly has next_cursor".to_string(),
        ));
    }

    let mut trades = Vec::new();
    let mut invalid_rows = 0;
    for row in rows {
        let Some(trade) = parse_trade_row(row) else {
            invalid_rows += 1;
            continue;
        };
        trades.push(trade);
    }
    Ok(TradePage {
        rows: trades,
        next_cursor,
        has_more,
        invalid_rows,
    })
}

fn parse_trade_row(value: &Value) -> Option<PublicTrade> {
    let object = value.as_object()?;
    let token_id = object
        .get("asset")
        .or_else(|| object.get("token_id"))?
        .as_str()?
        .trim()
        .to_string();
    if token_id.is_empty() {
        return None;
    }
    let raw_timestamp = match object.get("timestamp").or_else(|| object.get("ts"))? {
        Value::String(value) => value.parse::<i64>().ok()?,
        Value::Number(value) => value.as_i64()?,
        _ => return None,
    };
    if raw_timestamp <= 0 {
        return None;
    }
    let exchange_ts_ms = if raw_timestamp < 1_000_000_000_000 {
        raw_timestamp.saturating_mul(1_000)
    } else {
        raw_timestamp
    };
    let price = decimal_value(object.get("price"))?;
    let size = decimal_value(object.get("size"))?;
    if price < Decimal::ZERO || price > Decimal::ONE || size <= Decimal::ZERO {
        return None;
    }
    let side = match object
        .get("side")?
        .as_str()?
        .trim()
        .to_ascii_uppercase()
        .as_str()
    {
        "BUY" => Side::Buy,
        "SELL" => Side::Sell,
        _ => return None,
    };
    let transaction = optional_string(
        object
            .get("transactionHash")
            .or_else(|| object.get("transaction_hash")),
    );
    let wallet = optional_string(
        object
            .get("proxyWallet")
            .or_else(|| object.get("proxy_wallet"))
            .or_else(|| object.get("wallet")),
    );
    let order = optional_string(object.get("orderHash").or_else(|| object.get("order_hash")));
    let log_index = object
        .get("logIndex")
        .or_else(|| object.get("log_index"))
        .and_then(|value| match value {
            Value::String(value) => Some(value.clone()),
            Value::Number(value) => Some(value.to_string()),
            _ => None,
        });
    let identity_parts = [transaction, wallet, order, log_index]
        .into_iter()
        .flatten()
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>();
    let trade_id = if identity_parts.is_empty() {
        optional_string(object.get("trade_id"))
    } else {
        Some(identity_parts.join("|"))
    };
    Some(PublicTrade {
        token_id,
        exchange_ts_ms,
        price,
        size,
        side,
        trade_id,
        source: crate::model::PublicTradeSource::DataApi,
    })
}

fn parse_levels(value: Option<&Value>, field: &str) -> Result<Vec<Level>, PublicApiError> {
    let Some(value) = value else {
        return Ok(Vec::new());
    };
    let rows = value
        .as_array()
        .ok_or_else(|| PublicApiError::Protocol(format!("{field} must be an array")))?;
    let mut levels = Vec::with_capacity(rows.len());
    for row in rows {
        let object = row
            .as_object()
            .ok_or_else(|| PublicApiError::Protocol(format!("{field} level must be an object")))?;
        let price = decimal_value(object.get("price"))
            .ok_or_else(|| PublicApiError::Protocol(format!("{field} price is invalid")))?;
        let size = decimal_value(object.get("size"))
            .ok_or_else(|| PublicApiError::Protocol(format!("{field} size is invalid")))?;
        if price < Decimal::ZERO || price > Decimal::ONE || size < Decimal::ZERO {
            return Err(PublicApiError::Protocol(format!(
                "{field} level price/size outside valid range"
            )));
        }
        levels.push(Level { price, size });
    }
    Ok(levels)
}

fn required_timestamp(value: Option<&Value>, field: &str) -> Result<TimestampMs, PublicApiError> {
    let value = value.ok_or_else(|| PublicApiError::Protocol(format!("{field} is required")))?;
    let timestamp = match value {
        Value::String(value) => value.parse::<i64>().ok(),
        Value::Number(value) => value.as_i64(),
        _ => None,
    };
    timestamp
        .filter(|value| *value > 0)
        .ok_or_else(|| PublicApiError::Protocol(format!("{field} must be positive milliseconds")))
}

fn optional_u64(value: Option<&Value>) -> Option<u64> {
    value.and_then(|value| match value {
        Value::String(value) => value.parse().ok(),
        Value::Number(value) => value.as_u64(),
        _ => None,
    })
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

fn optional_decimal(value: Option<&Value>, field: &str) -> Result<Option<Decimal>, PublicApiError> {
    match value {
        None | Some(Value::Null) => Ok(None),
        Some(value) => decimal_value(Some(value))
            .map(Some)
            .ok_or_else(|| PublicApiError::Protocol(format!("{field} is invalid"))),
    }
}

fn decimal_value(value: Option<&Value>) -> Option<Decimal> {
    let value = value?;
    let text = match value {
        Value::String(value) => value.clone(),
        Value::Number(value) => value.to_string(),
        _ => return None,
    };
    Decimal::from_str_exact(&text).ok()
}
