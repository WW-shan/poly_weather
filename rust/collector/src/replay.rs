use crate::book::{BookCache, BookView};
use crate::journal::{EventPayload, JournalOrder, JournalRecord, OrderedJournalReader};
use crate::membership::{MembershipJournal, MembershipReason};
use crate::model::{
    LifecycleEvent, LifecycleState, MarketMetadata, PublicTrade, SettlementEvent, TimestampMs,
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
    summary: ReplaySummary,
}

#[derive(Debug, Clone)]
enum DeferredTerminalEvent {
    Lifecycle(LifecycleEvent),
    Settlement(SettlementEvent),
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
            settlements: Vec::new(),
            markets_by_token: BTreeMap::new(),
            admitted_tokens: std::collections::BTreeSet::new(),
            active_tokens: std::collections::BTreeSet::new(),
            scope_cache: None,
            deferred_terminal_events: BTreeMap::new(),
            summary: ReplaySummary::default(),
        }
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
        self.flush_deferred_terminal_events(record.received_at_ms, record.sequence);

        match &record.payload {
            EventPayload::Membership(epoch) => {
                if self.membership.session_id.is_empty() {
                    self.membership =
                        MembershipJournal::new(record.session_id.clone(), epoch.observed_at_ms);
                }
                let _ = self
                    .membership
                    .append(
                        epoch.observed_at_ms,
                        epoch.source_ts_ms,
                        epoch.source_sha256.clone(),
                        epoch.reason,
                        epoch.markets.clone(),
                    )
                    .map_err(|error| ReplayError::Message(error.to_string()))?;
                for market in &epoch.markets {
                    for leg in &market.outcomes {
                        self.admitted_tokens.insert(leg.token_id.clone());
                        self.active_tokens.insert(leg.token_id.clone());
                    }
                    self.register_market(market, record.shard.unwrap_or(0), record.generation);
                }
            }
            EventPayload::CatalogPoll(_) => {}
            EventPayload::MarketMetadata(market) => {
                // Metadata is not admission. It may enrich an already
                // admitted token or update its tick/min/fee fields, but a
                // metadata-only condition must never create a replayable book.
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
                if !self.condition_is_admitted(&event.condition_id) {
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
                if record.received_at_ms > decision_time {
                    self.summary.future_observed_events += 1;
                    self.deferred_terminal_events.insert(
                        (record.received_at_ms, record.sequence),
                        DeferredTerminalEvent::Lifecycle(event.clone()),
                    );
                    return Ok(());
                }
                self.apply_lifecycle_event(event);
            }
            EventPayload::Settlement(settlement) => {
                if !self.condition_is_admitted(&settlement.condition_id) {
                    self.summary.out_of_scope_events += 1;
                    return Ok(());
                }
                // Same point-in-time guard as lifecycle: an exact settlement
                // observed after the decision time must not be replayed into
                // the past, or inventory would be cleared against prices that
                // were still live.
                if record.received_at_ms > decision_time {
                    self.summary.future_observed_events += 1;
                    self.deferred_terminal_events.insert(
                        (record.received_at_ms, record.sequence),
                        DeferredTerminalEvent::Settlement(settlement.clone()),
                    );
                    return Ok(());
                }
                self.apply_settlement_event(settlement);
            }
            EventPayload::Gap(gap) => {
                if self.in_scope(&gap.token_id, decision_time) {
                    let _ = self.books.invalidate(&gap.token_id, &gap.reason);
                }
                self.summary.gaps += 1;
            }
            EventPayload::Reconnect(_) => {
                self.summary.reconnects += 1;
            }
            EventPayload::RestRepair(_) | EventPayload::ShardRebalance(_) => {}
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

    pub fn summary(&self) -> ReplaySummary {
        let mut summary = self.summary.clone();
        summary.ready_tokens = self.books.stats().ready_tokens;
        summary.touch_mismatches = self.books.stats().touch_mismatches;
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

    /// Apply deferred terminal events whose local observation time is at or
    /// before `now_ms`. Exchange-clock replay can see a close/settlement with
    /// an exchange timestamp earlier than its local receive timestamp; the
    /// event must not affect decisions made before it was observed.
    pub fn finish(&mut self, now_ms: TimestampMs) {
        self.flush_deferred_terminal_events_through(now_ms);
    }

    /// Apply deferred events strictly before the current knowledge point.
    /// Records sharing a receive timestamp are ordered by journal sequence;
    /// the current record itself is not yet visible.
    fn flush_deferred_terminal_events(&mut self, received_at_ms: TimestampMs, sequence: u64) {
        let due: Vec<(TimestampMs, u64)> = self
            .deferred_terminal_events
            .range(..(received_at_ms, sequence))
            .map(|(key, _)| *key)
            .collect();
        self.apply_deferred_keys(due);
    }

    /// Apply every deferred event observed at or before the final knowledge
    /// time. Used only when replay ends.
    fn flush_deferred_terminal_events_through(&mut self, received_at_ms: TimestampMs) {
        let due: Vec<(TimestampMs, u64)> = self
            .deferred_terminal_events
            .range(..=(received_at_ms, u64::MAX))
            .map(|(key, _)| *key)
            .collect();
        self.apply_deferred_keys(due);
    }

    fn apply_deferred_keys(&mut self, due: Vec<(TimestampMs, u64)>) {
        for key in due {
            match self.deferred_terminal_events.remove(&key) {
                Some(DeferredTerminalEvent::Lifecycle(event)) => self.apply_lifecycle_event(&event),
                Some(DeferredTerminalEvent::Settlement(settlement)) => {
                    self.apply_settlement_event(&settlement)
                }
                None => {}
            }
        }
    }

    fn apply_lifecycle_event(&mut self, event: &LifecycleEvent) {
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

    fn apply_settlement_event(&mut self, settlement: &SettlementEvent) {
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
    let order = match clock {
        ReplayClock::Receive => JournalOrder::Receive,
        ReplayClock::Exchange => JournalOrder::Exchange,
    };
    let target_tokens = tokens
        .iter()
        .cloned()
        .collect::<std::collections::BTreeSet<_>>();
    let mut target_conditions = std::collections::BTreeSet::new();
    let reader = OrderedJournalReader::open(path, order, max_buffer)
        .map_err(|error| ReplayError::Message(error.to_string()))?;
    let mut engine = ReplayEngine::new(clock);
    let mut total_records = 0u64;
    let mut last_received_at_ms = 0;
    for item in reader {
        let record = item.map_err(|error| ReplayError::Message(error.to_string()))?;
        total_records += 1;
        last_received_at_ms = last_received_at_ms.max(record.received_at_ms);
        let keep = match &record.payload {
            EventPayload::Membership(epoch) => {
                for market in &epoch.markets {
                    if market
                        .outcomes
                        .iter()
                        .any(|leg| target_tokens.contains(&leg.token_id))
                    {
                        target_conditions.insert(market.condition_id.clone());
                    }
                }
                true
            }
            EventPayload::CatalogPoll(_) => false,
            EventPayload::MarketMetadata(market) => {
                if market
                    .outcomes
                    .iter()
                    .any(|leg| target_tokens.contains(&leg.token_id))
                {
                    target_conditions.insert(market.condition_id.clone());
                    true
                } else {
                    false
                }
            }
            EventPayload::BookSnapshot(snapshot) => target_tokens.contains(&snapshot.token_id),
            EventPayload::BookDelta(delta) => target_tokens.contains(&delta.token_id),
            EventPayload::TickSizeChange(change) => target_tokens.contains(&change.token_id),
            EventPayload::PublicTrade(trade) => target_tokens.contains(&trade.token_id),
            EventPayload::Lifecycle(event) => target_conditions.contains(&event.condition_id),
            EventPayload::Settlement(event) => target_conditions.contains(&event.condition_id),
            EventPayload::Gap(gap) => target_tokens.contains(&gap.token_id),
            EventPayload::Reconnect(_) | EventPayload::RestRepair(_) => true,
            EventPayload::ShardRebalance(_) => false,
            EventPayload::TradeSweep(_) => true,
            EventPayload::Heartbeat(_) => false,
            EventPayload::SessionEnd(_) => true,
        };
        if keep {
            engine.process(&record)?;
        }
    }
    engine.finish(last_received_at_ms);
    engine.flush_pending_mismatches(last_received_at_ms);
    Ok((engine, total_records))
}

pub fn replay_journal_path(
    clock: ReplayClock,
    path: &std::path::Path,
    max_buffer: usize,
) -> Result<ReplayEngine, ReplayError> {
    let order = match clock {
        ReplayClock::Receive => JournalOrder::Receive,
        ReplayClock::Exchange => JournalOrder::Exchange,
    };
    let reader = OrderedJournalReader::open(path, order, max_buffer)
        .map_err(|error| ReplayError::Message(error.to_string()))?;
    let mut engine = ReplayEngine::new(clock);
    let mut last_received_at_ms = 0;
    for item in reader {
        let record = item.map_err(|error| ReplayError::Message(error.to_string()))?;
        last_received_at_ms = last_received_at_ms.max(record.received_at_ms);
        engine.process(&record)?;
    }
    engine.finish(last_received_at_ms);
    engine.flush_pending_mismatches(last_received_at_ms);
    Ok(engine)
}

pub fn replay_records(
    clock: ReplayClock,
    records: &[JournalRecord],
) -> Result<ReplayEngine, ReplayError> {
    let mut engine = ReplayEngine::new(clock);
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
    engine.finish(last_received_at_ms);
    engine.flush_pending_mismatches(last_received_at_ms);
    Ok(engine)
}

#[allow(dead_code)]
fn _membership_reason_marker(_reason: MembershipReason) {}
