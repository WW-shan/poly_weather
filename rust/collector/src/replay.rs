use crate::book::{BookCache, BookStats, BookView};
use crate::journal::{EventPayload, JournalOrder, JournalRecord, OrderedJournalReader};
use crate::membership::{MembershipJournal, MembershipReason};
use crate::model::{
    LifecycleEvent, LifecycleState, MarketMetadata, PublicTrade, SettlementEvent, TimestampMs,
    EXACT_PUBLIC_SETTLEMENT_SOURCE,
};
use std::collections::{BTreeMap, HashSet};
use thiserror::Error;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReplayClock {
    Receive,
    Exchange,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ReplaySummary {
    pub records: u64,
    pub out_of_scope_events: u64,
    pub duplicate_public_trades: u64,
    /// Lifecycle/settlement records whose exchange timestamp preceded their
    /// local observation time. They are deferred until their knowledge time;
    /// non-zero means the exchange-clock replay had to delay a terminal event
    /// rather than applying it retroactively.
    pub future_observed_events: u64,
    pub gaps: u64,
    pub touch_mismatches: u64,
    pub reconnects: u64,
    pub ready_tokens: usize,
    /// Causal shard reassignment records retained by the replay. They do not
    /// mutate book state, but their presence proves a target-leg replay kept
    /// the handoff evidence instead of filtering it away.
    pub shard_rebalances: u64,
    pub last_shard_rebalance_observed_at_ms: Option<TimestampMs>,
    pub last_received_at_ms: Option<TimestampMs>,
}

#[derive(Debug, Clone)]
pub struct ReplayEngine {
    clock: ReplayClock,
    membership: MembershipJournal,
    books: BookCache,
    trades: Vec<PublicTrade>,
    /// Canonical identities (payload + trade id) that have already been seen.
    public_trade_keys: HashSet<String>,
    /// Highest occurrence ordinal journaled per ambiguous payload tuple. The
    /// writer assigns ordinals within one sweep, so the reader must reset its
    /// per-sweep counters at each `TradeSweep` summary and suppress ordinals
    /// below this high-water mark. A payload-only seen-set would collapse two
    /// genuinely distinct fills.
    ambiguous_high_water: BTreeMap<String, u64>,
    sweep_occurrences: BTreeMap<String, u64>,
    lifecycle: BTreeMap<String, LifecycleEvent>,
    /// Latest accepted exchange-time transition and terminal state per
    /// condition. Receive-order journals can contain a stale catalog Active
    /// after a real close; that record must not reopen replay scope.
    lifecycle_knowledge: BTreeMap<String, LifecycleKnowledge>,
    settlements: Vec<SettlementEvent>,
    markets_by_token: BTreeMap<String, MarketMetadata>,
    /// Tokens admitted by append-only Membership. Metadata, lifecycle, and
    /// settlement records may never create or act on a token outside this set.
    admitted_tokens: std::collections::BTreeSet<String>,
    active_tokens: std::collections::BTreeSet<String>,
    scope_cache: Option<(TimestampMs, std::collections::BTreeSet<String>)>,
    /// Terminal observations encountered before their local knowledge time in
    /// the exchange-clock order. Keys preserve receive time and journal order;
    /// entries are applied when replay reaches that receive time.
    deferred_terminal_events: BTreeMap<(TimestampMs, u64), DeferredTerminalEvent>,
    shard_rebalances: u64,
    last_shard_rebalance_observed_at_ms: Option<TimestampMs>,
    summary: ReplaySummary,
}

#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct LifecycleKnowledge {
    latest_exchange_ts_ms: Option<TimestampMs>,
    terminal_at_ms: Option<TimestampMs>,
    settled: bool,
}

impl LifecycleKnowledge {
    pub(crate) fn observe_lifecycle(&mut self, event: &LifecycleEvent) -> bool {
        if self
            .latest_exchange_ts_ms
            .is_some_and(|latest| event.exchange_ts_ms < latest)
        {
            return false;
        }
        if event.state == LifecycleState::Active {
            if self.settled
                || self
                    .terminal_at_ms
                    .is_some_and(|terminal| event.exchange_ts_ms <= terminal)
            {
                return false;
            }
            self.latest_exchange_ts_ms = Some(event.exchange_ts_ms);
            return true;
        }
        self.latest_exchange_ts_ms = Some(event.exchange_ts_ms);
        self.terminal_at_ms = Some(
            self.terminal_at_ms
                .map_or(event.exchange_ts_ms, |terminal| {
                    terminal.max(event.exchange_ts_ms)
                }),
        );
        true
    }

    pub(crate) fn observe_settlement(&mut self, resolved_at_ms: TimestampMs) {
        self.latest_exchange_ts_ms = Some(
            self.latest_exchange_ts_ms
                .map_or(resolved_at_ms, |latest| latest.max(resolved_at_ms)),
        );
        self.terminal_at_ms = Some(
            self.terminal_at_ms
                .map_or(resolved_at_ms, |terminal| terminal.max(resolved_at_ms)),
        );
        self.settled = true;
    }
}

#[derive(Debug, Clone)]
enum DeferredTerminalEvent {
    Lifecycle(LifecycleEvent),
    Settlement(SettlementEvent),
}

impl DeferredTerminalEvent {
    fn condition_id(&self) -> &str {
        match self {
            Self::Lifecycle(event) => &event.condition_id,
            Self::Settlement(event) => &event.condition_id,
        }
    }
}

#[derive(Debug, Error)]
pub enum ReplayError {
    #[error("replay error: {0}")]
    Message(String),
}

impl ReplayEngine {
    pub fn new(clock: ReplayClock) -> Self {
        Self {
            clock,
            membership: MembershipJournal::new(String::new(), 0),
            books: BookCache::new(10_000),
            trades: Vec::new(),
            public_trade_keys: HashSet::new(),
            ambiguous_high_water: BTreeMap::new(),
            sweep_occurrences: BTreeMap::new(),
            lifecycle: BTreeMap::new(),
            lifecycle_knowledge: BTreeMap::new(),
            settlements: Vec::new(),
            markets_by_token: BTreeMap::new(),
            admitted_tokens: std::collections::BTreeSet::new(),
            active_tokens: std::collections::BTreeSet::new(),
            scope_cache: None,
            deferred_terminal_events: BTreeMap::new(),
            shard_rebalances: 0,
            last_shard_rebalance_observed_at_ms: None,
            summary: ReplaySummary::default(),
        }
    }

    /// Apply the same continuity requirement as the coverage scanner and
    /// execution simulator. With this enabled, an unverified or mismatching
    /// public hash/BBO book is exposed as repair-required rather than looking
    /// replay-ready.
    pub fn set_require_hash_verification(&mut self, required: bool) {
        self.books.set_require_hash_verification(required);
    }

    pub fn process(&mut self, record: &JournalRecord) -> Result<(), ReplayError> {
        self.summary.records += 1;
        self.summary.last_received_at_ms = Some(
            self.summary
                .last_received_at_ms
                .map_or(record.received_at_ms, |last| {
                    last.max(record.received_at_ms)
                }),
        );
        let decision_time = match self.clock {
            ReplayClock::Receive => record.received_at_ms,
            ReplayClock::Exchange => record.exchange_ts_ms,
        };
        // Deferred terminal events are keyed by local receive time and
        // journal sequence, so they must be flushed against the current
        // record's *knowledge* coordinates, not against an exchange decision
        // time. Otherwise a close observed later in receive order could be
        // applied before an earlier record that happens to have a higher
        // exchange timestamp.
        self.flush_deferred_terminal_events(record.received_at_ms, record.sequence)?;

        match &record.payload {
            EventPayload::Membership(epoch) => {
                if epoch.observed_at_ms > record.received_at_ms {
                    return Err(ReplayError::Message(format!(
                        "membership observation {} exceeds local receipt {} for session {}",
                        epoch.observed_at_ms, record.received_at_ms, record.session_id
                    )));
                }
                if self.membership.session_id.is_empty() {
                    self.membership =
                        MembershipJournal::new(record.session_id.clone(), epoch.observed_at_ms);
                }
                self.membership
                    .apply_epoch(epoch)
                    .map_err(|error| ReplayError::Message(error.to_string()))?;
                for market in &epoch.markets {
                    for leg in &market.outcomes {
                        self.admitted_tokens.insert(leg.token_id.clone());
                        self.active_tokens.insert(leg.token_id.clone());
                    }
                    self.register_market(market, record.shard.unwrap_or(0), record.generation);
                }
                self.scope_cache = None;
                // A terminal record can sort before the membership record that
                // admits its condition under exchange-clock replay. Retry due
                // deferrals now that this epoch has made the condition visible;
                // otherwise a later book event would incorrectly precede it.
                self.flush_deferred_terminal_events(record.received_at_ms, record.sequence)?;
            }
            EventPayload::CatalogPoll(_) => {}
            EventPayload::MarketMetadata(market) => {
                // Metadata is not admission. It may enrich an already
                // admitted token or update its tick/min/fee fields, but a
                // metadata-only condition must never create a replayable book.
                market.validate().map_err(|error| {
                    ReplayError::Message(format!(
                        "invalid market metadata for {}: {error}",
                        market.condition_id
                    ))
                })?;
                self.register_market(market, record.shard.unwrap_or(0), record.generation);
            }
            EventPayload::BookSnapshot(snapshot) => {
                if !self.in_scope(&snapshot.token_id, decision_time) {
                    self.summary.out_of_scope_events += 1;
                    return Ok(());
                }
                self.ensure_registered(&snapshot.token_id, record);
                let result = self
                    .books
                    .apply_snapshot(
                        snapshot,
                        record.received_at_ms,
                        record.shard.unwrap_or(0),
                        record.generation,
                    )
                    .map_err(|error| ReplayError::Message(error.to_string()))?;
                if result.gap.is_some() {
                    self.summary.gaps += 1;
                }
            }
            EventPayload::BookDelta(delta) => {
                if !self.in_scope(&delta.token_id, decision_time) {
                    self.summary.out_of_scope_events += 1;
                    return Ok(());
                }
                self.ensure_registered(&delta.token_id, record);
                let result = self
                    .books
                    .apply_delta(
                        delta,
                        record.received_at_ms,
                        record.shard.unwrap_or(0),
                        record.generation,
                    )
                    .map_err(|error| ReplayError::Message(error.to_string()))?;
                if result.gap.is_some() {
                    self.summary.gaps += 1;
                }
            }
            EventPayload::TickSizeChange(change) => {
                if self.in_scope(&change.token_id, decision_time) {
                    self.books
                        .apply_tick_size_change(
                            change,
                            record.received_at_ms,
                            record.shard.unwrap_or(0),
                            record.generation,
                        )
                        .map_err(|error| ReplayError::Message(error.to_string()))?;
                } else {
                    self.summary.out_of_scope_events += 1;
                }
            }
            EventPayload::PublicTrade(trade) => {
                if trade.exchange_ts_ms > record.received_at_ms {
                    return Err(ReplayError::Message(format!(
                        "public trade timestamp {} exceeds local receipt {} for {}",
                        trade.exchange_ts_ms, record.received_at_ms, trade.token_id
                    )));
                }
                self.books
                    .set_last_trade_price(&trade.token_id, trade.price, trade.exchange_ts_ms);
                if trade.source != crate::model::PublicTradeSource::DataApi {
                    return Ok(());
                }
                if !self.in_scope(&trade.token_id, decision_time) {
                    self.summary.out_of_scope_events += 1;
                    return Ok(());
                }
                // Public trades are much rarer than book deltas in this journal
                // (about 106k trades versus 230M deltas), so one identity string
                // per accepted trade bounds this set at roughly 20 MB. If trade
                // volume grows to tens of millions, replace it with a Bloom or
                // sharded deduplication structure.
                if trade.trade_id.is_some() {
                    if !self
                        .public_trade_keys
                        .insert(crate::model::trade_identity_key(trade))
                    {
                        self.summary.duplicate_public_trades += 1;
                        return Ok(());
                    }
                } else {
                    let payload = crate::model::trade_payload_key(trade);
                    let occurrence_index = {
                        let next = self.sweep_occurrences.entry(payload.clone()).or_insert(0);
                        let index = *next;
                        *next = next.saturating_add(1);
                        index
                    };
                    let high_water = self.ambiguous_high_water.entry(payload).or_insert(0);
                    if occurrence_index < *high_water {
                        self.summary.duplicate_public_trades += 1;
                        return Ok(());
                    }
                    *high_water = occurrence_index.saturating_add(1);
                }
                self.trades.push(trade.clone());
            }
            EventPayload::Lifecycle(event) => {
                if event.exchange_ts_ms > record.received_at_ms {
                    return Err(ReplayError::Message(format!(
                        "future lifecycle timestamp {} exceeds local receipt {} for condition {}",
                        event.exchange_ts_ms, record.received_at_ms, event.condition_id
                    )));
                }
                let admitted = self.condition_is_admitted(&event.condition_id);
                let future_observed = record.received_at_ms > decision_time;
                if self.clock == ReplayClock::Exchange && future_observed {
                    self.summary.future_observed_events += 1;
                    self.deferred_terminal_events.insert(
                        (record.received_at_ms, record.sequence),
                        DeferredTerminalEvent::Lifecycle(event.clone()),
                    );
                    return Ok(());
                }
                if !admitted {
                    self.summary.out_of_scope_events += 1;
                    return Ok(());
                }
                // Point-in-time guard. A lifecycle close is journalled with the
                // market's historical `closedTime` as `exchange_ts_ms` and the
                // moment the collector actually observed it as `received_at_ms`.
                // Under `--clock exchange` the replay sorts by `exchange_ts_ms`,
                // so without this guard a close observed hours late would be
                // applied at a decision time long before it was knowable, and
                // would invalidate books that were genuinely tradable then.
                // An observation may only affect decisions taken at or after it
                // was received.
                self.apply_lifecycle_event(event);
            }
            EventPayload::Settlement(settlement) => {
                if settlement.resolved_at_ms > record.received_at_ms {
                    return Err(ReplayError::Message(format!(
                        "future settlement timestamp {} exceeds local receipt {} for condition {}",
                        settlement.resolved_at_ms, record.received_at_ms, settlement.condition_id
                    )));
                }
                let admitted = self.condition_is_admitted(&settlement.condition_id);
                let future_observed = record.received_at_ms > decision_time;
                if self.clock == ReplayClock::Exchange && future_observed {
                    self.summary.future_observed_events += 1;
                    self.deferred_terminal_events.insert(
                        (record.received_at_ms, record.sequence),
                        DeferredTerminalEvent::Settlement(settlement.clone()),
                    );
                    return Ok(());
                }
                if !admitted {
                    self.summary.out_of_scope_events += 1;
                    return Ok(());
                }
                // Same point-in-time guard as lifecycle: an exact settlement
                // observed after the decision time must not be replayed into
                // the past, or inventory would be cleared against prices that
                // were still live.
                self.apply_settlement_event(settlement)?;
            }
            EventPayload::Gap(gap) => {
                if self.in_scope(&gap.token_id, decision_time) {
                    let _ = self.books.invalidate_gap(gap);
                }
                self.summary.gaps += 1;
            }
            EventPayload::Reconnect(_) => {
                self.summary.reconnects += 1;
            }
            EventPayload::RestRepair(_) => {}
            EventPayload::ShardRebalance(rebalance) => {
                self.shard_rebalances = self.shard_rebalances.saturating_add(1);
                self.last_shard_rebalance_observed_at_ms = Some(rebalance.observed_at_ms);
            }
            EventPayload::TradeSweep(_) => {
                // Trades are appended before the pass summary; the summary
                // closes one writer pass and ordinals restart for the next.
                self.sweep_occurrences.clear();
            }
            EventPayload::Heartbeat(_) => {}
            EventPayload::SessionEnd(_) => {}
        }
        Ok(())
    }

    pub fn snapshot(&self, token_id: &str) -> Option<BookView> {
        self.books.snapshot(token_id).filter(|view| view.ready)
    }

    /// Promote touch mismatches that survived the debounce window before the
    /// final snapshot is read. Without this a token whose last delta was a
    /// mismatch would remain a silent pending state.
    pub fn flush_pending_mismatches(&mut self, now_ms: TimestampMs) {
        let _ = self.books.flush_pending_mismatches(now_ms);
    }

    pub fn execution_ready_tokens(&self) -> usize {
        self.books.execution_ready_tokens()
    }

    /// Book-level continuity counters for an evidence report. Coverage uses
    /// its own streaming equivalent; replay needs these counters so a
    /// final-state snapshot cannot hide an earlier unverified/mismatching
    /// interval.
    pub fn book_stats(&self) -> BookStats {
        self.books.stats()
    }

    pub fn summary(&self) -> ReplaySummary {
        let mut summary = self.summary.clone();
        summary.ready_tokens = self.books.stats().ready_tokens;
        summary.touch_mismatches = self.books.stats().touch_mismatches;
        summary.shard_rebalances = self.shard_rebalances;
        summary.last_shard_rebalance_observed_at_ms = self.last_shard_rebalance_observed_at_ms;
        summary
    }

    pub fn trades(&self) -> &[PublicTrade] {
        &self.trades
    }

    pub fn settlements(&self) -> &[SettlementEvent] {
        &self.settlements
    }

    pub fn lifecycle(&self) -> &BTreeMap<String, LifecycleEvent> {
        &self.lifecycle
    }

    pub fn membership(&self) -> &MembershipJournal {
        &self.membership
    }

    pub fn shard_rebalances(&self) -> u64 {
        self.shard_rebalances
    }

    pub fn last_shard_rebalance_observed_at_ms(&self) -> Option<TimestampMs> {
        self.last_shard_rebalance_observed_at_ms
    }

    /// Apply deferred terminal events whose local observation time is at or
    /// before `now_ms`. Exchange-clock replay can see a close/settlement with
    /// an exchange timestamp earlier than its local receive timestamp; the
    /// event must not affect decisions made before it was observed.
    pub fn finish(&mut self, now_ms: TimestampMs) -> Result<(), ReplayError> {
        self.finalize_deferred_terminal_events(now_ms)
    }

    /// Apply deferred events strictly before the current knowledge point.
    /// Records sharing a receive timestamp are ordered by journal sequence;
    /// the current record itself is not yet visible.
    fn flush_deferred_terminal_events(
        &mut self,
        received_at_ms: TimestampMs,
        sequence: u64,
    ) -> Result<(), ReplayError> {
        let due: Vec<(TimestampMs, u64)> = self
            .deferred_terminal_events
            .range(..(received_at_ms, sequence))
            .map(|(key, _)| *key)
            .collect();
        self.apply_deferred_keys(due)
    }

    /// Resolve every deferred event observed at or before the final knowledge
    /// time. Events whose condition was never admitted remain out of scope and
    /// are counted here rather than being silently lost.
    fn finalize_deferred_terminal_events(
        &mut self,
        received_at_ms: TimestampMs,
    ) -> Result<(), ReplayError> {
        let due: Vec<(TimestampMs, u64)> = self
            .deferred_terminal_events
            .range(..=(received_at_ms, u64::MAX))
            .map(|(key, _)| *key)
            .collect();
        for key in due {
            let Some(event) = self.deferred_terminal_events.remove(&key) else {
                continue;
            };
            if self.condition_is_admitted(event.condition_id()) {
                self.apply_deferred_terminal_event(event)?;
            } else {
                self.summary.out_of_scope_events += 1;
            }
        }
        Ok(())
    }

    fn apply_deferred_keys(&mut self, due: Vec<(TimestampMs, u64)>) -> Result<(), ReplayError> {
        for key in due {
            let Some(event) = self.deferred_terminal_events.remove(&key) else {
                continue;
            };
            if self.condition_is_admitted(event.condition_id()) {
                self.apply_deferred_terminal_event(event)?;
            } else {
                // Keep the evidence pending. A later membership epoch can
                // still admit this condition at the same or a later knowledge
                // point; `finish()` counts it out of scope if none does.
                self.deferred_terminal_events.insert(key, event);
            }
        }
        Ok(())
    }

    fn apply_deferred_terminal_event(
        &mut self,
        event: DeferredTerminalEvent,
    ) -> Result<(), ReplayError> {
        match event {
            DeferredTerminalEvent::Lifecycle(event) => {
                self.apply_lifecycle_event(&event);
                Ok(())
            }
            DeferredTerminalEvent::Settlement(settlement) => {
                self.apply_settlement_event(&settlement)
            }
        }
    }

    fn apply_lifecycle_event(&mut self, event: &LifecycleEvent) {
        let accepted = self
            .lifecycle_knowledge
            .entry(event.condition_id.clone())
            .or_default()
            .observe_lifecycle(event);
        if !accepted {
            return;
        }
        self.lifecycle
            .insert(event.condition_id.clone(), event.clone());
        if event.state == LifecycleState::Active {
            // A lifecycle can reopen a previously inactive condition. Only
            // membership-admitted tokens may re-enter replay scope.
            let tokens = self
                .markets_by_token
                .iter()
                .filter(|(token, market)| {
                    market.condition_id == event.condition_id
                        && self.admitted_tokens.contains(*token)
                })
                .map(|(token, _)| token.clone())
                .collect::<Vec<_>>();
            for token in tokens {
                self.active_tokens.insert(token);
            }
            self.scope_cache = None;
            return;
        }
        if matches!(
            event.state,
            LifecycleState::Closed | LifecycleState::Inactive | LifecycleState::Resolved
        ) {
            let tokens = self
                .markets_by_token
                .iter()
                .filter(|(_, market)| market.condition_id == event.condition_id)
                .map(|(token, _)| token.clone())
                .collect::<Vec<_>>();
            for token in tokens {
                let _ = self.books.invalidate(&token, "lifecycle_closed");
                self.active_tokens.remove(&token);
            }
            // A terminal transition invalidates any membership scope cached
            // for the exchange clock at the same timestamp.
            self.scope_cache = None;
        }
    }

    fn apply_settlement_event(&mut self, settlement: &SettlementEvent) -> Result<(), ReplayError> {
        if settlement.source != EXACT_PUBLIC_SETTLEMENT_SOURCE {
            return Err(ReplayError::Message(format!(
                "settlement requires exact public source {EXACT_PUBLIC_SETTLEMENT_SOURCE}; got {}",
                settlement.source
            )));
        }
        let winner_is_outcome = self
            .markets_by_token
            .get(&settlement.winning_token_id)
            .is_some_and(|market| market.condition_id == settlement.condition_id)
            && self.admitted_tokens.contains(&settlement.winning_token_id);
        if !winner_is_outcome {
            return Err(ReplayError::Message(format!(
                "settlement winner {} is not an admitted outcome of condition {}",
                settlement.winning_token_id, settlement.condition_id
            )));
        }
        self.lifecycle_knowledge
            .entry(settlement.condition_id.clone())
            .or_default()
            .observe_settlement(settlement.resolved_at_ms);
        self.settlements.push(settlement.clone());
        // An exact settlement is terminal: the condition's legs stop being
        // tradable and leave replay scope, exactly as they do on a lifecycle
        // close. Without this a settled condition keeps replaying
        // post-settlement book traffic as if it were actionable, and a
        // strategy built on that replay would size inventory against a market
        // that had already resolved.
        let tokens = self
            .markets_by_token
            .iter()
            .filter(|(_, market)| market.condition_id == settlement.condition_id)
            .map(|(token, _)| token.clone())
            .collect::<Vec<_>>();
        for token in tokens {
            let _ = self.books.invalidate(&token, "settlement");
            self.active_tokens.remove(&token);
        }
        self.scope_cache = None;
        Ok(())
    }

    fn register_market(&mut self, market: &MarketMetadata, shard: u32, generation: u64) {
        for leg in &market.outcomes {
            if !self.admitted_tokens.contains(&leg.token_id) {
                continue;
            }
            self.markets_by_token
                .insert(leg.token_id.clone(), market.clone());
            self.books.register(
                &leg.token_id,
                shard,
                generation,
                market.tick_size,
                market.min_order_size,
                market.fee_schedule.clone(),
            );
            self.books
                .set_market_context(&leg.token_id, &market.condition_id, market.neg_risk);
        }
    }

    fn condition_is_admitted(&self, condition_id: &str) -> bool {
        self.markets_by_token.iter().any(|(token, market)| {
            market.condition_id == condition_id && self.admitted_tokens.contains(token)
        })
    }

    fn ensure_registered(&mut self, token_id: &str, record: &JournalRecord) {
        if self.books.is_registered(token_id) {
            return;
        }
        if let Some(market) = self.markets_by_token.get(token_id).cloned() {
            self.register_market(&market, record.shard.unwrap_or(0), record.generation);
        }
    }

    fn in_scope(&mut self, token_id: &str, at_ms: TimestampMs) -> bool {
        match self.clock {
            ReplayClock::Receive => self.active_tokens.contains(token_id),
            ReplayClock::Exchange => {
                if self
                    .scope_cache
                    .as_ref()
                    .is_none_or(|(cached_at, _)| *cached_at != at_ms)
                {
                    let mut tokens = self.membership.tokens_at(at_ms);
                    tokens.retain(|token| self.active_tokens.contains(token));
                    self.scope_cache = Some((
                        at_ms,
                        tokens
                            .into_iter()
                            .collect::<std::collections::BTreeSet<_>>(),
                    ));
                }
                self.scope_cache
                    .as_ref()
                    .is_some_and(|(_, tokens)| tokens.contains(token_id))
            }
        }
    }
}

pub fn replay_journal_path_for_tokens(
    clock: ReplayClock,
    path: &std::path::Path,
    tokens: &[String],
    max_buffer: usize,
) -> Result<(ReplayEngine, u64), ReplayError> {
    replay_journal_path_for_tokens_with_hash_verification(clock, path, tokens, max_buffer, false)
}

pub fn replay_journal_path_for_tokens_with_hash_verification(
    clock: ReplayClock,
    path: &std::path::Path,
    tokens: &[String],
    max_buffer: usize,
    require_hash_verification: bool,
) -> Result<(ReplayEngine, u64), ReplayError> {
    let order = match clock {
        ReplayClock::Receive => JournalOrder::Receive,
        ReplayClock::Exchange => JournalOrder::Exchange,
    };
    let target_tokens = tokens
        .iter()
        .cloned()
        .collect::<std::collections::BTreeSet<_>>();
    let reader = OrderedJournalReader::open(path, order, max_buffer)
        .map_err(|error| ReplayError::Message(error.to_string()))?;
    let mut engine = ReplayEngine::new(clock);
    engine.set_require_hash_verification(require_hash_verification);
    let mut total_records = 0u64;
    let mut last_received_at_ms = 0;
    for item in reader {
        let record = item.map_err(|error| ReplayError::Message(error.to_string()))?;
        total_records += 1;
        last_received_at_ms = last_received_at_ms.max(record.received_at_ms);
        let keep = match &record.payload {
            EventPayload::Membership(_) => true,
            EventPayload::CatalogPoll(_) => false,
            EventPayload::MarketMetadata(market) => market
                .outcomes
                .iter()
                .any(|leg| target_tokens.contains(&leg.token_id)),
            EventPayload::BookSnapshot(snapshot) => target_tokens.contains(&snapshot.token_id),
            EventPayload::BookDelta(delta) => target_tokens.contains(&delta.token_id),
            EventPayload::TickSizeChange(change) => target_tokens.contains(&change.token_id),
            EventPayload::PublicTrade(trade) => target_tokens.contains(&trade.token_id),
            // Terminal records are rare. Retain all of them in a scoped replay:
            // a terminal can sort before the membership/metadata record that
            // would establish its condition, and the engine alone can decide
            // whether it is admissible at the relevant knowledge time.
            EventPayload::Lifecycle(_) | EventPayload::Settlement(_) => true,
            EventPayload::Gap(gap) => target_tokens.contains(&gap.token_id),
            EventPayload::Reconnect(_) | EventPayload::RestRepair(_) => true,
            // A scoped replay must retain the causal reassignment evidence
            // even though the engine itself does not mutate book state for
            // this record. Dropping it would make a target-leg replay unable
            // to explain why a token moved between shards.
            EventPayload::ShardRebalance(_) => true,
            EventPayload::TradeSweep(_) => true,
            EventPayload::Heartbeat(_) => false,
            EventPayload::SessionEnd(_) => true,
        };
        if keep {
            engine.process(&record)?;
        }
    }
    engine.finish(last_received_at_ms)?;
    engine.flush_pending_mismatches(last_received_at_ms);
    Ok((engine, total_records))
}

pub fn replay_journal_path(
    clock: ReplayClock,
    path: &std::path::Path,
    max_buffer: usize,
) -> Result<ReplayEngine, ReplayError> {
    replay_journal_path_with_hash_verification(clock, path, max_buffer, false)
}

pub fn replay_journal_path_with_hash_verification(
    clock: ReplayClock,
    path: &std::path::Path,
    max_buffer: usize,
    require_hash_verification: bool,
) -> Result<ReplayEngine, ReplayError> {
    let order = match clock {
        ReplayClock::Receive => JournalOrder::Receive,
        ReplayClock::Exchange => JournalOrder::Exchange,
    };
    let reader = OrderedJournalReader::open(path, order, max_buffer)
        .map_err(|error| ReplayError::Message(error.to_string()))?;
    let mut engine = ReplayEngine::new(clock);
    engine.set_require_hash_verification(require_hash_verification);
    let mut last_received_at_ms = 0;
    for item in reader {
        let record = item.map_err(|error| ReplayError::Message(error.to_string()))?;
        last_received_at_ms = last_received_at_ms.max(record.received_at_ms);
        engine.process(&record)?;
    }
    engine.finish(last_received_at_ms)?;
    engine.flush_pending_mismatches(last_received_at_ms);
    Ok(engine)
}

pub fn replay_records(
    clock: ReplayClock,
    records: &[JournalRecord],
) -> Result<ReplayEngine, ReplayError> {
    replay_records_with_hash_verification(clock, records, false)
}

pub fn replay_records_with_hash_verification(
    clock: ReplayClock,
    records: &[JournalRecord],
    require_hash_verification: bool,
) -> Result<ReplayEngine, ReplayError> {
    let mut engine = ReplayEngine::new(clock);
    engine.set_require_hash_verification(require_hash_verification);
    let mut ordered = records.to_vec();
    ordered.sort_by_key(|record| {
        (
            match clock {
                ReplayClock::Receive => record.received_at_ms,
                ReplayClock::Exchange => record.exchange_ts_ms,
            },
            record.sequence,
        )
    });
    let mut last_received_at_ms = 0;
    for record in &ordered {
        last_received_at_ms = last_received_at_ms.max(record.received_at_ms);
        engine.process(record)?;
    }
    engine.finish(last_received_at_ms)?;
    engine.flush_pending_mismatches(last_received_at_ms);
    Ok(engine)
}

#[allow(dead_code)]
fn _membership_reason_marker(_reason: MembershipReason) {}
