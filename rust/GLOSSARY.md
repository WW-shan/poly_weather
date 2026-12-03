# Glossary

| Term | Meaning | Rust name |
|---|---|---|
| condition | Polymarket condition id; one market's outcome set | `ConditionId` |
| outcome leg | one token/outcome in a condition | `OutcomeLeg` |
| membership epoch | append-only observation that conditions became admitted | `MembershipEpoch` |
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
