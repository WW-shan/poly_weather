# Stage Q — On-Chain Order Lifecycle Audit

- **Date:** 2026-11-05
- **Status:** public on-chain partial-fill audit; no PnL.
- **Verdict:** target-owned orders are mostly one-fill; the few multi-fill
  orders are maker orders and complete too quickly for a delayed copy.
- **Production:** NO-GO.
- **Reproducer:** `scripts/target_order_lifecycle_audit.py`
- **Tests:** `scripts/test_target_order_lifecycle_audit.py`,
  `scripts/test_target_order_role_audit.py`,
  `scripts/test_reclassify_target_order_lifecycle.py`,
  `scripts/test_reclassify_target_order_role_audit.py`

## 1. Question

Stage O could not observe order placement or queue position. The CTFExchange
`OrderFilled` event still exposes an order hash and cumulative fill amounts.
Can we recover enough order-level lifecycle to determine whether a delayed copy
could share the target's fills?

## 2. Role identification correction

The `OrderFilled` maker topic is not sufficient to label the target's order:

| event shape | actual target role | target-owned order hash |
|---|---|---|
| `maker=target`, `taker=exchange` | target signed `takerOrder` | yes |
| `maker=target`, `taker=other` | target maker order | yes |
| `maker=other`, `taker=target` | target took against a counterparty maker | no |

The corrected rule is applied per transaction. A target-signed taker order
emits `maker=target` but is still a taker order; a target taking against a
counterparty maker emits `maker=other` and must not be counted as a target order
hash.

## 3. Data

- CTFExchange: `0xe2222d279d744050d28e00520010520000310f59`;
- event:
  `OrderFilled(bytes32,address,address,uint8,uint256,uint256,uint256,uint256,bytes32,bytes32)`;
- sample: 2026-10-27..11-03;
- activity rows: 46,064 target BUY/SELL rows;
- block range: 96,235,797..96,696,707;
- logs fetched with `eth_getLogs`, filtered by target as maker and taker;
- sample-mapped fills: 48,134;
- target-owned orders: **44,560** (maker **34,946**, taker **9,614**);
- target-order fills: **46,065** (maker **36,451**, taker **9,614**);
- counterparty taker fills whose order hash is not a target order: **2,069**;
- target-order shares: maker **161,496.856796**, taker **92,448.656599**.

Unmapped logs outside the activity sample (mostly boundary or non-trade
inventory operations) are discarded and reported as `raw_unmapped_fills`.

## 4. Price integrity

The on-chain amount ratio was compared with the target activity price:

- per-fill matches: **48,133 / 48,134**;
- per-fill mismatches: **1**, resolved by same-tx/side VWAP;
- unresolved: **0**;
- max absolute per-fill delta: **0.011494**;
- 41,648 same-tx/side VWAP groups matched;
- 106 VWAP groups had multiple activity prices and are reported separately,
  not silently treated as exact single-fill matches.

The single mismatch is a target-taker fill whose activity row aggregated
multiple fills at a VWAP; the per-tx/side VWAP resolves it.

## 5. Lifecycle results

| metric | value |
|---|---:|
| target-owned BUY orders | 44,560 |
| single-fill orders | 43,133 (96.80%) |
| multi-fill orders | 1,427 (3.20%) |
| multi-transaction orders | 1,427 (100% of multi-fill) |
| same-price multi-fill orders | 899 (63.0%) |
| fill-count distribution | 1: 43,133; 2: 1,357; 3: 63; 4: 6; 5: 1 |
| multi-fill duration p50 | **1s** |
| multi-fill duration p90 | **27.4s** |
| multi-fill duration p95 | **84s** |
| multi-fill duration max | **251s** |
| multi-fill price change p50 | **0.0** |
| multi-fill price change max | **0.0000217** |

All multi-fill orders are maker orders. Taker orders in this sample are
single-fill. The median multi-fill order is fully observed within one second;
90% are done within 27.4 seconds. The fill price is effectively constant across
partial fills.

## 6. Interpretation

### Supported

1. The target-owned BUY stream is overwhelmingly one-fill.
2. Only 3.2% receive additional fills, and those are maker orders that finish
   on a one-second to sub-five-minute horizon.
3. A 30-second delayed copy misses the entire multi-fill window for most
   target orders.
4. The target's own maker orders are not exposed as a stream of repeated
   fills that a public follower can join after the first print.
5. The activity-to-onchain price mapping is essentially exact after using
   same-tx/side VWAP, so the negative execution results are not caused by a
   broken fill-price join.
6. A material taker branch exists: 9,614 target-owned taker orders and 9,614
   taker fills. It must not be reclassified as maker activity.

### Not supported

- exact order submission time;
- cancellation or replace behavior;
- queue position;
- whether the target was the first order at a price level;
- any claim that placing the same order before the target would have filled.

## 7. Decision

**Stage Q is a data-lifecycle audit, not a strategy.** It closes the
"follow the target's fill with a passive order" branch: 96.8% of target-owned
orders have no second fill, and the remaining maker orders finish before a
delayed follower can reasonably react.

The next valid step is either (a) obtain account-level order submission /
cancel / queue data, or (b) use the recovered original order parameters to
study target order selection rather than inventing a MERGE alpha.

## 8. Artifacts

- `stage_q_order_lifecycle_corrected_2026-10-27_11-03/README.md`
- `stage_q_order_lifecycle_corrected_2026-10-27_11-03/result.json`
- `stage_q_order_lifecycle_corrected_2026-10-27_11-03/fills.jsonl`
- `stage_q_order_lifecycle_corrected_2026-10-27_11-03/orders.jsonl`
- `scripts/target_order_lifecycle_audit.py`
- `scripts/target_order_role_audit.py`
- `scripts/reclassify_target_order_lifecycle.py`
- `scripts/reclassify_target_order_role_audit.py`
