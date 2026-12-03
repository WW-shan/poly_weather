# Polymarket Full-Chain L2 Collector Design

## Intent

Build a generic, forward-only public Polymarket market-data collector in Rust. Weather is the first profile, not a hard-coded core. The collector must preserve enough point-in-time metadata and full aggregated L2 depth to replay market-making decisions at every outcome leg.

## Goals

- Discover markets by category/tag/event policy, including conditions listed after the collector starts.
- Freeze a point-in-time universe and journal later observations append-only.
- Capture public market lifecycle, metadata, every outcome token, full aggregated L2 books, trades, tick size, minimum size, and public fee schedules.
- Preserve both exchange and local receive timestamps.
- Run redundant WebSocket lanes, merge deterministically, deduplicate, detect gaps, and repair through public REST.
- Write append-only checksummed WAL data with idempotent recovery.
- Replay and validate books causally for any outcome leg.
- Keep the old Python collector as a differential oracle until the Rust collector passes parity.

## Non-goals

- No credentials, private APIs, order signing, order submission, or live trading.
- No claim of exact own queue position or private lifecycle/fees.
- No paid historical vendor data and no claim of retroactive full public L2 history.
- No synthetic depth or future-catalog backfill.

## Architecture

### Discovery and PIT universe

A catalog observation is `(observed_at, source, rows)`. A row identifies an event, condition, outcome leg, token, acceptance state, end time, tick, minimum size, and public fee schedule. The selector may only read observations at or before the decision timestamp. Newly observed conditions are appended to a membership journal; they never alter an earlier selection.

### Ingest

Each shard has two WebSocket lanes. Every lane emits normalized records with source lane, exchange timestamp, local receive timestamp, sequence, and payload digest. The merger deduplicates exact logical events, preserves both source observations, sorts by a documented deterministic key, and records gaps rather than fabricating continuity.

### Books

An aggregated book is a token-keyed price-level map. Snapshots establish a sequence baseline. Deltas apply only after the baseline and in sequence. Duplicate deltas are ignored; crossed or invalidated books are marked untrusted and repaired via public REST before being used for replay.

### Storage and replay

The WAL is append-only JSONL initially, with a content digest and session metadata. A canonical store can be derived later. Replay consumes events in causal order and reports gaps, invalid books, stale changes, and fee/tick changes. The backtest API exposes time-indexed depth per token, not a weather-specific shape.

## Execution Boundaries

- Public read-only data only.
- Private lifecycle/queue/fees: DATA_BLOCKED.
- PnL: PNL_PENDING.
- Production: NO-GO.
- Every admission/replay gate must fail closed.

## First Rust Milestone

Implement and test the deterministic core:

1. PIT universe selection and late-listing journal.
2. Aggregated book snapshot/delta application.
3. Duplicate and crossed-book detection.
4. Deterministic dual-lane merge.
5. JSONL tape parsing and replay validation.
6. CLI commands for `pit validate`, `replay validate`, and `tape inspect`.

Network sharding, WAL fsync policy, retention, and live deployment are subsequent milestones, but their interfaces are fixed by this contract.
