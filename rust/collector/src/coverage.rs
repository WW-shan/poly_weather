use crate::book::{BookCache, ContinuityPolicy};
use crate::catalog::ShardCapacity;
use crate::denominators::DenominatorWindow;
use crate::journal::{
    EventPayload, JournalError, JournalOrder, JournalRecord, OrderedJournalReader,
};
use crate::membership::MembershipJournal;
use crate::model::{LifecycleState, MarketMetadata, TimestampMs, EXACT_PUBLIC_SETTLEMENT_SOURCE};
use crate::postrun::{PostrunResolutionEvidence, PostrunResolutionStatus};
use crate::readiness::{CoverageFacts, SequenceContinuity, StorageMetrics};
use crate::replay::{LifecycleKnowledge, ReplaySummary};
use flate2::write::GzEncoder;
use flate2::Compression;
use rust_decimal::Decimal;
use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::PathBuf;
use thiserror::Error;

/// Legs shorter than this are evaluated with an absolute unready bound rather
/// than a percentage. A single 240-second repair cycle cannot be amortized
/// over a short listing; see ADR-047.
const LEG_READY_FRACTION_MIN_ACTIVE_MS: u64 = 4 * 60 * 60 * 1_000;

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
    /// Continuity policy selected before the journal was scanned.
    pub continuity_policy: String,
    /// True when verified public hash/BBO context was required for a book to
    /// count as execution-ready.
    pub hash_verification_required: bool,
    /// Collector-recorded shard-capacity evidence from its manifest/status
    /// sibling files. Library-only scans leave this unknown (`None`).
    pub shard_capacity: Option<ShardCapacity>,
    pub membership_epochs: usize,
    pub catalog_polls: u64,
    pub catalog_incomplete_polls: u64,
    pub catalog_complete_polls: u64,
    /// Catalog observations served by the legacy offset fallback. They are
    /// useful for availability, but cannot prove point-in-time completeness.
    pub catalog_offset_fallback_polls: u64,
    pub catalog_max_gap_ms: u64,
    pub postrun_missing_conditions: u64,
    pub postrun_invalid_conditions: u64,
    pub rest_repair_events: u64,
    pub rest_repair_failed_events: u64,
    /// Successful repairs that returned at least one full-depth book. A bare
    /// `ok=true` with an empty response is not resync evidence.
    pub rest_repair_returned_token_events: u64,
    /// Successful repairs whose returned book was durably journaled and
    /// applied. Readiness requires at least one of these; `returned_token_ids`
    /// alone can include a snapshot that failed to persist.
    pub rest_repair_applied_token_events: u64,
    /// Applied repairs from a non-initial trigger. The initial anchor alone
    /// cannot prove ongoing full-depth reconciliation.
    pub rest_repair_periodic_applied_token_events: u64,
    /// Repairs that claim applied IDs without a matching same-timestamp
    /// full-depth snapshot record. This is contradictory evidence and must
    /// fail closed.
    pub rest_repair_unbacked_applied_token_events: u64,
    pub event_types: BTreeMap<String, u64>,
    pub max_gap_token: Option<String>,
    pub max_gap_reason: Option<String>,
    pub logical_bytes: u64,
    pub gap_reason_counts: BTreeMap<String, u64>,
    pub unready_tokens: Vec<String>,
    pub trade_denominator_basis: TradeDenominatorBasis,
    /// Independent denominator provenance, when supplied. The library accepts
    /// only this typed form so a bare integer can never be labelled as an
    /// independent count by a caller.
    pub denominator_source: Option<String>,
    pub denominator_source_sha256: Option<String>,
    /// Data API trade rows whose exchange timestamp predates the journal's
    /// first observed session record. The initial sweep intentionally overlaps
    /// by `trade_overlap_seconds`, so these rows are useful for recovery but
    /// must not inflate the coverage numerator for the active window.
    pub public_trades_before_window: u64,
    pub server_time_regressions: u64,
    pub cross_shard_deltas: u64,
    pub cross_shard_duplicate_deltas: u64,
    pub cross_shard_deferred_deltas: u64,
    pub cross_shard_unmatched_deltas: u64,
    pub cross_shard_snapshots: u64,
    pub leg_repair_required_ms: u64,
    /// The leg with the lowest ready-time fraction (positive active time).
    /// Reported so a failed readiness gate names the actual market rather
    /// than only a decimal.
    pub worst_leg_token: Option<String>,
    pub worst_leg_active_ms: u64,
    pub worst_leg_ready_ms: u64,
    pub worst_leg_startup_latency_ms: Option<u64>,
    pub postrun_closes_applied: usize,
    pub postrun_settlements_applied: usize,
    /// Post-run terminal rows whose observation time follows their exchange
    /// close. These are intentionally applied only as separate post-run
    /// evidence and never backfilled into the event-time replay.
    pub postrun_future_observed_terminals: u64,
    /// Most recent collector heartbeat's in-memory ready-token count. The
    /// heartbeat is a coarse but independent cross-check against a coverage
    /// scan that silently extends a stale ready interval to session end.
    pub final_heartbeat_ready_tokens: Option<usize>,
    pub heartbeat_ready_mismatch: bool,
    /// Gap observations received after their leg's exchange-time close but
    /// whose triggering exchange timestamp lies inside the active window.
    /// The interval engine is receive-order based, so these cannot be
    /// back-applied; the count makes the residual limitation visible.
    pub late_gaps_after_close: u64,
}

#[derive(Debug, Error)]
pub enum CoverageError {
    #[error("coverage error: {0}")]
    Message(String),
    #[error("coverage io error: {0}")]
    Io(String),
}

/// Explicit provenance for an independent trade/lifecycle denominator.
///
/// The coverage library accepts this type, never two bare integers. A caller
/// must name the independent source, bind its SHA-256, and scope the claim to
/// one session and journal window; the scan validates the session/window
/// against the journal it actually reads. Hash verification against the raw
/// export is performed by the CLI before construction.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IndependentDenominators {
    pub expected_public_trades: u64,
    pub lifecycle_closes: u64,
    pub source: String,
    pub source_sha256: String,
    pub observed_at_ms: i64,
    pub session_id: String,
    pub window: DenominatorWindow,
}

impl IndependentDenominators {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        expected_public_trades: u64,
        lifecycle_closes: u64,
        source: String,
        source_sha256: String,
        observed_at_ms: i64,
        session_id: String,
        window: DenominatorWindow,
    ) -> Result<Self, CoverageError> {
        if source.trim().is_empty() {
            return Err(CoverageError::Message(
                "independent denominators must name their source".to_string(),
            ));
        }
        if source_sha256.len() != 64 || !source_sha256.bytes().all(|byte| byte.is_ascii_hexdigit())
        {
            return Err(CoverageError::Message(
                "independent denominators must carry a 64-hex source sha256".to_string(),
            ));
        }
        if observed_at_ms <= 0 {
            return Err(CoverageError::Message(
                "independent denominators must record when they were observed".to_string(),
            ));
        }
        if session_id.trim().is_empty() {
            return Err(CoverageError::Message(
                "independent denominators must name their journal session".to_string(),
            ));
        }
        if window.started_at_ms <= 0 || window.ended_at_ms < window.started_at_ms {
            return Err(CoverageError::Message(
                "independent denominators must carry a valid journal window".to_string(),
            ));
        }
        Ok(Self {
            expected_public_trades,
            lifecycle_closes,
            source,
            source_sha256,
            observed_at_ms,
            session_id,
            window,
        })
    }
}

#[derive(Debug, Clone)]
struct TokenCoverage {
    active_start_ms: TimestampMs,
    active_end_ms: Option<TimestampMs>,
    /// Closed spans between a terminal observation and a later
    /// `LifecycleState::Active` observation. The scanner is receive-ordered,
    /// so a closed leg can re-enter the live scope; those closed spans must be
    /// excluded from both active and post-first-ready active denominators.
    inactive_intervals: Vec<(TimestampMs, TimestampMs)>,
    last_accounted_ms: TimestampMs,
    ready: bool,
    /// Receive time at which this leg *first* became usable, or `None` if it
    /// never did. This is deliberately *not* a sticky `ever_ready` bool: the
    /// public feed keeps delivering book events after a condition closes, and
    /// the post-run close is applied only after the whole scan loop, so a
    /// post-close book event reaches `mark_ready` while the leg still looks
    /// open. `ever_ready()` therefore compares this stamp against the true
    /// close instead of trusting the flag.
    first_ready_at_ms: Option<TimestampMs>,
    /// Ready time is kept as explicit `[start, end]` intervals rather than a
    /// running sum. A condition's true close can be an exchange-side stamp
    /// *earlier* than receive-time events already accounted for, so an
    /// interval may have to be clipped retroactively. A running sum plus an
    /// aggregate clamp cannot do that: it hides the over-credit by flattening
    /// the whole leg to 100% instead of reporting the real window.
    ///
    /// `ready_ms <= active_ms` per leg is therefore enforced by construction
    /// here, and `minimum_leg_ready_fraction` cannot exceed 1. The readiness
    /// gate does not need a separate per-leg upper bound.
    ///
    /// Length is bounded by the number of ready/gap transitions on one leg
    /// (two per resolved gap), so this is proportional to the gap count and
    /// not to the event count.
    ready_intervals: Vec<(TimestampMs, TimestampMs)>,
    gap_start_ms: Option<TimestampMs>,
    gap_reason: Option<String>,
    /// Closed gap spans. Kept as explicit intervals for the same reason as
    /// `ready_intervals`: a lifecycle/settlement record carries the exchange
    /// close in `exchange_ts_ms`, which can be earlier than the receive time
    /// of the book event that closed the gap. An aggregate could not be
    /// clipped retroactively; an interval can.
    gap_intervals: Vec<(TimestampMs, TimestampMs, String)>,
    metadata_complete: bool,
    repair_start_ms: Option<TimestampMs>,
    /// Closed `repair_required` spans, clipped on an exchange-time close just
    /// like ready and gap spans.
    repair_intervals: Vec<(TimestampMs, TimestampMs)>,
    /// True when a leg that had once been usable was not usable at its
    /// terminal lifecycle boundary. Closing a market must not erase the
    /// evidence that its final active interval still needed repair.
    unusable_at_close: bool,
    /// Latest observed `repair_required` flag from the book cache.
    ///
    /// Tracked separately from `ready` because the two answer different
    /// questions: `ready` is "does the cache hold a full-depth book", while
    /// `repair_required` is "will the executor accept that book". A book can
    /// be `ready && repair_required`, and that window is not replayable for MM
    /// execution, so it must not be credited as ready time.
    repair_required: bool,
}

impl TokenCoverage {
    fn new(active_start_ms: TimestampMs, metadata_complete: bool) -> Self {
        Self {
            active_start_ms,
            active_end_ms: None,
            inactive_intervals: Vec::new(),
            last_accounted_ms: active_start_ms,
            ready: false,
            first_ready_at_ms: None,
            ready_intervals: Vec::new(),
            gap_start_ms: None,
            gap_reason: None,
            gap_intervals: Vec::new(),
            metadata_complete,
            repair_start_ms: None,
            repair_intervals: Vec::new(),
            unusable_at_close: false,
            repair_required: false,
        }
    }

    fn is_closed(&self) -> bool {
        self.active_end_ms.is_some()
    }

    /// Record a non-active span, merging overlapping/adjacent spans so the
    /// denominator subtraction cannot double-count a repeated close.
    fn add_inactive_interval(&mut self, start_ms: TimestampMs, end_ms: TimestampMs) {
        if end_ms <= start_ms {
            return;
        }
        self.inactive_intervals.push((start_ms, end_ms));
        self.inactive_intervals
            .sort_unstable_by_key(|(start, end)| (*start, *end));

        let mut merged: Vec<(TimestampMs, TimestampMs)> =
            Vec::with_capacity(self.inactive_intervals.len());
        for (start, end) in self.inactive_intervals.drain(..) {
            if let Some((_, last_end)) = merged.last_mut() {
                if start <= *last_end {
                    *last_end = (*last_end).max(end);
                    continue;
                }
            }
            merged.push((start, end));
        }
        self.inactive_intervals = merged;
    }

    fn inactive_ms(&self, start_ms: TimestampMs, end_ms: TimestampMs) -> u64 {
        self.inactive_intervals
            .iter()
            .map(|(inactive_start, inactive_end)| {
                let overlap_start = (*inactive_start).max(start_ms);
                let overlap_end = (*inactive_end).min(end_ms);
                overlap_end.saturating_sub(overlap_start).max(0) as u64
            })
            .sum()
    }

    // `settle_ready` itself does not check `active_end_ms`; every mutating
    // entry point (`mark_ready`, `mark_unusable`, `mark_gap`,
    // `mark_book_usable`, `update_repair`) guards on `is_closed()` first.
    // `close()` then banks the span open at the close and retroactively clips
    // every recorded span, which is the single correction point for an
    // exchange-time close that is earlier than the receive-time events
    // already processed.
    fn settle_ready(&mut self, now_ms: TimestampMs) {
        if self.ready && now_ms > self.last_accounted_ms {
            let start = self.last_accounted_ms;
            let end = now_ms;
            if let Some((_, last_end)) = self.ready_intervals.last_mut() {
                // Coalesce adjacent spans. The journal carries ~232M book
                // events; one interval per event would need gigabytes and
                // could OOM the scanner. Two spans are only ever adjacent
                // when ready time was continuous, so extending is exact.
                if *last_end >= start {
                    *last_end = end;
                } else {
                    self.ready_intervals.push((start, end));
                }
            } else {
                self.ready_intervals.push((start, end));
            }
        }
        self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
    }

    /// Bank an open data gap at `now_ms`.
    ///
    /// A gap measures *missing data*. It is closed by the cache holding a
    /// full-depth book again, independently of whether execution will accept
    /// that book: a `repair_required` book still proves the hole was filled,
    /// so `unresolved_gap_seconds` stays pointed at real holes instead of
    /// absorbing execution-usability problems.
    fn add_gap_interval(&mut self, start_ms: TimestampMs, end_ms: TimestampMs, reason: &str) {
        if end_ms <= start_ms {
            return;
        }
        self.gap_intervals
            .push((start_ms, end_ms, reason.to_string()));
        self.gap_intervals
            .sort_unstable_by_key(|(start, end, _)| (*start, *end));
        let mut merged: Vec<(TimestampMs, TimestampMs, String)> =
            Vec::with_capacity(self.gap_intervals.len());
        for (start, end, reason) in self.gap_intervals.drain(..) {
            if let Some((_, last_end, _)) = merged.last_mut() {
                if start <= *last_end {
                    *last_end = (*last_end).max(end);
                    continue;
                }
            }
            merged.push((start, end, reason));
        }
        self.gap_intervals = merged;
    }

    fn close_open_gap(&mut self, now_ms: TimestampMs) {
        if let Some(gap_start) = self.gap_start_ms.take() {
            let reason = self.gap_reason.take();
            if now_ms > gap_start {
                self.add_gap_interval(
                    gap_start,
                    now_ms,
                    &reason.unwrap_or_else(|| "unknown".to_string()),
                );
            }
        }
    }

    fn mark_ready(&mut self, now_ms: TimestampMs) {
        if self.is_closed() {
            // The leg already left the active window. A post-close book event
            // says nothing about usability while the leg was active, so it
            // must not credit ready time.
            self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
            return;
        }
        self.settle_ready(now_ms);
        self.close_open_gap(now_ms);
        self.ready = true;
        self.first_ready_at_ms.get_or_insert(now_ms);
        // `settle_ready` already advanced the clock with `max`; a plain
        // assignment here would move it backwards on a same-token receive
        // inversion and let the next event double-credit ready time.
        self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
    }

    /// Stop crediting ready time *without* opening a data gap.
    ///
    /// Used for a book the cache accepted but the executor refuses. The
    /// full-depth book and every delta are present, so this is not a hole in
    /// the data and must not inflate `unresolved_gap_seconds`; only the repair
    /// duration is measured (by `update_repair`) and the ready interval closes.
    fn mark_unusable(&mut self, now_ms: TimestampMs) {
        if self.is_closed() {
            self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
            return;
        }
        self.settle_ready(now_ms);
        self.ready = false;
        self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
    }

    /// Credit data-ready time for a book event the cache accepted.
    ///
    /// Data readiness measures full-depth book presence, not execution
    /// eligibility (ADR-017/ADR-020). A `repair_required` book still has the
    /// complete snapshot plus every observed delta, so it remains data-ready;
    /// execution separately refuses it until a fresh snapshot clears the flag.
    /// The repair interval is measured separately by `update_repair` and is
    /// reported as `leg_repair_required_ms`.
    fn mark_book_usable(&mut self, book_ready: bool, repair_required: bool, now_ms: TimestampMs) {
        self.repair_required = repair_required;
        if self.is_closed() {
            // A post-close book event must not bank an open gap past the
            // exchange-time close. The closed-leg guards in `mark_ready` /
            // `mark_unusable` run too late to protect this side effect.
            self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
            return;
        }
        if book_ready {
            // The data hole is resolved even if execution will refuse the book.
            self.close_open_gap(now_ms);
            self.mark_ready(now_ms);
        } else {
            self.mark_unusable(now_ms);
        }
    }

    /// Whether this leg ever held a usable book *inside its active window*.
    ///
    /// This cannot be derived from `ready_intervals` alone: a leg that becomes
    /// usable at the exact instant the session ends has zero measured ready
    /// duration but genuinely was ready. It also cannot be a plain sticky bool,
    /// because a post-close book event would permanently mark a leg that was
    /// never usable while active as ready and drop it out of
    /// `never_ready_legs` / `unready_tokens`, which are the replay-fidelity
    /// gate. The first-ready stamp compared against the true close gives both.
    ///
    /// The comparison is strict, so a book that first arrives at the very
    /// instant the market closed counts as post-close. That is the conservative
    /// direction for a readiness gate: it can only understate usability.
    fn ever_ready(&self) -> bool {
        match (self.first_ready_at_ms, self.active_end_ms) {
            (Some(ready_at), Some(closed_at)) => ready_at < closed_at,
            (Some(_), None) => true,
            (None, _) => false,
        }
    }

    /// Whether this leg cannot be replayed for MM execution over the window.
    ///
    /// This is the predicate behind `unready_at_end_legs`, `unready_tokens`
    /// and therefore `replay_fidelity_pass`. `never_ready_legs` is the
    /// narrower `!ever_ready()` count. It folds two distinct failure modes
    /// together because both make a leg un-replayable and both must fail the
    /// fidelity gate:
    ///
    /// * the leg never held a usable book inside its active window
    ///   (`!ever_ready()`), and
    /// * the leg was usable at some point but is not usable at the end of the
    ///   window: the cache is no longer ready, or the book is
    ///   `repair_required` and the executor refuses it.
    ///
    /// The second mode also covers a closed leg when its earliest terminal
    /// boundary cut through a period in which the cache did not hold an
    /// execution-usable book. A post-close snapshot cannot repair that missing
    /// active-time evidence. A leg that was continuously usable through its
    /// close remains replayable.
    fn is_unusable(&self) -> bool {
        if !self.ever_ready() {
            return true;
        }
        if self.is_closed() {
            return self.unusable_at_close;
        }
        !self.ready || self.repair_required
    }

    /// Whether the recorded intervals prove a usable book through the first
    /// observed terminal boundary. Unlike the retrospective tightening query,
    /// a ready span ending exactly at the close counts as usable, while a
    /// repair span reaching the close does not.
    fn was_usable_through(&self, at_ms: TimestampMs) -> bool {
        if !self
            .first_ready_at_ms
            .is_some_and(|ready_at| ready_at < at_ms)
        {
            return false;
        }
        let ready = self
            .ready_intervals
            .iter()
            .any(|(start, end)| *start < at_ms && at_ms <= *end);
        let repairing = self
            .repair_intervals
            .iter()
            .any(|(start, end)| *start <= at_ms && at_ms <= *end);
        ready && !repairing
    }

    /// Whether the recorded intervals prove an execution-usable book at an
    /// arbitrary earlier boundary.
    ///
    /// Used only when a later terminal observation tightens an existing close
    /// to an earlier exchange timestamp. Interval ends are treated as
    /// exclusive for this retrospective question, so an unproven coincidence
    /// at the exact boundary fails closed rather than rescuing a gap.
    fn was_usable_at(&self, at_ms: TimestampMs) -> bool {
        if !self
            .first_ready_at_ms
            .is_some_and(|ready_at| ready_at < at_ms)
        {
            return false;
        }
        let ready = self
            .ready_intervals
            .iter()
            .any(|(start, end)| *start < at_ms && at_ms < *end);
        let repairing = self
            .repair_intervals
            .iter()
            .any(|(start, end)| *start <= at_ms && at_ms < *end);
        ready && !repairing
    }

    fn is_live_ready_at_end(&self) -> bool {
        !self.is_closed() && self.ready && !self.repair_required
    }

    #[cfg(test)]
    fn mark_gap(&mut self, now_ms: TimestampMs, reason: &str) {
        self.mark_gap_with_exchange(now_ms, now_ms, reason);
    }

    /// Record a gap with the exchange evidence timestamp as well as its local
    /// arrival time. A gap can arrive after a terminal lifecycle while still
    /// describing a hole inside the now-closed active window. That evidence
    /// must remain sticky instead of being discarded at the closed guard.
    fn mark_gap_with_exchange(
        &mut self,
        now_ms: TimestampMs,
        exchange_ts_ms: TimestampMs,
        reason: &str,
    ) {
        if self.is_closed() {
            if let Some(close) = self.active_end_ms {
                if exchange_ts_ms >= self.active_start_ms && exchange_ts_ms < close {
                    // The gap arrived after the terminal record, but its
                    // exchange timestamp proves an in-window hole. Trim any
                    // ready credit after that hole and end the gap at the
                    // first later full-depth repair, if one was observed
                    // before the close.
                    let repair_start = self
                        .ready_intervals
                        .iter()
                        .filter(|(start, _)| *start > exchange_ts_ms && *start < close)
                        .map(|(start, _)| *start)
                        .min();
                    for (start, end) in &mut self.ready_intervals {
                        if *start < exchange_ts_ms && *end > exchange_ts_ms {
                            *end = exchange_ts_ms;
                        }
                    }
                    self.ready_intervals.retain(|(start, end)| end > start);
                    self.add_gap_interval(exchange_ts_ms, repair_start.unwrap_or(close), reason);
                    self.unusable_at_close = !self.was_usable_through(close);
                }
            }
            self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
            return;
        }
        self.settle_ready(now_ms);
        self.ready = false;
        if self.gap_start_ms.is_none() {
            self.gap_start_ms = Some(now_ms);
            self.gap_reason = Some(reason.to_string());
        }
        self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
    }

    /// Re-open a leg after a lifecycle says the condition is active again.
    ///
    /// The terminal observation remains banked in `inactive_intervals`, while
    /// `active_end_ms` is cleared so subsequent snapshots can be applied. The
    /// ready flag is intentionally not restored until a fresh snapshot proves
    /// the book is usable again.
    fn reopen_at(&mut self, now_ms: TimestampMs) -> bool {
        let Some(closed_at) = self.active_end_ms.take() else {
            return false;
        };
        let reopened_at = now_ms.max(closed_at);
        self.add_inactive_interval(closed_at, reopened_at);
        self.ready = false;
        self.unusable_at_close = false;
        self.last_accounted_ms = self.last_accounted_ms.max(now_ms);
        true
    }

    /// Close the leg, or tighten an existing close if the new evidence points
    /// to an earlier one. Returns true only when the active window changed.
    ///
    /// A later close is deliberately never applied: the journal already
    /// stopped crediting ready time at the earlier close, and extending the
    /// active window without book evidence would only make the leg look less
    /// replayable than the data supports.
    fn close_at(&mut self, end_ms: TimestampMs) -> bool {
        match self.active_end_ms {
            None => {
                self.close(end_ms);
                true
            }
            Some(existing) if end_ms < existing => {
                self.close(end_ms);
                true
            }
            _ => false,
        }
    }

    fn close(&mut self, now_ms: TimestampMs) {
        // `now_ms` may be an exchange-side close that is *earlier* than the
        // last receive-time event already accounted for. Bank the open spans
        // first, then bound the active window and clip every recorded span to
        // it. Ready, gap and repair time are subsets of the active window by
        // definition, so this keeps all three inside it without discarding the
        // real history before the close.
        let was_closed = self.active_end_ms;
        self.settle_ready(now_ms);
        self.close_open_gap(now_ms);
        self.close_open_repair(now_ms);
        let usable_at_close = if was_closed.is_none() {
            // The first terminal observation may arrive after a post-close
            // snapshot already cleared the live repair flag. Evaluate the
            // banked spans at the exchange-time boundary instead of trusting
            // that later arrival state.
            self.was_usable_through(now_ms)
        } else {
            // A later record can only tighten the close. The live `ready`
            // flag is already false from the first close, so derive the
            // earlier state from the immutable intervals instead of treating
            // the bookkeeping flag as evidence.
            self.was_usable_at(now_ms)
        };
        self.unusable_at_close = !usable_at_close;
        self.ready = false;
        self.active_end_ms = Some(now_ms);
        for interval in &mut self.ready_intervals {
            if interval.1 > now_ms {
                interval.1 = now_ms;
            }
        }
        self.ready_intervals.retain(|(start, end)| end > start);
        for interval in &mut self.gap_intervals {
            if interval.1 > now_ms {
                interval.1 = now_ms;
            }
        }
        self.gap_intervals.retain(|(start, end, _)| end > start);
        for interval in &mut self.repair_intervals {
            if interval.1 > now_ms {
                interval.1 = now_ms;
            }
        }
        self.repair_intervals.retain(|(start, end)| end > start);
    }

    fn update_repair(
        &mut self,
        repair_required: bool,
        now_ms: TimestampMs,
        exchange_ts_ms: Option<TimestampMs>,
    ) {
        self.repair_required = repair_required;
        if self.is_closed() {
            if repair_required {
                // A repair promoted from evidence inside the exchange-time
                // active window is still a real in-window defect. A repair
                // caused only by a post-close book event must not retroactively
                // invalidate an otherwise clean active window.
                let in_window = exchange_ts_ms.is_some_and(|ts| {
                    self.active_end_ms
                        .is_some_and(|close| ts >= self.active_start_ms && ts < close)
                });
                if in_window {
                    self.unusable_at_close = true;
                }
            }
            return;
        }
        match (self.repair_start_ms, repair_required) {
            (None, true) => self.repair_start_ms = Some(now_ms),
            (Some(start), false) => {
                if now_ms > start {
                    self.repair_intervals.push((start, now_ms));
                }
                self.repair_start_ms = None;
            }
            _ => {}
        }
    }

    fn close_open_repair(&mut self, now_ms: TimestampMs) {
        if let Some(start) = self.repair_start_ms.take() {
            if now_ms > start {
                self.repair_intervals.push((start, now_ms));
            }
        }
    }

    #[cfg(test)]
    fn gap_ms(&self) -> u64 {
        self.gap_intervals
            .iter()
            .map(|(start, end, _)| (*end - *start).max(0) as u64)
            .sum()
    }

    fn max_gap_ms(&self) -> u64 {
        self.gap_intervals
            .iter()
            .map(|(start, end, _)| (*end - *start).max(0) as u64)
            .max()
            .unwrap_or(0)
    }

    fn max_gap_reason(&self) -> Option<String> {
        // Keep the first span on a tie, matching the old aggregate's
        // strictly-greater comparison.
        let mut best: Option<&(TimestampMs, TimestampMs, String)> = None;
        for span in &self.gap_intervals {
            let better = best.is_none_or(|current| (span.1 - span.0) > (current.1 - current.0));
            if better {
                best = Some(span);
            }
        }
        best.map(|(_, _, reason)| reason.clone())
    }

    fn repair_ms(&self) -> u64 {
        self.repair_intervals
            .iter()
            .map(|(start, end)| (*end - *start).max(0) as u64)
            .sum()
    }

    /// Total ready time inside the active window.
    fn ready_ms(&self) -> u64 {
        self.ready_intervals
            .iter()
            .map(|(start, end)| (*end - *start).max(0) as u64)
            .sum()
    }

    fn finish(&mut self, end_ms: TimestampMs) {
        let stop = self.active_end_ms.unwrap_or(end_ms);
        // `ready` is false once the leg is closed, so `settle_ready` cannot
        // open a new interval here; this only closes out an interval that was
        // legitimately open when the session ended.
        if stop > self.last_accounted_ms {
            self.settle_ready(stop);
        }
        self.close_open_gap(stop);
        self.close_open_repair(stop);
    }

    fn active_ms(&self, end_ms: TimestampMs) -> u64 {
        let stop = self.active_end_ms.unwrap_or(end_ms);
        let gross = stop.saturating_sub(self.active_start_ms).max(0) as u64;
        gross.saturating_sub(self.inactive_ms(self.active_start_ms, stop))
    }

    /// Time from membership observation to the first usable full-depth book.
    /// `None` means the leg never became usable; that is handled by the
    /// replay-fidelity gate rather than being mistaken for a startup latency.
    fn startup_latency_ms(&self) -> Option<u64> {
        self.first_ready_at_ms
            .map(|first| first.saturating_sub(self.active_start_ms).max(0) as u64)
    }

    /// Active time after the first usable book. A 25-minute leg with a
    /// 37-second REST startup must not be judged against a 99.5% fraction
    /// computed from the membership timestamp; startup latency is a separate
    /// gate.
    fn post_first_ready_active_ms(&self, end_ms: TimestampMs) -> u64 {
        let stop = self.active_end_ms.unwrap_or(end_ms);
        let start = self.first_ready_at_ms.unwrap_or(stop);
        let gross = stop.saturating_sub(start).max(0) as u64;
        gross.saturating_sub(self.inactive_ms(start, stop))
    }
}

pub fn scan_journal(
    records: &[JournalRecord],
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError> {
    scan_journal_with_postrun(records, denominators, storage, None, continuity_policy)
}

pub fn scan_journal_with_postrun(
    records: &[JournalRecord],
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    postrun: Option<&PostrunResolutionEvidence>,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError> {
    let mut ordered = records.to_vec();
    ordered.sort_by_key(|record| (record.received_at_ms, record.sequence));
    scan_journal_iter_with_postrun_and_policy(
        ordered.into_iter().map(Ok::<_, JournalError>),
        denominators,
        storage,
        postrun,
        continuity_policy,
    )
}

pub fn scan_journal_path(
    path: &std::path::Path,
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    max_buffer: usize,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError> {
    scan_journal_path_with_postrun(
        path,
        denominators,
        storage,
        max_buffer,
        None,
        continuity_policy,
    )
}

pub fn scan_journal_path_with_postrun(
    path: &std::path::Path,
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    max_buffer: usize,
    postrun: Option<&PostrunResolutionEvidence>,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError> {
    let mut reader = OrderedJournalReader::open(path, JournalOrder::Receive, max_buffer)
        .map_err(|error| CoverageError::Message(error.to_string()))?;
    let mut scan = scan_journal_iter_with_postrun_and_policy(
        &mut reader,
        denominators,
        storage,
        postrun,
        continuity_policy,
    )?;
    scan.logical_bytes = reader.logical_bytes();
    Ok(scan)
}

/// Streaming distribution of `received_at_ms - exchange_ts_ms` over the
/// websocket book-delta stream.
///
/// The server `timestamp` on a `price_change` frame is its send time (measured
/// 2026-12-06: timestamps on one connection move backwards only 2.1% of the
/// time and never by more than 271 ms), so this difference is the true
/// end-to-end delivery latency. It is the quantity a receive-time replay
/// depends on: a frame delivered minutes late is applied minutes late.
///
/// Fixed logarithmic buckets keep the accumulator O(1) in memory on a journal
/// of ~1.7 billion records; the exact maximum and threshold counts are kept
/// alongside so the readiness gate never depends on bucket resolution.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct DeliveryLatency {
    pub samples: u64,
    /// Samples whose receive time precedes the exchange timestamp. The
    /// collector clock is NTP-synced to within tens of milliseconds, so a
    /// large count here means the clock assumption behind this metric failed.
    pub negative: u64,
    pub max_ms: TimestampMs,
    pub ge_1s: u64,
    pub ge_10s: u64,
    pub ge_60s: u64,
    /// Count of samples at or below each bound; the bounds are the published
    /// percentile breakpoints.
    pub le_100ms: u64,
    pub le_500ms: u64,
    pub le_1s: u64,
    pub le_5s: u64,
}

impl DeliveryLatency {
    pub fn observe(&mut self, latency_ms: TimestampMs) {
        self.samples = self.samples.saturating_add(1);
        let valid = latency_ms >= 0;
        if !valid {
            self.negative = self.negative.saturating_add(1);
        }
        if valid {
            self.max_ms = self.max_ms.max(latency_ms);
            if latency_ms <= 100 {
                self.le_100ms = self.le_100ms.saturating_add(1);
            }
            if latency_ms <= 500 {
                self.le_500ms = self.le_500ms.saturating_add(1);
            }
            if latency_ms <= 1_000 {
                self.le_1s = self.le_1s.saturating_add(1);
            }
            if latency_ms <= 5_000 {
                self.le_5s = self.le_5s.saturating_add(1);
            }
        }
        if latency_ms >= 1_000 {
            self.ge_1s = self.ge_1s.saturating_add(1);
        }
        if latency_ms >= 10_000 {
            self.ge_10s = self.ge_10s.saturating_add(1);
        }
        if latency_ms >= 60_000 {
            self.ge_60s = self.ge_60s.saturating_add(1);
        }
    }

    /// Fraction of samples delivered within `bound_ms`.
    pub fn within_fraction(&self, bound_ms: TimestampMs) -> Decimal {
        if self.samples == 0 {
            return Decimal::ZERO;
        }
        let within = match bound_ms {
            100 => self.le_100ms,
            500 => self.le_500ms,
            1_000 => self.le_1s,
            5_000 => self.le_5s,
            _ => return Decimal::ZERO,
        };
        Decimal::from(within) / Decimal::from(self.samples)
    }

    /// Fraction of samples delivered at or after `threshold_ms`.
    pub fn at_least_fraction(&self, threshold_ms: TimestampMs) -> Decimal {
        if self.samples == 0 {
            return Decimal::ZERO;
        }
        let count = match threshold_ms {
            1_000 => self.ge_1s,
            10_000 => self.ge_10s,
            60_000 => self.ge_60s,
            _ => return Decimal::ZERO,
        };
        Decimal::from(count) / Decimal::from(self.samples)
    }
}

fn note_gap_reason(counts: &mut BTreeMap<String, u64>, reason: &str) {
    *counts.entry(reason.to_string()).or_insert(0) += 1;
}

fn note_sequence_gap(
    seen: &mut BTreeSet<(String, TimestampMs, Option<u64>, Option<u64>)>,
    sequence_continuity: &mut SequenceContinuity,
    gap: &crate::model::Gap,
) {
    // Any recorded continuity invalidation counts. A gap can come from an
    // explicit sequence jump, a missing pre-snapshot delta, a generation
    // change, a repair-floor rejection, or a rebalance timeout; all of them
    // leave an interval whose exact evolution is unknown.
    if seen.insert((
        gap.token_id.clone(),
        gap.exchange_ts_ms,
        gap.expected_sequence,
        gap.observed_sequence,
    )) {
        sequence_continuity.sequence_gaps = sequence_continuity.sequence_gaps.saturating_add(1);
    }
}

pub fn scan_journal_iter<I>(
    records: I,
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError>
where
    I: IntoIterator<Item = Result<JournalRecord, JournalError>>,
{
    scan_journal_iter_with_postrun(records, denominators, storage, None, continuity_policy)
}

pub fn scan_journal_iter_with_postrun<I>(
    records: I,
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    postrun: Option<&PostrunResolutionEvidence>,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError>
where
    I: IntoIterator<Item = Result<JournalRecord, JournalError>>,
{
    scan_journal_iter_with_postrun_and_policy(
        records,
        denominators,
        storage,
        postrun,
        continuity_policy,
    )
}

pub fn scan_journal_iter_with_postrun_and_policy<I>(
    records: I,
    denominators: Option<&IndependentDenominators>,
    storage: Option<StorageMetrics>,
    postrun: Option<&PostrunResolutionEvidence>,
    continuity_policy: ContinuityPolicy,
) -> Result<CoverageScan, CoverageError>
where
    I: IntoIterator<Item = Result<JournalRecord, JournalError>>,
{
    let mut records = records.into_iter().peekable();
    let Some(first) = records.peek() else {
        if denominators.is_some() {
            return Err(CoverageError::Message(
                "independent denominators cannot be applied to an empty journal".to_string(),
            ));
        }
        return Ok(empty_coverage(storage, continuity_policy));
    };
    let first = first
        .as_ref()
        .map_err(|error| CoverageError::Message(error.to_string()))?;
    let started_at_ms = first.received_at_ms;
    let session_id = first.session_id.clone();
    if let Some(denominators) = denominators {
        if denominators.session_id != session_id {
            return Err(CoverageError::Message(format!(
                "independent denominator session {} does not match journal session {session_id}",
                denominators.session_id
            )));
        }
    }
    if let Some(postrun) = postrun {
        if !postrun.postrun {
            return Err(CoverageError::Message(
                "post-run evidence must carry postrun=true".to_string(),
            ));
        }
        if postrun.schema != crate::postrun::POSTRUN_SCHEMA {
            return Err(CoverageError::Message(format!(
                "post-run evidence schema {} does not match {}",
                postrun.schema,
                crate::postrun::POSTRUN_SCHEMA
            )));
        }
        if postrun.session_id != session_id {
            return Err(CoverageError::Message(format!(
                "post-run evidence session {} does not match journal session {session_id}",
                postrun.session_id
            )));
        }
        if !postrun.sweep_complete
            || postrun.admitted_conditions != postrun.swept_conditions
            || postrun.conditions.len() != postrun.swept_conditions
        {
            return Err(CoverageError::Message(format!(
                "post-run evidence is incomplete or inconsistent: admitted={} swept={} conditions={} sweep_complete={}",
                postrun.admitted_conditions,
                postrun.swept_conditions,
                postrun.conditions.len(),
                postrun.sweep_complete
            )));
        }
        let unique_conditions = postrun
            .conditions
            .iter()
            .map(|condition| condition.condition_id.as_str())
            .collect::<BTreeSet<_>>();
        if unique_conditions.len() != postrun.conditions.len() {
            return Err(CoverageError::Message(
                "post-run evidence contains duplicate condition ids".to_string(),
            ));
        }
        let (missing, invalid) = postrun.resolution_health();
        if missing != 0 || invalid != 0 {
            tracing::warn!(
                missing,
                invalid,
                "post-run resolution evidence contains unusable condition rows"
            );
        }
    }
    let (postrun_missing_conditions, postrun_invalid_conditions) = postrun
        .map(PostrunResolutionEvidence::resolution_health)
        .unwrap_or((0, 0));
    // The journal's own settlement records are useful event-time evidence, but
    // they cannot prove that every admitted condition received an independent
    // post-run resolution check after the window. Absence of a post-run
    // sweep is therefore incomplete, not a vacuous pass.
    let postrun_rows_complete =
        postrun.is_some() && postrun_missing_conditions == 0 && postrun_invalid_conditions == 0;
    let mut ended_at_ms = started_at_ms;
    let mut record_count = 0u64;

    let mut membership = MembershipJournal::new(session_id.clone(), started_at_ms);
    let mut markets_by_token: BTreeMap<String, MarketMetadata> = BTreeMap::new();
    let mut token_coverage: BTreeMap<String, TokenCoverage> = BTreeMap::new();
    let mut books = BookCache::new(10_000);
    books.set_continuity_policy(continuity_policy);
    let mut membership_monotonic = true;
    let mut replay_ok = true;
    let mut trade_count = 0u64;
    let mut public_trades_before_window = 0u64;
    let mut trade_sweeps_total = 0u64;
    let mut trade_sweeps_complete = 0u64;
    let mut sweep_trades_written = 0u64;
    let mut gaps = 0u64;
    let mut book_delta_events = 0u64;
    let mut sequence_continuity = SequenceContinuity::default();
    let mut seen_sequence_gaps = BTreeSet::new();
    let mut gap_reason_counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut reconnects = 0u64;
    let mut out_of_scope = 0u64;
    // A public trade can be journalled more than once (overlapping REST
    // repair windows, reconnect frame replay, two shards carrying the same
    // fill). None of those repeats share a journal `sequence`, so the
    // sequence chain cannot catch them. Counting them would inflate
    // `public_trades` and therefore the self-derived trade denominator.
    //
    // Canonical rows dedupe on payload+id. Rows without a `trade_id` cannot
    // do that: two genuinely distinct fills can share every payload field.
    // The writer already assigns each ambiguous row an occurrence ordinal
    // within its sweep and suppresses ordinals below a per-payload high-water
    // mark, so the reader reconstructs the same accounting from journal
    // order. A payload-only seen-set would silently collapse real fills.
    let mut duplicate_public_trades = 0u64;
    let mut seen_canonical_public_trades: BTreeSet<String> = BTreeSet::new();
    let mut ambiguous_high_water: BTreeMap<String, u64> = BTreeMap::new();
    let mut sweep_occurrences: BTreeMap<String, u64> = BTreeMap::new();
    // Only an exact public settlement event establishes a settled leg.
    // A closed lifecycle alone can be observed before UMA resolution.
    let mut settled_conditions = BTreeSet::new();
    let mut closed_conditions = BTreeSet::new();
    let mut inactive_conditions = BTreeSet::new();
    let mut lifecycle_knowledge: BTreeMap<String, LifecycleKnowledge> = BTreeMap::new();
    let mut event_types: BTreeMap<String, u64> = BTreeMap::new();
    let mut membership_epochs = 0usize;
    let mut late_gaps_after_close = 0u64;
    let mut future_observed_events = 0u64;
    let mut final_heartbeat_ready_tokens = None;
    let mut shard_rebalances = 0u64;
    let mut last_shard_rebalance_observed_at_ms = None;
    let mut catalog_polls = 0u64;
    let mut catalog_incomplete_polls = 0u64;
    let mut catalog_offset_fallback_polls = 0u64;
    let mut catalog_complete_timestamps: Vec<TimestampMs> = Vec::new();
    let mut rest_repair_events = 0u64;
    let mut rest_repair_failed_events = 0u64;
    let mut rest_repair_returned_token_events = 0u64;
    let mut rest_repair_applied_token_events = 0u64;
    let mut rest_repair_periodic_applied_token_events = 0u64;
    let mut rest_repair_unbacked_applied_token_events = 0u64;
    let mut snapshot_context: BTreeSet<(String, u32, TimestampMs)> = BTreeSet::new();
    let mut snapshot_context_order: VecDeque<(String, u32, TimestampMs)> = VecDeque::new();
    let mut delivery_latency = DeliveryLatency::default();

    for item in records {
        let record = item.map_err(|error| CoverageError::Message(error.to_string()))?;
        if record.session_id != session_id {
            return Err(CoverageError::Message(format!(
                "journal contains records from multiple sessions: expected {session_id}, got {}",
                record.session_id
            )));
        }
        record_count += 1;
        ended_at_ms = ended_at_ms.max(record.received_at_ms);
        // Keep a bounded rolling window of full-depth snapshot identities.
        // Other writers can interleave between a repair's snapshot records and
        // its summary record, so matching must not depend on adjacency.
        let snapshot_cutoff = record.received_at_ms.saturating_sub(5_000);
        while let Some(front) = snapshot_context_order.front() {
            if front.2 < snapshot_cutoff {
                let key = front.clone();
                snapshot_context.remove(&key);
                snapshot_context_order.pop_front();
            } else {
                break;
            }
        }
        let kind = payload_kind(&record.payload).to_string();
        *event_types.entry(kind).or_insert(0) += 1;
        if matches!(
            &record.payload,
            EventPayload::Lifecycle(_) | EventPayload::Settlement(_)
        ) && record.received_at_ms > record.exchange_ts_ms
        {
            future_observed_events = future_observed_events.saturating_add(1);
        }

        match &record.payload {
            EventPayload::Membership(epoch) => {
                if epoch.observed_at_ms > record.received_at_ms {
                    membership_monotonic = false;
                    replay_ok = false;
                    continue;
                }
                if let Err(error) = membership.apply_epoch(epoch) {
                    let _ = error;
                    membership_monotonic = false;
                    replay_ok = false;
                    continue;
                }
                membership_epochs = membership.epochs().len();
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
                        books.set_market_context(
                            &leg.token_id,
                            &market.condition_id,
                            market.neg_risk,
                        );
                    }
                }
            }
            EventPayload::CatalogPoll(poll) => {
                catalog_polls = catalog_polls.saturating_add(1);
                if poll.pagination.as_deref() == Some("offset_fallback") {
                    catalog_offset_fallback_polls = catalog_offset_fallback_polls.saturating_add(1);
                }
                if poll.complete_evidence_consistent() {
                    catalog_complete_timestamps.push(poll.observed_at_ms);
                } else {
                    catalog_incomplete_polls = catalog_incomplete_polls.saturating_add(1);
                    if poll.complete {
                        // A complete bit contradicted by the rest of the
                        // record is not a benign incomplete poll; it is
                        // invalid evidence and must fail replay integrity.
                        replay_ok = false;
                    }
                }
            }
            EventPayload::MarketMetadata(market) => {
                if market.validate().is_err() {
                    replay_ok = false;
                    continue;
                }
                for leg in &market.outcomes {
                    if let Some(coverage) = token_coverage.get_mut(&leg.token_id) {
                        markets_by_token.insert(leg.token_id.clone(), market.clone());
                        books.register(
                            &leg.token_id,
                            record.shard.unwrap_or(0),
                            record.generation,
                            market.tick_size,
                            market.min_order_size,
                            market.fee_schedule.clone(),
                        );
                        books.set_market_context(
                            &leg.token_id,
                            &market.condition_id,
                            market.neg_risk,
                        );
                        coverage.metadata_complete = market.tick_size.is_some()
                            && market.min_order_size.is_some()
                            && market.fee_schedule.is_some();
                    } else {
                        // Metadata is not admission. A condition/token enters
                        // this scan only through append-only Membership; a
                        // metadata-only row must not create a leg that can
                        // later inflate settled_legs or active clusters.
                        out_of_scope += 1;
                    }
                }
            }
            EventPayload::BookSnapshot(snapshot) => {
                let snapshot_key = (
                    snapshot.token_id.clone(),
                    record.shard.unwrap_or(0),
                    record.received_at_ms,
                );
                let Some(coverage) = token_coverage.get_mut(&snapshot.token_id) else {
                    out_of_scope += 1;
                    continue;
                };
                coverage.settle_ready(record.received_at_ms);
                let stats_before_snapshot = books.counters();
                let apply_result = books.apply_snapshot(
                    snapshot,
                    record.received_at_ms,
                    record.shard.unwrap_or(0),
                    record.generation,
                );
                let stats_after_snapshot = books.counters();
                let queued_applied = stats_after_snapshot
                    .applied_queued_deltas
                    .saturating_sub(stats_before_snapshot.applied_queued_deltas);
                let queued_unsequenced = stats_after_snapshot
                    .unsequenced_queued_deltas
                    .saturating_sub(stats_before_snapshot.unsequenced_queued_deltas);
                let queued_hashed = stats_after_snapshot
                    .hash_present_queued_deltas
                    .saturating_sub(stats_before_snapshot.hash_present_queued_deltas);
                let queued_with_bbo = stats_after_snapshot
                    .bbo_present_queued_deltas
                    .saturating_sub(stats_before_snapshot.bbo_present_queued_deltas);
                let queued_hash_verified = stats_after_snapshot
                    .hash_verified_deltas
                    .saturating_sub(stats_before_snapshot.hash_verified_deltas);
                let queued_hash_unverified = stats_after_snapshot
                    .hash_unverified_deltas
                    .saturating_sub(stats_before_snapshot.hash_unverified_deltas);
                let queued_hash_mismatches = stats_after_snapshot
                    .hash_mismatches
                    .saturating_sub(stats_before_snapshot.hash_mismatches);
                let queued_bbo_verified = stats_after_snapshot
                    .bbo_verified_deltas
                    .saturating_sub(stats_before_snapshot.bbo_verified_deltas);
                let snapshot_hash_verified = stats_after_snapshot
                    .hash_verified_snapshots
                    .saturating_sub(stats_before_snapshot.hash_verified_snapshots);
                let snapshot_hash_unverified = stats_after_snapshot
                    .hash_unverified_snapshots
                    .saturating_sub(stats_before_snapshot.hash_unverified_snapshots);
                if queued_applied > 0 {
                    sequence_continuity.applied_deltas = sequence_continuity
                        .applied_deltas
                        .saturating_add(queued_applied);
                    sequence_continuity.sequenced_deltas = sequence_continuity
                        .sequenced_deltas
                        .saturating_add(queued_applied.saturating_sub(queued_unsequenced));
                    sequence_continuity.hash_present_deltas = sequence_continuity
                        .hash_present_deltas
                        .saturating_add(queued_hashed);
                    sequence_continuity.bbo_present_deltas = sequence_continuity
                        .bbo_present_deltas
                        .saturating_add(queued_with_bbo);
                    sequence_continuity.hash_verified_deltas = sequence_continuity
                        .hash_verified_deltas
                        .saturating_add(queued_hash_verified);
                    sequence_continuity.hash_unverified_deltas = sequence_continuity
                        .hash_unverified_deltas
                        .saturating_add(queued_hash_unverified);
                    sequence_continuity.hash_mismatches = sequence_continuity
                        .hash_mismatches
                        .saturating_add(queued_hash_mismatches);
                    sequence_continuity.bbo_verified_deltas = sequence_continuity
                        .bbo_verified_deltas
                        .saturating_add(queued_bbo_verified);
                }
                // A snapshot that applied before a queued-delta gap is still
                // an applied snapshot for the sequence denominator.
                let snapshot_applied = matches!(
                    &apply_result,
                    Ok(result) if result.applied || result.gap.is_some()
                );
                if snapshot_applied {
                    sequence_continuity.applied_snapshots =
                        sequence_continuity.applied_snapshots.saturating_add(1);
                    if snapshot.sequence.is_some() {
                        sequence_continuity.sequenced_snapshots =
                            sequence_continuity.sequenced_snapshots.saturating_add(1);
                    }
                    sequence_continuity.hash_verified_snapshots = sequence_continuity
                        .hash_verified_snapshots
                        .saturating_add(snapshot_hash_verified);
                    sequence_continuity.hash_unverified_snapshots = sequence_continuity
                        .hash_unverified_snapshots
                        .saturating_add(snapshot_hash_unverified);
                    sequence_continuity.hash_mismatches =
                        sequence_continuity.hash_mismatches.saturating_add(
                            stats_after_snapshot
                                .hash_mismatches
                                .saturating_sub(stats_before_snapshot.hash_mismatches)
                                .saturating_sub(queued_hash_mismatches),
                        );
                }
                match apply_result {
                    Ok(result) if result.applied && result.gap.is_none() => {
                        let repair_required = books
                            .book_status(&snapshot.token_id)
                            .map(|status| status.repair_required)
                            .unwrap_or(false);
                        // Read `repair_required` *before* crediting ready time:
                        // a book that just turned repair_required must close its
                        // ready interval immediately, not after one more
                        // credited event.
                        coverage.mark_book_usable(true, repair_required, record.received_at_ms);
                        // Only a full-depth snapshot that actually applied and
                        // is usable under the selected continuity policy can
                        // back a REST-repair applied-token claim. Inserting the
                        // key before `apply_snapshot` let a stale, cross-shard
                        // or hash-unverified record impersonate repair evidence.
                        if !repair_required {
                            snapshot_context.insert(snapshot_key.clone());
                            snapshot_context_order.push_back(snapshot_key);
                        }
                    }
                    Ok(result) => {
                        let stale = matches!(
                            result.reason.as_deref(),
                            Some("stale_snapshot")
                                | Some("stale_generation_snapshot")
                                | Some("cross_shard_snapshot")
                        );
                        if matches!(
                            result.reason.as_deref(),
                            Some("repair_sequence_floor_unmet") | Some("server_time_regression")
                        ) {
                            sequence_continuity.sequence_gaps =
                                sequence_continuity.sequence_gaps.saturating_add(1);
                        }
                        if result.gap.is_some() {
                            gaps += 1;
                            let reason = result.reason.as_deref().unwrap_or("snapshot_gap");
                            note_gap_reason(&mut gap_reason_counts, reason);
                            if let Some(gap) = result.gap.as_ref() {
                                note_sequence_gap(
                                    &mut seen_sequence_gaps,
                                    &mut sequence_continuity,
                                    gap,
                                );
                            }
                            coverage.mark_gap_with_exchange(
                                record.received_at_ms,
                                snapshot.exchange_ts_ms,
                                reason,
                            );
                        } else if !stale {
                            let reason = result.reason.as_deref().unwrap_or("snapshot_gap");
                            note_gap_reason(&mut gap_reason_counts, reason);
                            coverage.mark_gap_with_exchange(
                                record.received_at_ms,
                                snapshot.exchange_ts_ms,
                                reason,
                            );
                        }
                    }
                    Err(_) => {
                        replay_ok = false;
                        note_gap_reason(&mut gap_reason_counts, "snapshot_error");
                        coverage.mark_gap_with_exchange(
                            record.received_at_ms,
                            snapshot.exchange_ts_ms,
                            "snapshot_error",
                        );
                    }
                }
                // `mark_book_usable` already observed the applied-snapshot case;
                // this covers every other outcome so the repair interval and
                // the `repair_required` flag stay current.
                let repair_required = books
                    .book_status(&snapshot.token_id)
                    .map(|status| status.repair_required)
                    .unwrap_or(false);
                coverage.update_repair(
                    repair_required,
                    record.received_at_ms,
                    Some(record.exchange_ts_ms),
                );
            }
            EventPayload::BookDelta(delta) => {
                let Some(coverage) = token_coverage.get_mut(&delta.token_id) else {
                    out_of_scope += 1;
                    continue;
                };
                let stats_before_delta = books.counters();
                match books.apply_delta(
                    delta,
                    record.received_at_ms,
                    record.shard.unwrap_or(0),
                    record.generation,
                ) {
                    Ok(result) if result.applied && result.gap.is_none() => {
                        // Readiness latency must describe the owner stream that
                        // actually mutates the book. Non-owning shards duplicate
                        // or buffer frames and must not dilute a slow owner.
                        delivery_latency
                            .observe(record.received_at_ms.saturating_sub(delta.exchange_ts_ms));
                        // The touch-mismatch ratio is over deltas that were
                        // actually applied to an admitted token. Counting
                        // out-of-scope or stale deliveries here would dilute
                        // the denominator with events that were never checked.
                        book_delta_events += 1;
                        sequence_continuity.applied_deltas =
                            sequence_continuity.applied_deltas.saturating_add(1);
                        if delta.sequence.is_some() {
                            sequence_continuity.sequenced_deltas =
                                sequence_continuity.sequenced_deltas.saturating_add(1);
                        }
                        if delta.hash.is_some() {
                            sequence_continuity.hash_present_deltas =
                                sequence_continuity.hash_present_deltas.saturating_add(1);
                        }
                        if delta.best_bid.is_some() && delta.best_ask.is_some() {
                            sequence_continuity.bbo_present_deltas =
                                sequence_continuity.bbo_present_deltas.saturating_add(1);
                        }
                        let stats_after_delta = books.counters();
                        sequence_continuity.hash_verified_deltas =
                            sequence_continuity.hash_verified_deltas.saturating_add(
                                stats_after_delta
                                    .hash_verified_deltas
                                    .saturating_sub(stats_before_delta.hash_verified_deltas),
                            );
                        sequence_continuity.hash_unverified_deltas =
                            sequence_continuity.hash_unverified_deltas.saturating_add(
                                stats_after_delta
                                    .hash_unverified_deltas
                                    .saturating_sub(stats_before_delta.hash_unverified_deltas),
                            );
                        sequence_continuity.hash_mismatches =
                            sequence_continuity.hash_mismatches.saturating_add(
                                stats_after_delta
                                    .hash_mismatches
                                    .saturating_sub(stats_before_delta.hash_mismatches),
                            );
                        sequence_continuity.bbo_verified_deltas =
                            sequence_continuity.bbo_verified_deltas.saturating_add(
                                stats_after_delta
                                    .bbo_verified_deltas
                                    .saturating_sub(stats_before_delta.bbo_verified_deltas),
                            );
                        if let Some(status) = books.book_status(&delta.token_id) {
                            // A touch mismatch is a repair/execution signal, not a
                            // missing-data gap: the full-depth book and all deltas
                            // are still present. Execution refuses repair_required
                            // books, and the separate mismatch ratio gate remains.
                            if status.ready {
                                coverage.mark_book_usable(
                                    true,
                                    status.repair_required,
                                    record.received_at_ms,
                                );
                            } else {
                                note_gap_reason(&mut gap_reason_counts, "delta_not_ready");
                                coverage.mark_gap_with_exchange(
                                    record.received_at_ms,
                                    delta.exchange_ts_ms,
                                    "delta_not_ready",
                                );
                            }
                        }
                    }
                    Ok(result) => {
                        if matches!(
                            result.reason.as_deref(),
                            Some("repair_sequence_floor_unmet") | Some("server_time_regression")
                        ) {
                            sequence_continuity.sequence_gaps =
                                sequence_continuity.sequence_gaps.saturating_add(1);
                        }
                        if result.gap.is_some() {
                            gaps += 1;
                            let reason = result.reason.as_deref().unwrap_or("delta_gap");
                            note_gap_reason(&mut gap_reason_counts, reason);
                            if let Some(gap) = result.gap.as_ref() {
                                note_sequence_gap(
                                    &mut seen_sequence_gaps,
                                    &mut sequence_continuity,
                                    gap,
                                );
                            }
                            coverage.mark_gap_with_exchange(
                                record.received_at_ms,
                                delta.exchange_ts_ms,
                                reason,
                            );
                        } else if let Some(status) = books.book_status(&delta.token_id) {
                            // Non-applied, no gap: stale, idempotent,
                            // cross-shard duplicate, or a server-time
                            // regression. The regression case flips
                            // `repair_required`, so re-derive usability from
                            // the cache instead of silently leaving the leg
                            // credited as ready. Stale duplicates read back a
                            // usable book and keep their existing interval.
                            coverage.mark_book_usable(
                                status.ready,
                                status.repair_required,
                                record.received_at_ms,
                            );
                        }
                    }
                    Err(_) => {
                        replay_ok = false;
                        note_gap_reason(&mut gap_reason_counts, "delta_error");
                        coverage.mark_gap_with_exchange(
                            record.received_at_ms,
                            delta.exchange_ts_ms,
                            "delta_error",
                        );
                    }
                }
                let repair_required = books
                    .book_status(&delta.token_id)
                    .map(|status| status.repair_required)
                    .unwrap_or(false);
                coverage.update_repair(
                    repair_required,
                    record.received_at_ms,
                    Some(record.exchange_ts_ms),
                );
            }
            EventPayload::PublicTrade(trade) => {
                if trade.exchange_ts_ms > record.received_at_ms {
                    replay_ok = false;
                    continue;
                }
                books.set_last_trade_price(&trade.token_id, trade.price, trade.exchange_ts_ms);
                if trade.source == crate::model::PublicTradeSource::DataApi {
                    if !token_coverage.contains_key(&trade.token_id) {
                        out_of_scope += 1;
                        continue;
                    }
                    if trade.exchange_ts_ms < started_at_ms {
                        public_trades_before_window += 1;
                        continue;
                    }
                    if trade.trade_id.is_some() {
                        if !seen_canonical_public_trades
                            .insert(crate::model::trade_identity_key(trade))
                        {
                            duplicate_public_trades += 1;
                        } else {
                            trade_count += 1;
                        }
                    } else {
                        let payload = crate::model::trade_payload_key(trade);
                        let occurrence_index = {
                            let next = sweep_occurrences.entry(payload.clone()).or_insert(0);
                            let index = *next;
                            *next = next.saturating_add(1);
                            index
                        };
                        let high_water = ambiguous_high_water.entry(payload).or_insert(0);
                        if occurrence_index < *high_water {
                            duplicate_public_trades += 1;
                        } else {
                            *high_water = occurrence_index.saturating_add(1);
                            trade_count += 1;
                        }
                    }
                }
            }
            EventPayload::TradeSweep(sweep) => {
                // Trades are appended before the pass summary, so a summary
                // closes one writer pass. Occurrence ordinals restart for the
                // next pass, exactly as the writer's per-sweep map does.
                sweep_occurrences.clear();
                trade_sweeps_total += 1;
                sweep_trades_written = sweep_trades_written.saturating_add(sweep.trades_written);
                if sweep.complete && !sweep.truncated {
                    trade_sweeps_complete += 1;
                }
            }
            EventPayload::Lifecycle(event) => {
                if event.exchange_ts_ms > record.received_at_ms {
                    replay_ok = false;
                    continue;
                }
                if !condition_is_admitted(&markets_by_token, &token_coverage, &event.condition_id) {
                    out_of_scope += 1;
                    continue;
                }
                if !lifecycle_knowledge
                    .entry(event.condition_id.clone())
                    .or_default()
                    .observe_lifecycle(event)
                {
                    continue;
                }
                match event.state {
                    LifecycleState::Active => {
                        inactive_conditions.remove(&event.condition_id);
                        closed_conditions.remove(&event.condition_id);
                        for market in markets_by_token.values_mut() {
                            if market.condition_id == event.condition_id {
                                market.active = true;
                                market.closed = false;
                            }
                        }
                        for (token, market) in &markets_by_token {
                            if market.condition_id == event.condition_id {
                                if let Some(coverage) = token_coverage.get_mut(token) {
                                    // A late-arriving Active record whose
                                    // exchange timestamp predates the close is
                                    // stale state, not a real reopening.
                                    if coverage
                                        .active_end_ms
                                        .is_some_and(|closed_at| event.exchange_ts_ms >= closed_at)
                                    {
                                        coverage.reopen_at(event.exchange_ts_ms);
                                    }
                                }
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
                            event.exchange_ts_ms,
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
                            event.exchange_ts_ms,
                        );
                    }
                }
            }
            EventPayload::Settlement(event) => {
                if event.resolved_at_ms > record.received_at_ms {
                    replay_ok = false;
                    continue;
                }
                if !condition_is_admitted(&markets_by_token, &token_coverage, &event.condition_id) {
                    out_of_scope += 1;
                    continue;
                }
                if event.source != EXACT_PUBLIC_SETTLEMENT_SOURCE
                    || !settlement_winner_is_admitted(
                        &markets_by_token,
                        &token_coverage,
                        &event.condition_id,
                        &event.winning_token_id,
                    )
                {
                    replay_ok = false;
                    continue;
                }
                lifecycle_knowledge
                    .entry(event.condition_id.clone())
                    .or_default()
                    .observe_settlement(event.resolved_at_ms);
                inactive_conditions.remove(&event.condition_id);
                closed_conditions.insert(event.condition_id.clone());
                settled_conditions.insert(event.condition_id.clone());
                for market in markets_by_token.values_mut() {
                    if market.condition_id == event.condition_id {
                        market.active = false;
                        market.closed = true;
                    }
                }
                // An exact settlement terminates the condition exactly as a
                // lifecycle close does, and a settlement is frequently the
                // only terminal observation journalled for a condition. Bound
                // each leg's active window here too, or `active_end_ms` stays
                // unset and both active and ready leg time run to the end of
                // the session, crediting a leg that stopped being tradable.
                // `close_condition_coverage` no-ops once a leg is already
                // closed, so a lifecycle close that arrived first still wins.
                close_condition_coverage(
                    &markets_by_token,
                    &mut token_coverage,
                    &event.condition_id,
                    event.resolved_at_ms,
                );
            }
            EventPayload::Gap(gap) => {
                gaps += 1;
                note_sequence_gap(&mut seen_sequence_gaps, &mut sequence_continuity, gap);
                if let Some(coverage) = token_coverage.get_mut(&gap.token_id) {
                    if coverage.is_closed()
                        && coverage
                            .active_end_ms
                            .is_some_and(|close| gap.exchange_ts_ms < close)
                        && record.received_at_ms
                            > coverage.active_end_ms.unwrap_or(record.received_at_ms)
                    {
                        late_gaps_after_close = late_gaps_after_close.saturating_add(1);
                    }
                    note_gap_reason(&mut gap_reason_counts, &gap.reason);
                    coverage.mark_gap_with_exchange(
                        record.received_at_ms,
                        gap.exchange_ts_ms,
                        &gap.reason,
                    );
                    // The cache must reflect the gap too. Leaving it `ready`
                    // meant a later delta could re-credit ready time without a
                    // snapshot, and a repair snapshot with a small timestamp
                    // lag was judged against a still-ready book.
                    let _ = books.invalidate_gap(gap);
                } else {
                    out_of_scope += 1;
                }
            }
            EventPayload::Reconnect(_) => {
                reconnects += 1;
            }
            EventPayload::RestRepair(repair) => {
                rest_repair_events = rest_repair_events.saturating_add(1);
                if !repair.ok {
                    rest_repair_failed_events = rest_repair_failed_events.saturating_add(1);
                } else {
                    if !repair.returned_token_ids.is_empty() {
                        rest_repair_returned_token_events =
                            rest_repair_returned_token_events.saturating_add(1);
                    }
                    if !repair.applied_token_ids.is_empty() {
                        let requested: BTreeSet<&str> =
                            repair.token_ids.iter().map(String::as_str).collect();
                        let returned: BTreeSet<&str> = repair
                            .returned_token_ids
                            .iter()
                            .map(String::as_str)
                            .collect();
                        let applied: BTreeSet<&str> = repair
                            .applied_token_ids
                            .iter()
                            .map(String::as_str)
                            .collect();
                        let declared_ids_consistent =
                            returned.is_subset(&requested) && applied.is_subset(&returned);
                        let mut matched_keys = Vec::new();
                        let backed = declared_ids_consistent
                            && repair.applied_token_ids.iter().all(|token| {
                                let low = (
                                    token.clone(),
                                    repair.shard,
                                    repair.received_at_ms.saturating_sub(5_000),
                                );
                                let high = (
                                    token.clone(),
                                    repair.shard,
                                    repair.received_at_ms.saturating_add(5_000),
                                );
                                if let Some(key) =
                                    snapshot_context.range(low..=high).next().cloned()
                                {
                                    matched_keys.push(key);
                                    true
                                } else {
                                    false
                                }
                            });
                        if !backed {
                            rest_repair_unbacked_applied_token_events =
                                rest_repair_unbacked_applied_token_events.saturating_add(1);
                        } else {
                            for key in matched_keys {
                                snapshot_context.remove(&key);
                            }
                            rest_repair_applied_token_events =
                                rest_repair_applied_token_events.saturating_add(1);
                            if repair.trigger.as_deref() != Some("initial_anchor") {
                                rest_repair_periodic_applied_token_events =
                                    rest_repair_periodic_applied_token_events.saturating_add(1);
                            }
                        }
                    }
                }
            }
            EventPayload::Heartbeat(heartbeat) => {
                final_heartbeat_ready_tokens = Some(heartbeat.ready_tokens);
            }
            EventPayload::ShardRebalance(rebalance) => {
                shard_rebalances = shard_rebalances.saturating_add(1);
                last_shard_rebalance_observed_at_ms = Some(rebalance.observed_at_ms);
            }
            EventPayload::SessionEnd(_) => {}
            EventPayload::TickSizeChange(change) => {
                if let Some(coverage) = token_coverage.get_mut(&change.token_id) {
                    match books.apply_tick_size_change(
                        change,
                        record.received_at_ms,
                        record.shard.unwrap_or(0),
                        record.generation,
                    ) {
                        Ok(result) if result.applied => {
                            if let Some(status) = books.book_status(&change.token_id) {
                                // A tick change can make existing levels
                                // unaligned. Execution refuses such a book,
                                // so credit only the still-usable prefix.
                                coverage.mark_book_usable(
                                    status.ready,
                                    status.repair_required,
                                    record.received_at_ms,
                                );
                            }
                        }
                        Ok(_) => {}
                        Err(_) => {
                            replay_ok = false;
                            note_gap_reason(&mut gap_reason_counts, "tick_size_error");
                            coverage.mark_gap_with_exchange(
                                record.received_at_ms,
                                change.exchange_ts_ms,
                                "tick_size_error",
                            );
                        }
                    }
                    let repair_required = books
                        .book_status(&change.token_id)
                        .map(|status| status.repair_required)
                        .unwrap_or(false);
                    coverage.update_repair(
                        repair_required,
                        record.received_at_ms,
                        Some(record.exchange_ts_ms),
                    );
                } else {
                    out_of_scope += 1;
                }
            }
        }
    }

    let resolution_evidence_complete = postrun_rows_complete
        && postrun.is_none_or(|evidence| evidence.generated_at_ms >= ended_at_ms);

    let mut postrun_closes_applied = 0usize;
    let mut postrun_settlements_applied = 0usize;
    let mut postrun_future_observed_terminals = 0u64;
    if let Some(postrun) = postrun {
        for condition in &postrun.conditions {
            if condition
                .closed_time_ms
                .is_some_and(|closed_at| condition.observed_at_ms > closed_at)
            {
                postrun_future_observed_terminals =
                    postrun_future_observed_terminals.saturating_add(1);
            }
            if condition.exact_settlement && condition.source != EXACT_POSTRUN_SETTLEMENT_SOURCE {
                replay_ok = false;
                continue;
            }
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
            if !condition_is_admitted(&markets_by_token, &token_coverage, &condition.condition_id) {
                continue;
            }
            // Post-run evidence is generated from the journal's membership.
            // A row whose token set does not exactly match the admitted set is
            // evidence for a different market shape and must not close or
            // settle this condition.
            let journal_tokens = markets_by_token
                .iter()
                .filter(|(token, market)| {
                    market.condition_id == condition.condition_id
                        && token_coverage.contains_key(*token)
                })
                .map(|(token, _)| token.as_str())
                .collect::<BTreeSet<_>>();
            let evidence_tokens = condition
                .token_ids
                .iter()
                .map(String::as_str)
                .collect::<BTreeSet<_>>();
            if evidence_tokens.is_empty() || evidence_tokens != journal_tokens {
                return Err(CoverageError::Message(format!(
                    "post-run evidence token set for condition {} does not match the admitted journal tokens",
                    condition.condition_id
                )));
            }
            if condition.exact_settlement
                && condition
                    .winning_token_id
                    .as_deref()
                    .is_some_and(|winner| !journal_tokens.contains(winner))
            {
                return Err(CoverageError::Message(format!(
                    "post-run settlement winner for condition {} is not one of its admitted tokens",
                    condition.condition_id
                )));
            }
            let newly_closed = closed_conditions.insert(condition.condition_id.clone());
            if newly_closed {
                inactive_conditions.remove(&condition.condition_id);
            }
            // Post-run Gamma evidence is more authoritative than a lifecycle
            // observation and may tighten a close the journal already saw.
            // Without this, a close first observed hours late could never be
            // corrected back to its true exchange time.
            let tightened = close_condition_coverage(
                &markets_by_token,
                &mut token_coverage,
                &condition.condition_id,
                closed_time_ms,
            );
            if newly_closed || tightened {
                postrun_closes_applied += 1;
            }
            if condition.exact_settlement
                && settled_conditions.insert(condition.condition_id.clone())
            {
                postrun_settlements_applied += 1;
            }
        }
    }

    // Promote any touch mismatch that survived the debounce window before
    // reading the final book state. The promotion time is when the debounce
    // expired, not the scan end: a silent final mismatch must open a repair
    // interval in `TokenCoverage` exactly as a live event would have.
    for (token, promoted_at_ms, evidence_exchange_ts) in books.flush_pending_mismatches(ended_at_ms)
    {
        if let Some(coverage) = token_coverage.get_mut(&token) {
            coverage.update_repair(true, promoted_at_ms, Some(evidence_exchange_ts));
        }
    }

    // A closed leg's book is not actionable at the end of the scan, even if
    // the feed kept delivering snapshots for it. `TokenCoverage` already
    // refuses post-close ready credit, but `books.stats().ready_tokens` reads
    // the cache, so closed conditions must be invalidated there too.
    let mut closed_scope: BTreeSet<String> = closed_conditions.clone();
    closed_scope.extend(inactive_conditions.iter().cloned());
    for condition_id in &closed_scope {
        for (token, market) in &markets_by_token {
            if market.condition_id == *condition_id {
                let _ = books.invalidate(token, "condition_closed");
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
    let leg_ready_ms = token_coverage.values().map(TokenCoverage::ready_ms).sum();
    let mut max_startup_latency_ms = 0u64;
    let mut max_short_leg_unready_ms = 0u64;
    let mut long_legs = 0u64;
    let mut has_never_ready = false;
    let mut worst_leg: Option<(&String, u64, u64, Decimal, Option<u64>)> = None;
    for (token, coverage) in &token_coverage {
        let active_ms = coverage.active_ms(ended_at_ms);
        if active_ms == 0 {
            continue;
        }
        let ready_ms = coverage.ready_ms();
        if let Some(latency) = coverage.startup_latency_ms() {
            max_startup_latency_ms = max_startup_latency_ms.max(latency);
        }
        let effective_active_ms = coverage.post_first_ready_active_ms(ended_at_ms);
        let short_unready_ms = active_ms.saturating_sub(ready_ms);
        if effective_active_ms >= LEG_READY_FRACTION_MIN_ACTIVE_MS {
            long_legs += 1;
        } else {
            max_short_leg_unready_ms = max_short_leg_unready_ms.max(short_unready_ms);
        }
        if !coverage.ever_ready() {
            has_never_ready = true;
        }
        // The diagnostic names the leg with the lowest raw ready/active
        // fraction, including short legs; the policy gate above deliberately
        // treats short legs via the absolute bound.
        let raw_fraction = if active_ms == 0 {
            Decimal::ZERO
        } else {
            Decimal::from(ready_ms) / Decimal::from(active_ms)
        };
        if worst_leg.is_none_or(|(_, _, _, current, _)| raw_fraction < current) {
            worst_leg = Some((
                token,
                active_ms,
                ready_ms,
                raw_fraction,
                coverage.startup_latency_ms(),
            ));
        }
    }
    let minimum_leg_ready_fraction = if token_coverage.is_empty() || has_never_ready {
        Decimal::ZERO
    } else if long_legs == 0 {
        // All legs are short; the absolute short-leg unready gate is the
        // denominator, so the percentage field is neutral.
        Decimal::ONE
    } else {
        // Recompute the long-leg minimum here; worst_leg is a raw diagnostic
        // and may name a short leg with a lower raw fraction.
        token_coverage
            .values()
            .filter(|coverage| {
                coverage.ever_ready()
                    && coverage.post_first_ready_active_ms(ended_at_ms)
                        >= LEG_READY_FRACTION_MIN_ACTIVE_MS
            })
            .map(|coverage| {
                let active = coverage.post_first_ready_active_ms(ended_at_ms);
                if active == 0 {
                    Decimal::ZERO
                } else {
                    Decimal::from(coverage.ready_ms()) / Decimal::from(active)
                }
            })
            .min()
            .unwrap_or(Decimal::ZERO)
    };
    let (worst_leg_token, worst_leg_active_ms, worst_leg_ready_ms, worst_leg_startup_latency_ms) =
        match worst_leg {
            Some((token, active_ms, ready_ms, _, startup_latency_ms)) => {
                (Some(token.clone()), active_ms, ready_ms, startup_latency_ms)
            }
            None => (None, 0, 0, None),
        };
    // `never_ready_legs` answers one narrow question: did the leg *ever*
    // hold a usable book inside its active window? A leg that was usable and
    // then degraded is a different failure mode and is counted separately
    // below; conflating the two made the field name a lie.
    let never_ready_legs = token_coverage
        .values()
        .filter(|coverage| !coverage.ever_ready())
        .count() as u64;
    let unready_at_end_legs = token_coverage
        .values()
        .filter(|coverage| coverage.is_unusable())
        .count() as u64;
    let leg_repair_required_ms = token_coverage
        .values()
        .map(|coverage| coverage.repair_ms())
        .sum();
    // Readiness is about the longest unresolved hole in any one leg, not the
    // sum of many short startup gaps across thousands of legs.
    //
    // Rounded *up*: a 300_999 ms hole is over a 300 s policy limit, and
    // flooring would report it as 300 s and pass the gate. Whole-second holes
    // are unaffected.
    let unresolved_gap_seconds = token_coverage
        .values()
        .map(|coverage| coverage.max_gap_ms().div_ceil(1_000))
        .max()
        .unwrap_or(0);
    let (max_gap_token, max_gap_reason) = token_coverage
        .iter()
        .max_by_key(|(_, coverage)| coverage.max_gap_ms())
        .map(|(token, coverage)| (Some(token.clone()), coverage.max_gap_reason()))
        .unwrap_or((None, None));
    let active_event_clusters = markets_by_token
        .values()
        .filter(|market| market.active && !market.closed)
        .map(|market| market.event_slug.clone())
        .collect::<BTreeSet<_>>()
        .len() as u64;
    let measured_lifecycle_expected = closed_conditions.union(&inactive_conditions).count() as u64;
    if let Some(denominators) = denominators {
        if denominators.window.started_at_ms != started_at_ms
            || denominators.window.ended_at_ms != ended_at_ms
        {
            return Err(CoverageError::Message(format!(
                "independent denominator window {}..{} does not match journal window {started_at_ms}..{ended_at_ms}",
                denominators.window.started_at_ms, denominators.window.ended_at_ms
            )));
        }
        if denominators.observed_at_ms < ended_at_ms {
            return Err(CoverageError::Message(format!(
                "independent denominator observed_at_ms {} predates journal end {ended_at_ms}; a pre-window denominator cannot attest a completed window",
                denominators.observed_at_ms
            )));
        }
    }
    let lifecycle_denominator_basis = if denominators.is_some() {
        LifecycleDenominatorBasis::IndependentSupplied
    } else if measured_lifecycle_expected > 0 {
        LifecycleDenominatorBasis::DerivedObserved
    } else {
        LifecycleDenominatorBasis::Missing
    };
    let lifecycle_closes_expected = denominators
        .map(|value| value.lifecycle_closes)
        .unwrap_or(measured_lifecycle_expected);
    let trade_denominator_basis = if denominators.is_some() {
        TradeDenominatorBasis::IndependentSupplied
    } else if trade_sweeps_complete > 0 {
        TradeDenominatorBasis::DerivedObserved
    } else {
        TradeDenominatorBasis::Missing
    };
    let expected_public_trades = denominators
        .map(|value| value.expected_public_trades)
        .unwrap_or_else(|| {
            if trade_sweeps_complete > 0 {
                // A sweep starts with an overlap before the session boundary.
                // Those rows are appended to the journal and included in
                // `sweep_trades_written`, but `public_trades` excludes them
                // because they are outside the session window. Leaving them
                // in the self-audit denominator makes a healthy journal look
                // badly under-covered (the 2026-12-06 live scan showed 64.9%
                // solely because 3,168 pre-window rows were counted).
                let sweep_trades_in_window =
                    sweep_trades_written.saturating_sub(public_trades_before_window);
                sweep_trades_in_window.max(trade_count)
            } else {
                0
            }
        });
    catalog_complete_timestamps.sort_unstable();
    let mut catalog_max_gap_ms = 0u64;
    let mut previous_complete = Some(started_at_ms);
    for observed in &catalog_complete_timestamps {
        if let Some(previous) = previous_complete {
            catalog_max_gap_ms =
                catalog_max_gap_ms.max(observed.saturating_sub(previous).max(0) as u64);
        }
        previous_complete = Some(*observed);
    }
    if let Some(previous) = previous_complete {
        catalog_max_gap_ms =
            catalog_max_gap_ms.max(ended_at_ms.saturating_sub(previous).max(0) as u64);
    }
    let admitted_condition_count = markets_by_token
        .values()
        .map(|market| market.condition_id.as_str())
        .collect::<BTreeSet<_>>()
        .len();
    if let Some(postrun) = postrun {
        if postrun.admitted_conditions != admitted_condition_count {
            return Err(CoverageError::Message(format!(
                "post-run evidence admitted {} condition(s), but the journal membership has {}",
                postrun.admitted_conditions, admitted_condition_count
            )));
        }
    }
    let settled_legs = markets_by_token
        .values()
        .filter(|market| settled_conditions.contains(&market.condition_id))
        .count() as u64;
    let unready_tokens = token_coverage
        .iter()
        .filter(|(_, coverage)| coverage.is_unusable())
        .map(|(token, _)| token.clone())
        .collect::<Vec<_>>();
    let live_ready_tokens = token_coverage
        .values()
        .filter(|coverage| coverage.is_live_ready_at_end())
        .count();
    let heartbeat_ready_mismatch = final_heartbeat_ready_tokens
        .is_some_and(|heartbeat_ready| heartbeat_ready < live_ready_tokens);
    let replay = ReplaySummary {
        records: record_count,
        out_of_scope_events: out_of_scope,
        duplicate_public_trades,
        future_observed_events,
        gaps,
        touch_mismatches: books.stats().touch_mismatches,
        reconnects,
        ready_tokens: books.stats().ready_tokens,
        execution_ready_tokens: books.execution_ready_tokens(),
        shard_rebalances,
        last_shard_rebalance_observed_at_ms,
        last_received_at_ms: Some(ended_at_ms),
    };
    let replay_pass = replay_ok && record_count > 0;
    // Fidelity is a separate question from integrity: a journal can be
    // perfectly intact and still be unusable because legs never became ready,
    // or because coverage extends a stale ready interval past a final
    // heartbeat that says the collector no longer holds those books.
    let replay_fidelity_pass =
        replay_pass && unready_tokens.is_empty() && !heartbeat_ready_mismatch;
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
            max_short_leg_unready_ms,
            max_startup_latency_ms,
            never_ready_legs,
            unready_at_end_legs,
            out_of_scope_events: out_of_scope,
            collector_append_errors: None,
            collector_parse_errors: None,
            unresolved_gap_seconds,
            book_delta_events,
            rest_repair_events,
            rest_repair_failed_events,
            rest_repair_returned_token_events,
            rest_repair_applied_token_events,
            rest_repair_periodic_applied_token_events,
            rest_repair_unbacked_applied_token_events,
            hash_context_pending_tokens: books.stats().hash_context_pending_tokens as u64,
            sequence_continuity,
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
            catalog_complete: !catalog_complete_timestamps.is_empty()
                && catalog_offset_fallback_polls == 0,
            catalog_max_gap_ms,
            resolution_evidence_complete,
            shard_capacity_ok: true,
            storage,
            trade_denominator_basis,
            lifecycle_denominator_basis,
            delivery_latency,
        },
        replay,
        continuity_policy: continuity_policy.as_str().to_string(),
        hash_verification_required: continuity_policy.requires_hash_verification(),
        shard_capacity: None,
        membership_epochs,
        catalog_polls,
        catalog_incomplete_polls,
        catalog_complete_polls: catalog_complete_timestamps.len() as u64,
        catalog_offset_fallback_polls,
        catalog_max_gap_ms,
        postrun_missing_conditions,
        postrun_invalid_conditions,
        rest_repair_events,
        rest_repair_failed_events,
        rest_repair_returned_token_events,
        rest_repair_applied_token_events,
        rest_repair_periodic_applied_token_events,
        rest_repair_unbacked_applied_token_events,
        event_types,
        max_gap_token,
        max_gap_reason,
        logical_bytes: 0,
        gap_reason_counts,
        unready_tokens,
        trade_denominator_basis,
        denominator_source: denominators.map(|value| value.source.clone()),
        denominator_source_sha256: denominators.map(|value| value.source_sha256.clone()),
        public_trades_before_window,
        server_time_regressions: books.stats().server_time_regressions,
        cross_shard_deltas: books.stats().cross_shard_deltas,
        cross_shard_duplicate_deltas: books.stats().cross_shard_duplicate_deltas,
        cross_shard_deferred_deltas: books.stats().cross_shard_deferred_deltas,
        cross_shard_unmatched_deltas: books.stats().cross_shard_unmatched_deltas,
        cross_shard_snapshots: books.stats().cross_shard_snapshots,
        leg_repair_required_ms,
        worst_leg_token,
        worst_leg_active_ms,
        worst_leg_ready_ms,
        worst_leg_startup_latency_ms,
        postrun_closes_applied,
        postrun_settlements_applied,
        postrun_future_observed_terminals,
        final_heartbeat_ready_tokens,
        heartbeat_ready_mismatch,
        late_gaps_after_close,
    })
}

fn empty_coverage(
    storage: Option<StorageMetrics>,
    continuity_policy: ContinuityPolicy,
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
            max_short_leg_unready_ms: 0,
            max_startup_latency_ms: 0,
            never_ready_legs: 0,
            unready_at_end_legs: 0,
            out_of_scope_events: 0,
            collector_append_errors: None,
            collector_parse_errors: None,
            unresolved_gap_seconds: 0,
            book_delta_events: 0,
            rest_repair_events: 0,
            rest_repair_failed_events: 0,
            rest_repair_returned_token_events: 0,
            rest_repair_applied_token_events: 0,
            rest_repair_periodic_applied_token_events: 0,
            rest_repair_unbacked_applied_token_events: 0,
            hash_context_pending_tokens: 0,
            sequence_continuity: SequenceContinuity::default(),
            touch_mismatch_events: 0,
            public_trades: 0,
            expected_public_trades: 0,
            trade_sweeps_total: 0,
            trade_sweeps_complete: 0,
            settled_legs: 0,
            active_event_clusters: 0,
            lifecycle_closes_expected: 0,
            lifecycle_closes_observed: 0,
            replay_pass: false,
            replay_fidelity_pass: false,
            membership_monotonic: false,
            catalog_complete: false,
            catalog_max_gap_ms: 0,
            resolution_evidence_complete: false,
            shard_capacity_ok: true,
            storage,
            trade_denominator_basis: TradeDenominatorBasis::Missing,
            lifecycle_denominator_basis: LifecycleDenominatorBasis::Missing,
            delivery_latency: DeliveryLatency::default(),
        },
        replay: ReplaySummary::default(),
        continuity_policy: continuity_policy.as_str().to_string(),
        hash_verification_required: continuity_policy.requires_hash_verification(),
        shard_capacity: None,
        membership_epochs: 0,
        catalog_polls: 0,
        catalog_incomplete_polls: 0,
        catalog_complete_polls: 0,
        catalog_offset_fallback_polls: 0,
        catalog_max_gap_ms: 0,
        postrun_missing_conditions: 0,
        postrun_invalid_conditions: 0,
        rest_repair_events: 0,
        rest_repair_failed_events: 0,
        rest_repair_returned_token_events: 0,
        rest_repair_applied_token_events: 0,
        rest_repair_periodic_applied_token_events: 0,
        rest_repair_unbacked_applied_token_events: 0,
        event_types: BTreeMap::new(),
        max_gap_token: None,
        max_gap_reason: None,
        logical_bytes: 0,
        gap_reason_counts: BTreeMap::new(),
        unready_tokens: Vec::new(),
        denominator_source: None,
        denominator_source_sha256: None,
        trade_denominator_basis: TradeDenominatorBasis::Missing,
        public_trades_before_window: 0,
        server_time_regressions: 0,
        cross_shard_deltas: 0,
        cross_shard_duplicate_deltas: 0,
        cross_shard_deferred_deltas: 0,
        cross_shard_unmatched_deltas: 0,
        cross_shard_snapshots: 0,
        leg_repair_required_ms: 0,
        worst_leg_token: None,
        worst_leg_active_ms: 0,
        worst_leg_ready_ms: 0,
        worst_leg_startup_latency_ms: None,
        postrun_closes_applied: 0,
        postrun_settlements_applied: 0,
        postrun_future_observed_terminals: 0,
        final_heartbeat_ready_tokens: None,
        heartbeat_ready_mismatch: false,
        late_gaps_after_close: 0,
    }
}

/// Exact post-run Gamma resolution evidence has a separate provenance label
/// because it is not replayed into event time.
const EXACT_POSTRUN_SETTLEMENT_SOURCE: &str = "gamma_postrun";

fn settlement_winner_is_admitted(
    markets_by_token: &BTreeMap<String, MarketMetadata>,
    token_coverage: &BTreeMap<String, TokenCoverage>,
    condition_id: &str,
    winning_token_id: &str,
) -> bool {
    markets_by_token
        .get(winning_token_id)
        .is_some_and(|market| market.condition_id == condition_id)
        && token_coverage.contains_key(winning_token_id)
}

fn condition_is_admitted(
    markets_by_token: &BTreeMap<String, MarketMetadata>,
    token_coverage: &BTreeMap<String, TokenCoverage>,
    condition_id: &str,
) -> bool {
    markets_by_token.iter().any(|(token, market)| {
        market.condition_id == condition_id && token_coverage.contains_key(token)
    })
}

fn close_condition_coverage(
    markets_by_token: &BTreeMap<String, MarketMetadata>,
    token_coverage: &mut BTreeMap<String, TokenCoverage>,
    condition_id: &str,
    end_ms: TimestampMs,
) -> bool {
    let mut changed = false;
    for (token, market) in markets_by_token {
        if market.condition_id == condition_id {
            if let Some(coverage) = token_coverage.get_mut(token) {
                if coverage.close_at(end_ms) {
                    changed = true;
                }
            }
        }
    }
    changed
}

fn payload_kind(payload: &EventPayload) -> &'static str {
    match payload {
        EventPayload::Membership(_) => "membership",
        EventPayload::CatalogPoll(_) => "catalog_poll",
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
        EventPayload::ShardRebalance(_) => "shard_rebalance",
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

#[cfg(test)]
mod coverage_window_tests {
    use super::TokenCoverage;

    fn leg() -> TokenCoverage {
        TokenCoverage::new(0, true)
    }

    /// The journal has ~232M book events. A ready leg must not grow one
    /// interval per event: consecutive ready time coalesces into one span.
    #[test]
    fn consecutive_ready_events_are_coalesced_into_one_interval() {
        let mut leg = leg();
        leg.mark_ready(100);
        for tick in 101..=1_000 {
            leg.mark_book_usable(true, false, tick);
        }
        leg.finish(1_000);
        assert_eq!(leg.ready_ms(), 900);
        assert_eq!(
            leg.ready_intervals.len(),
            1,
            "ready intervals must coalesce instead of growing with the event count"
        );
        assert_eq!(leg.ready_intervals, vec![(100, 1_000)]);
    }

    /// A same-token event whose receive timestamp regresses must not move the
    /// accounting clock backwards and re-credit time that was already banked.
    #[test]
    fn an_out_of_order_event_cannot_double_count_ready_time() {
        let mut leg = leg();
        leg.mark_ready(100);
        leg.mark_unusable(200);
        // Out-of-order arrival: processed after the 200ms event but stamped
        // earlier. `last_accounted_ms` must stay at 200.
        leg.mark_ready(150);
        leg.mark_ready(160);
        leg.finish(200);
        assert_eq!(
            leg.ready_ms(),
            100,
            "ready time must not be credited twice across an inverted receive time"
        );
        assert_eq!(leg.ready_intervals, vec![(100, 200)]);
    }

    /// A book event that arrives after its condition's exchange-time close
    /// must not close a gap past the close. `close_open_gap` used to run
    /// before the closed-leg guard.
    #[test]
    fn a_post_close_book_event_cannot_extend_a_gap_past_the_close() {
        let mut leg = leg();
        leg.mark_ready(100);
        leg.mark_gap(200, "disconnected");
        leg.close(300);
        leg.mark_book_usable(true, false, 900);
        leg.finish(1_000);
        assert_eq!(
            leg.max_gap_ms(),
            100,
            "the gap must stop at the exchange-time close, not the post-close receive time"
        );
    }

    /// A lifecycle close can carry an exchange timestamp earlier than the
    /// receive time of the book event that closed a gap. Aggregating first and
    /// clipping later is impossible, so gaps are stored as spans.
    #[test]
    fn an_exchange_time_close_clips_a_banked_gap() {
        let mut leg = leg();
        leg.mark_ready(100);
        leg.mark_gap(200, "disconnected");
        leg.mark_book_usable(true, false, 400);
        leg.close(300);
        leg.finish(1_000);
        assert_eq!(leg.gap_ms(), 100);
        assert_eq!(leg.ready_ms(), 100);
    }

    /// A mismatch promoted only after the debounce expires must still keep a
    /// closed but formerly usable leg out of the fidelity pass.
    #[test]
    fn a_repair_promoted_after_close_is_not_erased() {
        let mut leg = leg();
        leg.mark_ready(100);
        leg.repair_required = false;
        leg.close(200);
        leg.update_repair(true, 300, Some(150));
        assert!(
            leg.is_unusable(),
            "a closed leg that becomes repair-required from in-window evidence must stay unready"
        );
    }

    #[test]
    fn a_post_close_repair_event_cannot_invalidate_a_clean_active_window() {
        let mut leg = leg();
        leg.mark_ready(100);
        leg.close(200);
        assert!(!leg.is_unusable());
        leg.update_repair(true, 300, Some(250));
        assert!(
            !leg.is_unusable(),
            "a repair caused only by a post-close event must not retroactively fail the leg"
        );
    }

    /// The same retroactive clipping must apply to repair time.
    #[test]
    fn an_exchange_time_close_clips_banked_repair_time() {
        let mut leg = leg();
        leg.mark_ready(100);
        leg.mark_book_usable(true, true, 250);
        leg.update_repair(true, 250, Some(250));
        leg.mark_book_usable(true, false, 400);
        leg.update_repair(false, 400, Some(400));
        leg.close(300);
        leg.finish(1_000);
        assert_eq!(leg.repair_ms(), 50);
        assert_eq!(
            leg.ready_ms(),
            200,
            "full-depth data is ready while execution repair is separately clipped"
        );
    }
}
