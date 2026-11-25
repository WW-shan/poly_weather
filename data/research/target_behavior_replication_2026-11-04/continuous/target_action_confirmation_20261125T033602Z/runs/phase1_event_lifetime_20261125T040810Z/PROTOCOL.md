# Phase 1 — Event-Lifetime Behavior Confirmation

- **Mission:** `target_action_confirmation_20261125T033602Z`
- **Status:** `PLANNED`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Credentials read:** no

## Question

For the 47 frozen ee9d trade-reconciled events, can a full event-lifetime
activity ledger prove zero opening inventory and replay every target action to
the ee9d stop, and do the frozen Stage C MERGE/CONVERSION rules reproduce the
target's endogenous inventory operations on this new sample?

## Population and inputs

- target: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- CTF Exchange v2: `0xe2222d279d744050d28e00520010520000310f59`
- frozen events: 47, from `../phase0_overlap_20261125T033602Z/PHASE1_EVENTS.tsv`
- activity stop: `2026-11-25T01:16:00Z` (`1795569360.3717859`)
- public L2 session: `ee9dd64dfeaa4d1ebbfafad8cf64bdf2`

Gamma metadata is fetched for every event. Activity collection begins one hour
before the earliest event-creation timestamp. A zero opening balance is accepted
only when every event's first target action is at or after that event's creation.

## Integrity gates

1. Metadata covers 47/47 events with explicit ladder indices.
2. Activity receipt is cursor-complete with no missing window.
3. All 498 Phase 0 trade fingerprints remain present.
4. Every activity row maps to an event condition and an on-chain transaction position.
5. Every conversion is decoded against the same negRiskMarketID.
6. No negative inventory, missing conversion, unknown condition or unresolved ordering.
7. Same-second actions are ordered by `(block_number, transaction_index)`.

## Frozen behavior gate

The single Stage C evaluation runs once on all inventory-complete events:

| metric | threshold |
|---|---:|
| inventory-complete evaluable events | >= 30 |
| MERGE exact condition + size | >= 90% |
| CONVERSION bits exact | >= 80% |
| CONVERSION amount exact | >= 80% |
| CONVERSION bits + amount exact | >= 50% |
| endogenous action type exact | >= 99% |
| post-conversion selected-bucket merge share | >= 95% |
| conditional inventory-path cosine | >= 99% |

MERGE selects the largest matched YES/NO condition and sweeps the full matched
amount, minimum 1 share. CONVERSION searches all positive NO balances as
thresholds, selects all conditions at or above the threshold, uses the minimum
selected NO as the amount, and maximizes immediate post-conversion mergeable
inventory with decreasing amount and deterministic lower-index tie-breaks. No
threshold may be changed after the run.

## Stop rules

- Any source-integrity failure is retained as `DATA_INCOMPLETE` or `INVALIDATED`.
- Fewer than 30 clean events cannot pass the behavior gate.
- A valid but below-threshold behavior run is `REJECTED`.
- Passing this gate authorizes only Phase 2's selected taker-execution audit, not
  PnL, paper trading or production.
- Exact own-order placement, cancel/replace, queue position and private fee
  receipts remain `DATA_BLOCKED`.
