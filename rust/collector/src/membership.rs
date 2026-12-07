use crate::model::{MarketMetadata, TimestampMs};
use serde::{Deserialize, Serialize};
use thiserror::Error;

pub const MEMBERSHIP_EPOCH_SCHEMA: &str = "polyweather.membership_epoch.v1";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum MembershipReason {
    Startup,
    CatalogNew,
    TradeActivity,
    Manual,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct MembershipEpoch {
    pub schema: String,
    pub session_id: String,
    pub sequence: u64,
    pub observed_at_ms: TimestampMs,
    pub source_ts_ms: Option<TimestampMs>,
    pub source_sha256: Option<String>,
    pub reason: MembershipReason,
    pub markets: Vec<MarketMetadata>,
}

#[derive(Debug, Clone)]
pub struct MembershipJournal {
    pub session_id: String,
    pub started_at_ms: TimestampMs,
    epochs: Vec<MembershipEpoch>,
    latest_markets: std::collections::BTreeMap<String, MarketMetadata>,
    last_observed_at_ms: TimestampMs,
}

#[derive(Debug, Error)]
pub enum MembershipError {
    #[error("membership observation precedes session start")]
    BeforeStart,
    #[error("membership observation went backwards")]
    TimeRegression,
    #[error("membership contains duplicate condition: {0}")]
    DuplicateCondition(String),
    #[error("membership market lacks condition id")]
    MissingCondition,
    #[error("membership epoch session {actual} does not match journal session {expected}")]
    SessionMismatch { expected: String, actual: String },
    #[error("membership epoch schema {0} is not supported")]
    SchemaMismatch(String),
    #[error("membership epoch sequence {actual} does not follow {expected}")]
    SequenceMismatch { expected: u64, actual: u64 },
    #[error("membership epoch contains no newly changed market")]
    EmptyEpoch,
    #[error("membership epoch payload is inconsistent with its validated append")]
    EpochMismatch,
    #[error("membership market metadata is invalid: {0}")]
    InvalidMetadata(String),
}

impl MembershipJournal {
    pub fn new(session_id: impl Into<String>, started_at_ms: TimestampMs) -> Self {
        Self {
            session_id: session_id.into(),
            started_at_ms,
            epochs: Vec::new(),
            latest_markets: std::collections::BTreeMap::new(),
            last_observed_at_ms: started_at_ms,
        }
    }

    pub fn epochs(&self) -> &[MembershipEpoch] {
        &self.epochs
    }

    /// Validate and consume a membership payload exactly as it appeared in the
    /// journal. Validation completes before any journal state is mutated, so a
    /// rejected epoch cannot poison later PIT membership.
    pub fn apply_epoch(&mut self, epoch: &MembershipEpoch) -> Result<(), MembershipError> {
        if epoch.session_id != self.session_id {
            return Err(MembershipError::SessionMismatch {
                expected: self.session_id.clone(),
                actual: epoch.session_id.clone(),
            });
        }
        if epoch.schema != MEMBERSHIP_EPOCH_SCHEMA {
            return Err(MembershipError::SchemaMismatch(epoch.schema.clone()));
        }
        let expected_sequence = self.epochs.len() as u64 + 1;
        if epoch.sequence != expected_sequence {
            return Err(MembershipError::SequenceMismatch {
                expected: expected_sequence,
                actual: epoch.sequence,
            });
        }
        if epoch.observed_at_ms < self.started_at_ms {
            return Err(MembershipError::BeforeStart);
        }
        if epoch.observed_at_ms < self.last_observed_at_ms {
            return Err(MembershipError::TimeRegression);
        }
        if epoch.markets.is_empty() {
            return Err(MembershipError::EmptyEpoch);
        }

        let mut seen = std::collections::BTreeSet::new();
        let mut changed = Vec::with_capacity(epoch.markets.len());
        for market in &epoch.markets {
            if market.condition_id.trim().is_empty() {
                return Err(MembershipError::MissingCondition);
            }
            market
                .validate()
                .map_err(MembershipError::InvalidMetadata)?;
            let condition = market.condition_id.to_ascii_lowercase();
            if !seen.insert(condition.clone()) {
                return Err(MembershipError::DuplicateCondition(condition));
            }
            let is_new_or_changed = self
                .latest_markets
                .get(&condition)
                .is_none_or(|previous| previous.outcomes != market.outcomes);
            if !is_new_or_changed {
                return Err(MembershipError::EpochMismatch);
            }
            changed.push((condition, market.clone()));
        }

        for (condition, market) in changed {
            self.latest_markets.insert(condition, market);
        }
        self.last_observed_at_ms = epoch.observed_at_ms;
        self.epochs.push(epoch.clone());
        Ok(())
    }

    pub fn append(
        &mut self,
        observed_at_ms: TimestampMs,
        source_ts_ms: Option<TimestampMs>,
        source_sha256: Option<String>,
        reason: MembershipReason,
        markets: Vec<MarketMetadata>,
    ) -> Result<Option<MembershipEpoch>, MembershipError> {
        if observed_at_ms < self.started_at_ms {
            return Err(MembershipError::BeforeStart);
        }
        if observed_at_ms < self.last_observed_at_ms {
            return Err(MembershipError::TimeRegression);
        }

        let mut seen_in_batch = std::collections::BTreeSet::new();
        let mut staged = Vec::with_capacity(markets.len());
        for market in markets {
            if market.condition_id.trim().is_empty() {
                return Err(MembershipError::MissingCondition);
            }
            market
                .validate()
                .map_err(MembershipError::InvalidMetadata)?;
            let condition = market.condition_id.to_ascii_lowercase();
            if !seen_in_batch.insert(condition.clone()) {
                return Err(MembershipError::DuplicateCondition(condition));
            }
            // An outcome/token-list change re-admits the condition so the new
            // legs receive subscriptions. This is append-only: there is no
            // unsubscription path for legs removed mid-session, so `tokens_at`
            // intentionally remains a union of every observed epoch.
            let changed = self
                .latest_markets
                .get(&condition)
                .is_none_or(|previous| previous.outcomes != market.outcomes);
            staged.push((condition, market, changed));
        }
        let mut fresh = Vec::new();
        for (condition, market, changed) in staged {
            self.latest_markets.insert(condition, market.clone());
            if changed {
                fresh.push(market);
            }
        }
        self.last_observed_at_ms = observed_at_ms;
        if fresh.is_empty() {
            return Ok(None);
        }
        let sequence = self.epochs.len() as u64 + 1;
        let epoch = MembershipEpoch {
            schema: MEMBERSHIP_EPOCH_SCHEMA.to_string(),
            session_id: self.session_id.clone(),
            sequence,
            observed_at_ms,
            source_ts_ms,
            source_sha256,
            reason,
            markets: fresh,
        };
        self.epochs.push(epoch.clone());
        Ok(Some(epoch))
    }

    pub fn conditions_at(&self, at_ms: TimestampMs) -> Vec<String> {
        self.epochs
            .iter()
            .filter(|epoch| epoch.observed_at_ms <= at_ms)
            .flat_map(|epoch| epoch.markets.iter())
            .map(|market| market.condition_id.to_ascii_lowercase())
            .collect::<std::collections::BTreeSet<_>>()
            .into_iter()
            .collect()
    }

    pub fn tokens_at(&self, at_ms: TimestampMs) -> Vec<String> {
        self.markets_at(at_ms)
            .into_iter()
            .flat_map(|market| market.outcomes.into_iter().map(|leg| leg.token_id))
            .collect::<std::collections::BTreeSet<_>>()
            .into_iter()
            .collect()
    }

    pub fn markets_at(&self, at_ms: TimestampMs) -> Vec<MarketMetadata> {
        self.epochs
            .iter()
            .filter(|epoch| epoch.observed_at_ms <= at_ms)
            .flat_map(|epoch| epoch.markets.iter().cloned())
            .collect()
    }
}
