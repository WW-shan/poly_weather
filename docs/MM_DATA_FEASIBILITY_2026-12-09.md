# MM data feasibility after the 2026-12-09 collector audit

Status: **NO-GO for a strict public-L2 MM backtest**.
This note records measured evidence, not a strategy verdict and not PnL.

## Question

Can the current Polymarket public-data path produce enough data for an
event-time replay, multi-leg inventory simulation, and explicit queue-model
execution study?

## Answer

Not under the current public L2 contract. More collection time does not fix the
failure mode. The current feed is useful for diagnostic market-structure and
target/behavior research, but not for an `MM_BACKTEST_READY` claim.

## Measured evidence

| Run | Universe | Capacity | Continuity result | Verdict |
|---|---|---:|---|---|
| v18 | 5,846 legs, `shard_size=25` | `activity_infeasible=true`; 33 rebalances; 85 reconnects | 1,551 legs unready at end; 215,831 hash mismatches; 26,013 sequence gaps | `DATA_BLOCKED` |
| shard50 canary | 5,846 legs, `shard_size=50` | `activity_infeasible=true`; 13 rebalances | 2,279 legs unready at end; 146,760 hash mismatches; WebSocket resets | `DATA_BLOCKED` |
| liquid subset | `min_volume_24h=1000`, 526–532 legs | capacity passed; `activity_infeasible=false` | 109,693 hash mismatches; 683 sequence gaps; 230 legs unready at end; 1 REST repair failure | `DATA_BLOCKED` |

The public market channel supplied no exchange sequence. In v18, 0 of 71,101
applied snapshots and 0 of 2,956,430 applied owner deltas carried a sequence.
The explicit `public_hash_bbo_resync_v1` fallback therefore had to verify
orderbook-summary hashes. It did not verify every applied event, even on the
526–532-leg subset.

The 2026-12-09 catalog gave this point-in-time size ladder:

```text
min_volume_24h=0      2,922 markets / 5,844 legs
min_volume_24h=100    1,069 / 2,138
min_volume_24h=1000     263 / 526
min_volume_24h=10000      3 / 6
```

## Cleanup and retention

The obsolete all-active collection path is stopped. Cleanup removed 17
unreferenced historical collector binaries, stale `data/lake` runtime state,
the regenerable `data/raw` HTTP cache, 80.9 MB of orphan L2 startup streams,
and generated Python/pytest caches. `data/rust/` is now about 160 MB and keeps
the binaries and compact evidence referenced by the reviewed reports.

`data/tape` remains about 3.5 GB because current target/universe research still
reads it. It is retained as historical research input, not relabelled as a
complete weather L2 tape and not used to claim MM readiness.

## Where the problem is

### 1. Capacity and activity isolation

The measured safe layout is 25 tokens per connection and at most 240
connections, i.e. 6,000 tokens. The full weather universe is 5,844 legs, so it
is close to the nominal token cap, but the activity planner needs extra
connections to isolate ten-second bursts. At the hard 240-connection bound it
must merge shards above the activity target, which sets
`activity_infeasible=true`. A larger `shard_size` only delays the failure.

A global activity-aware repack could improve the capacity arithmetic, but it
cannot create an ordered stream. It is not the next research priority.

### 2. Order-book continuity

The public feed's missing sequence is the fundamental problem. The hash/BBO
fallback requires every applied snapshot and owner delta to match the exchange
orderbook-summary hash and BBO. The measured mismatch rate is not a rare
edge case; it is large enough to make strict replay fail even after reducing
the universe by more than 90%.

Without an ordered, sequence-bearing feed or an independently justified
continuity mechanism, a longer journal only accumulates more unverifiable
events. It does not become an exact or conservative MM dataset.

### 3. Trades, lifecycle, and settlement denominators

Even a continuity-clean canary would still need:

- an independent public-trade denominator;
- complete lifecycle-close coverage;
- exact settlement evidence for admitted legs;
- a completed 24-hour pilot and a completed seven-day window;
- arbitrary-leg replay and multi-leg portfolio replay evidence.

The ten-minute liquid canary had only 203 public trades and 2 settled legs.
Those counts are nowhere near the pre-registered full-window thresholds
(`>=500` trades and `>=100` settled legs, plus the 24-hour/seven-day duration
requirements).

### 4. Private execution facts

Public L2 still cannot prove private order IDs, exact own queue position,
maker/taker role, private fills, private fee receipts, or cancel/replace
confirmation. Queue-model execution can be a bounded public-data proxy with
`own_fill_exact=false`, but it cannot be presented as exact own-fill evidence.
PnL remains `PNL_PENDING` and production remains `NO-GO`.

## Why the historical 24h pilot is not counter-evidence

The v4 24h pilot did capture 232,452,444 records / 24,708,357,982 gzip bytes
and measured useful storage and trade-denominator behavior. It was produced by
the old binary `47b2ec2` and evaluated under the continuity policy in force at
that time. It still recorded 13,436 gaps and 233,861 touch mismatches and
therefore is not evidence under ADR-079/085/088's current strict
exchange-sequence or fully verified public-hash/BBO gate. Its raw journal was
retired after hashing; the retained compact scan cannot be promoted into a
current-source completed window.

This capability measurement is useful for capacity and storage planning, but
it is not a counterexample to the 2026-12-09 canary failures.

## What would make an MM study possible

All of the following would be required, not just more days of the current
collector:

1. An ordered public or authorized feed with exchange sequence (or a
   materially stronger, independently verified continuity proof).
2. A capacity plan that covers every admitted leg and every activity burst;
   a full-universe global repack is one option, a measured larger connection
   budget is another.
3. Independent trade/lifecycle denominators and exact public settlement for
   the completed window.
4. A 24-hour pilot followed by a completed seven-day window.
5. Full-depth replay, multi-leg inventory, latency, cancel/replace, partial
   fills, public fee schedule, and a documented conservative queue model.
6. Explicit `DATA_BLOCKED`/`DATA_INCOMPLETE` labels for every missing source
   fact; no relabeling of a subset as full weather.

## Decision

Stop the all-active weather collector loop and stop trying to make the current
feed pass by changing shard sizes. Keep the Rust collector as a public-data
ingestion, coverage, replay, and execution-research tool. Pivot active work to
target/behavior research and diagnostic market-structure questions that do not
require exact own-fill claims.

Evidence:

- `data/research/rust_collector/2026-12-09_v18_capacity_failure.json`
- `data/research/rust_collector/2026-12-09_shard50_canary_failure.json`
- `data/research/rust_collector/2026-12-09_liquid_subset_canary_failure.json`
- `data/research/rust_collector/retired_raw/2026-12-09_retired_raw_manifest.json`
- `data/research/rust_collector/2026-12-09_weather_catalog/summary.json`
