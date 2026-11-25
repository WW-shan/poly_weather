# Target Action Confirmation — Phases 0–4

- **Mission ID:** `target_action_confirmation_20261125T033602Z`
- **Mode:** `target-behavior-research` / recover → audit
- **Status:** PHASE4_COMPLETE_ECONOMICS_PNL_PENDING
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
5. At least 30 **trade-reconciled** target events and a nonzero target-owned
   order sample are required to call the window sufficient for Phase 1.
   Inventory completeness is *not* claimed in Phase 0; it requires the full
   event lifecycle in Phase 1.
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


## Pre-result clarification — 2026-11-25T03:51:03Z

Phase 0 uses **trade-reconciled events** as its feasibility denominator. A
trade-reconciled event has at least one in-scope target activity trade and every
such activity row maps to a decoded on-chain fill. This is not an
inventory-complete claim. Full event inventory reconciliation, including
pre-window positions, MERGE, CONVERSION and REDEEM, belongs to Phase 1.

This clarification does not relax any fill, role, token, time or universe
check. It prevents a feasibility result from being mislabeled as behavior
replication.

## Phase 0 completion — 2026-11-25T03:54:03Z

Verdict: **PASS_OVERLAP**. The target was active throughout ee9d. The exact
window contains 1,062 activity rows, 741 trades, 528 in-scope target fills,
488 target-owned orders, 116 conditions and 150 tokens; all in-scope trade
keys reconcile and all in-scope fills have block timestamps within the session.

The frozen Phase 1 population is 47 trade-reconciled events. Inventory
completeness is deliberately not claimed until full event-lifetime activity
and operation decoding are complete.

## Authorized continuation — Phases 1–4

On 2026-11-25 the user explicitly authorized executing Phases 1–4 in order:
build the event-lifetime ledger for the 47 ee9d-eligible events, reconstruct
stop inventory, test the frozen Stage C rules, run the selected behavior and
taker-execution gates, and produce event-level economic/holdout verdicts where
data permits. The invariants remain: exact own-order lifecycle, cancel/replace,
queue and private fees are **DATA_BLOCKED**; production is **NO-GO**; no order
may be signed or submitted.

### Phase 1 checkpoint — behavior gate passed

- 47/47 events inventory-complete from a pre-creation collection boundary.
- 4,587 scoped activity rows; 253/253 conversions decoded; zero ledger errors and zero negative balances.
- Stage C: MERGE exact 92.51%, conversion bits 92.49%, amount 89.72%, action type 99.92%, post-conversion merge 100%, inventory cosine 99.795%.
- Independent audit: PASS, zero failed checks.
- Production remains NO-GO; own order lifecycle and queue remain DATA_BLOCKED, and no live order was signed or submitted.

### Phase 2 checkpoint — DATA_INCOMPLETE_SAMPLE

The selected fresh-cheap YES target-taker branch was frozen before execution.
At 30 seconds it produced 47 signals, 34 causal full-depth books, 11 fills,
$6.085539 buy notional and $0.057750 public Weather fee. The frozen 100-fill
gate was not met; this is `DATA_INCOMPLETE_SAMPLE`, not a pass or a rejection.


### Phase 4 completion — PNL_PENDING — 2026-11-25T04:53:37Z

The frozen outcome audit used only the 11 authoritative 30-second selected
branch fills, covering four conditions across three events. None of the four
conditions had ended by the 04:53:37Z audit time (all end at 12:00:00Z), and none
was present in the strict verified settlement map.

- Official settlement coverage: 0/4 conditions and 0/11 fills.
- Resolved-only PnL: unavailable; no outcome was inferred from market prices.
- Unresolved zero/full-payout bounds: -$6.14328918 / $121.22586382.
- Zero-fee bounds: -$6.08553918 / $121.28361382.
- 1c/share fee stress: -$7.35923071 / $120.00992229.
- Target-reference versus copied-fill cost separation: $0.45513918 total, or
  0.357339c/share; every fill was within the frozen 1c/share limit.
- Cost concentration: top condition and top event are both 48.82% of cash cost.
- The execution branch remains `DATA_INCOMPLETE_SAMPLE` at 11/100 fills.
- Behavior is `BEHAVIOR_HOLDOUT_PASSED_ONCE`; the one-use confirmation has been
  consumed and no untouched economic confirmation remains.
- Independent audit: PASS, zero failed checks.
- Production is NO-GO. Orders submitted/signed: 0/0. Exact own-order
  lifecycle, cancel/replace, queue priority, partial maker priority and private
  fees remain DATA_BLOCKED.
