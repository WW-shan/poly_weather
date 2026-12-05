//! Independent denominator support for the readiness gates.
//!
//! The journal's own trade and lifecycle counters are useful diagnostics but
//! cannot prove their own completeness. This module turns an independent
//! public re-sweep into a deterministic trade export and a hash-bound
//! attestation that the coverage evaluator can consume.

use crate::client::PublicClient;
use crate::model::{
    trade_identity_key, trade_occurrence_key, trade_payload_key, MarketMetadata, PublicTrade,
};
use futures_util::StreamExt;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;
use std::time::Duration;
use thiserror::Error;
use tokio::sync::Mutex;
use tokio::time::Instant;

pub const TRADE_EXPORT_SCHEMA: &str = "polyweather.independent_trade_denominator_export.v1";
pub const ATTESTED_DENOMINATORS_SCHEMA: &str = "polyweather.attested_denominators.v1";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct DenominatorWindow {
    pub started_at_ms: i64,
    pub ended_at_ms: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CountedTradeRow {
    pub identity: String,
    pub token_id: String,
    pub exchange_ts_ms: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ConditionTradeExport {
    pub condition_id: String,
    pub pages: u64,
    pub rows_seen: u64,
    pub in_window_rows: u64,
    pub out_of_window_rows: u64,
    pub out_of_scope_rows: u64,
    pub invalid_rows: u64,
    pub unique_trades: u64,
    pub first_exchange_ts_ms: Option<i64>,
    pub last_exchange_ts_ms: Option<i64>,
    pub complete: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DenominatorTradeExport {
    pub schema: String,
    pub generated_at_ms: i64,
    pub session_id: String,
    pub source: String,
    pub window: DenominatorWindow,
    pub conditions: Vec<ConditionTradeExport>,
    pub rows: Vec<CountedTradeRow>,
    pub unique_trades: u64,
    pub rows_seen: u64,
    pub incomplete_conditions: u64,
    pub sweep_complete: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WindowTradeCount {
    pub in_window_rows: u64,
    pub out_of_window_rows: u64,
    pub out_of_scope_rows: u64,
    pub unique_trades: u64,
    pub rows: Vec<CountedTradeRow>,
}

#[derive(Debug, Error)]
pub enum DenominatorError {
    #[error("denominator json error: {0}")]
    Json(String),
    #[error("denominator evidence is invalid: {0}")]
    Invalid(String),
}

#[derive(Debug, Deserialize)]
struct CoverageWindowReport {
    session_id: String,
    facts: CoverageWindowFacts,
}

#[derive(Debug, Deserialize)]
struct CoverageWindowFacts {
    session_started_at_ms: i64,
    session_ended_at_ms: i64,
}

/// Parse the session window from a compact coverage report.
///
/// The report is already a reviewed artifact; this function deliberately
/// accepts only the two facts needed to scope an independent re-sweep.
pub fn parse_coverage_window_json(
    bytes: &[u8],
) -> Result<(String, DenominatorWindow), DenominatorError> {
    let report: CoverageWindowReport =
        serde_json::from_slice(bytes).map_err(|error| DenominatorError::Json(error.to_string()))?;
    if report.session_id.trim().is_empty() {
        return Err(DenominatorError::Invalid(
            "coverage report has an empty session id".to_string(),
        ));
    }
    if report.facts.session_started_at_ms <= 0
        || report.facts.session_ended_at_ms < report.facts.session_started_at_ms
    {
        return Err(DenominatorError::Invalid(
            "coverage report has an invalid session window".to_string(),
        ));
    }
    Ok((
        report.session_id,
        DenominatorWindow {
            started_at_ms: report.facts.session_started_at_ms,
            ended_at_ms: report.facts.session_ended_at_ms,
        },
    ))
}

/// Count unique public trades in a point-in-time window for a token scope.
///
/// Rows with a canonical `trade_id` are deduplicated by the same identity key
/// the journal uses. Rows without one retain a per-payload occurrence ordinal,
/// so two genuinely identical fills are not collapsed into one. Pagination
/// overlap for an ambiguous row is only distinguishable when the upstream
/// cursor does not repeat it; the export records this limitation explicitly.
pub fn count_window_trades(
    window: &DenominatorWindow,
    token_ids: &BTreeSet<String>,
    trades: &[PublicTrade],
) -> WindowTradeCount {
    let mut occurrences: BTreeMap<String, u64> = BTreeMap::new();
    let mut seen = BTreeSet::new();
    let mut rows = Vec::new();
    let mut in_window_rows = 0u64;
    let mut out_of_window_rows = 0u64;
    let mut out_of_scope_rows = 0u64;
    for trade in trades {
        if !token_ids.contains(&trade.token_id) {
            out_of_scope_rows += 1;
            continue;
        }
        if trade.exchange_ts_ms < window.started_at_ms || trade.exchange_ts_ms > window.ended_at_ms
        {
            out_of_window_rows += 1;
            continue;
        }
        in_window_rows += 1;
        let identity = if trade.trade_id.is_some() {
            trade_identity_key(trade)
        } else {
            let payload = trade_payload_key(trade);
            let occurrence = occurrences.entry(payload).or_insert(0);
            let identity = trade_occurrence_key(trade, *occurrence);
            *occurrence = occurrence.saturating_add(1);
            identity
        };
        if seen.insert(identity.clone()) {
            rows.push(CountedTradeRow {
                identity,
                token_id: trade.token_id.clone(),
                exchange_ts_ms: trade.exchange_ts_ms,
            });
        }
    }
    WindowTradeCount {
        in_window_rows,
        out_of_window_rows,
        out_of_scope_rows,
        unique_trades: rows.len() as u64,
        rows,
    }
}

/// Build the compact operator-attested denominator document.
pub fn attested_denominators_json(
    source: &str,
    source_sha256: &str,
    observed_at_ms: i64,
    expected_public_trades: u64,
    lifecycle_closes: u64,
) -> Result<Value, DenominatorError> {
    if source.trim().is_empty() || source_sha256.trim().is_empty() {
        return Err(DenominatorError::Invalid(
            "attested denominators must name a source and its sha256".to_string(),
        ));
    }
    if observed_at_ms <= 0 {
        return Err(DenominatorError::Invalid(
            "attested denominators must record when the count was observed".to_string(),
        ));
    }
    Ok(json!({
        "schema": ATTESTED_DENOMINATORS_SCHEMA,
        "source": source,
        "source_sha256": source_sha256,
        "observed_at_ms": observed_at_ms,
        "expected_public_trades": expected_public_trades,
        "lifecycle_closes": lifecycle_closes,
    }))
}

/// Build the deterministic export from per-condition sweep results.
///
/// A non-empty set of conditions is required. The export may be written even
/// when a condition is incomplete, but `sweep_complete` then remains false and
/// the caller must refuse to attest it.
pub fn build_trade_export(
    session_id: &str,
    window: DenominatorWindow,
    generated_at_ms: i64,
    mut conditions: Vec<ConditionTradeExport>,
    mut rows: Vec<CountedTradeRow>,
) -> Result<DenominatorTradeExport, DenominatorError> {
    if session_id.trim().is_empty() {
        return Err(DenominatorError::Invalid(
            "trade export has an empty session id".to_string(),
        ));
    }
    if generated_at_ms <= 0 {
        return Err(DenominatorError::Invalid(
            "trade export must record when it was generated".to_string(),
        ));
    }
    if window.started_at_ms <= 0 || window.ended_at_ms < window.started_at_ms {
        return Err(DenominatorError::Invalid(
            "trade export has an invalid window".to_string(),
        ));
    }
    if conditions.is_empty() {
        return Err(DenominatorError::Invalid(
            "trade export has no conditions".to_string(),
        ));
    }
    conditions.sort_by(|left, right| left.condition_id.cmp(&right.condition_id));
    rows.sort_by(|left, right| {
        left.token_id
            .cmp(&right.token_id)
            .then_with(|| left.exchange_ts_ms.cmp(&right.exchange_ts_ms))
            .then_with(|| left.identity.cmp(&right.identity))
    });
    let incomplete_conditions = conditions.iter().filter(|c| !c.complete).count() as u64;
    let sweep_complete = incomplete_conditions == 0;
    let rows_seen = conditions.iter().map(|c| c.rows_seen).sum();
    let unique_trades = rows.len() as u64;
    Ok(DenominatorTradeExport {
        schema: TRADE_EXPORT_SCHEMA.to_string(),
        generated_at_ms,
        session_id: session_id.to_string(),
        source: "public Data API condition-scoped independent re-sweep".to_string(),
        window,
        conditions,
        rows,
        unique_trades,
        rows_seen,
        incomplete_conditions,
        sweep_complete,
    })
}

#[derive(Debug, Clone, Copy)]
pub struct DenominatorSweepOptions {
    pub workers: usize,
    pub page_limit: u32,
    pub max_pages_per_condition: usize,
    pub requests_per_second: u64,
}

impl Default for DenominatorSweepOptions {
    fn default() -> Self {
        Self {
            workers: 4,
            page_limit: 1_000,
            max_pages_per_condition: 10,
            requests_per_second: 8,
        }
    }
}

#[derive(Clone)]
struct SweepPacer {
    next: Arc<Mutex<Instant>>,
    interval: Duration,
}

impl SweepPacer {
    fn new(interval: Duration) -> Self {
        Self {
            next: Arc::new(Mutex::new(Instant::now())),
            interval,
        }
    }

    async fn wait(&self) {
        if self.interval.is_zero() {
            return;
        }
        let mut next = self.next.lock().await;
        let now = Instant::now();
        let slot = (*next).max(now);
        *next = slot + self.interval;
        drop(next);
        tokio::time::sleep_until(slot).await;
    }
}

/// Re-query the public Data API for every admitted condition and produce a
/// deterministic, hashable trade denominator export.
///
/// This is deliberately independent of the journal's own `TradeSweep` and
/// public-trade rows. It still uses the same public upstream API, so the
/// attestation records that the source is a re-sweep rather than an external
/// truth oracle.
pub async fn sweep_public_trade_denominator(
    client: &PublicClient,
    session_id: String,
    window: DenominatorWindow,
    markets: &BTreeMap<String, MarketMetadata>,
    options: DenominatorSweepOptions,
    generated_at_ms: i64,
) -> Result<DenominatorTradeExport, DenominatorError> {
    let workers = options.workers.max(1);
    let page_limit = options.page_limit.max(1);
    let max_pages = options.max_pages_per_condition.max(1);
    let requests_per_second = options.requests_per_second.max(1);
    let pacer = Arc::new(SweepPacer::new(Duration::from_millis(
        1_000 / requests_per_second,
    )));
    let tasks = markets.values().map(|market| {
        let client = client.clone();
        let condition_id = market.condition_id.clone();
        let token_ids = market
            .outcomes
            .iter()
            .map(|leg| leg.token_id.clone())
            .collect::<BTreeSet<_>>();
        let pacer = Arc::clone(&pacer);
        async move {
            sweep_one_condition(
                &client,
                condition_id,
                token_ids,
                window,
                page_limit,
                max_pages,
                pacer,
            )
            .await
        }
    });
    let results = futures_util::stream::iter(tasks)
        .buffer_unordered(workers)
        .collect::<Vec<_>>()
        .await;
    let mut conditions = Vec::with_capacity(results.len());
    let mut rows = Vec::new();
    for (condition, mut condition_rows) in results {
        rows.append(&mut condition_rows);
        conditions.push(condition);
    }
    build_trade_export(&session_id, window, generated_at_ms, conditions, rows)
}

async fn sweep_one_condition(
    client: &PublicClient,
    condition_id: String,
    token_ids: BTreeSet<String>,
    window: DenominatorWindow,
    page_limit: u32,
    max_pages: usize,
    pacer: Arc<SweepPacer>,
) -> (ConditionTradeExport, Vec<CountedTradeRow>) {
    let mut cursor: Option<String> = None;
    let mut all_rows = Vec::new();
    let mut pages = 0u64;
    let mut rows_seen = 0u64;
    let mut invalid_rows = 0u64;
    let mut reached_boundary = false;
    let mut error: Option<String> = None;
    for _ in 0..max_pages {
        pacer.wait().await;
        let page = match client
            .fetch_trade_page(&condition_id, cursor.as_deref(), page_limit)
            .await
        {
            Ok(page) => page,
            Err(fetch_error) => {
                error = Some(fetch_error.to_string());
                break;
            }
        };
        pages += 1;
        invalid_rows = invalid_rows.saturating_add(page.invalid_rows as u64);
        rows_seen = rows_seen.saturating_add(page.rows.len() as u64);
        let oldest_in_scope = page
            .rows
            .iter()
            .filter(|trade| token_ids.contains(&trade.token_id))
            .map(|trade| trade.exchange_ts_ms)
            .min();
        let has_more = page.has_more;
        let next_cursor = page.next_cursor.clone();
        all_rows.extend(page.rows);
        if !has_more || oldest_in_scope.is_some_and(|oldest| oldest < window.started_at_ms) {
            reached_boundary = true;
            break;
        }
        let Some(next_cursor) = next_cursor else {
            reached_boundary = true;
            break;
        };
        cursor = Some(next_cursor);
    }
    if !reached_boundary && error.is_none() {
        error = Some(format!(
            "page cap {max_pages} reached before window boundary"
        ));
    }
    let counted = count_window_trades(&window, &token_ids, &all_rows);
    let first_exchange_ts_ms = counted.rows.iter().map(|row| row.exchange_ts_ms).min();
    let last_exchange_ts_ms = counted.rows.iter().map(|row| row.exchange_ts_ms).max();
    let complete = reached_boundary && invalid_rows == 0 && error.is_none();
    (
        ConditionTradeExport {
            condition_id,
            pages,
            rows_seen,
            in_window_rows: counted.in_window_rows,
            out_of_window_rows: counted.out_of_window_rows,
            out_of_scope_rows: counted.out_of_scope_rows,
            invalid_rows,
            unique_trades: counted.unique_trades,
            first_exchange_ts_ms,
            last_exchange_ts_ms,
            complete,
            error,
        },
        counted.rows,
    )
}

/// Hex-encoded SHA-256 over exact bytes. The attested denominator file binds
/// its source export through this value.
pub fn sha256_hex(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
