# Holdout Coverage Preflight

- **Date:** 2026-11-01
- **Scope:** fixed `top_edge` event-range pair-assembly candidate; 2026-10-16 through 2026-10-22 inclusive.
- **Production decision:** **NO-GO**.
- **Work type:** read-only coverage investigation; **no P&L, no parameter tuning, no conversion model**.
- **Frozen protocol checked:** `../holdout/PREREG_HOLDOUT.json` and `../holdout/STRATEGY_DESIGN.md`.

## Verdict

**Strict project-level independence: NO.** The dates are disjoint from the 41-event pilot dates (10/15, 10/23, 10/24), but they were already used elsewhere in the research program:

- 10/16–10/21 are inside the reported **392-event continuous-lifecycle sample** (49 cities x 8 dates, 2026-10-14 through 2026-10-21).
- All seven holdout dates appear in the **515-event `event_logic_metrics.json`** research panel (49 events per date in that panel).
- The 10/22 membership catalog contains only **13** highest-temperature events, versus **49** in that panel.

**Coverage feasibility: YES, conditional.** The requested catalog/tape can support a coverage-feasible **pilot-disjoint temporal replication** with **149 eligible events** and complete outcomes for all 745 selected conditions. This does not make it a genuinely untouched holdout.

**Recommended label if run:** `pilot-disjoint temporal replication`, not `independent holdout`. A confirmatory test should use dates not already analyzed, with a frozen catalog and frozen tape snapshot.

## Frozen rule used

- Event family: `highest-temperature` only.
- Decision time: exactly **30 hours before `endDate`** (all events end at 12:00Z; decisions are 06:00Z the previous day).
- Ladder coverage: at least **70%** of all event buckets must have a fresh, non-empty book at decision time.
- Freshness: book age <= **3,600 seconds**.
- Range: contiguous **5 buckets**, ranked by sum of valid YES mids; lexicographically smaller start breaks ties.
- Validity: finite `0 <= yes_bid < yes_ask <= 1`.
- Eligibility: coverage gate and at least one valid contiguous 5-bucket window.
- Outcome validity: `settled_cache.json` must contain a boolean YES/NO outcome with exactly one winner.

## Exact counts by date

Catalog counts below are the highest-temperature events present in
`data/research/end_horizon/weather_event_members_1014_1022.json`.

| Date | Catalog events | Coverage pass (>=70%) | Any valid 5-window | Eligible | All ladder condition outcomes | Eligible selected condition outcomes |
|---|---:|---:|---:|---:|---:|---:|
| 2026-10-16 | 49 | 0 | 0 | 0 | 539/539 | 0/0 |
| 2026-10-17 | 49 | 28 | 42 | 28 | 539/539 | 140/140 |
| 2026-10-18 | 48 | 24 | 35 | 24 | 528/528 | 120/120 |
| 2026-10-19 | 48 | 30 | 39 | 29 | 528/528 | 145/145 |
| 2026-10-20 | 49 | 28 | 41 | 27 | 539/539 | 135/135 |
| 2026-10-21 | 49 | 35 | 44 | 33 | 539/539 | 165/165 |
| 2026-10-22 | 13 | 8 | 11 | 8 | 143/143 | 40/40 |
| **Total** | **305** | **153** | **212** | **149** | **3,355/3,355** | **745/745** |

Interpretation:

- `Any valid 5-window` is counted before applying the 70% coverage gate.
- 63 events had a valid 5-window but failed the coverage gate.
- Four events passed coverage but had no valid contiguous 5-window:
  - 10/19 Singapore (9/11 fresh, gaps at 30C and 35C)
  - 10/20 Dallas (8/11 fresh, gaps at 74-75F, 84-85F, 90F+)
  - 10/21 Istanbul (8/11 fresh, gaps at 17C, 18C, 23C)
  - 10/21 Singapore (9/11 fresh, gaps at 31C and 36C)
- The five dates with usable decision-time books (10/17–10/21) alone provide **141 eligible events**, so the minimum-30-event gate is not the binding constraint.

## Missing-book reasons

These are **bucket-slot counts**, not event counts: one slot = one event x one ladder bucket.
The denominator is 11 buckets per catalog event.

| Date | Bucket slots | No prior book | Latest empty | Stale >3,600s | Fresh invalid YES mid | Fresh valid YES mid |
|---|---:|---:|---:|---:|---:|---:|
| 2026-10-16 | 539 | 136 | 0 | 403 | 0 | 0 |
| 2026-10-17 | 539 | 134 | 0 | 27 | 0 | 378 |
| 2026-10-18 | 528 | 150 | 0 | 26 | 0 | 352 |
| 2026-10-19 | 528 | 136 | 0 | 18 | 0 | 374 |
| 2026-10-20 | 539 | 123 | 0 | 45 | 0 | 371 |
| 2026-10-21 | 539 | 104 | 0 | 42 | 0 | 393 |
| 2026-10-22 | 143 | 30 | 0 | 14 | 0 | 99 |
| **Total** | **3,355** | **813** | **0** | **575** | **0** | **1,967** |

The 10/16 decision snapshot is the main coverage break: all 49 events have
zero fresh books. Every 10/16 bucket slot is either stale or has no prior book.
No fresh book at any decision had an invalid YES quote.

## Catalog completeness

Relative to the 49-city research panel already present in
`analysis/event_logic_metrics.json`, the requested catalog is missing **38 of
343 expected highest-temperature events** (11.1%):

| Date | Catalog | Research panel | Missing |
|---|---:|---:|---:|
| 2026-10-16 | 49 | 49 | 0 |
| 2026-10-17 | 49 | 49 | 0 |
| 2026-10-18 | 48 | 49 | 1 (Cape Town) |
| 2026-10-19 | 48 | 49 | 1 (Sao Paulo) |
| 2026-10-20 | 49 | 49 | 0 |
| 2026-10-21 | 49 | 49 | 0 |
| 2026-10-22 | 13 | 49 | 36 |
| **Total** | **305** | **343** | **38** |

The 10/22 catalog retains 13 events (US cities plus Hong Kong and Taipei).
I did not merge the 49-event research panel into the frozen catalog. Doing so
after seeing the coverage results would change the holdout population and make
the result non-preregistered.

Consequences:

- 10/22 counts are a **lower bound** and are not comparable to the other dates.
- 10/16 has zero eligible events, so it cannot contribute a positive date to
  the protocol's `>=4 positive dates` rule.
- The 10/18 and 10/19 counts are each short one event and may understate
  coverage by one event.
- The 10/22 membership gap is a material catalog limitation, even though the
  remaining sample still clears the 30-event threshold.

## Outcome coverage

- All catalog ladder conditions have valid outcomes: **3,355 / 3,355**
  (all 305 events also have all 11 ladder outcomes).
- All eligible selected-window conditions have valid outcomes:
  **745 / 745**.
- Every eligible event has all five selected outcomes:
  **149 / 149**.
- No unresolved or ambiguous settlement rows were found in the selected
  windows.
- Outcome coverage is therefore **not** the blocker. The blockers are
  independence, the 10/22 catalog, and the 10/16 decision-time book gap.

## Tape activity sanity check

For each eligible event, I checked whether its selected **top-edge** condition
had any raw print in the 24–48h entry window. This is presence only, not
arrival proof, queue proof, or fill simulation.

| Date | Eligible events | Any print (union) | GT print | Trades print |
|---|---:|---:|---:|---:|
| 2026-10-16 | 0 | 0 | 0 | 0 |
| 2026-10-17 | 28 | 28 | 28 | 24 |
| 2026-10-18 | 24 | 24 | 24 | 23 |
| 2026-10-19 | 29 | 29 | 29 | 25 |
| 2026-10-20 | 27 | 27 | 27 | 24 |
| 2026-10-21 | 33 | 33 | 33 | 29 |
| 2026-10-22 | 8 | 8 | 8 | 7 |
| **Total** | **149** | **149** | **149** | **132** |

All 149 eligible top-edge conditions also have at least one raw print between
decision time and event end. `gt.jsonl` covers all 149; `trades.jsonl` covers
132/149. This supports tape presence, not execution quality.

## Independence and overlap

| Sample | Holdout overlap |
|---|---|
| 41-event pair-assembly pilot (10/15, 10/23, 10/24) | **0 events; 0 selected conditions; 0 dates** |
| 392-event continuous lifecycle (10/14–10/21) | **10/16–10/21 already included** |
| 515-event event-level metrics panel | **all seven dates present; 49 events per date** |

The exact 41-event pilot overlap check is clean:

- Pilot events: 41.
- Holdout catalog events: 305.
- Event-name overlap: **0**.
- Selected-condition overlap: **0**.
- Condition-ID overlap across the full 305-event catalog: **0**.

That is sufficient only for the narrow statement “disjoint from the 41-event
pilot.” It is not sufficient for “genuinely independent holdout” because the
broader research already examined the same city-date events and their outcomes.

## Runtime and data-integrity concerns

- `data/tape/books.jsonl` was approximately **2.5 GB / 8,199,543 lines** when
  inspected, and is live-appended. Full-file scans are I/O-heavy.
- The coverage scan stopped at the maximum needed decision timestamp
  (`2026-10-21T06:00:00Z`) after reading **2,848,159 merged book rows**; it kept
  **1,653,132** rows for the 3,355 requested conditions.
- `data/tape/books_empty.jsonl` is a **149 MB** tombstone sidecar and must be
  merged with the main tape. Ignoring it can turn an empty book into a false
  stale book or a false fresh book.
- `gt.jsonl` is about **400 MB / 1,115,586 lines**; `trades.jsonl` is about
  **62 MB / 201,163 lines**. Reading both for activity checks is tractable but
  should be done once against a frozen snapshot.
- `settled_cache.json` is about **2.1 MB / 20,759 conditions**; the requested
  catalog's outcomes are fully present.
- The event catalog is **1.6 MB / 929 events**, of which **305** are the
  requested highest-temperature events.
- Because the tape is live, the exact counts are reproducible only against the
  same frozen file snapshot. Freeze/copy and hash the four inputs before any
  actual holdout P&L run.

## Commands and scripts used

All investigation was performed with inline read-only Python/shell commands;
the only repository file written by this task was this report.

```text
# Protocol and existing design review
sed -n '1,220p' data/research/target_logic_2026-11-01/holdout/PREREG_HOLDOUT.json
sed -n '1,260p' data/research/target_logic_2026-11-01/holdout/STRATEGY_DESIGN.md

# File inventory and time ranges
wc -l data/tape/books.jsonl data/tape/gt.jsonl data/tape/trades.jsonl
du -h data/tape/books.jsonl data/tape/books_empty.jsonl data/tape/gt.jsonl \
      data/tape/trades.jsonl data/settled_cache.json \
      data/research/end_horizon/weather_event_members_1014_1022.json
stat -f '%N %Sm %z' data/research/end_horizon/weather_event_members_1014_1022.json

# Coverage scan: inline Python, importing scripts/book_tape.py
python3 - <<'PY'
# filter highest-temperature events to 2026-10-16..2026-10-22
# decision_ts = end_ts - 30h
# stream book_tape.iter_rows(books.jsonl, books_empty.jsonl, strict=True)
# retain latest row per condition at each decision timestamp
# classify no_prior_book / latest_empty / stale / fresh_invalid / fresh_valid
# apply >=70% coverage and select the best valid contiguous 5-bucket window
# check settled_cache.json and scan gt.jsonl + trades.jsonl for raw print presence
PY

# Catalog comparison against the existing research panel
python3 - <<'PY'
# compare catalog highest-temperature events with event_logic_metrics.json
# by date; output missing event counts and names
PY
```

The coverage scan wrote only an intermediate result to
`/tmp/holdout_coverage.json`. It did not run `event_range_pair_pilot.py` or any
P&L simulator.

## Final answer

**The local dataset supports a coverage-feasible pilot-disjoint replication,
but not a genuinely independent holdout.** Use **149 eligible events** only if
the study is explicitly labeled as already-examined-date replication. Do not
treat its P&L as confirmatory evidence, do not merge the missing 10/22 events
post-hoc, and do not promote the strategy without a later untouched date range,
frozen inputs, arrival proof, fee/fill stress, and a conversion-aware check.

## Post-audit addendum: primary post-study holdout

After this report was written, the 10/16–10/22 sample was demoted to a
**replication-only** sample because it overlaps the 392-event lifecycle and
515-event research panel.

A separate primary post-study holdout was built from
`data/tape/universe_hist.jsonl` for **2026-10-25**:

- 49 highest-temperature events;
- 30 coverage-feasible events at the frozen 30h/70%/5-bucket rule;
- 30/30 selected top-edge conditions have definite settlement;
- zero overlap with the 41-event pilot, the 392-event lifecycle sample, and the
  515-event research panel.

The frozen v2 protocol and results are:

- `../holdout/STRATEGY_DESIGN_V2.md`
- `../holdout/PREREG_POST_STUDY_2026-10-25.json`
- `../holdout/result_post_study_2026-10-25.json`
- `../holdout/RESULTS_POST_STUDY_2026-10-25.md`

This addendum does not alter the original 10/16–10/22 coverage findings.
