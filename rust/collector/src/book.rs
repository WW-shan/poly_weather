use crate::model::{
    BookDelta, BookSnapshot, FeeSchedule, Gap, Level, LevelChange, Side, TickSizeChange,
    TimestampMs,
};
use rust_decimal::Decimal;
use std::collections::{BTreeMap, VecDeque};
use thiserror::Error;

const MAX_CAUSAL_SERVER_REGRESSION_MS: i64 = 1_000;

/// A public `price_change` update can be split across several websocket
/// frames. Each frame carries the final touch, so the intermediate frames
/// legitimately disagree with the reconstructed book for a few milliseconds.
/// The 24h pilot's worst leg resolved 97.7% of its touch mismatches within
/// 500 ms (p99 = 42 ms); promoting only mismatches that persist for 250 ms
/// keeps the real divergence signal without turning every burst into a
/// 240-second `repair_required` window.
const MISMATCH_DEBOUNCE_MS: TimestampMs = 250;

/// A REST `/books` snapshot carries the book's last-update timestamp, which
/// can trail the last websocket delta by a few milliseconds. A full-depth
/// snapshot from the owning shard within this lag is a repair, not stale
/// content; rejecting it left an illiquid book invalidated for hours until a
/// new delta happened to arrive. A snapshot older than this remains stale.
const MAX_REPAIR_TIMESTAMP_LAG_MS: TimestampMs = 500;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BookView {
    pub token_id: String,
    pub shard: u32,
    pub generation: u64,
    pub ready: bool,
    pub repair_required: bool,
    pub version: u64,
    pub bids: Vec<Level>,
    pub asks: Vec<Level>,
    pub best_bid: Option<Decimal>,
    pub best_ask: Option<Decimal>,
    pub exchange_sequence: Option<u64>,
    pub exchange_ts_ms: Option<TimestampMs>,
    pub received_ts_ms: Option<TimestampMs>,
    pub tick_size: Option<Decimal>,
    pub min_order_size: Option<Decimal>,
    pub fee_schedule: Option<FeeSchedule>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ApplyResult {
    pub applied: bool,
    pub gap: Option<Gap>,
    pub reason: Option<String>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct BookStats {
    pub registered_tokens: usize,
    pub ready_tokens: usize,
    pub gaps: u64,
    pub touch_mismatches: u64,
    pub reconnects: u64,
    pub pending_deltas: usize,
    pub stale_updates: u64,
    pub invalid_updates: u64,
    /// Deltas received from a shard that does not own the token's book.
    /// These are duplicate public-feed deliveries, not readiness gaps.
    pub cross_shard_deltas: u64,
    /// Snapshots received from a non-owning shard while the book is ready.
    pub cross_shard_snapshots: u64,
    /// Deltas whose exchange timestamp regressed beyond the causal window.
    /// These require a fresh snapshot before execution, but the existing
    /// full-depth book is still present for data-readiness accounting.
    pub server_time_regressions: u64,
}

#[derive(Debug, Error)]
pub enum BookError {
    #[error("token is not registered: {0}")]
    Unregistered(String),
    #[error("invalid book: {0}")]
    Invalid(String),
    #[error("book has no ready snapshot: {0}")]
    NotReady(String),
}

#[derive(Debug, Clone)]
struct PendingMismatch {
    since_ms: TimestampMs,
}

#[derive(Debug, Clone)]
struct BookState {
    token_id: String,
    shard: u32,
    generation: u64,
    ready: bool,
    repair_required: bool,
    pending_mismatch: Option<PendingMismatch>,
    /// True when the last accepted book state came from a full-depth
    /// snapshot. A delta older than that snapshot is a stale duplicate, not a
    /// live server-time regression: the snapshot already proves the complete
    /// newer state.
    last_update_from_snapshot: bool,
    version: u64,
    bids: BTreeMap<Decimal, Decimal>,
    asks: BTreeMap<Decimal, Decimal>,
    exchange_sequence: Option<u64>,
    exchange_ts_ms: Option<TimestampMs>,
    received_ts_ms: Option<TimestampMs>,
    tick_size: Option<Decimal>,
    min_order_size: Option<Decimal>,
    fee_schedule: Option<FeeSchedule>,
}

impl BookState {
    fn new(
        token_id: String,
        shard: u32,
        generation: u64,
        tick_size: Option<Decimal>,
        min_order_size: Option<Decimal>,
        fee_schedule: Option<FeeSchedule>,
    ) -> Self {
        Self {
            token_id,
            shard,
            generation,
            ready: false,
            repair_required: false,
            pending_mismatch: None,
            last_update_from_snapshot: false,
            version: 0,
            bids: BTreeMap::new(),
            asks: BTreeMap::new(),
            exchange_sequence: None,
            exchange_ts_ms: None,
            received_ts_ms: None,
            tick_size,
            min_order_size,
            fee_schedule,
        }
    }
}

#[derive(Debug, Clone)]
struct PendingDelta {
    delta: BookDelta,
    shard: u32,
    generation: u64,
}

#[derive(Debug, Clone)]
pub struct BookCache {
    pending_limit: usize,
    states: BTreeMap<String, BookState>,
    pending: BTreeMap<String, VecDeque<PendingDelta>>,
    stats: BookStats,
}

impl BookCache {
    pub fn new(pending_limit: usize) -> Self {
        Self {
            pending_limit: pending_limit.max(1),
            states: BTreeMap::new(),
            pending: BTreeMap::new(),
            stats: BookStats::default(),
        }
    }

    pub fn register(
        &mut self,
        token_id: &str,
        shard: u32,
        generation: u64,
        tick_size: Option<Decimal>,
        min_order_size: Option<Decimal>,
        fee_schedule: Option<FeeSchedule>,
    ) {
        let state = self.states.entry(token_id.to_string()).or_insert_with(|| {
            BookState::new(
                token_id.to_string(),
                shard,
                generation,
                tick_size,
                min_order_size,
                fee_schedule.clone(),
            )
        });
        // Registrations are not book authority. MarketMetadata / membership
        // records are journaled with shard=None (mapped to shard 0) and
        // generation 1, so assigning them here can move a live book to shard 0
        // and make every later snapshot and delta from the real owner look
        // cross-shard, freezing the book while it is still reported ready. The
        // same hazard applies while a book is invalidated: lowering a real
        // shard-0 book's generation high-water mark from 5 to 1 would let an
        // old generation-2 snapshot be accepted as fresh. Never lower or move
        // authority from a registration. Only a token that has never received
        // a book event may adopt the registration's shard and generation.
        if state.ready {
            if state.shard == shard {
                state.generation = state.generation.max(generation);
            }
        } else if state.shard == shard {
            state.generation = state.generation.max(generation);
        } else if state.version == 0 && state.exchange_ts_ms.is_none() {
            // Never-seen token: no authority to defend yet.
            state.shard = shard;
            state.generation = generation;
        }
        if tick_size.is_some() {
            state.tick_size = tick_size;
        }
        if min_order_size.is_some() {
            state.min_order_size = min_order_size;
        }
        if fee_schedule.is_some() {
            state.fee_schedule = fee_schedule;
        }
    }

    pub fn apply_snapshot(
        &mut self,
        snapshot: &BookSnapshot,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<ApplyResult, BookError> {
        validate_levels(&snapshot.bids, Side::Buy)?;
        validate_levels(&snapshot.asks, Side::Sell)?;
        let state = self
            .states
            .get_mut(&snapshot.token_id)
            .ok_or_else(|| BookError::Unregistered(snapshot.token_id.clone()))?;

        // The public market feed can deliver the same asset on more than one
        // connection. Once a shard has established a ready book, a snapshot
        // from another shard is a duplicate delivery, not a new authority.
        if state.ready && state.shard != shard {
            self.stats.cross_shard_snapshots += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("cross_shard_snapshot".to_string()),
            });
        }
        // `generation` is a per-shard reconnect counter, so it is only
        // meaningful within one shard. Comparing it across shards wedged a
        // book permanently: after an invalidation the stale owner is retained,
        // and if the real owner is a different shard with an independent
        // (numerically lower) counter, every repair snapshot was rejected here
        // and the token could never become ready again. On the 24h pilot this
        // rejected all 212 repair snapshots for one token and left it unready
        // for 50,280 s while the journal carried continuous data for it.
        //
        // A lower generation from the *owning* shard is still refused: that is
        // a genuinely older reconnect of the same connection. A different
        // shard is a different authority with its own counter, so it skips
        // this check and is judged by the cross-shard and stale-snapshot
        // guards instead.
        if shard == state.shard && generation < state.generation {
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_generation_snapshot".to_string()),
            });
        }
        // A repair must not be older than the state it replaces. Skipping
        // this guard while repair_required was true meant the one case that
        // most needs a fresh snapshot accepted an older one, clearing the
        // repair flag with stale data. Freshness is judged by exchange
        // timestamp (and sequence when present), not generation: generation
        // is a per-shard reconnect counter and is not comparable across
        // shards. An equal timestamp is accepted because a full-depth
        // snapshot replaces the book wholesale and cannot be applied twice
        // like a delta can.
        let provably_newer = match (state.exchange_sequence, snapshot.sequence) {
            (Some(last), Some(next)) => next > last,
            _ => false,
        };
        let timestamp_lag = state.exchange_ts_ms.and_then(|last| {
            (snapshot.exchange_ts_ms < last).then_some(last - snapshot.exchange_ts_ms)
        });
        let small_owner_lag = (!state.ready || state.repair_required)
            && shard == state.shard
            && timestamp_lag.is_some_and(|lag| lag <= MAX_REPAIR_TIMESTAMP_LAG_MS);
        if !provably_newer && !small_owner_lag && timestamp_lag.is_some() {
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_snapshot".to_string()),
            });
        }

        state.shard = shard;
        state.generation = generation;
        state.bids = levels_to_map(&snapshot.bids, Side::Buy)?;
        state.asks = levels_to_map(&snapshot.asks, Side::Sell)?;
        state.exchange_sequence = snapshot.sequence;
        state.exchange_ts_ms = Some(snapshot.exchange_ts_ms);
        state.received_ts_ms = Some(received_ts_ms);
        state.tick_size = snapshot.tick_size.or(state.tick_size);
        state.min_order_size = snapshot.min_order_size.or(state.min_order_size);
        state.ready = true;
        state.repair_required = false;
        state.pending_mismatch = None;
        state.last_update_from_snapshot = true;
        state.version += 1;

        let pending = self.pending.remove(&snapshot.token_id).unwrap_or_default();
        for pending_delta in pending {
            if pending_delta.shard != shard {
                // The snapshot established a different shard as authority.
                // Replaying this queued delta would blend feeds or invalidate
                // the fresh snapshot; count the drop, but do not turn it into
                // a readiness gap.
                self.stats.cross_shard_deltas += 1;
                continue;
            }
            if pending_delta.generation != generation {
                // Same shard, superseded reconnect. The fresh snapshot is
                // newer authority; the old queued delta is stale, not
                // cross-shard.
                self.stats.stale_updates += 1;
                continue;
            }
            let delta = pending_delta.delta;
            let newer_ts = delta.exchange_ts_ms > snapshot.exchange_ts_ms;
            let newer_seq = match (delta.sequence, snapshot.sequence) {
                (Some(delta_seq), Some(snapshot_seq)) => delta_seq > snapshot_seq,
                _ => false,
            };
            if !newer_ts && !newer_seq {
                continue;
            }
            let result = self.apply_delta(
                &delta,
                received_ts_ms,
                pending_delta.shard,
                pending_delta.generation,
            )?;
            if result.gap.is_some() {
                return Ok(result);
            }
        }

        Ok(ApplyResult {
            applied: true,
            gap: None,
            reason: None,
        })
    }

    pub fn apply_delta(
        &mut self,
        delta: &BookDelta,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<ApplyResult, BookError> {
        let state = self
            .states
            .get_mut(&delta.token_id)
            .ok_or_else(|| BookError::Unregistered(delta.token_id.clone()))?;

        // `generation` is a per-shard websocket reconnect counter, so numbers
        // from different shards are independent and are never compared. While
        // a book is ready, only its owning shard may send deltas; a delta from
        // any other shard is a duplicate public-feed delivery and must not
        // take ownership.
        if state.ready && state.shard != shard {
            self.stats.cross_shard_deltas += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("cross_shard_delta".to_string()),
            });
        }

        if generation != state.generation {
            let gap = invalidate_state(
                &mut self.stats,
                state,
                shard,
                generation,
                delta.exchange_ts_ms,
                "generation_change",
                None,
                delta.sequence,
            );
            return Ok(ApplyResult {
                applied: false,
                gap: Some(gap),
                reason: Some("generation_change".to_string()),
            });
        }

        if !state.ready {
            let queue = self.pending.entry(delta.token_id.clone()).or_default();
            if queue.len() >= self.pending_limit {
                queue.pop_front();
                self.stats.invalid_updates += 1;
            }
            queue.push_back(PendingDelta {
                delta: delta.clone(),
                shard,
                generation,
            });
            let gap = Gap {
                token_id: delta.token_id.clone(),
                shard,
                generation,
                reason: "delta_before_snapshot".to_string(),
                exchange_ts_ms: delta.exchange_ts_ms,
                // The book has no snapshot, so there is no expected sequence
                // to report; only the observed one is meaningful.
                expected_sequence: None,
                observed_sequence: delta.sequence,
            };
            self.stats.gaps += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: Some(gap),
                reason: Some("delta_before_snapshot".to_string()),
            });
        }

        if let (Some(seq), Some(last_seq)) = (delta.sequence, state.exchange_sequence) {
            if seq <= last_seq {
                if changes_are_idempotent(state, &delta.changes) {
                    return Ok(ApplyResult {
                        applied: true,
                        gap: None,
                        reason: Some("idempotent_delta".to_string()),
                    });
                }
                self.stats.stale_updates += 1;
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("stale_delta".to_string()),
                });
            }
            if seq > last_seq + 1 {
                // `last_seq + 1` is the first sequence the book needed and did
                // not get; `seq` is the first one it did get. Recording both
                // turns "a gap happened" into "exactly sequences
                // last_seq+1..seq-1 are missing", which is what a replay needs
                // to know whether a fill or an inventory change fell inside
                // the hole.
                let gap = invalidate_state(
                    &mut self.stats,
                    state,
                    shard,
                    generation,
                    delta.exchange_ts_ms,
                    "sequence_gap",
                    Some(last_seq + 1),
                    Some(seq),
                );
                return Ok(ApplyResult {
                    applied: false,
                    gap: Some(gap),
                    reason: Some("sequence_gap".to_string()),
                });
            }
        }

        if let Some(last_ts) = state.exchange_ts_ms {
            if delta.exchange_ts_ms < last_ts {
                if changes_are_idempotent(state, &delta.changes) {
                    return Ok(ApplyResult {
                        applied: true,
                        gap: None,
                        reason: Some("idempotent_delta".to_string()),
                    });
                }
                self.stats.stale_updates += 1;
                if !state.last_update_from_snapshot
                    && last_ts - delta.exchange_ts_ms > MAX_CAUSAL_SERVER_REGRESSION_MS
                {
                    // A live delta that is far older than the last live delta
                    // is an out-of-order feed signal. A full-depth snapshot,
                    // however, is authoritative and may legitimately precede
                    // a late delta by more than the causal window; that delta
                    // is just stale duplicate content.
                    self.stats.server_time_regressions += 1;
                    state.repair_required = true;
                    return Ok(ApplyResult {
                        applied: false,
                        gap: None,
                        reason: Some("server_time_regression".to_string()),
                    });
                }
                return Ok(ApplyResult {
                    applied: false,
                    gap: None,
                    reason: Some("stale_delta".to_string()),
                });
            }
        }

        let (bids, asks) = (&mut state.bids, &mut state.asks);
        apply_changes_to_maps(bids, asks, &delta.changes)?;
        // The exchange uses bid=0 and ask=1 as the explicit empty-side
        // sentinels. A grouped price_change can contain removals that are
        // split across websocket frames, so trust the sentinel and clear the
        // side instead of leaving stale levels behind and creating a false
        // touch mismatch.
        if delta.best_bid == Some(Decimal::ZERO) {
            state.bids.clear();
        }
        if delta.best_ask == Some(Decimal::ONE) {
            state.asks.clear();
        }
        let mismatch = !touch_matches(state, delta.best_bid, delta.best_ask);
        if mismatch {
            // Count every mismatching delta for the diagnostic ratio, but do
            // not promote it to `repair_required` until it has survived the
            // debounce window. A single frame is not proof of divergence.
            self.stats.touch_mismatches += 1;
            if let Some(pending) = &state.pending_mismatch {
                if received_ts_ms.saturating_sub(pending.since_ms) >= MISMATCH_DEBOUNCE_MS {
                    state.repair_required = true;
                }
            } else {
                state.pending_mismatch = Some(PendingMismatch {
                    since_ms: received_ts_ms,
                });
            }
        } else {
            // The reconstructed touch agrees with the exchange again. Any
            // pending transient mismatch is resolved; a promoted repair still
            // requires a fresh full-depth snapshot.
            state.pending_mismatch = None;
        }
        state.exchange_sequence = delta.sequence.or(state.exchange_sequence);
        state.exchange_ts_ms = Some(delta.exchange_ts_ms);
        state.received_ts_ms = Some(received_ts_ms);
        state.last_update_from_snapshot = false;
        state.version += delta.changes.len() as u64;
        Ok(ApplyResult {
            applied: true,
            gap: None,
            reason: if mismatch {
                Some("touch_mismatch".to_string())
            } else {
                state.repair_required.then(|| "touch_mismatch".to_string())
            },
        })
    }

    pub fn apply_tick_size_change(
        &mut self,
        change: &TickSizeChange,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<ApplyResult, BookError> {
        if change.new_tick_size <= Decimal::ZERO || change.new_tick_size > Decimal::ONE {
            return Err(BookError::Invalid(
                "new tick size must be within (0, 1]".to_string(),
            ));
        }
        let state = self
            .states
            .get_mut(&change.token_id)
            .ok_or_else(|| BookError::Unregistered(change.token_id.clone()))?;
        // Tick size is global market metadata, but only the owning shard may
        // advance the book's exchange clock. Applying a non-owning shard's
        // tick change would set `exchange_ts_ms` past deltas the real owner
        // is still delivering, turning genuine owner updates into
        // `stale_delta` drops. The owner receives the same global change, and
        // a repair snapshot carries `tick_size` itself.
        if state.shard != shard {
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("cross_shard_tick_change".to_string()),
            });
        }
        if generation < state.generation
            || state
                .exchange_ts_ms
                .is_some_and(|last| change.exchange_ts_ms < last)
        {
            self.stats.stale_updates += 1;
            return Ok(ApplyResult {
                applied: false,
                gap: None,
                reason: Some("stale_tick_change".to_string()),
            });
        }
        state.tick_size = Some(change.new_tick_size);
        state.exchange_ts_ms = Some(change.exchange_ts_ms);
        state.received_ts_ms = Some(received_ts_ms);
        state.last_update_from_snapshot = false;
        state.version += 1;
        let unaligned_levels = state
            .bids
            .keys()
            .chain(state.asks.keys())
            .any(|price| *price % change.new_tick_size != Decimal::ZERO);
        if unaligned_levels {
            state.repair_required = true;
        }
        Ok(ApplyResult {
            applied: true,
            gap: None,
            reason: unaligned_levels.then(|| "tick_size_unaligned_levels".to_string()),
        })
    }

    /// Promote any touch mismatch that has survived the debounce window.
    ///
    /// Called once at the end of a replay/coverage scan so a mismatch on a
    /// token that never receives another delta cannot remain a silent pending
    /// state forever. A fresh snapshot still clears both the pending flag and
    /// `repair_required`.
    pub fn flush_pending_mismatches(&mut self, now_ms: TimestampMs) {
        for state in self.states.values_mut() {
            if let Some(pending) = &state.pending_mismatch {
                if now_ms.saturating_sub(pending.since_ms) >= MISMATCH_DEBOUNCE_MS {
                    state.repair_required = true;
                }
            }
        }
    }

    pub fn invalidate(&mut self, token_id: &str, reason: &str) -> Result<(), BookError> {
        let state = self
            .states
            .get_mut(token_id)
            .ok_or_else(|| BookError::Unregistered(token_id.to_string()))?;
        let ts = state.exchange_ts_ms.unwrap_or(0);
        let shard = state.shard;
        let generation = state.generation;
        invalidate_state(
            &mut self.stats,
            state,
            shard,
            generation,
            ts,
            reason,
            state.exchange_sequence.map(|seq| seq + 1),
            None,
        );
        Ok(())
    }

    pub fn snapshot(&self, token_id: &str) -> Option<BookView> {
        let state = self.states.get(token_id)?;
        let bids = if state.ready {
            state
                .bids
                .iter()
                .rev()
                .map(|(price, size)| Level {
                    price: *price,
                    size: *size,
                })
                .collect()
        } else {
            Vec::new()
        };
        let asks = if state.ready {
            state
                .asks
                .iter()
                .map(|(price, size)| Level {
                    price: *price,
                    size: *size,
                })
                .collect()
        } else {
            Vec::new()
        };
        Some(BookView {
            token_id: state.token_id.clone(),
            shard: state.shard,
            generation: state.generation,
            ready: state.ready,
            repair_required: state.repair_required,
            version: state.version,
            best_bid: bids.first().map(|level| level.price),
            best_ask: asks.first().map(|level| level.price),
            bids,
            asks,
            exchange_sequence: state.exchange_sequence,
            exchange_ts_ms: state.exchange_ts_ms,
            received_ts_ms: state.received_ts_ms,
            tick_size: state.tick_size,
            min_order_size: state.min_order_size,
            fee_schedule: state.fee_schedule.clone(),
        })
    }

    pub fn is_registered(&self, token_id: &str) -> bool {
        self.states.contains_key(token_id)
    }

    pub fn stats(&self) -> BookStats {
        BookStats {
            registered_tokens: self.states.len(),
            ready_tokens: self.states.values().filter(|state| state.ready).count(),
            pending_deltas: self.pending.values().map(VecDeque::len).sum(),
            ..self.stats
        }
    }
}

fn touch_matches(state: &BookState, best_bid: Option<Decimal>, best_ask: Option<Decimal>) -> bool {
    let bid_ok = match normalize_best_bid(best_bid) {
        Some(expected) => state.bids.keys().next_back().copied() == Some(expected),
        None => !(best_bid == Some(Decimal::ZERO) && !state.bids.is_empty()),
    };
    let ask_ok = match normalize_best_ask(best_ask) {
        Some(expected) => state.asks.keys().next().copied() == Some(expected),
        None => !(best_ask == Some(Decimal::ONE) && !state.asks.is_empty()),
    };
    bid_ok && ask_ok
}

#[allow(clippy::too_many_arguments)]
fn invalidate_state(
    stats: &mut BookStats,
    state: &mut BookState,
    shard: u32,
    generation: u64,
    exchange_ts_ms: TimestampMs,
    reason: &str,
    expected_sequence: Option<u64>,
    observed_sequence: Option<u64>,
) -> Gap {
    state.ready = false;
    state.repair_required = true;
    state.pending_mismatch = None;
    state.last_update_from_snapshot = false;
    state.version += 1;
    stats.gaps += 1;
    Gap {
        token_id: state.token_id.clone(),
        shard,
        generation,
        reason: reason.to_string(),
        exchange_ts_ms,
        expected_sequence,
        observed_sequence,
    }
}

fn levels_to_map(levels: &[Level], side: Side) -> Result<BTreeMap<Decimal, Decimal>, BookError> {
    let mut out = BTreeMap::new();
    for level in levels {
        if level.size.is_zero() {
            continue;
        }
        if out.insert(level.price, level.size).is_some() {
            return Err(BookError::Invalid(format!(
                "duplicate {} price {}",
                side_name(side),
                level.price
            )));
        }
    }
    Ok(out)
}

fn side_name(side: Side) -> &'static str {
    match side {
        Side::Buy => "bid",
        Side::Sell => "ask",
    }
}

fn apply_changes_to_maps(
    bids: &mut BTreeMap<Decimal, Decimal>,
    asks: &mut BTreeMap<Decimal, Decimal>,
    changes: &[LevelChange],
) -> Result<(), BookError> {
    for change in changes {
        if change.price < Decimal::ZERO || change.price > Decimal::ONE {
            return Err(BookError::Invalid(
                "level price must be within [0, 1]".to_string(),
            ));
        }
        if change.size < Decimal::ZERO {
            return Err(BookError::Invalid(
                "level size must be non-negative".to_string(),
            ));
        }
        let side = match change.side {
            Side::Buy => &mut *bids,
            Side::Sell => &mut *asks,
        };
        if change.size.is_zero() {
            side.remove(&change.price);
        } else {
            side.insert(change.price, change.size);
        }
    }
    Ok(())
}

fn normalize_best_bid(value: Option<Decimal>) -> Option<Decimal> {
    value.filter(|price| *price > Decimal::ZERO)
}

fn normalize_best_ask(value: Option<Decimal>) -> Option<Decimal> {
    value.filter(|price| *price < Decimal::ONE)
}

fn changes_are_idempotent(state: &BookState, changes: &[LevelChange]) -> bool {
    if changes.is_empty() {
        return false;
    }
    changes.iter().all(|change| {
        let side = match change.side {
            Side::Buy => &state.bids,
            Side::Sell => &state.asks,
        };
        match side.get(&change.price).copied() {
            Some(current) => current == change.size,
            None => change.size.is_zero(),
        }
    })
}

pub(crate) fn validate_levels(levels: &[Level], side: Side) -> Result<(), BookError> {
    let mut seen = std::collections::BTreeSet::new();
    for level in levels {
        if level.price < Decimal::ZERO || level.price > Decimal::ONE {
            return Err(BookError::Invalid(
                "level price must be within [0, 1]".to_string(),
            ));
        }
        if level.size < Decimal::ZERO {
            return Err(BookError::Invalid(
                "level size must be non-negative".to_string(),
            ));
        }
        if !seen.insert(level.price) {
            return Err(BookError::Invalid(format!(
                "duplicate {} price {}",
                side_name(side),
                level.price
            )));
        }
    }
    Ok(())
}
