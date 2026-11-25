# Target Action Confirmation — Phase 0

- **Mission ID:** `target_action_confirmation_20261125T033602Z`
- **Mode:** `target-behavior-research` / recover → audit
- **Status:** RUNNING
- **Production:** NO-GO
- **Orders submitted:** 0
- **Live-account orders signed:** 0

## Requirement

The user said `可以，开始吧` after this proposed next step:

> First run a bounded read-only overlap audit using the target wallet activity,
> the CTFExchange OrderFilled logs, and the admitted ee9d full-depth L2 window.

This starts Phase 0 only. It does not authorize a strategy run, PnL claim,
paper arm, production use, or live order.

## Effect

Produce a fail-closed, independently checkable verdict on whether the target
wallet has enough traceable activity in the admitted ee9d window to support a
later conditional behavior replay. The verdict may be `PASS_OVERLAP`,
`PARTIAL_OVERLAP`, `NO_OVERLAP`, or `DATA_BLOCKED`; all outcomes are valid
research results.

## Primary decision

- Target: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`
- CTF Exchange v2: `0xe2222d279d744050d28e00520010520000310f59`
- Window: `2026-11-24T22:16:07Z` through `2026-11-25T01:16:00Z`
  (`1795558567.799967` .. `1795569360.3717859`)
- L2 session: `ee9dd64dfeaa4d1ebbfafad8cf64bdf2`
- L2 universe: 476 conditions / 952 tokens
- L2 universe SHA-256:
  `a20ddc6a52bc3859ae9317aac6ea4bb27ff5550d89371f626b4c3d0bdfcbc929`

## Evidence gates for Phase 0

1. Target wallet activity is fetched with an opaque-cursor completeness proof,
   exact window bounds and immutable SHA-256.
2. On-chain target-related OrderFilled rows are decoded from the exact CTF
   Exchange contract and receipt-verified.
3. Activity rows, on-chain fills and target order roles reconcile without
   silent omissions; role correction follows the whole-transaction rule.
4. Target fill tokens are mapped to the ee9d condition/token universe.
5. At least 30 inventory-complete target events and a nonzero target-owned
   order sample are required to call the window sufficient for Phase 1.
6. Every join records its time authority and availability boundary.

## Point-in-time and leakage rules

- Activity API timestamps are not treated as decision-time availability.
- On-chain block time/receipt inclusion is the fill-time authority.
- L2 state must be available by its received timestamp; a book whose server
  timestamp/state postdates the decision cannot be used.
- Side comes from the decoded order/fill, never from realized price.
- Activity API is used for reconciliation and inventory accounting, not as a
  retroactive signal.
- No later settlement, final winner, future inventory, or post-window book may
  enter the overlap classification.
- `ml4t-point-in-time`, `ml4t-lookahead-bias` and `ml4t-data-leakage` changed
  this design by requiring separate event/fill/availability clocks.

## Scope

Read-only public activity API, public Polygon RPC, public CTF Exchange logs,
local admitted L2 tape, local condition/token snapshots. No credentials, no
private APIs, no order signing/submission, no live/paper execution.

## Stop rules

- Stop after a verified Phase 0 overlap verdict.
- If the API or RPC is unavailable, preserve the failure and return
  `DATA_BLOCKED`.
- If the target has insufficient in-scope activity, do not force the ee9d
  window; record `PARTIAL_OVERLAP` or `NO_OVERLAP` and define a new target-active
  window as the next decision.
