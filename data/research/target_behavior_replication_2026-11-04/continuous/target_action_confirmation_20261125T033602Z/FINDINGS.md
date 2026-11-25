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
