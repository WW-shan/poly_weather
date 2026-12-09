use crate::book::{BookCache, ContinuityPolicy};
use crate::journal::{
    EventPayload, JournalError, JournalOrder, JournalRecord, OrderedJournalReader,
};
use crate::membership::MembershipJournal;
use crate::model::{
    BookSnapshot, FeeSchedule, Gap, LifecycleState, MarketMetadata, PublicTrade, SettlementEvent,
    Side, TickSizeChange, TimestampMs, EXACT_PUBLIC_SETTLEMENT_SOURCE,
};
use crate::replay::LifecycleKnowledge;
use rust_decimal::{Decimal, RoundingStrategy};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashSet};
use thiserror::Error;

pub const PUBLIC_L2_TOUCH_CONSERVATIVE_V1: &str = "public_l2_touch_conservative_v1";

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum QueueModel {
    PublicL2TouchConservative { participation: Decimal },
}

impl QueueModel {
    pub fn public_l2_touch_conservative(participation: Decimal) -> Self {
        Self::PublicL2TouchConservative { participation }
    }

    pub fn from_name(name: &str, participation: Decimal) -> Option<Self> {
        (name == PUBLIC_L2_TOUCH_CONSERVATIVE_V1)
            .then_some(Self::PublicL2TouchConservative { participation })
    }

    pub fn name(&self) -> &'static str {
        match self {
            Self::PublicL2TouchConservative { .. } => PUBLIC_L2_TOUCH_CONSERVATIVE_V1,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OrderIntent {
    pub order_id: String,
    pub condition_id: String,
    pub token_id: String,
    pub side: Side,
    pub price: Decimal,
    pub size: Decimal,
    pub created_at_ms: TimestampMs,
    pub latency_ms: u64,
    pub cancel_at_ms: Option<TimestampMs>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Fill {
    pub order_id: String,
    pub token_id: String,
    pub side: Side,
    pub price: Decimal,
    pub size: Decimal,
    pub exchange_ts_ms: TimestampMs,
    pub received_ts_ms: TimestampMs,
    pub queue_ahead_consumed: Decimal,
    pub fee: Decimal,
    pub own_fill_exact: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct OpenOrder {
    pub order_id: String,
    pub condition_id: String,
    pub token_id: String,
    pub side: Side,
    pub price: Decimal,
    pub remaining: Decimal,
    pub queue_ahead: Decimal,
    pub created_at_ms: TimestampMs,
    pub latency_ms: u64,
    pub cancel_at_ms: Option<TimestampMs>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ExecutionReport {
    /// Journal session this report replayed, when it came from a streaming
    /// journal rather than a directly-constructed simulator.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub session_id: Option<String>,
    pub fills: Vec<Fill>,
    pub inventory: BTreeMap<String, Decimal>,
    /// Gross sale receipts minus purchase payments. This is not equity: the
    /// simulator does not yet model initial cash, complete-set collateral, or
    /// mint/redeem mechanics, so a negative inventory can coexist with
    /// positive gross cash.
    pub cash: Decimal,
    pub cash_basis: String,
    pub collateral_status: String,
    pub fees: Decimal,
    pub unresolved_positions: usize,
    pub open_orders: Vec<OpenOrder>,
    /// False while any simulated maker order remains unfilled or uncancelled.
    /// This is order completion, not proof that a hedge was settled.
    pub execution_complete: bool,
    /// Exact public settlements accepted by the simulator. A report with no
    /// settlement events is not evidence of settlement-aware portfolio
    /// completion, even if all orders were cancelled or filled.
    pub settlement_events: Vec<SettlementEvent>,
    /// Number of non-zero leg positions that were actually cleared by an exact
    /// settlement. A zero unresolved-position count alone does not prove this.
    pub settled_positions: usize,
    /// `execution_complete` plus zero unresolved positions and at least one
    /// non-zero position cleared by exact settlement. This field, not
    /// `execution_complete`, is what a full-window finalizer requires.
    pub portfolio_complete: bool,
    pub pnl_status: String,
    pub production: String,
    pub private_lifecycle: String,
    pub queue_model: String,
    /// Continuity policy selected by the caller before any record was applied.
    pub continuity_policy: String,
    /// True when the policy required verified public hash/BBO context before
    /// a book could support a simulated fill.
    pub hash_verification_required: bool,
    /// Number of distinct simulated orders submitted (including replacement
    /// submissions of the same order id, which are counted once).
    pub submitted_orders: usize,
    /// Number of distinct orders that received at least one fill smaller than
    /// the remaining quantity at that instant.
    pub partial_fill_orders: usize,
    /// Number of distinct orders cancelled by the simulator.
    pub cancelled_orders: usize,
    /// Number of distinct orders repriced by a successful replace.
    pub replaced_orders: usize,
    /// Distinct configured submit latencies, in milliseconds. A non-zero
    /// entry is required when latency sensitivity is part of the evidence.
    pub order_latencies_ms: Vec<u64>,
    /// Number of distinct orders submitted with a point-in-time fee schedule.
    pub fee_schedule_orders: usize,
    /// Which binary produced this report. A simulation is evidence, so it
    /// names its own producer; see `crate::provenance`.
    pub provenance: crate::provenance::Provenance,
}

#[derive(Debug, Clone)]
struct SimulatedOrder {
    intent: OrderIntent,
    remaining: Decimal,
    queue_ahead: Decimal,
    fee_schedule: Option<FeeSchedule>,
}

#[derive(Debug, Clone)]
pub struct ExecutionSimulator {
    book: BookCache,
    queue_model: QueueModel,
    continuity_policy: ContinuityPolicy,
    markets: BTreeMap<String, MarketMetadata>,
    /// Union of every outcome token ever registered for a condition. An
    /// outcome-list change must not strand inventory in an older leg when an
    /// exact settlement arrives.
    condition_tokens: BTreeMap<String, std::collections::BTreeSet<String>>,
    orders: BTreeMap<String, SimulatedOrder>,
    inventory: BTreeMap<String, Decimal>,
    fills: Vec<Fill>,
    cash: Decimal,
    fees: Decimal,
    settled_markets: std::collections::BTreeSet<String>,
    settlement_events: Vec<SettlementEvent>,
    settled_positions: usize,
    /// Canonical public-trade identities already applied. Overlapping Data API
    /// sweeps and reconnect repairs legitimately repeat the same fill; without
    /// this guard each repeat could consume maker queue and create inventory a
    /// second time.
    public_trade_keys: HashSet<String>,
    /// Highest occurrence ordinal journaled per ambiguous payload tuple. Rows
    /// without a canonical trade id are only distinguishable by their ordinal
    /// inside one sweep, so the simulator mirrors the replay deduplicator.
    ambiguous_high_water: BTreeMap<String, u64>,
    sweep_occurrences: BTreeMap<String, u64>,
    session_id: Option<String>,
    submitted_orders: std::collections::BTreeSet<String>,
    partial_fill_orders: std::collections::BTreeSet<String>,
    cancelled_orders: std::collections::BTreeSet<String>,
    replaced_orders: std::collections::BTreeSet<String>,
    order_latencies_ms: std::collections::BTreeSet<u64>,
    fee_schedule_orders: std::collections::BTreeSet<String>,
}

#[derive(Debug, Error)]
pub enum ExecutionError {
    #[error("execution error: {0}")]
    Message(String),
}

impl ExecutionSimulator {
    pub fn new(queue_model: QueueModel) -> Self {
        let mut book = BookCache::new(10_000);
        book.set_continuity_policy(ContinuityPolicy::ExchangeSequenceRequired);
        Self {
            book,
            queue_model,
            continuity_policy: ContinuityPolicy::ExchangeSequenceRequired,
            markets: BTreeMap::new(),
            condition_tokens: BTreeMap::new(),
            orders: BTreeMap::new(),
            inventory: BTreeMap::new(),
            fills: Vec::new(),
            cash: Decimal::ZERO,
            fees: Decimal::ZERO,
            settled_markets: std::collections::BTreeSet::new(),
            settlement_events: Vec::new(),
            settled_positions: 0,
            public_trade_keys: HashSet::new(),
            ambiguous_high_water: BTreeMap::new(),
            sweep_occurrences: BTreeMap::new(),
            session_id: None,
            submitted_orders: std::collections::BTreeSet::new(),
            partial_fill_orders: std::collections::BTreeSet::new(),
            cancelled_orders: std::collections::BTreeSet::new(),
            replaced_orders: std::collections::BTreeSet::new(),
            order_latencies_ms: std::collections::BTreeSet::new(),
            fee_schedule_orders: std::collections::BTreeSet::new(),
        }
    }

    /// Use the same continuity policy as the readiness gate. Under
    /// `public_hash_bbo_resync_v1`, a book without a verified exchange hash is
    /// not eligible for simulated fills even if its levels are present.
    pub fn set_continuity_policy(&mut self, policy: ContinuityPolicy) {
        self.continuity_policy = policy;
        self.book.set_continuity_policy(policy);
    }

    /// Close one Data API sweep. Rows without a canonical trade id restart
    /// their per-payload occurrence ordinals; the high-water marks persist so
    /// an overlapping re-sweep of the same rows is suppressed.
    pub fn reset_public_trade_sweep(&mut self) {
        self.sweep_occurrences.clear();
    }

    fn accept_public_trade_identity(&mut self, trade: &PublicTrade) -> bool {
        if trade.trade_id.is_some() {
            return self
                .public_trade_keys
                .insert(crate::model::trade_identity_key(trade));
        }
        let payload = crate::model::trade_payload_key(trade);
        let occurrence_index = {
            let next = self.sweep_occurrences.entry(payload.clone()).or_insert(0);
            let index = *next;
            *next = next.saturating_add(1);
            index
        };
        let high_water = self.ambiguous_high_water.entry(payload).or_insert(0);
        if occurrence_index < *high_water {
            return false;
        }
        *high_water = occurrence_index.saturating_add(1);
        true
    }

    pub fn register_market(&mut self, market: &MarketMetadata) {
        for leg in &market.outcomes {
            self.book.register(
                &leg.token_id,
                0,
                1,
                market.tick_size,
                market.min_order_size,
                market.fee_schedule.clone(),
            );
            self.book
                .set_market_context(&leg.token_id, &market.condition_id, market.neg_risk);
        }
        self.condition_tokens
            .entry(market.condition_id.clone())
            .or_default()
            .extend(market.outcomes.iter().map(|leg| leg.token_id.clone()));
        self.markets
            .insert(market.condition_id.clone(), market.clone());
    }

    pub fn apply_snapshot(
        &mut self,
        snapshot: &BookSnapshot,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<crate::book::ApplyResult, ExecutionError> {
        self.book
            .apply_snapshot(snapshot, received_ts_ms, shard, generation)
            .map_err(|error| ExecutionError::Message(error.to_string()))
    }

    pub fn apply_delta(
        &mut self,
        delta: &crate::model::BookDelta,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<crate::book::ApplyResult, ExecutionError> {
        self.book
            .apply_delta(delta, received_ts_ms, shard, generation)
            .map_err(|error| ExecutionError::Message(error.to_string()))
    }

    pub fn submit_order(&mut self, order: OrderIntent) -> Result<(), ExecutionError> {
        if order.size <= Decimal::ZERO {
            return Err(ExecutionError::Message(
                "order size must be positive".to_string(),
            ));
        }
        if order.price < Decimal::ZERO || order.price > Decimal::ONE {
            return Err(ExecutionError::Message(
                "order price must be within [0, 1]".to_string(),
            ));
        }
        if self.orders.values().any(|existing| {
            existing.intent.token_id == order.token_id && existing.intent.order_id != order.order_id
        }) {
            return Err(ExecutionError::Message(
                "only one resting simulated order per token is supported; public L2 cannot allocate one print across multiple own orders"
                    .to_string(),
            ));
        }
        let market = self
            .markets
            .get(&order.condition_id)
            .ok_or_else(|| ExecutionError::Message("unknown condition".to_string()))?;
        if !market.active {
            return Err(ExecutionError::Message("market is not active".to_string()));
        }
        if market.closed {
            return Err(ExecutionError::Message("market is closed".to_string()));
        }
        if !market.accepting_orders {
            return Err(ExecutionError::Message(
                "market is not accepting orders".to_string(),
            ));
        }
        if !market
            .outcomes
            .iter()
            .any(|leg| leg.token_id == order.token_id)
        {
            return Err(ExecutionError::Message(
                "token does not belong to condition".to_string(),
            ));
        }
        if market.fee_schedule.is_none() {
            return Err(ExecutionError::Message(
                "missing point-in-time fee schedule; zero is not inferred".to_string(),
            ));
        }
        let view = self
            .book
            .snapshot(&order.token_id)
            .ok_or_else(|| ExecutionError::Message("token is not registered".to_string()))?;
        if !view.ready {
            return Err(ExecutionError::Message("book is not ready".to_string()));
        }
        if view.repair_required {
            return Err(ExecutionError::Message(
                "book requires a full-depth repair snapshot".to_string(),
            ));
        }
        if view.pending_mismatch {
            return Err(ExecutionError::Message(
                "book has an unconfirmed touch mismatch".to_string(),
            ));
        }
        if !view.execution_ready {
            return Err(ExecutionError::Message(
                "book is not execution-ready under the selected continuity policy".to_string(),
            ));
        }
        let tick_size = view.tick_size.ok_or_else(|| {
            ExecutionError::Message(
                "missing point-in-time tick size; alignment is not inferred".to_string(),
            )
        })?;
        if tick_size <= Decimal::ZERO {
            return Err(ExecutionError::Message(
                "point-in-time tick size is invalid".to_string(),
            ));
        }
        if order.price % tick_size != Decimal::ZERO {
            return Err(ExecutionError::Message(
                "order price is not aligned to the public tick size".to_string(),
            ));
        }
        let min_order_size = view.min_order_size.ok_or_else(|| {
            ExecutionError::Message(
                "missing point-in-time minimum order size; zero is not inferred".to_string(),
            )
        })?;
        if min_order_size > Decimal::ZERO && order.size < min_order_size {
            return Err(ExecutionError::Message(format!(
                "order size {} is below public minimum {}",
                order.size, min_order_size
            )));
        }
        match order.side {
            Side::Buy if view.best_ask.is_some_and(|ask| order.price >= ask) => {
                return Err(ExecutionError::Message(
                    "marketable buy would cross the public ask; the maker queue model does not simulate taker fills"
                        .to_string(),
                ))
            }
            Side::Sell if view.best_bid.is_some_and(|bid| order.price <= bid) => {
                return Err(ExecutionError::Message(
                    "marketable sell would cross the public bid; the maker queue model does not simulate taker fills"
                        .to_string(),
                ))
            }
            _ => {}
        }
        let queue_ahead = match order.side {
            Side::Buy => view
                .bids
                .iter()
                .filter(|level| level.price == order.price)
                .map(|level| level.size)
                .sum(),
            Side::Sell => view
                .asks
                .iter()
                .filter(|level| level.price == order.price)
                .map(|level| level.size)
                .sum(),
        };
        let fee_schedule = market.fee_schedule.clone();
        self.submitted_orders.insert(order.order_id.clone());
        self.order_latencies_ms.insert(order.latency_ms);
        if fee_schedule.is_some() {
            self.fee_schedule_orders.insert(order.order_id.clone());
        }
        self.orders.insert(
            order.order_id.clone(),
            SimulatedOrder {
                remaining: order.size,
                queue_ahead,
                intent: order,
                fee_schedule,
            },
        );
        Ok(())
    }

    pub fn cancel_order(&mut self, order_id: &str, at_ms: TimestampMs) -> bool {
        let Some(order) = self.orders.get(order_id) else {
            return false;
        };
        if order
            .intent
            .cancel_at_ms
            .is_some_and(|cancel| at_ms >= cancel)
        {
            self.orders.remove(order_id);
            self.cancelled_orders.insert(order_id.to_string());
            return true;
        }
        false
    }

    /// Cancel/replace a resting maker order in place.
    ///
    /// A replace is a new venue instruction, so it must satisfy every check a
    /// fresh submit does: the market must still be tradeable, the book must be
    /// ready, the new price must align to the public tick size, the new size
    /// must meet the public minimum, and the new price must not cross the
    /// visible book. The visible queue ahead is recomputed at the new price,
    /// because a repriced order re-enters the queue and does not inherit the
    /// priority it held at the old price. Quantity already filled is retained,
    /// so `size` is the new total order size and the remainder is
    /// `size - filled`. A replace never claims exact own queue position.
    pub fn replace_order(
        &mut self,
        order_id: &str,
        new_price: Decimal,
        new_size: Decimal,
        at_ms: TimestampMs,
    ) -> Result<(), ExecutionError> {
        let existing = self
            .orders
            .get(order_id)
            .ok_or_else(|| ExecutionError::Message(format!("unknown order {order_id}")))?;
        let filled = existing.intent.size - existing.remaining;
        let mut intent = existing.intent.clone();
        intent.price = new_price;
        intent.size = new_size;
        // The replace instruction is issued at `at_ms`; the venue sees it after
        // the configured latency, exactly like a submit.
        intent.created_at_ms = at_ms;
        intent.cancel_at_ms = None;

        if new_size <= Decimal::ZERO {
            return Err(ExecutionError::Message(
                "order size must be positive".to_string(),
            ));
        }
        if new_size < filled {
            return Err(ExecutionError::Message(format!(
                "replacement size {new_size} is below the already filled {filled}"
            )));
        }
        // Reuse submit validation so a replace cannot bypass any submit gate.
        self.submit_order(intent.clone())?;
        self.replaced_orders.insert(order_id.to_string());
        let remaining = new_size - filled;
        if remaining <= Decimal::ZERO {
            // Fully filled: nothing is left resting at the venue.
            self.orders.remove(order_id);
            return Ok(());
        }
        // `submit_order` already revalidated the replace and inserted the order
        // with the queue ahead recomputed at the new price. Only the filled
        // quantity has to be restored, because a fresh submit resets
        // `remaining` to the full size and would otherwise resurrect fills.
        if let Some(order) = self.orders.get_mut(order_id) {
            order.remaining = remaining;
        }
        Ok(())
    }

    pub fn cancel_condition_orders(&mut self, condition_id: &str) -> usize {
        let before = self.orders.len();
        self.orders
            .retain(|_, order| order.intent.condition_id != condition_id);
        before - self.orders.len()
    }

    pub fn on_public_trade(
        &mut self,
        trade: &PublicTrade,
        received_ts_ms: TimestampMs,
    ) -> Result<Vec<Fill>, ExecutionError> {
        // A public trade whose exchange timestamp is ahead of the local
        // observation is not a valid receive-clock event. Do not let it
        // mutate the hash context or fill a simulated order; journal-stream
        // callers reject it earlier, while direct simulator callers get a
        // no-op.
        if trade.exchange_ts_ms > received_ts_ms {
            return Ok(Vec::new());
        }
        self.book
            .set_last_trade_price(&trade.token_id, trade.price, trade.exchange_ts_ms);
        if trade.source != crate::model::PublicTradeSource::DataApi {
            return Ok(Vec::new());
        }
        if !self.accept_public_trade_identity(trade) {
            return Ok(Vec::new());
        }
        let participation = match self.queue_model {
            QueueModel::PublicL2TouchConservative { participation } => participation,
        };
        let mut new_fills = Vec::new();
        let order_ids = self.orders.keys().cloned().collect::<Vec<_>>();
        for order_id in order_ids {
            let fill_to_apply = {
                let Some(order) = self.orders.get_mut(&order_id) else {
                    continue;
                };
                if order.intent.token_id != trade.token_id {
                    continue;
                }
                if self
                    .markets
                    .get(&order.intent.condition_id)
                    .is_none_or(|market| {
                        !market.active || market.closed || !market.accepting_orders
                    })
                {
                    continue;
                }
                if self
                    .book
                    .snapshot(&order.intent.token_id)
                    .is_none_or(|view| !view.execution_ready)
                {
                    continue;
                }
                let arrival = order.intent.created_at_ms + order.intent.latency_ms as TimestampMs;
                // `created_at_ms` is a local receive-clock timestamp in the
                // journal simulator, while `exchange_ts_ms` is the venue
                // clock. A fill is safe only when both the local observation
                // and the exchange event are at or after the order's arrival
                // estimate. Checking only exchange time allowed a late/clock-
                // skewed trade to fill an order that had not locally arrived.
                if received_ts_ms < arrival || trade.exchange_ts_ms < arrival {
                    continue;
                }
                let opposing = matches!(
                    (order.intent.side, trade.side),
                    (Side::Buy, Side::Sell) | (Side::Sell, Side::Buy)
                );
                let crosses = match order.intent.side {
                    Side::Buy => trade.price <= order.intent.price,
                    Side::Sell => trade.price >= order.intent.price,
                };
                if !opposing || !crosses {
                    continue;
                }

                let queue_consumed = order.queue_ahead.min(trade.size).max(Decimal::ZERO);
                order.queue_ahead -= queue_consumed;
                let available = trade.size - queue_consumed;
                if available <= Decimal::ZERO || order.remaining <= Decimal::ZERO {
                    continue;
                }
                let fill_size = order.remaining.min(available * participation);
                if fill_size <= Decimal::ZERO {
                    continue;
                }
                if fill_size < order.remaining {
                    self.partial_fill_orders.insert(order_id.clone());
                }
                let maker = true;
                let fee = order
                    .fee_schedule
                    .as_ref()
                    .map(|schedule| fee_for_fill(schedule, order.intent.price, fill_size, maker))
                    .unwrap_or(Decimal::ZERO);
                order.remaining -= fill_size;
                Some(Fill {
                    order_id: order_id.clone(),
                    token_id: order.intent.token_id.clone(),
                    side: order.intent.side,
                    price: order.intent.price,
                    size: fill_size,
                    exchange_ts_ms: trade.exchange_ts_ms,
                    received_ts_ms,
                    queue_ahead_consumed: queue_consumed,
                    fee,
                    own_fill_exact: false,
                })
            };
            if let Some(fill) = fill_to_apply {
                self.apply_fill(&fill);
                self.fills.push(fill.clone());
                new_fills.push(fill);
                if self
                    .orders
                    .get(&order_id)
                    .is_some_and(|order| order.remaining <= Decimal::ZERO)
                {
                    self.orders.remove(&order_id);
                }
            }
        }
        Ok(new_fills)
    }

    pub fn settle(&mut self, settlement: &SettlementEvent) -> Result<(), ExecutionError> {
        if settlement.source != EXACT_PUBLIC_SETTLEMENT_SOURCE {
            return Err(ExecutionError::Message(format!(
                "settlement requires exact public source {EXACT_PUBLIC_SETTLEMENT_SOURCE}; got {}",
                settlement.source
            )));
        }
        let market = self
            .markets
            .get(&settlement.condition_id)
            .cloned()
            .ok_or_else(|| ExecutionError::Message("unknown settlement condition".to_string()))?;
        if self.settled_markets.contains(&settlement.condition_id) {
            return Ok(());
        }
        let condition_tokens = self
            .condition_tokens
            .get(&settlement.condition_id)
            .cloned()
            .unwrap_or_else(|| {
                market
                    .outcomes
                    .iter()
                    .map(|leg| leg.token_id.clone())
                    .collect()
            });
        if !condition_tokens.contains(&settlement.winning_token_id) {
            return Err(ExecutionError::Message(
                "settlement winner is not an outcome of the condition".to_string(),
            ));
        }
        let mut cleared_positions = 0usize;
        for token in &condition_tokens {
            let position = self.inventory.get(token).copied().unwrap_or(Decimal::ZERO);
            if !position.is_zero() {
                cleared_positions = cleared_positions.saturating_add(1);
            }
            if token == &settlement.winning_token_id {
                self.cash += position;
            }
            self.inventory.insert(token.clone(), Decimal::ZERO);
        }
        self.settled_positions = self.settled_positions.saturating_add(cleared_positions);
        self.settlement_events.push(settlement.clone());
        self.settled_markets.insert(settlement.condition_id.clone());
        Ok(())
    }

    pub fn apply_tick_size_change(
        &mut self,
        change: &TickSizeChange,
        received_ts_ms: TimestampMs,
        shard: u32,
        generation: u64,
    ) -> Result<crate::book::ApplyResult, ExecutionError> {
        self.book
            .apply_tick_size_change(change, received_ts_ms, shard, generation)
            .map_err(|error| ExecutionError::Message(error.to_string()))
    }

    pub fn invalidate_gap(&mut self, gap: &Gap) {
        let _ = self.book.invalidate_gap(gap);
        self.orders
            .retain(|_, order| order.intent.token_id != gap.token_id);
    }

    pub fn invalidate_token(&mut self, token_id: &str, reason: &str) {
        let _ = self.book.invalidate(token_id, reason);
        self.orders
            .retain(|_, order| order.intent.token_id != token_id);
    }

    pub fn inventory(&self, token_id: &str) -> Decimal {
        self.inventory
            .get(token_id)
            .copied()
            .unwrap_or(Decimal::ZERO)
    }

    pub fn report(&self) -> ExecutionReport {
        let queue_model = self.queue_model.name().to_string();
        let open_orders = self
            .orders
            .values()
            .map(|order| OpenOrder {
                order_id: order.intent.order_id.clone(),
                condition_id: order.intent.condition_id.clone(),
                token_id: order.intent.token_id.clone(),
                side: order.intent.side,
                price: order.intent.price,
                remaining: order.remaining,
                queue_ahead: order.queue_ahead,
                created_at_ms: order.intent.created_at_ms,
                latency_ms: order.intent.latency_ms,
                cancel_at_ms: order.intent.cancel_at_ms,
            })
            .collect::<Vec<_>>();
        let unresolved_positions = self
            .inventory
            .values()
            .filter(|position| !position.is_zero())
            .count();
        let execution_complete = open_orders.is_empty();
        ExecutionReport {
            session_id: self.session_id.clone(),
            fills: self.fills.clone(),
            inventory: self.inventory.clone(),
            cash: self.cash,
            cash_basis: "gross_cash_proceeds_not_equity".to_string(),
            collateral_status: "unmodeled_public_l2_proxy".to_string(),
            fees: self.fees,
            unresolved_positions,
            execution_complete,
            settlement_events: self.settlement_events.clone(),
            settled_positions: self.settled_positions,
            portfolio_complete: execution_complete
                && unresolved_positions == 0
                && self.settled_positions > 0
                && !self.settlement_events.is_empty(),
            open_orders,
            pnl_status: crate::PNL_STATUS.to_string(),
            production: crate::PRODUCTION_STATUS.to_string(),
            private_lifecycle: crate::PRIVATE_LIFECYCLE_STATUS.to_string(),
            queue_model,
            continuity_policy: self.continuity_policy.as_str().to_string(),
            hash_verification_required: self.continuity_policy.requires_hash_verification(),
            submitted_orders: self.submitted_orders.len(),
            partial_fill_orders: self.partial_fill_orders.len(),
            cancelled_orders: self.cancelled_orders.len(),
            replaced_orders: self.replaced_orders.len(),
            order_latencies_ms: self.order_latencies_ms.iter().copied().collect(),
            fee_schedule_orders: self.fee_schedule_orders.len(),
            provenance: crate::provenance::Provenance::current(),
        }
    }

    fn apply_fill(&mut self, fill: &Fill) {
        let signed = match fill.side {
            Side::Buy => fill.size,
            Side::Sell => -fill.size,
        };
        *self
            .inventory
            .entry(fill.token_id.clone())
            .or_insert(Decimal::ZERO) += signed;
        match fill.side {
            Side::Buy => {
                self.cash -= fill.price * fill.size + fill.fee;
            }
            Side::Sell => {
                self.cash += fill.price * fill.size - fill.fee;
            }
        }
        self.fees += fill.fee;
    }
}

pub fn fee_for_fill(schedule: &FeeSchedule, price: Decimal, size: Decimal, maker: bool) -> Decimal {
    if !schedule.fees_enabled || (maker && schedule.taker_only) || size <= Decimal::ZERO {
        return Decimal::ZERO;
    }
    if price < Decimal::ZERO || price > Decimal::ONE {
        return Decimal::ZERO;
    }
    let curve = price * (Decimal::ONE - price);
    let mut fee = size * schedule.rate;
    for _ in 0..schedule.exponent {
        fee *= curve;
    }
    fee.round_dp_with_strategy(5, RoundingStrategy::MidpointAwayFromZero)
}

pub struct SimulationSpec<'a> {
    pub records: &'a [JournalRecord],
    pub token_id: &'a str,
    pub side: Side,
    pub price: Decimal,
    pub size: Decimal,
    pub participation: Decimal,
    pub latency_ms: u64,
    pub entry_at_ms: Option<TimestampMs>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SimulationOrderSpec {
    pub order_id: String,
    pub token_id: String,
    pub side: Side,
    pub price: Decimal,
    pub size: Decimal,
    pub cancel_at_ms: Option<TimestampMs>,
    pub replace_at_ms: Option<TimestampMs>,
    pub replace_price: Option<Decimal>,
    pub replace_size: Option<Decimal>,
}

#[allow(clippy::too_many_arguments)]
pub fn simulate_journal_path(
    path: &std::path::Path,
    token_id: &str,
    side: Side,
    price: Decimal,
    size: Decimal,
    participation: Decimal,
    latency_ms: u64,
    entry_at_ms: Option<TimestampMs>,
    continuity_policy: ContinuityPolicy,
) -> Result<ExecutionReport, ExecutionError> {
    simulate_journal_path_with_queue_model(
        path,
        token_id,
        side,
        price,
        size,
        participation,
        PUBLIC_L2_TOUCH_CONSERVATIVE_V1,
        continuity_policy,
        latency_ms,
        entry_at_ms,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn simulate_journal_path_with_queue_model(
    path: &std::path::Path,
    token_id: &str,
    side: Side,
    price: Decimal,
    size: Decimal,
    participation: Decimal,
    queue_model: &str,
    continuity_policy: ContinuityPolicy,
    latency_ms: u64,
    entry_at_ms: Option<TimestampMs>,
) -> Result<ExecutionReport, ExecutionError> {
    let orders = vec![SimulationOrderSpec {
        order_id: format!("simulated-order-{token_id}"),
        token_id: token_id.to_string(),
        side,
        price,
        size,
        cancel_at_ms: None,
        replace_at_ms: None,
        replace_price: None,
        replace_size: None,
    }];
    simulate_journal_path_orders_with_queue_model(
        path,
        &orders,
        participation,
        queue_model,
        continuity_policy,
        latency_ms,
        entry_at_ms,
    )
}

pub fn simulate_journal_path_orders(
    path: &std::path::Path,
    orders: &[SimulationOrderSpec],
    participation: Decimal,
    latency_ms: u64,
    entry_at_ms: Option<TimestampMs>,
    continuity_policy: ContinuityPolicy,
) -> Result<ExecutionReport, ExecutionError> {
    simulate_journal_path_orders_with_queue_model(
        path,
        orders,
        participation,
        PUBLIC_L2_TOUCH_CONSERVATIVE_V1,
        continuity_policy,
        latency_ms,
        entry_at_ms,
    )
}

pub fn simulate_journal_path_orders_with_queue_model(
    path: &std::path::Path,
    orders: &[SimulationOrderSpec],
    participation: Decimal,
    queue_model: &str,
    continuity_policy: ContinuityPolicy,
    latency_ms: u64,
    entry_at_ms: Option<TimestampMs>,
) -> Result<ExecutionReport, ExecutionError> {
    let reader = OrderedJournalReader::open(path, JournalOrder::Receive, 100_000)
        .map_err(|error| ExecutionError::Message(error.to_string()))?;
    let mut report = simulate_stream(
        reader,
        orders,
        participation,
        queue_model,
        continuity_policy,
        latency_ms,
        entry_at_ms,
    )?;
    report.provenance = crate::provenance::Provenance::for_journal(path);
    Ok(report)
}

pub fn simulate_records(
    spec: SimulationSpec<'_>,
    continuity_policy: ContinuityPolicy,
) -> Result<ExecutionReport, ExecutionError> {
    simulate_records_with_queue_model(spec, PUBLIC_L2_TOUCH_CONSERVATIVE_V1, continuity_policy)
}

pub fn simulate_records_with_queue_model(
    spec: SimulationSpec<'_>,
    queue_model: &str,
    continuity_policy: ContinuityPolicy,
) -> Result<ExecutionReport, ExecutionError> {
    let SimulationSpec {
        records,
        token_id,
        side,
        price,
        size,
        participation,
        latency_ms,
        entry_at_ms,
    } = spec;
    let mut ordered = records.to_vec();
    ordered.sort_by_key(|record| (record.received_at_ms, record.sequence));
    let orders = vec![SimulationOrderSpec {
        order_id: format!("simulated-order-{token_id}"),
        token_id: token_id.to_string(),
        side,
        price,
        size,
        cancel_at_ms: None,
        replace_at_ms: None,
        replace_price: None,
        replace_size: None,
    }];
    simulate_stream(
        ordered.into_iter().map(Ok::<_, JournalError>),
        &orders,
        participation,
        queue_model,
        continuity_policy,
        latency_ms,
        entry_at_ms,
    )
}

fn simulate_stream<I, E>(
    records: I,
    orders: &[SimulationOrderSpec],
    participation: Decimal,
    queue_model: &str,
    continuity_policy: ContinuityPolicy,
    latency_ms: u64,
    entry_at_ms: Option<TimestampMs>,
) -> Result<ExecutionReport, ExecutionError>
where
    I: IntoIterator<Item = Result<JournalRecord, E>>,
    E: std::fmt::Display,
{
    if participation < Decimal::ZERO || participation > Decimal::ONE {
        return Err(ExecutionError::Message(
            "queue participation must be within [0, 1]".to_string(),
        ));
    }
    let queue_model = QueueModel::from_name(queue_model, participation).ok_or_else(|| {
        ExecutionError::Message(format!(
            "unsupported queue_model {queue_model:?}; expected {PUBLIC_L2_TOUCH_CONSERVATIVE_V1}"
        ))
    })?;
    if orders.is_empty() {
        return Err(ExecutionError::Message(
            "at least one simulation order is required".to_string(),
        ));
    }
    let target_tokens = orders
        .iter()
        .map(|order| order.token_id.clone())
        .collect::<std::collections::BTreeSet<_>>();
    let mut simulator = ExecutionSimulator::new(queue_model);
    simulator.set_continuity_policy(continuity_policy);
    let mut token_markets: BTreeMap<String, MarketMetadata> = BTreeMap::new();
    let mut submitted = std::collections::BTreeSet::new();
    let mut lifecycle_knowledge: BTreeMap<String, LifecycleKnowledge> = BTreeMap::new();
    let mut membership = MembershipJournal::new(String::new(), 0);
    let mut admitted_tokens = std::collections::BTreeSet::new();
    let mut replaced = std::collections::BTreeSet::new();
    for order in orders {
        if order.cancel_at_ms.is_some() && order.replace_at_ms.is_some() {
            return Err(ExecutionError::Message(format!(
                "order {} cannot schedule cancel and replace at the same time",
                order.order_id
            )));
        }
        if order.replace_at_ms.is_some()
            && (order.replace_price.is_none() || order.replace_size.is_none())
        {
            return Err(ExecutionError::Message(format!(
                "order {} schedules a replace without replacement price and size",
                order.order_id
            )));
        }
    }

    for item in records {
        let record = item.map_err(|error| ExecutionError::Message(error.to_string()))?;
        if simulator.session_id.is_none() {
            simulator.session_id = Some(record.session_id.clone());
        }
        apply_scheduled_order_actions(
            &mut simulator,
            orders,
            &submitted,
            &mut replaced,
            record.received_at_ms,
        )?;
        match &record.payload {
            EventPayload::Membership(epoch) => {
                if epoch.observed_at_ms > record.received_at_ms {
                    return Err(ExecutionError::Message(format!(
                        "membership observation {} exceeds local receipt {} for session {}",
                        epoch.observed_at_ms, record.received_at_ms, record.session_id
                    )));
                }
                if membership.session_id.is_empty() {
                    membership =
                        MembershipJournal::new(record.session_id.clone(), epoch.observed_at_ms);
                }
                membership
                    .apply_epoch(epoch)
                    .map_err(|error| ExecutionError::Message(error.to_string()))?;
                for market in &epoch.markets {
                    for leg in &market.outcomes {
                        admitted_tokens.insert(leg.token_id.clone());
                    }
                    if market
                        .outcomes
                        .iter()
                        .any(|leg| target_tokens.contains(&leg.token_id))
                    {
                        simulator.register_market(market);
                        for leg in &market.outcomes {
                            token_markets.insert(leg.token_id.clone(), market.clone());
                        }
                    }
                }
            }
            EventPayload::MarketMetadata(market) => {
                market.validate().map_err(|error| {
                    ExecutionError::Message(format!(
                        "invalid market metadata for {}: {error}",
                        market.condition_id
                    ))
                })?;
                let mut admitted_market = market.clone();
                admitted_market
                    .outcomes
                    .retain(|leg| admitted_tokens.contains(&leg.token_id));
                if admitted_market
                    .outcomes
                    .iter()
                    .any(|leg| target_tokens.contains(&leg.token_id))
                {
                    simulator.register_market(&admitted_market);
                    for leg in &admitted_market.outcomes {
                        token_markets.insert(leg.token_id.clone(), admitted_market.clone());
                    }
                }
            }
            EventPayload::Lifecycle(event) => {
                if event.exchange_ts_ms > record.received_at_ms {
                    return Err(ExecutionError::Message(format!(
                        "future lifecycle timestamp {} exceeds local receipt {} for condition {}",
                        event.exchange_ts_ms, record.received_at_ms, event.condition_id
                    )));
                }
                let accepted = lifecycle_knowledge
                    .entry(event.condition_id.clone())
                    .or_default()
                    .observe_lifecycle(event);
                if !accepted {
                    continue;
                }
                let mut updated = Vec::new();
                for market in token_markets.values_mut() {
                    if market.condition_id != event.condition_id {
                        continue;
                    }
                    match event.state {
                        LifecycleState::Active => {
                            market.active = true;
                            market.closed = false;
                        }
                        LifecycleState::Inactive => {
                            market.active = false;
                            market.accepting_orders = false;
                        }
                        LifecycleState::Closed | LifecycleState::Resolved => {
                            market.active = false;
                            market.closed = true;
                            market.accepting_orders = false;
                        }
                    }
                    updated.push(market.clone());
                }
                for market in updated {
                    simulator.register_market(&market);
                }
                if matches!(
                    event.state,
                    LifecycleState::Inactive | LifecycleState::Closed | LifecycleState::Resolved
                ) {
                    simulator.cancel_condition_orders(&event.condition_id);
                }
            }
            EventPayload::BookSnapshot(snapshot) => {
                if !target_tokens.contains(&snapshot.token_id)
                    || !admitted_tokens.contains(&snapshot.token_id)
                {
                    continue;
                }
                let result = simulator.apply_snapshot(
                    snapshot,
                    record.received_at_ms,
                    record.shard.unwrap_or(0),
                    record.generation,
                )?;
                if result.gap.is_some() {
                    simulator.invalidate_token(
                        &snapshot.token_id,
                        result.reason.as_deref().unwrap_or("snapshot_gap"),
                    );
                }
                if entry_at_ms.is_none_or(|entry| record.received_at_ms >= entry) {
                    let eligible = orders
                        .iter()
                        .enumerate()
                        .filter(|(_, order)| {
                            order.token_id == snapshot.token_id
                                && !submitted.contains(&order.order_id)
                        })
                        .map(|(index, _)| index)
                        .collect::<Vec<_>>();
                    for index in eligible {
                        let order = &orders[index];
                        let market = token_markets.get(&order.token_id).ok_or_else(|| {
                            ExecutionError::Message(format!(
                                "target token {} is not in journal membership",
                                order.token_id
                            ))
                        })?;
                        simulator.submit_order(OrderIntent {
                            order_id: order.order_id.clone(),
                            condition_id: market.condition_id.clone(),
                            token_id: order.token_id.clone(),
                            side: order.side,
                            price: order.price,
                            size: order.size,
                            created_at_ms: record.received_at_ms,
                            latency_ms,
                            cancel_at_ms: order
                                .cancel_at_ms
                                .map(|cancel| cancel.saturating_add(latency_ms as TimestampMs)),
                        })?;
                        submitted.insert(order.order_id.clone());
                    }
                }
            }
            EventPayload::BookDelta(delta) => {
                if !target_tokens.contains(&delta.token_id)
                    || !admitted_tokens.contains(&delta.token_id)
                {
                    continue;
                }
                let result = simulator.apply_delta(
                    delta,
                    record.received_at_ms,
                    record.shard.unwrap_or(0),
                    record.generation,
                )?;
                if result.gap.is_some() {
                    simulator.invalidate_token(
                        &delta.token_id,
                        result.reason.as_deref().unwrap_or("delta_gap"),
                    );
                }
            }
            EventPayload::PublicTrade(trade) => {
                if trade.exchange_ts_ms > record.received_at_ms {
                    return Err(ExecutionError::Message(format!(
                        "public trade timestamp {} exceeds local receipt {} for {}",
                        trade.exchange_ts_ms, record.received_at_ms, trade.token_id
                    )));
                }
                if target_tokens.contains(&trade.token_id)
                    && admitted_tokens.contains(&trade.token_id)
                {
                    simulator.on_public_trade(trade, record.received_at_ms)?;
                }
            }
            EventPayload::TradeSweep(_) => {
                simulator.reset_public_trade_sweep();
            }
            EventPayload::Gap(gap) => {
                if target_tokens.contains(&gap.token_id) && admitted_tokens.contains(&gap.token_id)
                {
                    simulator.invalidate_gap(gap);
                }
            }
            EventPayload::TickSizeChange(change) => {
                if target_tokens.contains(&change.token_id)
                    && admitted_tokens.contains(&change.token_id)
                {
                    let result = simulator.apply_tick_size_change(
                        change,
                        record.received_at_ms,
                        record.shard.unwrap_or(0),
                        record.generation,
                    )?;
                    if result.gap.is_some() {
                        simulator.invalidate_token(
                            &change.token_id,
                            result.reason.as_deref().unwrap_or("tick_size_gap"),
                        );
                    }
                }
            }
            EventPayload::Settlement(settlement) => {
                let condition_is_admitted = admitted_tokens.contains(&settlement.winning_token_id)
                    && token_markets
                        .values()
                        .any(|market| market.condition_id == settlement.condition_id);
                if !condition_is_admitted {
                    continue;
                }
                if settlement.resolved_at_ms > record.received_at_ms {
                    return Err(ExecutionError::Message(format!(
                        "future settlement timestamp {} exceeds local receipt {} for condition {}",
                        settlement.resolved_at_ms, record.received_at_ms, settlement.condition_id
                    )));
                }
                lifecycle_knowledge
                    .entry(settlement.condition_id.clone())
                    .or_default()
                    .observe_settlement(settlement.resolved_at_ms);
                let mut updated = Vec::new();
                for market in token_markets.values_mut() {
                    if market.condition_id == settlement.condition_id {
                        market.active = false;
                        market.closed = true;
                        market.accepting_orders = false;
                        updated.push(market.clone());
                    }
                }
                for market in updated {
                    simulator.register_market(&market);
                }
                simulator.cancel_condition_orders(&settlement.condition_id);
                simulator.settle(settlement)?;
            }
            _ => {}
        }
    }
    let missing = orders
        .iter()
        .filter(|order| !submitted.contains(&order.order_id))
        .map(|order| order.token_id.clone())
        .collect::<Vec<_>>();
    if !missing.is_empty() {
        return Err(ExecutionError::Message(format!(
            "no eligible book snapshot for simulated order tokens: {}",
            missing.join(",")
        )));
    }
    Ok(simulator.report())
}

fn apply_scheduled_order_actions(
    simulator: &mut ExecutionSimulator,
    orders: &[SimulationOrderSpec],
    submitted: &std::collections::BTreeSet<String>,
    replaced: &mut std::collections::BTreeSet<String>,
    now_ms: TimestampMs,
) -> Result<(), ExecutionError> {
    for order in orders {
        if !submitted.contains(&order.order_id) {
            continue;
        }
        if order
            .cancel_at_ms
            .is_some_and(|cancel_at| now_ms >= cancel_at)
        {
            simulator.cancel_order(&order.order_id, now_ms);
        }
        if order
            .replace_at_ms
            .is_some_and(|replace_at| now_ms >= replace_at)
            && replaced.insert(order.order_id.clone())
        {
            let new_price = order.replace_price.ok_or_else(|| {
                ExecutionError::Message(format!(
                    "order {} replacement price is missing",
                    order.order_id
                ))
            })?;
            let new_size = order.replace_size.ok_or_else(|| {
                ExecutionError::Message(format!(
                    "order {} replacement size is missing",
                    order.order_id
                ))
            })?;
            simulator.replace_order(&order.order_id, new_price, new_size, now_ms)?;
        }
    }
    Ok(())
}
