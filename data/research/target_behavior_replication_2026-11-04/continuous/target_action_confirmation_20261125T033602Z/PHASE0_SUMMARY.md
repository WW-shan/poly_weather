# Phase 0 — Target/L2 overlap

- **Status:** `PASS_OVERLAP`
- **Independent audit:** PASS, 0 failed checks
- **Production:** NO-GO
- **Orders submitted:** 0

## Result

| Metric | Value |
|---|---:|
| Target activity rows | 1,062 |
| Target trades | 741 |
| In-scope activity rows | 684 |
| In-scope activity trades | 498 |
| Total decoded fills | 786 |
| In-scope fills | 528 |
| Target-owned order fills | 498 |
| Target-owned orders | 488 |
| Counterparty-taker fills | 30 |
| In-scope conditions | 116 |
| In-scope tokens | 150 |
| Fill shares | 3,132.077969 |
| Raw fee units / USDC | 777,180 / $0.77718 |
| Events | 54 |
| Trade-reconciled Phase 1 events | 47 |

All 528 in-scope fills have Polygon block timestamps within the exact ee9d
window. All 498 in-scope activity trade keys map to decoded fills; there are
zero unmatched activity trade rows and zero unmatched in-scope fill rows.
The 7 non-eligible events are REDEEM-only activity and are kept separate.

## Boundary

Phase 0 proves overlap and trade reconciliation. It does not claim inventory
completeness, order placement, cancellation, queue priority, execution,
settlement, or PnL. Phase 1 must use full event-lifetime activity and decode
MERGE/CONVERSION/REDEEM before applying the frozen Stage C rules.

## Primary evidence

- `PHASE0_RESULT.json`
- `PHASE0_INDEPENDENT_AUDIT.json`
- `FILLS_PIT.jsonl`
- `EVENT_RECONCILIATION.jsonl`
- `TARGET_FILLS_EE9D.jsonl`
- `TARGET_ORDERS_EE9D.jsonl`
