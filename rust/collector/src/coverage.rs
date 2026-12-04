use crate::book::BookCache;
use crate::journal::{
    EventPayload, JournalError, JournalOrder, JournalRecord, OrderedJournalReader,
};
use crate::membership::MembershipJournal;
use crate::model::{LifecycleState, MarketMetadata, TimestampMs};
use crate::postrun::{PostrunResolutionEvidence, PostrunResolutionStatus};
use crate::readiness::{CoverageFacts, StorageMetrics};
use crate::replay::ReplaySummary;
use flate2::write::GzEncoder;
use flate2::Compression;
use rust_decimal::Decimal;
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::PathBuf;
use thiserror::Error;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TradeDenominatorBasis {
    Missing,
    /// The operator supplied a count that is independent of this journal's
    /// own deduplicated Data API writes.
    IndependentSupplied,
    /// No independent count was supplied. The denominator is the number of
    /// unique Data API trades written by complete condition-scoped sweeps;
    /// this is a self-audit consistency denominator, not external truth.
    DerivedObserved,
}

/// Where the lifecycle-close denominator came from.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LifecycleDenominatorBasis {
    Missing,
    /// An operator supplied a count independent of this journal.
    IndependentSupplied,
    /// The denominator is the set of closes this journal itself observed, so
    /// coverage is 1.0 by construction and proves nothing.
    DerivedObserved,
}

impl LifecycleDenominatorBasis {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Missing => "missing",
            Self::IndependentSupplied => "independent_operator_supplied",
            Self::DerivedObserved => "derived_observed_lifecycle_closes",
        }
    }
}

impl TradeDenominatorBasis {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Missing => "missing",
            Self::IndependentSupplied => "independent_operator_supplied",
            Self::DerivedObserved => "derived_observed_public_trades",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CoverageScan {
    pub facts: CoverageFacts,
    pub replay: ReplaySummary,
    pub membership_epochs: usize,
    pub event_types: BTreeMap<String, u64>,
    pub max_gap_token: Option<String>,
    pub max_gap_reason: Option<String>,
    pub logical_bytes: u64,
    pub gap_reason_counts: BTreeMap<String, u64>,
    pub unready_tokens: Vec<String>,
    pub trade_denominator_basis: TradeDenominatorBasis,
    pub server_time_regressions: u64,
    pub cross_shard_deltas: u64,
    pub cross_shard_snapshots: u64,
    pub leg_repair_required_ms: u64,
    pub postrun_closes_applied: usize,
    pub postrun_settlements_applied: usize,
}

#[derive(Debug, Error)]
pub enum CoverageError {
    #[error("coverage error: {0}")]
    Message(String),
    #[error("coverage io error: {0}")]
    Io(String),
}

#[derive(Debug, Clone)]
struct TokenCoverage {
    active_start_ms: TimestampMs,
    active_end_ms: Option<TimestampMs>,
    last_accounted_ms: TimestampMs,
    ready: bool,
    ever_ready: bool,
    ready_ms: u64,
    gap_start_ms: Option<TimestampMs>,
    gap_ms: u64,
    max_gap_ms: u64,
    gap_reason: Option<String>,
    max_gap_reason: Option<String>,
    metadata_complete: bool,
    repair_start_ms: Option<TimestampMs>,
    repair_ms: u64,
}

impl TokenCoverage {
    fn new(active_start_ms: TimestampMs, metadata_complete: bool) -> Self {
        Self {
            active_start_ms,
            active_end_ms: None,
            last_accounted_ms: active_start_ms,
            ready: false,
            ever_ready: false,
            ready_ms: 0,
            gap_start_ms: None,
            gap_ms: 0,
            max_gap_ms: 0,
            gap_reason: None,
            max_gap_reason: None,
            metadata_complete,
            repair_start_ms: None,
            repair_ms: 0,
        }
    }

    fn settle_ready(&mut self, now_ms: TimestampMs) {
        if self.ready && now_ms > self.last_accounted_ms {
            self.ready_ms += (now_ms - self.last_accounted_ms) as u64;
        }
        self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
    }

    fn mark_ready(&mut self, now_ms: TimestampMs) {
        self.settle_ready(now_ms);
        if let Some(gap_start) = self.gap_start_ms.take() {
            if now_ms > gap_start {
                let gap = (now_ms - gap_start) as u64;
                self.gap_ms += gap;
                if gap > self.max_gap_ms {
                    self.max_gap_ms = gap;
                    self.max_gap_reason = self.gap_reason.take();
                } else {
                    self.gap_reason = None;
                }
            }
        }
        self.ready = true;
        self.ever_ready = true;
        self.last_accounted_ms = now_ms;
    }

    fn mark_gap(&mut self, now_ms: TimestampMs, reason: &str) {
        self.settle_ready(now_ms);
        self.ready = false;
        if self.gap_start_ms.is_none() {
            self.gap_start_ms = Some(now_ms);
            self.gap_reason = Some(reason.to_string());
        }
        self.last_accounted_ms = now_ms;
    }

    fn close(&mut self, now_ms: TimestampMs) {
        // `now_ms` may be an exchange-side close that is *earlier* than the
        // last receive-time event already accounted for. `settle_ready` then
        // credits ready time past the true close while `active_ms` stops at
        // `now_ms`, so ready time can exceed active time and the ready fraction
        // can exceed 1. Ready time is a subset of the active window by
        // definition, so clamp it to that window.
        self.settle_ready(now_ms);
        self.ready = false;
        self.active_end_ms = Some(now_ms);
        let active = self.active_ms(now_ms);
        if self.ready_ms > active {
            self.ready_ms = active;
        }
    }

    fn update_repair(&mut self, repair_required: bool, now_ms: TimestampMs) {
        match (self.repair_start_ms, repair_required) {
            (None, true) => self.repair_start_ms = Some(now_ms),
            (Some(start), false) => {
                self.repair_ms = self
                    .repair_ms
                    .saturating_add((now_ms - start).max(0) as u64);
                self.repair_start_ms = None;
            }
            _ => {}
        }
    }

    fn finish(&mut self, end_ms: TimestampMs) {
        let stop = self.active_end_ms.unwrap_or(end_ms);
        if stop > self.last_accounted_ms {
            self.settle_ready(stop);
        }
        if let Some(gap_start) = self.gap_start_ms {
            let gap_end = self.active_end_ms.unwrap_or(end_ms);
            if gap_end > gap_start {
                let gap = (gap_end - gap_start) as u64;
                self.gap_ms += gap;
                if gap > self.max_gap_ms {
                    self.max_gap_ms = gap;
                    self.max_gap_reason = self.gap_reason.take();
                } else {
                    self.gap_reason = None;
                }
            }
        }
        if let Some(repair_start) = self.repair_start_ms.take() {
            let repair_end = self.active_end_ms.unwrap_or(end_ms);
            if repair_end > repair_start {
                self.repair_ms = self
                    .repair_ms
                    .saturating_add((repair_end - repair_start) as u64);
            }
        }
    }

    fn active_ms(&self, end_ms: TimestampMs) -> u64 {
        let stop = self.active_end_ms.unwrap_or(end_ms);
        stop.saturating_sub(self.active_start_ms).max(0) as u64
    }
}

pub fn scan_journal(
    records: &[JournalRecord],
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
) -> Result<CoverageScan, CoverageError> {
    scan_journal_with_postrun(
        records,
        expected_public_trades,
        lifecycle_closes_expected,
        storage,
        None,
    )
}

pub fn scan_journal_with_postrun(
    records: &[JournalRecord],
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
    postrun: Option<&PostrunResolutionEvidence>,
) -> Result<CoverageScan, CoverageError> {
    let mut ordered = records.to_vec();
    ordered.sort_by_key(|record| (record.received_at_ms, record.sequence));
    scan_journal_iter_with_postrun(
        ordered.into_iter().map(Ok::<_, JournalError>),
        expected_public_trades,
        lifecycle_closes_expected,
        storage,
        postrun,
    )
}

pub fn scan_journal_path(
    path: &std::path::Path,
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
    max_buffer: usize,
) -> Result<CoverageScan, CoverageError> {
    scan_journal_path_with_postrun(
        path,
        expected_public_trades,
        lifecycle_closes_expected,
        storage,
        max_buffer,
        None,
    )
}

pub fn scan_journal_path_with_postrun(
    path: &std::path::Path,
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
    max_buffer: usize,
    postrun: Option<&PostrunResolutionEvidence>,
) -> Result<CoverageScan, CoverageError> {
    let mut reader = OrderedJournalReader::open(path, JournalOrder::Receive, max_buffer)
        .map_err(|error| CoverageError::Message(error.to_string()))?;
    let mut scan = scan_journal_iter_with_postrun(
        &mut reader,
        expected_public_trades,
        lifecycle_closes_expected,
        storage,
        postrun,
    )?;
    scan.logical_bytes = reader.logical_bytes();
    Ok(scan)
}

fn note_gap_reason(counts: &mut BTreeMap<String, u64>, reason: &str) {
    *counts.entry(reason.to_string()).or_insert(0) += 1;
}

pub fn scan_journal_iter<I>(
    records: I,
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
) -> Result<CoverageScan, CoverageError>
where
    I: IntoIterator<Item = Result<JournalRecord, JournalError>>,
{
    scan_journal_iter_with_postrun(
        records,
        expected_public_trades,
        lifecycle_closes_expected,
        storage,
        None,
    )
}

pub fn scan_journal_iter_with_postrun<I>(
    records: I,
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
    postrun: Option<&PostrunResolutionEvidence>,
) -> Result<CoverageScan, CoverageError>
where
    I: IntoIterator<Item = Result<JournalRecord, JournalError>>,
{
    let mut records = records.into_iter().peekable();
    let Some(first) = records.peek() else {
        return Ok(empty_coverage(
            expected_public_trades,
            lifecycle_closes_expected,
            storage,
        ));
    };
    let first = first
        .as_ref()
        .map_err(|error| CoverageError::Message(error.to_string()))?;
    let started_at_ms = first.received_at_ms;
    let session_id = first.session_id.clone();
    if let Some(postrun) = postrun {
        if !postrun.postrun {
            return Err(CoverageError::Message(
                "post-run evidence must carry postrun=true".to_string(),
            ));
        }
        if postrun.session_id != session_id {
            return Err(CoverageError::Message(format!(
                "post-run evidence session {} does not match journal session {session_id}",
                postrun.session_id
            )));
        }
    }
    let mut ended_at_ms = started_at_ms;
    let mut record_count = 0u64;

    let mut membership = MembershipJournal::new(session_id, started_at_ms);
    let mut markets_by_token: BTreeMap<String, MarketMetadata> = BTreeMap::new();
    let mut token_coverage: BTreeMap<String, TokenCoverage> = BTreeMap::new();
    let mut books = BookCache::new(10_000);
    let mut membership_monotonic = true;
    let mut replay_ok = true;
    let mut trade_count = 0u64;
    let mut trade_sweeps_total = 0u64;
    let mut trade_sweeps_complete = 0u64;
    let mut sweep_trades_written = 0u64;
    let mut gaps = 0u64;
    let mut book_delta_events = 0u64;
    let mut gap_reason_counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut reconnects = 0u64;
    let mut out_of_scope = 0u64;
    // A public trade can be journalled more than once (overlapping REST
    // repair windows, reconnect frame replay, two shards carrying the same
    // fill). None of those repeats share a journal `sequence`, so the
    // sequence chain cannot catch them. Counting them would inflate
    // `public_trades` and therefore the self-derived trade denominator.
    let mut duplicate_public_trades = 0u64;
    let mut seen_public_trades: BTreeSet<String> = BTreeSet::new();
    // Only an exact public settlement event establishes a settled leg.
    // A closed lifecycle alone can be observed before UMA resolution.
    let mut settled_conditions = BTreeSet::new();
    let mut closed_conditions = BTreeSet::new();
    let mut inactive_conditions = BTreeSet::new();
    let mut event_types: BTreeMap<String, u64> = BTreeMap::new();
    let mut membership_epochs = 0usize;

    for item in records {
        let record = item.map_err(|error| CoverageError::Message(error.to_string()))?;
        record_count += 1;
        ended_at_ms = ended_at_ms.max(record.received_at_ms);
        let kind = payload_kind(&record.payload).to_string();
        *event_types.entry(kind).or_insert(0) += 1;

        match &record.payload {
            EventPayload::Membership(epoch) => {
                let before = membership.epochs().len();
                if let Err(error) = membership.append(
                    epoch.observed_at_ms,
                    epoch.source_ts_ms,
                    epoch.source_sha256.clone(),
                    epoch.reason,
                    epoch.markets.clone(),
                ) {
                    let _ = error;
                    membership_monotonic = false;
                }
                if membership.epochs().len() > before {
                    membership_epochs = membership.epochs().len();
                }
                for market in &epoch.markets {
                    for leg in &market.outcomes {
                        let complete = market.tick_size.is_some()
                            && market.min_order_size.is_some()
                            && market.fee_schedule.is_some();
                        markets_by_token.insert(leg.token_id.clone(), market.clone());
                        token_coverage
                            .entry(leg.token_id.clone())
                            .or_insert_with(|| TokenCoverage::new(epoch.observed_at_ms, complete));
                        books.register(
                            &leg.token_id,
                            record.shard.unwrap_or(0),
                            record.generation,
                            market.tick_size,
                            market.min_order_size,
                            market.fee_schedule.clone(),
                        );
                    }
                }
            }
            EventPayload::MarketMetadata(market) => {
                for leg in &market.outcomes {
                    markets_by_token.insert(leg.token_id.clone(), market.clone());
                    if let Some(coverage) = token_coverage.get_mut(&leg.token_id) {
                        coverage.metadata_complete = market.tick_size.is_some()
                            && market.min_order_size.is_some()
                            && market.fee_schedule.is_some();
                    }
                }
            }
            EventPayload::BookSnapshot(snapshot) => {
                let Some(coverage) = token_coverage.get_mut(&snapshot.token_id) else {
                    out_of_scope += 1;
                    continue;
                };
                coverage.settle_ready(record.received_at_ms);
                match books.apply_snapshot(
                    snapshot,
                    record.received_at_ms,
                    record.shard.unwrap_or(0),
                    record.generation,
                ) {
                    Ok(result) if result.applied && result.gap.is_none() => {
                        coverage.mark_ready(record.received_at_ms);
                    }
                    Ok(result) => {
                        let stale = matches!(
                            result.reason.as_deref(),
                            Some("stale_snapshot") | Some("stale_generation_snapshot")
                        );
                        if result.gap.is_some() {
                            gaps += 1;
                            let reason = result.reason.as_deref().unwrap_or("snapshot_gap");
                            note_gap_reason(&mut gap_reason_counts, reason);
                            coverage.mark_gap(record.received_at_ms, reason);
                        } else if !stale {
                            let reason = result.reason.as_deref().unwrap_or("snapshot_gap");
                            note_gap_reason(&mut gap_reason_counts, reason);
                            coverage.mark_gap(record.received_at_ms, reason);
                        }
                    }
                    Err(_) => {
                        replay_ok = false;
                        note_gap_reason(&mut gap_reason_counts, "snapshot_error");
                        coverage.mark_gap(record.received_at_ms, "snapshot_error");
                    }
                }
                let repair_required = books
                    .snapshot(&snapshot.token_id)
                    .map(|view| view.repair_required)
                    .unwrap_or(false);
                coverage.update_repair(repair_required, record.received_at_ms);
            }
            EventPayload::BookDelta(delta) => {
                let Some(coverage) = token_coverage.get_mut(&delta.token_id) else {
                    out_of_scope += 1;
                    continue;
                };
                match books.apply_delta(
                    delta,
                    record.received_at_ms,
                    record.shard.unwrap_or(0),
                    record.generation,
                ) {
                    Ok(result) if result.applied && result.gap.is_none() => {
                        // The touch-mismatch ratio is over deltas that were
                        // actually applied to an admitted token. Counting
                        // out-of-scope or stale deliveries here would dilute
                        // the denominator with events that were never checked.
                        book_delta_events += 1;
                        if let Some(view) = books.snapshot(&delta.token_id) {
                            // A touch mismatch is a repair/execution signal, not a
                            // missing-data gap: the full-depth book and all deltas
                            // are still present. Execution refuses repair_required
                            // books, and the separate mismatch ratio gate remains.
                            if view.ready {
                                coverage.mark_ready(record.received_at_ms);
                            } else {
                                note_gap_reason(&mut gap_reason_counts, "delta_not_ready");
                                coverage.mark_gap(record.received_at_ms, "delta_not_ready");
                            }
                        }
                    }
                    Ok(result) => {
                        if result.gap.is_some() {
                            gaps += 1;
                            let reason = result.reason.as_deref().unwrap_or("delta_gap");
                            note_gap_reason(&mut gap_reason_counts, reason);
                            coverage.mark_gap(record.received_at_ms, reason);
                        }
                        // Stale or idempotent public deltas do not invalidate
                        // the existing full-depth book. They are retained in
                        // BookCache stats but are not a readiness gap.
                    }
                    Err(_) => {
                        replay_ok = false;
                        note_gap_reason(&mut gap_reason_counts, "delta_error");
                        coverage.mark_gap(record.received_at_ms, "delta_error");
                    }
                }
                let repair_required = books
                    .snapshot(&delta.token_id)
                    .map(|view| view.repair_required)
                    .unwrap_or(false);
                coverage.update_repair(repair_required, record.received_at_ms);
            }
            EventPayload::PublicTrade(trade) => {
                if trade.source == crate::model::PublicTradeSource::DataApi {
                    if token_coverage.contains_key(&trade.token_id) {
                        // Dedup by payload identity, not journal sequence: the
                        // REST sweep overlaps its previous window by 120s and a
                        // reconnect can replay frames, so the same fill arrives
                        // under different sequences.
                        if !seen_public_trades.insert(crate::model::trade_identity_key(trade)) {
                            duplicate_public_trades += 1;
                        } else {
                            trade_count += 1;
                        }
                    } else {
                        out_of_scope += 1;
                    }
                }
            }
            EventPayload::TradeSweep(sweep) => {
                trade_sweeps_total += 1;
                sweep_trades_written = sweep_trades_written.saturating_add(sweep.trades_written);
                if sweep.complete && !sweep.truncated {
                    trade_sweeps_complete += 1;
                }
            }
            EventPayload::Lifecycle(event) => match event.state {
                LifecycleState::Active => {
                    inactive_conditions.remove(&event.condition_id);
                    closed_conditions.remove(&event.condition_id);
                    for market in markets_by_token.values_mut() {
                        if market.condition_id == event.condition_id {
                            market.active = true;
                            market.closed = false;
                        }
                    }
                }
                LifecycleState::Inactive => {
                    inactive_conditions.insert(event.condition_id.clone());
                    for market in markets_by_token.values_mut() {
                        if market.condition_id == event.condition_id {
                            market.active = false;
                        }
                    }
                    close_condition_coverage(
                        &markets_by_token,
                        &mut token_coverage,
                        &event.condition_id,
                        record.received_at_ms,
                    );
                }
                LifecycleState::Closed | LifecycleState::Resolved => {
                    inactive_conditions.remove(&event.condition_id);
                    closed_conditions.insert(event.condition_id.clone());
                    for market in markets_by_token.values_mut() {
                        if market.condition_id == event.condition_id {
                            market.active = false;
                            market.closed = true;
                        }
                    }
                    close_condition_coverage(
                        &markets_by_token,
                        &mut token_coverage,
                        &event.condition_id,
                        record.received_at_ms,
                    );
                }
            },
            EventPayload::Settlement(event) => {
                inactive_conditions.remove(&event.condition_id);
                closed_conditions.insert(event.condition_id.clone());
                settled_conditions.insert(event.condition_id.clone());
                for market in markets_by_token.values_mut() {
                    if market.condition_id == event.condition_id {
                        market.active = false;
                        market.closed = true;
                    }
                }
            }
            EventPayload::Gap(gap) => {
                gaps += 1;
                if let Some(coverage) = token_coverage.get_mut(&gap.token_id) {
                    note_gap_reason(&mut gap_reason_counts, &gap.reason);
                    coverage.mark_gap(record.received_at_ms, &gap.reason);
                } else {
                    out_of_scope += 1;
                }
            }
            EventPayload::Reconnect(_) => {
                reconnects += 1;
            }
            EventPayload::RestRepair(_) => {}
            EventPayload::Heartbeat(_) => {}
            EventPayload::SessionEnd(_) => {}
            EventPayload::TickSizeChange(change) => {
                if token_coverage.contains_key(&change.token_id) {
                    let _ = books.apply_tick_size_change(
                        change,
                        record.received_at_ms,
                        record.shard.unwrap_or(0),
                        record.generation,
                    );
                }
            }
        }
    }

    let mut postrun_closes_applied = 0usize;
    let mut postrun_settlements_applied = 0usize;
    if let Some(postrun) = postrun {
        for condition in &postrun.conditions {
            let valid_status = match condition.status {
                PostrunResolutionStatus::Closed => condition.closed && !condition.exact_settlement,
                PostrunResolutionStatus::Settled => {
                    condition.closed
                        && condition.exact_settlement
                        && condition.winning_token_id.is_some()
                }
                PostrunResolutionStatus::Unresolved
                | PostrunResolutionStatus::Missing
                | PostrunResolutionStatus::Invalid => false,
            };
            if !valid_status {
                continue;
            }
            let Some(closed_time_ms) = condition.closed_time_ms else {
                continue;
            };
            if closed_time_ms < started_at_ms || closed_time_ms > ended_at_ms {
                continue;
            }
            if !markets_by_token
                .values()
                .any(|market| market.condition_id == condition.condition_id)
            {
                continue;
            }
            if closed_conditions.insert(condition.condition_id.clone()) {
                inactive_conditions.remove(&condition.condition_id);
                close_condition_coverage(
                    &markets_by_token,
                    &mut token_coverage,
                    &condition.condition_id,
                    closed_time_ms,
                );
                postrun_closes_applied += 1;
            }
            if condition.exact_settlement
                && settled_conditions.insert(condition.condition_id.clone())
            {
                postrun_settlements_applied += 1;
            }
        }
    }

    for coverage in token_coverage.values_mut() {
        coverage.finish(ended_at_ms);
    }
    let admitted_legs = token_coverage.len() as u64;
    let metadata_complete_legs = token_coverage
        .values()
        .filter(|coverage| coverage.metadata_complete)
        .count() as u64;
    let leg_active_ms = token_coverage
        .values()
        .map(|coverage| coverage.active_ms(ended_at_ms))
        .sum();
    let leg_ready_ms = token_coverage
        .values()
        .map(|coverage| coverage.ready_ms)
        .sum();
    let minimum_leg_ready_fraction = token_coverage
        .values()
        .filter_map(|coverage| {
            let active_ms = coverage.active_ms(ended_at_ms);
            (active_ms > 0).then(|| Decimal::from(coverage.ready_ms) / Decimal::from(active_ms))
        })
        .min()
        .unwrap_or(Decimal::ZERO);
    let never_ready_legs = token_coverage
        .values()
        .filter(|coverage| !coverage.ever_ready)
        .count() as u64;
    let leg_repair_required_ms = token_coverage
        .values()
        .map(|coverage| coverage.repair_ms)
        .sum();
    // Readiness is about the longest unresolved hole in any one leg, not the
    // sum of many short startup gaps across thousands of legs.
    let unresolved_gap_seconds = token_coverage
        .values()
        .map(|coverage| coverage.max_gap_ms / 1_000)
        .max()
        .unwrap_or(0);
    let (max_gap_token, max_gap_reason) = token_coverage
        .iter()
        .max_by_key(|(_, coverage)| coverage.max_gap_ms)
        .map(|(token, coverage)| (Some(token.clone()), coverage.max_gap_reason.clone()))
        .unwrap_or((None, None));
    let active_event_clusters = markets_by_token
        .values()
        .filter(|market| market.active && !market.closed)
        .map(|market| market.event_slug.clone())
        .collect::<BTreeSet<_>>()
        .len() as u64;
    let measured_lifecycle_expected = closed_conditions.union(&inactive_conditions).count() as u64;
    let lifecycle_denominator_basis = if lifecycle_closes_expected > 0 {
        LifecycleDenominatorBasis::IndependentSupplied
    } else if measured_lifecycle_expected > 0 {
        LifecycleDenominatorBasis::DerivedObserved
    } else {
        LifecycleDenominatorBasis::Missing
    };
    let lifecycle_closes_expected = if lifecycle_closes_expected == 0 {
        measured_lifecycle_expected
    } else {
        lifecycle_closes_expected
    };
    let trade_denominator_basis = if expected_public_trades > 0 {
        TradeDenominatorBasis::IndependentSupplied
    } else if trade_sweeps_complete > 0 {
        TradeDenominatorBasis::DerivedObserved
    } else {
        TradeDenominatorBasis::Missing
    };
    let expected_public_trades = if expected_public_trades == 0 && trade_sweeps_complete > 0 {
        sweep_trades_written.max(trade_count)
    } else {
        expected_public_trades
    };
    let settled_legs = markets_by_token
        .values()
        .filter(|market| settled_conditions.contains(&market.condition_id))
        .count() as u64;
    let unready_tokens = token_coverage
        .iter()
        .filter(|(_, coverage)| !coverage.ever_ready)
        .map(|(token, _)| token.clone())
        .collect::<Vec<_>>();
    let replay = ReplaySummary {
        records: record_count,
        out_of_scope_events: out_of_scope,
        duplicate_public_trades,
        // The coverage scan replays in receive order, so no record is ever
        // observed after its own decision time.
        future_observed_events: 0,
        gaps,
        touch_mismatches: books.stats().touch_mismatches,
        reconnects,
        ready_tokens: books.stats().ready_tokens,
        last_received_at_ms: Some(ended_at_ms),
    };
    let replay_pass = replay_ok && record_count > 0;
    // Fidelity is a separate question from integrity: a journal can be
    // perfectly intact and still be unusable because legs never became ready.
    let replay_fidelity_pass = replay_pass && unready_tokens.is_empty();
    let membership_monotonic =
        membership_monotonic && membership.epochs().len() == membership_epochs;

    Ok(CoverageScan {
        facts: CoverageFacts {
            session_started_at_ms: started_at_ms,
            session_ended_at_ms: ended_at_ms,
            admitted_legs,
            metadata_complete_legs,
            leg_active_ms,
            leg_ready_ms,
            minimum_leg_ready_fraction,
            never_ready_legs,
            out_of_scope_events: out_of_scope,
            unresolved_gap_seconds,
            book_delta_events,
            touch_mismatch_events: books.stats().touch_mismatches,
            public_trades: trade_count,
            expected_public_trades,
            trade_sweeps_total,
            trade_sweeps_complete,
            settled_legs,
            active_event_clusters,
            lifecycle_closes_expected,
            lifecycle_closes_observed: closed_conditions.len() as u64,
            replay_pass,
            replay_fidelity_pass,
            membership_monotonic,
            storage,
            trade_denominator_basis,
            lifecycle_denominator_basis,
        },
        replay,
        membership_epochs,
        event_types,
        max_gap_token,
        max_gap_reason,
        logical_bytes: 0,
        gap_reason_counts,
        unready_tokens,
        trade_denominator_basis,
        server_time_regressions: books.stats().server_time_regressions,
        cross_shard_deltas: books.stats().cross_shard_deltas,
        cross_shard_snapshots: books.stats().cross_shard_snapshots,
        leg_repair_required_ms,
        postrun_closes_applied,
        postrun_settlements_applied,
    })
}

fn empty_coverage(
    expected_public_trades: u64,
    lifecycle_closes_expected: u64,
    storage: Option<StorageMetrics>,
) -> CoverageScan {
    CoverageScan {
        facts: CoverageFacts {
            session_started_at_ms: 0,
            session_ended_at_ms: 0,
            admitted_legs: 0,
            metadata_complete_legs: 0,
            leg_active_ms: 0,
            leg_ready_ms: 0,
            minimum_leg_ready_fraction: Decimal::ZERO,
            never_ready_legs: 0,
            out_of_scope_events: 0,
            unresolved_gap_seconds: 0,
            book_delta_events: 0,
            touch_mismatch_events: 0,
            public_trades: 0,
            expected_public_trades,
            trade_sweeps_total: 0,
            trade_sweeps_complete: 0,
            settled_legs: 0,
            active_event_clusters: 0,
            lifecycle_closes_expected,
            lifecycle_closes_observed: 0,
            replay_pass: false,
            replay_fidelity_pass: false,
            membership_monotonic: false,
            storage,
            trade_denominator_basis: if expected_public_trades > 0 {
                TradeDenominatorBasis::IndependentSupplied
            } else {
                TradeDenominatorBasis::Missing
            },
            lifecycle_denominator_basis: if lifecycle_closes_expected > 0 {
                LifecycleDenominatorBasis::IndependentSupplied
            } else {
                LifecycleDenominatorBasis::Missing
            },
        },
        replay: ReplaySummary::default(),
        membership_epochs: 0,
        event_types: BTreeMap::new(),
        max_gap_token: None,
        max_gap_reason: None,
        logical_bytes: 0,
        gap_reason_counts: BTreeMap::new(),
        unready_tokens: Vec::new(),
        trade_denominator_basis: if expected_public_trades > 0 {
            TradeDenominatorBasis::IndependentSupplied
        } else {
            TradeDenominatorBasis::Missing
        },
        server_time_regressions: 0,
        cross_shard_deltas: 0,
        cross_shard_snapshots: 0,
        leg_repair_required_ms: 0,
        postrun_closes_applied: 0,
        postrun_settlements_applied: 0,
    }
}

fn close_condition_coverage(
    markets_by_token: &BTreeMap<String, MarketMetadata>,
    token_coverage: &mut BTreeMap<String, TokenCoverage>,
    condition_id: &str,
    received_at_ms: TimestampMs,
) {
    for (token, market) in markets_by_token {
        if market.condition_id == condition_id {
            if let Some(coverage) = token_coverage.get_mut(token) {
                if coverage.active_end_ms.is_none() {
                    coverage.close(received_at_ms);
                }
            }
        }
    }
}

fn payload_kind(payload: &EventPayload) -> &'static str {
    match payload {
        EventPayload::Membership(_) => "membership",
        EventPayload::MarketMetadata(_) => "market_metadata",
        EventPayload::BookSnapshot(_) => "book_snapshot",
        EventPayload::BookDelta(_) => "book_delta",
        EventPayload::TickSizeChange(_) => "tick_size_change",
        EventPayload::PublicTrade(_) => "public_trade",
        EventPayload::Lifecycle(_) => "lifecycle",
        EventPayload::Settlement(_) => "settlement",
        EventPayload::TradeSweep(_) => "trade_sweep",
        EventPayload::Gap(_) => "gap",
        EventPayload::Reconnect(_) => "reconnect",
        EventPayload::RestRepair(_) => "rest_repair",
        EventPayload::Heartbeat(_) => "heartbeat",
        EventPayload::SessionEnd(_) => "session_end",
    }
}

pub fn measure_storage(
    paths: &[PathBuf],
    events: u64,
    duration_ms: u64,
) -> Result<StorageMetrics, CoverageError> {
    let mut logical_bytes = 0u64;
    let mut compressed_bytes = 0u64;
    for path in paths {
        let mut file =
            std::fs::File::open(path).map_err(|error| CoverageError::Io(error.to_string()))?;
        let on_disk_bytes = file
            .metadata()
            .map_err(|error| CoverageError::Io(error.to_string()))?
            .len();
        let mut magic = [0u8; 2];
        let is_gzip = file.read_exact(&mut magic).is_ok() && magic == [0x1f, 0x8b];
        file.seek(SeekFrom::Start(0))
            .map_err(|error| CoverageError::Io(error.to_string()))?;
        if is_gzip {
            let mut decoder = flate2::read::MultiGzDecoder::new(file);
            let mut buffer = [0u8; 64 * 1024];
            loop {
                let read = decoder
                    .read(&mut buffer)
                    .map_err(|error| CoverageError::Io(error.to_string()))?;
                if read == 0 {
                    break;
                }
                logical_bytes += read as u64;
            }
            compressed_bytes += on_disk_bytes;
        } else {
            logical_bytes += on_disk_bytes;
            let mut buffer = [0u8; 64 * 1024];
            let counter = CountingWriter::default();
            let mut encoder = GzEncoder::new(counter, Compression::default());
            loop {
                let read = file
                    .read(&mut buffer)
                    .map_err(|error| CoverageError::Io(error.to_string()))?;
                if read == 0 {
                    break;
                }
                encoder
                    .write_all(&buffer[..read])
                    .map_err(|error| CoverageError::Io(error.to_string()))?;
            }
            let counter = encoder
                .finish()
                .map_err(|error| CoverageError::Io(error.to_string()))?;
            compressed_bytes += counter.count;
        }
    }
    Ok(build_storage_metrics(
        logical_bytes,
        compressed_bytes,
        events,
        duration_ms,
    ))
}

/// Compute storage growth from an already-known logical byte count. Session
/// finalization uses this O(1) path; the full `measure_storage` scan remains
/// available for post-run coverage reports.
pub fn measure_storage_fast(
    paths: &[PathBuf],
    events: u64,
    duration_ms: u64,
    logical_bytes: u64,
) -> Result<StorageMetrics, CoverageError> {
    let compressed_bytes = paths
        .iter()
        .map(|path| {
            std::fs::metadata(path)
                .map(|metadata| metadata.len())
                .map_err(|error| CoverageError::Io(error.to_string()))
        })
        .collect::<Result<Vec<_>, _>>()?
        .into_iter()
        .sum();
    Ok(build_storage_metrics(
        logical_bytes,
        compressed_bytes,
        events,
        duration_ms,
    ))
}

fn build_storage_metrics(
    logical_bytes: u64,
    compressed_bytes: u64,
    events: u64,
    duration_ms: u64,
) -> StorageMetrics {
    let bytes_per_event = if events == 0 {
        Decimal::ZERO
    } else {
        Decimal::from(logical_bytes) / Decimal::from(events)
    };
    let growth_bytes_per_day = if duration_ms == 0 {
        0
    } else {
        ((compressed_bytes as u128) * 86_400_000u128 / duration_ms as u128).min(u64::MAX as u128)
            as u64
    };
    StorageMetrics {
        logical_bytes,
        compressed_bytes,
        events,
        bytes_per_event,
        growth_bytes_per_day,
        projected_7d_bytes: growth_bytes_per_day.saturating_mul(7),
        projected_14d_bytes: growth_bytes_per_day.saturating_mul(14),
    }
}

#[derive(Default)]
struct CountingWriter {
    count: u64,
}

impl Write for CountingWriter {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.count += buf.len() as u64;
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
