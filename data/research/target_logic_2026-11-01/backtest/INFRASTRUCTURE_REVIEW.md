# Infrastructure Review: Event-Level, State-Dependent Pair Assembly

**Review date:** 2026-11-01  
**Scope:** research-only infrastructure review for a new city-date event-level,
state-dependent YES/NO pair-assembly strategy.  
**Constraint:** no production code was modified, no v4 process was touched, and
no v4 state was read or written.  
**Decision:** production remains **NO-GO**. This document is an infrastructure
assessment, not a strategy result or promotion.

## 0. Bottom line

The repository has a strong execution and accounting foundation for a
single-condition maker pair engine:

- frozen tape loaders with source authority and tombstone handling;
- a queue-aware, print-driven replay loop;
- shared inventory, exposure, event-cap, settlement, mark, and coverage
  accounting;
- an independent replay auditor;
- arrival filters and resolution-time checks;
- a large regression suite around fills, queue depth, settlement, caps, and
  audit invariants.

It does **not** yet have an event-level strategy simulator. The existing
target-analysis path is mostly a static aggregation of activity rows:

- `target_pair_selection.py` treats the first BUY as the first leg and the
  first opposite BUY as completion;
- `target_activity_econ.py` and `target_pair_attribution.py` compute static
  pair-lock/residual decompositions from VWAPs;
- `target_event_logic.py` groups those static rows by event, but does not
  reconstruct inventory transitions;
- `pair_shadow_replay.py` models condition inventory and automatic merge, but
  not general event-level conversion, explicit paired-versus-merged state, or
  target-policy inference.

The critical missing data are:

1. a complete event bucket catalog for the target's traded events;
2. decoded `CONVERSION` index sets for almost all conversion rows;
3. opening inventory and state anchors at the start of sampled activity
   windows;
4. exact order/decision timestamps for the target's actions;
5. exact print-arrival and book-arrival proof for historical rows;
6. complete resolution timestamps and a reconciled cash ledger.

The right minimal path is therefore:

- keep the existing tape loaders, quote/fill primitives, settlement rules, and
  independent audit patterns;
- build a new research-only event inventory ledger and a thin event-aware replay
  adapter;
- do not modify `pair_shadow_replay.py`, `combined_shadow.py`, production
  state, or the running v4 process;
- do not reuse old window/price-band research as the strategy definition;
- do not run a strategy backtest until coverage and causality are measured and
  partial events are explicitly excluded or bounded.

## 1. Evidence reviewed

Primary specification and plan:

- `data/research/target_logic_2026-11-01/README.md`
- `docs/superpowers/plans/2026-11-01-target-event-logic-research.md`

Replay and target-analysis code:

- `scripts/combined_historical_replay.py`
- `scripts/pair_maker_backtest.py`
- `scripts/pair_shadow_replay.py`
- `scripts/combined_shadow.py`
- `scripts/target_pair_selection.py`
- `scripts/target_pair_attribution.py`
- `scripts/target_activity_econ.py`
- `scripts/target_event_logic.py` and `scripts/test_target_event_logic.py`
  (pre-existing untracked research files, inspected read-only)
- supporting code used by those interfaces: `scripts/shadow.py`,
  `scripts/quote_engine.py`, `scripts/fill_model.py`, `scripts/book_tape.py`,
  `scripts/audit_replay.py`, `scripts/audit_share_conservation.py`,
  `scripts/target_conversions.py`, and `scripts/basket_replay.py`

Relevant tests:

- `scripts/test_pair_replay_queue.py`
- `scripts/test_audit_replay.py`
- `scripts/test_combined_shadow.py`
- `scripts/test_pair_maker_backtest.py`
- `scripts/test_fill_model_prints.py`
- `scripts/test_book_tape.py`
- `scripts/test_share_conservation.py`
- `scripts/test_target_pair_selection.py`
- `scripts/test_target_pair_attribution.py`
- `scripts/test_target_activity_econ.py`
- `scripts/test_target_event_logic.py`

Data and artifact schemas:

- `data/tape/books.jsonl`, `data/tape/books_empty.jsonl`
- `data/tape/gt.jsonl`, `data/tape/trades.jsonl`
- `data/tape/universe.json`, `data/tape/universe_old.json`,
  `data/tape/universe_hist.jsonl`
- `data/tape/asset_index.sqlite`
- `data/activity_windows/*.jsonl`
- `data/target_open.jsonl`, `data/target_closed.jsonl`
- `data/target_events/*.json`
- `data/target_conversions.json`
- `data/settled_cache.json`
- `data/research/end_horizon/resolution_times_2026-10-26.json`
- `data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`
  including `summary.json`, `audit.json`, `arrival_audit.json`,
  `arrival_proof_sensitivity.json`, per-window replay payloads, and
  `RUN_MANIFEST.json`
- `data/research/end_horizon/target_pair_selection_9w_2026-10-27.json`
- `data/research/end_horizon/target_pair_engine_2026-10-28/README.md`
- `data/research/end_horizon/target_activity_regime_2026-10-28/summary.json`
- `data/research/end_horizon/target_residual_robustness_2026-10-28/summary.json`

Counts below are point-in-time observations made during this review. The active
tape is append-only and was still growing, so exact row counts are descriptive,
not immutable contracts.

## 2. Reusable components and exact interfaces

### 2.1 Tape normalization and causal loaders

| Component | Exact interface | What is reusable | Limitation |
|---|---|---|---|
| `book_tape.iter_rows` | `iter_rows(path, empty_path=None, strict=True)` yields `(source_path, line_number, row)` in timestamp order | Merges the numeric book tape with the `books_empty.jsonl` tombstone sidecar; tombstones clear stale quotes | The tape contains top-of-book snapshots only; there is no full depth, exchange sequence, or book `ingest_ts` |
| `book_tape.resolve_empty_path` | `resolve_empty_path(path, empty_path)` | Correct sidecar selection for custom tape paths | None material for this study |
| `fill_model.load_prints` | `load_prints(*paths, amap=None, strict=False)` | Source authority, wallet-aware de-duplication, asset-to-condition mapping, strict malformed-row rejection | `gt.jsonl` and `trades.jsonl` are trade prints, not order-book events; source authority can hide API disagreement |
| `fill_model.load_books` | `load_books(path='data/tape/books.jsonl', empty_path=None, strict=True)` | Numeric book normalization and tombstone handling | Same top-of-book limitation |
| `fill_model.asset_map` | `asset_map(paths=(universe, universe_hist, universe_old), strict=True)` | Token ID to `(conditionId, yes/no)` map; refuses ambiguous token ownership | A token absent from all universe snapshots cannot be attributed |
| `fill_model.tick_at` | `tick_at(tick_hist, cond, ts, default=0.001)` | Last tick known at or before `ts`; unknown is not replaced by a future value | Depends on universe snapshots containing tick history |
| `pair_shadow_replay.load_meta` | `load_meta(family='highest', path=universe_hist)` returns `(tok, vol, tick, ends, keep)` | Builds replay universe metadata | `vol` and `tick` are final values; do not use them for historical decisions without the history loaders |
| `pair_shadow_replay.load_vol_history` | `load_vol_history(path=universe_hist)` returns condition to sorted `(snapshot_ts, vol24)` | Causal volume lookup | Only observed snapshots; absent values are unknown, not zero |
| `pair_shadow_replay.load_tick_history` | `load_tick_history(path=universe_hist)` returns condition to sorted `(snapshot_ts, tick)` | Causal tick lookup | Only observed snapshots |
| `pair_shadow_replay.load_books` | `load_books(start, end, keep, mark_cutoff=None, path=None, empty_path=None)` | Windowed book load with tombstones and warm-up handling | No full depth; no ingest proof |
| `pair_shadow_replay.load_prints` | `load_prints(start, end, keep, amap, paths=None, paper_arrival_filter=False, print_late_seconds=7200, require_arrival_proof=False)` | Late-print filtering, real-time-feed matching, exact `ingest_ts` handling, strict asset mapping | Fills are still timestamped at print time in the replay loop; see causality section |
| `pair_shadow_replay.load_resolution_times` | `load_resolution_times(path)` returns condition to closed timestamp | Causal resolution-time sidecar | Missing timestamps must remain unresolved |
| `pair_shadow_replay.settled_at_cutoff` | `settled_at_cutoff(settled, resolution_times, cutoff, ends=None, settle_grace=0.0)` | Prevents future winners from entering earlier replays | Without the sidecar, end date plus grace is only a coarse fallback |
| `pair_shadow_replay.definite_winner` | `definite_winner(row)` | Requires a genuine two-sided 0/1 settlement | One-sided or ambiguous rows are unresolved |

### 2.2 The central replay kernel

`pair_shadow_replay.simulate` is the most reusable execution/accounting
component. Its required positional arguments are:

`tok, vol, tick, ends, prints, books, amap, start, end, min_yes_mid`

Important optional arguments include:

- `size`, `exposure`, `pair_cap`, `min_edge`, `max_event`, `max_condition`,
  `max_quotes`;
- `complete_naked`, `complete_max_cost`, `pair_complete_min_edge`,
  `pair_complete_min_hold_hours`;
- `queue`, `queue_mult`, `sticky`, `cycle`, `book_age`;
- `settle_cutoff`, `mark_cutoff`, `mark_max_age`, `resolution_times`,
  `settle_during`, `settle_grace`;
- `vol_hist`, `tick_hist`, `mid_hist_mode`;
- `print_dedup`, `settled_path`;
- `quote_fn`.

The `quote_fn` contract is:

`quote_fn(books, tok, vol, pys, st, tick, remaining, max_quotes) -> list[dict]`

Each quote row must contain:

- `cond`;
- `leg` (`yes` or `no`);
- `price`;
- `size`;
- `tick`.

Optional fields used by the combined desk are:

- `sleeves`;
- `sleeve_sizes`;
- `score`.

`combined_shadow.quote_combined` returns `(rows, used)`; therefore
`combined_historical_replay.quote_rows` is the required adapter that unwraps the
tuple and returns only `rows` to `pair_shadow_replay.simulate`.

The shared state dictionary consumed by the quote function has this shape:

| State field | Meaning |
|---|---|
| `cash` | Budget/cash account initialized to `exposure`; not an actual reconciled wallet balance |
| `realized` | Realized merge and settlement P&L |
| `positions[cond].yes`, `.no` | Current token shares |
| `positions[cond].yes_cost`, `.no_cost` | Current cost basis |
| `positions[cond].yes_ts`, `.no_ts` | First fill timestamp for each currently held leg |
| `positions[cond].slug`, `.end` | Market metadata retained after universe rotation |
| `merged_sets` | Cumulative merged sets |
| `merged_cost` | Cumulative cost basis removed by merges |
| `_mid_hist` | Mid-history for stability/toxicity gates |
| `_end` | Condition end-date map used by the quote engine |
| `_event_of` | Condition to event key map |
| `_event_realized` | Event-level realized merge/settlement attribution |

`pair_shadow_replay.simulate` returns, among other fields:

- `fills`, `buy_sh`, `buy_cost`;
- `merged`, `merge_pnl`, `merge_cost`;
- `settle_pnl`, `mark_pnl`, `total`, `realized_total`;
- `cash`, `min_cash`, `max_inv`, `max_event_inv`;
- `residual_sh`, `residual_cost`, `resid_yes_sh`, `resid_no_sh`;
- `settled_cost`, `unresolved_cost`, `unknown_cost`;
- `settlement_coverage`, `coverage_by_lag_h`;
- `fresh_book_coverage_min`, `fresh_book_coverage_avg`,
  `fresh_book_coverage_end`;
- `pc_med`, `pc_bins`;
- `event_count`, `event_pnl`;
- `fill_log`, `settle_log`, `settled`.

This kernel is suitable as an execution/accounting primitive. It is not, by
itself, the new strategy simulator because:

- it auto-merges all matched pairs each cycle;
- it has no general event conversion state;
- it stores only current residual shares and cost, not explicit
  paired-open, merged-cumulative, and conversion-basis state;
- its `event_of` map is derived from book slugs, not a validated event catalog;
- it has no city-cap parameter in `simulate`;
- its `cash` is an exposure budget, not a reconciled wallet cash ledger.

### 2.3 Combined quote, allocation, and limit primitives

`combined_shadow.py` exposes useful pure helpers:

- `Q_CFG`, `LOW_CFG`, `YES_CFG`, `COMBINED_CFG`;
- `expand_rows(cfg, quotes, tick)`;
- `merge_rows(rows_by_sleeve, remaining)`;
- `order_rows(rows_by_sleeve, priority=None)`;
- `limit_conditions(rows_by_sleeve, max_quotes)`;
- `quote_combined(books, tok, vol, pys, st, tick, remaining, max_quotes)`;
- `configure_sleeves(...)`;
- `configure_priority(priority)`;
- `configure_queue_mult(value)`;
- `apply_shared_limits(max_exposure, max_event, max_quotes, max_city=None, max_residual=None)`;
- `state_config_snapshot(...)`;
- `ensure_state_config(st, config, state_exists)`;
- `mark_equity_metrics(st, books, pys)`.

Reusable pieces:

- the shared-budget merge logic in `merge_rows`;
- base-before-ladder ordering in `order_rows`;
- unique-condition limiting in `limit_conditions`;
- the quote function as a reference for how event-aware state can be supplied
  through `st`;
- shared exposure/event/city/residual cap primitives in `shadow.py`:
  `cap_rows_by_event`, `cap_rows_by_city`, `cap_rows_by_residual`.

Not reusable as the research engine:

- `combined_shadow.main`, which is a live/paper loop with state files,
  cancellation intervals, signals, and process lifecycle;
- `ensure_state_config` and state-directory logic;
- any code path that writes `data/shadow` or the running v4 state.

The new research code should call pure helpers, not the live loop.

### 2.4 Target evidence and reporting components

`target_pair_selection.py` provides:

- `epoch_iso(value)`;
- `parse_end_from_slug(slug)`;
- `load_universe(paths)`;
- `load_universe_history(path, meta, event_buckets)`;
- `load_activity(patterns)`;
- `build_record(cond, rec, meta, event_counts, winner, event_target_n)`;
- `book_features(book, side, trade_price, trade_ts)`;
- `attach_books(rows, books_path, max_age=300.0, empty_path=None)`;
- `summarize(rows)`, `grouped(rows, key)`, and report helpers.

Its condition record contains:

`cond`, `title`, `event`, `bucket`, `winner`, `first_side`, `first_ts`,
`first_price`, `first_size`, `second_side`, `second_ts`, `second_price`,
`second_size`, `delay_h`, `yes_shares`, `no_shares`, `yes_avg`, `no_avg`,
`pair_cost`, `merged`, `pair_lock`, `residual`, `total`, `both_sides`,
`hours_to_end`, `event_bucket_count`, `target_event_n`, and optional
`first_book`/`second_book` features.

Reusable:

- event and city-date grouping;
- strict prior-book attachment in `attach_books` (it attaches the last book with
  `book_ts < trade_ts`, then rejects stale snapshots);
- book feature definitions such as `mid`, `spread`, `price_minus_mid`, and
  depth;
- date/slug parsing fallbacks.

Not reusable as a state model:

- first BUY is not necessarily the first economic leg when prior inventory or
  conversion exists;
- second opposite BUY is not necessarily completion when a SELL, REDEEM,
  MERGE, or CONVERSION changed inventory first;
- `pair_cost = yes_avg + no_avg` is an all-buy VWAP, not a path-dependent
  matched-pair cost;
- `merged = min(merge_shares, yes_shares, no_shares)` is a window cap, not an
  inventory transition;
- no `SELL`, `REDEEM`, `CONVERSION`, `SPLIT`, or opening-position handling.

`target_activity_econ.py` provides:

- `load_outcomes(settled_path, closed_path)`;
- `empty_activity()`;
- `activity_row_key(row)`;
- `load_window(path, seen=None)`;
- `decompose(activity, outcomes)`;
- `unresolved_event_bounds(activity, outcomes, events)`;
- `group_summary(activity, outcomes, events)`;
- `closed_realized(...)`.

Reusable:

- strict 0/1 outcome normalization with exact closed-price fallback;
- full-row de-duplication across overlapping windows;
- event/city grouping;
- unresolved-event bounds under the one-YES-per-event constraint;
- reporting of coverage and missing buy cost.

Not reusable as a state ledger:

- `load_window` only records `TRADE BUY` and `MERGE`;
- it ignores `SELL`, `REDEEM`, `CONVERSION`, and `SPLIT`;
- it assumes no opening inventory;
- `decompose` computes static pair lock from aggregate VWAPs and merge shares;
- it excludes unresolved conditions from the headline rather than carrying
  censored inventory;
- its “conversion is value-neutral” statement is economically reasonable but
  does not mean conversion can be ignored for inventory-path reconstruction.

`target_pair_attribution.py` provides:

- `load_legs(path, is_open)`;
- `aggregate(records)`;
- `paired_conditions(legs)`;
- `yes_band(px)`;
- `open_tail(path)`.

Reusable:

- share-weighted VWAP aggregation;
- closed/open reconciliation cross-checks;
- identification of clearly non-final marks.

Not reusable:

- it is a snapshot-level attribution, not a time path;
- it cannot identify first-leg entry, opposite-leg completion, merge timing,
  conversion, or residual selection;
- it uses realized P&L fields that mix merge proceeds into leg attribution.

`target_event_logic.py` provides:

- `load_rows(path)`;
- `city_from_event(event)`;
- `first_price_band(price)`;
- `summarize(rows)`;
- `group_summaries(rows, key)`;
- `event_summaries(rows)`;
- `event_concentration(events)`;
- `build_report(rows)`;
- `render_markdown(report)`.

Reusable:

- event-level report shape and concentration sections;
- separation of pair lock, residual, total, merge share, and first-side
  direction;
- explicit interpretation constraints.

Not reusable as a simulator:

- it re-sums the static `target_pair_selection` rows;
- it inherits the static first-leg/completion and conversion blind spots;
- `event_summaries` uses `target_event_n = len(group)`, which is the number of
  target-traded conditions in the sample, not the full event bucket count.

### 2.5 Independent audit and evidence aggregation

`audit_replay.py` is a strong model for independent verification. Relevant
interfaces:

- `load_universe_meta(path)`;
- `load_event_map(path)`;
- `load_book_evidence(...)`;
- `load_mark_books(path, requests)`;
- `rebuild_intraday_equity(...)`;
- `load_print_index(paths, amap)`;
- `validate_settled_winners(...)`;
- `resolution_coverage_errors(...)`;
- `causal_tick_error(...)`;
- `audit_file(...)`.

It independently rebuilds:

- fills and buy cost;
- merge accounting;
- settlement and residual cost;
- cash closure;
- event and total inventory peaks;
- fresh-book equity, max drawdown, and coverage;
- quote-book timestamps and exact bid/ask values;
- tick causality;
- print provenance and wallet-scoped print prices;
- pair-cap violations;
- late-print use;
- settlement timestamps and winner consistency.

`aggregate_replay_evidence.py` provides a useful manifest/aggregation pattern:

- explicit expected window sets;
- per-window field validation;
- realized-versus-total edge definitions;
- input hashes;
- scope aggregation;
- deterministic output schema.

Its fixed `strict_8w`, `strict_oos`, `strict_120h`, `48h`, and `72h` scopes are
old research scopes, not event-level strategy scopes.

`data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`
demonstrates the expected evidence package:

- per-window replay JSON with `effective_config`, `summary`, `fills`,
  `settled`, and `settle_log`;
- `summary.json` with scope and per-window aggregates;
- `audit.json` with independent accounting checks;
- `arrival_audit.json` and `arrival_proof_sensitivity.json`;
- `RUN_MANIFEST.json` and `provenance.json` with hashes;
- `gamma_*` and resolution audits.

That package is reusable as a reporting and audit template. It is not evidence
for the new event-level strategy.

### 2.6 Reusable conversion primitives

`target_conversions.py` documents and decodes the on-chain
`NegRiskCtfCollateralAdapter.convertPositions` call:

- inputs: `marketId`, `indexSet`, `amount`;
- `indexSet` is a bitmask of question indices whose NO tokens are burned;
- the conversion returns `(popcount(indexSet) - 1) * amount` cash and
  `amount` YES in every unselected outcome;
- the decoded cache record contains `ts`, `event`, `tx`, `marketId`,
  `indexSet`, `bits`, `labels`, `questionCount`, `amount`, `popcount`, `cash`,
  and `api_usdc`.

`basket_replay.py` also contains a simplified full-event NO basket conversion
formula:

- `m = min(NO shares across all event buckets)`;
- burn `m` NO in every bucket;
- receive `m * (N - 1)` cash;
- realize `cash - removed cost`.

That is a special case, not a general target conversion model. It is useful as
a conversion accounting test vector, not as the new strategy.

`audit_share_conservation.py` provides the correct conservative treatment of
undecoded conversions:

- `TRADE BUY` adds shares;
- `TRADE SELL` removes shares;
- `SPLIT` adds both legs;
- `MERGE` removes both legs;
- `REDEEM` removes the redeemed leg;
- `CONVERSION` is unresolved unless decoded legs are supplied;
- negative shares are hard violations;
- current positions can be compared with reconstructed positions.

This is the right fail-closed policy. The current `target_activity_econ.py`
does not follow it for conversion inventory.

### 2.7 Test coverage that is directly reusable

| Test file | What it already protects | Use in the new work |
|---|---|---|
| `scripts/test_pair_replay_queue.py` | Queue depth, sweep consumption, shared exposure, event caps, completion timing, batched merge, settlement release, causal tick/volume, arrival filters | Keep as execution-kernel regression |
| `scripts/test_audit_replay.py` | Independent fill/merge/settle/cash/coverage/arrival/quote-book audit | Extend with event-state and conversion audit |
| `scripts/test_combined_shadow.py` | Shared sleeve budget, event/city/residual caps, completion, fill attribution | Keep pure quote/limit regression |
| `scripts/test_pair_maker_backtest.py` | Settlement grace, resolution-time gating, no fills after end | Keep as old diagnostic regression only |
| `scripts/test_fill_model_prints.py` | Source authority, wallet collisions, malformed rows, causal ticks, tombstones | Keep as tape-loader regression |
| `scripts/test_book_tape.py` | Tombstone ordering and sidecar resolution | Keep |
| `scripts/test_share_conservation.py` | Buy/sell/merge/redeem conservation, unresolved conversion, opening position | Extend with decoded conversion and event inventory |
| `scripts/test_target_pair_selection.py` | Static row construction, prior-book attachment, event grouping | Use as fixture baseline, not strategy proof |
| `scripts/test_target_pair_attribution.py` | Static VWAP and pair-lock attribution | Cross-check only |
| `scripts/test_target_activity_econ.py` | Static decomposition, event bounds, outcome fallback, boundary dedupe | Reuse outcome and dedupe tests |
| `scripts/test_target_event_logic.py` | Event reporting and concentration | Reuse report shape |

There is no dedicated test for `target_conversions.py`; that is a material gap.

## 3. Data availability and schema gaps

### 3.1 Activity windows

Observed schema for each JSONL row:

- `proxyWallet`;
- `timestamp`;
- `conditionId`;
- `type`;
- `size`;
- `usdcSize`;
- `transactionHash`;
- `price`;
- `asset`;
- `side`;
- `outcomeIndex`;
- `title`;
- `slug`;
- `icon`;
- `eventSlug`;
- `outcome`;
- `name`, `pseudonym`, `bio`, `profileImage`, `profileImageOptimized`.

Observed coverage:

- 79 JSONL files;
- 545,507 raw rows;
- 531,507 rows after the `target_activity_econ.activity_row_key` de-duplication;
- all rows belong to the same target wallet
  `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`;
- 31,047 distinct `conditionId` values, of which 3,249 are conversion
  pseudo-condition IDs that do not appear in the traded-market condition set;
- 27,798 traded-market condition IDs;
- 6,382 distinct `eventSlug` values.

Observed type counts:

| Type | Rows | Event-level interpretation |
|---|---:|---|
| `TRADE` | 429,498 | `BUY` or `SELL`; `outcome` identifies YES/NO |
| `MERGE` | 83,531 | Binary condition merge; removes one YES and one NO set |
| `CONVERSION` | 19,885 | Event-level neg-risk conversion; no index set in the API row |
| `REDEEM` | 12,466 | Removes the redeemed leg; payout is not reliably `usdcSize` |
| `MAKER_REBATE` | 64 | Cash-only |
| `TAKER_REBATE` | 60 | Cash-only |
| `REWARD` | 3 | Cash-only |
| `SPLIT` | 0 observed | Schema supported by `audit_share_conservation.py`, absent here |
| `DEPOSIT` / `WITHDRAWAL` | 0 observed | No full cash-ledger reconciliation |

The windows are **sampled and overlapping**, not a continuous wallet history:

- activity is observed on 102 distinct UTC dates between 2026-05 and
  2026-10;
- many days are absent;
- 24h files overlap at 12:00Z boundaries;
- several 4h/3h files overlap;
- adjacent files repeat boundary rows;
- the 9w target study uses nine 24h files and 2,719 resolved condition rows
  across 515 events, but does not have an opening inventory snapshot for the
  first window.

The target's current regime is buy/merge/conversion/redeem, not sell-based.
`data/research/end_horizon/target_activity_regime_2026-10-28/summary.json`
reports that after 2026-08-05 the target made 366,673 BUY trades and zero SELL
trades across the sampled windows, with 83,438 merges, 19,420 conversions, and
10,129 redeems. That supports omitting a systematic sell sleeve for a current
regime model, but historical window reconciliation still needs SELL support.

### 3.2 Target event catalog

`data/target_events/*.json` contains:

- `slug`;
- `title`;
- `negRiskMarketID`;
- `endDate`;
- `markets[]` with `idx`, `title`, and `conditionId`.

Observed coverage:

- 186 event files;
- 182 overlap the activity event set;
- all 186 cached events currently have 11 markets;
- only 90 have a `negRiskMarketID` field;
- cached dates are concentrated around 2026-10-12, 10-13, 10-14, 10-15,
  10-23, and 10-24;
- the 9w study spans 2026-10-13 through 2026-10-24 and contains 515 events, so
  this cache is not a complete catalog for the study.

`data/tape/universe_hist.jsonl` contains append-only snapshots with:

- snapshot `ts`;
- `event`;
- `bucket`;
- `slug`;
- `conditionId`;
- `yes` token;
- `no` token;
- `vol24`;
- `end`;
- optional `tick`;
- optional `accepting`/`seen`.

Observed coverage:

- 1,519 snapshots;
- 14,356 conditions;
- 1,849 event keys;
- event sizes range from 1 to 31, with 828 events of size 11;
- only 3,752 of the 27,798 traded-market activity conditions appear in
  `universe_hist`;
- 24,046 traded-market activity conditions are absent;
- 3,249 conversion pseudo-conditions are absent by construction;
- event sizes in the snapshots are not proof of complete event membership.

Consequence: for most activity events, the repository cannot currently prove:

- the complete bucket set;
- the bucket index used by conversion;
- the one-YES-per-event exclusivity set;
- the full event payoff vector for residual risk;
- whether an event is a neg-risk event with conversion enabled.

### 3.3 Conversion data

Activity conversion rows expose only:

- event slug;
- event-level pseudo `conditionId`;
- amount in `size`;
- `usdcSize`;
- transaction hash;
- timestamp.

They do not expose:

- `negRiskMarketID`;
- `indexSet`;
- selected bucket labels;
- selected question indices;
- amount per selected NO;
- post-conversion YES inventory.

The decoded cache `data/target_conversions.json` currently contains:

- 373 decoded conversion rows;
- 90 events;
- timestamp range 2026-10-12 16:36:47Z through 2026-10-13 11:31:20Z;
- 354 rows with popcount 2, 18 with popcount 3, and 1 with popcount 4.

Against the full activity set:

- 19,885 conversion rows;
- 3,249 conversion events;
- 19,512 conversion rows remain undecoded;
- 3,159 conversion events remain undecoded.

The 9w study is especially exposed:

- 3,867 conversion rows occur in the approximate 9w period;
- 4,280 conversion rows map to the 9w event set;
- 499 of 515 9w events contain at least one conversion row;
- 2,664 of 2,719 9w target rows belong to events with conversion activity;
- the decoded cache has no 9w conversion coverage because it stops on
  2026-10-13.

Consequence: the current 9w static pair-lock/residual metrics cannot be treated
as a conversion-aware inventory reconstruction. Conversion is value-neutral in
event payoff, but it changes per-condition YES/NO shares and therefore changes:

- which leg is first;
- which shares are matched;
- which residual vector remains;
- pair cost attribution by condition;
- event-level residual scenarios.

### 3.4 Books

Observed book schema:

- `ts`;
- `cond`;
- `slug`;
- `yes_bid`, `yes_ask`, `no_bid`, `no_ask`;
- `yes_bid_sz`, `no_bid_sz`, `yes_ask_sz`, `no_ask_sz`;
- optional `tick`.

Observed coverage:

- approximately 8.1M numeric rows;
- 12,175 distinct conditions;
- 2026-10-13 14:08:05Z through 2026-10-31 16:40:17Z;
- approximately 381k tombstone rows in `books_empty.jsonl`;
- tick present in approximately 8.07M rows.

Gaps:

- top-of-book only, no full depth ladder;
- no exchange sequence number;
- no book `ingest_ts`;
- no guarantee that each condition is sampled every cycle;
- no direct proof that the snapshot was available to a decision-maker at
  `ts`;
- no quote-level order ID or queue position.

The `books_empty.jsonl` sidecar is essential. A tombstone must clear the prior
quote; otherwise stale books can be reused across gaps.

### 3.5 Prints and arrival proof

`gt.jsonl` schema:

- `ts`, `cond`, `price`, `size`, `side`, `asset`, `wallet`, `bucket`,
  `event`;
- optional `ingest_ts`.

`trades.jsonl` schema:

- `ts`, `cond`, `price`, `size`, `side`, `asset`, `wallet`, `bucket`;
- optional `ingest_ts`;
- no `event` field.

Observed current-tape coverage:

- `gt.jsonl`: approximately 1.10M rows, 14,156 conditions, 393k rows with
  `ingest_ts`;
- `trades.jsonl`: approximately 198.6k rows, 10,194 conditions, 74.7k rows
  with `ingest_ts`;
- timestamps span 2026-10-13 through 2026-10-31.

The frozen historical tape used by the authoritative replay is older and
smaller: its manifest reports 662,480 `gt.jsonl` rows and 115,393
`trades.jsonl` rows. Its `arrival_audit.json` records:

- 32,082 inferred late keys;
- 0 exact late keys;
- 0 exact ingest keys;
- 4,515 maker fills and 802 unique fill sweeps in the audited replay;
- 0 fill violations.

`arrival_proof_sensitivity.json` shows why this matters: in one window, the
paper-arrival-filtered replay had 130 fills, while the stricter
`require_arrival_proof` mode had 24 fills. Unknown historical arrival is not
proof.

Known frozen-tape limitation: the Toronto 17°C market on 2026-10-14 was
truncated by an old 500-row sweeper limit. The frozen tape has 549 rows; a
later pagination check found 707 unique trades, missing 158, of which 112 fall
inside the frozen timestamp range. The audited 37-window set had no fill in
that condition, but the tape is not an unconditional full-market print record.

### 3.6 Universe, asset map, and metadata

`data/tape/asset_index.sqlite` has:

`tokens(token TEXT PRIMARY KEY, cond TEXT NOT NULL, leg TEXT NOT NULL)`

It maps token to condition and YES/NO, but does not carry event ID, question
index, market family, resolution time, or conversion index.

`universe.json` and `universe_old.json` are small current/old snapshots; they
are not historical event catalogs. `universe_hist.jsonl` is the historical
snapshot series.

### 3.7 Settlement and resolution

`data/settled_cache.json` contains 20,746 condition winners in the form
`{conditionId: {yes: bool, no: bool}}`. It contains winners, not resolution
timestamps.

`data/research/end_horizon/resolution_times_2026-10-26.json` contains 5,749
resolution times sourced from Gamma `closedTime`. It is not complete for every
traded condition.

The final audit package reports 8,408 settled conditions with matching Gamma
winner, cache winner, resolution time, frozen universe end date, and replay
settlement. That is strong evidence for the audited old replay set, not for the
full target activity sample.

Rules that must remain:

- a missing winner is unresolved, not a zero payout;
- a missing resolution time is unresolved for a causal cutoff;
- endDate plus settlement grace is only a fallback;
- a winner may only be booked after the resolution time is known;
- a stale mark is a diagnostic, not headline P&L;
- unknown cost remains visible.

### 3.8 `data/research/end_horizon` artifacts

The useful schema patterns are:

- per-window replay JSON: `name`, `start`, `end`, `effective_config`,
  `summary`, `fills`, `settled`, `settle_log`, `config`;
- aggregate `summary.json`: scope aggregates plus `per_window`, with
  `realized_total`, `mark_pnl`, `total`, `settlement_coverage`, `maxdd`,
  `max_inv`, `max_event_inv`, and edge definitions;
- `audit.json`: independent accounting and provenance checks;
- `arrival_audit.json`: arrival method, late-key counts, fill counts,
  coverage ranges, and audit results;
- `arrival_proof_sensitivity.json`: side-by-side paper-filter versus
  require-proof results;
- `RUN_MANIFEST.json` and `provenance.json`: hashes and frozen-input identity;
- `resolution_audit*.json` and `gamma_*.json`: winner/time coverage.

The old scopes and results are not reusable as strategy selection:

- strict 8w, strict OOS, strict 120h, 48h, and 72h are fixed calendar/window
  studies;
- q and low sleeve price bands are old policy parameters;
- clean-six and b15–b23 are selected historical windows;
- the target-like pair-engine result in
  `data/research/end_horizon/target_pair_engine_2026-10-28/README.md` was
  explicitly rejected;
- the old `merged_pct` metric counts only paired conditions with positive merge
  shares, not merged shares divided by all buys;
- `merge/buy` and pair completion are not risk metrics by themselves.

### 3.9 Minimum data eligibility for an event-level primary sample

An event should enter the primary sample only if all of the following are
known:

- complete bucket set and one-YES-per-event structure;
- event start/end and resolution time;
- full conversion decode for every conversion row affecting the event;
- opening inventory or a proven empty-state start;
- at least one first-leg decision-time book snapshot;
- arrival proof for every fill used in the primary estimate;
- a definite winner and a settlement timestamp for residual settlement;
- fresh mark data for every open residual carried into the cutoff;
- an event-level cost and exposure reconstruction that passes conservation.

If any requirement is missing, the event should be:

- excluded from the primary estimate; or
- reported only in a separately labeled partial/bounded analysis.

It should not be silently included with zero conversion, zero opening inventory,
or zero arrival delay.

## 4. Inventory-state representation

### 4.1 Required state scopes

The new backtest needs at least four state scopes:

1. **Market-condition state** for YES/NO shares and cost basis.
2. **City-date event state** for bucket set, event payoff vector, event
   exposure, and conversion.
3. **Portfolio state** for cash/capital, total exposure, city exposure, and
   simultaneous inventory.
4. **Action/decision state** for quote intervals, fills, cancellations, and
   arrival proof.

Do not collapse all four into a flat condition row.

### 4.2 Condition state

For each condition `c` in event `E`, track:

| Field | Meaning |
|---|---|
| `yes_shares` | Current YES shares |
| `no_shares` | Current NO shares |
| `yes_cost` | Cost basis of current YES shares |
| `no_cost` | Cost basis of current NO shares |
| `first_leg_side` | First economic leg, if any |
| `first_fill_ts` | First fill timestamp |
| `last_fill_ts` | Most recent fill timestamp |
| `paired_open_shares` | `min(yes_shares, no_shares)` currently paired but not merged |
| `merged_shares_cumulative` | Cumulative shares removed by merges |
| `converted_no_out` | Cumulative NO shares removed by conversion |
| `converted_yes_in` | Cumulative YES shares created by conversion |
| `residual_yes_shares` | `max(yes_shares - no_shares, 0)` |
| `residual_no_shares` | `max(no_shares - yes_shares, 0)` |
| `residual_yes_cost` | Cost basis of residual YES |
| `residual_no_cost` | Cost basis of residual NO |
| `pair_cost_matched` | Matched YES VWAP plus matched NO VWAP |
| `pair_lock_realized` | Cumulative realized pair lock on merged shares |
| `pair_lock_open` | Marked but unmerged pair lock |
| `conversion_basis_pool` | Basis carried through conversion, if any |
| `data_quality` | Full/partial/unknown event metadata |

Required invariants:

- `yes_shares >= 0` and `no_shares >= 0` unless a separately modeled short
  mechanism exists (none does here);
- `paired_open_shares + residual_yes_shares = yes_shares`;
- `paired_open_shares + residual_no_shares = no_shares`;
- `merged_shares_cumulative` never exceeds cumulative matched shares;
- cost removed by merge, sell, redeem, or conversion is removed
  proportionally from the relevant leg unless lot-level basis is used;
- no merge, sell, redeem, or conversion may drive a leg negative;
- `pair_lock_realized` is recognized at merge, not again at settlement;
- conversion must not create or destroy total event value.

### 4.3 Matched, paired, and merged are different states

Use these terms consistently:

- **first leg**: the first economic purchase of YES or NO;
- **opposite leg**: a purchase that reduces the unmatched first-leg exposure;
- **paired-open**: `min(yes_shares, no_shares)` where both legs are held but
  the pair has not been merged;
- **merged**: the pair has been converted to cash through a binary MERGE;
- **residual**: shares left after the matched portion is removed;
- **converted**: NO shares transformed into cash plus YES inventory through an
  event-level conversion.

A condition can be:

- first-leg-only;
- paired-open;
- merged with residual;
- fully merged;
- converted and re-paired;
- settled;
- unresolved/censored.

The current engine mostly collapses paired-open into merged because it calls
`merge_all_pairs()` every cycle. The new strategy needs explicit merge policy
and state because merge timing is part of capital recycling.

### 4.4 Pair cost

For a condition with both legs:

`pair_cost = yes_cost / yes_shares + no_cost / no_shares`

The share-weighted matched pair cost over conditions is:

`sum(matched_shares * pair_cost) / sum(matched_shares)`

Do not use a single all-buy VWAP when:

- one leg has more shares than the other;
- shares were bought at different times;
- a prior merge removed part of the inventory;
- a conversion changed the NO or YES vector;
- the pair is partially filled.

Prefer lot-level matching so each matched share carries its own pair cost. If
average cost is used, state the matching convention (FIFO, LIFO, or
proportional) and test it.

Pair lock on a matched block is:

`pair_lock = matched_shares * (1 - pair_cost)`

If `pair_cost > 1`, the pair locks a loss. That must remain visible; do not
hide it inside a “completion rate” or a condition count.

### 4.5 Cash and capital

Separate three concepts:

1. **Actual cash** — observed wallet cash, including deposits, withdrawals,
   fees, rebates, rewards, and redemptions. The repository does not have a
   complete reconciled cash ledger.
2. **Research cash account** — a backtest accounting account initialized with
   a chosen capital budget. `pair_shadow_replay` uses `cash = exposure` and
   subtracts purchases. This is a budget account, not a wallet balance.
3. **Capital committed** — current inventory cost plus resting quote notional.

Recommended portfolio fields:

- `cash_budget`;
- `cash_available`;
- `cash_realized_from_merges`;
- `cash_realized_from_conversions`;
- `cash_realized_from_redeems`;
- `cash_realized_from_sells`;
- `fees_paid`;
- `rebates_received`;
- `inventory_cost`;
- `paired_open_cost`;
- `residual_cost`;
- `resting_quote_notional`;
- `capital_committed`;
- `peak_capital_committed`;
- `min_cash_available`.

The old replay’s ending-cash non-negativity check is useful, but it must not be
interpreted as actual account solvency. A research account can be fully
invested while still showing positive budget cash; a real account can have
withdrawals or financing that the activity windows do not expose.

### 4.6 Event state and one-YES payoff

For event `E` with bucket set `B`, maintain a vector for every bucket:

- `yes_shares[b]`;
- `no_shares[b]`;
- `residual_yes[b]`;
- `residual_no[b]`.

Because exactly one bucket wins YES and every other bucket wins NO, the event
payoff if bucket `i` wins is:

`payoff_i = residual_yes[i] + sum(residual_no[j] for j != i)`

The event’s residual P&L for winner `i` is:

`residual_pnl_i = payoff_i - residual_cost`

This is the correct event-level tail object. It is not a condition-level
average and it is not a single directional bet.

Also track:

- `event_cost = sum(yes_cost + no_cost)`;
- `event_paired_open_cost`;
- `event_residual_cost`;
- `event_gross_shares`;
- `event_net_yes_vector`;
- `event_worst_payoff = min(payoff_i)`;
- `event_best_payoff = max(payoff_i)`;
- `event_worst_loss = max(-payoff_i)`;
- `event_tail_span = best_payoff - worst_payoff`;
- `event_bucket_count`;
- `event_catalog_status` (full/partial/unknown).

A partial event catalog cannot produce a valid event payoff vector. If only
some buckets are known, the “worst case” is not the true worst case and must be
labeled as a partial bound.

### 4.7 City exposure

Use `city` from the event slug or validated event metadata, not from the
condition title alone.

Track:

- `city_event_count`;
- `city_cost`;
- `city_residual_cost`;
- `city_worst_case_loss`;
- `city_realized_pnl`;
- `city_max_simultaneous_events`;
- `city_peak_capital`.

City exposure is not merely a duplicate of event exposure. Multiple events for
the same city on different dates can share weather information, model error,
and liquidity shocks. Report city-cluster and event-cluster results.

### 4.8 Conversion state

A conversion is an event-level transformation, not a condition-level merge.

For selected set `S` with `k = |S|` and amount `a`:

- burn `a` NO shares in every bucket in `S`;
- receive `(k - 1) * a` cash;
- receive `a` YES shares in every bucket not in `S`.

State updates:

- `no_shares[b] -= a` for `b in S`;
- `cash += (k - 1) * a`;
- `yes_shares[b] += a` for `b not in S`;
- record `conversion_id`, `index_set`, `selected_buckets`, `amount`,
  `cash`, `conversion_ts`, and `basis_policy`.

Value-neutral identity for each possible winner `i`:

`before_payoff_i = after_payoff_i`

The conversion should therefore contribute **zero realized P&L** if applied
correctly. Its importance is inventory reshaping, not immediate profit.

Basis handling must be explicit. Recommended policy:

- maintain a conversion basis pool;
- remove the cost basis of the selected NO shares;
- add the cash component to the cash ledger;
- assign the remaining basis to the newly created YES shares using a documented
  rule;
- test that total basis plus cash is conserved;
- if the basis rule cannot be justified from data, exclude converted YES from
  pair-cost claims and report conversion only as a share-vector transformation.

Do not treat the API `conditionId` on a conversion row as a traded market
condition. It is an event-level pseudo ID.

## 5. Decision-time causality and arrival proof

### 5.1 Define the clock explicitly

Every record used by the new backtest should carry:

- `event_ts` — when the market event occurred;
- `available_ts` — the earliest time the record was knowable to the
  decision-maker;
- `decision_ts` — the time of the strategy decision;
- `fill_ts` — the time the fill is booked;
- `settle_ts` — the time the settlement is booked.

The causal rule is:

`record.available_ts <= decision_ts` for decisions, and
`record.available_ts <= fill_ts` for fills.

When exact availability is unknown, do not invent it. Use the conservative
proof hierarchy below and label the record.

### 5.2 Books

The existing `target_pair_selection.attach_books` correctly uses the last book
with `book_ts < trade_ts` and rejects stale books. That is the right pattern
for descriptive target features.

For the new simulator:

- use a book only if `book_ts < decision_ts` (or `<=` only when the cycle
  boundary and snapshot time are explicitly defined);
- enforce `book_age <= book_age_limit`;
- apply tombstones before deciding;
- do not use a book from a later timestamp in the same cycle;
- record the exact quote book row and its age in every fill;
- do not infer full depth from top-of-book size.

`pair_shadow_replay.simulate` already loads books up to cycle start and checks
`quote_book_ts <= cycle_ts` and quote age in the audit. It is a reasonable
starting point, but its book availability is a tape-time assumption, not exact
exchange proof.

### 5.3 Universe volume and tick

Do not use `load_meta` final `vol`/`tick` values for historical decisions.
Use:

- `load_vol_history` plus `vol_at(hist, cond, cycle_ts)`;
- `load_tick_history` plus `tick_at(hist, cond, cycle_ts)`.

The existing replay records `vol24_lookup='causal_universe_hist_at_cycle'`,
`tick_lookup='causal_universe_hist_at_cycle'`, and
`future_tick_used=False`. Preserve that provenance.

Unknown historical volume is `0` for gating, not the final observed volume.
Unknown historical tick falls back to `0.001` only as a documented fallback.

### 5.4 Prints and arrival

A print’s `ts` is the market trade time. It is not necessarily the time the
paper desk could observe it.

Use the following proof hierarchy:

1. **Exact `ingest_ts`** — strongest evidence; the row was collected at a known
   time.
2. **Real-time `trades.jsonl` match** — evidence that the key was observed in
   the real-time feed; older rows may lack `ingest_ts` but still count.
3. **`gt.jsonl` contiguous per-condition fetch block** — the block’s maximum
   timestamp is a lower bound on fetch completion; if the block max is more
   than the late cutoff after a trade, the trade was provably invisible to a
   paper desk with that cutoff.
4. **Unknown** — no arrival proof.

`pair_shadow_replay.load_prints` implements:

- `paper_arrival_filter`;
- `require_arrival_proof`;
- `realtime_print_keys`;
- `exact_late_print_keys`;
- `late_gt_print_keys`.

The new ledger should add explicit fields:

- `arrival_source`;
- `arrival_ts`;
- `arrival_delay`;
- `paper_visible`;
- `proof_status`.

Important limitation: the current replay filters late prints but still matches
them against quote intervals at `print_ts`. For exact causality, process the
print at `arrival_ts` and require the quote interval to be active then. If the
exact arrival is unknown, use the conservative proof subset for the primary
estimate and keep the filtered result as an upper bound.

### 5.5 Resolution

Use `resolution_times` as the causal resolution clock:

- a winner may be booked only if `resolution_ts <= settle_ts`;
- a missing resolution timestamp is unresolved;
- `endDate + settle_grace` is only a fallback;
- do not use the final `settled_cache` without a cutoff;
- do not treat `curPrice` near 0/1 as final;
- do not settle a losing leg as zero unless the winner is definite.

`pair_shadow_replay.settled_at_cutoff`,
`settlement_lookahead_error`, `gate_settlement_coverage`, and
`coverage_lag_sensitivity` are reusable.

### 5.6 Target activity causality

Activity rows are fills, not decisions. A target trade at `t` tells us that an
action occurred, but not:

- when the target placed the quote;
- whether it was maker or taker;
- whether the quote was resting before `t`;
- what inventory the target held immediately before `t`;
- what the target knew about the book at `t`.

For descriptive feature extraction:

- use the last book with `book_ts < trade_ts`;
- use the last universe snapshot with `snapshot_ts < trade_ts`;
- never use the event’s final bucket count or final outcome as a feature;
- never use a resolution after the trade to label the trade as successful.

For policy inference:

- reconstruct state before the trade;
- label the action at `trade_ts`;
- treat the trade as an observed action, not as proof of the target’s
  decision rule;
- separate “what the target did” from “what a causal policy would have done.”

### 5.7 Minimum causality audit

Every primary backtest payload should fail closed unless:

- every fill has a quote interval and quote book;
- every maker fill has print provenance;
- every print has an arrival proof classification;
- no fill uses a book after its cycle;
- no fill uses a future universe tick;
- no settlement uses a future winner;
- no mark uses a future book;
- no target feature uses a post-trade book or post-trade event count;
- no conversion uses an index set not available by the conversion timestamp.

## 6. Lifecycle modeling

### 6.1 Required state transitions

| Stage | Preconditions | State change | Accounting | Evidence |
|---|---|---|---|---|
| First-leg entry | No held leg or deliberate continuation | Add YES or NO shares and cost; set `first_leg_side` and `first_fill_ts` | Cash decreases; residual increases | Quote/fill or target activity row |
| Opposite-leg completion | Opposite exposure exists | Add opposite shares and cost; compute matched shares | Cash decreases; paired-open increases; residual decreases | Maker fill, taker completion, or conversion |
| Partial completion | Opposite exposure remains | Add only the filled size | Pair cost on the matched block only | Partial fill / book depth |
| Merge | `yes_shares > 0` and `no_shares > 0` | Remove `m = min(yes,no)` from both; increase merged cumulative | Cash += `m`; realize pair lock; relieve matched cost | MERGE row or explicit merge action |
| Conversion | Event index set and selected NO shares known | Burn selected NO; add cash; add YES to unselected buckets | No realized P&L if value-neutral; update basis pool | Decoded on-chain conversion |
| Residual settlement | Definite winner and resolution time | Remove residual shares; add payout | Realize residual P&L | Resolution cache plus timestamp |
| Sell exit | Sellable shares and price | Remove shares; add cash | Realize P&L versus basis | TRADE SELL (historical support) |
| Split | Collateral split | Add YES and NO shares | Cash/collateral treatment must be explicit | SPLIT row (none observed) |
| Cancel/replace | Active quote | Close interval; create new interval | No P&L; queue state resets or persists per policy | Quote interval ledger |

### 6.2 Order of operations

Use the existing paper/live order as a reference:

1. apply books known at the cycle boundary;
2. settle due positions that are knowable at the boundary;
3. complete one-sided positions if the strategy uses active taker completion;
4. merge complete pairs;
5. generate and cap quotes using current inventory and exposure;
6. mount quote intervals;
7. process prints in the interval;
8. merge pairs created by those prints;
9. mark the portfolio;
10. advance the cycle.

The exact order matters. The current `pair_shadow_replay` documents and tests
the “completion before same-cycle maker fills” and “batched merge after prints”
semantics. Preserve those semantics unless a new strategy explicitly changes
them.

### 6.3 First-leg entry

A first leg can be:

- a passive maker fill on YES;
- a passive maker fill on NO;
- a taker buy on either side;
- a converted YES position from an earlier NO inventory.

Record the channel:

- `maker_direct`;
- `maker_complement`;
- `taker_completion`;
- `conversion`;
- `sell`.

The first leg is not a directional bet by definition. Its economic meaning
depends on:

- whether opposite inventory exists;
- whether the event bucket set is known;
- whether the pair cost is below or above 1;
- whether the residual is intentionally carried or accidentally left.

### 6.4 Opposite-leg completion

Support three distinct completion channels:

1. **Passive maker completion** — the quote engine rests the opposite leg,
   often at the highest price that still locks the pair edge
   (`hedge_yes`, `pair_complete_at_cap`, `pair_complete_cap_fraction`).
2. **Active taker completion** — `pair_shadow_replay.simulate` with
   `complete_naked=True` takes the opposite ask, capped by ask depth,
   exposure, event cap, and condition cap.
3. **Conversion completion** — a conversion changes the event vector and may
   create YES inventory that pairs with existing NO inventory in unselected
   buckets.

Do not merge these into a single “completion” metric. Report:

- completion channel;
- completion price;
- completion delay;
- partial versus full;
- pair cost before and after;
- whether completion reduced or increased residual.

### 6.5 Merge

Binary merge is:

`m = min(yes_shares, no_shares)`

`cash += m`

`cost_removed = m * (yes_avg + no_avg)`

`pair_lock = m - cost_removed`

After merge:

- `yes_shares -= m`;
- `no_shares -= m`;
- `yes_cost -= m * yes_avg`;
- `no_cost -= m * no_avg`;
- `merged_shares_cumulative += m`;
- `paired_open_shares = min(remaining yes, remaining no)`.

If the strategy chooses not to merge, keep the pair as `paired-open`. Marking a
mergeable pair at $1 is economically reasonable, but it is not the same as
realized cash and must be labeled.

Do not double count:

- pair lock at merge;
- pair mark before merge;
- residual settlement after merge.

### 6.6 Conversion

Apply conversion atomically only when the index set and selected bucket mapping
are known.

For selected set `S` and amount `a`:

- burn `a` NO from every selected bucket;
- add `(k - 1) * a` cash;
- add `a` YES to every unselected bucket;
- preserve total event value;
- preserve a documented basis pool;
- record the conversion in the event ledger.

If the index set is unknown:

- do not guess selected buckets from the event slug;
- do not treat the conversion as a zero-size event;
- mark the event `conversion_unresolved`;
- exclude it from primary pair-cost/residual claims or present only a bound.

### 6.7 Residual settlement

At resolution:

- require a definite two-sided winner;
- require a causal resolution time;
- compute payout from current residual YES/NO shares;
- remove all residual shares;
- add payout to cash;
- realize residual P&L;
- record winner and resolution source.

If no definite winner exists by the cutoff:

- do not settle;
- mark only with a fresh book if available;
- otherwise keep unresolved cost visible;
- do not set payout to zero.

For an event-level strategy, settlement must be applied to the whole event
vector, not condition-by-condition in isolation. The one-YES constraint is the
source of the event payoff and tail.

### 6.8 Sell, flatten, and split

The target stopped systematic SELL activity after 2026-08-05, but historical
activity windows contain SELL rows. Support SELL in the ledger for
reconciliation, but do not infer a new sell sleeve from old selected windows.

`SPLIT` is supported by the conservation auditor but absent from the current
activity windows. If encountered, require explicit collateral accounting.

Flattening is a separate exit policy. It should be modeled as a sell or
settlement-like action with a separate cause, not hidden inside merge.

## 7. Measurement design

### 7.1 Pair completion

Report at least four different measures:

1. **Condition completion rate**:
   `conditions with an opposite-leg fill / conditions with a first-leg fill`.
2. **Share-weighted completion rate**:
   `matched shares / first-leg shares`.
3. **Event completion rate**:
   `events with at least one completed pair / events with at least one first
   leg`.
4. **Event share-weighted completion**:
   `completed shares in event / first-leg shares in event`.

Also report censoring:

- uncompleted at cutoff;
- unresolved at cutoff;
- never observed because the event was outside tape coverage;
- excluded for missing metadata or conversion proof.

Do not drop uncompleted conditions from the denominator.

### 7.2 Pair cost

Report:

- share-weighted matched pair cost;
- median and interquartile range;
- distribution by first side;
- distribution by completion channel;
- distribution by delay;
- distribution by time to event end;
- distribution by event/city;
- share of matched pairs with pair cost above 1;
- pair lock realized and pair lock marked separately.

Do not collapse pair cost into a single “median” if the strategy changes cost
by first side, delay, or event structure.

### 7.3 Delay and censoring

Measure:

- decision to first fill;
- first fill to opposite fill;
- first fill to merge;
- opposite fill to merge;
- decision to cancel/replace;
- first fill to residual settlement;
- event end to settlement.

Use survival analysis or fixed-horizon completion rates with explicit
right-censoring. Do not compute only the mean delay over completed pairs; that
conditions on success.

### 7.4 Merge/buy and merge/paired

Report separately:

- `merged_shares / buy_shares`;
- `merged_shares / paired_shares`;
- `merge_cash / buy_cost`;
- `merge_cash / paired_cost`;
- number of paired-open positions left unmerged;
- number of pairs merged immediately versus later;
- capital released by merge.

The old `merged_pct` field counts only paired conditions with positive merge
shares. It is not a share conversion metric. The current event report’s
`merge_share = merged / all shares` is a better diagnostic, but still not a
risk measure.

### 7.5 Residual risk

Report:

- residual YES/NO shares and cost by condition, event, and city;
- residual cost as a fraction of event cost and portfolio cost;
- residual vector `residual_yes[b]`, `residual_no[b]`;
- event payoff vector `payoff_i` for every bucket `i`;
- `worst_payoff`, `best_payoff`, `worst_loss`, and `tail_span`;
- event-level p05 and minimum P&L;
- concentration by event and city;
- residual markout at fixed horizons;
- residual settlement coverage.

Do not infer residual quality from the average settlement outcome alone. The
event payoff vector is the primary risk object.

### 7.6 Markout

Mark at fixed horizons after first fill, completion, merge, and conversion:

- 5m, 30m, 1h, 3h, 6h, 12h, 24h, event end, and settlement.

For each horizon, use:

- latest fresh book with `book_ts <= mark_ts`;
- bid-side conservative value for a potential exit;
- mid value as a diagnostic;
- pair value at $1 only if mergeable;
- stale/unknown book flags.

Report:

- first-leg markout;
- residual markout;
- pair-lock markout;
- conversion markout;
- mark coverage and stale/unknown cost.

Do not include stale marks in the headline total.

### 7.7 Coverage

Report all denominators:

- event catalog coverage: full / partial / unknown;
- bucket-set coverage;
- conversion decode coverage;
- book coverage by condition-time;
- print provenance coverage;
- arrival proof coverage;
- resolution-time coverage;
- settlement winner coverage;
- opening-inventory coverage;
- cash reconciliation coverage.

A strategy result with low coverage is a lower-confidence descriptive estimate,
not an executable result.

### 7.8 Capital turnover

Use capital measures that are not confused with cash:

- `total_buy_notional`;
- `average_inventory_cost`;
- `peak_inventory_cost`;
- `capital_days = integral inventory_cost dt`;
- `turnover = total_buy_notional / average_inventory_cost`;
- `merge_cash / average_inventory_cost`;
- `realized_total / average_inventory_cost`;
- `median capital holding time`;
- `max simultaneous events`;
- `max simultaneous city exposure`.

Do not use `exposure` as the denominator for ROI unless the strategy is
actually constrained by that exposure. Report both budget-based and
inventory-based returns.

### 7.9 Event-level tail

The event-level tail object should be built from the event payoff vector, not
from a condition-level P&L distribution.

For each event:

- list all possible winners;
- compute `payoff_i`;
- compute `residual_pnl_i = payoff_i - residual_cost`;
- record `worst_payoff`, `best_payoff`, `worst_loss`, and `tail_span`;
- record the actual winner and realized residual P&L;
- record whether the event was fully covered.

Aggregate:

- event P&L distribution;
- event p05 and minimum;
- event top-1/top-5/top-10 concentration;
- city-cluster concentration;
- event-cluster bootstrap;
- city-cluster bootstrap as a robustness check.

Do not bootstrap conditions as if they were independent events.

### 7.10 P&L decomposition

Use a decomposition that cannot double count:

`total = pair_lock_realized + residual_yes_realized + residual_no_realized +
conversion_pnl + fee_rebate_cash + fresh_mark_pnl`

Where:

- `conversion_pnl` should be zero under correct value-neutral conversion;
- `pair_lock_realized` is recognized at merge;
- residual realized is recognized at settlement or sell;
- fresh marks are separate from realized cash;
- stale marks and unknown costs are diagnostic, not headline;
- fees/rebates are separate from trading edge.

Also report:

- `realized_total`;
- `total_with_fresh_marks`;
- `unresolved_cost`;
- `stale_mark_cost`;
- `unknown_cost`;
- `settlement_coverage`.

## 8. Recommended minimal implementation path

### Phase 0: freeze and inventory

- Record SHA-256 hashes of every input:
  - activity windows;
  - target open/closed snapshots;
  - target event metadata;
  - target conversions;
  - books/prints/trades;
  - universe history;
  - settled cache;
  - resolution times.
- Record row counts, timestamp ranges, and missing-field counts.
- Do not modify production code or v4 state.

### Phase 1: event catalog and data-quality gate

Build a research-only event catalog with:

- event ID;
- city;
- market family;
- event start/end;
- full bucket list;
- bucket index and label;
- condition ID;
- neg-risk market ID;
- resolution time;
- conversion capability;
- catalog status: full/partial/unknown.

For each event, classify:

- `full` — complete bucket list and conversion mapping;
- `partial` — known bucket subset or missing conversion decode;
- `unknown` — no reliable event structure.

Primary analysis uses only `full` events. Partial events may be reported only as
bounds or descriptive cases.

### Phase 2: activity ledger and event state

Build a canonical event ledger from:

- `TRADE`;
- `MERGE`;
- `REDEEM`;
- decoded `CONVERSION`;
- optional `SPLIT`;
- cash-only rebates/rewards.

Apply the state rules in Section 4. Fail closed on:

- negative shares;
- unknown conversion index sets;
- missing event metadata;
- missing opening inventory;
- duplicate rows that cannot be distinguished;
- unsupported activity types.

Use `audit_share_conservation.py` as the independent share-conservation
pattern.

### Phase 3: event-aware execution adapter

Do not modify `pair_shadow_replay.py` or `combined_shadow.py` in place.

Create a research-only event-aware simulator/adapter that:

- reuses `psr.load_*`, `book_tape`, `fill_model`, `shadow.collapse_prints`,
  `shadow.sweep_reach`, `shadow.make_quotes`, and the cap helpers;
- supplies an event-aware `st` to the quote function;
- supports passive maker completion and active taker completion;
- supports explicit merge timing;
- supports decoded event conversion;
- supports residual settlement and markout;
- records quote intervals, fills, decisions, and arrival proof;
- never writes to `data/shadow` or production state.

If the existing `psr.simulate` cannot expose merge/conversion hooks cleanly,
copy the cycle loop into the new research-only module rather than modifying the
shared production engine. The independent audit must not call the new
simulator’s accounting functions.

### Phase 4: reporting and audit

Produce:

- event-level state ledger;
- event payoff vectors;
- coverage report;
- arrival-proof report;
- conversion coverage report;
- independent share/cash/event audit;
- markout and event-tail tables;
- reproducibility manifest with hashes.

Use the `final_audit_2026-10-27_frozen_settlementfix` package as a reporting
template, but define new event-level scopes.

### Phase 5: preregister and run once

- Freeze the event universe, policy, merge rule, conversion rule, residual cap,
  event/city caps, coverage thresholds, and primary metrics.
- Define one primary hypothesis.
- Do not sweep price bands or calendar windows.
- Run one frozen configuration.
- Report all failures and exclusions.
- Preserve production NO-GO.

### Recommended first pilot

Start with the small set of events for which the repository currently has:

- full event metadata in `data/target_events`;
- decoded conversions in `data/target_conversions.json`;
- book and print coverage;
- resolution timestamps.

The current decoded conversion cache covers 90 events around 2026-10-12 to
2026-10-13. Use that as a conversion-correct smoke test only if the tape covers
the relevant decision and fill times. Then expand the event catalog and
conversion decode before attempting the 9w sample.

Do not use the 9w static report as a strategy backtest. It is a useful
descriptive baseline, but 499 of its 515 events contain conversion activity
that has not been decoded, and 2,664 of its 2,719 rows belong to those events.

## 9. Tests required before any strategy result

### 9.1 Schema and event catalog tests

- activity row parsing for every observed type;
- conversion pseudo-condition handling;
- full-row de-duplication across overlapping windows;
- event catalog full/partial/unknown classification;
- bucket index and label mapping;
- one-YES-per-event structure;
- rejection of duplicate condition IDs within an event;
- rejection of a conversion index outside the event bucket set;
- rejection of a `negRiskMarketID` that conflicts with the event.

### 9.2 Inventory transition tests

- BUY YES and BUY NO;
- partial first-leg fill;
- partial opposite-leg fill;
- full pair completion;
- merge with residual YES;
- merge with residual NO;
- multiple partial merges;
- SELL with cost-basis relief;
- REDEEM winning and losing legs;
- SPLIT, if encountered;
- conversion with popcount 2, 3, and 4;
- conversion followed by merge;
- conversion followed by residual settlement;
- conversion value-neutrality across every possible winner;
- no negative shares;
- no double-counted pair lock;
- no double-counted settlement;
- no conversion counted as realized P&L.

### 9.3 Pair-cost and cap tests

- pair cost below 1;
- pair cost above 1;
- partial fill that changes pair cost;
- lot-level versus average-cost matching;
- pair cap at fill time;
- pair cap at quote time;
- completion that reduces residual versus completion that adds inventory;
- residual cap that never blocks risk-reducing completion;
- event cap and city cap reservation;
- shared budget and shared event exposure;
- no quote can consume capacity already reserved by another quote.

### 9.4 Causality and arrival tests

- future book is rejected;
- stale book is rejected;
- same-timestamp book boundary is explicit;
- future universe tick is rejected;
- future volume is rejected;
- future resolution is rejected;
- late print is rejected under paper arrival filter;
- unknown arrival is rejected under `require_arrival_proof`;
- real-time-feed match is retained;
- exact `ingest_ts` on-time is retained;
- exact `ingest_ts` late is rejected;
- `gt` block inference is applied only when appropriate;
- fill at print time versus fill at arrival time is distinguishable;
- a quote canceled before arrival cannot fill;
- a target feature cannot use a post-trade book or post-trade event count.

### 9.5 Event-tail tests

- event with one bucket;
- event with N buckets;
- residual YES in one bucket and residual NO in others;
- conversion changes the payoff vector but not the value;
- worst-case winner is not the actual winner;
- partial event catalog cannot produce a full worst-case bound;
- event concentration and city concentration;
- event-cluster bootstrap;
- no condition-level bootstrap in the primary inference.

### 9.6 Metrics tests

- completion rate with censoring;
- share-weighted completion;
- pair-cost distribution;
- delay distribution with censoring;
- merge/buy and merge/paired;
- markout with fresh and stale books;
- coverage denominators;
- capital-days and turnover;
- realized versus marked P&L;
- unresolved and unknown cost;
- conversion P&L equals zero under a correct conversion.

### 9.7 Audit and reproducibility tests

- independent share conservation;
- independent cash closure;
- independent cost closure;
- independent event payoff reconstruction;
- independent settlement reconstruction;
- exact quote-book row verification;
- exact print provenance verification;
- hash manifest verification;
- deterministic rerun;
- byte-identical output for a frozen input;
- explicit failure on unknown activity type;
- explicit failure on missing conversion decode in a primary event.

## 10. What must not be reused from old window/price-band research

The following are useful as historical diagnostics, controls, or audit
templates, but must not define the new strategy or primary selection rule.

### 10.1 Calendar-window P&L and fixed scopes

Do not use:

- strict 8w;
- strict OOS;
- strict 120h;
- 48h/72h sensitivity windows;
- clean-six;
- b15–b23;
- any calendar-window ranking;
- any “best month” or “best window” selection.

The new unit is the city-date event and its inventory path. Calendar windows
are only observation containers, not strategy units.

### 10.2 Static price-band sweeps

Do not use as primary policy:

- q 0.80–0.95;
- low 0.80–0.85;
- at-cap 3c;
- tail/premium size bands;
- min/max leg bands;
- pair cost buckets such as <=0.95, 0.95–1.00, 1.00–1.05, >1.05;
- first-side price bands as a stand-alone strategy;
- any post-hoc band that was selected because it made the old window result
  look better.

A band may be reported as a state descriptor or a diagnostic conditional, but
not as a replacement for the event-level policy.

### 10.3 Static pair-lock/residual decompositions

Do not use:

- `target_pair_selection.build_record` as the state machine;
- `target_activity_econ.decompose` as the path accounting;
- `target_pair_attribution.paired_conditions` as the event reconstruction;
- `target_event_logic` as the simulator;
- `merged = min(merge_shares, yes_shares, no_shares)` as an inventory rule;
- all-buy VWAP pair cost as the matched-pair cost;
- `merge_shares` as proof of completion timing;
- condition-level pair lock as event-level residual risk.

These tools answer “what did the aggregate activity look like?” not “what was
the inventory state and decision path?”

### 10.4 `fill_model` and `pair_maker_backtest` as headline evidence

Do not use:

- `fill_model`’s “a print reaching our bid fills us” assumption as an
  executable model;
- `pair_maker_backtest` as a queue-aware event simulator;
- a static post-hoc fill list without quote intervals, shared inventory, event
  cap, city cap, or arrival proof;
- the old 6h pair window as the target completion model.

They are useful upper-bound or diagnostic comparisons only.

### 10.5 Production/paper state and loop

Do not reuse:

- `data/shadow` state;
- `combined_shadow.main`;
- live/paper state migration;
- running v4 configuration;
- process control, signals, or state writes;
- `ensure_state_config` in research;
- any code that would change the active v4 process or parameters.

Only pure quote, cap, fill, and mark helpers should be imported.

### 10.6 Old strategy-specific parameters

Do not silently inherit:

- pair cap 0.98;
- fill min edge 0.02;
- low min edge 0.03;
- at-cap completion;
- hedge-only YES;
- `max_event=500`;
- `exposure=7500`;
- `max_quotes=300`;
- `queue_mult=2`;
- 30-second cycle;
- 300-second book age.

These may be used as explicit research controls or preregistered candidate
values, but they must not become hidden defaults of the event-level strategy.

### 10.7 Old event metadata assumptions

Do not assume:

- every activity event has a complete 11-bucket universe;
- every event has a `negRiskMarketID`;
- every conversion is a binary pair merge;
- every conversion row’s pseudo `conditionId` is a traded condition;
- every event in `universe_hist` has a complete bucket set;
- the `allow_5954` allowlist is a full event catalog;
- the `target_events` cache is complete.

### 10.8 Old metrics that hide risk

Do not use:

- pair completion alone as success;
- merge/buy ratio alone as risk control;
- `merged_pct` as a share conversion rate;
- average residual P&L without event-tail scenarios;
- condition-level bootstrap as event-level evidence;
- stale marks in headline P&L;
- unknown cost as zero;
- `endDate` as resolution proof;
- `curPrice` near 0/1 as a final winner;
- `usdcSize` on a conversion row as the complete conversion cash/stock
  description;
- `usdcSize` on a REDEEM row as the payout without checking size and winner;
- actual wallet cash without deposits/withdrawals.

## 11. Recommended decision and open blockers

### Recommendation

Proceed with a research-only event-level ledger and a thin execution adapter.
Do not modify production code, `pair_shadow_replay.py`, `combined_shadow.py`, or
the running v4 state.

The first deliverable should not be a strategy P&L number. It should be:

1. an event catalog coverage report;
2. a conversion decode coverage report;
3. an opening-inventory and state-anchor report;
4. a causality/arrival-proof report;
5. an event inventory ledger with independent conservation audit;
6. a preregistered event-level protocol.

Only after those exist should the first strategy replay run.

### Blocking issues before a primary backtest

1. **Event catalog:** 24,046 of 27,798 traded-market activity conditions are
   absent from `universe_hist`; the full bucket set is not known for most
   events.
2. **Conversion decode:** 19,512 of 19,885 conversion rows are undecoded; 3,159
   of 3,249 conversion events are undecoded.
3. **Opening state:** activity windows do not carry opening inventory, so a
   first-leg sequence may be contaminated by pre-window positions.
4. **Target decision timing:** activity rows are fills, not quote/order
   decisions; exact target placement and cancel times are unavailable.
5. **Arrival proof:** historical `gt` rows often lack `ingest_ts`; the frozen
   tape’s exact-arrival coverage is zero and only block-inferred late keys are
   available.
6. **Book depth:** only top-of-book is available; queue and hidden depth are
   unobserved.
7. **Resolution timing:** resolution times are incomplete for the full activity
   sample; missing timestamps must remain unresolved.
8. **Cash ledger:** no deposits/withdrawals and no full wallet cash
   reconciliation; use a research capital account, not actual cash.
9. **Event/city correlation:** event clustering is available, but cross-city
   weather correlation is not modeled directly.

### Final status

Research only. No production code changed. No v4 state changed. Production
remains **NO-GO**.
