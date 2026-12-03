# Implementation status

Status date: 2026-12-03.

## Completed layers

- Generic profile config under `rust/profiles/`; the core does not hardcode
  weather.
- Public Gamma catalog pagination; every active condition and every outcome
  leg is admitted by default for the weather profile. Missing tick/min-size
  values are enriched from the public CLOB market endpoint; missing fee
  schedules remain unknown unless Gamma explicitly disables fees.
- Append-only membership epochs with observed/source timestamps and a separate
  metadata/lifecycle journal. New conditions discovered by catalog polling are
  appended and subscribed without rewriting old membership.
- Public CLOB market-channel WebSocket with full aggregated depth, snapshot,
  delta, trade, tick-size, heartbeat, reconnect, and REST `/books` repair.
- Bounded connection ramp (`connect_concurrency` + `connect_stagger_ms`).
- Public Data API condition-scoped `takerOnly=true` trade sweeps with opaque
  cursor pagination, a per-condition checkpoint/overlap window, request-rate
  limiting, deduplication, and explicit `TradeSweep` completeness records.
- Public Gamma settlement polling: exact `closedTime`, `umaResolutionStatus=resolved`,
  and exactly one `1` / remaining `0` outcome prices are required. No winner is
  inferred from title, last price, end date, or partial prices.
- Append-only gzip-member session WAL with a SHA-256 hash chain, sequence
  validation, bounded pending buffer, and fsync per compressed member.
- Streaming ordered journal reader and replay path. A single-leg replay does
  not load or process unrelated book deltas.
- PIT replay by receive time (default) or exchange time (diagnostic), with
  future membership excluded.
- Full-depth book cache with snapshot/delta/gap/generation/REST-repair logic.
- Explicit public-L2 queue proxy, multi-leg inventory, latency,
  cancel/replace, partial fills, public fee curve, minimum-size/tick
  enforcement, and exact settlement hooks. Every simulated fill is
  `own_fill_exact=false`. PnL remains `PNL_PENDING`.
- Coverage/readiness evaluator and gzip/storage-growth report. Readiness uses
  maximum unresolved gap per leg, complete trade-sweep evidence, and exact
  lifecycle/settlement denominators rather than a summed startup gap.
- Python `BookCache` differential oracle fixture.
- 33 Rust tests across core, transport, public API, coverage, and oracle (plus the Python oracle).

## Live canary evidence

Primary compact evidence:
`data/research/rust_collector/2026-12-03_full_universe_canary.json`.

Full-universe transport/sweep canary (7 min, pre-final fast-gzip):
- 2,259 active conditions / 4,518 legs.
- 1,326,891 records; 4,518/4,518 tokens registered and ready at session end.
- 251 distinct event clusters; 737 canonical Data API trades plus 361 WebSocket
  trade signals.
- One complete condition-scoped sweep: 2,259/2,259 conditions, 2,259 pages,
  289 new canonical trades, zero failures.
- Journal SHA-256
  `48e3d04f2bd3fbf812776845f0ebd230025aa362b2eab36717c30fddaf865201`.
- 790,384,322 uncompressed bytes; 126,758,752 gzip bytes; ratio 0.1604;
  fast-gzip projection 25.6 GB/day. This measurement is historical; final
  compression is gzip level 9.

Final compression/streaming canary (2.5 min):
- 450,826 records; 4,518/4,518 metadata-complete legs; 4,518 ready tokens at
  stop.
- 34,040,916 gzip bytes from 272,591,130 uncompressed bytes; ratio 0.1246.
- 19.8 GB/day on-disk projection; 14-day projection 277 GB, within the
  current host's 321 GB free-space budget but requiring retention monitoring.
- Streaming coverage scan peak RSS: 137 MB (vs 2.46 GB for the old
  collect-all path).
- Journal SHA-256
  `6d4dabfd454a6ab0833dcf12dacac36a42c776a7d59ffe8808a44178e210b720`.
- Readiness status: `DATA_INCOMPLETE` (duration, complete-sweep, lifecycle, and
  settlement coverage still missing).

Arbitrary-leg replay probe:
- 352,786 input records processed in about 1.7 s with 126 MB peak RSS.
- Target leg reached a ready full-depth snapshot (53 ask levels in the sample).
- Only relevant book/trade events were fed to the replay engine; unrelated
  deltas were skipped.

Exact public resolution probe:
- Closed weather condition
  `0x7e2b222d0aa22c5086058c2a3fa69217a3f6b1073e2287ed11f3ab26753a35d6`
  returned `closedTime=1796253705774`, `umaResolutionStatus=resolved`, exact
  one-zero settlement, and winning token id recorded in the compact evidence.
- This proves the public resolution parser/fetch path; it does **not** prove
  private lifecycle or queue facts.

## Verification commands

```bash
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
cargo fmt --manifest-path rust/collector/Cargo.toml -- --check
cargo clippy --manifest-path rust/collector/Cargo.toml --all-targets -- -D warnings
cargo test --manifest-path rust/collector/Cargo.toml --all-targets
python3 rust/oracle/book_cache_oracle.py
cargo test --manifest-path rust/collector/Cargo.toml --test differential
```

## Active pilot

A real 24-hour full-universe pilot is running under `data/rust/pilot` (ignored
runtime data), started `2026-12-03T13:50:11+08:00`, expected end
`2026-12-04T13:50:11+08:00`, session
`b0c5af35d49b4be7a6511594058611a9`. The initial catalog admitted 5,662 legs
across the then-active weather set, and all 5,662 registered tokens were ready
at the first healthy status sample. This is an in-progress run, not evidence
of a completed pilot.

## Deliberately still open

- The 24-hour pilot is running and has not completed. It must collect all
  active legs continuously, complete repeated trade sweeps, observe real
  lifecycle closes, and produce measured storage growth.
- A 14-day full-MM window has not been run. Current projection is about
  277 GB at final gzip level 9; the host has about 321 GB free, so the pilot
  must verify the projection and retention/pruning policy before the window.
- No settled legs exist in the canary. The 100-settled-leg gate is unmet.
- Private order lifecycle, exact own queue, cancel/replace confirmations,
  private fee receipts, and PnL remain `DATA_BLOCKED`, `PNL_PENDING`, and
  `NO-GO`.
