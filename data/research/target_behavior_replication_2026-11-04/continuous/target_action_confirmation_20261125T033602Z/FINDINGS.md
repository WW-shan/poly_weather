# Findings

## Phase 0 start

No result yet. The earlier research established that target side is a fill
outcome, MERGE/CONVERSION are conditional inventory actions, and public maker
queue lifecycle is unobservable. This phase tests only whether the new clean
ee9d L2 window overlaps enough target activity to support a later conditional
action replay.

Current collector `wallet_sync=false`; target activity is not being collected
by the live L2 process. Phase 0 therefore uses a separate bounded read-only
activity snapshot.

## Phase 0 result — PASS_OVERLAP — 2026-11-25T03:54:03Z

- Target activity snapshot: **1,062 unique rows**, cursor exhausted, 3 pages.
- Activity rows in exact ee9d window: **1,062**; target was active throughout.
- Trades: **741**; all observed sides are BUY.
- In-scope activity: **684 rows**, **498 trades**, **225 unique conditions** in the full activity file and **116** conditions with decoded fills.
- On-chain lifecycle: **786 total fills**, **723 target-owned orders** across the broader activity stream.
- ee9d in-scope: **528 fills**, **498 target-owned order fills**, **488 target orders**, **30 counterparty-taker fills**.
- ee9d fill volume: **3,132.077969 shares**, target-order shares **2,861.424475**, raw fee units **777,180** (USDC 6dp **$0.77718**).
- Tokens: **150** unique tokens, all mapped to the **952-token** admitted L2 universe.
- Events: **54** with in-scope activity; **47 trade-reconciled** events qualify for Phase 1; the 7 other events are REDEEM-only and are kept separate.
- Trade reconciliation: **498/498** in-scope activity trade keys map to fills; **0** unmatched activity rows and **0** unmatched in-scope fill rows.
- Point-in-time: all **528/528** in-scope fills have Polygon block timestamps; block times span `1795558580`..`1795569350`, inside the ee9d window. Activity timestamps are reconciliation-only.
- Independent audit: **PASS**, 0 failed checks.

This is a feasibility result. It establishes that the target and the admitted public L2 data overlap materially. It does **not** establish inventory completeness, order placement, cancellation, queue priority, execution economics, or PnL. The 47 eligible events are the frozen Phase 1 candidate population; inventory completeness must be evaluated on the full event lifetime.

## Phase 1 result — BEHAVIOR GATE PASSED — 2026-11-25T04:26:00Z

- All **47/47** events are inventory-complete from a pre-creation collection boundary through the ee9d stop.
- Activity: **4,587** scoped rows; **3,399** trades, **935** MERGEs, **253** CONVERSIONs.
- All **253/253** conversions decoded; **4,125/4,125** activity transactions have public-chain positions; no ambiguous same-transaction inventory group.
- All **498** Phase 0 in-scope trade fingerprints remain present in the event-lifetime scan.
- Ledger: zero errors, zero negative balances. Stop inventory is **16,521.050844 YES** and **1,145.928204 NO** shares; all 47 events are net YES.
- Frozen Stage C: MERGE exact **92.51%**, CONVERSION bits **92.49%**, amount **89.72%**, endogenous type **99.92%**, post-conversion selected merge **100%**, inventory-path cosine **99.795%**.
- The preregistered behavior gate passed on its single evaluation. Independent audit passed with zero failed checks.
- This is conditional inventory behavior only. Exact own-order placement, cancel/replace, queue priority and private fees remain **DATA_BLOCKED**. Production remains **NO-GO**.

## Phase 2 — selected taker execution — DATA_INCOMPLETE_SAMPLE

- Fresh cheap-YES target-taker branch: **47 signals / 16 conditions**.
- At 30 seconds: **34/47 causal full-depth books (72.34%)**, **11 fills**, 127.369153 shares, $6.085539 buy notional and $0.057750 public Weather fee.
- Public fee schedule coverage is **100%**; 5s and 15s produce 14 fills, 60s produces 6; these delay sensitivities are descriptive only.
- Inherited fill gate is 100; the branch returns **DATA_INCOMPLETE_SAMPLE**, not a pass.
- Corrected target-token replay has zero target gaps, zero deltas without a book, zero invalid events, zero crossed books and zero server-time regressions. Global session completeness remains the final-admission authority.
- Independent audit: **PASS**, zero failed checks. No settlement or PnL was read. Production remains **NO-GO**.

## Phase 4 — event economics and holdout — PNL_PENDING

- Population: **11 fills / 4 conditions / 3 events** from the frozen 30-second target-taker branch.
- Official outcomes: **0/4 conditions** were resolved in the strict verified source. All four end at `2026-11-25T12:00:00Z`, after the Phase 4 audit.
- Resolved-only PnL is **unavailable**. No price, accepting status or future-book value was converted into an outcome.
- Public cash at risk is **$6.14328918** (`$6.08553918` buy notional + `$0.05775` public fee).
- Unresolved bounds: zero payout **-$6.14328918**; full payout **$121.22586382**.
- Cost stress: zero fee **-$6.08553918 / $121.28361382**; 1c/share fee **-$7.35923071 / $120.00992229**; 1c/share adverse slippage **-$7.41698071 / $119.95217229**.
- Target-reference versus copied-fill cost separation is **$0.45513918**, or **0.357339c/share**; the maximum recorded fill slippage is 1c/share.
- Concentration is material even before outcomes: the top condition and top event each represent **48.82%** of cash cost. Leave-top-1 bounds are **-$3.14421918 / $62.16493382**.
- The frozen execution sample remains incomplete at **11/100 fills**. Settlement coverage is **0%** versus the 95% reporting gate; economic promotion is blocked.
- Holdout verdict: **BEHAVIOR_HOLDOUT_PASSED_ONCE**; **ECONOMIC_HOLDOUT_NOT_EVALUABLE_PNL_PENDING**; no untouched confirmation remains.
- Independent audit passed with zero failed checks. Production remains **NO-GO**.

- Full regression verification: **3,756 passed, 52 skipped, 0 failed** in 471.34s; no live action or credential read occurred.
