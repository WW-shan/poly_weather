# D40 Target-Taker Execution — Phase 5

- **Status:** PREREGISTERED; not run
- **Production:** NO-GO
- **Live orders signed/submitted:** 0 / 0
- **Parent protocol:** `../phase2_taker_execution_20261125T042841Z/PROTOCOL.md`

## Scope

This is a new, non-overlapping forward execution experiment on the admitted
public L2 session
`d40f8e08439548d68320276488001c27` (`2026-11-28T09:45:17Z` through
`2026-11-28T12:45:10Z`). It asks whether the previously frozen target-taker
branch produces enough causal public-depth fills in this later window.

It is not a PnL test and does not use settlement outcomes.

## Signal rule

Use target-owned taker orders from the public CTFExchange order lifecycle:

```text
BUY
YES
target VWAP < 0.30
no prior target maker order in the same condition within 1 hour
```

The 1-hour prior-maker test uses target-owned orders from the exact d40 activity
window. A target-as-taker fill against another maker is not a target-owned order
and must not enter the signal set.

## Decision and execution

- Signal timestamp: first target fill timestamp from the public order lifecycle.
- Primary decision delay: 30 seconds.
- Diagnostic delays: 5, 15 and 60 seconds; never used to choose the branch.
- Book: latest d40 public L2 state whose `last_applied_received_ts` and
  `last_applied_server_ts` are both no later than the decision timestamp.
- Book state must be ready, full-depth and non-synthetic.
- Price: visible ask + one tick, capped at 1 cent adverse slippage versus target
  VWAP.
- Size: target observed shares, capped by shared visible depth for the exact
  condition, side and book snapshot.
- Fill semantics: FOK within the fixed limit and visible causal depth.
- Inventory: select-only; no MERGE or CONVERSION.
- Fees: point-in-time public Weather fee schedule; report zero-fee and 1c/share
  stress separately.

## Frozen gates

| gate | threshold |
|---|---:|
| request coverage | >= 50% |
| fills | >= 100 |
| fee schedule coverage | 100% of evaluated requests |
| causal book/depth reconciliation | 100% of fills |
| limit and shared-depth audit | 100% |

If the fill count is below 100, the verdict is `DATA_INCOMPLETE_SAMPLE`. No
threshold may be relaxed after seeing the result.

## Prohibitions

- No credentials, private APIs, order signing or submission.
- No settlement or future-price inference.
- No maker-queue claim.
- No parameter search or post-result tuning.
- No production or paper promotion.
