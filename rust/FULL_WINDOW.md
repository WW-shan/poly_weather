# Seven-day full-MM data window (pre-registered)

Status: **active**. The 24-hour pilot was scanned by the v4 release binary at
`git_sha=47b2ec2` and returned `DATA_COMPLETE` for the pilot threshold; its
only readiness reason was that 86,475,003 ms is below the full 7-day window.
The supervised seven-day run started on 2026-12-05 22:55 CST in session
`6932bf6122014a95992324a1f452120d` (expected end 2026-12-12 22:55 CST, PID
3145). The contract below is frozen for that run. A stricter later audit of the
same historical 24h journal (v5, `git_sha=57c43f2`) found 21,457 cross-shard
delta contents that never appeared on the owning stream and one active leg
ending `repair_required`; that historical journal is therefore `DATA_BLOCKED`
under the strict audit and is not evidence that the seven-day run is complete.
This is a data-readiness contract, not a PnL or production claim. Amended
before activation (2026-12-03): settled legs require exact settlement evidence,
and trade-coverage reports must state whether their denominator is independent
or a self-audit estimate. A 24-hour pilot may be
scanned as `DATA_INCOMPLETE` because it was collected by the old non-rotating
resolution worker; the launch decision may record a documented exception and
still start this 7-day window with the fixed binary. The pilot is never
relabeled complete and the gates below are unchanged.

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
    --out data/rust/full --duration 7d --min-free-gib 40 \
    --proxy socks5://127.0.0.1:10808
  ```

- The launch binary must be rebuilt from the current source after the 24-hour
  pilot scan. The old 24-hour pilot binary must not be reused.

## Data gates

All of the following must hold on the completed journal:

- 100% of admitted legs have tick size, minimum size, and an explicit public
  fee schedule (or explicit `feesEnabled=false`).
- Membership epochs are monotonic and append-only; new listings are admitted
  only after catalog fetch/enrichment observation.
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
2026-12-06 10:47 point-in-time scan measured about 20.59 GB/day compressed, a
current 7-day projection of about 144.15 GB; this is a running estimate and may
change with market activity. Keep the raw 24-hour pilot and seven-day journal
only if they fit with the configured 40 GiB reserve. Otherwise preserve the
compact coverage/replay evidence and a hash-bound sample, document the
deletion, and never prune silently.

## Retention decision (pre-registered)

The 18.1-hour pilot journal was 18.24 GB; the 24-hour journal is projected at
about 23 GB. The 6h44 scan projected 187 GB for seven days; the live volume
has 280 GiB free at the time of the 11h51m check. The expected 24-hour plus
seven-day raw total is about 167 GB under the measured 20.59 GB/day rate,
leaving more than the 40 GiB reserve.

Decision: keep both raw journals if the post-window free space is at least
40 GiB. At the current measured growth the 7-day journal plus the 24-hour raw
journal should be roughly 183 GB, leaving comfortable headroom on the current
~287 GiB free volume; this remains a projection, not a promise. If free space
is below the 40 GiB reserve, preserve the compact coverage/replay evidence and
a hash-bound sample first, then remove the older 24-hour raw journal before
touching the seven-day journal. Never prune silently and never delete the
research/execution/settlement code or reports.

## Blocked and pending facts

- Authenticated order lifecycle, exact private queue position, private fills,
  cancel/replace confirmations, private fee receipts, and private resolution
  timestamps remain `DATA_BLOCKED`.
- PnL remains `PNL_PENDING`.
- Production remains `NO-GO`.
- No strategy-profitability claim is permitted from this data alone.
