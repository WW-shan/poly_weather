# Rust collector research evidence

This directory contains compact, reviewed evidence for the generic Rust
collector. Raw journals remain under `data/rust/` (gitignored) and are never
committed.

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
