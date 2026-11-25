# Phase 4 — Event-Level Economics And Holdout Audit

## Frozen question

Using only the 11 authoritative 30-second selected-branch fills from Phase 2,
what event-level public-fee economics can be computed from exact official
settlements, and what remains under zero/full-payout bounds?

## Rules

- Every filled request must be `BUY YES` at the Phase 2 recorded fill VWAP.
- Official outcomes come only from the strict verified union map's exact
  opposite-boolean `{yes, no}` object.
- Missing outcomes are not inferred from prices, Gamma status or future tape.
- Unresolved economics reports zero-payout (`net_worst`) and full-payout
  (`net_best`) bounds only.
- Cost diagnostics cover exact public Weather fee, zero fee, 1 cent/share fee
  and 1 cent/share adverse slippage.
- Event and condition concentration use cash cost, with leave-top-N bounds.
- The 100-fill and 95% settlement figures are reporting gates, never tuning
  inputs. Full settlement is required before any economic promotion.
- No live order, credential, signing or submission is permitted.

## Scope boundary

Exact own-order lifecycle, cancel/replace, queue priority, partial maker
priority and private fee receipts remain `DATA_BLOCKED`. Production remains
`NO-GO`.
