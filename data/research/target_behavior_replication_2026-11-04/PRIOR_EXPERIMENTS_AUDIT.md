# Prior Experiments Audit

- **Purpose:** explain why previous experiments did not replicate the target,
  and which parts remain usable as controls.
- **Production:** NO-GO.
- **Rule:** a failed strategy is not deleted; it is classified by what it
  actually tested.

## Summary table

| experiment family | what it actually tested | result | why it is not target replication |
|---|---|---|---|
| old 27-arm / static NO bands | fixed price/horizon bands | all terminal arms failed | target is state-dependent and event-level, not a static band |
| target-v4 / clean NO carry | high-priced NO carry | forward negative | target's NO carry is small and embedded in pair assembly; high-priced NO was not the target's main edge |
| b250 / at-cap pair completion | fixed pair completion variant | failed | one completion rule does not reproduce conversion, range selection, or residual choice |
| 120h combined finalists | q + low sleeves | both terminal FAIL | larger size, narrow universe, and no conversion-aware inventory |
| probability-side pair v1 | observed-price side mapping + pair cap | +$22.14 base, CI crosses zero, fee stress negative | range shape was close, but causal side choice was not reproduced and conversion/residual were missing |
| probability-side pair v2 | cycle-reset state machine | +$12.31, CI crosses zero, fee 0.5c negative | fixes a state-machine bug but still no conversion |
| probability-side pair v3 | v2 + model fair-value veto | +$7.04, CI crosses zero, fee negative | model veto is not target behavior; residual still negative |
| conversion-completed selected-range NO basket | copy conversion shape | **-$16.11** | copied the conversion operation but not selected-bucket residual selection |
| direct-pair control in conversion study | direct BUY pair assembly | +$56.50, CI crosses zero, top-5 62.2% | positive but not independent; not a full target path |
| target-like event-range pilot | top-5 market-implied range + pair cap | corrected +$4.84, CI crosses zero, fee negative | fixed top-5 is wrong; target `k` varies; conversion omitted |
| all-YES-first control | force YES first | +$28.74 base in one sample | side bias, not state-dependent target behavior; fee stress not validated |
| reward-aware maker | liquidity reward + rebate | DATA_BLOCKED; rebate ~$472 vs state loss ~-$3,671 | reward denominator unknown; subsidy cannot rescue negative residual |
| static top-5 selection | fixed five-bucket range | only 23.2% exact match to target in new analysis | target range size varies; top-5 is not the target rule |
| YES-first 10/15–21 sample | frozen but unrun | **SUPERSEDED / NOT RUN** | tests a merge-side policy, not target behavior |

## Detailed notes

### 1. Static NO bands and the 27-arm sweep

The old research searched adjacent price bands, sizes, horizons, and quote
improvements on overlapping windows. The forward terminal arms failed. The
deep-cause audit found:

- the selected NO band was already negative under the point-in-time weather
  model;
- forward fills had negative post-fill markout;
- pair completion and merge alone did not rescue the sign;
- the historical headline was inflated by unproven late prints and favorable
  outcome selection.

This family is not target replication because the target does not run a static
band. It selects a contiguous range and changes side/completion behavior based
on inventory and market state.

### 2. Probability-side pair v1/v2/v3

These are the closest prior experiments to the target's first-leg layer:

- contiguous range selection;
- observed-price side mapping (not a causal side model);
- pair-cost cap;
- cycle reset;
- settlement-only residual.

They reproduced the mechanical pair-assembly shape but failed net P&L after
fees and unresolved inventory. The event CIs crossed zero and concentration was
extreme. v2 and v3 reused the same sample, so they are diagnostics, not
independent confirmations.

What is reusable:

- range selection;
- observed-price side mapping (not a causal side model);
- pair-cost cap;
- cycle reset;
- event-level bootstrap.

What is missing:

- target `k` selection;
- conversion-aware inventory;
- selected-bucket residual choice;
- queue/adverse-selection model;
- target-like size and breadth.

### 3. Conversion-completed basket

This experiment correctly decoded NegRisk conversion and built a selected-range
NO basket. It lost **-$16.11**. The reason is important:

- conversion is value-neutral;
- the unselected YES tail paid zero;
- the completed basket had a negative pair floor;
- the strategy copied the conversion operation but not the target's
  selected-bucket residual selection.

Therefore, a conversion-only or merge-only strategy is not target replication.

### 4. Target-like event-range pilot

The pilot selected a fixed top-5 contiguous range at T-30h and simulated
direct-BUY pair assembly. The prereg-consistent result was **+$4.84**, with a
CI crossing zero and negative fee stress. Pair completion was high (79%), but
residual lost money.

The new selection analysis explains part of the problem: the target's range
size is not fixed at 5. The pilot's fixed top-5 rule matches the target's
selected set only 23.2% exactly in the 97-event sensitivity sample.

### 5. All-YES-first control

The all-YES-first control was positive in the 10/26–30 sample, but:

- it is a side control, not a full target policy;
- it reuses the same sample;
- it does not model conversion;
- fee and fill stress were not fully validated;
- the target mixes YES-first and NO-first buckets within 91.6% of events.

A side-biased rule is not a behavioral replication.

### 6. Reward-aware maker

The target earned meaningful rewards and rebates, but the local shadow arms'
formula rebates were far below their losses. The exact reward denominator
requires authenticated data. This line is DATA_BLOCKED, not a strategy.

### 7. New YES-first sample

`data/research/weather_range_yes_first_2026-10-15_21/` was frozen but never run.
It is now marked **SUPERSEDED / NOT RUN** because it is another merge-side
policy, not a target behavior replication. The frozen sample remains for
integrity and must not be used without a new explicit request.

## What survives

The following are evidence, not strategies:

- target selection is contiguous;
- target side is not explained by pre-trade mid; the observed-price mapping is non-causal;
- target pair cost <=1 is positive in aggregate;
- target conversion is selected-bucket inventory reshaping;
- target merge is capital recycling;
- target residual is tail-concentrated;
- target execution is materially better than our forward arms;
- target headline P&L is not durable-proven.

These are the inputs to a behavioral replication experiment, not a reason to
launch another merge arm.

---

## 2026-11-04 classification update

The Stage A exact static-range model is now classified as:

- **exploratory negative evidence**, not a strategy to restore;
- **closed** for PnL purposes;
- superseded as the first behavioral gate by an action-level replay hypothesis.

The reason is not that the exact gate was too strict. It is that the final
selected set is produced by a sequential BUY/completion/conversion/merge path,
so a single-time `k` model is the wrong object. The exact gate remains closed;
the new Stage B/C protocol is a different behavioral target.

The unrun `weather_range_yes_first_2026-10-15_21` sample remains
**SUPERSEDED / NOT RUN**. No old 27-arm, target-v4, failed b250, or terminal
120h finalist is restored.

## Stage C comparison — 2026-11-04

The new conditional action replay is not a revival of the old merge/pair
experiments.

| question | old merge/pair family | Stage C |
|---|---|---|
| starting point | chosen price band or basket | target's observed BUY/REDEEM stream |
| decision unit | static rule | inventory state at each observed endogenous action |
| MERGE role | proposed profit source | deterministic cleanup response |
| CONVERSION role | fixed basket shape | threshold-based inventory reshape |
| output | PnL headline | behavioral overlap and inventory path |
| promotion status | failed / rejected | exploratory, not promotable |

The result explains why the conversion-completed selected-range NO basket lost:
it chose a fixed index set without reconstructing the target's current NO
inventory. The target's conversion bits are the set of NO positions above a
chosen amount threshold, not a fixed top-price pair.

This does not reopen any old arm. It also does not authorize PnL. Stage B side
remains DATA_BLOCKED, and the temporal extension has only 12 clean events.

## Stage D comparison — 2026-11-04

The new execution pilot is not a revival of the old merge or pair-completion
families.

| question | old merge/pair family | Stage D |
|---|---|---|
| signal | chosen price band or static range | target's observed BUY fills |
| execution | assumed print-through / maker fill | delayed taker or print-based maker with depth |
| inventory | fixed pair completion | Stage C MERGE/CONVERSION rules |
| output | PnL headline | execution-aware PnL and event bootstrap |
| result | failed / rejected | unfiltered variants rejected; 1c filter near-miss |

The 1c slippage filter is a causal execution filter: copy only when our visible
execution price is within 1c of the target's observed fill. It produces a
positive in-sample point estimate (**+$346.51**, +0.77c/share) but fails fee
stress, event confidence, and the later-date extension.

This confirms that the remaining blocker is order-lifecycle/queue position, not
a missing price threshold or a missing merge rule.

## Stage E comparison — 2026-11-04

Stage E is not another price-band or merge experiment. It asks whether the
target's observed fill price is reachable by a delayed passive quote.

| question | Stage D maker | Stage E |
|---|---|---|
| quote price | current best bid at `t+30s` | target's observed fill price at `t+30s` |
| crossing rule | clamp to touch | reject if at/through ask |
| capacity | shared public-print haircut | same shared public-print haircut |
| 25% capture | -$1,101.97 (-4.47c) | -$799.30 (-3.44c) |
| 100% capture | not run | -$869.14 (-2.43c) |
| conclusion | rejected | rejected |

Target-price quoting improves the point estimate but does not change the sign.
Even the implausible 100% print-capture bound is negative. This rules out the
simple claim that a conservative queue haircut alone explains the failure.

## Stage F comparison — 2026-11-04

Stage F tests the fill-outcome interpretation rather than copying a side:

| question | Stage D/E | Stage F |
|---|---|---|
| side input | target's observed side | ignored; quote both sides |
| quote price | target price or best bid | current best bid on both sides |
| quote lifetime | 300 seconds | 8 hours, static |
| source requests | all target BUYs | first target BUY per condition |
| result | rejected | **-$158.77**, -2.28c/share, rejected |

Stage F had 1,360 filled quote requests, 346 events with fills, 100% settlement
coverage, and low concentration (top-5 event share 11.0%). It still lost, with
an event CI entirely below zero. The frozen protocol stopped the run before
fee stress or date extension.

This rules out the simple claim that the target's edge is just “quote both
sides and merge.” Static two-sided quotes are not enough; cancel/replace,
queue position, and adverse-selection control remain missing.

## Stage G comparison — 2026-11-04

Stage G added cancel/replace on every causal book update:

| protocol | fills | net | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| Stage F static two-sided, 8h | 1,360 | -$158.77 | -2.28c | [-$0.88, -$0.10] |
| Stage G dynamic two-sided, book refresh | 15,522 | -$143.11 | -0.338c | [-$1.15, +$0.45] |

Dynamic refresh improved unit economics materially but did not cross zero.
The result is **REJECTED**, not DATA_BLOCKED: any-book coverage was 82.9%,
settlement coverage 100%, and fills were abundant. The remaining gap is
inventory-aware quote sizing, queue position, and account-level cancel/replace,
not a missing merge rule.

## Stage H comparison — 2026-11-04

Stage H added inventory feedback to Stage G:

| protocol | fills | BUY shares | net | unit edge | event CI95 |
|---|---:|---:|---:|---:|---:|
| Stage G dynamic | 15,522 | 42,311.69 | -$143.11 | **-0.338c** | [-$1.15, +$0.45] |
| Stage H inventory-aware | 10,957 | 28,120.02 | -$239.11 | **-0.850c** | [-$0.88, -$0.24] |

The one-lot cap reduced fills and peak capital but worsened unit economics. This
is consistent with the inventory-constraint literature: tighter inventory
limits can force worse execution/regret. It does not establish a better cap.

The public-tape-only quote family is exhausted. Further cap/refresh/offset
tuning would be sample fitting.

## Stage I comparison — 2026-11-04

Stage I used a conservative FIFO queue-ahead model instead of a fixed haircut:

| protocol | fills | net | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| Stage G dynamic, 25% haircut | 15,522 | -$143.11 | -0.338c | [-$1.15, +$0.45] |
| Stage I dynamic, FIFO queue-ahead | 4,714 | -$177.15 | -0.796c | [-$1.02, +$0.14] |

The FIFO model cut fills by about 70% and worsened unit economics. The
remaining fills were adversely selected. This is the strongest evidence that a
more optimistic fill haircut was not hiding a positive public-tape strategy.
Public-tape-only execution replication is exhausted.
