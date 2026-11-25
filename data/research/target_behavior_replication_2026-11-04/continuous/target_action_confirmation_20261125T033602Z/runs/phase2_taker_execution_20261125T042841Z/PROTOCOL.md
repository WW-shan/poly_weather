# Phase 2 — Selected Target-Taker Execution Gate

- **Status:** `PLANNED`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Behavior precondition:** Phase 1 `BEHAVIOR_GATE_PASSED`

## Selected branch

The selected branch is the prior Stage-T public branch:

```text
target-owned taker order
BUY
YES
target VWAP < 0.30
no prior target maker order in the same condition within 1h
```

The signal time is the Polygon block timestamp of the first target fill plus a
pre-registered 30-second delay. A 5s/15s/60s delay sensitivity is diagnostic;
30s is primary.

## Causal execution

- latest ee9d public L2 state with both local receive time and server time no later than the decision;
- full-depth, ready, non-synthetic book only;
- visible ask + 1 tick, no more than 1c adverse slippage versus target VWAP;
- target observed shares, capped by visible depth;
- shared displayed depth per condition/side/exact book snapshot;
- select-only inventory, no MERGE/CONVERSION;
- point-in-time public Weather fee schedule, with explicit 0 and 1c stress;
- no future book, trade fallback, outcome or PnL information.

## Execution gate

| gate | threshold |
|---|---:|
| request coverage | >= 50% |
| fills | >= 100 |
| fee schedule coverage | 100% of evaluated requests |
| causal book/depth reconciliation | 100% of fills |
| limit and shared-depth audit | 100% |

Settlement coverage, event bootstrap, unresolved bounds and concentration are
Phase 4 economics gates. They are not used to select this execution branch.

## Boundary

Maker behavior is descriptive only. Exact maker placement, cancel/replace,
partial maker priority, own queue position and private fee receipts remain
**DATA_BLOCKED**. No order may be signed or submitted.
