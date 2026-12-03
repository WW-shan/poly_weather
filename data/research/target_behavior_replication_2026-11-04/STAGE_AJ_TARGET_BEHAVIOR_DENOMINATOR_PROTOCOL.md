# Stage AJ — Authoritative Target Behavior Denominator Protocol

- **Status:** retrospective observation audit; no alpha hypothesis; **NO-GO**.
- **Target:** `0x496f76BD5cf4C2819C710aE90Ed1C84B2dc6FA5D`.
- **Source run:** Stage AI formal, **INVALIDATED for strategy/PnL**.
- **Production:** **NO-GO / no real money / no leverage**.
- **Reproducer:** `scripts/target_behavior_denominator.py`.
- **Independent auditor:** `scripts/audit_target_behavior_denominator.py`.

## Question

Stage AI observed only 398 of 819 target fill rows. The pending subset must
not be treated as a random sample. This stage asks:

1. Can every target fill row in the fixed block range be rejoined to its
   original `matchOrders` order parameters?
2. How biased is the pending-observable subset at the transaction, order,
   condition, and pair-completion levels?
3. What target action geometry is stable enough to justify the next strategy
   experiment?

This stage does not add a trading rule and does not estimate PnL.

## Authoritative denominator

- Source: `stage_ai_formal_20261105T202318Z`.
- Block range: `96,803,184..96,812,906` inclusive of the mined boundary.
- Inclusion: target-owned `OrderFilled` rows returned by the independent
  target-log scan.
- Unit: one `(tx, order_hash, role)` fill row.
- Unique order unit: aggregate all partial fills by `order_hash`.
- Excluded: target orders present in unmined transactions, failed
  transactions, counterparty-owned orders, and target-as-taker fills against a
  counterparty maker order.

Every included fill row must satisfy:

- successful mined transaction context from the source scan;
- decoded target-owned `matchOrders` order at the same transaction and role;
- decoded fill amount equal to the event `maker_amount`;
- side, token, condition, and role equality;
- a block timestamp from the fixed block denominator.

The pending observer's missing rows are not imputed as unfilled intent.

## Observation comparison

The pending subset is the set of source signals with `receipt_ok=true` and
`target_fill_reconciled=true`. Coverage is reported separately for:

- fill rows;
- unique orders;
- transactions;
- conditions;
- conditions with both YES and NO BUY inventory in the full denominator;
- pair-cost direction relative to `1.00`.

No price, role, size, city, or outcome filter is applied.

## Target action accounting

All observed and missed fills are ordered by `(block_number, tx_index,
log_index, order_hash)`. For each condition:

- sum BUY shares and cash by leg;
- compute leg VWAPs;
- define gross paired shares as `min(yes_buy_shares, no_buy_shares)`;
- define pair cost as `yes_vwap + no_vwap`;
- define gross pair lock as `paired_shares * (1 - pair_cost)`.

Gross pair lock is an accounting identity over realized BUY fills. It excludes
fees, settlement outcomes, queue position, cancel/replace behavior, and
capital cost. It is not strategy PnL.

## Audit requirements

- every source fill key is unique;
- every source fill key is decoded exactly once;
- every action row matches its decoded fill amount and token;
- observed flags match the source reconciliation signals;
- causal action ordering is exact;
- condition and observed-condition ledgers recompute exactly;
- unmined target attempts are exported separately and excluded from the
  denominator;
- no order, cancel, merge, conversion, redeem, live-account signature, or
  production credential is used;
- independent audit must return `ok=true`.

## Decision labels

- `AUTHORITATIVE_DENOMINATOR_AUDITED`: all data and independent checks pass.
- `AUDIT_FAILED`: any completeness, reconciliation, ordering, or hash check
  fails.

Neither label authorizes production. A valid denominator is a prerequisite for
strategy evidence, not evidence of profitability.
