# Requirements traceability

Status date: 2026-12-04. This is an implementation and evidence map, not an
MM-readiness claim. The authoritative readiness verdict is produced by the Rust
coverage evaluator against a completed window.

| Requirement | Implementation | Verification / evidence | Current status |
|---|---|---|---|
| Generic category/tag profiles; weather is not core | `profile::ProfileSpec`, `profiles/weather.toml`, catalog pagination | profile and generic-outcome tests including a synthetic compute profile; no weather branch in book/WAL/replay/coverage/execution | implemented |
| Every active condition and every outcome leg | profile `include_active=true`, catalog admission, per-leg membership | canary: 4,518 legs; live pilot: 5,618 initial legs plus catalog-new epochs | implemented; pilot in progress |
| Append-only point-in-time membership | `MembershipJournal`, membership epoch journal records | membership monotonicity and future-membership tests | implemented |
| Full aggregated L2 depth | `BookCache` snapshot/delta levels, depth retained | full-depth, snapshot, delta, touch, sequence/generation tests | implemented |
| Gaps, reconnect, sequence, REST repair | journal `Gap`/`Reconnect`/`RestRepair`; collector repair loop | gap/reconnect/repair tests; live diagnostics | implemented |
| Exchange and local receive timestamps | `JournalRecord.exchange_ts_ms` and `received_at_ms` | journal/replay tests | implemented |
| Public trades | condition-scoped Data API sweeps; WebSocket trade signal retained separately | trade sweep, dedup, coverage, execution tests; live pilot sweeps | implemented |
| Lifecycle and exact settlement | rotating Gamma resolver; exact `closedTime` + UMA 0/1 | public API, resolver, settlement, and coverage tests | implemented |
| Tick size, minimum size, public fee schedule | catalog enrichment; metadata-change records; fee curve | profile, metadata, execution-fee, and readiness tests | implemented; missing values remain unknown |
| Arbitrary-leg replay | `replay --token`, streaming token filter | replay tests; historical arbitrary-leg probe | implemented |
| Multi-leg inventory, latency, cancel, partial fills, fees, settlement | `ExecutionSimulator` and streaming portfolio replay | execution/core tests including cancel, exact settlement, lifecycle-close handling, and closed/non-accepting market rejection | implemented; public-only queue proxy |
| Explicit queue model | `public_l2_touch_conservative_v1`; every fill `own_fill_exact=false` | queue-consumption, marketable-order rejection, and fill tests | implemented |
| Storage measurement and retention | compressed WAL, fast storage metrics, `FULL_WINDOW.md` retention rule | storage tests; live pilot measurements | implemented; final window pending |
| Readiness standard | `FULL_WINDOW.md`, `ReadinessPolicy`, evaluator statuses | readiness unit tests; coverage reports | implemented; current data is `DATA_INCOMPLETE` |
| Post-run boundary resolutions | `resolution-sweep`, separate `postrun=true` evidence, session-bound coverage merge | postrun unit tests and public smoke evidence | implemented; never backdated into replay |
| Rust migration state | `MIGRATION_ANALYZE.json`, `MAP.md`, `DESIGN.md` | rust-anything map; Python collector kept as differential oracle | new-app path accepted; whole-app port rejected |

## Current evidence

- 24-hour pilot session `df16ff5b45364a08b6af073ca71beab4` is still running.
  Its pre-24h point-in-time scan is `DATA_INCOMPLETE` because it used the old
  non-rotating resolution worker and has boundary-unready closed conditions.
  The pilot is historical evidence, not a complete MM tape.
- The 6h44 stable-clone diagnostics measured 99.879% ready leg-time, a 14-second
  maximum real gap, 46/46 complete trade sweeps, 56/56 lifecycle closes,
  72 exact-settled legs, and a 0.1227% touch-mismatch ratio. This is diagnostic,
  not a pass for the 24-hour or full window.
- The public Gamma post-run smoke evidence is
  `data/research/rust_collector/2026-12-04_postrun_resolution_smoke.json`.
- The full window contract is `rust/FULL_WINDOW.md`; `MM_BACKTEST_READY` is
  reserved for a completed seven-day journal that passes every gate.

## Blocked boundaries

- Private order lifecycle, exact own queue position, private fills, private
  fee receipts, and private resolution timing: `DATA_BLOCKED`.
- PnL: `PNL_PENDING`.
- Production: `NO-GO`.

No public-L2 replay may claim exact own fills, private queue position, or
strategy profitability.
