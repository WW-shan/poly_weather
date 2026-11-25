# Next action

Phase 1 passed. Proceed to Phase 2: freeze and run the selected target-owned
taker execution gate on the ee9d full-depth L2 session.

Required boundary:

1. Use only target-owned taker orders from the new ee9d evidence.
2. Use Polygon block/receipt availability as the signal-time authority.
3. Replay only public L2 states whose local receive and server timestamps were already available at decision time.
4. Apply explicit detection delay, tick rounding, visible-depth sharing, adverse-slippage cap and point-in-time public fee schedule.
5. Report maker separately as descriptive bounds only; exact own placement, cancel/replace, partial maker priority and queue remain **DATA_BLOCKED**.
6. Do not use settlement outcomes or PnL to select a branch.
7. Do not submit or sign an order. Production remains **NO-GO**.
