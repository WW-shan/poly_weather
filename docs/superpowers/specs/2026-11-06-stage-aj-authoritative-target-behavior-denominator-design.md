# Stage AJ — Authoritative Target Behavior Denominator Design

- **Date:** 2026-11-06
- **Status:** approved by the standing objective; research-only.
- **Production:** **NO-GO / no real money / no leverage**.
- **Protocol:** `data/research/target_behavior_replication_2026-11-04/STAGE_AJ_TARGET_BEHAVIOR_DENOMINATOR_PROTOCOL.md`

## Intent

Stage AI proved that the public pending observer missed more than half of the
target's realized orders, but its audit boundary treated missing cache
snapshots on legitimate non-attempt prechecks as a failure. Fixing that audit
bug does not make the observed subset representative.

Stage AJ creates a second evidence layer:

1. an authoritative, chain-derived denominator for the exact Stage AI block
   range;
2. a direct measurement of how the pending-visible subset differs from that
   denominator;
3. a causal target inventory description that can guide the next strategy
   experiment without inventing a merge-only success case.

## Goals

- decode every target-owned order in every target `matchOrders` transaction;
- reconcile every stored target `OrderFilled` row to the decoded order;
- preserve both fill-row and unique-order coverage;
- measure condition and pair-completion selection bias;
- reconstruct gross realized BUY pair inventory by condition;
- export all evidence, source hashes, and independent audit results;
- keep zero real submissions and zero live-account signatures.

## Non-goals

- no new entry filter;
- no strategy PnL claim;
- no settlement imputation;
- no claim that public book snapshots reveal the target's resting orders;
- no queue-priority estimate;
- no merge/conversion promotion;
- no live authorization.

## Architecture

### Producer

`scripts/target_behavior_denominator.py`

- loads Stage AI fills, signals, universe, and captured transactions;
- fetches missing target transactions through bounded public RPC batches;
- decodes target-owned `matchOrders` orders with the existing verified ABI
  decoder;
- fails closed on amount, token, role, condition, or timestamp mismatches;
- writes `TARGET_ACTIONS.jsonl`, `TARGET_ORDERS.jsonl`,
  `CONDITION_LEDGER.jsonl`, `OBSERVED_CONDITION_LEDGER.jsonl`,
  `UNFILLED_TARGET_ORDERS.jsonl`, `OBSERVATION_BIAS.json`, `SUMMARY.json`,
  `SOURCE_AUDIT.json`, and `README.md`.

### Independent auditor

`scripts/audit_target_behavior_denominator.py`

- does not import the producer;
- re-decodes the source transactions;
- rebuilds all fill keys and observed keys;
- validates every exported action against the decoded fill amount and source
  reconciliation flag;
- recomputes full and observed condition ledgers;
- verifies source hashes and the zero-submission boundary;
- writes `AUDIT.json`.

## Data semantics

- A **fill row** is `(tx, order_hash, role)` from the target `OrderFilled`
  scan.
- A **unique order** aggregates all partial fills sharing `order_hash`.
- An **observed fill** has `receipt_ok=true` and
  `target_fill_reconciled=true` in the Stage AI signal artifact.
- A **two-leg condition** has positive realized BUY shares on both YES and NO.
- **Gross pair lock** is `min(yes_shares, no_shares) * (1 - yes_vwap -
  no_vwap)` over realized BUY fills. It is not PnL.

## Failure handling

- Missing transaction data: retain the artifact, mark the audit failed, and do
  not impute the fill.
- Decode error: fail the affected key and the whole audit.
- Fill amount mismatch: fail closed; never use the larger or smaller amount.
- Missing block timestamp: fail the timestamp check and do not fabricate time.
- Unmined target order: export separately and exclude from the filled-order
  denominator.

## Acceptance criteria

- all 819 stored target fills decode and reconcile for the Stage AI source;
- independent audit `ok=true`;
- source hashes stable;
- zero submissions and zero live-account signatures;
- condition and pair-completion coverage are reported separately;
- Stage AI remains invalid for strategy/PnL regardless of the denominator
  audit passing.

## Next experiment boundary

No new target-copy variant should be evaluated from the observed subset alone.
The next experiment must either obtain a complete target order-lifecycle source
or explicitly model passive pair quoting with out-of-sample queue competition.
