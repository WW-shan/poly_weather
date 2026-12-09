# ADR index and decisions

## ADR-001: New generic Rust app, not a whole-app Python port

Status: accepted (2026-12-03)

Context: `rust-anything analyze --whole-app` reports one 12,425-LOC blocked
Python unit with dynamic code, shared state, async/concurrency, weather policy,
and unknown research dependencies. The requested end state is a generic
public-market collector with a deterministic replay/execution core.

Decision: create `rust/collector` as a new library + CLI. Keep the Python
collector untouched as a differential oracle and historical reference. Do not
mechanically translate the old supervision/research code.

Consequences: the new app can define a clean journal and event model; old
research reports remain valid only as historical evidence. Some transport
details must be reimplemented and differentially checked against small Python
fixtures.

## ADR-002: PIT replay uses local receive time by default

Status: accepted (2026-12-03)

Context: exchange timestamps can arrive out of order; using a future exchange
timestamp to admit a catalog epoch would leak information. The collector must
support event-time analysis and latency without confusing the two clocks.

Decision: default replay order is `(received_at_ms, sequence)`, with membership
selected at the same receive time. Exchange-time replay is an explicit
diagnostic mode. Both timestamps are persisted for every event.

Consequences: replay is conservative and causally defensible. Exchange-time
diagnostics can reveal out-of-order transport but are not labelled PIT-safe.

## ADR-003: Public L2 execution uses a bounded queue proxy

Status: accepted (2026-12-03)

Context: public L2 provides aggregated depth and public prints but no private
order id or own queue position.

Decision: implement `public_l2_touch_conservative_v1`, consume visible queue
ahead with opposing public prints, apply arrival latency and participation, and
mark every simulated fill `own_fill_exact = false`. Keep private queue/fill
facts `DATA_BLOCKED`.

Consequences: the simulator can compare queue-model sensitivity and inventory
paths, but cannot claim realized own fills or production-ready execution.

## ADR-004: Missing fee metadata is unknown, never zero

Status: accepted (2026-12-03)

Context: historical research code repeatedly had to reject missing fee
schedules. A missing schedule can hide nonzero fees.

Decision: store fee schedules as optional point-in-time facts. Synthesize zero
only when the public market explicitly says `feesEnabled=false`. Readiness
requires an explicit schedule or that explicit disabled fact at every quote
time.

Consequences: some markets remain `DATA_INCOMPLETE` rather than silently
overstating edge.

## ADR-005: Readiness is measured, configurable, and separate from PnL

Status: accepted (2026-12-03)

Context: a positive historical result is not evidence that a data set can
support an MM backtest.

Decision: implement a coverage/readiness evaluator with pilot and full-MM
thresholds in the profile. Emit `DATA_BLOCKED`, `DATA_INCOMPLETE`,
`DATA_COMPLETE`, and `MM_BACKTEST_READY` as data states. Never emit a profit
claim. Keep `PNL_PENDING` and `NO-GO` in every report until their separate
gates are satisfied.

Consequences: a collector can be operationally healthy while its data is still
not sufficient for MM backtesting.


## ADR-006: Canonical public trades are Data API taker-only prints

Status: accepted (2026-12-03)

Context: the Data API exposes both a taker-only view and a participant view.
The participant view returns maker and taker rows for one economic print.
Using it directly would double-count queue consumption and inflate trade
coverage. The public WebSocket `last_trade_price` stream is useful as a live
signal but does not carry the same participant identity.

Decision: persist both sources explicitly. The canonical execution tape is the
condition-scoped `/v2/trades?condition=...&takerOnly=true` view, swept with
opaque cursors and a checkpoint/overlap window. Execution ignores `clob_ws`
prints. Each sweep appends a `TradeSweep` record so a complete pass is
auditable rather than inferred from a log line.

Consequences: missing or failed sweeps produce `DATA_INCOMPLETE`; the operator
can still supply an independent `--expected-trades` denominator for a stricter
coverage audit.

## ADR-007: Compress the live journal in bounded gzip members

Status: accepted (2026-12-03)

Context: a full-universe canary produced roughly 1.5 MB/s of JSON records and
would exceed 100 GB/day uncompressed. Compression must not break append-only
hash-chain replay.

Decision: journal records stay logically JSONL and retain their sequence/hash
chain. The live writer accumulates at most 256 KiB of uncompressed records,
then appends one independent gzip member. The reader uses a multi-member gzip
stream. Runtime reports measure uncompressed and on-disk compressed bytes.

Consequences: expected full-universe on-disk growth is roughly 0.2 MB/s from
the first canaries (about 16 GB/day compressed), to be replaced by the measured
24-hour pilot figure. A crash loses at most the current unflushed member.

## ADR-008: Settlement requires exact Gamma closedTime plus UMA 0/1 resolution

Status: accepted (2026-12-03)

Context: Polymarket `endDate`, titles, last trade prices, and partially populated
outcome price vectors do not prove when or how a market resolved. Historical
research repeatedly treated ambiguous 0.5/0.5 outcomes as settled by mistake.

Decision: poll `/markets?condition_ids=...&closed=true` for conditions absent
from the active catalog. Emit `Lifecycle(Closed)` only when Gamma supplies a
valid `closedTime`. Emit `Settlement` only when `umaResolutionStatus=resolved`
and the outcome vector contains exactly one `1` with every other outcome `0`.
The winning token must match the admitted condition's token set.

Consequences: a closed market with missing/ambiguous resolution remains
unsettled and keeps the run `DATA_INCOMPLETE`; no title, price, or end-date
inference is allowed.

## ADR-009: Stream journals and filter replay by target leg

Status: accepted (2026-12-03)

Context: a 2.5-minute full-universe canary produced 450k records; a 24-hour
pilot would produce hundreds of millions. Loading and sorting the entire
journal is not viable, and replaying every unrelated leg's deltas is
unnecessarily expensive.

Decision: `JournalReader` streams plain or multi-member gzip journals with
sequence/hash validation. `OrderedJournalReader` sorts a bounded receive-time
window (100k records in operator commands) so append-order and receive-time
reordering remain controlled without an unbounded global sort. Single-leg
replay filters book/trade/tick/gap events to the requested legs while still
processing membership and relevant lifecycle/settlement records.

Consequences: coverage and replay memory stay bounded by the book cache and
reorder window rather than total journal size. A record delayed beyond the
reorder window could be observed late; the journal/sequence evidence remains
intact and the bounded window is reported in the operator path.

## ADR-010: Fill missing public tick/min-size metadata from CLOB before admission

Status: accepted (2026-12-03)

Context: Gamma occasionally omits `orderMinSize` even for an active market;
retaining that as unknown blocks execution for otherwise usable legs. The
public CLOB market endpoint is a separate authoritative public source for
`minimum_order_size` and `minimum_tick_size`.

Decision: enrich only missing tick/min-size fields from
`https://clob.polymarket.com/markets/{condition_id}` before constructing the
membership epoch. Do not infer a missing fee schedule; fees remain unknown
unless Gamma supplies a schedule or explicitly says `feesEnabled=false`.

Consequences: the latest full-universe canary had 4,518/4,518 metadata-complete
legs, including the one Gamma row with omitted minimum size, while fee
uncertainty still fails closed.

## ADR-011: BBO reconciliation plus periodic full-depth REST resync bounds public-feed drift

Status: accepted (2026-12-03)

Context: the public market-channel `price_change` frame carries a per-token
`hash` and `best_bid`/`best_ask`, but no exchange sequence number. The journal
sequence proves local write order, not exchange continuity. Treating a missing
exchange sequence as healthy would silently allow missed deltas and make
full-depth replay unreliable.

Decision: persist the exchange-provided per-token hash and BBO with every
delta. During deterministic replay, after applying each token's grouped
changes, require the reconstructed touch to equal the exchange BBO (with the
documented empty-side sentinels bid=0 and ask=1 normalized to no level).
A mismatch is retained as a `touch_mismatch` repair signal: it sets
`repair_required` and blocks simulated execution, but does not fabricate a
hard `Gap`, because the initial dump and a live delta can race and the next
delta often restores the touch. Every connected shard also performs a
full-depth REST `/books` reconciliation on a configurable interval (default
240 seconds, below the 300-second pilot gap threshold), recording the trigger
on `RestRepair` and appending fresh snapshots that clear `repair_required`.
Exchange sequence remains optional and is enforced when present; its absence
is explicit rather than invented.

Consequences: silent touch drift is surfaced on the next delta, while
deeper-level drift is bounded by the REST resync interval. This is not proof of
exact exchange state; an unobserved deep-level change can remain until the next
full-depth snapshot. The readiness report gates on the longest single gap
segment and on a profile-configured touch-mismatch ratio (default 0.5%), and
operators must not describe public-feed replay as sequence-proven.

The bid=0 / ask=1 sentinel is treated as authoritative empty-side state and
clears that side; stale snapshots are ignored rather than counted as gaps,
while a repair-required book accepts a later full-depth snapshot even if its
exchange timestamp is older than the last live delta.

## ADR-012: Catalog absence is a resolution candidate, not a lifecycle event

Status: accepted (2026-12-03)

Context: a Gamma catalog poll can transiently omit conditions while pagination
or upstream state changes. The first pilot journal showed 33 false
`Inactive`/`Active` pairs caused solely by such omissions, which closed coverage
windows and confused lifecycle counts.

Decision: a condition absent from one active-catalog page is only a candidate
for the exact Gamma resolution poller. It never mutates the live market cache,
never emits `Inactive`, and never closes token coverage. `Closed` requires a
valid `closedTime`; `Settlement` requires the exact UMA 0/1 evidence in ADR-008.

Consequences: the append-only membership and trade-sweep set remain stable
across transient catalog omissions. A genuinely closed market is removed from
future sweep work only through exact public closure/settlement evidence, not
through absence inference.

## ADR-013: Seven-day full-MM window selected from measured storage

Status: accepted (2026-12-03, user decision)

Context: the live post-fix run measures roughly 30-31 GB/day of final gzip
level-9 journal on the current full weather universe. A 14-day window would
need about 420-440 GB, exceeding the host's roughly 320 GB free space. The
pilot can produce enough event clusters, public trades, lifecycle closes, and
settled legs much earlier than 14 days, so 14 days was an arbitrary extra
retention burden rather than an MM-backtest requirement.

Decision: the full-MM policy window is 7 calendar days
(`full_min_days = 7`). Keep the 24-hour pilot gate unchanged. Keep the 14-day
storage projection in reports only as a diagnostic metric. Do not claim
`MM_BACKTEST_READY` until a real 7-day window satisfies all replay, coverage,
lifecycle, settlement, fee/tick/min-size, and storage gates.

Consequences: the projected full window is about 210 GB, leaving headroom on
the current 318 GB free volume. The collector does not silently prune raw
journals; retention remains an explicit operator decision, and any future
longer window still requires external storage or a reviewed retention policy.

## ADR-014: O(1) session finalization, streamed execution replay, and disk reserve

Status: accepted (2026-12-03)

Context: the first live pilot exposed three operational risks that do not show
up in short canaries. Finalization called `read_journal()` and materialized the
entire journal just to report a record count, which cannot survive a 24-hour
or 7-day session on a 16 GiB host. The `simulate` command loaded all records
before replay, so the same session would fail even if collection succeeded. A
7-day run at the measured ~31 GB/day also leaves limited filesystem headroom.

Decision:

1. Session finalization uses the writer's monotonic successful-append count
   (`JournalWriter::sequence`) and incremental logical-byte counter, and never
   re-reads or decompresses the journal. The final heartbeat is appended and
   synced first, so both values include the terminal record.
2. `simulate` and the new `simulate-portfolio` command stream a journal through
   `OrderedJournalReader` and retain only target-token books, public trades,
   gaps, tick changes, and the target condition's settlements. The portfolio
   command accepts repeated `<token>:<buy|sell>:<price>:<size>` orders and
   reports multi-leg inventory plus exact-settlement clearing.
3. `collect --min-free-gib N` checks free space at startup and every 60
   seconds. If free space falls below the reserve, the session stops with
   `stop_reason=disk_reserve` and records the condition in `last_error` and
   the manifest. It never prunes journals silently.
4. Readiness duration gates compare exact milliseconds, not truncated integer
   days, so an exactly 7-day journal passes without an off-by-one boundary.
5. Trade sweeps that exhaust the per-condition page cap are marked
   `truncated=true` and never counted as complete; the weather profile raises
   the cap from 2 to 10 pages while retaining the completeness guard.

Consequences: operator memory is bounded by the book cache and reorder window,
not journal size; the 7-day run can stop safely before exhausting the volume;
and a full session report remains valid even when the journal is far larger
than RAM. The already-running 24-hour pilot was launched before this fix and
may fail only during finalization; its synced journal remains valid and must
be evaluated with the fixed streaming binary.

## ADR-015: Settlement deduplication and pending-resolution queue hygiene

Status: accepted (2026-12-03)

Context: the live 24-hour pilot journal showed 5,687 Settlement records for only
36 distinct settled conditions (up to 291 copies each). Catalog reconciliation
reports the same absent conditions on every poll, and the old resolver
re-inserted them into the pending map after settlement. This wasted public
requests, inflated the journal, and could starve newer resolution candidates.

Decision: keep a shared settled-condition set. A successful exact settlement
marks the condition settled, removes it from the pending map, and suppresses
future re-queueing from absent-catalog observations. Batch selection filters
settled conditions before the 20-condition limit. Lock order is settled set
before pending map everywhere to avoid deadlock. A settlement append failure
does not mark the condition settled, so the next poll retries it.

Consequences: each settled condition gets exactly one Settlement record after
the fix. The already-running 24-hour pilot (old binary) retains historical
duplicate records; coverage deduplicates by condition/token, and the 7-day run
will use the fixed binary. No private lifecycle claim is made.

## ADR-016: Membership admission uses post-fetch observation timestamps

Status: accepted (2026-12-03)

Context: catalog polling and required tick/min-size enrichment are network
operations. The earlier code captured `observed_at_ms` before the request and
then used it for the membership epoch, which backdated the moment a market
became known to the collector by the whole fetch/enrichment duration. That is
a point-in-time violation for replay.

Decision: the initial membership epoch and every catalog-new epoch use a
timestamp captured only after the catalog page and required public metadata
enrichment are available. The page's request-start timestamp remains source
provenance, not the membership admission time. Trade sweeps start from the
session start timestamp rather than from the trade task's later launch time.

Consequences: replay cannot admit a market before its catalog row and required
metadata were actually observed. Initial readiness warm-up is measured from
actual availability, and a new listing's coverage window starts when it is
subscribable. The session deadline is computed after setup, so an exactly
7-day run still exceeds the 7-day gate.

## ADR-017: Separate data-readiness from execution eligibility for touch mismatches

Status: accepted (2026-12-03)

Context: the 4-hour live scan reported 96.3% ready leg-time while the live
collector reported all 5,926 legs ready. Diagnostics showed the replay counted
`repair_required` touch mismatches and stale/idempotent deltas as hard
missing-data gaps. The public feed can split one exchange batch across several
`price_change` frames and can retransmit stale deltas; a transient touch
mismatch does not mean the full-depth book is absent.

Decision: coverage readiness measures full-depth data presence. A book with a
snapshot and all observed deltas is ready even while `repair_required` is set;
touch mismatches remain a separate ratio gate. Execution and queue simulation
continue to refuse `repair_required` books until a fresh full-depth snapshot
clears the flag. Stale/idempotent deltas are ignored for readiness; actual
`delta_before_snapshot`, sequence gap, generation change, and
`server_time_regression` was treated as a readiness gap at that point; ADR-020
later reclassified it as a repair signal after live evidence showed the public
feed has no reliable per-delta exchange order.

Consequences: the same journal yields a data-readiness statement and an
execution-eligibility statement instead of conflating them. A 5-hour
hash-bound diagnostic after the change (actually about 4h21m into the
session, despite its original 5-hour filename) reported 99.37% data-ready
leg-time and only startup/server-time gap reasons, with 0.134% touch
mismatches. This does not claim exact exchange state or private queue/fill
facts.

## ADR-018: Count only exact settlements as settled legs; name the trade-coverage denominator

Status: accepted (2026-12-03)

Context: the coverage scanner's `settled_legs` count came from a token set
populated on Settlement events, but that exact-settlement invariant was
implicit and untested; a `Closed` lifecycle can be observed before a UMA
resolution is final (or without an exact winner), so reviewers could mistake
closed conditions for settled legs. Separately, when no independent trade
count is supplied, the scanner derives `expected_public_trades` from its own
deduplicated Data API writes; the report showed only the number, not whether it
was an independent count or a self-audit denominator.

Decision: `settled_legs` is defined explicitly as all admitted outcome legs of
conditions that carry an exact public Settlement event (exact Gamma
`closedTime` plus UMA resolved 0/1). A Closed-only condition contributes to
lifecycle-close coverage but not to settled legs, and a regression test now
pins that behavior. Coverage reports also carry `trade_coverage` and a
`trade_coverage_basis` value: `independent_operator_supplied`,
`derived_observed_public_trades`, or `missing`. A derived denominator is
explicitly a self-audit consistency check, not external truth; an
operator-supplied `--expected-trades` count takes precedence.

Consequences: the 24-hour pilot and 7-day window are evaluated against explicit
exact-settlement evidence. Any report using the derived denominator says so.
The FULL_WINDOW contract was amended before activation to call the gate
`exact-settled outcome legs`; the already-produced early diagnostics keep their
historical values and remain non-readiness evidence.

## ADR-019: Ignore duplicate public-feed deliveries from non-owning shards

Status: accepted (2026-12-03)

Context: the six-hour pilot scan reported a 479-second unresolved gap for token
`6699051984...4932` with reason `server_time_regression`. Event-level
inspection showed the same token's `book_delta` stream arriving on both shard
44 (its subscribed chunk and the source of every full-depth snapshot) and
shard 8 (a non-owning connection). A sample of the first ten million book
deltas found 564 of 5,438 tokens receiving deltas from more than one shard.
The public market channel can therefore deliver extra assets beyond the
connection's requested `assets_ids`. Replaying those copies interleaved by
receive time produced false server-time regressions, readiness gaps, and
unnecessary REST repair demand.

Decision: the collector filters every parsed market event against the shard's
assigned token set before journaling it. The replay book cache also treats the
shard that established a ready snapshot as the book owner; a delta or snapshot
from any other shard is counted as `cross_shard_delta` /
`cross_shard_snapshot` and is not applied and does not create a gap. Pending
deltas retain their origin shard and generation so a later snapshot does not
launder a duplicate into the owning stream. When a book is not ready, the
first valid snapshot from any shard may establish ownership; this preserves
failover instead of hard-coding a permanent owner.

Consequences: new journals no longer store duplicate cross-shard feed
records, reducing volume and avoiding false `server_time_regression` gaps. The
already-running 24-hour pilot journal retains the duplicate records as raw
history, but the fixed replay ignores them, so its final coverage is evaluated
on one authoritative stream per token. Exact public settlement, private queue,
and PnL boundaries are unchanged.

## ADR-020: Treat server-time regression as a repair signal and retry failed REST repairs

Status: accepted (2026-12-03)

Context: after cross-shard duplicates were suppressed, a live scan still found
a 479-second gap for token `1260744277...8353`. Its only shard produced bursts
of `price_change` deltas whose exchange timestamps regressed by more than the
one-second causal window. The public market channel has no per-delta exchange
sequence, so treating every timestamp regression as a hard missing-data gap
invalided an otherwise present full-depth book and then waited for the next
240-second REST snapshot. That snapshot cycle itself failed once at 21:07:39,
extending the unready interval to 480 seconds.

Decision: a delta whose exchange timestamp regresses beyond the causal window
is a `server_time_regression` repair signal. The delta is not applied, the
existing full-depth book remains data-ready, and execution is refused until a
fresh full-depth snapshot clears `repair_required`. True continuity failures
(`sequence_gap`, `generation_change`, `delta_before_snapshot`, disconnect)
remain hard readiness gaps. The collector also retries a failed public
`/books` repair up to three times with short bounded delays before recording a
failed repair.

Consequences: coverage no longer counts timestamp disorder as missing data,
but the execution simulator still refuses `repair_required` books. A single
transient `/books` failure no longer leaves a genuinely gapped book unresolved
for a full resync cycle. The report exposes `server_time_regressions`,
`cross_shard_deltas`, and `cross_shard_snapshots` separately so the repair
workload and duplicate feeds stay auditable.

## ADR-021: Rotate resolution polling so unresolved closes cannot starve later conditions

Status: accepted (2026-12-04)

Context: the resolution worker took the first 20 keys of a `BTreeMap` of
catalog-absent conditions on every poll. A closed condition that Gamma kept
unresolved (or returned as an ambiguous 0.5/0.5 row) remained in that map and
was selected again on the next poll. Lexicographically later closed conditions
could therefore starve indefinitely. During the old 24-hour pilot, lifecycle
closes grew much more slowly than catalog absences, and a large set of active
tokens had no recent book. The already-running pilot uses the old binary and
retains this historical behavior; it must not be presented as complete
lifecycle coverage.

Decision: the resolution worker keeps a lexicographic cursor and rotates
through the pending set, wrapping at the end. The weather profile polls every
10 seconds instead of 30. A batch still contains at most the Gamma API's
20-condition limit. Settled conditions remain excluded from every batch.

Consequences: every pending condition is visited in bounded rotation, so one
unresolved or malformed close cannot block later exact resolutions. The
24-hour pilot's final scan may still report less than complete lifecycle
coverage because it was collected by the old binary; that is a historical
limitation, not a reason to weaken the 7-day gate. The 7-day run uses the
rotating worker.

## ADR-022: Allow the 7-day window after a documented old-pilot resolver exception

Status: accepted (2026-12-04)

Context: the 24-hour pilot was launched before the rotating resolution worker
was implemented. A point-in-time scan at 18.1 hours found 95.7% ready
leg-time, a 29,385-second maximum gap, and 564 boundary-unready tokens. The
sampled unready tokens were closed December 3 weather markets whose exact
`closedTime` was available from public Gamma, but the old worker's fixed
first-20 pending selection never reached them. The defect is fixed by ADR-021
and the 7-day launch binary is rebuilt from that source. The pilot's measured
storage is still valid: the 18.1-hour journal was about 17 GB, and the 6h44
scan projected about 187 GB for 7 days against 299 GB free with a 40 GiB
reserve.

Decision: the transition from the 24-hour pilot to the 7-day window may use
`START_7D_WITH_PILOT_EXCEPTION` only when all of the following hold:
the pilot is `DATA_INCOMPLETE` solely for ready-fraction/gap or full-window-only
reasons; the exception is explicitly requested by the operator; the launch
decision records `old_non_rotating_resolution_worker`; and the release is
rebuilt after the pilot scan. The pilot itself remains `DATA_INCOMPLETE` and
is never relabeled `DATA_COMPLETE`. The 7-day readiness gates are unchanged.

Consequences: the final window starts without pretending the old pilot passed.
If the rotating resolver does not eliminate the stale-close gaps during the
7-day run, the 7-day coverage report still fails. The launch decision and
evidence must carry the exception text.

## ADR-023: Treat post-run Gamma resolutions as separate, non-backdated evidence

Status: accepted (2026-12-04)

Context: a condition can close near the end of a collection window after the
event-time resolver's last successful poll. Its public Gamma `closedTime` and
UMA 0/1 result may be available immediately after the journal is finalized.
Using that later observation to rewrite the event-time journal would create
look-ahead bias; ignoring it would leave otherwise explainable boundary
unready tokens in coverage.

Decision: `resolution-sweep` reads the append-only membership epochs, queries
public Gamma in batches of at most 20 conditions, and writes a separate
`polyweather.postrun_resolution_evidence.v1` document with
`postrun=true`. A row can close coverage only when its condition was admitted
and its exact public `closedTime` lies inside the journal window. Exact
settlement still requires both that timestamp and a UMA-resolved 0/1 outcome
set. Rows with a mismatched condition or token set are `invalid`; absent rows
are `missing`. The loader rejects a document without `postrun=true`, and
coverage refuses evidence whose session id does not match the journal. The
coverage report records how many post-run closes and settlements were applied,
but the raw journal and replay clock remain unchanged.

Consequences: post-run evidence can explain a boundary close without being
replayed as if it were known before the close. It cannot turn an incomplete
journal into MM-ready data, cannot supply private queue/fill facts, and does
not change `DATA_BLOCKED`, `PNL_PENDING`, or `NO-GO`.

## ADR-024: Retry transient Gamma batches in the post-run sweep

Status: accepted (2026-12-04)

Context: a full-window `resolution-sweep` can issue hundreds of public Gamma
requests. One transient transport failure must not discard an otherwise
complete post-run evidence pass.

Decision: each Gamma batch is attempted up to three times with bounded linear
backoff (0.5s then 1s). The final failure still aborts the sweep with the batch
number in the error context; no partial evidence document is published.

Consequences: transient failures are less likely to block finalization, while
persistent failures remain explicit and fail closed. The sweep still publishes
only one complete, schema-checked evidence document.

## ADR-025: Refuse execution quotes for non-tradeable public markets

Status: accepted (2026-12-04)

Context: public catalog metadata carries `active`, `closed`, and
`acceptingOrders` state. A point-in-time replay must not create simulated
maker fills for a market that was closed, inactive, or not accepting orders at
the quote time, even when an old full-depth book snapshot is still cached.

Decision: `ExecutionSimulator::submit_order` rejects orders unless the latest
point-in-time market metadata says the market is active, not closed, and
accepting orders. The checks run before book, tick, minimum-size, or queue
validation. Streaming replay applies public `Lifecycle` and `Settlement`
records to the target market metadata before considering later book snapshots.

Consequences: a stale book cannot make a closed or paused market executable.
Public L2 still cannot prove private order state or exact own queue position;
streaming replay also cancels simulated resting orders on a public close or
settlement and refuses later trade prints for the condition. Every simulated
fill remains `own_fill_exact=false`.

## ADR-026: Make readiness denominators explicit and report the applied policy

Status: accepted (2026-12-04)

Context: a read-only audit found that the readiness chain could hide short or
zero-duration unready legs. `unready_tokens` excluded every token whose
condition had closed, and `min_leg_ready_fraction` compared the pooled
`sum(ready_ms)/sum(active_ms)` ratio instead of a worst-leg ratio. A closed leg
that never held a usable book could therefore disappear from replay fidelity,
and a short bad leg could be diluted by thousands of healthy legs. The same
audit found that out-of-scope feed events were not a gate, a zero book-delta
denominator made the touch-mismatch gate silently pass, and the applied
thresholds were absent from the coverage report.

Decision: readiness now requires `book_delta_events > 0`, rejects any
`out_of_scope_events > 0`, and uses the minimum per-leg ready-time fraction over
legs with positive active time as `min_leg_ready_fraction`. Replay fidelity
tracks `ever_ready` per admitted token and reports every never-ready token,
including one whose condition later closed. Only in-scope applied deltas form
the touch-mismatch denominator; out-of-scope Data API trades do not count toward
the full-window trade gate. Every coverage report embeds the complete
`ReadinessPolicy` (all thresholds plus `queue_model`). Profile parsing rejects
unknown queue models and out-of-range fraction thresholds instead of silently
ignoring them.

Consequences: this is stricter than the old evaluator; a journal that passed
because of a closed or short unready leg can now be `DATA_INCOMPLETE` or
`DATA_BLOCKED`. Public L2 still cannot provide private order IDs, exact own
queue position, or exact own fills, so `PNL_PENDING` and `NO-GO` are unchanged.

## ADR-027: Count only markets still active and unclosed as active event clusters

Status: accepted (2026-12-04)

Context: `active_event_clusters` was computed as the number of distinct event
slugs across every market ever seen in the journal, including markets that were
already closed or inactive. The full-window gate `full_min_active_events=20`
therefore compared against a denominator that could not shrink: a condition that
closed during the window still counted as an active event, so a window that no
longer contained 20 genuinely tradeable events could still pass. This was a
fail-open against the gate's intent.

Decision: `active_event_clusters` now counts distinct event slugs over markets
whose final maintained state is `active && !closed`. A market with no lifecycle
or settlement event retains its admission metadata (`active=true`,
`closed=false`) and is counted as active. A market that received a public
`LifecycleState::Closed` or settlement, or whose metadata marks it inactive, is
excluded. The field name, type, and JSON shape are unchanged.

Consequences: the gate is strictly stricter. The regression test
`active_event_clusters_exclude_a_market_closed_during_the_window` and the
updated expectation in `coverage_measures_ready_and_gap_intervals_per_leg`
(`1` -> `0`) both fail if the filter is removed, which was confirmed by
mutation. A journal whose only events closed mid-window now reports `0` active
clusters and fails the full-window gate.

## ADR-028: `collect` exits non-zero unless the stop reason is a clean completion

Status: accepted (2026-12-04)

Context: `collect` decided success from `report.status != "stopped"` alone, and
`status` is derived by `collector_status(ready_tokens, append_errors)`, which
never inspects the stop reason. A run ended by `max_events`, `interrupted`,
or `disk_reserve` therefore exited `0` whenever it had at least one ready token
and no append error. A launch script or CI step that used the exit code as the
completion signal would treat a truncated window as a complete collection.

Decision: success now requires both conjuncts via
`collect_exit_is_success(stop_reason, status)`: `stop_reason` must be
`stopped` or `duration_complete`, and `status` must be `stopped`. Unknown stop
reasons fail closed. The four `stop.store(true)` sites inside the shard, trade,
and resolution tasks do not set a stop reason; they all follow an append
failure, which increments `append_errors`, which makes `collector_status` return
`degraded`, which the `status == "stopped"` conjunct rejects. No false-success
path remains.

Consequences: `collect` exit codes change. Any caller that previously relied on
exit `0` for `max_events`, `interrupted`, or `disk_reserve` now sees a non-zero
exit and an error naming both the stop reason and the status. The unit test
`collect_exit_is_success_only_for_a_clean_completion` covers every known reason
plus an unknown reason and a degraded status; removing the `stop_reason` conjunct
makes it fail, confirmed by mutation.

## ADR-029: Exchange-timestamp order is not a causally meaningful clock

Status: accepted (2026-12-04)

Context: replay supports an `--clock exchange` mode that reorders records by
`exchange_ts_ms` inside a bounded buffer. Before enabling it for a full window,
the real 24-hour pilot journal was measured to decide whether the reorder buffer
can bound the disorder, and whether exchange order is even meaningful.

Decision: measured over all 232,452,444 records of the pilot journal
(24,708,357,982 compressed bytes, 538.28s, zero parse errors, zero sequence
gaps, sequence 1..232,452,444):

- `exchange_ts_ms` min 1790370938000, max 1796370512824, with 188,427,039
  regressions. Maximum regression depth is 5,914,031,684 ms (~68.5 days).
  4,254 regressions exceed 24h.
- `exchange_ts_ms` reorder window: maximum 3,936 records (strict variant 3,938).
  Zero windows exceed 10,000 records.
- `received_at_ms` control: 8,303,638 regressions, maximum depth 39,829 ms
  (~40s), maximum window 5,171 records (strict 5,270). Zero exceed 10,000.

The reorder buffer of `max_buffer = 100,000` records holds for both clocks with
roughly 25x headroom, so exchange-order reading is *feasible*. It is not
*proven*: that requires an actual `--clock exchange` run. The ~68.5-day maximum
exchange depth shows exchange timestamps carry historical `closedTime`-style
values and are heavily non-monotonic, so exchange order is not causally
meaningful. Receive order remains the defensible clock for replay.

Consequences: `--clock exchange` stays available but is not the default and is
not used to claim readiness. No readiness or coverage gate depends on exchange
ordering. The measurement artifacts were scratch and have been removed; the
numbers above are the durable record.

## ADR-030: A journal must end with `SessionEnd`, and an unverified journal fails fast

Status: accepted (2026-12-04)

Context: a journal without a terminal marker is indistinguishable from a shorter
complete one, so an interrupted or truncated collection could be read as a
complete window. The 24-hour pilot journal (last record sequence 232,452,444, a
`heartbeat`, no `SessionEnd`) is exactly that case. Reading it also used to be
very slow: a full scan to discover the missing marker took 1266.79s before the
tail pre-pass existed.

Decision: `SessionEnd` is enforced as the final record. Records after a
`SessionEnd` are an error, and a journal whose last record is not `SessionEnd`
is reported as interrupted, truncated, or malformed. To keep that check O(1) in
journal size, `read_journal` and `OrderedJournalReader::open` run a tail
pre-pass (`JOURNAL_TAIL_PREPASS_BYTES = 512 * 1024`,
`JOURNAL_TAIL_DECODE_LIMIT = 2 * 1024 * 1024`) before any full scan. The
pre-pass is strictly one-sided: any ambiguity in the tail falls back to the full
scan rather than guessing. It is attached to the two high-level readers, not to
the low-level `JournalReader::open`, so raw streaming keeps its existing
semantics. `--allow-unverified-journal` remains an explicit opt-in that reads
such a journal anyway and records `journal_verified=false` in the report.

Consequences: the same 24.7 GB unverified journal now fails with exit 1 in about
1s instead of 1266.79s. The pilot evidence chain runs with
`--allow-unverified-journal` and every derived report carries
`journal_verified=false`, so no report can present an unverified journal as a
complete window. `data/rust/pilot-snapshots/final-coverage-24h.json` is 0 bytes
because the old binary hit the slow EOF failure; it is stale evidence, not a
valid coverage result.

## ADR-031: Coverage reports carry the applied readiness policy

Status: accepted (2026-12-04)

Context: a coverage report is the artifact a launch gate reads. If the
thresholds that produced a verdict are not in the report, a later reader cannot
tell whether a `DATA_BLOCKED` verdict came from a strict policy or a lax one,
and a policy change silently changes verdicts without leaving a trace in the
evidence.

Decision: every coverage report embeds the complete `ReadinessPolicy` that was
applied, including all thresholds and `queue_model`, alongside
`journal_verified` and `journal_verification_note`. Profile parsing rejects
unknown queue models and out-of-range fraction thresholds rather than ignoring
them.

Consequences: a coverage report is self-describing and reproducible against its
own policy. Comparing two reports with different verdicts now also shows whether
the policy changed. `queue_model` is enforced end to end: `main.rs` passes
`&profile.queue_model` into the simulation paths and `execution.rs` resolves it
through `QueueModel::from_name`, so a profile cannot name a queue model that the
simulator ignores.

## ADR-032: Point-in-time guards and read-side trade dedup are part of replay

Status: accepted (2026-12-04)

Context: replay must not use information that was not yet observable at a
decision time, and must not double-count a public trade that the feed delivered
more than once. Both are silent failure modes: a future observation folded into
an earlier decision looks like a correct replay, and a duplicated trade inflates
the trade count that feeds the readiness gate.

Decision: replay applies a point-in-time guard to public `Lifecycle` and
`Settlement` records: if `record.received_at_ms > decision_time`, the record is
counted in `future_observed_events` and skipped. Replay also dedups public
trades on the read side using a `public_trade_keys` set, counting skips in
`duplicate_public_trades`. Both counters are exposed in the replay JSON summary.
An exchange-clock variant of the same guard is covered by a unit test in
`main.rs`.

Consequences: a replay cannot fold a later close or settlement into an earlier
decision, so a market that was still tradeable at the decision time stays
tradeable. Duplicate public trade deliveries no longer inflate
`public_trades`. Both counters are visible in the replay summary, so a report
that silently dropped events or double-counted trades is detectable.

## ADR-033: Cancel/replace is a first-class simulated operation

Status: accepted (2026-12-04)

Context: cancel/replace is core market-making behaviour: a strategy re-quotes a
resting order when the book moves. The simulator had `cancel_order` but no way
to reprice a resting order, so any strategy that re-quotes could not be
simulated at all. Separately, order latency was enforced in `on_public_trade`
but every one of the 15 existing tests used `latency_ms: 0`, so nothing proved
the arrival delay was load-bearing.

Decision: `replace_order(order_id, new_price, new_size, at_ms)` reprices a
resting maker order in place. It reuses `submit_order` for validation, so a
replace cannot bypass the market-tradeable, book-ready, tick-alignment,
minimum-size, or non-crossing gates. The queue ahead is recomputed at the new
price, because a repriced order re-enters the queue and does not inherit the
priority it held at the old price. Filled quantity is retained: `size` is the
new total and the remainder is `size - filled`, so a replace cannot resurrect
already-filled size. Replacing an unknown order is an error, not a silent
no-op. A fully filled order has nothing left resting and is removed. The
replace instruction is issued at `at_ms` and reaches the venue after the
configured latency, exactly like a submit.

Consequences: a re-quoting strategy is now simulatable. `own_fill_exact` stays
`false` for every fill including replaced orders, because public L2 cannot
supply private order IDs or exact own queue position. Two new tests were made
load-bearing by mutation: the latency test places an order at a price with no
visible queue ahead so latency is the only gate, and the queue-recompute test
uses a size-7 probe that would fill if the replace had inherited the old queue
of 5 instead of recomputing 12. An earlier version of the latency test passed
against a latency-ignoring mutation because the visible queue absorbed the
early print; that was a test defect, not an implementation defect, and it was
fixed rather than accepted.

## ADR-034: Weather is a profile, verified against a live non-weather category

Status: accepted (2026-12-04)

Context: the goal requires weather to be the first profile rather than a
hardcoded core, with later extension to compute, resources, and other
category/tag markets. Nothing in the collector may select a category itself.

Decision: the profile's `tag_slug` is passed straight to the public Gamma
`/events/keyset` query and is the only category selector; no source file
branches on a category name. `rust/profiles/compute.toml` is committed as a
second profile with an identical field set to `weather.toml`, differing only in
the `name`/`category`/`tag_slug` triple.

Verified live on 2026-12-04 through the release binary:
`catalog --profile rust/profiles/compute.toml` returned 672 active markets and
1344 outcome legs. Every market carried both legs, and `fee_schedule`,
`tick_size`, and `min_order_size` were present on all 672. Zero weather slugs
appeared. A direct query with `tag_slug=natural-resources` returned 0 events,
which shows the profile selects rather than filters client-side.

Consequences: the collector is generic over category/tag by construction, and
the claim is backed by a real non-weather catalog rather than by inspection.
`compute.toml` reuses the weather gates unchanged; tuning its thresholds is a
separate profile decision and is not implied by this ADR. The collector remains
read-only and public; no credentials, signing, or private API is involved.

## ADR-035: A newer generation takes cross-shard book ownership; tick changes revalidate levels

Status: **superseded by ADR-040 (2026-12-05)**. The tick-size revalidation
decision remains in force; the delta-ownership rule does not.

Why the delta rule was reversed: applying a delta from a non-owning shard to
the owner's book can double-apply a duplicate public-feed delta. The same
exchange delta is delivered to every shard subscribed to the asset; only a
full-depth snapshot is idempotent because it replaces the book wholesale.
`BookCache` therefore lets only a snapshot transfer authority. See ADR-040.

Context: two offline book-reconstruction defects were confirmed by reading
`src/book.rs`. `BookCache` is used only by the offline scanners
(`coverage.rs`, `replay.rs`, `execution.rs`); the live collector journals
events and keeps no live `BookCache`.

1. `apply_delta` treated *any* delta from a non-owning shard as a duplicate
   and discarded it, because ownership was "whichever shard first made the
   book ready". A delta carrying a strictly higher `generation` is the
   legitimate authority, so discarding it froze the book on a stale owner's
   view while the counter `cross_shard_deltas` absorbed real data loss.
2. `apply_tick_size_change` updated `tick_size` and returned without checking
   whether the levels already in the book are still on the new tick grid.
   `execution.rs` separately rejects orders whose price is off-grid, so a
   misaligned book would let execution reason about levels that cannot exist.

Decision:

- `apply_delta` (superseded): when `state.ready && state.shard != shard` and
  `generation > state.generation`, adopt the newer shard/generation and keep
  processing the delta under the normal stale/sequence rules. ADR-040 removes
  this transfer: deltas can never establish authority.
- `apply_tick_size_change`: after applying the new tick size, scan every price
  in `bids` and `asks`. Any price with `price % new_tick_size != 0` sets
  `repair_required = true` and returns reason `tick_size_unaligned_levels`.
  Unaligned levels are retained as evidence and are never rewritten or
  dropped; only a fresh full-depth snapshot clears `repair_required`, which is
  how every other repair signal in this module already works.

Verified by mutation: reverting the generation comparison to `false &&` fails
`higher_generation_delta_from_a_new_shard_takes_ownership_and_applies`, and
replacing the alignment scan with `.any(|_price| false)` fails
`tick_size_change_flags_unaligned_levels_without_dropping_them`. Both tests
were confirmed failing before the fix.

Consequences: book reconstruction can now follow an authority change instead
of silently discarding it, and an impossible tick grid is surfaced as repair
evidence rather than being invisible. The pre-existing duplicate-feed tests
(`duplicate_feed_from_a_non_owning_shard_is_ignored_without_a_gap`,
`coverage_ignores_duplicate_cross_shard_feed_deltas`) still pass unchanged,
because they use equal generations.

## ADR-036: Evidence names its session, refuses silent overwrite, and the collector takes a lock

Status: accepted (2026-12-05)

Context: three evidence-integrity defects were confirmed by reading the code.

1. `CoverageScan` reads `session_id` from the first journal record and uses it
   internally, but never exposed it, so a coverage report — the artifact a
   launch gate consumes — did not say which session it described. Two reports
   from different sessions were indistinguishable except by the path the
   operator happened to pass.
2. `write_or_print` used tmp + `std::fs::rename`, which silently replaces an
   existing destination on POSIX. Re-running `coverage`/`resolution-sweep`/
   `catalog` with the same `--out` destroyed prior evidence with no trace.
3. `run_collector` creates a fresh UUID session dir, so journals never collide,
   but nothing prevented two collectors running concurrently for the same
   `(output_root, profile)`. That doubles the public request rate, doubles
   disk consumption, and produces two overlapping journals a later coverage
   run could conflate.

Decision:

- `provenance::first_session_id` reads only the first record of a journal.
  `journal_session_id` in `main.rs` returns the id when all `--events` agree,
  and `(null, note)` on disagreement or any read failure. Both the coverage and
  replay reports emit top-level `session_id` and `session_id_note`. A wrong
  session id is worse evidence than an honest null, so no value is invented.
- A global `--allow-overwrite` flag (default false) gates every evidence
  write. `ensure_overwrite_allowed` refuses an existing destination and names
  the path plus the flag. The check runs *before* the tmp file is created, so a
  refused run cannot disturb existing evidence, and tmp + rename atomicity is
  preserved. Applied to `catalog --out`, `resolution-sweep --out`, and the
  launch-decision write.
- `acquire_collector_lock` takes an exclusive non-blocking `flock` on
  `output_root/<profile>/collector.lock` before `PublicClient::new`, session-dir
  creation, and the first catalog request. The `File` handle is held for the
  whole run, so the OS releases the lock on drop or process death — a crashed
  collector cannot wedge the next run behind a stale PID file. Non-Unix targets
  fail closed rather than running unlocked.

Verified by mutation: disabling the overwrite guard fails
`launch_decision_refuses_to_overwrite_existing_evidence_without_opt_in` and the
`write_or_print` unit test; replacing the lock with `None` fails
`collector_refuses_to_start_when_the_profile_lock_is_held`; forcing the session
resolver to null fails both `*_names_the_journal_session` tests.

Consequences: an evidence artifact now identifies its own session, evidence
cannot be clobbered by accident, and a duplicate collector fails fast with a
message naming the held lock. `Provenance::journal_sha256` deliberately stays
uncomputed (see ADR-031): hashing a 24.7 GB journal would more than double
every finalizer run, so it is omitted rather than faked.

## ADR-037: Trades dropped below the since_ms checkpoint are counted, not silent

Status: accepted (2026-12-05)

Context: `sweep_condition_trades` keeps a trade only when
`trade.exchange_ts_ms >= since_ms`, where `since_ms` is
`last_seen[condition] - overlap_ms`. `last_seen` advances to the max exchange
timestamp of a non-truncated sweep. Public Data API trades are not strictly
ordered and `exchange_ts_ms` can lag, so a late-arriving trade below the
advanced checkpoint was silently discarded: no counter, no log, no evidence,
while the journal's `TradeSweep` record still reported `complete: true`. That
makes trade coverage look better than it is.

Decision: `TradeSweepResult` gains `dropped_below_since_ms`, incremented for
every in-scope-token trade filtered out below `since_ms`. `trade_loop`
accumulates it per pass and, when non-zero, emits `tracing::warn!` and folds a
message into `last_error` so it appears in `status.json` and the collector log.
`complete` is deliberately unchanged: the counter also includes ordinary
boundary-page rows older than the checkpoint that occur during normal
pagination, so forcing `complete: false` would make `trade_sweeps_complete`
meaningless. `complete` continues to mean "the sweep reached its pagination
boundary without failure or truncation".

Scope note: `TradeSweepEvent` lives in `src/model.rs` and could not be extended
within the delegated write scope, so the durable evidence channel is the
status/log surface rather than a journal field. Adding a journaled
`dropped_below_since_ms` to `TradeSweepEvent` remains an open follow-up; until
then the count is not part of the hashed journal record.

Verified by mutation: removing the increment branch fails both
`sweep_condition_trades_counts_rows_below_since` and
`a_trade_below_the_since_checkpoint_is_surfaced_as_an_error`.

Consequences: a below-checkpoint drop is now visible instead of invisible.
This does not by itself change the readiness verdict, which already fails on
`min_trade_coverage` because the journal cannot audit its own trade denominator.

## ADR-038: "Missing BBO" is not a live defect; measured 0 of 1,979,988 deltas

Status: accepted (2026-12-05)

Context: a previously listed defect claimed that book deltas carrying no BBO
were invisible to the touch-mismatch counter, which would understate the
`max_touch_mismatch_fraction` gate. In `apply_delta` the mismatch checks only
run when `normalize_best_bid`/`normalize_best_ask` yield a value, so a delta
with `best_bid`/`best_ask` both absent is applied without any touch
verification and without incrementing `touch_mismatches`.

Decision: measured rather than assumed. Over the first 2,000,001 records of the
authoritative 24h pilot journal, there are 1,979,988 `book_delta` records and
**zero** of them have a missing `best_bid`, **zero** have a missing
`best_ask`, and **zero** have both missing. Every delta carried both BBO
fields, so no delta escaped touch verification in the only full pilot dataset
that exists.

Consequences: the defect is real as a code-path gap but empirically empty on
the measured data, and the `touch_mismatch_fraction` gate of 0.00109 against a
0.005 threshold was not understated by it. It is recorded here as a known
non-issue rather than "fixed", and no code was changed for it. If a future feed
revision starts emitting BBO-less deltas, the counter would understate
mismatches and this ADR is the place to revisit — the correct fix would be a
separate `unchecked_touch_deltas` counter surfaced next to
`touch_mismatch_events`, not folding it into the mismatch numerator.

## ADR-039: The 24h pilot contains duplicate-feed deliveries and a small, bounded reconstruction loss

Status: accepted (2026-12-05)

Context: the authoritative 24h coverage scan reports
`cross_shard_deltas: 12,124,060` against `book_delta_events: 217,055,998`, i.e.
5.29% of all delta records reaching `BookCache` were discarded as cross-shard
duplicates. That number was previously unexplained. Two measurements were taken
directly from the journal.

1. Token/shard structure: over the first 3,000,001 records, 57 shards are
   observed. Shard token sets derived from `book_snapshot` records have **zero
   pairwise overlap**, and every token's owner shard does send deltas
   (0 tokens whose owner shard never sent a delta). 546 tokens nevertheless
   receive deltas from more than one shard.
2. Content-level loss: over the first 4,000,001 records there are 3,750,198
   distinct delta contents. 3,541,671 are delivered by exactly one shard, and
   of those **370 are delivered only by a non-owner shard** — content the
   first-come ownership rule discards. 63 tokens are affected. That is a
   0.0099% loss rate over distinct contents.

Decision: the 5.29% is overwhelmingly genuine duplicate public-feed delivery
(the same asset arriving on more than one connection), not data loss, and the
shard sets are disjoint because a token is *reassigned* over time rather than
subscribed twice — consistent with `commit_catalog_membership` spawning a
shard only for tokens not already in `active_tokens`, and with membership
containing 0 tokens belonging to more than one condition. The residual loss is
real but bounded and small. ADR-035's newer-generation takeover does not
recover it, because these reassignments carry the *same* generation.

Consequences: the pilot's `cross_shard_deltas` figure is now explained rather
than alarming, and `book_delta_events` is not silently inflated by duplicates.
The 370 lost contents per 4M records are an honest residual, not a rounding
artifact, and they are one more reason the 24h pilot stays `DATA_INCOMPLETE`
rather than being treated as replay-complete evidence. Closing this fully would
require either a per-token content-dedup keyed on the public feed's own
`hash` field or a generation bump on shard reassignment; neither is implemented,
and neither is required for the current verdict.

## ADR-040: Coverage accounting is exchange-time, span-based, and never merges distinct fills

Status: accepted (2026-12-05)

Context: a code review of `coverage.rs`, `replay.rs` and `book.rs`, plus a
232,452,444-record pass over the 24h pilot journal, found eight accounting
defects that could over- or under-state replayability even though every
existing test passed. They shared a pattern: an aggregate was corrected after
the fact, or an ambiguous public row was treated as if it had a unique
identity.

1. **Ready intervals grew with the event count.** `settle_ready` pushed one
   interval per event while a leg was ready. The 24h pilot would have produced
   ~232M intervals (several GB) in a full scan. Consecutive ready time now
   coalesces into the previous span; two spans are only adjacent when ready
   time was continuous, so extending is exact.
2. **`last_accounted_ms` could move backwards.** `mark_ready`,
   `mark_unusable` and `mark_gap` assigned `now_ms` after `settle_ready` had
   already advanced the clock with `max`. A same-token receive-time inversion
   then re-credited already-banked ready time. All three now use `max`. The
   pilot contained 10,301 same-token receive-time inversions (max 5.726 s).
3. **Gap and repair time were aggregates.** A lifecycle close carries the
   exchange close in `exchange_ts_ms`, often earlier than the receive time of
   the book event that closed a gap or a repair window. An aggregate cannot be
   clipped retroactively. Gaps now carry `(start, end, reason)` spans and
   repair windows carry `(start, end)` spans; `close()` clips ready, gap and
   repair spans to the exchange close and prunes empty ones.
4. **Closes used receive time.** Lifecycle and settlement coverage now close
   at `exchange_ts_ms` / `resolved_at_ms`. A book event received between the
   true close and the late observation is clipped away instead of extending
   the active/ready window. Post-run Gamma evidence may additionally *tighten*
   an already-closed window to an earlier `closedTime`; it never extends one,
   because extending would credit time without book evidence.
5. **A post-close book event could bank a gap past the close.**
   `mark_book_usable` called `close_open_gap` before the closed-leg guard.
   It now returns before banking anything once `active_end_ms` is set.
6. **Tick-size changes were invisible to coverage.** The coverage arm
   discarded `apply_tick_size_change`'s result, so a tick change that made
   existing levels unaligned set `repair_required` in the cache while coverage
   kept crediting ready time. Coverage now re-derives ready/repair state on an
   applied change, marks a data gap on an error, and measures the repair
   window. A tick change from a non-owning shard is ignored: it is global
   metadata, and advancing the owner's `exchange_ts_ms` would turn the owner's
   next genuine delta into a `stale_delta` drop.
7. **A delta could steal book ownership.** ADR-035 let a higher-generation
   cross-shard delta transfer authority. The public feed delivers the same
   delta to every subscribed shard, so re-applying it to the owner's book
   double-counts the size change. Deltas now never transfer authority; only a
   full-depth snapshot may. The per-shard generation fix from ADR-035's
   investigation remains: a snapshot from a different shard is compared by
   exchange timestamp, not by an incomparable per-shard generation counter.
   That fix was measured over the full pilot: +14 tokens ready at end,
   533,613.760 s of final-unready time eliminated, 0 tokens made worse.
8. **Read-side trade dedup collapsed distinct fills.** The writer assigns
   rows without a `trade_id` an occurrence ordinal within a sweep and
   suppresses ordinals below a per-payload high-water mark. The readers put
   the payload-only key into a permanent set, so two genuinely identical fills
   became one. Both `coverage.rs` and `replay.rs` now reset per-sweep
   occurrence counters at each `TradeSweep` summary and apply the same
   high-water mark. Canonical rows still dedupe on payload + `trade_id`.

A separate semantic fix: `never_ready_legs` counted `is_unusable()`, which
also includes a leg that was usable earlier and ended the window unusable. The
field now means what its name says (`!ever_ready()`), and the replay-fidelity
denominator is reported separately as `unready_at_end_legs`. Readiness fails
fidelity on the latter and names both counts.

Evidence and validity:

- The 24h pilot has 37 conditions with settlement records and all 37 also
  carry a lifecycle close, so there are 0 settlement-only conditions.
  Settlement closes still need their own arm because the full window may see
  them.
- `resolution-sweep` reporting `missing: 2473` is correct:
  `fetch_gamma_resolutions` queries `closed=true`, so conditions still open at
  the end of the window are expected to be absent, not silently settled.
- All 230,241,556 book-delta and 2,016,843 book-snapshot `sequence` fields in
  the pilot are `null`. Exchange timestamp is the only freshness evidence;
  sequence comparisons are unavailable by construction.
- Cross-shard same-generation reassignment still loses a measured 0.0099% of
  distinct contents (370 of 3,750,198). That residual is why the 24h pilot
  stays `DATA_INCOMPLETE`; closing it needs per-token content dedup on the
  public `hash` or a generation bump on reassignment. Neither is implemented.
- The coverage JSON now emits `lifecycle_coverage_basis` and
  `unready_at_end_legs`. A lifecycle ratio of 1.0 against the journal's own
  observed-close set is labelled `derived_observed_lifecycle_closes` and does
  not satisfy readiness.
- The historical Python collector and its launchd plist are retained as
  research/reference code but are documented as historical; `deploy/preflight.sh`
  is opt-in via `POLYWEATHER_LEGACY_PYTHON_PREFLIGHT=1`. No related service or
  process is loaded on this host; the three disabled launchd override records
  are tombstones, not running jobs.

Verification: every fix above has a test that was confirmed failing before the
implementation. The full suite (253 tests at the time of this ADR) passes,
along with `cargo fmt --check` and `cargo clippy --all-targets -D warnings`.
The 24h pilot scan is re-run after these fixes and stored as a new evidence
file; the previous scan is retained as history because it was produced by the
pre-fix binary.

### 24h pilot rescan (binary git_sha 694f8fd)

The same 232,452,444-record journal was rescanned after ADR-040. The scan took
about 19 minutes and peaked at 197,067,400 bytes RSS; interval coalescing kept
memory flat instead of growing with the event count.

- `leg_active_ms` 455,845,166,252 (was 455,872,978,882)
- `leg_ready_ms` 443,585,360,126 (was 454,023,264,769); pooled 97.31%
- `leg_repair_required_ms` 11,906,870,864 (was 13,784,054,223)
- `unresolved_gap_seconds` 9,418 (was 50,280); `max_gap` reason `disconnected`
- `gaps` 14,687 (was 287,747); `generation_change` 1,586 (was 273,051)
- `never_ready_legs` 0; `unready_at_end_legs` 68; `replay_fidelity_pass`
  **false**; `minimum_leg_ready_fraction` 0.0932 (was 0.4169)
- readiness **DATA_BLOCKED**, with the two independent-denominator reasons,
  the 24h < 7d reason, the fidelity failure, the ready-fraction and gap gates

The lower minimum fraction is not a regression: the pre-fix scan credited
`repair_required` time as ready and never re-derived usability after a
non-applied delta or a tick change, so its weakest leg was overstated. The 68
legs are **open at the end of the window** and transiently unusable; they are
not closed legs whose final book state is irrelevant.

The journal predates the terminal `SessionEnd` marker (it was killed outside a
graceful stop), so `journal_verified` is false. The post-run resolution
evidence is valid and applied (781 closes, 49 settlements).

### Planned-stop drain

A fixed deadline can land inside a transient `repair_required` window. Without
a drain, a 7-day run could fail the end-of-window fidelity gate on timing
rather than on a real data hole. On `duration_complete`, the collector now
waits one full `book_resync_seconds` interval plus 30 seconds before closing
the journal. Each shard's own resync timer fires inside that window and
repairs its tokens from the owning shard/generation; Ctrl-C interrupts the
drain. The pure duration helper is unit-tested. This cannot retroactively
repair the killed 24h journal, so its 68 unready legs remain honest evidence.

### Post-rescan fixes: transient touch mismatches and repair-snapshot lag

The first ADR-040 rescan (binary `694f8fd`) reported **DATA_BLOCKED**: 68 open
legs ended `ready && repair_required`, and the minimum per-leg ready fraction
was 0.0932. A targeted replay of all 68 tokens confirmed every one was
`ready && repair_required`, not missing a book.

Event-level analysis of the worst leg (a Lake Mead market, 508,418 records)
found 8,877 touch mismatches; **8,675 (97.7%) resolved within 500 ms**
(p99 = 42 ms). The public `price_change` stream can split one book update
across several frames, each carrying the *final* touch. Checking every
intermediate frame against the final touch set `repair_required` until the
next 240 s REST resync. A mismatch now opens a 250 ms pending window; a later
matching delta cancels it, and only a mismatch persisting for 250 ms promotes
it. The diagnostic `touch_mismatches` counter still counts every frame.
Coverage and replay flush pending mismatches before their final snapshot read.

A second artifact produced the 9,418-second `disconnected` gap: the last
websocket delta for an illiquid Denver market was 10 ms newer than the REST
repair snapshot's book timestamp, so the stale guard rejected every repair
snapshot until a new delta arrived 2.6 hours later. In addition, the coverage
`Gap` arm updated `TokenCoverage` but did not invalidate `BookCache`, so the
repair snapshot was judged against a still-ready cache. The cache is now
invalidated on a gap, and a full-depth snapshot from the **owning shard** may
repair an unready/`repair_required` book when its timestamp trails by at most
500 ms. Older snapshots and cross-shard snapshots are still rejected.

Measured effect on the same 232,452,444-record journal:

| metric | 694f8fd | 3d285b9 (debounce) | 95f1d9d (final) |
|---|---:|---:|---:|
| `leg_ready_ms` | 443,585,360,126 | 453,292,888,207 | **453,345,136,488** |
| `leg_repair_required_ms` | 11,906,870,864 | 2,196,614,221 | **2,171,737,984** |
| `minimum_leg_ready_fraction` | 0.0932 | 0.8447 | **0.8447** |
| `unready_at_end_legs` | 68 | 0 | **0** |
| `unresolved_gap_seconds` | 9,418 | 9,418 | **61** |
| `gaps` | 14,687 | 14,687 | **13,436** |
| `replay_fidelity_pass` | false | true | **true** |
| status | DATA_BLOCKED | DATA_INCOMPLETE | **DATA_INCOMPLETE** |

At the ADR-040 stage the pilot had four readiness reasons: the 0.8447 minimum
per-leg ready fraction, both self-derived denominators, and 24h < 7d. ADR-041
later supplies independent denominators and removes the denominator reasons.
The gap gate
(61 s <= 300 s) and fidelity gate now pass. The final evidence is
`data/research/rust_collector/2026-12-05_pilot_24h_adr040_final_coverage.json`
(binary `git_sha=95f1d9d`).

The remaining worst leg is `highest-temperature-in-wellington-on-december-6-2026-24c`
(`1090618228269857021172416313220612254759997884849509567316331793300768950272`):
it was admitted with a 2.58-hour active window, received its first snapshot
after 10.6 s, had no collector-emitted gap, and still ended with 84.5% ready
time because frequent persistent touch mismatches and two tick-size changes
kept closing/reopening its ready window. This is a short-window denominator
question, not a missing-book hole. Two defensible policy options are (a) start
the per-leg ready fraction at the first usable book and add a separate
startup-latency gate, or (b) apply the 0.995 fraction only to legs whose active
window is long enough to make a single repair cycle small. Neither is applied;
the current strict definition remains, so the pilot is honestly incomplete.

Consequences: coverage is conservative at the exchange-time boundary. Ready
time can only shrink when a late close or repair signal arrives, never grow.
A closed leg's book is invalidated before the end-of-scan summary, so
`replay.ready_tokens` excludes settled books. After ADR-041 the collector still
may not claim `MM_BACKTEST_READY` for the 24h pilot: the 0.8447 short-window
ready fraction, duration below 7d, journal verification, and the cross-shard
residual remain open.

## ADR-041: Independent denominator re-sweep and session-window trade scoping

Status: accepted (2026-12-05)

Context: after the ADR-040 rescan, the only remaining denominator reasons were
that both public-trade and lifecycle coverage were derived from the journal
itself. The 24h journal recorded 54,562 Data API trade rows, but the initial
trade sweep intentionally starts with the profile's 120-second overlap. Those
pre-window rows are useful for recovery, yet they made the journal-derived
numerator larger than the actual session-window count. The journal also had no
independent lifecycle denominator separate from its own `Lifecycle` rows.

Decision: add `denominator-sweep`, a public, read-only command that:

1. reads the session window and session id from a reviewed coverage report;
2. re-queries every admitted condition through the public Data API
   `condition`-scoped trade endpoint, paginates to the window boundary, and
   deduplicates rows with the same canonical identity key used by the journal;
3. reads separate `postrun=true` Gamma resolution evidence and counts exact
   `closedTime` values inside the same window;
4. writes a deterministic trade export, hashes it, and writes an
   `polyweather.attested_denominators.v1` file binding the trade export and the
   post-run evidence through SHA-256; and
5. refuses to attest if any condition is incomplete, if the export has zero
   trades, or if the post-run lifecycle count is zero.

`count_window_trades` also records the ambiguity boundary: canonical IDs are
deduplicated; rows without an ID retain per-payload occurrence ordinals. This
is an independent re-read of the public source, not an external vendor oracle,
and the export says so explicitly.

Coverage now ignores Data API trade rows whose exchange timestamp predates the
journal's first observed session record. The 24h pilot contains 2,595 such
overlap rows. The independent re-sweep expected 52,243 in-window trades; the
journal observed 51,967, giving coverage `0.9947169956` (0.53% shortfall, above
the 0.95 threshold). The independent Gamma post-run count is 887 lifecycle
closes, exactly matching the journal's observed close count, but it now has
basis `independent_operator_supplied` rather than self-derived.

Result on the existing 24h pilot: the two denominator reasons disappear. The
remaining readiness reasons are only (a) the short-window Wellington leg's
0.8447 minimum ready fraction and (b) the 24h duration being below 7d. The
journal still lacks a `SessionEnd`, so `journal_verified=false` remains an
evidence limitation. The trade shortfall is below the coverage threshold but
is retained as evidence rather than rounded to 100%.

Tracked evidence: the compact coverage and attestation are
`data/research/rust_collector/2026-12-05_pilot_24h_attested_coverage.json` and
`data/research/rust_collector/2026-12-05_pilot_24h_attested_denominators.json`;
the raw 21 MB trade export remains under `data/rust/` and is not committed.
The no-exception launch decision is
`data/research/rust_collector/2026-12-05_pilot_24h_launch_decision.json`
(`BLOCKED_PILOT_GATE`).

Consequences: a 7-day run can now produce a checkable independent denominator
file with the same command, instead of asking the journal to audit itself. The
command still uses the same upstream public Data API for trades and Gamma for
lifecycle closes; it does not claim external truth or exact private fills.

## ADR-042: Align the launch exception prefix with the evaluator reason

Status: accepted (2026-12-05)

Context: `readiness.rs` emits `minimum leg ready fraction ...` for a per-leg
ready-time failure, but `launch.rs` recognized only the older prefix
`ready leg fraction`. The mismatch made a documented operator exception
impossible to apply to the exact reason produced by the current evaluator; the
launch was blocked even after the independent denominators passed. The test
suite used the older wording, so it did not catch the integration mismatch.

Decision: add `minimum leg ready fraction` to the pilot-defect prefixes while
keeping the older prefix for compatibility. The explicit `--allow-exception`
opt-in is still required; the change does not authorize an automatic launch.
`tests/launch.rs` now uses the exact current evaluator reason.

Consequences: a 24h pilot with only the short-window ready-fraction defect can
be evaluated for a documented exception, while a short or broken pilot still
cannot. The 7-day run was not started by this change and must remain a separate
supervised operator action. Superseded for current-source launches by ADR-086:
there is no operator exception path today.

## ADR-043: A delta older than a full snapshot is stale, not a live feed regression

Status: accepted (2026-12-05)

Context: the final 24h pilot scan still reported a worst-leg ready fraction of
0.8447 for the short-window Wellington market. An isolated replay of that leg's
filtered journal (`data/rust/pilot-snapshots/worst-leg-events.jsonl`, 55,320
records) showed six `repair_required` windows of about 239 seconds each. Every
window started immediately after a periodic REST `/books` repair snapshot when
a late websocket delta with an older exchange timestamp arrived, for example a
snapshot at `exchange_ts_ms=1796362184351` followed by a delta at
`1796362183272` (1,079 ms older). The old code applied the 1-second causal guard
after every book state and called this a `server_time_regression`, even though
the full-depth snapshot already represented a newer complete book. The false
repair signal then lasted until the next periodic resync. The same pattern
accounted for a large part of the 941,522 project-wide server-time regressions
in the pilot report.

Decision: track whether the last accepted state for a token came from a
full-depth snapshot. While that flag is true, an incoming delta with an older
exchange timestamp is a stale duplicate already covered by the snapshot: it is
dropped as `stale_delta` and does not set `repair_required`. Once a live delta
or owning-shard tick-size change advances the book state, a later delta that
regresses by more than the 1-second causal window is still a
`server_time_regression` and still requires a fresh snapshot. A full snapshot
sets the flag again; invalidation clears it.

Consequences: the snapshot remains the authority for the complete book state,
while genuine live out-of-order deltas are not weakened. The isolated worst-leg
replay went from 13 book-state transitions (six long repair windows) to one
ready transition and no repair window. The coverage tests now cover both sides:
a stale delta after a fresh snapshot keeps ready time, while a delta older than
a newer live delta remains a regression. The full 24h rescan must supply the
aggregate ready-fraction and storage numbers; this ADR alone is not a readiness
claim.

## ADR-044: Duplicate cross-shard snapshots are not coverage gaps

Status: accepted (2026-12-05)

Context: the coverage snapshot arm treated every non-gap `apply_snapshot`
result as a readiness gap except `stale_snapshot` and
`stale_generation_snapshot`. `BookCache` also returns `cross_shard_snapshot`
when a ready book receives the same public full-depth snapshot from a
non-owning shard, which can happen during reconnect or multi-shard repair. That
duplicate delivery was incorrectly closing the ready interval and could create
a false unresolved-gap failure. The 24h pilot recorded
`cross_shard_snapshots=0`, so this did not change the historical pilot
numbers, but the full window must not depend on that accident.

Decision: classify `cross_shard_snapshot` with the other duplicate/stale
snapshot results in coverage. The cache still refuses the cross-shard snapshot
and keeps the owning shard's book; coverage simply does not count the duplicate
as a data hole. A regression test journals an owning snapshot followed by a
non-owning duplicate snapshot and requires zero unresolved gap with the ready
interval preserved.

Consequences: duplicate public deliveries cannot lower coverage; genuine
snapshot errors and stale owning-shard snapshots still mark a gap. The change
does not widen readiness gates.

## ADR-045: Enforce admission boundaries and preserve late terminal observations

Status: accepted (2026-12-05)

Context: an independent audit found three ways the evidence path could accept
data that the append-only membership did not admit, or could lose a terminal
observation that arrived late in exchange-clock replay. First, the coverage
scan inserted every `MarketMetadata` token into `markets_by_token` even when no
membership epoch or `TokenCoverage` existed; lifecycle, settlement, and
post-run rows were then accepted by condition id alone. A metadata-only or
out-of-scope condition could therefore inflate `settled_legs`,
`active_event_clusters`, or the lifecycle denominator. Second, the attested
denominator loader checked only that source/hash text was non-empty, so a
caller could point at a JSON file that did not bind the declared trade export
and post-run evidence, or that described another session/window. Third,
exchange-clock replay deferred a close/settlement that was observed after its
exchange timestamp by returning early, but never rescheduled it at the local
observation time; a valid terminal observation was silently lost.

Decision:

1. `MarketMetadata` is applied to coverage only when its token already exists
   in `TokenCoverage` through membership. Unadmitted metadata is counted as an
   out-of-scope event and cannot create a leg. Lifecycle, settlement, and
   post-run rows likewise require an admitted condition (a condition with at
   least one admitted token).
2. `load_attested_denominators` accepts only the independent Data API re-sweep
   source prefix, validates all declared SHA-256 values, recomputes the source
   hash from the trade-export and post-run hashes, and `validate_attested_scope`
   binds the attestation session id and journal window to the scanned journal.
3. Exchange-clock replay stores terminal lifecycle/settlement events in a
   receive-time/sequence-ordered deferred queue. `process` flushes due entries
   at each decision time and `finish(last_received_at_ms)` applies any remaining
   entries at their knowledge time; the terminal invalidation is not applied
   retroactively but is not dropped either.

Consequences: out-of-scope metadata and terminal rows cannot inflate readiness
denominators; a swapped or mismatched denominator file is rejected before it
can influence a report; and a late close/settlement is visible exactly when it
was observed. The replay summary continues to count deferred observations so
the operator can see the evidence limitation. Tests cover admission
enforcement, attestation hash/session/window mismatch, and deferred terminal
events. `journal_verified=false` and the other historical 24h limitations are
unchanged; this ADR does not upgrade any readiness badge.

## ADR-046: Separate first-book startup latency from the post-first-book ready fraction

Status: accepted (2026-12-05)

Context: after ADR-043 removed the false post-snapshot `server_time_regression`
windows, the worst remaining 24h leg was a Denver condition that closed 25.3
minutes after the session started. Its first usable full-depth snapshot arrived
37.115 seconds after membership observation, while the leg's remaining active
time was essentially fully covered. Applying the 0.995 fraction to the entire
membership-to-close interval therefore reported 0.9756 even though there was no
post-first-book hole. A short-lived leg can never amortize one startup fetch
against a 0.5% budget. Keeping the old definition would make a successful
seven-day run depend on avoiding all short-lived listings near the window
boundary, which is neither an MM data-quality property nor a useful
backtestability gate.

Decision: `minimum_leg_ready_fraction` is measured from the first usable
full-depth book to the active close (or session end). Startup latency is a
separate gate: `max_startup_latency_ms` must be at most
`ready_timeout_seconds * 1000` (the profile currently sets 90 seconds). A leg
that never becomes usable, or is unusable at the end of the window, still fails
`replay_fidelity_pass`; a leg whose first book arrives too late fails the
startup gate. The coverage report carries both metrics and the worst leg's
startup latency. Startup time remains part of `leg_active_ms` and the pooled
`leg_ready_ms / leg_active_ms` diagnostic, so the missing interval is visible.

Consequences: the 24h pilot's Denver leg is classified as a 37-second startup
limitation rather than a false 99.5% post-first-book failure. The seven-day
window still has to pass the 0.995 post-first-book fraction, the 90-second
startup gate, the 300-second maximum gap, replay fidelity, and all other
gates. This is a pre-registered policy change for the full-window run, not a
retroactive claim that the historical 24h journal is complete.

## ADR-047: Bound short-leg unready time absolutely, not by a percentage

Status: accepted (2026-12-05)

Context: ADR-046 separated startup latency from the post-first-book ready
fraction, but the remaining 24h worst leg was still a 2.5-hour Helsinki
listing with 118.5 seconds unready. A 99.5% percentage over a 2.5-hour active
window allows only 45 seconds; one allowed 240-second repair cycle, or two
short disconnects, can never fit. Applying the percentage to every short
listing would make a full-weather 7-day pass depend on the absence of normal
short-lived markets near the window boundary, while the contract already
allows an individual unresolved gap of up to 300 seconds. The two gates were
inconsistent.

Decision: the 99.5% per-leg ready fraction applies to legs with at least four
hours of post-first-book active time. Legs shorter than four hours are gated
by an absolute maximum of 300 seconds of total unready time (including
startup), in addition to the first-book latency, max unresolved gap, and
replay-fidelity gates. The coverage report exposes
`max_short_leg_unready_ms`; the policy exposes the four-hour and 300-second
thresholds. A dataset with no long leg has a neutral percentage field but
still must satisfy the short-leg and fidelity gates.

Consequences: short-lived weather listings are not silently discarded; their
missing time is bounded and visible, while long-lived legs continue to require
99.5% post-first-book coverage. The thresholds are part of the pre-registered
seven-day contract and must be re-evaluated only as an explicit policy change,
not tuned after seeing a seven-day result.

## ADR-048: Restore data-ready semantics for repair-required books

Status: accepted (2026-12-05)

Context: ADR-017 and ADR-020 intentionally separate data readiness from
execution eligibility: a full-depth book with all deltas is data-ready even
when a touch mismatch or timestamp regression sets `repair_required`; the
execution simulator refuses that book until a fresh snapshot clears it. ADR-040
then made `mark_book_usable` credit ready time only when the book was
simultaneously execution-usable, so a 2.5-hour leg with a 118.5-second repair
window was reported as a 98.85% coverage failure even though the full-depth
data was present for the whole interval. That contradicted both the documented
readiness policy and the separate `leg_repair_required_ms` diagnostic.

Decision: `mark_book_usable` credits ready time whenever the cache holds a
full-depth book, including while `repair_required` is set. Repair intervals
remain separately measured and reported as `leg_repair_required_ms`; execution
and the replay simulator still refuse `repair_required` books, and a leg that
ends the window with an unresolved repair flag still fails replay fidelity.
True data holes (`delta_before_snapshot`, sequence/generation gaps,
disconnects) remain readiness gaps. Tests now assert that a repair-required
book keeps data-ready time while the repair interval is reported, and that a
book ending repair-required still fails execution/replay fidelity.

Consequences: readiness measures whether the data needed for a conservative
MM replay exists, while the execution layer remains explicitly stricter. A
7-day report can therefore be data-complete even if some repair windows exist,
but it cannot be `MM_BACKTEST_READY` unless the execution-eligibility and all
other gates also pass. This change does not weaken the gap, trade, settlement,
or startup gates.

## ADR-049: Buffer cross-shard deltas for reorder; accept newer snapshots as authority

Status: accepted (2026-12-05)

Context: ADR-043 measured a residual first-come shard rule cost: 370 of
3,750,198 distinct delta contents (0.0099%) appeared only on a non-owning
shard. A first implementation then tried to merge every non-owning delta with
new content directly into the owner book. A full 24h preview scan rejected
that approach: 6,051,125 cross-shard deltas were merged, server-time
regressions rose from 0 to 84,711, the maximum gap rose from 61 s to 240 s,
and two legs ended unusable. The two shard streams are duplicate broadcasts
whose copies are interleaved, not a partition that can be merged in arrival
order.

A direct measurement over the first 4,000,001 journal records found 208,530
cross-shard deltas; their matching owner copy was within -218..+217 owner
deltas, and only 7 had no exact owner copy in the whole sample. That is a
reorder-buffer problem, not a merge problem.

Decision: every applied owner delta records a bounded per-token content key
derived from the public `hash` when present and otherwise from all payload
fields that can alter or validate the book. A cross-shard delta is never
applied on arrival:
- if its key matches an already-applied owner delta, it is a duplicate;
- otherwise it enters a per-token five-second reorder buffer;
- an owner delta with a matching key removes the buffered copy as a duplicate
  before applying the authoritative owner update;
- a buffered copy that survives the window without an owner match is counted
  as `cross_shard_unmatched_deltas` and sets `repair_required`, forcing a fresh
  full-depth snapshot rather than applying out-of-order content.

A full-depth snapshot from another shard is accepted when its sequence or
exchange timestamp is provably newer; equal/older cross-shard snapshots remain
duplicates. A lower generation from the same shard is stale, while a higher
generation is adopted once so later frames do not repeat the gap.

Consequences: duplicate public-feed deliveries cannot double-count or corrupt
the owner book, and genuinely missing cross-shard contents become visible and
repair-eligible instead of silently changing state. The v5 24h scan measured
12,125,419 cross-shard deliveries: 12,049,805 matched owner duplicates,
6,051,184 were deferred at least briefly, and 21,457 never found an owner copy
(the old binary's dual-subscription residual). One active leg ended
`repair_required`, so the historical journal is `DATA_BLOCKED` under the strict
audit. Diagnostics expose `cross_shard_duplicate_deltas`,
`cross_shard_deferred_deltas`, and `cross_shard_unmatched_deltas`. The running
seven-day collector uses single-assignment token sets, so its own scan must
show a zero or explicitly bounded residual before any completeness claim.

## ADR-050: Independent denominators are a typed, journal-scoped input

Status: accepted (2026-12-05)

Context: the CLI already refused a bare `--expected-trades` count and required
an attested JSON file, but the library functions `scan_journal*` still took two
`u64` arguments and labelled any non-zero value `IndependentSupplied`. A
library caller could therefore reintroduce the exact self-audit loophole the
CLI had closed.

Decision: coverage input is `Option<&IndependentDenominators>`. Construction
requires a non-empty independent source, a 64-hex source SHA-256, an
observation time, a session id, and a valid window. The scan rejects an empty
journal or a session/window mismatch against the records actually read, and
only the typed input sets `IndependentSupplied`. Source and SHA-256 are copied
into the coverage report. The CLI constructs this type only from its
hash-validated attested file; no bare count reaches the library.

Consequences: library and CLI now share one provenance boundary. A future
consumer cannot accidentally promote a self-derived count into an independent
denominator, and a mismatched attestation fails before producing facts.

## ADR-051: Replay admission, lifecycle reopen, and deferred-terminal order

Status: accepted (2026-12-05)

Context: an independent replay audit found three PIT defects that coverage had
already fixed in ADR-045 but replay still had. `MarketMetadata` could register
a token that was never admitted by membership, and lifecycle/settlement rows
were applied by condition id without an admission check. `LifecycleState::
Active` removed a token at the preceding terminal event but never re-added it
on reopen. Deferred terminal events were flushed against the exchange decision
time rather than the current record's receive time/sequence, so a close
observed later could be applied before an earlier record sharing the same
knowledge point.

Decision: replay maintains an explicit membership-admitted token set separate
from active scope. Metadata may only enrich admitted tokens; lifecycle and
settlement are out of scope unless their condition has an admitted token.
`Active` re-adds only admitted tokens and clears the exchange-scope cache.
Deferred terminal events are flushed strictly before the current record's
`(received_at_ms, sequence)` knowledge coordinate; finish flushes the
remainder at the final knowledge time. Token-filtered replay retains every
`TradeSweep` boundary so ambiguous-trade occurrence ordinals reset exactly as
in a full replay.

Consequences: metadata-only conditions cannot create phantom books or terminal
events, reopened admitted conditions can return to receive-clock scope, and a
same-timestamp terminal observation cannot jump ahead of an earlier journal
row. Tests cover all four behaviors.

## ADR-052: A final pending touch mismatch must fail replay fidelity

Status: accepted (2026-12-05)

Context: `BookCache::flush_pending_mismatches` promoted a mismatch that had
survived the 250 ms debounce at the end of a scan, but coverage did not copy
that promotion into `TokenCoverage`. A leg whose final delta was a silent
mismatch therefore kept a clean ready interval and could pass
`replay_fidelity_pass`, while execution would refuse the same book.

Decision: the flush returns each promoted token and the exact time its
debounce expired. Coverage opens the repair interval at that time and leaves
the leg `repair_required`; a leg ending in that state fails fidelity.
`leg_repair_required_ms` is measured from the expiry, not from the scan end.

Consequences: a silent final mismatch can no longer be mistaken for a usable
book. The change can only make readiness stricter.

## ADR-053: A failed catalog membership commit cannot update tradable scope

Status: accepted (2026-12-05)

Context: `commit_catalog_membership` returned an empty token set both when a
page was unchanged and when the membership journal append failed. The caller
then reconciled the same page into `latest_markets`, which the trade sweeper
reads. A failed append could therefore collect trades for conditions that
were never admitted, while replay correctly dropped those trades as
pre-membership.

Decision: the commit returns an explicit `Unchanged | Admitted(tokens) |
Failed` result. `Failed` skips reconciliation, resolution queueing,
`latest_markets` update, and shard spawning for that page. An unchanged page
still proceeds through metadata reconciliation. A duplicate token row in a
`/books` repair response is recorded as a repair error instead of being
silently skipped.

Consequences: tradable scope and journal admission cannot diverge after a
transient journal failure; protocol anomalies in REST repair remain visible.

## ADR-054: Live window snapshots are explicitly unverified point-in-time scans

Status: accepted (2026-12-06)

Context: `monitor_full_7d.sh` calls `window_snapshot.sh` while the collector is
still appending. The APFS clone therefore cannot contain a terminal
`SessionEnd` marker. The previous script invoked `coverage` without the
unverified flag, so the first 24-hour monitor snapshot would fail and the
monitor process would exit under `set -e`.

Decision: `window_snapshot.sh` always passes `--allow-unverified-journal` and
labels the result `IN_PROGRESS_NOT_COMPLETE`. The wrapper's status makes clear
that the clone is not a completeness proof; only the final post-stop scan may
claim `journal_verified=true`.

Consequences: daily monitoring can run without treating a live snapshot as a
finished journal. The 2,000-record fixture that failed before the change now
passes and reports `journal_verified=false`.

## ADR-055: A periodic resync never clears a valid ready book for an omitted REST row

Status: accepted (2026-12-06)

Context: every shard calls `repair_tokens_with_history` for all subscribed
tokens every `book_resync_seconds`. `apply_repair_books` removed every
requested token from the in-memory `ready_tokens` set before reading the
`/books` response. The public endpoint legitimately omits illiquid or recently
closed books, so valid websocket books disappeared from the status counter
permanently even though their full-depth state remained usable.

Decision: record the set of requested tokens that are already unready before a
repair pass. A missing `/books` row is an error only for a token in that set;
an already-ready token keeps its ready state when the REST response omits it.
Returned snapshots continue to be appended and re-marked ready.

Consequences: the status counter reflects known book usability instead of REST
response completeness. A real gap-triggered repair still fails visibly when its
required book is missing. Tests cover both the ready-preservation and
unready-failure paths. The already-running collector uses the old binary; its
status counter remains diagnostic only and the final coverage scan is the
authoritative readiness input.

## ADR-056: Pre-window trade overlap is excluded from the self-audit denominator

Status: accepted (2026-12-06)

Context: the collector intentionally starts each condition's trade sweep with
a 120-second overlap before the session boundary. Those rows are appended as
evidence and counted by `TradeSweepEvent.trades_written`, but coverage excludes
them from `public_trades` because they are outside the session window. The
self-audit denominator used `sweep_trades_written.max(trade_count)` without
removing the overlap, so the 2026-12-06 live scan reported `0.648945` even
though the missing 3,168 rows were pre-window evidence, not missing in-window
trades.

Decision: subtract `public_trades_before_window` from `sweep_trades_written`
before taking the self-audit maximum. The resulting denominator remains
`derived_observed` and is still rejected by the readiness gate; it is not an
independent coverage claim.

Consequences: the diagnostic does not falsely look like a 35% data hole. A
new coverage test covers a two-row sweep with one pre-window and one in-window
trade; the denominator is one, not two. Independent `denominator-sweep`
evidence remains mandatory for readiness.

## ADR-057: Finalization defaults to a verified completed journal

Status: accepted (2026-12-06)

Context: `finalize_full_window.sh` passed `--allow-unverified-journal` to
coverage, replay, and portfolio unconditionally. A completed seven-day journal
must end in `SessionEnd`; forcing the unverified flag would stamp its evidence
`journal_verified=false` and erase the distinction between a completed window
and an interrupted pilot.

Decision: the finalizer passes the flag only when `PM_ALLOW_UNVERIFIED=1`.
The default path reads a completed journal normally and records
`journal_verified=true`; the explicit environment flag is reserved for an
interrupted or pre-SessionEnd pilot and propagates to every read-side stage.
The fake-binary argument probe confirms both paths.

Consequences: the final seven-day scan cannot silently downgrade itself, while
interrupted-run evidence remains readable and correctly labelled.

## ADR-058: Accept Gamma's current `resolutionStatus` field

Status: accepted (2026-12-06)

Context: a live Gamma market row for a closed weather condition exposed
`closedTime`, `resolutionStatus="resolved"`, `outcomePrices=["1","0"]`, and an
empty `umaResolutionStatuses` array. It did not expose the legacy singular
`umaResolutionStatus` field. The parser required that legacy field, so a
2,920-condition post-run sweep reported all 561 closed conditions as lacking
exact settlement even when their outcome vector was an exact 0/1 winner. This
would make the final seven-day `settled_legs` gate fail for a parser/schema
reason, not a data-availability reason.

Decision: read `umaResolutionStatus` first for old rows, then fall back to
`resolutionStatus` for the current Gamma schema. Preserve the selected value in
the existing `uma_resolution_status` output field. Exact settlement still
requires `closed=true`, a parseable `closedTime`, a resolved status, and exactly
one 1 / remaining 0 outcome price vector; no title or last-price inference is
allowed.

Consequences: the final post-run sweep can count current-schema settlements
correctly. The already-running collector binary cannot emit those live
settlements, but the finalization sweep with the rebuilt binary can, and the
evidence remains postrun rather than backdated into event-time replay. A test
covers the current field shape and the legacy test remains green.

## ADR-059: Partial `/books` responses apply returned full-depth books

Status: accepted (2026-12-06)

Context: the public `/books` endpoint returns one row per requested token, but
can omit closed, illiquid, or otherwise unavailable tokens. The collector used
an all-or-nothing client call: one omitted row made the whole shard repair
fail, so none of the returned full-depth snapshots were journaled or applied.
On the live seven-day journal this left six active books (Miami, Etna, Denver)
in `repair_required` even though a later public `/books` probe returned all six
books. The old process could not clear those repair flags.

Decision: add `fetch_books_partial`, which returns the books that were observed
plus the missing token IDs. The repair path applies and journals every
returned book; only tokens that were already unready are treated as errors
when missing. A failed snapshot append still removes that token from readiness.
`fetch_books` keeps its all-or-nothing contract for callers that need it.

Consequences: one unavailable token can no longer poison a whole shard
repair. Returned books become durable immediately, while missing unready
tokens remain visibly unresolved. The already-running collector image still
uses the old all-or-nothing path; a fresh run with this binary is required to
give the final window the repair behavior it needs. Tests cover partial
application, empty responses, missing readiness, and append failure.

## ADR-060: Restart the full window with ADR-059 instead of resuming the defective run

Status: accepted (2026-12-06)

Context: the first supervised seven-day attempt
(`6932bf6122014a95992324a1f452120d`, output `data/rust/full`, binary from the
pilot-era tree at `git_sha=47b2ec2`) reached 11h51m with six active legs stuck
in `repair_required`. A direct public `/books` probe returned all six
full-depth books. The stuck state was caused by the all-or-nothing `/books`
repair path fixed in ADR-059, not by unavailable public data. The process was
stopped; because SIGINT did not reach the tmux foreground child, it was
terminated with SIGTERM. Its journal has no terminal `SessionEnd`, no manifest,
and a stale `status.json`, so it cannot be finalized as a complete window.

Decision: do not resume or retroactively repair the old process. Start a fresh
seven-day window with the rebuilt release that contains ADR-049 through
ADR-059: session `127b81dec8e94ca3b5a36cf7a0f49083`, output
`data/rust/full-v2`, start 2026-12-06 12:07:12 CST, expected end
2026-12-13 12:07:12 CST, tmux `polyweather-full-7d-v2`, monitor
`polyweather-monitor-7d-v2`. Keep the old journal under `data/rust/full/` as
ignored, interrupted historical evidence. All current-state documents point at
the v2 run. The old 11h51m compact evidence remains pipeline evidence only.

Consequences: only the v2 journal can produce the final readiness verdict. The
old session must never be described as a completed seven-day window or used to
claim `MM_BACKTEST_READY`. Existing historical hashes and reports remain
unchanged and clearly labeled.

## ADR-061: Accept the v2 launch binary's unknown git sha under a hash-bound exception

Status: accepted (2026-12-06)

Context: the corrective v2 release was built at 11:59:26 CST from the
uncommitted ADR-059 worktree; commit `7741327` landed at 12:00:48 CST.
`build.rs` deliberately writes `git_sha=unknown` for a dirty tracked tree, so
the running v2 binary reports `unknown` even though its compiled tracked code is
the ADR-059 change. Rebuilding after the commit would discard the already
running window and start a new seven-day collection. The binary's SHA-256 is
`fcd6d60c7ea683ea10f687b1b8fe9da5c5287946b3f02a85b9a9aee7ce73e982`.

Decision: accept the v2 launch under one explicit, hash-bound provenance
exception. The evidence must retain the binary SHA-256, source commit
`7741327`, build time, and
`data/research/rust_collector/2026-12-06_full_7d_v2_launch_provenance.json`
(SHA-256 `c959022b0c48dd10c10f6b255f0f9b0588aa1abcbefef3eb41e7e4afab2fff04`).
The final coverage report must be read together with that provenance record
whenever it says `git_sha=unknown`. No future or replacement run may reuse this
exception: future releases must be built from a clean worktree after committing
the source.

Consequences: the v2 data is not blocked solely by the unknown embedded git
sha, but its final evidence carries a documented provenance limitation.
Reports may not attribute the v2 run to a different source revision, and a
zero-unknown provenance requirement would require a fresh clean-build run rather
than retroactively relabeling v2.

## ADR-062: Journal every catalog poll and admit every active condition

Status: accepted (2026-12-06)

Context: the running v2 collector journaled membership but not the catalog
observations that produced it. A skipped, truncated, quarantined, or failed
catalog poll was therefore invisible to final coverage: the journal could
contain every condition it had admitted while proving nothing about the
conditions it never saw. A live Gamma probe also showed `active=true` rows
with `acceptingOrders=false`. The parser dropped them even though a paused
condition can reopen and its membership must remain append-only.

Decision: add `CatalogPollEvent` to the session WAL and append one at startup
and after every periodic catalog fetch. The event records observation time,
source hash, admitted market/leg counts, conflicting-condition count,
truncation, an optional transport/decode error, and `complete`. A poll is
complete only when the page fetched, parsed without quarantine, was not
truncated by an operator market limit, and was non-empty. Catalog admission
now depends only on the profile's `active`/`closed` policy; `acceptingOrders`
is retained as point-in-time execution state and never suppresses membership.

Consequences: a missing or failed catalog observation is durable evidence.
A transient fetch error is visible and can be bounded by observation gaps; a
persistent quarantine or an empty page can never masquerade as a complete
catalog. Paused-but-active conditions are admitted even if they are not
currently executable; execution remains disabled until `accepting_orders=true`.

## ADR-063: Bound catalog observation gaps instead of requiring zero failed polls

Status: accepted (2026-12-06)

Context: a seven-day window at a 30-second cadence performs about 20,160
catalog polls. Requiring zero failed polls makes the readiness gate depend on
one transient public-API error over an entire week, while allowing unlimited
failures hides a real universe hole. What matters to an MM backtest is the
longest interval in which the collector could not observe the complete active
catalog, not the raw failure count.

Decision: add `max_catalog_gap_seconds` to the profile and readiness policy
(default 120 seconds; must be at least `catalog_poll_seconds`). Coverage
records every complete and incomplete poll and computes the maximum gap
between complete observations, including the session-start and session-end
boundaries. `catalog_complete` means at least one complete poll was recorded;
the readiness gate additionally requires the maximum gap to be at most the
policy bound. Incomplete polls remain counted and reported.

Consequences: one or two transient public-API failures are tolerated because
the next complete poll closes the gap within the bound. A persistent conflict,
an empty page, a systematic HTTP failure, or a polling outage longer than two
minutes fails `DATA_INCOMPLETE`. The exact poll counts and maximum gap remain
in every coverage report.

## ADR-064: Queue-ahead is same-price visible depth; participation is bounded

Status: accepted (2026-12-06)

Context: the simulator counted all visible quantity at better prices as queue
ahead of a resting order. For a bid at price P, better bids are at higher
prices; a public trade at P has already consumed the higher levels. Counting
them again overstates queue ahead and understates fills. The participation
parameter was also accepted outside `[0,1]`, which could produce impossible
fill sizes.

Decision: queue ahead is the visible aggregated size at the order's own price
only. A public trade at or through the quote price consumes that same-price
queue before the simulated order fills; `participation` must be in `[0,1]`.
Every fill remains marked `own_fill_exact=false`; the model is still an
explicit public-L2 proxy, not a claim of private queue position.

Consequences: fill simulation no longer double-counts better price levels and
cannot be configured to fill more than the visible queue allows. The queue
model remains conservative and documented; exact own queue/fill stays
`DATA_BLOCKED`.

## ADR-065: Fail closed on mixed sessions, malformed replay events, and bad post-run evidence

Status: accepted (2026-12-06)

Context: an audit found three independent silent-degradation paths. Coverage
could merge journals from different sessions into one synthetic report.
Replay and execution ignored invalid snapshot/delta/tick-size errors. Post-run
resolution evidence counted `Missing`/`Invalid` condition rows as if they were
non-events. Any of these could let an incomplete dataset retain a passing
readiness label.

Decision: `JournalReader` and the coverage scanner reject any record whose
session differs from the first session. Replay and execution propagate every
snapshot/delta/tick-size error instead of silently skipping it. Post-run
evidence exposes `resolution_health()`; any missing or self-inconsistent row
is counted, makes `resolution_evidence_complete=false`, and causes
`denominator-sweep` to refuse attestation. An unverified journal (no terminal
`SessionEnd`) is downgraded from `MM_BACKTEST_READY` and cannot retain that
label.

Consequences: a mixed-session file, a corrupt journal, or a post-run sweep
that could not resolve every admitted condition produces `DATA_INCOMPLETE` or
an explicit error, never a synthetic pass. The finalizer's independent
denominator and final coverage stages consume only consistent evidence.

## ADR-066: Start the v3 seven-day window after the catalog/readiness audit

Status: accepted (2026-12-06)

Context: v2 (`127b81dec8e94ca3b5a36cf7a0f49083`) was built from the
pre-audit dirty worktree and its binary predates `CatalogPollEvent`. Even with
the corrected evaluator, v2 cannot prove that its catalog observations were
complete: it has no catalog-poll records, and the old parser dropped
active-but-not-accepting rows. Continuing it would produce a large journal
that is permanently `DATA_INCOMPLETE` on catalog evidence.

Decision: stop v2 (preserving its journal and checkpoint evidence as
historical, never as a completed MM window) and start a fresh seven-day run,
v3, from a clean-worktree release built at the post-audit commit. v3 uses the
weather profile with 30-second catalog polling and a 120-second maximum
catalog observation gap. The first 24 hours of v3 are the pilot checkpoint:
storage growth, compression, catalog gap, leg readiness, replay, and trade
sweeps are measured before the remaining five days are accepted. v2 is not
resumed.

Consequences: only v3 can become the candidate completed MM window. v2
remains hash-bound historical evidence with `DATA_INCOMPLETE`; no report may
relabel it. The fresh run costs seven days from launch and must still pass the
independent denominator, post-run resolution, arbitrary-leg replay, and
multi-leg portfolio stages before `MM_BACKTEST_READY` can be claimed.

## ADR-067: Bind finalization to bytes and close the remaining audit gaps

Status: accepted (2026-12-06)

Context: the post-audit review found evidence-integrity paths that could
mislabel or overstate an otherwise green test suite: multi-journal replay and
simulation concatenated different sessions; the finalizer rebuilt its scanner
from a mutable worktree and committed pre-scan journal bytes to the report;
replay/simulation accepted two resting orders on one token and applied one
public print to both; an unverified pilot could still be `DATA_COMPLETE`;
malformed fee schedules could produce negative fees; and `SIGTERM` killed the
collector without a terminal `SessionEnd` or manifest.

Decision:
- `load_records` rejects multiple journals with different session ids or a
  non-continuous sequence/hash chain. Coverage already rejects mixed sessions.
- `finalize_full_window.sh` no longer builds a binary. It requires a prebuilt
  executable, records its SHA-256, hashes the journal before and after every
  scan, and writes `FINAL_SCAN_FAILED` if size or SHA-256 changed. It also
  refuses an existing `final-report.json` unless
  `POLYWEATHER_ALLOW_OVERWRITE=1`, and validates an existing post-run file's
  schema, `postrun=true`, and session id.
- `Provenance` records the running binary's SHA-256, not only the build-time
  git SHA. `launch-decision` rejects a coverage report whose
  `journal_verified` is false; an explicit operator exception can still be
  recorded for a documented unverified pilot, but it is visible in the launch
  decision.
- Replay and simulation reject a second resting order on the same token
  because one public print cannot be allocated across multiple own orders.
  The execution report labels `cash` as gross cash proceeds, not equity, and
  marks collateral as an unmodeled public-L2 proxy.
- The trade sweep includes an in-window trade whose exchange timestamp is
  below the checkpoint-derived overlap floor, so a late Data API row is
  deduplicated by identity rather than discarded as pre-window. The
  `dropped_below_since_ms` counter now means rows before the session start.
- The collector handles `SIGTERM` as `interrupted` and completes the same
  terminal path as `SIGINT`: stop tasks, append a final heartbeat, write a
  `SessionEnd`, and write the manifest/status. Journal and status/manifest
  writes sync file data and make a best-effort parent-directory fsync.
- Public fee schedules reject negative rates/rebates and non-integral
  exponents; `feesEnabled=false` remains an explicit zero schedule.

Consequences: finalization evidence names the exact scanner bytes and proves
the journal bytes were stable during the scan. Multi-session replay and
same-token multi-order simulation fail closed. A `SIGTERM` stop is now a
verified, terminal stop rather than an unmarked truncation. Residual limits
remain explicit: exchange-clock replay is diagnostic (`pit_safe=false`),
`--at_ms` still materializes a journal for diagnostic use, and exact private
queue/fill, collateral, PnL, and production claims remain blocked.

## ADR-068: Reconnect backlogged websocket shards and gate on delivery latency

Status: accepted (2026-12-06)

Context: an independent streaming audit of the v3 journal
(`7d8afc63a6c24607b5bfb7e45d2f4d8c`, 43.8 min, no reconnect) measured
`received_at_ms - exchange_ts_ms` over 7.24 M websocket book deltas: p50 0.64 s,
p90 44.5 s, p99 385 s, max 538 s; 7.8% of deltas arrived at least 60 s late.
The exchange `timestamp` on a `price_change` frame is its send time (on one
connection it moves backwards only 2.1% of the time, never by more than 271 ms),
so this is true delivery latency, not a stale-level artifact. The collector
process was idle (7% CPU, 52 MB), single REST requests returned in 0.5-1 s, and
an independent Python websocket probe through the same proxy saw the same
latency, so the backlog is in the proxy/upstream delivery path, not in the
collector's own processing.

The backlog is per connection and permanent until that connection is replaced.
Per `(shard, generation)` medians in v4 were 0.2-0.5 s for most connections and
36-261 s for a minority, growing for as long as the connection lived; the
~36-minute reconnect storm cleared every backlogged connection. v3 never
reconnected, so its worst connection drifted to 538 s. A receive-time replay
applies a frame when it arrives, so a backlogged connection replays minutes-old
books as current state, which is a material defect for MM backtests.

Decision:
- `LatencyWatchdog` per shard: a connection is dropped and reconnected when
  `received - exchange_ts` stays at or above `latency_watchdog_ms` for
  `latency_watchdog_dwell_ms` with at least 20 samples. The weather and compute
  profiles set 10 000 ms / 60 000 ms. A single spike, a clock step, or a brief
  stall cannot trip it. The drop is journalled as a `latency_watchdog` gap and
  reconnect, so the cost (one gap plus a REST repair for that shard) is visible
  evidence rather than a silent reset.
- `DeliveryLatency` is measured in the coverage scan from every websocket book
  delta, before admission filtering, in constant memory. The readiness policy
  gains `max_delivery_p90_ms` (5 000) and `max_delivery_ge_60s_fraction`
  (0.001). The p90 gate uses the exact cumulative share within the bound
  (`within_fraction(5 000) >= 0.9`), so it is a true statement about the
  distribution rather than a bucket-centre approximation.
- The v3 session is scanned as `DATA_BLOCKED` under the new gates: 74.25% of
  book deltas within 5 s and 7.76% delivered at least 60 s late, alongside the
  two legs left unready by the interrupted stop. It is never an MM window.

Consequences: a backlogged connection now costs one recorded gap and a repair
instead of an unbounded stretch of stale-state replay. Replaying the real v3 and
v4 streams through the watchdog policy, and substituting each tripped
connection's remaining samples with the real post-reconnect generation where
one exists, predicts p90 4.6 s / 2.5 s and a >=60 s share of 0.003% / 0%, both
inside the new gates; this is a prediction that the v5 run must confirm by
measurement. The watchdog cannot create data that the upstream never delivered;
a persistently slow proxy still fails the delivery gates honestly. Private
queue/fill, collateral, PnL and production remain blocked.

Implementation corrections found by live verification (2026-12-06): the first
build (`36af7aa`) wired the watchdog into the text websocket arm only, while
the public feed delivers JSON as binary frames; v5 ran 18 minutes with three
connections backlogged and no trip. The second build (`ccaf1542`) covered
both arms, but its cheap frame probe read `timestamp` only as a JSON number
while the live feed sends it as a string of milliseconds; v6 ran 12 minutes
with the same silent blindness. Both defects were invisible to tests that
used a text frame with a numeric timestamp, i.e. a shape the live feed never
produces. `7be4dae7` accepted both timestamp forms, but its frame probe still read
only the array shape used by the initial book dump, while a live
`price_change` is a single JSON object; v7 ran 10 minutes without a trip.
`f472b32d` handles the object and array shapes and both timestamp forms, and
the tests use binary frames in the live object shape with a string timestamp.
A fourth live defect then appeared: the watchdog also observed the initial
`book` dump, whose `timestamp` is the book's last change rather than a send
time, so a fresh connection looked backlogged by its quietest book and v8
reconnected three shards 34-57 times in eight minutes. `2ca6ec0a` observes
only `price_change` frames; the integration test now sends an hour-old
initial dump before the live-shaped updates and requires no trip on it. The lesson is recorded as a rule: a
watchdog must be verified by observing it trip on real traffic, and a test
fixture must use the wire shape observed in the journal, not a hand-written
approximation.

## ADR-069: Keep every websocket connection under the measured per-connection throughput limit

Status: accepted (2026-12-06)

Context: with the watchdog finally observing live traffic (v9, 25-token work
deferred), the delivery-latency distribution still failed the p90 gate in most
minutes (p90 3-20 s) although the >=60 s share had fallen to zero. Sorting
every connection by its frame rate explained why. Connections delivering up to
about 85 frames/s (about 57 KB/s) had 0-5% of their frames at least 5 s late;
connections above about 95 frames/s (about 63 KB/s) had 25-100% late. The three
worst shards (23, 51, 5) were also the three busiest (81,000-93,000 frames in
eleven minutes). Reconnecting did not help them: every generation of shard 23
ran at 102-165 frames/s and every generation was backlogged (late share
0.85-1.00). The limit is per connection, on the proxy/upstream path, and it is
a property of the traffic a connection carries, not of the connection's age.

Decision:
- `shard_size` in the weather profile drops from 100 to 25 tokens per
  websocket connection. The busiest shard then runs near 40 frames/s, under
  half the measured limit. 240 concurrent connections from this host were
  verified to connect and stream (240/240 connected, none dropped) while the
  58-connection collector was itself running.
- The latency watchdog stays as a backstop and tightens to 5 s for 30 s
  (20-sample minimum), so a connection that does start to fall behind is
  replaced before its latency reaches the p90 gate.
- `/books` repair requests share one process-wide gate: at most 8 in flight and
  at least 50 ms between starts. With about 240 shards a reconnect wave or a
  periodic resync is several hundred requests; unthrottled that is a burst the
  public endpoint may answer with 429s, which would turn a latency fix into
  failed repairs. A mutation check confirms the gate test fails without the
  gate (24 requests in flight) and passes with it.

Consequences: connection count rises from about 58 to about 240 and each
periodic resync issues about four times as many small `/books` requests, paced
by the gate to a sustained ceiling near 20 requests/s. The v10 run must confirm
by measurement that the per-connection frame rate stays under the limit and the
delivery-latency p90 holds inside the 5 s gate; the frame-rate/latency table in
this ADR is the reference for that comparison. If activity rises so that
25-token shards approach the limit again, the profile must split further, not
the gate must loosen. Private queue/fill, collateral, PnL and production remain
blocked.

## ADR-070: Re-plan shards from measured per-token activity

Status: accepted (2026-12-06)

Context: 25-token shards (ADR-069) cut the median delivery latency from 0.5-1.5 s
to 0.29 s, but v10 still had nine connections above 90 frames/s (105-149
frames/s, 19-70% of their frames late). The reason is that websocket traffic is
concentrated in a few markets: in the busiest v10 shards one market's two
outcome legs produced 22,000-43,000 of the shard's frames while its other 23
tokens were almost silent. Equal-count shards therefore still pack two heavy
markets together, and no fixed chunk size can prevent that.

Decision:
- `plan_shards_by_weight` packs tokens largest-first into shards whose summed
  measured frames stay within `shard_activity_limit` (24,000 frames per
  600 s window, about 40 frames/s, under half the per-connection limit), with
  `shard_size` as the token-count cap. A single token above the limit gets a
  shard of its own; the latency watchdog remains its backstop.
- Every websocket book frame is counted per token in a shared table. Every
  `rebalance_seconds` (600) the collector compares each live shard's load with
  the ceiling; shards over it are retired (their stop flag is set, so they take
  the ordinary gap/reconnect/repair path) and their tokens are re-planned into
  new shards. The decision is journalled as a `ShardRebalance` record with the
  weights, ceiling, retired and created shard ids, and the plan, so replay can
  explain the gaps that follow. A shard with a single over-limit token is never
  retired because splitting cannot help it. The first launch still uses
  equal-count chunks until a measurement exists.

Consequences: a heavy market is isolated from other heavy markets instead of
sharing a connection with them, at the cost of one recorded gap and repair per
retired shard per rebalance. The v11 run must confirm by measurement that no
connection stays above the limit after the first rebalance and that the
delivery-latency p90 holds inside the 5 s gate; if activity still concentrates
beyond the ceiling, the ceiling or the window is lowered rather than the gate.
Private queue/fill, collateral, PnL and production remain blocked.

Packing-target amendment (2026-12-06, v13 measurement): the first two v13
rebalances planned shards to exactly the 24,000 ceiling, and the heaviest
planned shards then ran at 99-116 frames/s because measured activity drifts
with market interest. `plan_shards_by_weight` now packs to 60% of the ceiling
(14,400) and only lets a token that cannot fit under that target occupy an
otherwise empty shard up to the hard ceiling. The ceiling itself is unchanged;
the change leaves room for drift instead of removing the gate.

Startup pacing amendment (2026-12-06): the v11 15-minute scan showed a
93.4 s maximum startup latency against the 90 s gate. With about 240 shards
every one requests its first full-depth book at launch, and the steady-state
`/books` spacing of 50 ms serialised that burst into ~90 s for the last shard.
The gate now uses a 10 ms start spacing for the first 120 seconds of the
process and 50 ms afterwards, so the first-book burst is paced by concurrency
rather than by the steady-state queue, while repair bursts later in the run
keep the conservative spacing. The startup gate itself is unchanged.

A second v12 measurement showed the book gate was not the binding constraint:
the first-snapshot time correlated 0.84 with shard id at 331 ms per shard,
i.e. the 4-way/100 ms connection ramp itself took ~90 s for 240 shards (each
connect, subscribe and initial dump costs about 1.3 s). The connection ramp is
therefore widened to 16 concurrent connects with a 25 ms stagger, which
finishes in roughly 26 s for this catalog size.

## ADR-071: Re-plan shards from peak short-window activity and split repeat latency offenders

Status: accepted (2026-12-06). Supersedes ADR-070's whole-interval average
activity measurement and its 24,000/600 s defaults.

Context: v14 ran with the v13 fix (25-token shards, ADR-070 activity
rebalancing at a 60% packing target) and was measured for 32 minutes. The
delivery-latency p90 was inside the 5 s gate (2.17 s over the whole window and
0.8-4.3 s per steady-state minute; zero frames at least 60 s late), but the
shard layout still churned: 20 `latency_watchdog` reconnects in 32 minutes,
with shards 106 and 248 reconnecting repeatedly within minutes. The cause is
in the measurement, not the gate: averaging book deltas over the full
600-second rebalance interval hides short bursts. A shard could average
20-40 records/s and still carry 100-180 records/s for tens of seconds when a
market neared its end or expiry, which is exactly when an MM replay needs the
book. v14 also rebalanced three times (24, 1 and 6 retired shards) while whole
interval averages made heavy shards look only marginally over the ceiling.

Decision:
- Measure per-token activity in **10-second buckets** and keep a **five-minute
  rolling window** of buckets. The planning weight for a token is the peak
  count in any retained bucket, not the sum over the interval. Summing record
  peaks over a shard is deliberately conservative: one multi-token frame
  produces one record per token, so the record sum is an upper bound on the
  shard's frame rate.
- `shard_activity_limit` is now 800 records per 10-second bucket (an upper
  bound of 80 frames/s, below the measured ~90 frames/s per-connection
  degradation point) and `plan_shards_by_weight` still packs to 60% of the
  ceiling (480) so burst drift has headroom.
- Check every 30 seconds, but retire a shard only after two consecutive checks
  over the ceiling. Retire at most 24 shards per check so a large first
  rebalance is spread over several ticks instead of making thousands of legs
  unready at once. The guard rejects a one-check fluctuation, not every short
  burst: a burst remains the peak of the five-minute window and is
  deliberately isolated after the second check.
- Track latency-watchdog trips per shard. Two trips inside 30 minutes means
  reconnecting the same assignment is a demonstrated non-fix; that shard is
  retired in the next check and re-planned with `latency_split_shard_size`
  (5) tokens per created connection, regardless of its average load. This is
  the backstop for a proxy/upstream path that degrades below the measured
  rate limit.
- `ShardRebalance` records now carry `reason` (`activity` or `latency_split`),
  `max_tokens_per_shard`, and the activity bucket geometry. These fields are
  optional so pre-ADR-071 journals replay unchanged. The record stores weights
  only for the retired tokens; storing all several thousand observations made
  every rebalance record unnecessarily large.
- The rebalance is built from immutable live handles and the `ShardRebalance`
  record is appended **before** any shard is stopped. If that append fails, no
  handle is removed, no stop flag is set, and no replacement is spawned. After
  a successful append, every retired task is woken and drained concurrently
  (five-second acknowledgement bound) before its replacement subscribes. This
  prevents an old task from clearing `ready_tokens` after a new snapshot has
  landed and prevents two live subscriptions from journalling duplicate
  deltas.
- Latency-split shards and activity-over-limit shards are re-planned in
  separate groups in the same tick. The five-token latency cap must never be
  applied to ordinary activity shards, and latency offenders are selected
  before the per-tick retirement cap so they cannot be starved.
- A single outcome leg can exceed the per-connection byte budget on its own.
  v15 measured one Moscow temperature leg at 189 KB/s in a one-second bucket
  while its ten-second average was only 40 KB/s; no sharding can split one
  token. Such a leg is outside the activity planner's control. It remains a
  residual to be reported explicitly; it must not be described as handled just
  because a watchdog reconnect eventually follows it.

Consequences: the first peak-based rebalance can retire far more shards than
the average-based v14 rebalance (the v14 journal implies roughly 80-110
over-limit initial shards), and the steady-state layout will carry more
connections. That is the honest cost of keeping the per-connection frame rate
inside the measured limit: fewer tokens per connection and explicit
latency-split shards. The delivery gates are unchanged; a run with more
reconnects but p90 <= 5 s still fails leg readiness if the reconnect gaps
consume more than the allowed unready time. If the proxy cannot sustain the
resulting connection count, the correct response is to reduce per-shard load
further or move to a second local proxy, not to widen the gates.

## ADR-072: Retry omitted `/books` tokens before declaring a leg unready

Status: accepted (2026-12-07)

Context: v16 started with 4,700 admitted legs and 22 legs that never became
ready. The batch `/books` repair response omitted their token IDs even though
an individual public request for one of those tokens returned a full-depth book
with bids and asks. The repair loop retried the same 25-token batch three
times, so a deterministic batch omission never recovered. Treating the
omission as an empty book would have fabricated state; treating it as a
permanent failure would fail the startup-readiness gate for active legs.

Decision: after a partial batch response, retry only the omitted tokens in
chunks of four, merge the returned books, deduplicate by token ID, and remove
recovered tokens from the missing set. The global `/books` gate still paces
every request, so a 25-token repair fans out to at most six extra requests.
Only tokens still absent after the smaller-batch retry remain errors; they are
not synthesized as empty books.

Consequences: a transient or response-size-related batch omission no longer
leaves an otherwise live leg unready. The repair record keeps the requested
and returned token IDs, so replay can see that a retry happened. A token that
is genuinely absent from both the batch and the smaller retries remains
unready and must be diagnosed separately; this change does not invent an empty
book or relax the startup gate.

## ADR-073: Keep catalog fallback, rebalance handoff, and trip history fail-closed

Status: accepted (2026-12-07)

Context: the keyset Gamma catalog endpoint can fail independently while the
legacy offset endpoint remains reachable. A fallback is useful for
availability, but offset pagination cannot prove point-in-time completeness
under concurrent mutation. Separately, a planned shard retirement stopped the
old task without journaling the handoff gap; a task that missed the five-second
drain bound could still overlap its replacement, and watchdog-trip history was
cleared even when the causal rebalance append failed. Those paths could leave
readiness claimed over an unowned interval.

Decision:

- Call the offset catalog route only after a keyset `Transport` failure. A
  keyset JSON or protocol defect (including a repeated cursor or malformed
  page) is returned directly and never masked by the fallback.
- Mark every offset fallback page `CatalogPagination::OffsetFallback`. A
  `CatalogPollEvent` produced from it is never complete, even when the page
  parses cleanly, and it carries `pagination="offset_fallback"` in the journal.
- Reject a repeated offset page rather than looping to the page guard or
  presenting deduplicated partial data as complete.
- On a planned shard retirement, journal a `shard_rebalance` gap and clear the
  retired tokens from `ready_tokens` before the replacement subscribes. If a
  retired task misses the five-second drain bound, abort it and write a
  `shard_rebalance_timeout` gap centrally before spawning replacements.
- Only clear watchdog-trip history for latency splits whose causal
  `ShardRebalance` append and replacement actually succeeded.
- Keep `ShardRebalance` records in a target-leg scoped replay as causal
  evidence; the replay engine may ignore their state effect, but the evidence
  must not disappear.

Consequences: a keyset outage can still keep the collector alive through the
offset route, but the resulting catalog polls are explicitly incomplete and
cannot satisfy the catalog-observation gate. A planned rebalance has a
journaled readiness gap even when the old task is delayed or cancelled. If an
append fails, the live topology and trip history remain unchanged so the next
tick can retry. No private queue, exact own fill, PnL, or production claim is
introduced.

## ADR-074: Fail closed on unprovable PIT, settlement, and persistence evidence

Status: accepted (2026-12-07)

Context: a source-level review found several ways a journal could look cleaner
than its evidence supported. Exchange-clock replay checked admission before
deferring a late terminal, so a lifecycle/settlement that sorted before its
membership epoch could disappear. Scoped replay filtered terminal records
before the target condition set existed. Coverage accepted any settlement
label, a missing post-run sweep was treated as complete, a final heartbeat
could be ignored while stale ready time ran to session end, and journal-only
coverage could not see collector append errors. The execution simulator also
lacked the replay deduplicator's overlapping-sweep protection. Separately,
old readers could not safely hash new optional journal fields, and a shard
abort was not proof that the old task future had dropped before replacement.

Decision:

- Exchange-clock replay defers any Lifecycle/Settlement whose
  `received_at_ms` is later than its decision time before checking admission.
  Deferred records wait until the condition is admitted; never-admitted
  records are counted out of scope at finish. Scoped replay retains all
  terminal records so one can be evaluated after its membership arrives.
- Replay validates that a settlement winner is an admitted outcome of its
  condition and returns an error for an invalid winner. Coverage additionally
  requires the exact public source `gamma_closedTime_uma_resolved`, and
  otherwise fails replay and does not increment `settled_legs`.
- A post-run resolution sweep is required for `resolution_evidence_complete`;
  a valid journal-internal settlement is event-time evidence, not an
  independent full-condition denominator. Post-run observations remain
  separate and are reported as future-observed terminals rather than
  backfilled into replay.
- A final heartbeat whose ready-token count is below coverage's live-ready
  count fails replay fidelity. A silent tail cannot extend a stale ready
  interval and still claim a clean recovery.
- A leg that was usable earlier but loses its book before a terminal
  lifecycle keeps that tail-unusability in `unready_at_end_legs`; closing a
  market cannot erase the evidence that its final active interval needed
  repair.
- Collector append-error evidence is read from the sibling manifest/status
  file. Missing evidence makes readiness incomplete; a positive count makes
  it `DATA_BLOCKED`. Coverage reports expose the value.
- Catalog offset pagination remains availability-only. A 4xx or keyset
  protocol/JSON defect is not masked by fallback; 5xx/transport may fall back,
  but any fallback poll makes the session catalog incomplete.
- New journals declare `polyweather.journal_record.v2`; readers accept v1 and
  v2. This lets old readers reject new optional payload fields by schema
  before they hit a hash mismatch. Plain journals must end each record with a
  newline, and directory fsync errors propagate from journal creation/finish.
- Shard retirement waits on a drop-guard permit emitted only when the task
  future is destroyed. A timed-out task is aborted; if its future still cannot
  be proven gone, the collector stops rather than starting a duplicate owner.
- Execution simulation reuses the same canonical/occurrence public-trade
  deduplication as replay, so overlapping trade sweeps cannot consume queue
  or create inventory twice.
- Journal append failure clears readiness for the disconnected tokens even
  when the gap record cannot be persisted; the append counter and sibling
  health record preserve the failure for coverage.

Consequences: a transient unprovable catalog snapshot, missing health record,
missing post-run sweep, stale heartbeat, or malformed settlement blocks a
readiness claim even when the journal hash chain is intact. These checks do
not create private queue/order data, exact own fills, PnL, or production
authority; `DATA_BLOCKED`, `PNL_PENDING`, and `NO-GO` remain unchanged.

## ADR-075: Make public-data completeness and MM replay evidence fail closed across module boundaries

Status: accepted (2026-12-07)

Context: an independent review found that several individually reasonable
checks could disagree across catalog, membership, coverage, replay, and
execution. A complete-looking catalog could hide a truncated keyset page or a
repeated page under a new cursor. A new listing at the websocket connection
budget could obtain a phantom extra shard. Membership payloads could be
accepted without proving the epoch was observable at the journal record time,
and a rejected payload could mutate later PIT state. Coverage and replay used
different lifecycle guards, so a stale terminal could truncate coverage while
replay ignored it. Journal `Gap` records lost their sequence evidence, allowing
a stale snapshot to clear `repair_required`. Late in-window gaps could leave
ready-time overcredited. Tick/minimum metadata and exact settlement provenance
were not enforced consistently, and execution could admit metadata-only legs
or hide orders that remained resting at the end of a simulation.

Decision:

- Keyset catalog pagination rejects `has_more=true` without a non-empty cursor
  and rejects repeated page content even when the server supplies a new
  cursor. Protocol failures do not fall back to the offset path.
- `max_websocket_shards` is a hard total connection bound. Startup, activity
  rebalance, and new-listing merge all use the same slot arithmetic. At a full
  budget, newly admitted legs merge into the smallest existing shard through a
  journaled `connection_budget` rebalance; failure stops the collector rather
  than dropping legs or silently creating an extra connection.
- Membership replay validates session, schema, sequence, record-observation
  time, duplicate conditions, and exact changed-market payloads before any
  mutation. Catalog tick size must be inside `(0, 1]`; minimum size must be
  non-negative. Invalid rows are quarantined and can never satisfy metadata
  completeness.
- Coverage and replay share `LifecycleKnowledge`. A transition older than the
  latest accepted lifecycle state is ignored; an `Active` transition at or
  before a terminal boundary cannot reopen scope; exact settlement is terminal.
- A persisted `Gap` is replayed with its exchange timestamp and
  expected/observed sequence evidence. After a sequence gap, only a full
  snapshot at or beyond the recorded sequence floor can restore a ready book.
- A late in-window gap retroactively trims ready intervals and records the gap
  span, ending at the first later full-depth repair or at the close. A
  post-close repair cannot erase a tail gap that existed at the exchange-time
  close.
- Public trade sweeps remain the execution trade source. Settlement requires
  the exact source `gamma_closedTime_uma_resolved`, an admitted winning leg,
  and a terminal timestamp no later than its local receipt. Metadata alone is
  never admission.
- Execution reports expose remaining open orders and `execution_complete`, so a
  no-fill result is distinguishable from an order still resting.
- Negative websocket delivery latency is invalid clock evidence: it is not
  credited to fast-delivery buckets and blocks pilot/MM readiness.
- Manifest, status, and evidence writers propagate parent-directory fsync
  errors rather than returning success after a rename that may be lost.

Consequences: the current source is stricter than every run launched before
this decision. The active v17 process remains historical diagnostic evidence
and cannot become `MM_BACKTEST_READY` even if its clock expires: its binary
predates the hard shard bound and has already exceeded the measured connection
budget. A clean rebuild from the post-review commit, followed by a complete
7-day window, fresh independent denominators, post-run resolutions, arbitrary-
leg receive-time replay, portfolio replay, and retention evidence is still
required. Private lifecycle/queue/fee evidence remains `DATA_BLOCKED`, PnL
remains `PNL_PENDING`, and production remains `NO-GO`.

## ADR-076: Record shard-capacity infeasibility instead of silently overloading connections

Status: accepted (2026-12-07)

Context: the profile's measured safe layout is 25 tokens per websocket shard
with at most 240 concurrent connections, i.e. 6,000 active outcome legs. The
v17 live checkpoint already holds 6,372 registered tokens. The hard connection
bound from ADR-075 correctly prevents extra sockets, but the equal-count
planner can then raise the effective token count per shard (6,372 / 240 = 27)
without leaving any explicit evidence that the measured per-connection budget
was exceeded. That is a data-quality event, not a reason to drop newly listed
legs or open more connections than the host has verified.

Decision:

- `ProfileSpec::shard_capacity(registered_tokens)` computes the measured
  token capacity (`max_websocket_shards * shard_size`), the effective token
  cap that the hard budget forces, and an `infeasible` flag. The planner also
  marks `activity_infeasible=true` when a concrete plan would have to merge a
  multi-token shard above `shard_activity_limit`; a single unsplittable heavy
  token remains a latency-watchdog residual, not a plan-capacity failure.
- The collector writes a nested `shard_capacity` object into every
  `status.json` heartbeat and into the final manifest/report. Collection keeps
  admitting all active legs and keeps the hard connection bound; it does not
  silently drop legs, create phantom connections, or relabel the run as clean.
- The coverage CLI reads that object from the sibling manifest/status file and
  exposes `shard_capacity` / `shard_capacity_ok`. An infeasible capacity makes
  the window `DATA_BLOCKED` and adds an explicit readiness reason. A missing
  object remains unknown rather than a pass for old binaries.
- Operational collector status remains `running`/`stopped`; the capacity
  verdict is a data-readiness fact, not an exit-code signal. This avoids
  turning a known universe-size limitation into a restart loop while still
  preventing an `MM_BACKTEST_READY` claim.

Consequences: the post-ADR-075 weather profile must either reduce the active
leg count, obtain a larger measured connection budget, or accept a
`DATA_BLOCKED` diagnostic window. A future profile with a larger token universe
must pre-register a measured capacity that can cover it before claiming MM
readiness.

## ADR-077: Close remaining PIT, provenance, metadata, and segment-reader gaps

Status: accepted (2026-12-07)

Context: a second independent review of the post-ADR-075 source found six
remaining gaps that could make a superficially clean journal fail open or fail
closed for the wrong reason: a sequence-repair floor was recorded only for a
plain `sequence_gap`, not a generation change or a delta before the first
snapshot; a post-close book event could set `repair_required` and retroactively
invalidate a clean active window; post-run evidence was bound by path and
generation time but not by exact journal bytes; future exchange timestamps were
rejected for lifecycle/settlement but not for book snapshots, deltas, tick
changes, or public trades; journal-side `MarketMetadata`/`FeeSchedule` values
were not validated before coverage called them complete; and `load_records`
required every file part to end with `SessionEnd`, so a rotated same-session
journal could not be read as one continuous window.

Decision:

- Any book invalidation carrying expected/observed sequence evidence records a
  monotonic `repair_sequence_floor` and the gap timestamp. A queued
  `delta_before_snapshot` is replayed after a snapshot using its original local
  receive time, so a missing sequence range becomes an explicit gap instead of
  a silent skip. A generation change also records sequence-repair evidence.
- `TokenCoverage::update_repair` receives the event's exchange timestamp.
  After a close, only repair evidence whose exchange timestamp lies inside the
  active window may set `unusable_at_close`; a pure post-close event cannot
  fail an otherwise usable leg. Promoted debounced mismatches pass their
  promotion evidence time.
- `PostrunResolutionEvidence` carries optional `source_journal_sha256` and
  `source_journal_bytes` for new sweeps. Coverage and denominator-sweep verify
  the exact current journal bytes before accepting the evidence; missing
  binding is refused for a new final attestation. Independent denominator
  observation time must not precede journal end.
- Every feed event must satisfy `exchange_ts_ms <= received_at_ms`.
  `BookCache` rejects future snapshots, deltas, and tick changes; replay,
  coverage, and execution reject future public trades. A future timestamp can
  no longer move a book clock or participate in queue/fill logic.
- `MarketMetadata::validate` and `FeeSchedule::validate` run at membership
  append/apply and at replay/coverage/execution metadata consumption. Invalid
  tick, minimum size, fee rate, rebate, duplicate token, or empty leg fails
  closed rather than being labelled metadata-complete.
- `read_journal_part(path, require_terminal)` reads one file segment;
  `load_records` requires continuity across parts and a terminal marker only on
  the final part. `finalize_full_window.sh` and `simulate-portfolio` remain
  single-journal-file evidence paths.

Consequences: a clean journal now needs both a PIT-ordered feed and exact
provenance binding before it can satisfy a readiness gate. Historical evidence
without the new optional post-run hash remains readable but cannot be used to
issue a new final attestation. The segment reader covers rotated same-session
files; a restarted process still starts a new session and is not silently
concatenated.

## ADR-078: Retire closed condition legs from live subscriptions while preserving append-only membership

Status: accepted (2026-12-08)

Context: the v17 checkpoint reported 6,394 registered tokens against a measured
`240 * 25 = 6,000` token budget, yet a read-only current public catalog probe
observed 2,854 active markets / 5,708 active legs. The difference is mostly
append-only historical membership: the collector correctly keeps closed
conditions in membership for point-in-time replay, but the live shard set was
also append-only and never removed a condition after its exact close. Keeping
closed legs subscribed consumes the connection budget for the rest of the
session and can make a new run look over capacity even when its current active
universe fits.

Decision:

- `SubscriptionRegistry` tracks three separate facts: append-only
  `membership` tokens, currently `subscribed` tokens, and the session
  `peak_subscribed` high-water mark. It also keeps a per-condition union of
  every token ever admitted for that condition, because an outcome-list change
  must not leave an old leg subscribed forever after the condition closes.
- Only a successfully journalled exact Gamma terminal observation may enqueue
  retirement. A `Lifecycle(Closed)` record from `gamma_closedTime` with a
  closed timestamp no later than local receipt is followed by a retirement
  message; catalog absence or a catalog `closed` flag is never terminal
  evidence. A settlement record remains separate exact evidence.
- Retirement messages are coalesced into a bounded batch. The main loop finds
  only shards containing retired tokens, journals a `ShardRebalance` with
  `reason=lifecycle_retire`, the retired token IDs and condition IDs, then
  stops and drains those affected tasks before replacements subscribe. All
  other shards keep their connections and generations. A full-condition
  retirement may create zero replacement shards.
- `shard_capacity` reports `evidence_complete`, `membership_tokens`,
  `subscribed_tokens`, `peak_subscribed_tokens`, `activity_infeasible` and
  `retirement_failed`. Readiness gates on the peak concurrent subscription
  high-water against `max_websocket_shards * shard_size`; historical membership
  may legitimately exceed the budget. Missing or legacy capacity evidence
  fails closed rather than becoming a pass.
- A retirement append or task-drain failure sets `retirement_failed` and is
  readiness-blocking. A handle leaves the live topology only after its task
  future is proven dropped; an unproven handle remains represented in the
  failed topology and the runtime stops rather than starting a replacement
  while an old task may still own a token. A failed drain also appends an
  explicit `reason=shard_rebalance_failed` record with an empty replacement
  plan, so the earlier pending plan cannot be mistaken for a committed one. A
  catalog row that is active again may re-subscribe its legs only when it is
  not exact-settled and not terminal; closed rows remain membership-only.
- Closed legs remain in `MembershipJournal` and replay/coverage membership
  forever. This change affects only live websocket subscriptions.

Consequences: a new session with 5,708 current active legs and 6,394
historical membership tokens can have feasible live capacity while still
reporting the larger historical universe. A session whose concurrent
subscriptions ever exceed the measured budget remains `DATA_BLOCKED` even if
later closes reduce the current count. No data is sufficient for MM backtest
readiness without a completed, coverage-verified run and independent
denominators; this ADR does not change the private-lifecycle, PnL or
production boundaries.

## ADR-079: Fail-closed sequence, lifecycle-identity, capacity, and settlement evidence

Status: accepted (2026-12-08)

Context: the ADR-078 cross-review found that several individually plausible
evidence fields could still compose into an unsupported MM-ready claim. A
public market feed with no exchange sequence could pass as "no gap", a queued
retirement could act after a newer Active observation, legacy capacity JSON
could deserialize into a synthetic zero-token pass, `execution_complete` could
be mistaken for a settled portfolio, and the finalizer did not bind the exact
profile or every stage artifact. The public market channel currently supplies
`sequence: null` on its snapshots and price changes.

Decision:

- Readiness requires `SequenceContinuity::proven()`: at least one applied
  snapshot and one applied owner delta, every applied snapshot and owner delta
  carries an exchange sequence, and the observed continuity-gap count is zero.
  Deltas applied from the pre-snapshot queue are counted too, and every
  recorded invalidation (sequence jump, delta-before-snapshot, generation
  change, repair-floor rejection, or rebalance timeout) is a continuity gap.
  Missing sequence evidence is `DATA_BLOCKED`, not "unknown but acceptable".
  REST repair can restore current book state but cannot reconstruct an
  unobserved historical sequence interval. The current public feed therefore
  cannot produce an `MM_BACKTEST_READY` L2 journal under this policy; elapsed
  days do not change that fact.
- `ConditionLifecycleState` records the durable lifecycle journal sequence,
  terminal state, terminal exchange timestamp, and latest exchange timestamp.
  A close is emitted only when it is newer than the known lifecycle state. A
  catalog close-to-active transition journals an observed
  `LifecycleState::Active` with its local observation time; that Active record
  re-arms a later close. A retirement message carries the producing lifecycle
  journal sequence and is applied only while that exact record remains current,
  so a stale queued close cannot retire a newer subscription. A failed
  lifecycle append leaves the in-memory state unchanged.
- `ShardCapacity.evidence_complete` is required, along with explicit
  `membership_tokens`, `subscribed_tokens`, `peak_subscribed_tokens`,
  `activity_infeasible`, and `retirement_failed`. Missing legacy fields fail
  closed. A failed shard drain stops the runtime and retains every handle whose
  task future was not proven dropped; the failed topology is never presented
  as a successful replacement plan.
- `ExecutionReport` exposes `settlement_events`, `settled_positions`, and
  `portfolio_complete`. `portfolio_complete` requires order completion, zero
  unresolved positions, and at least one non-zero leg position actually
  cleared by an exact public settlement. Settlement clears the union of every
  outcome token ever registered for the condition, so an outcome-list change
  cannot strand inventory in an old leg. Simulated orders support scheduled
  cancel and replace at absolute receive-time milliseconds; due actions run
  before the triggering payload, scheduled actions execute even when no public
  trade arrives, and replace revalidates every submit gate. `own_fill_exact`
  remains false.
- `finalize_full_window.sh` binds the profile SHA-256 in the collector
  manifest and coverage reports, passes that exact profile to portfolio
  simulation, re-hashes the profile and journal after all scans, records
  SHA-256 for every stage artifact, requires complete shard capacity evidence
  with internally consistent arithmetic and proven sequence continuity, and
  refuses wrong-session or malformed stage output. It requires
  `MM_BACKTEST_READY` with `mm_pass=true` and settlement-aware portfolio
  evidence rather than `execution_complete` alone, and it rejects a non-flat
  inventory. It remains a single-journal-file gate and never concatenates
  restarted sessions.

Consequences: the current public L2 tape remains `DATA_BLOCKED` for MM replay
even after a clean seven-day run, because exchange-sequence continuity is not
observable. More storage or a longer duration cannot repair that missing
evidence, an independent settlement denominator, or private lifecycle/queue
facts. v17 remains diagnostic `DATA_BLOCKED`; no `MM_BACKTEST_READY` window
exists. Private lifecycle/queue/fees stay `DATA_BLOCKED`, PnL stays
`PNL_PENDING`, and production stays `NO-GO`.

## ADR-080: Verify the public orderbook-summary hash as a continuity basis

Status: accepted (2026-12-08)

Context: the public CLOB market feed currently emits `sequence: null` on book
snapshots and `price_change` deltas, so ADR-079 correctly refuses to infer
exchange-sequence continuity. The same feed emits an exchange `hash` on every
book and price change. The installed `py_clob_client` utilities document the
server-compatible shape: SHA-1 over compact JSON with keys in the server's
order (`market`, `asset_id`, `timestamp`, `hash`, `bids`, `asks`,
`min_order_size`, `tick_size`, `neg_risk`, `last_trade_price`, and optional
`version`), with the hash field cleared. A real v17 snapshot was independently
reconstructed to its exact exchange hash, and a real `price_change` sequence
was reconstructed through successive deltas.

Decision:

- Persist the hash context needed for verification: `BookSnapshot` carries
  optional `market`, `neg_risk`, `version`, and `last_trade_price`;
  `MarketMetadata` carries optional `neg_risk`; `BookState` retains the same
  point-in-time context and updates last trade price only from public trades or
  snapshots. Missing context is unknown, never synthesized from a future
  observation.
- `BookCache` reconstructs the exchange orderbook-summary SHA-1 for every
  applied snapshot and every applied delta after applying its full level
  changes. It also checks the exchange best bid and ask against the
  reconstructed touch. It records separate counters for verified snapshots,
  verified deltas, unverified evidence, hash mismatches, and verified BBO.
  A mismatch sets `repair_required`; an unverified or mismatching hash cannot
  satisfy readiness.
- `ReadinessPolicy.continuity_policy` supports exactly two named bases:
  `exchange_sequence_required` (ADR-079) and `public_hash_bbo_resync_v1`.
  The latter requires every applied snapshot and delta to have a verified
  reconstructed hash, every applied delta to have verified BBO, zero hash
  mismatches, and at least one successful full-depth REST repair with zero
  failed repairs. A session with missing/unknown context is `DATA_BLOCKED`; a
  failed repair is `DATA_INCOMPLETE`.
- `finalize_full_window.sh` checks the same verified counters and rejects
  presence-only hash/BBO fields. The report exposes `continuity_basis` so an
  auditor can distinguish exact exchange sequence from the public fallback.
- The fallback never claims exact exchange sequence, exact own queue position,
  exact own fills, private lifecycle, or private fee evidence. It is a
  conservative public-data continuity proxy, not proof that a private order
  sat at a particular queue position.

Consequences: the running v17 binary remains historical `DATA_BLOCKED` evidence
because it predates this implementation and has incomplete capacity evidence.
A manually rebuilt post-ADR-080 run can use the public hash/BBO basis when the
exchange supplies no sequence, but it still needs a completed seven-day
journal, independent denominators, post-run resolution evidence, replay and
portfolio evidence, storage measurement, and clean binary provenance. No
`MM_BACKTEST_READY` claim exists until that run is scanned and finalized. PnL
remains `PNL_PENDING`; production remains `NO-GO`.

## ADR-081: Harden fallback continuity and admission evidence

Status: accepted (2026-12-08)

Context: ADR-080 introduced the public hash/BBO fallback, but several
fail-open edges remained: a catalog poll could be journaled complete before
membership admission succeeded; an empty `ok=true` REST repair could satisfy
the resync requirement; execution could still use a hash-unverified book; and
a tick/minimum-size/neg-risk context change had no requirement for a later verified event. Real
websocket `book` frames also omit most hash-context fields, so the first
stream snapshot could not be verified without a point-in-time REST anchor.

Decision:

- A catalog poll is journaled as complete only after its membership admission
  has succeeded. A membership failure journals `complete=false` with an
  explicit error and never updates `latest_markets`, subscriptions, or
  reconciliation for that page.
- `RestRepair` records both `returned_token_ids` and `applied_token_ids`.
  Readiness and the finalizer require at least one successful repair that
  returned and durably applied a full-depth snapshot; `ok=true` with an empty
  response is not resync evidence. Applied IDs must be backed by a recent
  matching full-depth snapshot record in the journal, and at least one applied
  repair must use a non-initial trigger so a single startup anchor cannot
  prove ongoing reconciliation.
- Before consuming the first websocket frame on a shard, the collector runs an
  `initial_anchor` REST repair and retries it after a reconnect for tokens that
  still lack a full-depth anchor. The resulting full-depth snapshots carry
  `market`, `neg_risk`, `version`, `last_trade_price`, `tick_size`, and
  `min_order_size`, so later public snapshots and deltas have point-in-time
  hash context.
- `BookCache::set_require_hash_verification(true)` treats an unverified or
  missing exchange hash as not execution-ready. `ExecutionSimulator` and the
  CLI `simulate`/`simulate-portfolio` paths enable it when the profile selects
  `public_hash_bbo_resync_v1`, and the coverage scanner applies the same
  policy to replay-fidelity accounting. The public L2 queue model still does
  not claim exact own queue position or exact own fills.
- Each applied tick-size change or metadata change to tick size, minimum size,
  or neg-risk sets a pending-verification flag. The flag is cleared only by a
  later hash-verified snapshot or delta; readiness and the finalizer reject a
  window with any pending hash-context change.
- The finalizer additionally requires zero continuity gaps, non-empty applied
  REST repair evidence, and an explicit zero-length `open_orders` list. Raw
  REST strings are preserved through parsing, including trailing zeros and the
  raw `last_trade_price` used by the exchange hash.

Consequences: these changes close the known public-fallback fail-open edges,
but they do not create a completed window. A current-source run must still
produce a full seven-day journal with verified hash/BBO evidence, successful
applied REST anchors, independent denominators, post-run resolution evidence,
replay/portfolio evidence, and storage measurements. Until then the status
remains `DATA_BLOCKED` / `DATA_INCOMPLETE`, `PNL_PENDING`, and `NO-GO`.

## ADR-082: Replay uses the profile's continuity policy

Status: accepted (2026-12-08)

Context: ADR-081 made coverage and execution honor
`public_hash_bbo_resync_v1`, but the standalone `replay` command still
constructed a default `BookCache` with hash verification disabled. A replay
report could therefore show an unverified public book as replay-ready even
when the same profile made execution and coverage refuse it. The finalizer
also invoked `replay` without passing its bound profile, so a non-weather
profile would silently use the weather default continuity policy.

Decision:

- `ReplayEngine` exposes `set_require_hash_verification`. The policy-aware
  replay entry points apply it before processing any journal record.
- The `replay` CLI accepts `--profile` (defaulting to the weather profile),
  loads its `continuity_policy`, and uses the same hash/BBO requirement as
  coverage and execution. Replay reports name both the policy and whether
  hash verification was required.
- `finalize_full_window.sh` passes the exact bound profile to its arbitrary-leg
  replay stage, and its script test requires that binding.
- Legacy replay helpers remain as explicit no-policy diagnostic entry points;
  evidence-producing callers must use the policy-aware functions.

Consequences: an unverified or mismatching public book can no longer appear in
a replay report as if it were replay-ready under the selected profile. This
does not establish a completed window or exact own fills; it only makes the
existing fail-closed policy consistent across coverage, replay, execution and
the finalizer.

## ADR-083: Make replay and repair evidence self-checking

Status: accepted (2026-12-08)

Context: a read-only cross-audit found three remaining evidence edges after
ADR-082: the replay report exposed structural `ready`/`ready_tokens` without
an execution-usable distinction, REST-repair backing could be satisfied by a
snapshot record that was stale, out-of-scope, or hash-unverified, and catalog
coverage trusted a contradictory `CatalogPollEvent.complete=true` bit. These
could make a diagnostic report look healthier than the data actually was.

Decision:

- `BookCache` exposes `execution_ready_tokens`, which excludes books that are
  structurally ready but `repair_required` or hash-unverified under the
  selected policy. Replay reports expose per-snapshot `execution_ready` and
  `execution_ready_tokens` separately from structural readiness.
- Replay reports also expose the book-level hash/BBO counters, so a final
  verified snapshot cannot hide an earlier unverified or mismatching interval.
- Replay reports carry `journal_verified` and its note, so an
  `--allow-unverified-journal` diagnostic cannot be mistaken for a completed
  terminal journal.
- Coverage inserts a snapshot into the REST-repair backing window only after
  it applied without a gap and is usable under the selected continuity policy.
  Repair claims must have internally consistent requested/returned/applied
  token sets and a matching applied snapshot.
- `CatalogPollEvent::complete_evidence_consistent` rechecks the completeness
  bit against `truncated`, `conflicting_conditions`, `error`, and pagination.
  A contradictory complete poll is counted as invalid, fails replay integrity,
  and cannot create a complete catalog observation.
- `finalize_full_window.sh` verifies that its arbitrary-leg replay is
  receive-clock PIT-safe, has a verified terminal journal, processes records,
  and ends with an execution-ready target snapshot; a zero-record, unverified,
  or unusable replay fails the finalizer.

Consequences: these are still public-data, conservative checks. They do not
prove private queue position or exact own fills, and they do not make an
incomplete window ready. They close additional paths where an unverified book
or contradictory journal evidence could otherwise be promoted by a report.

## ADR-084: Require both local and exchange clocks at fill arrival

Status: accepted (2026-12-08)

Context: `ExecutionSimulator::on_public_trade` accepted a public trade when
`trade.exchange_ts_ms >= created_at_ms + latency`, but `created_at_ms` is a
local receive-clock timestamp in the journal simulator. A direct simulator
call could therefore fill an order whose local arrival had not happened yet if
the exchange timestamp was later. The stream path also needs this guard to
remain conservative under clock skew.

Decision: an order may fill only when both:
- the local observation time (`received_ts_ms`) is at or after
  `created_at_ms + latency_ms`, and
- the exchange event time (`trade.exchange_ts_ms`) is at or after the same
  arrival estimate.

The second condition remains the venue-event check; the first prevents
look-ahead through a skewed exchange timestamp. The simulator still does not
claim a calibrated clock offset or exact private fill time.

Consequences: direct API and journal-stream callers cannot create a fill from
a trade observed before the simulated order arrived. This is a conservative
public-L2 model; any unavailable clock-calibration or queue-position facts
remain outside the readiness claim.

## ADR-085: Require an explicit continuity policy at every evidence-producing library entry

Status: accepted (2026-12-08)

Context: the CLI and finalizer selected `public_hash_bbo_resync_v1` for the
weather profile, but the library still exposed convenience functions in
`replay`, `coverage`, and `execution` that silently defaulted to no public-hash
verification (or to `exchange_sequence_required`). A library caller could
therefore construct a report whose books were structurally ready but not
execution-ready under the selected profile.

Decision: add the typed `book::ContinuityPolicy` enum and require it on every
public replay, coverage, and execution entry point. There are no boolean
`require_hash_verification` defaults and no implicit profile lookup. The
selected policy is recorded in replay engines, coverage scans, and execution
reports, including `hash_verification_required`. `BookCache` enforces
`exchange_sequence_required` as a real sequence gate (missing sequence is
repair-required), and execution refuses a book with a pending touch mismatch
or without verified BBO/hash evidence under the public-hash policy. Direct
low-level `BookCache`/simulator construction remains available for unit tests,
but its report names its own policy rather than implying a profile was applied.

Consequences: a caller must choose `ExchangeSequenceRequired` or
`PublicHashBboResyncV1` at the call site. A compile error, not a silent
diagnostic default, catches a missing policy. This does not claim exact private
queue or fills; it only keeps public hash verification fail-closed across
library and CLI paths.

## ADR-086: Bind every current evidence script to an immutable binary

Status: accepted (2026-12-08)

Context: `start_full_7d_after_pilot.sh`, `coverage_with_postrun.sh`, and
`window_snapshot.sh` could fall back to `rust/collector/target/release`, a path
that can change after a pilot scan and before a launch or final attestation.
The launch script also exposed an old-resolver exception path. The finalizer
hashed its scanner binary but did not verify that stage reports named that same
binary.

Decision:
- The new `build-info` CLI command emits the running executable's SHA-256 and
  build-time git SHA.
- Every evidence script requires `POLYWEATHER_COLLECTOR_BIN`, rejects paths
  containing `/target/`, executes `build-info`, and verifies the reported
  executable digest.
- The pilot-to-full launch additionally requires a clean tracked worktree,
  verifies the binary's git SHA equals HEAD, verifies the pilot coverage report
  was produced by that exact binary and profile, writes a
  `launch-provenance.json`, and never passes the historical
  `--allow-exception` flag.
- The finalizer verifies that coverage, replay, and portfolio reports name its
  exact binary digest, git provenance, and journal byte size; that the
  coverage and window-scan wrappers saw the selected profile and exact scanned
  bytes; that replay/portfolio policy and profile hashes match coverage; and
  that the collector manifest names the same collector binary and git commit.

Consequences: a pilot scan, launch decision, seven-day collector, and final
scan cannot silently cross a binary replacement. Historical exceptions must be
run as explicit historical diagnostics outside these current-evidence scripts,
not as an automatic launch path.

## ADR-087: Classify missing source evidence as DATA_BLOCKED

Status: accepted (2026-12-08)

Context: `DESIGN.md` distinguishes a measured shortfall (`DATA_INCOMPLETE`)
from missing required source evidence (`DATA_BLOCKED`), but readiness marked a
missing complete catalog observation, missing post-run resolution evidence, and
missing independent denominators as merely incomplete.

Decision: readiness is `DATA_BLOCKED` when the journal lacks:
- a complete catalog observation;
- post-run resolution evidence with no missing/inconsistent rows;
- collector append-error evidence;
- an independent public-trade denominator;
- an independent lifecycle-close denominator.

Duration, ready-fraction, maximum catalog-gap, latency, touch-mismatch, and
storage-size shortfalls remain `DATA_INCOMPLETE` because the evidence exists
but does not meet the configured policy.

Consequences: a scan without the evidence needed to make any finite coverage
claim cannot be presented as merely “not long enough.” It must be repaired or
re-collected. Neither status is `MM_BACKTEST_READY`.

## ADR-088: Bind every scan to immutable bytes and its parsed profile

Status: accepted (2026-12-08)

Context: ADR-086 made evidence scripts compare a scanner digest against the
selected binary, but `coverage_with_postrun.sh` and `window_snapshot.sh` could
still scan a mutable path whose content changed after a size was read. A
profile digest could also be computed from one read while a second read
selected the continuity policy and thresholds actually used. `window_snapshot`
did not check session identity, schema, or verification state before wrapping
arbitrary scanner output, and an explicitly allowed unverified scan could be
written with the same top-level status as a verified scan.

Decision:

- Replay and coverage CLI paths read profile bytes once, hash those exact
  bytes, and parse that same UTF-8 text; there is no separate profile-read
  window between the reported digest and the executed profile.
- `coverage_with_postrun.sh` takes an APFS copy-on-write clone of the
  completed journal. It verifies that the canonical post-run resolution
  evidence names the original journal and has the same size/SHA-256 as the
  clone, creates a transient source-path alias for that clone, scans the
  immutable clone with post-run resolutions, and refuses the result unless the
  clone is byte-identical before and after the scan. The canonical resolution
  evidence retains the original journal path; the report records the scanned
  clone size and SHA-256.
- Both scan wrappers require `polyweather.coverage_report.v1`, the requested
  session, an explicit verified/unverified state, a policy object, and the
  required readiness fields. `coverage_with_postrun.sh` labels an explicitly
  allowed unverified scan as `POSTRUN_SCAN_UNVERIFIED` and propagates that
  state to the top level. `window_snapshot.sh` is a live clone by definition,
  hashes its clone before and after the scan, and requires `journal_verified`
  to remain false.
- The finalizer refuses report provenance when `binary_sha256`, `git_sha`, or
  `journal_bytes` does not match the immutable scanner and completed journal.
- The streaming coverage path reads O(1) aggregate counters and an O(1)
  book-health projection per event. It no longer copies full bid/ask depth or
  recomputes population gauges for every snapshot/delta; full `BookView` depth
  is reserved for the selected replay output and final evidence.
- The immutable scan directory also receives the source journal's
  `status.json` and `manifest.json` siblings before coverage runs. Coverage
  therefore retains append-error and shard-capacity evidence even though it
  never scans the mutable source path.

Consequences: scan evidence is bound to exact bytes rather than to a stable
size alone, and a report can no longer mix one session's or one policy's
artifact with another. This closes accidental content replacement and TOCTOU
paths in the evidence wrappers; it does not create a signed evidence format or
make an unverified historical scan a completion claim.

## ADR-089: Fail-closed cross-checks for pilot launch, catalog, EOF books, and portfolio evidence

Status: accepted (2026-12-09)

Context: a second independent review of the current source found several
fail-open edges that were not covered by the earlier tests. The most serious
was mechanical: `ExecutionReport` did not carry a journal session id, while
`finalize_full_window.sh` required one from every stage report. A perfectly
valid portfolio simulation would therefore be rejected by the finalizer. The
pilot transition also accepted a stable but stale `final-coverage-24h.json`
without binding it to the current pilot session, and `launch-decision` could
trust `pilot_pass=true` from an unverified or contradictory report.

Decision:

- `ExecutionReport` carries the journal `session_id` when it came from a
  streaming replay. It also exposes distinct submitted, partial-fill,
  cancelled, replaced, fee-schedule, and configured-latency evidence. The
  finalizer requires a positive `PM_PORTFOLIO_LATENCY_MS` and
  `partial_fill_orders >= 1`, `cancelled_orders >= 1`, `replaced_orders >= 1`,
  `fee_schedule_orders >= 1`, at least two submitted orders, the exact
  `public_l2_touch_conservative_v1` queue model, and a decimal `fees` field.
- `launch-decision` unconditionally sets `pilot_pass=false` when the journal is
  not verified, and requires a passing data status (`DATA_COMPLETE` or
  `MM_BACKTEST_READY`) even when the report's boolean says otherwise.
- `start_full_7d_after_pilot.sh` binds the pilot coverage to a non-empty
  session id supplied by `POLYWEATHER_PILOT_SESSION` or
  `$PILOT_OUT/pilot-session.txt`, requires `schema=polyweather.coverage_report.v1`,
  `journal_verified=true`, positive journal bytes, and an mtime not earlier
  than the pilot start. A reused report from a previous run is refused.
- `parse_errors` is now part of `CoverageFacts`, just like `append_errors`.
  Missing or non-zero parse-error evidence is `DATA_BLOCKED`; a hash-valid
  journal cannot by itself prove that every public frame was understood.
- Catalog rows with a conditionId must carry explicit boolean `active` and
  `closed` values. Missing or mistyped values quarantine the row instead of
  silently omitting a possibly active condition. Missing `acceptingOrders`
  defaults to false for execution; it never defaults to true.
- The end-of-stream touch-mismatch flush promotes a pending mismatch even when
  its 250 ms debounce has not expired. There is no later event that could
  confirm or resolve it, so coverage must not credit replay fidelity while
  execution would refuse the book.
- A cross-shard snapshot's sequence number is not treated as freshness proof.
  Only a same-owner sequence can prove freshness; a different owner must carry
  a strictly newer exchange timestamp or be refused and repaired by REST.
- The attested-denominator source hash binds the source text, trade-export and
  post-run digests, observed time, both counts, session id, and window. The
  finalizer additionally re-hashes the current export and post-run files,
  requires the export to be complete, and cross-checks both counts. Editing an
  attested count without regenerating the attestation fails closed.

Consequences: the new checks close the mechanical finalizer rejection, stale
pilot authorization, unverified launch, silent parse loss, ambiguous catalog
admission, EOF mismatch credit, cross-shard sequence overwrite, and
unbound-denominator risks. They do not create a completed window. The current
v17 session remains `DATA_BLOCKED`, and a fresh post-ADR-089 pilot/full run is
still required before any `MM_BACKTEST_READY` claim.

## ADR-090: Stop full-universe collector optimization and pivot to diagnostic/target research

Status: accepted (2026-12-09)

Context: the post-ADR-089 collector was exercised on the current public
weather universe. The evidence now separates two independent failures.

1. The full active weather universe is larger than the measured local
   subscription/activity budget. The 2026-12-09 catalog observed 2,922 active
   markets and 5,844 outcome legs. v18 admitted 5,846 legs, stayed below the
   nominal `240 * 25 = 6,000` token capacity, but still recorded
   `activity_infeasible=true`: the local activity planner needed more than the
   240 connection slots to isolate measured ten-second peaks. It produced 33
   shard rebalances, 85 reconnects, 1,551 legs unready at the end, 215,831
   public-hash mismatches, and 26,013 sequence-gap events. Its verdict is
   `DATA_BLOCKED`.
2. Raising `shard_size` does not fix the problem. A 7m11s canary with
   `shard_size=50` reached 5,846 legs but again recorded
   `activity_infeasible=true`, 13 rebalances, 2,279 legs unready at the end,
   146,760 hash mismatches, and WebSocket resets. It is also `DATA_BLOCKED`.
3. Reducing the universe does not by itself make the public feed replayable
   under the strict public-hash/BBO policy. A 10-minute `min_volume_24h=1000`
   canary (263 markets, 526 legs, a deliberate `LIQUID_SUBSET`) passed the
   capacity gate (`peak_subscribed_tokens=532`, `activity_infeasible=false`)
   but still recorded 109,693 hash mismatches, 683 sequence-gap events, 230
   legs unready at the end, and one failed REST repair. It is `DATA_BLOCKED`.

The catalog scan gives the size ladder for any future subset work:
`min_volume_24h=0` = 2,922 markets / 5,844 legs;
`min_volume_24h=100` = 1,069 / 2,138;
`min_volume_24h=1000` = 263 / 526;
`min_volume_24h=10000` = 3 / 6. These are point-in-time catalog counts, not
claims that the selected markets have enough trades or settlement evidence.

Decision:

- Stop treating all-active weather as the next MM-ready collection target.
  Do not spend more time tuning shard size, connection counts, or activity
  packing against the current public feed. Global repacking could address the
  capacity arithmetic, but it cannot manufacture an exchange sequence or make
  out-of-order public hash checks pass.
- Stop claiming that a liquid subset is a shortcut to strict MM readiness.
  `min_volume_24h=1000` remains a useful reproducible research scope, but its
  canary is `LIQUID_SUBSET` / `DATA_BLOCKED`, not full weather and not
  `MM_BACKTEST_READY`.
- Preserve the collector as a public-data ingestion, coverage, replay, and
  execution-research tool. Its deterministic core remains useful; the
  unresolved limitation is the source contract, not a reason to weaken the
  continuity gates.
- Pivot the active research direction to the existing target/behavior and
  market-structure work, where public trades, wallet activity, resolution
  evidence, and diagnostic replay can be evaluated without asserting exact
  private queue or fill.
- If MM research is resumed, require a materially different ordered data
  source or an independently justified continuity mechanism. Do not lower
  `max_touch_mismatch_fraction`, accept non-zero hash mismatches, drop
  unready legs, or relabel a subset as full weather to obtain a pass.
- Retire raw journals under the hash-bound manifest
  `data/research/rust_collector/retired_raw/2026-12-09_retired_raw_manifest.json`.
  Keep the compact manifest/status/coverage evidence and the three failure
  reports:
  `2026-12-09_v18_capacity_failure.json`,
  `2026-12-09_shard50_canary_failure.json`, and
  `2026-12-09_liquid_subset_canary_failure.json`.

Consequences: there is no active full-window collector and no
`MM_BACKTEST_READY` claim. The current public L2 path is
`DATA_BLOCKED`; PnL remains `PNL_PENDING` and production remains `NO-GO`.
Further work should improve research questions and evidence quality, not
continue a collection loop whose measured failure mode is now known.
