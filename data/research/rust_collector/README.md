# Rust collector research evidence

This directory contains compact, reviewed evidence for the generic Rust
collector. Raw journals are gitignored and are never committed.

## 2026-12-09 retirement and research pivot

The all-active weather collection route was stopped by ADR-090. Historical raw
journals were deleted after their exact byte counts and SHA-256 hashes were
recorded in
`retired_raw/2026-12-09_retired_raw_manifest.json`; compact
manifest/status/coverage evidence remains in `retired_raw/`. The three
hash-bound failure reports are `2026-12-09_v18_capacity_failure.json`,
`2026-12-09_shard50_canary_failure.json`, and
`2026-12-09_liquid_subset_canary_failure.json`.

The v18 full-universe run and the `shard_size=50` canary both hit
`activity_infeasible=true`. The `min_volume_24h=1000` liquid subset passed the
capacity gate but still failed strict public-hash/BBO continuity: 109,693 hash
mismatches, 683 sequence-gap events, 230 legs unready at the end, and one
failed REST repair. No current public L2 journal is `MM_BACKTEST_READY`.
`2026-12-09_weather_catalog/` preserves the point-in-time catalog and the
tested volume ladder. The active research direction is target/behavior and
diagnostic market-structure work; do not restart full-universe collection
without a new ordered data source or an independently justified continuity
decision.

The first smoke files are transport/readiness evidence only. The full-universe
canary adds bounded-connection, compressed-WAL, trade-sweep, exact-resolution,
and arbitrary-leg replay evidence, but is still far below the required 24-hour
pilot and 7-day full-MM window. It cannot support a PnL claim.

`2026-12-03_post_fix_canary.json` is historical canary evidence. It records
the 5-minute full-universe post-fix run, including full BBO fields, periodic
REST reconciliation, touch-mismatch accounting, arbitrary-leg replay, and the
measured storage growth. It is `DATA_INCOMPLETE` because it predates the
24-hour pilot and seven-day window; use the v4 24h evidence below for the
current pilot verdict.

`2026-12-03_pilot2_hour1.json` is an in-progress checkpoint for the live
session. It is intentionally labelled `IN_PROGRESS_NOT_COMPLETE` and must not
be used as a completed pilot or MM-readiness claim.

`2026-12-03_portfolio_replay_checkpoint.json` records a hash-bound
point-in-time replay of the live pilot through the streaming multi-leg
portfolio simulator. It demonstrates two-leg public fills, partial fill
aggregation, inventory, and the `own_fill_exact=false` / `PNL_PENDING`
boundary. It is an in-progress checkpoint and must not be read as a completed
pilot or 7-day MM window.

`2026-12-03_pilot2_3h_scan.json` is a hash-bound in-progress scan of the live
24-hour pilot using the latest streaming binary. It records 34.8M records,
5,926 admitted/metadata-complete legs, three append-only membership epochs,
315 event clusters, 22 complete trade sweeps, 10,961 Data API trades, 36
lifecycle closes, 72 legs by the historical closed-condition proxy, a 239-second longest gap, and a 213.4 GB
7-day storage projection. It is `IN_PROGRESS_NOT_COMPLETE`; the duplicate
settlement records in this old-binary journal are retained as historical
evidence of the defect fixed by ADR-015.

`2026-12-03_pilot2_4h21_readiness_diag.json` is a hash-bound in-progress
diagnostic that separates full-depth data readiness from execution
eligibility: touch-mismatch repair signals and stale deltas no longer create
false coverage gaps, while real sequence/time gaps remain. It reports 99.37%
data-ready leg-time at about 4h21m into the session and still marks the pilot
`IN_PROGRESS_NOT_COMPLETE`. (The file was originally misnamed as a 5-hour
snapshot.)

`2026-12-03_pilot2_6h44_shard_repair_diag.json` is a hash-bound rescan after
suppressing duplicate cross-shard public-feed deliveries and treating
server-time regression as a repair signal. On a 7.51 GB point-in-time clone
it reports 69.97M records, 99.879% data-ready leg-time, a 14-second longest
gap, zero boundary-unready tokens, a 3.79% repair-required leg-time fraction,
46/46 complete trade sweeps, 17,981 Data API trades, 56/56 lifecycle closes,
72 exact-settled legs, 846,697
`server_time_regression` repair signals, 3,184,232 ignored cross-shard
deltas, and 0.1227% touch mismatches. It is `IN_PROGRESS_NOT_COMPLETE` and
supersedes the earlier 479-second diagnostic; the 24-hour pilot has not
finished.

`2026-12-04_pilot2_pre24h_old_resolver.json` is an 18.1-hour point-in-time
scan of the old-binary pilot. It records 95.7% ready leg-time, a 29,385-second
maximum gap, 564 boundary-unready tokens, 96/96 observed lifecycle closes, and
72 exact-settled legs. Sampled unready tokens are closed December 3 weather
markets with exact public `closedTime`, starved by the old non-rotating
resolution worker. It is `IN_PROGRESS_NOT_COMPLETE`; the launch decision
records the documented old-resolver exception and the 7-day gates are
unchanged.

`2026-12-04_postrun_resolution_smoke.json` records a public Gamma post-run
resolution smoke test through the configured proxy. It validates a compressed
membership journal, exact `closedTime` + UMA 0/1 settlement, `postrun=true`
evidence, and a separate 20-condition batch probe. It is a single-condition
smoke test, not a full-window coverage scan or MM-readiness claim.

`2026-12-05_pilot_24h_adr040_coverage.json` is the ADR-040 rescan of the
completed 24-hour pilot (`df16ff5b45364a08b6af073ca71beab4`, 232,452,444
records), produced by the release binary at `git_sha=694f8fd`. It supersedes
`final-coverage-24h-postrun.json`: ready intervals coalesce, gap/repair spans
are clipped at the exchange-time close, `repair_required` and non-applied
delta/tick-change windows are no longer credited as ready, and closed books are
invalidated before the summary. This first rescan's verdict was
**DATA_BLOCKED**; it is retained as history and superseded by the final scan
below. The 68 unready legs were open at the end of a journal that was killed
without a `SessionEnd`; both trade and lifecycle denominators remain
self-derived. Raw journal and the post-run Gamma evidence remain under
`data/rust/` and are not committed.

`2026-12-05_drain_canary_coverage.json` is a real 3-market / 30-second public
canary produced by the release binary at `git_sha=74484ed`. It proves the
planned-stop path end to end: `stop_reason=duration_complete`, a 35-second
drain (one 5-second `book_resync_seconds` cycle + 30 s), 15 successful
`periodic_resync` repairs, a terminal `SessionEnd`, and a scan that reads
without `--allow-unverified-journal` (`journal_verified=true`). All 6 admitted
legs were ready at the end (`unready_at_end_legs=0`, `replay_fidelity_pass=true`,
`unresolved_gap_seconds=0`). It remains `DATA_INCOMPLETE`: duration, active
event clusters, public trades, and settled legs are far below the full-window
thresholds; the minimum leg-ready fraction is `0.9789` (<0.995); the lifecycle
denominator is missing and the public-trade denominator is self-derived. It is
not a 24-hour pilot or MM-readiness claim.

`2026-12-05_pilot_24h_adr040_debounce_coverage.json` is the first
post-debounce rescan of the same 24h journal and post-run evidence, produced by
the release binary at `git_sha=3d285b9`. The 250 ms touch-mismatch debounce
fixed the dominant false repair signal: `leg_repair_required_ms` fell from
11.9B to 2.20B, `leg_ready_ms` rose from 443.6B to 453.3B, the worst per-leg
ready fraction rose from 0.0932 to 0.8447, and `unready_at_end_legs` fell from
68 to 0 (`replay_fidelity_pass=true`). It still recorded the 9,418-second
`disconnected` gap and is superseded by the final scan below.

`2026-12-05_pilot_24h_adr040_final_coverage.json` is the ADR-040 final scan of
the same 232,452,444-record journal, produced by the release binary at
`git_sha=95f1d9d`. It adds the owning-shard repair-snapshot timestamp allowance
and invalidates the book cache when coverage observes a gap. It remains useful
as repair/coverage history, but its 54,562 public-trade numerator still
included Data API rows from the collector's initial 120-second overlap and both
denominators were self-derived. Do not use it for the final denominator verdict.

`2026-12-05_pilot_24h_attested_denominators.json` is the hash-bound
`polyweather.attested_denominators.v1` evidence produced by the release binary
at `git_sha=0d7cb08` (SHA-256
`ecb8bf729b183bc73cb540127b874545fc85fe12ff633f51447dbd6de1c13ecf`). It
binds a 52,243-row public Data API re-sweep export and the separate 887-close
Gamma post-run evidence. The raw 21 MB export remains under `data/rust/` and is
not committed.

`2026-12-05_pilot_24h_attested_coverage.json` is the final 24h coverage report
using that attestation (SHA-256
`fe736d2d157d995dd8b58a0750c14c4912260c9337c562e6ee8de717eb057f72`). It
excludes 2,595 pre-session Data API overlap rows, observes 51,967 in-window
trades against the independent 52,243 denominator (`0.9947169956`, above the
0.95 threshold), and records 887/887 independent lifecycle closes. Remaining
readiness reasons are exactly two: the short-window Wellington leg's 0.8447
ready fraction and 24h < 7d. The journal still has no `SessionEnd`, so
`journal_verified=false`; this is not a completeness proof, an MM-readiness
claim, or a PnL claim.

`2026-12-05_pilot_24h_launch_decision.json` records the pre-launch gate on the
attested 24h report. It is `BLOCKED_PILOT_GATE` because the explicit
`--allow-exception` flag was not supplied; the current defects are the
short-window Wellington ready fraction and the full-window duration gate. This
is not an authorization to launch the 7-day collector.

`2026-12-05_pilot_24h_attested_v4_coverage.json` is the authoritative 24-hour
pilot rescan after ADR-043..048, produced by the release binary at
`git_sha=47b2ec2` (SHA-256
`67e9f5a3dc6abbf819457634d6fac1de2eea77959d7b3c2b133b1c6ffb0e6200`). It uses
the independently attested 52,243-trade / 887-close denominator file and
reports `status=DATA_COMPLETE`, `pilot_pass=true`, `mm_pass=false`, with the
single readiness reason `full duration 86475003ms is below 7d`. Key facts:
7,378 admitted/metadata-complete legs; `leg_active_ms=455,845,166,252`;
`leg_ready_ms=455,516,478,358`; `minimum_leg_ready_fraction=0.9989574188`;
`max_short_leg_unready_ms=37,115`; `max_startup_latency_ms=37,545`;
`unresolved_gap_seconds=61`; `touch_mismatch_fraction=0.0010774224`;
`trade_coverage=0.9947169956`; `settled_legs=172`; `active_event_clusters=378`;
`replay_pass=true`; `replay_fidelity_pass=true`. The historical journal still
has no `SessionEnd`, so `journal_verified=false`. This is a pilot data-threshold
verdict, not a completeness proof or an `MM_BACKTEST_READY` claim.

`2026-12-05_pilot_24h_v4_launch_decision.json` is the matching typed launch
decision at SHA-256
`a4eb2601a38a458a26e982ff23f7cf0c428f9399e1b8b9501388a957e315d75f`:
`decision=START_7D`, `pilot_status=DATA_COMPLETE`, `pilot_pass=true`,
`allow_exception=false`, `pnl_status=PNL_PENDING`, `production=NO-GO`.

The older `2026-12-05_pilot_24h_attested_coverage.json`,
`2026-12-05_pilot_24h_launch_decision.json`, ADR-040/041 intermediate scans,
and their `DATA_INCOMPLETE`/`BLOCKED_PILOT_GATE` verdicts are retained only as
history. Do not cite them as the current pilot verdict.

After the v4 evidence, ADR-049..053 added cross-shard content dedup/snapshot
handoff, typed library denominators, replay admission/deferred-terminal
ordering, final-mismatch fidelity, and catalog admission-failure isolation. A
v5 rescan of the same historical 24h journal is the next compact evidence file;
the seven-day run `6932bf6122014a95992324a1f452120d` is still in progress and
has no full-window evidence yet.

`2026-12-06_pilot_24h_strict_cross_shard_coverage.json` is the strict ADR-049
audit of the same historical 24h journal, produced by the release binary at
`git_sha=57c43f2` (SHA-256
`4d49a21d2d5d2e36e457a20326053343742682e398f61135e7d06cfc6a575ee3`). It
reports `DATA_BLOCKED`: `cross_shard_deltas=12,125,419`,
`cross_shard_duplicate_deltas=12,049,805`,
`cross_shard_deferred_deltas=6,051,184`,
`cross_shard_unmatched_deltas=21,457`, and one active admitted leg ending
`repair_required` (`unready_at_end_legs=1`, `replay_fidelity_pass=false`). The
core data gates otherwise match v4: `minimum_leg_ready_fraction=0.9989574188`,
`unresolved_gap_seconds=61`, `trade_coverage=0.9947169956`, 887/887 lifecycle
closes, 172 settled legs, and 378 active event clusters. The 21,457 unmatched
contents are the old binary's same-generation dual-subscription residual, not a
failure of the running 7-day collector's single-assignment token sets. The
historical journal is therefore **not** claimed replay-complete; the v4 pilot
launch decision remains historical evidence for the already-started 7-day run.

`2026-12-06_full_7d_2h24_snapshot.json` is the first live point-in-time
snapshot of the seven-day run `6932bf6122014a95992324a1f452120d`, captured at
2026-12-06 01:22 CST from a 2,303,233,594-byte APFS clone of the still-growing
journal. It is explicitly `IN_PROGRESS_NOT_COMPLETE` (SHA-256
`17be657208232574ae55bd8a855e3f4d7915b229f1554f9b90a9517a170ff0d7`). The
21.76M-record scan reports 5,840 admitted/metadata-complete legs, 229 observed
condition closes, `never_ready_legs=0`, `unready_at_end_legs=6` (all six in
active `repair_required` states at the scan instant), leg-ready fraction
`0.9978505051`, replay pass true, replay fidelity false solely because of those
six transient states, zero gap events, and zero unresolved gap seconds. Trade
coverage `0.6489450471` uses a self-audit denominator, not the independent
`denominator-sweep` required for the final gate. Storage growth measured about
22.7 GB/day compressed (7-day projection about 159 GB). This evidence is not a
completed-window or `MM_BACKTEST_READY` claim.

`2026-12-06_full_7d_2h45_snapshot.json` is the second live point-in-time
snapshot, captured at 2026-12-06 01:40 CST from a 2,592,398,561-byte APFS
clone after ADR-056 (SHA-256
`98f55c493b31b4729070ec63a53c31dc3438332f928f3b503453cde4ba9157e4`). It is
`IN_PROGRESS_NOT_COMPLETE`: 5,840 admitted/metadata-complete legs, 229 observed
condition closes, `never_ready_legs=0`, `unready_at_end_legs=4` (the four Hong
Kong 26°C legs, all active and `repair_required` at that instant), leg-ready
fraction `0.9980721822`, no gap events, zero unresolved gap seconds, replay
pass true, and replay fidelity false solely due to those four transient
states. The self-audit trade denominator now excludes the 3,168 pre-window
overlap rows and yields `1.0` by construction; it is explicitly not an
independent trade-coverage claim. The earlier 2h24 entry's `0.648945` figure
predates ADR-056 and is retained only as a historical denominator artifact,
not as evidence that 35% of trades were missing.

`2026-12-06_full_7d_catalog_reconciliation.json` reconciles the live active
Gamma catalog with the journal's append-only membership (SHA-256
`a65684d45f57c0d3ee55853ec16d5b8b9b76dc3fe046180cd1c26e9601017a13`). The
catalog snapshot at `observed_at_ms=1796492461619` has 2,691 active conditions
and 5,382 legs. The journal has 2,920 conditions / 5,840 legs across two
membership epochs; all 2,691 current catalog conditions and all 5,382 current
catalog legs are present in membership (zero missing). The 229 membership
conditions and 458 legs absent from the active catalog are the closed/removed
history recorded by 229 journal lifecycle closes: `2,920 - 229 = 2,691` and
`5,840 - 458 = 5,382`. This is an in-progress universe-coverage check, not a
completed-window readiness verdict.

`2026-12-06_full_7d_11h51_snapshot.json` is the 11h51m point-in-time scan of
the live seven-day journal, captured at 2026-12-06 10:47 CST from a
10,173,816,062-byte APFS clone (SHA-256
`231325d56f0fc0e0971f09d3a249c6c12f3d599b6458394d484a301ca5ffa628`). It is
`IN_PROGRESS_NOT_COMPLETE`: 96,498,413 records, 5,840 admitted/metadata-complete
legs, 561 observed condition closes, 4,718 active legs (matching the live
catalog), `never_ready_legs=0`, six active `repair_required` legs at the scan
instant, leg-ready fraction `0.9972661095`, minimum long-leg ready fraction
`0.9952026815`, maximum startup latency `32,833 ms`, 118-second maximum
unresolved gap, 11,880 disconnect gaps / 239 reconnects, touch-mismatch
fraction `0.0019713580`, replay pass true, and replay fidelity false solely
because of those six transient states. There were 90 trade sweeps (82 complete)
and 22,256 in-window public Data API trades; the self-audit trade ratio is 1.0
by construction and is not independent. Exact settlements are still zero at
this point. Storage growth measured ~20.59 GB/day compressed (7-day projection
~144.15 GB).

`2026-12-06_full_7d_11h51_catalog_reconciliation.json` records the 10:47
catalog check (SHA-256
`81709e0cf8d06ce79ed1707c6bcbac32c9ccab4be65ba012ca3a5419d53830ba`). The
active catalog contains 2,359 conditions / 4,718 legs; the journal has 2,920
admitted conditions / 5,840 legs and 561 observed closes. `5,840 - 2 * 561 =
4,718` exactly matches the active catalog leg count, and the current catalog is
a subset of the append-only membership. This is universe coverage, not a
completed-window verdict.

`2026-12-06_full_7d_11h51_resolution_sweep.json` summarizes the public Gamma
resolution sweep at 11h00m (SHA-256
`557c85e5b150f4707aafe9c7ca8c7d6f1dcc955d3ceec6b2ecf9ad6a26e697a9`). The
underlying 1.77 MB evidence at SHA-256
`758fb67bb3f6bc0416d712640f43227866bdbfe74ae777c5682750c29648eeaf` covered
all 2,920/2,920 admitted conditions with `sweep_complete=true`: 561 are
closed, 2,359 are missing, and its legacy parser reported zero exact UMA
settlements. This v1 summary predates ADR-058 and is retained as evidence of
the Gamma schema mismatch; its zero-settlement field is not current. The v2
summary below supersedes the settlement count.

`2026-12-06_full_7d_11h51_independent_denominator_check.json` records the first
end-to-end independent denominator check against the 11h51m scan (SHA-256
`d04268dbb2150d7c4488b0b4fea24d6d3782e0c69b3c6b72cc62e33b33987f5e`). The
hash-bound attestation `2026-12-06_full_7d_11h51_attested_denominators.json`
(SHA-256
`0a85d0acc42ce505a366d6b6aab7c5cfc50753ecc008a94ec1fbc1f9b20d0e28`) binds a
2,920-condition public Data API re-sweep and the 2,920/2,920 Gamma post-run
evidence. It reports 22,378 independent expected public trades versus 22,256
observed (`0.9945482169988381446063097685`, above the 0.95 profile threshold)
and 561/561 independent lifecycle closes. The check's trade and lifecycle
counts remain valid; its settlement field predates ADR-058 and is superseded by
the v2 summary below. It is still an in-progress window with six transient
active `repair_required` legs, not a completed 7-day or `MM_BACKTEST_READY`
claim.

`2026-12-06_full_7d_11h51_resolution_sweep_v2.json` corrects the earlier v1
resolution summary after ADR-058 (SHA-256
`3bbb1a38e93d2700245289f273ab7ed14f53fcb899e8d5181c5475bcff0842a1`). The
underlying 1.86 MB postrun evidence is at SHA-256
`d52c84431ffbf9fb09cb9005764f25336376229b698264354e80268214085e8d`. Gamma's
current rows expose `resolutionStatus` rather than the legacy singular
`umaResolutionStatus`; the v1 summary therefore undercounted settlements. The
v2 sweep covers 2,920/2,920 conditions and finds 561/561 closed conditions
inside the 11h51 journal window with exact `closedTime` + one-1/rest-0
settlement; 572/572 total closed conditions are exact when 11 post-window
closes are included. This is postrun evidence, not event-time replay data.

`2026-12-08_v15_coverage_pre_adr088_aborted.time` is the diagnostic timing of
an interrupted current-source coverage scan over the 9.88 GB v15 journal. The
scan consumed 3,925 seconds without finishing because the hot path recomputed
population gauges and cloned full book depth for every applied event. ADR-088
replaces those per-event calls with O(1) counter/status projections; this
timing file is a performance baseline, not a coverage or readiness report.

The 2026-12-08 ADR-088 candidate `a49343ff` (binary SHA-256
`941d869fea0cda1c50abc7894bcb9953084be61bba53dcbf8a2aa3efc4148fee`) rescanned
the archived v15 journal in 429.5 seconds. `2026-12-08_a49343ff_v15_coverage.json`
(SHA-256
`b16cf5614d3c438fa14d813c6ddf5268cde8f9fc8838eaaeaea54ff56c8fae3b`) confirms
5,884 admitted legs and a completed catalog observation, but reports
`DATA_BLOCKED`: the 1,472,447 ms maximum catalog gap exceeds 120 s, post-run
resolution evidence is incomplete, shard capacity was exceeded, 6,014 sequence
gaps exist, no applied snapshot/delta carries an exchange sequence, the public
hash/BBO fallback is unavailable, independent trade/lifecycle denominators are
absent, the pilot is below 24 h, and the full window is below 7d. The earlier
ADR-088 performance baseline is `2026-12-08_v15_coverage_pre_adr088_aborted.time`
(3,925 seconds before the O(1) health-projection fix).

`2026-12-08_a49343ff_v15_arbitrary_leg_replay.json` (SHA-256
`4913e9359182025e81bd7a002778759a8fe95cd63b87fcc41ef8fb0be7d5c7b8`) is the
candidate's receive-clock arbitrary-leg replay of 89,856,057 input records. It is
`pit_safe=true` and `journal_verified=true`, but the selected historical leg
has `execution_ready=false` with one gap, 121 unverified snapshots, and 21,365
unverified deltas under `public_hash_bbo_resync_v1`. This demonstrates the
fail-closed replay path, not MM-ready data.

`2026-12-08_a49343ff_v15_portfolio_replay_fail_closed.json` records the same
candidate refusing a two-leg public-L2 portfolio simulation on v15 because the
book requires a full-depth repair snapshot. The old v15 portfolio evidence is
historical and is not a current execution-readiness claim.

The final candidate for manual restart is commit `b7eadf92`
(`data/research/rust_collector/2026-12-08_b7eadf92_candidate_build.json`,
binary SHA-256
`b04b1aafb862d4b3c1489e5182bf8bba9302525395ef5344e8a2adabd2cbcb48`, 12,837,928
bytes). It rescanned v15 in 424.52 seconds
(`2026-12-08_b7eadf92_v15_coverage.json`, SHA-256
`ec55c7f03c87eee50e198980289be003e0f50f4f33e60d455c47ea96814354f7`), with
the same `DATA_BLOCKED` verdict. Its arbitrary-leg receive-clock replay
(`2026-12-08_b7eadf92_v15_arbitrary_leg_replay.json`, SHA-256
`2c630af2912f4e78d303d78331e16213ae2a6f2625308381211f2b20110e8edb`) is
`journal_verified=true`, `pit_safe=true`, but `execution_ready=false`. The two-leg
portfolio attempt on the same journal was refused as `REFUSED_REPAIR_REQUIRED_BOOK`
(`2026-12-08_b7eadf92_v15_portfolio_replay_fail_closed.json`, SHA-256
`c6d9d536b37b96f48af094dd4deaf49fbbedb0a720ac916f293608f4ea488bf3`). These
are enforcement and historical diagnostics, not completed-window MM evidence.

`2026-12-08_0509e7f6_v17_window_snapshot.json` (SHA-256
`4c54c4df82bd511559ccaae06113233fe0d3b810c9dca60d460984a3d3b24e7c`) is a
read-only APFS-clone snapshot of the still-running v17 journal taken at
2026-12-08 10:07 CST by the final `0509e7f6` candidate. The 4.83 GB clone
scanned in 214.01 seconds and is `IN_PROGRESS_NOT_COMPLETE`/`DATA_BLOCKED`:
45,188,426 records, 6,406 admitted legs, 584 legs never became usable, 9,751
gaps, 370,881 cross-shard unmatched deltas, 1,421,334 reconnects, 47 seconds of
maximum unresolved gap, and execution-ready tokens=0 under the current
public-hash policy. The live v17 status independently showed repeated websocket
HTTP 429 handshakes. This confirms the old run is diagnostic-only and must not
be treated as a pilot or MM-ready dataset.

`2026-12-08_53e5c9de_v17_window_snapshot_with_health.json` (SHA-256
`42477d44f6a7b91ca219f4d9d839bdcf0e17a2384bf9a8265e9ddc571de8fad2`) is the
post-sibling-copy live v17 scan. It scanned 4.84 GB in 208.29 seconds and now
reports `collector_append_errors=0`; the old v17 status still has no
`shard_capacity` object (`shard_capacity_ok=false`). The snapshot remains
`DATA_BLOCKED`: 6,406 legs, 584 never-ready legs, 9,751 gaps, 370,881 unmatched
cross-shard deltas, 1,495,733 reconnects, zero execution-ready tokens, and
derived-only trade/lifecycle denominators. This validates sibling propagation,
not MM readiness.
