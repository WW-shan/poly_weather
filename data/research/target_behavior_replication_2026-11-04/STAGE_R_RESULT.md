# Stage R — matchOrders calldata order-parameter audit

- **Date:** 2026-11-05
- **Status:** public calldata audit; no PnL.
- **Production:** NO-GO.
- **Target:** `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- **Exchange:** `0xe2222d279d744050d28e00520010520000310f59`
- **Reproducer:** `scripts/target_match_calldata_audit.py`
- **Tests:** `scripts/test_ctf_match_calldata.py`,
  `scripts/test_target_match_calldata_audit.py`

## 1. Question

Stage Q recovered order hashes and fill lifecycles from `OrderFilled`, but not
the original order parameters. Can the `matchOrders` calldata recover the
target-signed maker/taker order amount, token, side, signature type, signed
timestamp, and fill fraction without assuming that the event maker topic
identifies the target as maker?

## 2. Sample

The audit uses the corrected Stage-Q population and a deterministic sample:

- all **1,427** multi-fill target orders;
- **250** single-fill orders per UTC day;
- **3,427 orders** total;
- **4,881 unique transactions**;
- all transactions fetched and decoded;
- order hash / fill amount / fee / condition / token / side / role checks:
  **3,427 / 3,427**;
- unresolved errors: **0**.

The sample is intentionally enriched for multi-fill orders. Use the Stage-Q
population for role mix and the calldata sample for original parameters and
fill fractions.

## 3. Population role accounting

Stage-Q corrected population:

| metric | maker | taker |
|---|---:|---:|
| target-owned orders | 34,946 | 9,614 |
| target-order fills | 36,451 | 9,614 |
| target-order shares | 161,496.856796 | 92,448.656599 |

The **2,069** counterparty taker fills are not target order hashes and are not
counted as target orders.

## 4. Calldata sample

| role | orders | exact full | partial | fill fraction p50 | signed age p50 | original shares p50 | target fee |
|---|---:|---:|---:|---:|---:|---:|---:|
| maker | 2,997 | 2,115 | 882 | 1.0 | 38.677s | 5.0 | 0 |
| taker | 430 | 237 | 193 | 1.0 | 2.297s | 8.0 | 4.97482 |

Maker original shares min / p50 / max are all **5.0**. Taker original shares
are variable; p50 is **8.0**. Maker orders show the multi-fill lifecycle;
taker orders in this sample are single-fill.

## 5. Interpretation

### Supported

1. The target's normal maker branch is structurally a **5-share** order, not a
   variable-size taker order.
2. The target also has a separate taker branch with variable size and visible
   taker fees.
3. A signed-order timestamp is not a submission timestamp; the maker signed-age
   median is a timing clue, not proof of when the order entered the book.
4. Partial fills cannot be interpreted as cancellation. They only compare the
   original order amount with observed cumulative fills.

### Not supported

- exact submission time;
- cancellation/replace behavior;
- queue position;
- whether the target was first at a price level;
- any positive PnL claim.

## 6. Decision

Stage R is a **descriptive order-parameter audit**. It establishes the fixed
5-share maker branch and the separate variable-size taker branch. It does not
authorize a live or paper strategy.

## 7. Artifacts

- `stage_r_match_calldata_2026-10-27_11-03/README.md`
- `stage_r_match_calldata_2026-10-27_11-03/result.json`
- `stage_r_match_calldata_2026-10-27_11-03/orders.jsonl`
- `scripts/ctf_match_calldata.py`
- `scripts/target_match_calldata_audit.py`
