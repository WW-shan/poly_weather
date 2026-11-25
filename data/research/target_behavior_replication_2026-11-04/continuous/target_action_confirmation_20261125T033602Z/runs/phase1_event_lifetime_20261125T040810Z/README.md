# Phase 1 — Event-Lifetime Behavior Confirmation

- **Status:** `PHASE1_COMPLETE_BEHAVIOR_GATE_PASSED`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Independent audit:** **PASS**

## Result

All **47/47** frozen events have a complete event-lifetime activity ledger, a
proven pre-creation collection boundary, public-chain transaction ordering, and
fully decoded conversions.

| item | value |
|---|---:|
| all target activity rows fetched | 13,369 |
| scoped activity rows | 4,587 |
| TRADE / MERGE / CONVERSION | 3,399 / 935 / 253 |
| decoded conversions | 253 / 253 |
| transaction positions | 4,125 / 4,125 |
| inventory-complete events | 47 / 47 |
| replay errors | 0 |
| negative balances | 0 |
| Phase 0 trade fingerprints retained | 498 / 498 |

At the ee9d stop the complete ledger contains 16,521.050844 YES shares and
1,145.928204 NO shares across 47 events. All 47 events are net YES.

## Frozen Stage C gate

| metric | observed | threshold |
|---|---:|---:|
| evaluable inventory-complete events | 47 | >= 30 |
| MERGE exact condition + size | 92.51% | >= 90% |
| CONVERSION bits exact | 92.49% | >= 80% |
| CONVERSION amount exact | 89.72% | >= 80% |
| CONVERSION bits + amount exact | 89.72% | >= 50% |
| endogenous action type exact | 99.92% | >= 99% |
| post-conversion selected merge share | 100.00% | >= 95% |
| inventory-path cosine | 99.795% | >= 99% |

The behavior gate passed on the single frozen evaluation. The built-in script
label remains `EXPLORATORY_NOT_PREREGISTERED`; the separate preregistered
behavior gate is the decision artifact and was independently recomputed.

## Boundary

This is conditional behavior replication. BUY and REDEEM timestamps are
exogenous. MERGE and CONVERSION are inventory operations, not alpha. Exact own
order placement, cancel/replace, partial maker priority, queue position and
private fee receipts remain `DATA_BLOCKED`. No PnL or settlement was used.
