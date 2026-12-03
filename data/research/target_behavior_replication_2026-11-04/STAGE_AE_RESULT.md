# Stage AE — Pending Target-Order Observability

- **Date:** 2026-11-05
- **Status:** `DESCRIPTIVE_LIVE_PROBE`; production **NO-GO**.
- **Promotion authority:** none.
- **Protocol:** `STAGE_AE_PENDING_ORDER_OBSERVABILITY_PROTOCOL.md`
- **Artifact:** `stage_ae_pending_order_observability_2026-11-05T0640Z/`
- **Probe:** `scripts/target_pending_order_observation.py`
- **Post-hoc leg enrichment:** `scripts/enrich_target_pending_token_legs.py`
- **Independent audit:** `scripts/audit_target_pending_order_observation.py`
- **Audit result:** **3,394 checks, 0 failed**.
- **Orders submitted:** **0**. No key, signature, paper arm, or live order.

## 1. Question

Can a public Polygon pending block expose a target-owned CTFExchange
`matchOrders` transaction before inclusion, and does the observable CLOB at
that moment preserve five-share copyability better than the post-inclusion
book used in Stage Z?

This tests an observation channel. It does not add a price, size, role,
freshness, or inventory gate.

## 2. Fixed sample

- forward duration: **3,624.85s** (60.4 minutes);
- pending polls: **2,080**;
- effective poll cadence approximately **1.74s** despite a 0.25s requested
  sleep, because each pending-block RPC call took most of the interval;
- unique pending transactions seen: **47,431**;
- CTFExchange `matchOrders` transactions decoded: **3,204**;
- target pending events: **74** across **64** unique transactions;
- mined target-order fills in the completeness window: **254**;
- receipt success / target `OrderFilled` reconciliation: **74 / 74**;
- missing pre-books: **0**; missing post-books: **0**.

All 74 observed target events were BUY orders: **56 maker / 18 taker**.
After preserving the live leg and resolving 17 missing legs from CLOB market
metadata, the sample is **38 YES / 36 NO**.

## 3. Pending coverage is incomplete

| role | mined target orders | observed pending | missed | coverage |
|---|---:|---:|---:|---:|
| maker | 211 | 56 | 155 | **26.5%** |
| taker | 43 | 18 | 25 | **41.9%** |
| **all** | **254** | **74** | **180** | **29.1%** |

The pending-block polling channel misses **70.9%** of target fills in the same
60-minute window. This is not a small sampling nuisance: a strategy that only
observes pending blocks would ignore most of the target's activity.

## 4. Timing

| metric | p50 | p90 | max |
|---|---:|---:|---:|
| signed target order to first pending observation | 26.67s | 199.16s | 301.35s |
| first pending observation to local receipt | **2.03s** | **6.71s** | 13.60s |
| pre-book CLOB fetch duration | **0.90s** | **0.93s** | 1.10s |
| post-book CLOB fetch duration | 0.90s | 0.92s | 0.96s |

By target order role:

| role | first-seen to receipt p50 | p90 |
|---|---:|---:|
| maker | 2.11s | 7.34s |
| taker | 1.97s | 5.32s |

All 74 pre-book snapshots were fetched before the local receipt observation.
The median remaining time after the book fetch was roughly **1.1s**
(`2.03s - 0.90s`), before any order construction, signing, submission, or
network round trip. This probe did not test whether that remaining time is
operationally sufficient.

Block timestamps are only descriptive here. They have integer-second
granularity and can be stale in the pending block; the local receipt-clock
check is the actionable boundary.

## 5. Paired pre/post copyability

The fixed rule is five shares, best level plus one tick, within a one-cent
adverse budget.

| result | events | share |
|---|---:|---:|
| pre-copyable | **27** | **36.5%** |
| post-copyable | **23** | **31.1%** |
| both | 23 | 31.1% |
| pre-only | **4** | **5.4%** |
| post-only | **0** | 0% |
| neither | 47 | 63.5% |

So pending observation adds only **4 pre-only events**. It does not remove any
post-inclusion copy that was not already pre-copyable; those four events lose
copyability before the post-book snapshot.

By target order role:

| role | events | pre-copyable | post-copyable | pre-only |
|---|---:|---:|---:|---:|
| maker | 56 | 16 (28.6%) | 12 (21.4%) | 4 |
| taker | 18 | 11 (61.1%) | 11 (61.1%) | 0 |

By resolved leg:

| leg | events | pre-copyable | post-copyable |
|---|---:|---:|---:|
| YES | 38 | 18 | 14 |
| NO | 36 | 9 | 9 |

## 6. Taker cheap-YES branch

After post-hoc YES/NO resolution:

- taker cheap-YES events observed pending: **5**;
- pre-copyable: **1/5**;
- post-copyable: **1/5**;
- total observed filled shares in this branch: **90.38**.

The branch is too small for an economic conclusion. It is **DATA_BLOCKED**,
not a candidate for tuning.

## 7. Interpretation

### Supported

1. Public pending-block data can reveal target-owned `matchOrders` calldata
   before the local receipt.
2. The decoded target order, token, role, side, price, and fill amount
   reconcile exactly to the mined receipt and target `OrderFilled` log.
3. A pre-inclusion CLOB snapshot can be captured within the remaining lead
   time in this sample.
4. Some copyability exists only before inclusion: **4/74** events.

### Not supported

1. That pending-block polling is a complete target signal stream; it covered
   only **29.1%** of mined target orders.
2. That pending observation materially rescues the cheap-YES taker branch;
   only 1/5 observed events was copyable.
3. That the remaining median ~1.1s is enough to sign and submit a competing
   order.
4. That any threshold, role filter, price filter, or size gate should be added.
5. That this produces positive PnL. No PnL backtest or order was run.

## 8. Decision

**Do not promote a pending-block copy strategy.** The channel is observable and
auditable, but coverage is low and the paired pre/post gain is only four
events. The result is best described as:

`OBSERVABLE_BUT_INCOMPLETE_COVERAGE_AND_MARGINAL_PAIRED_GAIN`

The next valid technical test is a lower-latency, more complete pending
transaction feed (for example WebSocket/filter delivery) measured on the same
target-order completeness denominator. If that still misses most target
orders, pre-inclusion observation is closed. Do not use this result to
introduce a new trading gate.

Production remains **NO-GO / no real money / no leverage**.

## Post-Stage-AF latency correction

Stage AF reran the pre-book and receipt checks concurrently. For 258 WebSocket
orders whose pre-book completed before the local receipt, detection-to-pre-book
p50 was **0.908s** and only **0.193s** remained until local receipt; for the 43
pre-copyable orders the median remainder was **0.189s**. Stage AE's earlier
sequential `pre-book, then check receipt` loop overstated the actionable time
at roughly 1.1s. The archived Stage AE measurements and verdict are unchanged;
this note corrects their operational interpretation. Production remains
**NO-GO**.
