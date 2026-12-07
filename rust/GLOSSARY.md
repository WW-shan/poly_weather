# Glossary

| Term | Meaning | Rust name |
|---|---|---|
| condition | Polymarket condition id; one market's outcome set | `ConditionId` |
| outcome leg | one token/outcome in a condition | `OutcomeLeg` |
| membership epoch | append-only observation that conditions became admitted | `MembershipEpoch` |
| membership token | a token that has ever appeared in the append-only membership history; retained for PIT replay after close | `SubscriptionRegistry.membership` |
| subscribed token | a token currently assigned to a live public websocket subscription | `SubscriptionRegistry.subscribed` |
| peak subscribed tokens | session high-water mark of concurrent live subscriptions, used by the capacity gate | `ShardCapacity.peak_subscribed_tokens` |
| lifecycle retirement | removing an exactly closed condition from live subscriptions while keeping its membership history | `ShardRebalanceReason::LifecycleRetire` |
| lifecycle state identity | the durable journal sequence plus terminal/latest exchange timestamps that make a queued close stale once a newer Active observation exists | `ConditionLifecycleState` |
| exchange-sequence continuity | every applied snapshot and owner delta carries an exchange sequence and no continuity gap (including queued delta, generation, repair-floor or rebalance gaps) is observed; required for MM replay readiness | `SequenceContinuity` |
| capacity evidence complete | the collector wrote every required token/activity/retirement field, so missing legacy JSON cannot become a synthetic pass | `ShardCapacity.evidence_complete` |
| portfolio complete | order completion plus zero unresolved positions and at least one non-zero leg position cleared by exact public settlement | `ExecutionReport.portfolio_complete` |
| journal | append-only public event WAL with sequence and hashes | `JournalRecord`, `JournalWriter` |
| exchange timestamp | timestamp supplied by the public exchange payload | `exchange_ts_ms` |
| receive timestamp | local observation time when the collector received the payload | `received_ts_ms` |
| PIT | point-in-time; only facts observed at or before the decision | `ReplayClock::Receive` |
| gap | evidence that continuity is broken for a token/generation | `Gap` |
| repair | a fresh REST snapshot used after a gap/reconnect | `RestRepair`, `BookSnapshot` |
| queue proxy | explicit public-depth queue model, not private order identity | `QueueModel` |
| own fill exact | whether a fill is proven by private order/trade evidence | `own_fill_exact` |
| readiness | whether data coverage is sufficient for a stated backtest scope | `ReadinessReport` |
| settlement | exact public resolution fact with timestamp | `SettlementEvent` |
| trade sweep | condition-scoped Data API taker-print pass with completeness evidence | `TradeSweepEvent` |
| journal member | bounded gzip member containing a prefix of the hash-chained record stream | `JournalWriter` |
