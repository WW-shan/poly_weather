# Seven-day full-MM data window (pre-registered)

Status: **active, v13 running** (session `b33d9f72fd1240cda3417d620059abdf`,
started 2026-12-06 21:08:08 CST, expected end 2026-12-13 21:08:08 CST). The
24-hour pilot was scanned by the v4 release binary at `git_sha=47b2ec2` and
returned `DATA_COMPLETE` for the pilot threshold. The earlier full-window
attempts are historical only: `6932bf61...` (11h51m, all-or-nothing `/books`
repair defect), v2 `127b81de...` (3h36m, binary predates `CatalogPollEvent`),
v3 `7d8afc63...` (43m46s, interrupted by a host restart; its journal also
fails the delivery-latency gates with p90 44.5 s and 7.8% of deltas at least
60 s late), v4 `61e6cfd4...` (1h40m, stopped after the latency audit) and v5
`73ca5c37...` (18 min, the first watchdog build only observed text frames
while the live feed sends binary frames). None is a completed window.

The v13 contract is the v3 contract plus the delivery-latency gates of
ADR-068, the 25-token shard policy of ADR-069, the activity-planned
rebalance of ADR-070 and the widened connection ramp. v13 is built from clean
commit `412a8752` with binary SHA-256
`3d4cfebe2d538e57c1219a0bd675dacee5022676ccd20c6931f050e399efc68f`
and writes `data/rust/full-v13`. The first 24 hours are the pilot checkpoint;
the remaining five days continue only if the 24h storage, catalog-gap,
leg-readiness, delivery-latency, replay, and trade-sweep gates pass. This is a
data-readiness contract, not a PnL or production claim. Amended before
activation (2026-12-03): settled legs require exact settlement evidence, and
trade-coverage reports must state whether their denominator is independent or
a self-audit estimate.

## Window

- Profile: `rust/profiles/weather.toml` (weather is a profile; the core remains
  generic).
- Universe: every active condition admitted by the profile, every outcome leg,
  plus every append-only catalog-new membership epoch observed during the
  window.
- Duration: at least `7 * 24 * 60 * 60` seconds of journal span, measured from
  the first membership observation to the final synced heartbeat.
- Launch command shape:

  ```bash
  ./rust/collector/target/release/polyweather-collector collect \
    --profile rust/profiles/weather.toml \
    --out data/rust/full-v13 --duration 7d --min-free-gib 40 \
    --proxy socks5://127.0.0.1:10808
  ```

- The launch binary must be rebuilt from the current source after the 24-hour
  pilot scan. The old 24-hour pilot binary must not be reused.
- Build from a clean worktree for future runs. `build.rs` refuses to attribute
  a dirty tracked tree to a commit and writes `git_sha=unknown`; commit the
  source before the release build and record the executable SHA-256 in launch
  provenance. The v2 launch is the sole documented exception (ADR-061): its
  binary predates commit `7741327`, reports `git_sha=unknown`, and is bound by
  executable SHA-256 plus the launch provenance record. No later run may reuse
  that exception.

## Data gates

All of the following must hold on the completed journal:

- 100% of admitted legs have tick size, minimum size, and an explicit public
  fee schedule (or explicit `feesEnabled=false`).
- Membership epochs are monotonic and append-only; new listings are admitted
  only after catalog fetch/enrichment observation.
- Every catalog poll is journalled. At least one poll is complete, and the
  maximum gap between complete catalog observations (including session-start
  and session-end boundaries) is at most 120 seconds with a 30-second poll
  cadence. A poll is incomplete if its fetch/parse fails, it quarantines a
  condition, it is truncated by an operator market limit, or its page is
  empty. Transient failures inside the 120-second gap are tolerated; a
  persistent quarantine or a longer observation hole fails readiness.
- Every admitted leg receives its first usable full-depth snapshot within
  90 seconds of membership observation. For legs with at least four hours of
  post-first-book active time, at least 99.5% of that remaining window must be
  ready; legs shorter than four hours must have at most 300 seconds of total
  unready time. A leg that never becomes usable fails replay fidelity.
- No unresolved gap segment exceeds 300 seconds.
- Public touch mismatch ratio is at most 0.5% of book-delta events.
- `server_time_regression` and touch mismatch are repair signals, not
  missing-data gaps; data readiness keeps the full-depth book, while execution
  refuses `repair_required` books until a fresh snapshot clears them.
- At least one fully successful condition-scoped public trade sweep exists;
  truncated sweeps never count as complete.
- Public trade coverage meets the profile threshold against the reported
  denominator; if an independent count is supplied, it takes precedence and
  the report says so.
- Lifecycle closes are measured against an **independently attested**
  denominator recorded with `--denominators`. The journal's own observed
  closes only produce a self-consistency denominator (basis
  `derived_observed_lifecycle_closes`); coverage 1.0 against it is true by
  construction and readiness rejects it. No title, price or end-date
  inference is accepted.
- At least 20 distinct event clusters, 500 public Data API trades, and 100
  exact-settled outcome legs (exact Gamma `closedTime` plus UMA resolved 0/1;
  a Closed lifecycle alone does not count).
- Replay pass is true for the whole journal.
- Websocket book-delta delivery latency (`received_at_ms - exchange_ts_ms`)
  has p90 at most 5 s and at most 0.1% of deltas delivered at least 60 s late
  (ADR-068). The collector reconnects a shard whose latency stays at or above
  10 s for 60 s; those reconnects appear as `latency_watchdog` gaps and are
  part of the honest cost of keeping the distribution inside the gate.
- Storage is measured from the actual compressed journal, with 7-day
  projection and free-space headroom recorded.

The evaluator may emit `DATA_COMPLETE` only when the pilot gates pass. It may
emit `MM_BACKTEST_READY` only when every full-window gate above passes. Any
missing denominator, truncated sweep, hash-chain failure, metadata gap, or
unresolved required source remains `DATA_INCOMPLETE` or `DATA_BLOCKED` as
appropriate.

## Required evidence

Store compact reviewed evidence under `data/research/rust_collector/`:

1. final coverage JSON with journal size and SHA-256, optionally augmented by
   separate post-run public Gamma resolution evidence marked `postrun=true`;
2. arbitrary-leg receive-time replay result (token, records, readiness, peak
   RSS);
3. at least one multi-leg portfolio replay with partial fills, inventory,
   public fees, and `own_fill_exact=false`;
4. retention decision and measured daily/7-day storage growth;
5. explicit statement of any denominator or evidence limitation.

Raw journals remain under ignored `data/rust/` and are never committed.

## Retention

The pre-registered conservative envelope was 210-224 GB for seven days. The
2026-12-06 11h51m historical point-in-time scan measured about 20.59 GB/day
compressed; the v2 3h36m journal grew to 3.87 GB, consistent with that rate.
The v3 7-day projection is therefore about 144-170 GB and remains a running
estimate. v13 is the primary artifact once launched. Keep v13 first; keep the
completed 24-hour pilot as historical evidence while it fits with the
configured 40 GiB reserve, and remove interrupted full-window journals (v2
through v12) only under the rule below when space requires it. If free space is below the reserve, preserve
compact coverage/replay evidence and a hash-bound sample first, then remove the
interrupted historical full journal before v2 or the 24-hour pilot. Never
prune silently and never delete the research/execution/settlement code or
reports.

## Blocked and pending facts

- Authenticated order lifecycle, exact private queue position, private fills,
  cancel/replace confirmations, private fee receipts, and private resolution
  timestamps remain `DATA_BLOCKED`.
- PnL remains `PNL_PENDING`.
- Production remains `NO-GO`.
- No strategy-profitability claim is permitted from this data alone.
