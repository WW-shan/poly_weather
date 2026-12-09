# Seven-day full-MM data window (pre-registered)

Status: **stopped; no active full-MM window**. The all-active weather route
was closed by ADR-090 on 2026-12-09 after three measured failures:

- v18 (5,846 legs, `shard_size=25`) had `activity_infeasible=true`, 33 shard
  rebalances, 85 reconnects, 1,551 legs unready at the end, 215,831 public-hash
  mismatches, and 26,013 sequence-gap events.
- A `shard_size=50` canary failed with `activity_infeasible=true`, 2,279 legs
  unready at the end, and 146,760 hash mismatches.
- A `min_volume_24h=1000` `LIQUID_SUBSET` canary passed the capacity gate but
  still had 109,693 hash mismatches, 683 sequence-gap events, 230 legs unready
  at the end, and one failed REST repair. It is not full weather and is not
  MM-ready.

The current public feed has no exchange sequence. The explicit
`public_hash_bbo_resync_v1` fallback did not verify every applied book event,
so no existing journal can be promoted to `MM_BACKTEST_READY`. Do not start
another full-window run by tuning shard size or relaxing continuity gates.
The active research direction is target/behavior and diagnostic
market-structure work; a future MM attempt requires a materially different
ordered data source or an independently justified continuity mechanism. Raw
journals were retired under the hash-bound manifest at
`data/research/rust_collector/retired_raw/2026-12-09_retired_raw_manifest.json`.
The historical 24-hour pilot was scanned by the v4 release binary and
returned `DATA_COMPLETE` for the pilot threshold; its journal has no
`SessionEnd`, so current-source unverified handling would report
`DATA_INCOMPLETE` and it is not current pilot or MM evidence. Earlier full-window attempts are
historical only: v3, v4, v5 through v12, v13, v14, v15 and v16 all ended before
the seven-day boundary. The strongest interim measurement is v15 (11h49m):
`leg_ready_fraction=0.9989549`, `minimum_leg_ready_fraction=0.9984677`,
27.282 s maximum startup latency, 39 s maximum unresolved gap, 0.1862% touch
mismatch, replay and replay-fidelity pass, 99.8084% of book deltas within 5 s,
and 0.000703% at least 60 s late. v15 is still `DATA_INCOMPLETE`: it is short,
it lacks independent trade/lifecycle denominators, and a 24m32s external
Gamma outage violates the 120 s catalog-observation gate.

The current collection contract is the v3 contract plus the delivery-latency
gates of ADR-068, the 25-token shard policy of ADR-069, the per-token
peak-activity planning and latency-split safety of ADR-071, the catalog and
replay fail-closed fixes of ADR-073/074, the hard connection budget and
cross-module gates of ADR-075, the explicit shard-capacity accounting of
ADR-076, and the second-review PIT, metadata, provenance, and segment-reader
fixes of ADR-077, plus the exact-close membership/subscription split and
incremental retirement of ADR-078, the sequence/identity gates of ADR-079,
and the verified public hash/BBO fallback and admission/repair hardening of ADR-080/081. v17 predates
ADR-075/076/077/078/079/080 and
is built from clean commit `ed0864e9` with binary SHA-256
`2b3a885bf5a38750dc4786dea0ba0feafc59d8922d9259c0f9c49a981814ce41`
and writes `data/rust/full-v17`. The first 24 hours are the pilot checkpoint;
the remaining five days continue only if the 24h storage, catalog-gap,
leg-readiness, delivery-latency, replay, and trade-sweep gates pass. The final
scan must also have zero offset-fallback catalog polls, a sibling collector
health record with `append_errors=0`, a final heartbeat consistent with live
ready coverage, and an independent post-run resolution sweep. This is a
data-readiness contract, not a PnL or production claim.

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
    --out data/rust/full-<new-run-id> --duration 7d --min-free-gib 40 \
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
- Every catalog poll is journalled. A poll is marked complete only after its
  membership admission succeeds; an admission failure is recorded as an
  explicit `complete=false` poll and never updates subscriptions or the
  admitted market map. At least one poll is complete, and the maximum gap
  between complete catalog observations (including session-start and
  session-end boundaries) is at most 120 seconds with a 30-second poll
  cadence. A poll is also incomplete if its fetch/parse fails, it quarantines
  a condition, it is truncated by an operator market limit, or its page is
  empty. Transient failures inside the 120-second gap are tolerated; a
  persistent quarantine or a longer observation hole fails readiness.
- Every admitted leg receives its first usable full-depth snapshot within
  90 seconds of membership observation. For legs with at least four hours of
  post-first-book active time, at least 99.5% of that remaining window must be
  ready; legs shorter than four hours must have at most 300 seconds of total
  unready time. A leg that never becomes usable fails replay fidelity.
- No unresolved gap segment exceeds 300 seconds.
- Continuity is proven on one explicit basis:
  - `exchange_sequence`: every applied snapshot and owner delta carries an
    exchange sequence, with at least one of each and zero sequence gaps; or
  - `public_hash_bbo_resync_v1`: every applied snapshot is verified against the
    exchange's reconstructed orderbook-summary SHA-1, every applied delta is
    verified against the reconstructed full-depth book after applying it, every
    applied delta has an exchange BBO that matches the reconstructed touch,
    zero continuity gaps were observed, at least one successful full-depth
    REST repair returned and durably applied a snapshot, at least one
    non-initial periodic repair was applied, zero repairs failed, and every
    tick-size/minimum-size/neg-risk change has a later verified snapshot/delta.
    An initial REST anchor must run before the first websocket frame so the
    hash context is point-in-time. Merely carrying a `hash`/BBO field is not
    evidence; unknown or mismatching hashes, empty repairs, or pending tick
    changes are `DATA_BLOCKED`/`DATA_INCOMPLETE`.
  This fallback does not claim exact exchange sequence, exact own queue, or
  private fills. It is the only accepted public-feed basis when the exchange
  emits `sequence: null`; it must be explicitly recorded in every report.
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
- A PIT-safe `--clock receive` replay passes for the whole journal.
  Exchange-clock output cannot satisfy this gate.
- Websocket book-delta delivery latency (`received_at_ms - exchange_ts_ms`)
  has p90 at most 5 s and at most 0.1% of deltas delivered at least 60 s late
  (ADR-068). The collector reconnects a shard whose latency stays at or above
  5 s for 30 s; those reconnects appear as `latency_watchdog` gaps and are
  part of the honest cost of keeping the distribution inside the gate. A
  single outcome leg whose own traffic exceeds the measured per-connection
  budget cannot be split; its latency and reconnect gaps are reported, not
  silently declared fixed.
- The completed journal's sibling manifest/status must record
  `shard_capacity.evidence_complete=true`,
  `shard_capacity.infeasible=false`, and
  `shard_capacity.retirement_failed=false`. The recorded **peak concurrent
  subscription** count must be at most `max_websocket_shards * shard_size`,
  and no runtime plan may have exceeded the token or activity ceiling.
  `membership_tokens` is append-only history and may legitimately exceed this
  budget after conditions close; it is not itself a capacity gate. If the
  peak subscribed population exceeds the measured budget, the window is
  `DATA_BLOCKED` and cannot be called MM-ready (ADR-076/078). Collection never
  drops newly admitted legs to satisfy this gate; exact-close retirement only
  removes already-terminal legs from live subscriptions.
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
   new post-run evidence must carry `source_journal_sha256` and
   `source_journal_bytes` matching the exact final journal file;
2. arbitrary-leg receive-time replay result (token, records, readiness, peak
   RSS);
3. at least one multi-leg portfolio replay with partial fills, inventory,
   non-zero latency, cancel/replace, fees, settlement, and
   `own_fill_exact=false`; the report must carry
   `partial_fill_orders>=1`, `cancelled_orders>=1`, `replaced_orders>=1`,
   `fee_schedule_orders>=1`, a positive configured latency, and the exact
   `public_l2_touch_conservative_v1` queue model. A single filled leg is not a
   completed two-sided hedge and must say so;
4. retention decision and measured daily/7-day storage growth;
5. explicit statement of any denominator or evidence limitation.

The finalizer is a mechanical gate, not a human-readiness suggestion: it
refuses a final scan unless coverage reports `MM_BACKTEST_READY` with
`mm_pass=true`, carries a recognized proven continuity basis
(`exchange_sequence` or verified `public_hash_bbo_resync_v1`) and complete
shard-capacity evidence, and matches the profile SHA-256 recorded in the
collector manifest and coverage report. It
re-hashes the journal and profile after all scans and records SHA-256 for every
stage artifact. It refuses wrong-session or malformed stage output and
portfolio evidence with open orders, unresolved inventory, fewer than two
filled outcome legs, no exact public settlement event, a missing
`portfolio_complete`, any `own_fill_exact=true` claim, missing partial/cancel/
replace/fee evidence, or a zero-latency portfolio scenario. It also refuses
missing or non-zero collector parse-error evidence, because a hash-valid
journal is not proof that no public frame was dropped. A diagnostic or
`DATA_INCOMPLETE` scan cannot be named a completed MM backtest window.

All formal finalizer evidence must come from one continuous
`events.jsonl.gz` with one hash chain and one terminal `SessionEnd`. Coverage
and replay can read explicitly ordered same-session segments where only the
final part carries the terminal marker, but `finalize_full_window.sh` and
`simulate-portfolio` remain single-file paths. A gzip file with multiple
members is fine; a restart begins a new session and cannot be silently
concatenated into the same seven-day chain.

Historical raw journals are retired under the ignored `data/rust/` boundary
and are never committed. Their exact sizes and SHA-256 hashes, plus compact
manifest/status/coverage evidence, are recorded in
`data/research/rust_collector/retired_raw/2026-12-09_retired_raw_manifest.json`.

## Retention
v15 measured 20.08 GB/day compressed over 11h49m, a seven-day projection of
about 140.59 GB. The historical raw journals have now been removed after the
hash-bound retirement manifest was written; no collector is writing a new raw
journal. Keep the compact evidence, snapshots, and target research under
`data/tape`. Do not recreate the old full-window loop without a new ordered
data-source decision. Never prune the research/execution/settlement/audit code
or reports.

## Blocked and pending facts

- Authenticated order lifecycle, exact private queue position, private fills,
  cancel/replace confirmations, private fee receipts, and private resolution
  timestamps remain `DATA_BLOCKED`.
- Exchange-clock replay (`--clock exchange`) remains a diagnostic view. It
  cannot be labelled PIT-safe when receive order and exchange order disagree;
  the default MM evidence path is receive-clock replay.
- A restarted process starts a new journal session. A continuous
  multi-segment/rotated journal is not currently readable as one logical
  seven-day window; the run must complete with one terminal `SessionEnd` or be
  treated as separate historical segments.
- PnL remains `PNL_PENDING`.
- Production remains `NO-GO`.
- No strategy-profitability claim is permitted from this data alone.
