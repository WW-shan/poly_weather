# Target Behavior Replication Research — 2026-11-04

> **Latest authoritative checkpoint:** see `RESEARCH_STATUS_2026-11-16.md`.
> Production remains **NO-GO**. Stage CJ closed cleanly at 224 windows.
> H-061A independently confirmed the conversion-first tail provenance on 97
> evaluable forward events: 590/590 tail conditions and 25,351.949/25,351.949
> shares covered, with a corrected 40/40 audit. H-070 then passed a frozen
> offline execution matrix of 12/12 scenarios and 74/74 tests with audit 24/24,
> zero network attempts and 101.656 MiB child peak RSS. This is structural and
> off-line execution evidence, not a profitable copyable strategy or live
> readiness. H-071 then verified all 54 REDEEM transactions as batched terminal
> claims and found 36/36 pre-REDEEM inventories net YES (sensitivity only, audit
> 18/18). H-072 then resolved the last two same-second events from transaction
> indices (audit 15/15), producing a post-result 165-operation-event sensitivity
> projection. H-021 itself remains `DATA_INCOMPLETE`; no independent confirmation
> or profitability claim exists. H-082/T-137 now freezes the H-073 forward
> behavior evaluator before any forward outcome inspection (25/25 related tests;
> full suite 3,187 passed / 5 skipped), with side and maker queue still explicitly
> `DATA_BLOCKED`. H-080 then corrected the Stage CJ inventory path across all
> 165 operation events using H-071/H-072 semantics: 118/119 pre-op-NO reached
> final YES, overall final YES was 164/165, bootstrap lower was 97.48%, and the
> combination audit passed 15/15. This is same-cohort sensitivity only; H-021
> remains `DATA_INCOMPLETE`. On 2026-11-16, H-084 built and tested a
> fail-closed legacy-window revalidation harness (focused 101 passed; full
> suite 3,244 passed / 5 skipped; audit 14/14), H-085 closed the direct-library
> `run_probe_async` cancellation gap, and H-086 completed a descriptive Stage CJ
> conversion cost-basis replay (1,021/1,021 conversions complete; 176/176
> inventory matches; focused 4 passed; full suite 3,248 passed / 5 skipped;
> audit 11/11). H-087 then added a metadata-only H-082 input preflight
> (focused 3 passed; full suite 3,251 passed / 5 skipped; audit 8/8); the live
> pre-close H-073 artifact correctly returns 9/12 not ready. The actual H-073
> legacy re-fetch and the one-use H-082/T-137 evaluator remain pending until the
> observer closes at `2026-11-18T20:00:00Z`.

- **Status:** research synthesis, conditional replay, and exploratory execution
  backtests; no paper or live arm.
- **Production:** **NO-GO**.
- **Verified live strategies:** 0.
- **Purpose:** stop inventing merge-based strategies and reconstruct the target
  wallet's observable decision behavior first.
- **Research workflow:** `docs/skills/target-behavior-research/SKILL.md`
  (installed as `$target-behavior-research`; supports an explicitly started
  goal-backed continuous research mode).

## Why this directory exists

Prior work produced many merge, pair-completion, static-band, and
conversion-basket experiments. Several were internally valid, but they did not
answer the actual question:

> Given the target's inventory, event structure, market state, and time to
> resolution, what action does the target take, and can we reproduce that
> action path with our own observable data?

This directory separates four questions that were previously mixed:

1. **Behavior:** what does the target actually do?
2. **Replication:** can a causal policy reproduce the target's selection, side,
   size, completion, conversion, and merge sequence?
3. **Execution:** can we obtain fills at the same prices and queue priority?
4. **Economics:** only after 1–3, does the replicated path make money after
   fees, adverse selection, unresolved inventory, and concentration?

## What was read

The synthesis is based on the target-specific primary reports:

- `data/research/target_truth_2026-10-30/SYNTHESIS.md`
- `data/research/target_truth_2026-10-30/A_TARGET_ECONOMIC_LEDGER.md`
- `data/research/target_truth_2026-10-30/B_TARGET_MECHANISM.md`
- `data/research/target_truth_2026-10-30/C_EXECUTION_GAP.md`
- `data/research/target_truth_2026-10-30/D_RESEARCH_LEAK_AUDIT.md`
- `data/research/target_logic_2026-11-01/FINAL_REPORT.md`
- `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_AGENT_REPORT.md`
- `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_REPORT.md`
- `data/research/target_logic_2026-11-01/analysis/TARGET_POLICY.md`
- `data/research/conversion_inventory_2026-11-01/README.md`
- `data/research/conversion_inventory_2026-11-01/DECISION.md`
- `data/research/conversion_inventory_2026-11-01/analysis/CONVERSION_POLICY.md`
- `data/research/strategy_search_2026-11-01/STRATEGY_VERDICTS.md`
- `data/research/strategy_search_2026-11-01/FAILED_EXPERIMENTS.md`
- `data/research/strategy_search_2026-11-01/LITERATURE_SYNTHESIS.md`
- `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`

The large raw activity/tape corpus is not claimed to have been read line by
line. It is preserved and hashed by the existing research archive. This
directory adds a focused behavioral analysis with reproducible scripts and
small output artifacts.

## Core finding

The target is **not** a pure merge desk. It is a state-dependent,
conversion-heavy pair-assembly desk:

1. select a contiguous subset of a city-date temperature ladder;
2. acquire a first leg at either side extreme; the side is not explained by pre-trade mid;
3. complete through a direct opposite BUY, a conversion-created opposite
   position, or both;
4. merge quickly when matched inventory exists;
5. recycle capital;
6. carry a selected residual to settlement.

MERGE is a capital-recycling primitive, not the source of alpha. CONVERSION is
value-neutral under the NegRisk identity, but it changes which residual
inventory reaches settlement.

### Continuous mission update — Cycle 55

- H-042 tested a single conditional exact-k stopping rule: seed with the observed
  first same-timestamp BUY group and add the highest same-timestamp adjacent
  two-sided `q` while the best `q >= 0.5`. It is **rejected** on the reused
  78-event development cohort: exact k 2/78 (2.56%) versus constant `k=4` at
  20/78 (25.64%), exact set 2.56%, mean IoU .3125 and target coverage .3253.
- The independent audit passes 22/22 with zero future-price selections. This
  negative result closes that single-time mechanism only; it is development
  reuse, not confirmation.
- H-045 finds that the outside-range final residual tail is 95.61%
  never-bought by condition and 95.04% by net-YES mass. This supports an
  inventory-created tail premise, but conversion causation remains unproven.
- H-044 rejects the conditional selected range as a final residual-tail model:
  mean inventory cosine 0.4899 is below the existing 0.75 gate and below the
  all-ladder baseline 0.7663. The final tail is wider than the selected range;
  a new mechanism, not a threshold sweep, is required.
- H-043 replicated the existing first-leg size/timing gates on 45 Stage BL
  events disjoint from H-009's Stage AW cohort: median 5 shares, 35.28h before
  end, 84.44% in 24–48h, audit 18/18. This is descriptive fill evidence only;
  causal side remains `DATA_BLOCKED`.
- H-041 / Stage CJ is collecting a new 72-hour public forward window under
  launchd through `2026-11-12T15:05Z`. Attempt 5 exposed a macOS host-sleep
  stall in `time.monotonic`; amendment 3 changes only polling-clock accounting,
  and attempt 6 has resumed from the same frozen floor. Its outcomes remain
  uninspected. Production remains **NO-GO** with zero orders, signatures and
  credentials read.

## New behavioral evidence

### Selection layer

A PnL-free analysis compared the target's observed BUY bucket set with causal
decision-time market-implied contiguous windows:

- 97 events at >=50% decision-time book coverage;
- target selected set contiguous in **99.0%** of events;
- using the target's own range size `k`, top-k contiguous by YES mid:
  - **69.6%** exact match;
  - **0.883** mean IoU;
  - **92.3%** of target buckets covered;
- fixed top-5: only **23.2%** exact match;
- simple mass-threshold rules did worse than top-k with the oracle `k`.

The target's selected range covers about **97.4%** of the available
market-implied YES mass (median; p10 95.0%, p90 99.4%), but the smallest
mass-covering window is not the target's window. Stage A initially treated the
missing variable as a single **k**; the later root-cause analysis shows the
final set is produced sequentially and the exact static-range gate failed. See
`STAGE_A_ROOT_CAUSE.md`.

Artifacts: `selection_match/` (70% coverage) and
`selection_match_coverage50/` (50% coverage sensitivity).

### First-leg side

On 2,719 resolved conditions in the 9-window pair-selection file, the rule
“buy YES if the observed first fill price is <= 0.50, otherwise buy NO” matches
the target's observed first side in **94.96%** of rows.

That is a **price-side consistency identity**, not a causal side model: the
observed fill price already contains the target's side. On 800 conditions from
2026-10-24..26, using the latest pre-trade YES mid instead matches only
**50.9%** of 639 covered rows. The target often buys NO while YES mid is below
0.5, and often buys YES while YES mid is also below 0.5.

First-leg **size** and **timing** remain supported: median size 5 shares,
median entry 37.7h, and 75.6% in the 24–48h window. Side is not solved and is
more likely a fill outcome from two-sided quoting than a causal side decision.
Without submissions, cancels, and queue position, Stage B side replication is
**DATA_BLOCKED**. See `SIDE_IS_FILL_DETERMINED.md`.

Artifact: `FIRST_LEG_SIDE.md`.

### Conversion and merge

From the conversion study:

- 3,581 conversion contexts across 413 events;
- 93.5% are `k=2` conversions;
- conversion bits are inside the target's selected bucket set in **3,581 /
  3,581** contexts;
- selected NO inventory exists before conversion in **3,581 / 3,581**;
- 100% of post-conversion merges within 1h and 6h are on selected buckets;
- the unselected YES tail had zero settlement value in the sample;
- conversion is inventory reshaping, not independent alpha.

Our additional bit-rank analysis of 3,040 two-bit conversions shows no simple
“burn the two cheapest” rule: 60.3% have both bits first-side NO, 33.8% have one
NO and one YES, and the most common selected-range positions are `(2,4)` at
26.4% (full-ladder positions `(6,8)` at 16.1%). Conversion selection is state-dependent and must be modeled from
inventory, not from a static price threshold.

Artifact: `CONVERSION_BEHAVIOR.md`.

### Execution gap

The target's observed execution is materially better than our forward arms:

| metric | target | our q8590 forward |
|---|---:|---:|
| post-fill 10m markout | +0.80c | -0.94c |
| post-fill 1h markout | +0.40c | -2.03c |
| pickoff 10m / 1h | 20.8% / 30.1% | 42.1% / 49.2% |
| pair completion | 74.7% | 20.8% |
| merge / buy shares | 24.4% | 4.6% |
| median fill size | 5 shares | 19.85 shares (q sleeve) |

The target is a broad, small-size, two-sided desk. Our failed arms were narrow,
larger-size, high-priced NO carry. Queue position and cancel/replace behavior
remain unobservable from public activity.

## What is copyable

- the contiguous range shape;
- the first-leg size and 24–48h timing;
- small size and 24–48h entry timing;
- pair-cost discipline;
- immediate merge when matched inventory exists;
- conversion as a state-dependent inventory operation;
- event-level risk caps and capital recycling.

## What is not yet copyable

- the exact k selection rule;
- the first-leg side choice from causal pre-trade state;
- the conversion bit choice as a function of inventory;
- order submission, cancel/replace, and queue position;
- the target's fill selection and post-fill markout;
- the residual selection that produces most of the target's tail P&L.

## Decision

Do not run another P&L-first merge strategy. The next experiment must be a
**behavioral replication** experiment with explicit action-level gates:

1. reproduce the target's selected range and k;
2. reproduce first-leg side and timing;
3. reproduce completion, conversion, and merge sequence;
4. only then simulate P&L under our own execution model.

See `REPLICATION_PROTOCOL_DRAFT.md`.

## Superseded experiment

The unrun `weather_range_yes_first_2026-10-15_21` sample is frozen but
**SUPERSEDED / NOT RUN**. It tests a side-biased merge rule, not target
behavior replication. Do not run it without a new explicit request.

## Authoritative status ledger

Use `RESEARCH_STATUS_2026-11-06.md` for the current list of active clocks,
closed branches, invalidated artifacts, and the do-not-revive list.

## Related files

- `TARGET_BEHAVIOR_SYNTHESIS.md`
- `PRIOR_EXPERIMENTS_AUDIT.md`
- `SELECTION_MATCH.md`
- `FIRST_LEG_SIDE.md`
- `CONVERSION_BEHAVIOR.md`
- `LITERATURE_SEARCH_2026-11-04.md`
- `REPLICATION_PROTOCOL_DRAFT.md`

## 2026-11-04 Stage A result

The first causal `k` model is **`BEHAVIORAL_SELECTION_NOT_REPLICATED`**.

- training CV selected `rf_reg`;
- validation range exact: **18.2%**;
- validation mean IoU: **0.792**;
- validation target coverage: **87.2%**;
- constant `k=5` validation: **17.4% / 0.798 / 89.9%**;
- oracle-k validation: **63.6% / 0.877 / 92.6%**.

The learned model did not beat the constant baseline on validation. Do not run
Stage B–E or any PnL backtest from this model. See `STAGE_A_RESULT.md`.

Next valid work is to add decision-time spread/depth and weather-uncertainty
features, extend the behavioral sample if possible, or pre-register a different
coverage-oriented behavioral target. Do not relax the exact-match gate.

## 2026-11-04 extended sample and root-cause correction

The original Stage A model is now formally diagnosed in
`STAGE_A_ROOT_CAUSE.md`. The exact static-range gate remains failed and closed.

The main correction is conceptual: the target's observed selected set is the
union of BUY fills produced by a sequential action path, not a single-time `k`
decision. A model that predicts the final set from the first observed BUY is
therefore solving an ill-posed target.

A larger P&L-free sample was built for 2026-10-24..26:

- 177 target events;
- 800 target conditions;
- 82 events with >=50% decision-time book coverage;
- top-k with oracle `k`: **63.2%** exact, **0.833** IoU, **88.3%** target
  coverage;
- fixed top-5: **17.5%** exact;
- target set contiguous: **87.8%**;
- observed-price side consistency: **94.4%** (not causal);
- pre-trade YES-mid side accuracy: **50.9%** (chance-level);
- median first size: **5 shares**;
- median entry time: **37.7h** before resolution;
- 24–48h entry share: **75.6%**.

Artifacts:

- `BEHAVIOR_SAMPLE_2026-10-24_26.md`
- `behavior_sample_2026-10-24_26/`
- `behavior_sample_2026-10-24_26/selection_match_coverage50/`
- `scripts/target_behavior_sample.py`
- `scripts/test_target_behavior_sample.py`

The next valid experiment is **Stage B fill-process replay** for first-leg
size/timing and quote placement. The old side classifier is **DATA_BLOCKED**:
pre-trade mid is 50.9%, the reproducible mid + prior-inventory model is 56.7%,
and public fills cannot distinguish a side decision from two-sided quoting.
Stage C sequence and inventory-path replay follows. No PnL or paper/live arm is
authorized by these results.

## Stage C update — 2026-11-04

The new conditional action replay is documented in `STAGE_C_RESULT.md` and
`stage_c_action_sequence/`.

On 417 fully reconciled target events from 2026-10-14..21:

- MERGE exact (condition + size): **91.1%**;
- CONVERSION index-set exact: **83.4%**;
- CONVERSION amount exact: **80.6%**;
- endogenous action type: **99.8%**;
- post-conversion selected-bucket merge share: **100.0%**;
- conditional inventory-path cosine: **99.88%**.

The rules are state-dependent:

- MERGE the largest matched inventory condition and sweep the full matched
  amount;
- CONVERT every NO position above an amount threshold chosen to maximize
  immediate post-conversion mergeable inventory;
- conversion amount is the minimum NO balance in the selected set.

This is not a merge-only strategy and not a PnL result. Observed BUYs and
REDEEMs are exogenous. The replay is conditional on the target's action
timestamps, so it does not predict fill arrival, queue position, or side.

The later 2026-10-22..24 extension has only 12 fully reconciled events and is
**DATA_BLOCKED_INSUFFICIENT_CLEAN_EVENTS**. Stage B side remains DATA_BLOCKED.
No PnL or paper/live arm is authorized.

A reproducible side diagnostic is in `stage_b_side_model/`: the best causal
mid + prior-inventory model reaches **56.7%** on the 10/24–26 sample, far below
the frozen 90% side gate. This supports the fill-outcome interpretation, not a
directional side model.

## Stage D execution update — 2026-11-04

The new execution pilot copies the target's observed BUY stream with a 30s
delay and visible depth, then applies the Stage C inventory rules.

Key results:

- unfiltered taker copy: **-$5,796.97**, **-3.16c/share**, CI negative;
- unfiltered maker copy with 25% queue haircut: **-$1,101.97**,
  **-4.47c/share**, CI negative;
- taker copy with a 1c adverse-slippage filter: **+$346.51**, **+0.77c/share**,
  but CI **[-$0.80, +$2.15]**;
- same 1c variant with 0.5c fee: **+$122.69**;
- same 1c variant with 1c fee: **-$101.13**;
- same 1c variant on 2026-10-22..24: **-$139.92**, **-2.02c/share**.

The target's exact activity P&L on the same eight windows is **+$1,449.98**
(+0.47c/share), so the gap is execution, not the inventory rule.

Verdict: **REJECTED** for robust variants; the 1c filtered taker copy is an
in-sample near-miss, `EXPLORATORY_POSITIVE_NOT_PROMOTABLE`. No PnL, paper, or
live arm is authorized. See `STAGE_D_RESULT.md`.

## Stage E target-price quote update — 2026-11-04

Stage E quotes at the target's observed fill price after 30s instead of the
current best bid. It still loses:

- 25% shared print capture: 6,559 fills, **-$799.30**, **-3.44c/share**,
  CI **[-$2.94, -$0.86]**;
- 100% print-capture upper bound: 7,891 fills, **-$869.14**, **-2.43c/share**,
  CI **[-$3.37, -$0.68]**;
- 2026-10-22..24 extension: 849 fills, **-$50.40**, DATA_BLOCKED by fill count.

Even the implausible 100% capacity bound is negative. Stage E is **REJECTED**
and does not authorize paper or live trading. See `STAGE_E_RESULT.md` and
`LITERATURE_QUEUE_FILL_2026-11-04.md`.

## Stage F two-sided quote update — 2026-11-04

Stage F tested the fill-outcome model directly: at the target's first-entry
time, quote both YES and NO at the current best bid, ignoring the observed
first side. The static 8-hour two-sided replay produced:

- 2,333 source first-buy requests;
- 2,102 quote requests with a causal book;
- 1,360 filled quote requests and 2,781 fill events;
- net **-$158.77**, unit edge **-2.28c/share**;
- event CI **[-$0.88, -$0.10]**, settlement coverage 100%;
- top-5 event share **11.0%**.

The primary base case failed, so the frozen protocol stopped without fee
stress or later-date tuning. Stage F is **REJECTED**. See
`STAGE_F_PROTOCOL.md` and `STAGE_F_RESULT.md`.

## Stage G dynamic quote update — 2026-11-04

Stage G refreshed both YES and NO bids on every causal book update instead of
leaving static 8-hour quotes.

- 2,333 source first-buy conditions; 1,934 with any causal book update (82.9%);
- 237,336 quote updates and 15,522 filled quote events;
- 1,719 filled source conditions; 387 events with fills;
- net **-$143.11**, unit edge **-0.338c/share**;
- event CI **[-$1.15, +$0.45]**, settlement coverage 100%;
- top-5 event share 17.0%, peak event capital $70.18.

Dynamic refresh improved unit economics versus Stage F but remained negative.
The frozen protocol stopped before fee stress or extension. Stage G is
**REJECTED**. See `STAGE_G_PROTOCOL.md` and `STAGE_G_RESULT.md`.

## Stage H inventory-aware update — 2026-11-04

Stage H capped each quote side at one target-size lot of current open inventory
and applied Stage C actions immediately after every fill.

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 10,957 filled quote events; 1,690 filled source conditions;
- net **-$239.11**, unit edge **-0.850c/share**;
- event CI **[-$0.88, -$0.24]**, settlement coverage 100%;
- top-5 event share 11.2%, peak event capital $41.88.

Inventory sizing reduced fills and capital but worsened unit economics versus
Stage G. Stage H is **REJECTED**. The public-tape-only quote-replay family is
exhausted. See `STAGE_H_PROTOCOL.md` and `STAGE_H_RESULT.md`.

## Stage I FIFO queue-ahead update — 2026-11-04

Stage I replaced the fixed 25% haircut with a conservative displayed-depth
queue-ahead model.

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 4,714 filled quote events; 1,367 filled source conditions;
- net **-$177.15**, unit edge **-0.796c/share**;
- event CI **[-$1.02, +$0.14]**, settlement coverage 100%;
- top-5 event share 14.9%, peak event capital $99.47.

The FIFO model cut fills substantially but remained negative; the remaining
fills were adversely selected. Stage I is **REJECTED**. Public-tape-only
execution replication is now exhausted. See `STAGE_I_PROTOCOL.md` and
`STAGE_I_RESULT.md`.

## 2026-11-05 Stage O-T update

The later audits add eight results:

- Stage O: corrected role split is 1,512 maker / 658 taker / 336 missing;
  fresh maker-role fills are 81.0% at or below the best bid and only 2.4% at
  or above the ask, while fresh taker fills are 71.8% at or above the ask;
- Stage P: 330 / 2,506 window-first signals were left-truncated; true-first
  taker copy still loses **-$29.27** (-1.43c/share), and maker-only / taker-only
  role runs lose **-$4.678** / **-$24.935**;
- Stage Q: corrected population is **34,946 maker + 9,614 taker** target-owned
  orders; 96.8% have one observed fill, and all multi-fill orders are maker;
- Stage R: sampled maker orders are fixed at **5 shares**, while taker orders
  are variable (p50 8 shares) and pay taker fees;
- Stage S: maker-only target-price passive quote is **REJECTED**; the
  select-only control is identical, so MERGE/CONVERSION is not the cause;
- Stage T: the earlier event-date result was a filtering artifact. The current
  signal-date + exact-outcome-union run has 9,613 taker signals / 2,108 primary
  signals / 398 fills, **+$305.35 / +5.79c** on 5,277.30 shares at fee=0,
  settlement coverage **95.0% (190/200)**, and event CI **[$0.021, +$1.695]**.
  The verdict is **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO**, not promotable; only
  19/382 events are positive and removing the top-5 positive events gives
  **-$28.34**. At 0.5c fee it is +$278.96 / +5.29c with CI [-$0.044, +$1.622]
  (`EXPLORATORY_POSITIVE_NOT_PROMOTABLE`). The old +$319.98 event-date result
  and the 92.5% `DATA_BLOCKED` signal-date-only result are historical.
- Stage U: the causal inventory ledger reconstructs 382/382 events with 0
  errors and reproduces the Stage-T primary exactly. The historical
  `PRIOR_YES_ONLY` subset is +$187.74, but leave-top5 is -$77.81; `BOTH_SIDES`
  is +$98.67 on 72 fills but has only four positive events. No gate was added.
- Stage U forward: the frozen 244-signal / 60-event slice reproduces the
  verified-only refresh exactly (82 fills / 1,043.704208 shares). It remains
  **DATA_BLOCKED** at 25.64% (10/39) settlement coverage and below 100 fills;
  net worst is -$39.43 and net best +$698.58. `PRIOR_YES_ONLY` is -$40.50 on
  62 fills, `BOTH_SIDES` is -$7.22 on 13 fills, and `PRIOR_NO_ONLY` is +$11.38
  on only four fills with 100% top-event concentration. See
  `STAGE_U_FORWARD_RESULT.md`.
- Stage U resolution: historical resolved PnL is +$318.83 but leave-top5 is
  -$14.85 and the main context CIs cross zero. Forward resolved PnL is +$3.31,
  but one Jeddah event contributes +$13.60 and all other resolved events sum
  to -$10.29; the forward sample remains **DATA_BLOCKED**. See
  `STAGE_U_RESOLUTION_ATTRIBUTION_RESULT.md`.
- Stage U selection shift: actual target-order net-worst is +$715.63
  historical versus -$166.90 forward; frozen copy net-worst is +$305.35
  versus -$39.43. Target and copy are each positive on only five of eight
  historical dates, and every forward price bin is negative. No gate was
  added. See `STAGE_U_SELECTION_SHIFT_RESULT.md`.
- Stage U action economics: broad historical target behavior is negative on
  net-worst (maker/no -$3,872.18; maker/yes -$963.92; taker/no -$1,601.87;
  taker/yes -$131.36). The narrow fresh cheap-YES taker subset remains the
  only historical positive result. See `STAGE_U_TARGET_ACTION_ECONOMICS_RESULT.md`.

- Stage V: the fixed 300-second causal fill-window replay is **REJECTED as a
  promotion candidate**. Historical 443 fills / +$300.51 / +4.42c but coverage
  94.84% (<95%); forward 108 fills / -$64.66 / -4.13c / 29.55% coverage.
  Independent audits pass. See `stage_v_taker_fill_window_2026-11-05/`.

See `STAGE_O_RESULT.md`, `STAGE_P_RESULT.md`, `STAGE_Q_RESULT.md`,
`STAGE_R_RESULT.md`, `STAGE_S_RESULT.md`, `STAGE_T_RESULT.md`,
`STAGE_U_RESULT.md`, `STAGE_U_FORWARD_RESULT.md`,
`STAGE_U_RESOLUTION_ATTRIBUTION_RESULT.md`, `STAGE_U_SELECTION_SHIFT_RESULT.md`,
`STAGE_U_TARGET_ACTION_ECONOMICS_RESULT.md`,
`ALL_BUY_ROLE_AUDIT.md`, and
`exploratory_2026-11-05/README.md`.

Production remains **NO-GO**.

## 2026-11-05 Stage V-AA update

- Stage V rejected the fixed 300-second taker fill-window model: historical
  +$300.51 but 94.84% coverage, forward -$64.66 at 29.55% coverage.
- Stage W tested event-first target-BUY replication with a fixed five-share
  request; it did not produce a promotable branch. See
  `stage_w_event_first_buy_2026-10-27_11-05/`.
- Stage X rejected the live-observable cheap-YES activity copy after the
  overlapping-window defect was corrected. Strict non-overlapping early/late
  results are **-$278.15 / +$209.69** for `size>5`, and
  **-$504.84 / -$11.24** for all sizes. Independent audits pass. Size bins
  flip sign, and no parameter is promoted. See `STAGE_X_RESULT.md`.
- Stage Y measured public activity latency: 73 target BUYs, activity-age
  p50/p90 **13.14s / 19.30s**, and 15/73 copyable within 1c. See
  `STAGE_Y_RESULT.md`.
- Stage Z measured Polygon `OrderFilled` latency: 142 target BUYs,
  chain-age p50/p90 **2.44s / 4.95s**, and 29/142 copyable within 1c.
  Copyability was unchanged at 5/23 on exact fills matched against Stage Y,
  despite an 11.19s median detection speedup. All copyable rows had a book
  timestamp at or after the fill block. See `STAGE_Z_RESULT.md`.
- Stage AA removed the unavailable freshness filter and tested target-owned
  taker YES below 0.30 at 2/5/30s. The 5s primary is 3,548 requests / 692 fills
  / **+$239.18 / +2.52c**, but event-mean CI is **[-$0.153, +$1.475]** and the
  later half has only **89.61%** settlement coverage. Fee stress remains
  positive but every CI crosses zero. Independent audits pass. This is
  exploratory only, not promotable. See `STAGE_AA_RESULT.md`.
- Production remains **NO-GO**.

- Stage AB reconstructed the earlier `2026-10-14..10-26` chain order lifecycle
  (84,200 target orders; 15,398 taker orders, all single-fill) and replayed the
  identical unfiltered taker cheap-YES rule. At 5s: 4,649 requests / 810 fills
  / **-$280.89 / -2.69c**, coverage 100%, CI **[-$0.694, -$0.149]**. Both
  chronological halves are negative. This rejects the Stage AA branch, whose
  later-window positive point estimate does not survive an earlier independent
  window. See `STAGE_AB_RESULT.md`.

### Stage AC — target vs copy attribution

Stage AC separates the exact Stage AA/AB unfiltered cheap-YES gap into
selection, share composition, and execution:

| window | target full | target on copy-filled requests | copy | selection gap | execution gap |
|---|---:|---:|---:|---:|---:|
| early 10/14–10/26 | **+$257.87** | **-$277.03** | **-$280.89** | **-$534.90** | **-$25.70** |
| late 10/27–11/03 | **+$470.86** | **+$316.86** | **+$239.18** | **-$154.00** | **-$29.29** |

The early copy sign reversal is therefore a **copyability/selection** issue,
not a slippage issue: the target itself is negative on the requests that
survive into copy fills. The same-fill execution gap is stable at roughly
`-0.25c` to `-0.31c` per copy share and fully negative in both windows, but it
is only a small part of the total gap. Target-full CIs cross zero in both
windows and target profits are tail-concentrated, so this does not promote a
target alpha claim.

Stage AC is post-hoc and has no promotion authority. Independent audit:
**277 checks, 0 failed**. See `STAGE_AC_RESULT.md` and
`stage_ac_target_vs_copy_attribution_2026-10-14_11-03/`.

### Stage AD — pre-signal book copyability

Stage AD tested whether the latest causal pre-signal book explains which exact
Stage AA/AB requests remain copyable after 5s. It added no gate or model.

- early 10/14–10/26: 4,649 signals; pre-book available for 3,553 (76.4%);
  810 copy-filled requests;
- late 10/27–11/03: 3,548 signals; pre-book available for 2,335 (65.8%);
  692 copy-filled requests;
- directionally replicated associations: larger `target_size` (SMD
  `+0.346/+0.534`, AUC `0.599/0.646`), lower YES ask/mid/bid, and narrower
  spread;
- depth and size/depth ratios are not stable in direction across windows;
- pre-book availability alone is not a gate: in the early window the target is
  still **-$277.03 / -2.04c** on the requests that become copy-filled.

The first run exposed and fixed a tombstone-age contamination bug: missing
pre-books had inherited raw ages up to 93,046s, polluting `pre_book_age`.
The regenerated feature now has exactly 3,553 / 2,335 usable observations and
zero missingness violations. The old `pre_book_age` association is discarded.

Stage AD is **DESCRIPTIVE_DIAGNOSTIC_ONLY**. Independent audit: **195 aggregate
checks + 206,426 row checks, 0 failed**. Do not add a price, spread, size,
depth, age, or availability gate. The next technical direction is target
pre-inclusion transaction/order observation. See `STAGE_AD_RESULT.md` and
`stage_ad_prebook_copyability_2026-10-14_11-03/`.

### Stage AE — pending target-order observability

Stage AE tested whether public Polygon pending blocks expose target-owned
`matchOrders` calldata before inclusion and whether the pre-inclusion CLOB book
preserves five-share/1c copyability.

- 60.4-minute read-only probe; **2,080** pending polls, **47,431** unique
  pending transactions, **3,204** decoded `matchOrders` transactions;
- **74** target events across **64** transactions, all reconciled to successful
  receipts and target `OrderFilled` logs;
- completeness scan found **254** mined target order fills, so pending coverage
  was only **74/254 = 29.1%**;
- first-seen to local receipt p50/p90 **2.03s / 6.71s**;
- pre-book fetch p50/p90 **0.90s / 0.93s**;
- pre-copyable **27/74 = 36.5%**, post-copyable **23/74 = 31.1%**;
- paired transitions: both **23**, pre-only **4**, post-only **0**, neither
  **47**;
- taker cheap-YES: only **5** observed, **1/5** copyable pre and post.

The pending channel is observable and auditable but incomplete, and it only
adds four pre-only copyable events. It does not justify a strategy or any new
gate. Next test: a lower-latency/complete pending transaction subscription
against the same mined-order denominator. See `STAGE_AE_RESULT.md` and
`stage_ae_pending_order_observability_2026-11-05T0640Z/`.

### Stage AF — WebSocket pending target-order observability

Stage AF ran a 60-minute, read-only comparison between full-transaction
`newPendingTransactions` WebSocket delivery and the unchanged Stage AE pending
block HTTP poll. Both channels used the same target, decoder, CLOB endpoint,
five-share/1c copyability rule, and independently re-fetched mined-order
denominator.

- WebSocket received **141,653 messages / 141,652 unique pending transactions**
  and decoded **8,926** unique `matchOrders` transactions on one connection;
- common mined denominator: **310 target orders**;
- WebSocket observed **277/310 = 89.35%** versus HTTP **105/310 = 33.87%**, a
  **+55.48 percentage-point** coverage gain;
- WebSocket-only: **173** orders; HTTP-only: **1**; missed by both: **32**;
- common-order WebSocket lead: p50 **0.676s**, p90 **1.643s**;
- first observation to local receipt: WebSocket p50/p90 **1.102s / 2.271s**,
  HTTP **2.035s / 6.399s**;
- WebSocket pre-copyable **43/277 = 16.67%**; only **3** were pre-only, and
  **29** of the 43 appeared only on WebSocket;
- the concurrent receipt watcher measured detection-to-pre-book p50 **0.908s**
  and only **0.193s** remaining before local receipt (**0.189s** for the 43
  pre-copyable orders). The earlier Stage AE sequential estimate of about 1.1s
  remaining was therefore too optimistic.

The protocol verdict is **WEBSOCKET_COVERAGE_IMPROVED**. Operationally this is
**COVERAGE_IMPROVED_BUT_REST_BOOK_LATENCY_BLOCKS_IMMEDIATE_COPY**: WebSocket is
a strong target-action observer, not yet a pre-inclusion trading path. The next
valid test is a pre-subscribed CLOB book cache over a pre-declared target-token
universe, followed by the unchanged copyability and local submission-latency
measurements. See `STAGE_AF_RESULT.md` and
`stage_af_comparison_20261105T0819Z/`.

### Stage AG — pre-subscribed CLOB book copyability

Stage AG replaced the per-signal REST book fetch with a pre-subscribed,
full-universe CLOB cache and tested the unchanged five-share/1c rule. It was a
61-minute read-only probe with zero submitted orders and only ephemeral
benchmark signatures.

- frozen universe: **6,814 tokens** in four shards; full prewarm **18.13s**;
- independently mined denominator: **157 target orders**; observed and
  receipt-reconciled **132/157 = 84.08%** (**109/124 maker**, **23/33 taker**);
- cache ready for **132/132** observed signals; **21** were copyable
  (**15.91%**, 10 maker / 11 taker);
- all 21 fit one-way and full-RTT arrival budgets; local build/sign/serialize
  p50/p90 **6.81ms / 7.96ms**, `/time` RTT p50/p90 **0.333s / 0.380s**;
- stable cache/REST agreement **1,463/1,464 = 99.93%**, with one unexplained
  stable-version mismatch; 153 mutated and 3 unavailable comparisons excluded;
- the market stream had **5 reconnect gaps** and zero parse errors; all 6,814
  tokens were ready again at completion;
- post-run universe fetch found **6,968 tokens** (198 added / 44 removed), but no
  added or removed token contained a signal or mined target fill.

The independent audit re-fetched the denominator and passed **41/41 checks**,
with **24/24** artifact hashes and **10/10** frozen source hashes. The verdict is
**`CACHE_PATH_FEASIBLE_DESCRIPTIVE`**. It removes the Stage AF REST-book
bottleneck for this sample but does not prove server acceptance, fill, queue
priority, PnL, or a production edge. Production remains **NO-GO**. See
`STAGE_AG_RESULT.md` and `stage_ag_cached_clob_copyability_20261105T1032Z/`.



## 2026-11-06 settlement readiness and API boundary

Stage AK records two concrete updates without changing the strategy:

- the pooled attribution audit is now reproducible through
  `scripts/audit_target_forward_resolution_attribution.py`; the canonical
  artifact passes 42 independent checks;
- the Stage AI visible-signal settlement refresher runs end to end with 4
  focused tests, but at `2026-11-06T01:17:37Z` all **40 / 40** conditions were
  still open, leaving **58 / 58** paper fills unresolved and the result
  **PNL_PENDING**.

Official Polymarket documentation confirms that order lookup and the user
stream require account authentication. The public wallet activity API does not
expose another wallet's placements, cancels, replaces, or queue position. Exact
maker lifecycle replication is therefore not possible with current public
data. See `STAGE_AK_VISIBLE_SETTLEMENT_READINESS.md`.


## 2026-11-06 Stage AL chain-observed paper copy

The formal read-only retry is **`DATA_INCOMPLETE`**. It started at
`2026-11-06T01:35:28Z` and stopped at `2026-11-06T02:11:03Z`, before the fixed
eight-hour window finished. The surviving partial has **104 signals / 20 paper
fills / 100 shares / $45.645 notional / $0.79957 fees**, covering **89 txs and
40 conditions**. Reject reasons were **79 slippage**, **4 cache-not-ready**, and
**1 insufficient depth**. No `SUMMARY.json` or final SHA manifest exists.

Do not use the partial as a completed strategy result or resume the same run
in place. A replacement requires a fresh preregistration after research is
explicitly resumed. The invalid 01:34Z launch had zero signals and remains
quarantined. This branch is a post-fill taker copy, not exact maker-queue
replication, and it never signs or submits an order.

See `STAGE_AL_RESULT_DATA_INCOMPLETE.md` and the preserved directory
`stage_al_chain_paper_copy_formal_20261106T0136Z/`.

### Continuous mission update — Cycle 76

H-062 found that one single conversion complement materially covers the
never-bought positive net-YES tail on the reused development cohort: 74
 evaluable events, **439/439 conditions**, **20,067.3003/20,067.3003 shares**,
and **22/22** independent audit checks. Exact tail equality is only **1/74** and
contiguity **7/74**, so the final residual is usually a proper non-contiguous
subset of a broader complement. This advances behavior provenance but is not
independent confirmation, causal intent, PnL, settlement or live readiness.
The next frozen behavior question is how the broader complement is reduced to
the observed tail by later actions.

### Continuous mission update — Cycle 77

H-063 found that every non-tail best-conversion complement condition on the
reused development cohort had an observable disposition: **148/224 MERGE** and
**76/224 DIRECT_BUY**, zero unexplained classes. This strengthens the inventory
mechanism but is ex-post. The next question is whether pre-conversion BUY/NO
inventory can identify the merge-versus-tail partition without leakage.

### Continuous mission update — Cycle 78

H-064 rejected the simple hypothesis that pre-conversion NO availability chooses
which complement conditions later merge. Overall accuracy was 75.11%, but
three-class macro recall was 0.58997 and MERGE recall was only **1/148**. The
next experiment measures post-conversion NO acquisition before merge, separating
static matching from a path-dependent fill process.

### Continuous mission update — Cycle 79

H-065 corrected the H-064 threshold to the actual first merge size and found a
near-total dependence on post-conversion NO acquisition: **1/148 pre-matched**,
**147/148 post-acquired**. The next experiment tests whether merges are the
mechanical full lesser-side match `min(YES, NO)`.

### Continuous mission update — Cycle 80

H-066 rejects deterministic full-min merge sizing: **108/148** exact matches,
**40** partial underfills, zero overfills. The next test checks whether partial
merges are consecutive batch slices that cumulatively consume the initial lesser
side.

### Continuous mission update — Cycle 81

H-067 preserved the exact-1e-6 rejection of batch completion: **0/40** partial
first-merge episodes completed before an inventory-changing action, with a
**20/20** outcome-blind audit. The post-result precision diagnostic separates
**37** tiny residuals (<=`0.000096` shares) from **3** material residuals
(`8.0`, `7.997906`, `4.997229`). H-068 will test the observed four-decimal
activity-size representation with one fixed rule; it will not relabel H-067 or
add a tolerance sweep.

### Continuous mission update — Cycle 82

H-068 tested the activity-size boundary with one frozen rule. All 40 partial
first merges joined uniquely and all activity sizes used at most four decimals;
**37/40 = 92.5%** reconciled after flooring the reconstructed lesser side to four
decimals. Three material residuals remain (`7.997906`, `8.0`, `4.997229`; sum
`20.995135`) and H-067's exact verdict is unchanged. The corrected independent
audit passed **22/22**, but it was written after output was visible and is not
outcome-blind. The failed first audit is preserved. Next: H-069 decodes the three
material first merges on-chain and follows their subsequent inventory paths.

### Continuous mission update — Cycle 83

Stage CJ closed at **224 windows / 19,258 rows / 0 failures**. The original
H-061 500-transaction budget stopped before conversion decode; H-061A preserved
that failure and changed only the pre-outcome RPC tx ceiling to 1,200. The same
cohort, rule, evaluator and gates then passed on **97 evaluable events**:
**590/590** tail conditions and **25,351.949/25,351.949** tail shares covered,
all gates true, corrected independent audit **40/40**. The audit is not
outcome-blind. This confirms structural conversion-tail provenance, not
conversion selection, execution, PnL or live readiness. Next: H-041/H-021 on
Stage CJ.

### Continuous mission update — Cycle 84

H-021 ran once on the closed Stage CJ cohort with the unchanged H-020 gates.
Decode was **1,021/1,021** and ledgers were **176/176** with zero errors and no
negative inventory. On the evaluable subset, **89** events had pre-operation
net-NO, **88/89 = 98.8764%** ended final net-YES, the event-bootstrap 95% lower
bound was **96.6292%**, and overall final net-YES was **126/127 = 99.2126%**.

The verdict is **DATA_INCOMPLETE**: **36** events contain unsupported `REDEEM`
activity (86 rows), and the frozen evaluator refuses to count them. The
independent audit passes **12/12** but is not outcome-blind. This is strong
conditional inventory-path evidence, not a causal policy or live-ready strategy.
Next: duplicate-aware H-061A sensitivity, then H-069.

### Continuous mission update — Cycle 85

H-061B tested the known clean-activity sensitivity on the *same* Stage CJ
cohort. The normalized input difference is **3 added actions / 0 effective
removals**; five TRADE `outcomeIndex` changes are presentation metadata. The
conversion decode is **993/993**, and the frozen replay remains supported:
**98 evaluable events**, **597/597 lower-bound tail conditions**,
**25,802.365400/25,802.365400 shares**, all three gates, and independent audit
**23/23**. H-061A remains unchanged at 97/590/25,351.949; H-061B is explicitly a
same-cohort sensitivity, not independent confirmation. Next: H-069's three
material merge residuals.

### Continuous mission update — Cycle 86

H-069 decoded the three H-068 material merge transactions. All **3/3** on-chain
amounts equal the activity sizes exactly, not the reconstructed lesser sides;
the residual persists to the first subsequent same-condition TRADE for all three
conditions, with no same-condition MERGE before close. Independent audit **14/14**.
This is development-reuse on-chain behavior evidence, not PnL or live readiness.
Next: H-070 offline `live_combined` paper/dry-run matrix.
