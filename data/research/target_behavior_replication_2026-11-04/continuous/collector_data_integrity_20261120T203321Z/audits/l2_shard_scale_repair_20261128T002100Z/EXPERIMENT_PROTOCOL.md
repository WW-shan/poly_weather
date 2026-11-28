# L2 shard-scale repair protocol — 2026-11-28

## Contract

- Requirement: restore new public L2 data usable for bounded backtest use.
- Layer: public execution-data collection; not private order lifecycle, not PnL.
- Primary metric: count of session-integrity failures (`errors`, `gaps`,
  `reconnects`, server-time/stale/superseded counters) during a fixed window.
- Success target: a new natural session with `session_complete=true`,
  `session_clean=true`, all registered tokens ready, complete fees, zero
  gaps/reconnects/errors, followed by replay and trade-coverage PASS.
- Baseline: current 7-shard configuration (`max_assets_per_shard=100`) on the
  frozen 666-token universe.
- Candidate: 6-shard configuration on the same frozen universe. The candidate
  may not weaken any admission gate.

## Observation

At baseline capture, the latest completed clean session was
`06cf6618a481476185feba87add2d1e2` (596/596, ended
`2026-11-26T22:44:34Z`). Since then 68 completed sessions were unclean.
Current session `fe9...` has 666 tokens and 7 shards and is only minutes old.

## Prohibitions

- No credentials, order signing, order submission, private account APIs or live
  trading.
- Do not delete or rewrite failed L2 tapes to make a run look clean.
- Do not relax strict clean, token readiness, fee, replay or coverage gates.
