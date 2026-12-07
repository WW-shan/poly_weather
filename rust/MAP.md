# Migration map

## Source classification

| Python unit | Decision | Reason |
|---|---|---|
| `clob_book_cache.py` | rewritten core concepts | deterministic L2 semantics are now typed, tested, and differentially checked |
| `clob_l2_replay.py` | rewritten core concepts | receive/exchange replay, gap handling, and PIT membership are implemented |
| `clob_market_cache_stream.py` | rewritten transport | async WSS transport is implemented with proxy support, heartbeat, reconnect, and REST repair |
| `clob_l2_recorder.py` | rewritten orchestration | session/manifest/membership/lifecycle concepts are retained; weather policy moved to profile |
| `clob_lane_event_merger.py` | reuse as oracle | dedup/merge invariants inform tests |
| `weather_token_universe.py` | profile/oracle only | weather selection becomes `profiles/weather.toml` |
| `target_active_discovery.py` | do not port | target-wallet-specific research |
| `recorder.py` / `sweeper.py` | do not port | old weather-specific tape pipeline |
| `research_collector.py` | replace supervisor | generic Rust collector owns lifecycle |
| wallet/execution/research scripts | retain unchanged | explicitly out of the public collector boundary |

## rust-anything evidence

`rust/MIGRATION_ANALYZE.json` was produced from an isolated reference tree.
It reports 16 source files, 7 test files, 12,425 LOC, one blocked unit, and
`start_here = []`. The report is a migration input, not a completion claim.

`rust-anything map . --json` reports no Rust port units because this is a new
app, not a whole-app port. The repository-wide obligation ledger is likewise
not an approval mechanism for this new-app path; no cases or approvals are
fabricated to satisfy it. The measured implementation state is in
`rust/STATUS.md`; the Python oracle is in `rust/oracle/`.
