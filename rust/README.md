# Generic Polymarket public-market collector (Rust)

This directory is the new Rust implementation boundary. It is deliberately
separate from the existing weather research and execution code under
`scripts/`.

The first profile is `profiles/weather.toml`, but the collector core knows only
about generic categories/tags, conditions, outcome legs, public L2 books,
public trades, lifecycle metadata, and replayable journals. Weather-specific
selection belongs in the profile, not in the book, WAL, replay, coverage, or
execution simulator.

Current status (2026-12-09): there is no active collector and no candidate
MM-ready window. ADR-090 stopped full-universe weather collection after v18,
`shard_size=50`, and a `min_volume_24h=1000` liquid subset all failed the
strict public-hash/BBO continuity gate. The collector remains useful for
public-data ingestion, diagnostic coverage, replay, and execution research.
Raw journals were retired under a hash-bound manifest; see
`data/research/rust_collector/retired_raw/`. PnL remains `PNL_PENDING` and
production remains `NO-GO`.

Measured feasibility: `docs/MM_DATA_FEASIBILITY_2026-12-09.md`.

## Non-negotiable boundaries

- Public, read-only data only.
- No credentials, signing, order submission, or private API.
- Public L2 cannot prove a private order's exact queue position or maker fill.
  The execution simulator therefore reports a bounded queue proxy, never
  `own_fill_exact = true`.
- PnL remains `PNL_PENDING` until exact settlement evidence is present for the
  complete replay window. Production remains `NO-GO`.

## Commands (implemented by the Rust binary)

```text
collect       run a profile collector and append to a compressed session journal
catalog       fetch one public catalog snapshot
resolution    inspect exact public Gamma settlement resolution
resolution-sweep  fetch post-run Gamma evidence for every admitted condition
denominator-sweep  re-sweep public trades and Gamma post-run evidence into an attested denominator
replay        event-time replay for one or more outcome legs
coverage      evaluate the MM backtest data-readiness policy
simulate      replay public events with the explicit queue model
simulate-portfolio  replay multiple legs through shared inventory
pilot-report  emit the 24-hour pilot/storage report
```

The binary is intended to be run from the repository root. Runtime data must
be written under `data/rust/` (ignored by git); compact reports belong under
`data/research/rust_collector/`. See `rust/STATUS.md`, `rust/DESIGN.md`, and
`rust/DEPLOY.md` for the measured layer, readiness policy, and deployment
boundary.
