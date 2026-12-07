//! Post-run public Gamma resolution evidence.
//!
//! This evidence is deliberately separate from the append-only event-time
//! journal. A post-run sweep can label a market that closed near the end of a
//! collection window, but it must never be replayed as if it were known at an
//! earlier decision time.

use crate::collector::resolution_matches_market;
use crate::journal::{EventPayload, JournalRecord};
use crate::model::{MarketMetadata, TimestampMs};
use crate::public_api::GammaMarketResolution;
use flate2::read::MultiGzDecoder;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom};
use std::path::Path;
use thiserror::Error;

pub const POSTRUN_SCHEMA: &str = "polyweather.postrun_resolution_evidence.v1";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PostrunResolutionStatus {
    Closed,
    Settled,
    Unresolved,
    Missing,
    Invalid,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PostrunResolution {
    pub condition_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub slug: Option<String>,
    pub token_ids: Vec<String>,
    pub status: PostrunResolutionStatus,
    pub closed: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub closed_time_ms: Option<TimestampMs>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub uma_resolution_status: Option<String>,
    pub exact_settlement: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub winning_token_id: Option<String>,
    pub observed_at_ms: TimestampMs,
    pub source: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PostrunResolutionEvidence {
    pub schema: String,
    pub generated_at_ms: TimestampMs,
    pub source_journal: String,
    /// Full-file SHA-256 of the journal this evidence was generated from.
    /// Required for a new final-window attestation; omitted on historical
    /// evidence produced before this binding existed.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_journal_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_journal_bytes: Option<u64>,
    pub session_id: String,
    pub postrun: bool,
    pub conditions: Vec<PostrunResolution>,
    pub note: String,
    /// How many conditions the journal admitted, before any `--max-conditions`
    /// truncation. Without this a truncated sweep is indistinguishable from a
    /// complete one, because `conditions` only ever lists what was queried.
    pub admitted_conditions: usize,
    /// How many conditions this sweep actually queried.
    pub swept_conditions: usize,
    /// True only when every admitted condition was queried. A truncated sweep
    /// must not present itself as complete evidence.
    pub sweep_complete: bool,
}

#[derive(Debug, Error)]
pub enum PostrunError {
    #[error("post-run evidence io error: {0}")]
    Io(String),
    #[error("post-run evidence json error: {0}")]
    Json(String),
    #[error("post-run evidence schema mismatch: {0}")]
    Schema(String),
    #[error("post-run evidence is invalid: {0}")]
    Invalid(String),
}

impl PostrunResolutionEvidence {
    /// Count rows that cannot support a resolution claim.
    ///
    /// `Missing` means the post-run source had no row at all for an admitted
    /// condition. Every other status is checked against its own fields so a
    /// contradictory row (for example `Settled` without a winner or
    /// `Unresolved` with `closed=true`) is counted as invalid rather than
    /// silently skipped.
    pub fn resolution_health(&self) -> (u64, u64) {
        let mut missing = 0u64;
        let mut invalid = 0u64;
        for condition in &self.conditions {
            match condition.status {
                PostrunResolutionStatus::Missing => {
                    missing = missing.saturating_add(1);
                    continue;
                }
                PostrunResolutionStatus::Invalid => {
                    invalid = invalid.saturating_add(1);
                    continue;
                }
                PostrunResolutionStatus::Settled => {
                    if !(condition.closed
                        && condition.closed_time_ms.is_some()
                        && condition.exact_settlement
                        && condition.winning_token_id.is_some())
                    {
                        invalid = invalid.saturating_add(1);
                    }
                }
                PostrunResolutionStatus::Closed => {
                    if !(condition.closed
                        && condition.closed_time_ms.is_some()
                        && !condition.exact_settlement)
                    {
                        invalid = invalid.saturating_add(1);
                    }
                }
                PostrunResolutionStatus::Unresolved => {
                    if condition.closed {
                        invalid = invalid.saturating_add(1);
                    }
                }
            }
        }
        (missing, invalid)
    }

    pub fn load(path: &Path) -> Result<Self, PostrunError> {
        let bytes = std::fs::read(path).map_err(|error| PostrunError::Io(error.to_string()))?;
        let evidence: Self = serde_json::from_slice(&bytes)
            .map_err(|error| PostrunError::Json(error.to_string()))?;
        if evidence.schema != POSTRUN_SCHEMA {
            return Err(PostrunError::Schema(evidence.schema));
        }
        if !evidence.postrun {
            return Err(PostrunError::Invalid(
                "postrun must be true; event-time journals are not post-run evidence".to_string(),
            ));
        }
        if let Some(hash) = &evidence.source_journal_sha256 {
            if hash.len() != 64 || !hash.bytes().all(|byte| byte.is_ascii_hexdigit()) {
                return Err(PostrunError::Invalid(
                    "source_journal_sha256 must be a 64-hex digest".to_string(),
                ));
            }
        }
        if evidence.source_journal_bytes == Some(0) {
            return Err(PostrunError::Invalid(
                "source_journal_bytes must be positive when present".to_string(),
            ));
        }
        Ok(evidence)
    }

    pub fn closed_within(&self, started_at_ms: TimestampMs, ended_at_ms: TimestampMs) -> usize {
        self.conditions
            .iter()
            .filter(|condition| {
                condition.closed
                    && condition
                        .closed_time_ms
                        .is_some_and(|closed| closed >= started_at_ms && closed <= ended_at_ms)
            })
            .count()
    }

    pub fn settled_within(&self, started_at_ms: TimestampMs, ended_at_ms: TimestampMs) -> usize {
        self.conditions
            .iter()
            .filter(|condition| {
                condition.closed
                    && condition.exact_settlement
                    && condition
                        .closed_time_ms
                        .is_some_and(|closed| closed >= started_at_ms && closed <= ended_at_ms)
            })
            .count()
    }
}

/// Convert one Gamma resolution row into explicit post-run evidence for an
/// admitted market. A row that is present but does not describe the same token
/// set is never allowed to close or settle the market.
pub fn resolution_from_gamma(
    market: &MarketMetadata,
    row: Option<&GammaMarketResolution>,
    observed_at_ms: TimestampMs,
) -> PostrunResolution {
    let token_ids = market
        .outcomes
        .iter()
        .map(|leg| leg.token_id.clone())
        .collect::<Vec<_>>();
    let Some(row) = row else {
        return PostrunResolution {
            condition_id: market.condition_id.clone(),
            slug: Some(market.slug.clone()),
            token_ids,
            status: PostrunResolutionStatus::Missing,
            closed: false,
            closed_time_ms: None,
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms,
            source: "gamma_postrun".to_string(),
            note: Some("Gamma returned no matching row for this admitted condition".to_string()),
        };
    };

    if row.condition_id != market.condition_id || !resolution_matches_market(row, market) {
        return PostrunResolution {
            condition_id: market.condition_id.clone(),
            slug: Some(market.slug.clone()),
            token_ids,
            status: PostrunResolutionStatus::Invalid,
            closed: false,
            closed_time_ms: None,
            uma_resolution_status: row.uma_resolution_status.clone(),
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms,
            source: "gamma_postrun".to_string(),
            note: Some(
                "Gamma row condition or token set did not match the admitted market".to_string(),
            ),
        };
    }

    let closed_time_ms = if row.closed { row.closed_time_ms } else { None };
    let exact_settlement =
        row.exact_settlement && closed_time_ms.is_some() && row.winning_token_id.is_some();
    let status = if exact_settlement {
        PostrunResolutionStatus::Settled
    } else if row.closed && closed_time_ms.is_some() {
        PostrunResolutionStatus::Closed
    } else {
        PostrunResolutionStatus::Unresolved
    };
    PostrunResolution {
        condition_id: market.condition_id.clone(),
        slug: Some(market.slug.clone()),
        token_ids,
        status,
        closed: row.closed,
        closed_time_ms,
        uma_resolution_status: row.uma_resolution_status.clone(),
        exact_settlement,
        winning_token_id: row.winning_token_id.clone(),
        observed_at_ms,
        source: "gamma_postrun".to_string(),
        note: None,
    }
}

/// Read the append-only membership epochs without fully decoding every book
/// delta. The membership records are the only records needed to construct the
/// post-run resolution sweep.
pub fn read_membership_snapshot(
    path: &Path,
) -> Result<(String, BTreeMap<String, MarketMetadata>), PostrunError> {
    let mut file = File::open(path).map_err(|error| PostrunError::Io(error.to_string()))?;
    let mut magic = [0u8; 2];
    let is_gzip = file.read_exact(&mut magic).is_ok() && magic == [0x1f, 0x8b];
    file.seek(SeekFrom::Start(0))
        .map_err(|error| PostrunError::Io(error.to_string()))?;
    let reader: Box<dyn BufRead> = if is_gzip {
        Box::new(BufReader::new(MultiGzDecoder::new(file)))
    } else {
        Box::new(BufReader::new(file))
    };
    let mut session_id: Option<String> = None;
    let mut markets = BTreeMap::new();
    for (line_number, line) in reader.lines().enumerate() {
        let line = line.map_err(|error| PostrunError::Io(error.to_string()))?;
        if !line.contains("\"type\":\"membership\"") {
            continue;
        }
        let record: JournalRecord = serde_json::from_str(&line).map_err(|error| {
            PostrunError::Json(format!("membership line {}: {error}", line_number + 1))
        })?;
        if let Some(expected) = &session_id {
            if expected != &record.session_id {
                return Err(PostrunError::Invalid(format!(
                    "journal mixes session ids {expected:?} and {:?}",
                    record.session_id
                )));
            }
        } else {
            session_id = Some(record.session_id.clone());
        }
        if let EventPayload::Membership(epoch) = record.payload {
            for market in epoch.markets {
                markets.insert(market.condition_id.clone(), market);
            }
        }
    }
    let session_id = session_id
        .ok_or_else(|| PostrunError::Json("journal contains no membership record".to_string()))?;
    Ok((session_id, markets))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn resolution(status: PostrunResolutionStatus) -> PostrunResolution {
        PostrunResolution {
            condition_id: "condition".to_string(),
            slug: None,
            token_ids: vec!["token".to_string()],
            status,
            closed: false,
            closed_time_ms: None,
            uma_resolution_status: None,
            exact_settlement: false,
            winning_token_id: None,
            observed_at_ms: 1,
            source: "test".to_string(),
            note: None,
        }
    }

    fn evidence(conditions: Vec<PostrunResolution>) -> PostrunResolutionEvidence {
        let count = conditions.len();
        PostrunResolutionEvidence {
            schema: POSTRUN_SCHEMA.to_string(),
            generated_at_ms: 1,
            source_journal: "journal".to_string(),
            source_journal_sha256: None,
            source_journal_bytes: None,
            session_id: "session".to_string(),
            postrun: true,
            conditions,
            note: String::new(),
            admitted_conditions: count,
            swept_conditions: count,
            sweep_complete: true,
        }
    }

    #[test]
    fn resolution_health_counts_missing_and_self_inconsistent_rows() {
        let mut settled_without_winner = resolution(PostrunResolutionStatus::Settled);
        settled_without_winner.closed = true;
        settled_without_winner.closed_time_ms = Some(10);
        settled_without_winner.exact_settlement = true;
        let mut unresolved_but_closed = resolution(PostrunResolutionStatus::Unresolved);
        unresolved_but_closed.closed = true;
        let document = evidence(vec![
            resolution(PostrunResolutionStatus::Missing),
            resolution(PostrunResolutionStatus::Invalid),
            settled_without_winner,
            unresolved_but_closed,
            resolution(PostrunResolutionStatus::Unresolved),
        ]);

        assert_eq!(document.resolution_health(), (1, 3));
    }
}
