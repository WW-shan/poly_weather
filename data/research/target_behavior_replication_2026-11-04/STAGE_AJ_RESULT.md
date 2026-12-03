# Stage AJ — Authoritative Target Behavior Denominator Result

- **Date:** 2026-11-06
- **Status:** `AUTHORITATIVE_DENOMINATOR_AUDITED`; production **NO-GO**.
- **Source artifact:** `stage_ai_formal_20261105T202318Z/`, which remains
  invalid for strategy and PnL.
- **Artifact:** `stage_aj_authoritative_denominator_2026-11-06/`
- **Protocol:** `STAGE_AJ_TARGET_BEHAVIOR_DENOMINATOR_PROTOCOL.md`
- **Spec:** `docs/superpowers/specs/2026-11-06-stage-aj-authoritative-target-behavior-denominator-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-06-stage-aj-authoritative-target-behavior-denominator.md`
- **Reproducer:** `scripts/target_behavior_denominator.py`
- **Independent auditor:** `scripts/audit_target_behavior_denominator.py`
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**

## 1. Data completeness

The fixed Stage AI block range contains:

| measure | result |
|---|---:|
| target fill rows | **819** |
| unique target orders | **788** |
| target `matchOrders` transactions | **730** |
| decoded target-owned order keys | **830** |
| decoded fill keys | **819** |
| unmined target attempts, excluded | **11** |
| conditions | **241** |
| block timestamps resolved | **612 / 612** |
| transaction decode errors | **0** |
| fill amount mismatches | **0** |

Of the 730 fill transactions, 367 were already captured by the Stage AI
artifact and 374 missing transactions were fetched from public Polygon RPC;
356 overlap the captured set. The resulting transaction union decodes every
one of the 819 fill rows without a fallback or imputation.

The 31 multi-fill orders remain visible at both levels: 819 fill rows and 788
unique orders. There are 12 orders with one observed and one missed partial
fill, so order-level coverage cannot simply replace event-level coverage.

## 2. Pending-feed selection bias

| unit | observed | denominator | coverage |
|---|---:|---:|---:|
| fill rows | 398 | 819 | **48.60%** |
| unique orders, any partial observed | 389 | 788 | **49.37%** |
| fully observed unique orders | 377 | 788 | 47.84% |
| conditions | 168 | 241 | **69.71%** |
| fully unobserved conditions | 73 | 241 | 30.29% |

Pending coverage is transaction-shaped: **356 transactions are fully
observed, 374 are completely absent, and 0 are mixed**. This is not a random
order-level sample. Twelve multi-fill orders are split only because their
partial fills occur in different transactions.

The bias is material for any strategy that depends on pair assembly:

| pair-completion state | conditions |
|---|---:|
| full two-leg conditions | **57** |
| visible as two-leg in the pending subset | **32** |
| full two-leg but visible as only one leg | **16** |
| full two-leg but entirely absent | **9** |
| pair-completion coverage | **56.14%** |

The observed subset therefore identifies only 32 of 57 completed two-leg
conditions. Using it directly would turn 25 completed pairs into either a
single leg or no observation.

Category coverage is also uneven:

- `taker/yes`: **15 / 50 = 30.00%**;
- `taker/no`: **25 / 45 = 55.56%**;
- maker branches: approximately **49.4%**;
- price `0.90–1.00`: **23 / 64 = 35.94%**;
- original size `10–25` shares: **3 / 13 = 23.08%**;
- order age `<=10s`: **106 / 242 = 43.80%**.

The observed subset is not representative of high-price, larger, or
taker/YES target flow. Pair-cost changes on the 32 jointly visible pair
conditions have median `0.00`, p10 `-1.98c`, and p90 `+2.93c`; two conditions
cross the `1.00` pair-cost boundary. Price conclusions are therefore more
stable than completion conclusions, but neither is free of selection bias.

## 3. Realized target behavior

The full denominator is all BUY:

| branch | fills |
|---|---:|
| maker/no | 432 |
| maker/yes | 292 |
| taker/no | 45 |
| taker/yes | 50 |

Realized fills total **$2,011.34 cash**, **4,130.14 shares**, and **$4.00 of
source-order fees**. There are 57 two-leg conditions and 184 one-leg
conditions.

Gross pair accounting over realized fills:

| measure | result |
|---|---:|
| paired shares | **485.54** |
| pair-cost median | **0.96659** |
| pair-cost p10 / p90 | 0.90009 / 1.03467 |
| gross pair lock before fees/settlement | **+$26.17** |
| positive / negative / zero pair conditions | 47 / 9 / 1 |

Pair completion is not an instant-copy event:

| first-leg to first-opposite-leg path | conditions |
|---|---:|
| maker → maker | **42** |
| taker → maker | 9 |
| maker → taker | 5 |
| taker → taker | 1 |

The median first-to-opposite gap is **3,744 seconds (62.4 minutes)**; p90 is
9,412 seconds. Target order ages at fill range from 1.21s to 301.80s, median
32.96s, but the signed order timestamp is not an observable placement time.

## 4. Audit

The independent auditor re-decoded the source transactions and recomputed the
action and condition ledgers without importing the producer:

- **28 / 28 checks passed**;
- **819** action rows verified;
- **788** unique orders verified;
- **241** condition ledger rows recomputed;
- **57** full two-leg conditions recomputed;
- **32** observed two-leg conditions recomputed;
- **0** source decode errors;
- **11** unmined attempts excluded from the denominator;
- source hashes valid;
- zero submissions and zero live-account signatures.

The independent audit is `AUDIT.json`; the producer summary is `SUMMARY.json`.

## 5. Supported conclusions

1. The full Stage AI block-range target order flow is now decoded and
   reconciled, independent of pending-feed coverage.
2. Pending-feed coverage is transaction-shaped and severely biased for pair
   completion, high-price orders, larger orders, and taker/YES orders.
3. The target's measured behavior is predominantly passive BUY inventory
   assembly: 88.4% maker fills and 73.7% of two-leg conditions completed via a
   maker→maker path.
4. Immediate taker copying is structurally mismatched with a target whose
   two-leg completion usually develops over tens of minutes.
5. Stage AI's 48.60% observed subset cannot support selection-biased fill or
   PnL claims.

## 6. Not supported

- target or copy profitability;
- settlement outcomes for the Stage AI sample;
- the executability or durability of the **+$26.17** gross pair lock;
- exact target quote placement, cancellation, or queue priority;
- the claim that missed orders were copyable;
- any new price, role, size, city, or outcome filter.

## 7. Decision

Stage AJ provides the authoritative denominator needed to audit future
observers and to stop treating the pending-visible half as target behavior. It
does not promote the Stage AI copy run and does not authorize live trading.

The next strategy work must account for the target's passive pair-assembly
geometry. A credible next experiment needs either:

1. a complete observable order-lifecycle/queue source for the target's resting
   orders; or
2. a stated passive-pair execution model calibrated against public book and
   trade data, with queue competition tested out of sample.

Another immediate-copy tuning pass on the same biased subset is not valid.
