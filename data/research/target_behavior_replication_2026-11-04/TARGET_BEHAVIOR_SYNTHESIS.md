> **PARTIALLY SUPERSEDED (2026-11-05f).** Stage-T figures below based on the
> old event-date sample are historical. The current signal-date + exact-outcome
> union result is **2,108 signals / 398 fills / 5,277.295429 shares /
> +$305.349 at fee=0 / +5.786c**, with **95.0%** settlement coverage and
> event CI **[$0.0205, +$1.6953]**. Its verdict is
> **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO**, not promotable; at 0.5c fee it is
> +$278.963 / +5.286c with CI [-$0.0435, +$1.6221]. The forward 2026-11-04
> slice remains **DATA_BLOCKED** at **10.2564%** coverage and 82 fills. See
> `STAGE_T_RESULT.md` and the current union package. Production remains
> **NO-GO**.

# Target Behavior Synthesis

- **Target:** `0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Mode:** read-only behavioral synthesis.
- **Production:** NO-GO.
- **Evidence class:** target activity, decoded conversions, event metadata, and
  local book tape. This is not an account-confirmed live fill ledger.

## 1. Executive description

The strongest description supported by the evidence is:

> A ladder-selecting, conversion-heavy pair-assembly desk that acquires small
> first legs at either extreme of the side-price distribution, completes pairs through direct
> opposite buys and conversion-created inventory, merges quickly to recycle
> capital, and carries a selected residual to settlement.

The target is **not**:

- a static NO-band trader;
- a pure merge arbitrage desk;
- a cheap-YES directional trader;
- a pure weather forecast model;
- a market maker whose full order lifecycle is observable from public trades.

The observed economics have three layers:

1. **pair lock** — broad-based but thin;
2. **clean NO carry** — small and relatively persistent;
3. **residual outcome selection** — large upside, tail-concentrated, and not
   causally identified.

## 2. Economic scale and durability

From the lifetime closed/open snapshot audit:

| metric | result |
|---|---:|
| defensible economic P&L range | **+$31.7K to +$33.6K** |
| six-month all-mark total | **+$33,644.22** |
| after removing top 1% conditions per month | **-$21,799.09** |
| after removing top 5% conditions per month | **-$125,569.23** |
| strict clean single-leg NO 0.80–0.95 settlement | **+$8,220.80 / +7.23c/share** |
| target's own realized P&L in that band | **+$2,366.01 / +2.08c/share** |
| pair lock, six months | **+$78,988**, positive in 6/6 months |
| paired residual, six months | **+$84,372**, approximately 95% from top 5% conditions |

The headline is real on the snapshots but not durable-proven. The repeatable
core is small. Most of the headline upside is residual/tail selection.

## 3. Event-level geometry

Primary continuous lifecycle sample:

- 392 city-date events, 49 cities, 8 dates (2026-10-14 through 2026-10-21);
- 2,195 resolved conditions with target BUY and definite settlement;
- median first entry **39.80h** before resolution;
- 75.85% of first entries are **24–48h** before resolution;
- median traded conditions per event **5** (p90 7), from a median 11-bucket
  ladder;
- 94.90% of selected bucket sets are contiguous;
- 91.58% of events mix YES-first and NO-first buckets.

Direct two-sided BUY completion:

- 1,678 / 2,195 = **76.45%**.

Any MERGE:

- 1,880 / 2,195 = **85.65%**.

Conversion-supported completion lower bound:

- 697 / 2,195 = **31.75%**.

MERGE timing:

- when first MERGE follows the first opposite BUY, median **1.6 minutes**;
- 77.2% within 15 minutes;
- 85.0% within 1 hour.

The target is constructing an event-level portfolio, not making independent
single-bucket bets.

## 4. Selection layer

### 4.1 Target range is contiguous

In the 9-window pair-selection sample:

- 385 / 404 numeric events = **95.3%** contiguous;
- median selected buckets = **5**;
- median selected span ≈ 54.55% of the full ladder.

In the new decision-time selection analysis:

- 97 events at >=50% book coverage;
- target selected set contiguous in **99.0%**;
- target range size distribution: mostly 4–6, with 5 most common.

### 4.2 Top-k by market-implied YES mid is a strong baseline

Using the target's own range size `k` and the causal decision-time YES mid:

| sample | events with complete candidate | exact match | mean IoU | target bucket coverage |
|---|---:|---:|---:|---:|
| >=70% book coverage | 33 | **78.8%** | **0.929** | **95.7%** |
| >=50% book coverage | 56 | **69.6%** | **0.883** | **92.3%** |

Fixed top-5 is much worse:

| sample | exact match | mean IoU | target coverage |
|---|---:|---:|---:|
| >=50% book coverage | **23.2%** | 0.799 | 90.6% |

The missing variable is `k`, not the direction of the window.

### 4.3 The target range covers most of the market-implied mass

For 44 events with complete target-range mids:

| target range size | events | median target YES mass | median fraction of total YES mass |
|---:|---:|---:|---:|
| 3 | 3 | 0.98 | 96.0% |
| 4 | 21 | 0.996 | 97.3% |
| 5 | 15 | 1.000 | 97.6% |
| 6 | 4 | 1.007 | 97.3% |
| 7 | 1 | 1.008 | 99.7% |

Overall median target mass fraction: **97.4%**; p10 95.0%, p90 99.4%.

But “smallest window covering 95% mass” is not the target's rule: it matched
only 32.8% exactly with `k` restricted to 4–6. The target's window is not just
the smallest mass-covering window; it is a top-k window with a k selected by
another state variable.

### 4.4 What remains unknown

- What determines `k` (4, 5, 6, or 7)?
- Is `k` a function of market-implied entropy, weather uncertainty, city, time,
  or available depth?
- Does the target choose the range at one decision time or revise it over time?
- Does the target include a bucket because it expects to trade it, or because
  it needs it for conversion/merge inventory?

These questions must be answered before a full policy replay.

## 5. First-leg layer

### 5.1 The observed-price side mapping is not causal

On 2,719 resolved conditions in the 9-window pair-selection file, the mapping
“buy YES if the observed first fill price <= 0.50, otherwise NO” matches the
target's observed first side in **94.96%** of rows.

This is a **price-side consistency identity**, not evidence that the target
buys the cheaper side. The observed fill price already contains the side: a NO
buy at 0.80 and a YES buy at 0.20 both satisfy the mapping without using any
pre-trade information.

A causal replay on 800 conditions from 2026-10-24..26 used the latest YES mid
at or before the first BUY. The rule “YES if pre-trade YES mid <= 0.50, else
NO” matches only **50.9%** of 639 covered rows. The target's side choice is not
explained by mid alone.

By observed first-price band:

| first price band | rows | observed-price mapping match |
|---|---:|---:|
| 0.0–0.1 | 416 | 100% |
| 0.1–0.2 | 298 | 100% |
| 0.2–0.3 | 133 | 100% |
| 0.3–0.4 | 169 | 98.2% |
| 0.4–0.5 | 126 | 79.4% |
| 0.5–0.6 | 164 | 51.8% |
| 0.6–0.7 | 214 | 87.9% |
| 0.7–0.8 | 229 | 98.7% |
| 0.8–0.9 | 264 | 100% |
| 0.9–1.0 | 397 | 100% |

The target buys YES at low YES prices and NO at high NO prices. That is an
extreme-side pattern, but the side decision remains state-dependent and is not
recovered from the pre-trade mid. See `FIRST_LEG_SIDE.md`.

### 5.2 First-leg economics are state-dependent

From the 9-window attribution:

| first-side state | n | completion | pair lock | residual | total | unit edge |
|---|---:|---:|---:|---:|---:|---:|
| NO 0.50–0.70 | 352 | 94.9% | +$440.31 | -$1,349.45 | **-$909.15** | -1.701c |
| NO 0.80–0.90 | 294 | 87.8% | -$14.48 | +$718.76 | **+$704.28** | +1.646c |
| NO 0.95–1.00 | 337 | 22.6% | -$165.77 | +$622.53 | **+$456.76** | +2.308c |
| YES 0.05–0.10 | 178 | 85.4% | +$171.26 | +$245.76 | **+$417.02** | +1.931c |
| YES 0.30–0.50 | 234 | 91.5% | +$305.63 | +$95.58 | **+$401.21** | +1.200c |
| YES 0.50–0.70 | 53 | 88.7% | +$17.72 | -$247.71 | **-$229.99** | -3.587c |

The same price band has different meaning depending on whether the leg is an
opening leg, a completion leg, or a residual carry. Price alone is not the
policy state.

## 6. Completion, conversion, and merge

### 6.1 Direct completion

- 1,678 / 2,195 conditions have a direct opposite BUY.
- Pair cost <= 1 conditions are strongly positive:
  - 1,399 conditions;
  - pair lock **+$3,158.31**;
  - residual **+$492.56**;
  - total **+$3,650.87**;
  - **+1.733c/share**.
- Pair cost > 1 conditions are negative:
  - 631 conditions;
  - pair lock **-$1,539.48**;
  - residual **-$811.41**;
  - total **-$2,350.89**;
  - **-2.282c/share**.

Pair-cost discipline is real, but pair lock itself is thin.

### 6.2 Conversion is pervasive and selected-bucket-specific

From 3,581 decoded conversion contexts across 413 events:

- 93.5% are `k=2` conversions;
- bits inside the target's traded bucket set: **3,581 / 3,581**;
- selected NO inventory present before conversion: **3,581 / 3,581**;
- complement NO inventory present before conversion: 2,039 / 3,581;
- complement YES inventory present before conversion: 3,430 / 3,581;
- minted YES shares: **215,441.67**;
- merges within 1h: 1,613 conversions / 27,873.55 shares;
- merges within 6h: 3,062 conversions / 128,843.64 shares;
- selected-bucket share of post-conversion merges: **100%**.

Residual composition:

| class | YES shares | NO shares | YES value | NO value |
|---|---:|---:|---:|---:|
| selected conversion bit | 37,120.34 | 1,045.32 | $3,518.67 | $3,742.97 |
| selected other | 59,140.15 | 30.52 | $345.53 | $251.86 |
| unselected | 126,154.63 | 0.00 | **$0.00** | $0.00 |

Conversion is not independent alpha. It is a selected-bucket inventory
reshaping operation. The naive “convert to mint the unselected YES tail” basket
lost money because the target does not hold that tail; it keeps selected-bucket
residual.

### 6.3 Conversion bit choice is state-dependent

Our additional analysis of 3,040 two-bit conversion contexts:

| property | share |
|---|---:|
| both bits first-side NO | 60.3% |
| one NO, one YES | 33.8% |
| both bits first-side YES | 6.0% |
| most common selected-range position pair `(1,3)` | 24.0% |
| exact match to two lowest pair-cost buckets | 2.5% |
| exact match to two highest first-price buckets | 20.7% |

No simple price threshold reproduces conversion bit choice. The rule is
inventory- and merge-feasibility-dependent.

## 7. Residual and tail concentration

Lifecycle sample:

- pair lock **+$1,486.76**;
- residual **+$427.20**;
- total **+$1,913.96**;
- unit edge **+0.620c/share**;
- event bootstrap total CI **+$932.65 to +$2,939.94**;
- top 5% events by total = **85.3%** of total;
- top 10% events by total = **117.6%** of total.

The residual is not a generic edge. It is outcome-dependent and concentrated.

## 8. Execution gap

The forward failure audit compared target fills with our q8590 forward arm:

| metric | target | q8590 forward |
|---|---:|---:|
| mean mid minus fill | **+1.61c / +1.96c** | +1.55c |
| post-fill 10m markout | **+0.80c** | -0.94c |
| post-fill 1h markout | **+0.40c** | -2.03c |
| pickoff 10m / 1h | **20.8% / 30.1%** | 42.1% / 49.2% |
| pair completion | **74.7%** | 20.8% |
| merge / buy shares | **24.4%** | 4.6% |
| median fill size | **5 shares** | 19.85 shares (q sleeve) |

The target is not simply “better at merging.” It receives less informed, smaller
flow and has materially better post-fill markouts. Public activity does not
reveal order submission, cancellation, or queue position, so this is not yet
reproducible.

## 9. Behavioral replication target

A faithful replication should be evaluated in this order:

1. **Selection:** can we predict the target's range and `k`?
2. **Side and timing:** can we reproduce the first-leg side, size, and entry
   horizon?
3. **Completion:** can we reproduce direct completion, conversion, and merge
   timing?
4. **Inventory path:** does the simulated inventory vector track the target's?
5. **Execution:** can we obtain fills at comparable prices and markouts?
6. **Economics:** only then evaluate P&L after fees, unresolved inventory, and
   concentration.

The next experiment must not start at step 6. The exact static-range selection
model has already failed (`STAGE_A_RESULT.md`); the final set is produced by a
sequence of actions. The causal pre-trade-mid side rule is also only **50.9%**
on the extended sample, and an exploratory mid + prior-inventory model reaches
only **56.7%** on the 10/24–26 holdout. The observed `first_side` is more likely
a fill outcome than a freely chosen side label. See `SIDE_IS_FILL_DETERMINED.md`.

## 10. Stage C conditional action result — 2026-11-04

A new P&L-free replay treats observed BUYs and REDEEMs as exogenous and tests
whether endogenous MERGE/CONVERSION actions are reproducible from the current
inventory vector.

Sample and integrity:

- 431 inventory-complete target events from 2026-10-14..21;
- **417** events reconcile their full action replay to the ledger's final
  YES/NO balances within `1e-4` shares;
- 14 non-reconciled events are excluded rather than patched;
- 2,253 selected conditions, 1,670 both-sided conditions, 15,081 MERGE actions,
  and 3,463 CONVERSION actions.

Rules tested:

- MERGE the condition with the largest matched YES/NO inventory, sweeping the
  full matched amount, once matched inventory is at least 1 share;
- CONVERT all NO positions above a chosen amount threshold, where the threshold
  maximizes immediate post-conversion mergeable inventory;
- conversion amount equals the minimum NO balance in the selected set.

Results (all 417 evaluable events):

| metric | result |
|---|---:|
| pair completion | **74.1%** |
| MERGE / BUY shares | **37.2%** |
| MERGE exact (condition + size) | **91.1%** |
| CONVERSION index-set exact | **83.4%** |
| CONVERSION amount exact | **80.6%** |
| CONVERSION k exact | **83.4%** |
| endogenous action type | **99.8%** |
| post-conversion selected-bucket merge share | **100.0%** |
| conditional inventory-path cosine | **99.88%** |

The post-hoc validation split (149 events) is similar:

- MERGE exact: **90.6%**;
- CONVERSION bit exact: **83.3%**;
- inventory-path cosine: **99.86%**.

This is the strongest evidence so far that the target's MERGE/CONVERSION path
is inventory-state dependent rather than a static price-band or fixed-basket
policy. It does **not** identify the first-leg side, fill arrival, queue
position, execution quality, or PnL.

A 2026-10-22..24 temporal extension produced only 12 fully reconciled events
out of 82. Among those 12, CONVERSION bit exact was 83.5% and inventory-path
cosine 99.72%, but the extension is **DATA_BLOCKED_INSUFFICIENT_CLEAN_EVENTS**
and is not independent confirmation.

Artifacts:

- `STAGE_C_RESULT.md`
- `stage_c_action_sequence/`
- `stage_c_action_sequence_extension_2026-10-22_24/`
- `scripts/target_action_sequence.py`
- `scripts/test_target_action_sequence.py`

The exact Stage C result is exploratory and not promotable. Stage B side
remains DATA_BLOCKED; Stage D/E were run only as exploratory execution
diagnostics and were not promoted.

## 11. Stage D execution pilot — 2026-11-04

Stage C established that the target's endogenous inventory actions are
reproducible. Stage D asks whether the observed BUY stream still makes money
when copied with a realistic execution delay and visible depth.

Sample: 2026-10-14..21, 431 inventory-complete events, 59,342 target BUY
signals, 38,163 signals with a causal book at `t+30s` (64.3%).

Results:

| protocol | fills | net worst | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| taker, 30s delay, no slippage filter | 37,050 | **-$5,796.97** | **-3.16c** | [-$15.77, -$10.88] |
| maker, 30s delay, 25% queue haircut | 6,978 | **-$1,101.97** | **-4.47c** | [-$3.72, -$1.52] |
| taker, 1c max slippage | 6,424 | **+$346.51** | **+0.77c** | [-$0.80, +$2.15] |
| taker, 1c slippage + 0.5c fee | 6,424 | **+$122.69** | **+0.27c** | [-$1.33, +$1.62] |
| taker, 1c slippage + 1c fee | 6,424 | **-$101.13** | **-0.23c** | [-$1.86, +$1.11] |
| taker, 1c slippage, 2026-10-22..24 | 980 | **-$139.92** | **-2.02c** | [-$4.33, +$0.46] |

The target's own exact activity P&L on the same eight windows is **+$1,449.98**
(+0.47c/share) across 306,610 BUY shares. Our unfiltered taker copy loses
**-$5,796.97** and the maker copy loses **-$1,101.97**. The execution gap
dominates.

These are corrected print-level results. Earlier Stage D numbers are
superseded because maker fills were applied before their public prints and
public print/depth capacity was double-counted across overlapping orders.

The 1c slippage-filtered taker copy is an in-sample near-miss: positive point
estimate, low concentration, but a CI crossing zero, negative at 1c fee, and
negative on the later-date extension. It is **not promotable**.

The 2c and 0.5c slippage variants are also positive point estimates but have
CIs crossing zero. The first-buy-only diagnostic has only 279 fills and 45%
request coverage, so it is DATA_BLOCKED.

Artifacts:

- `STAGE_D_RESULT.md`
- `stage_d_fill_copy_2026-10-14_21/`
- `stage_d_fill_copy_slip1c_2026-10-14_21/`
- `stage_d_fill_copy_slip05c_2026-10-14_21/`
- `stage_d_fill_copy_slip2c_2026-10-14_21/`
- `stage_d_fill_copy_slip1c_fee05c_2026-10-14_21/`
- `stage_d_fill_copy_slip1c_fee1c_2026-10-14_21/`
- `stage_d_fill_copy_slip1c_2026-10-22_24/`
- `stage_d_maker_copy_2026-10-14_21/`
- `stage_d_maker_copy_slip1c_2026-10-14_21/`
- `scripts/target_fill_copy_backtest.py`
- `scripts/test_target_fill_copy_backtest.py`

Stage D does not authorize PnL, paper, or live. The missing variable is
order-lifecycle/queue position, not another price threshold.

## 12. Stage E target-price passive quote replay — 2026-11-04

Stage E isolated the execution-price question. Instead of quoting at the
current best bid, it placed a passive quote at the target's observed fill price
after the same 30-second delay, rejected quotes that crossed the current ask,
and retained the shared public-print capacity model.

Results on 2026-10-14..21:

| protocol | fills | net worst | unit edge | event CI95 |
|---|---:|---:|---:|---:|
| target price, 25% print capture | 6,559 | **-$799.30** | **-3.44c** | [-$2.94, -$0.86] |
| target price, 100% print capture | 7,891 | **-$869.14** | **-2.43c** | [-$3.37, -$0.68] |

The 100% variant is an implausible capacity upper bound, not an executable
strategy. Both variants are negative. The 2026-10-22..24 extension produced
849 fills and **-$50.40** (-1.64c/share), but is DATA_BLOCKED by fill count.

Target-price quoting improves on the best-bid maker result, but it does not
close the sign. The remaining gap is not explained by the queue haircut alone;
selection, queue priority, cancel/replace, and adverse selection remain
unidentified. Stage E is **REJECTED** and does not authorize paper or live.

Artifacts:

- `STAGE_E_RESULT.md`
- `stage_e_target_price_quote_2026-10-14_21/`
- `stage_e_target_price_quote_upper_bound_2026-10-14_21/`
- `stage_e_target_price_quote_2026-10-22_24/`
- `LITERATURE_QUEUE_FILL_2026-11-04.md`

## 13. Stage F conditional two-sided quote replay — 2026-11-04

Stage F tested the fill-outcome interpretation directly. For each target first
BUY per condition, it ignored the observed side and quoted both YES and NO at
the current best bid after 30 seconds. Quotes rested for 8 hours, used 25%
shared print capacity, and applied the Stage C inventory rules.

Results:

- 2,333 source first-buy requests;
- 2,102 quote requests with a causal book;
- 1,360 filled quote requests and 2,781 fill events;
- 346 events with fills;
- BUY shares 6,962.84; BUY cost $3,290.90;
- MERGE / BUY shares 21.9%; CONVERSION actions 85;
- net **-$158.77**; unit edge **-2.28c/share**;
- event CI95 **[-$0.88, -$0.10]**;
- settlement coverage 100%; top-5 event share 11.0%.

The sample, fill-count, and coverage gates passed, but the economic gate failed.
Per the frozen protocol, no fee stress or later-date tuning was run. Stage F is
**REJECTED**.

Artifacts:

- `STAGE_F_PROTOCOL.md`
- `STAGE_F_RESULT.md`
- `stage_f_two_sided_quote_2026-10-14_21/`

## 14. Stage G dynamic two-sided quote replay — 2026-11-04

Stage G added book-update refresh to the Stage F two-sided quote model. The
target still supplies the selected condition, first-entry time, and first size;
the observed first side is ignored.

Results:

- 2,333 source first-buy conditions; 431 source events;
- 1,934 conditions with any causal book update (82.9%);
- 237,336 quote updates; 15,522 filled quote events;
- 1,719 filled source conditions; 387 events with fills;
- net **-$143.11**; unit edge **-0.338c/share**;
- event CI95 **[-$1.15, +$0.45]**;
- settlement coverage 100%; top-5 event share 17.0%; peak capital $70.18.

Dynamic refresh materially improved the unit edge versus static Stage F
(-2.28c to -0.338c), but the primary base case remained negative. Per the
frozen protocol, no fee stress or extension was run. Stage G is **REJECTED**.

Artifacts:

- `STAGE_G_PROTOCOL.md`
- `STAGE_G_RESULT.md`
- `stage_g_dynamic_two_sided_quote_2026-10-14_21/`
- `scripts/target_dynamic_maker_replay.py`
- `scripts/test_target_dynamic_maker_replay.py`

## 15. Stage H inventory-aware dynamic quote replay — 2026-11-04

Stage H added inventory feedback to Stage G: each side was capped at one
target-size lot of current open inventory, with Stage C actions applied
immediately after every fill.

Results:

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 238,387 quote updates; 10,957 filled quote events;
- 1,690 filled source conditions; 387 events with fills;
- net **-$239.11**; unit edge **-0.850c/share**;
- event CI95 **[-$0.88, -$0.24]**;
- settlement coverage 100%; top-5 event share 11.2%; peak capital $41.88.

The inventory cap reduced fills and capital but worsened unit economics versus
Stage G. Stage H is **REJECTED**. The public-tape-only quote-replay family is
exhausted; further quote caps or refresh intervals would be sample tuning.

Artifacts:

- `STAGE_H_PROTOCOL.md`
- `STAGE_H_RESULT.md`
- `stage_h_inventory_aware_quote_2026-10-14_21/`
- `scripts/target_inventory_maker_replay.py`
- `scripts/test_target_inventory_maker_replay.py`

## 16. Stage I FIFO queue-ahead dynamic quote replay — 2026-11-04

Stage I replaced the fixed 25% haircut with a conservative FIFO queue-ahead
model: our order sits behind displayed best-bid depth, and a print fills only
the excess over that queue.

Results:

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 237,336 quote updates; 4,714 filled quote events;
- 1,367 filled source conditions; 376 events with fills;
- net **-$177.15**; unit edge **-0.796c/share**;
- event CI95 **[-$1.02, +$0.14]**;
- settlement coverage 100%; top-5 event share 14.9%; peak capital $99.47.

The FIFO model cut fills by about 70% versus Stage G but remained negative.
The remaining fills were adversely selected. Stage I is **REJECTED**. The
public-tape-only target execution replication family is exhausted.

Artifacts:

- `STAGE_I_PROTOCOL.md`
- `STAGE_I_RESULT.md`
- `stage_i_fifo_queue_quote_2026-10-14_21/`
- `scripts/target_queue_maker_replay.py`
- `scripts/test_target_queue_maker_replay.py`

## 17. Stage O maker quote topology — 2026-11-05

Stage O measured the target's observed BUY fill price against causal book
snapshots. On 2,506 window-first conditions, pre-fill quote coverage was 66.0%
and post-fill coverage was 66.8%.

Among 1,653 valid pre-fill snapshots:

- 17.1% below bid;
- 39.7% at bid;
- 20.4% inside spread;
- 18.7% at ask;
- 4.1% above ask.

The corrected per-transaction role split is the important result:

| role | signals | pre valid | at/below bid | inside spread | at/above ask |
|---|---:|---:|---:|---:|---:|
| maker | 1,512 | 924 | **74.4%** | 23.1% | **2.6%** |
| taker | 658 | 404 | 6.4% | 17.6% | **76.0%** |
| missing | 336 | 325 | 69.5% | 16.3% | 14.2% |

For maker-role signals with a book no older than 30 seconds, 168 valid
signals were **81.0% at or below bid**, **64.3% exactly at bid**, 16.7% inside
the spread, and only **2.4% at or above ask**. Taker signals were **71.8% at
or above ask** in the same fresh-book window.

This confirms two distinct execution branches. A delayed taker copy is
structurally mismatched with the maker branch. It does not reveal order
placement or queue priority. See `STAGE_O_RESULT.md`.

## 18. Stage P true first-buy history — 2026-11-05

The old Stage L "first buy" was the first buy observed in the supplied window.
Using all local activity captures, 330 / 2,506 window-first conditions had an
earlier observed BUY; 156 were on 2026-10-26 and 174 on 2026-10-27.

The true-first sample inside the signal window is 2,176 conditions. Under the
same frozen 30-second causal taker-copy model, it produced 316 fills and
2,040.23 shares, net **-$29.27** and **-1.43c/share**. The select-only control
was identical, so MERGE/CONVERSION did not rescue it.

Corrected role attribution under the same model:

| role | fills | shares | net | unit | request coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---|---|
| maker-only | 207 | 981.06 | -$4.678 | -0.477c | 62.37% | [-$0.120, +$0.093] | REJECTED |
| taker-only | 107 | 1,054.14 | -$24.935 | -2.365c | 63.37% | [-$0.219, +$0.066] | REJECTED |

Both branches lose; the taker branch loses more per share. See
`STAGE_P_RESULT.md`.

## 19. Stage Q order lifecycle — 2026-11-05

The corrected `OrderFilled` role rule is:

- `maker=target, taker=exchange` -> target-signed taker order;
- `maker=target, taker=other` -> target maker order;
- `maker=other, taker=target` -> counterparty maker order, not a target order
  hash.

For 2026-10-27..11-03, the corrected population contains 44,560 target-owned
orders = **34,946 maker + 9,614 taker**, and 46,065 target-order fills =
**36,451 maker + 9,614 taker**. The 2,069 counterparty taker fills are not
counted as target orders. Target-order shares are 161,496.856796 maker and
92,448.656599 taker.

- 43,133 orders (96.80%) had one observed fill;
- 1,427 orders (3.20%) had multiple fills;
- all multi-fill orders were maker orders; taker orders were single-fill;
- 899 / 1,427 multi-fill orders had exactly constant fill price;
- multi-fill duration median **1s**, p90 **27.4s**, p95 **84s**, max **251s**;
- maximum within-order price change was **0.0000217**.

Per-fill price reconciliation matched 48,133 / 48,134 fills; the one mismatch
was resolved by same-tx/side VWAP, leaving zero unresolved mismatches.

This closes the "observe a target fill, then place a passive copy" branch:
96.8% of target-owned orders have no second fill, and the remaining maker
orders finish far too quickly for a delayed follower. See `STAGE_Q_RESULT.md`.

## 20. Stage R original order parameters — 2026-11-05

The `matchOrders` calldata audit decoded 4,881 transactions and reconciled
3,427 sampled orders: all 1,427 multi-fill orders plus 250 deterministic
single-fill orders per day.

| role | orders | exact full | partial | fill fraction p50 | signed age p50 | original shares p50 | target fee |
|---|---:|---:|---:|---:|---:|---:|---:|
| maker | 2,997 | 2,115 | 882 | 1.0 | 38.677s | **5.0** | 0 |
| taker | 430 | 237 | 193 | 1.0 | 2.297s | **8.0** | 4.97482 |

All 3,427 orders matched on hash, fill amount, fee, condition, token, side, and
role. Maker original shares are fixed at **5.0** (min/p50/max). Taker original
shares are variable. A signed timestamp is not a submission timestamp, and
partial fills are not evidence of cancellation. See `STAGE_R_RESULT.md`.

## 21. Stage S maker-only target-price quote — 2026-11-05

Stage S applied one fixed passive quote protocol to the corrected role groups:
30-second delay, quote at the target's observed fill price and size, first
causal book, 300-second maximum wait, 25% shared-print capture, zero fee, and
corrected per-transaction roles.

| scenario | fills | shares | net | unit | request coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---|---|
| all | 151 | 546.77 | -$3.263 | -0.597c | 62.78% | [-$0.079, +$0.061] | REJECTED |
| maker | 123 | 379.86 | -$1.512 | -0.398c | 62.37% | [-$0.066, +$0.055] | REJECTED |
| taker | 28 | 166.91 | -$1.751 | -1.049c | 63.37% | [-$0.070, +$0.058] | REJECTED |
| missing | 0 | 0.00 | $0.000 | n/a | 100% | [0, 0] | DATA_BLOCKED |

The select-only control produced identical scenario summaries; MERGE/CONVERSION
recorded zero actions. The negative result is therefore not a MERGE artifact.
The first implementation peaked at 3.41 GB RSS; filtering prints to the signal
assets/time window and deduplicating history rows while streaming reduced
peak RSS to 1.09 GB without changing the result hash. See `STAGE_S_RESULT.md`.

## 22. All-buy role sample — 2026-11-05

A deterministic 1,000-transaction sample of all target BUYs produced:

- 772 maker transactions;
- 228 taker transactions;
- 0 both maker/taker transactions;
- 1,149 matching OrderFilled events.

The earlier "959 maker / 41 both / 0 pure taker" result was a role-topic bug.
See `ALL_BUY_ROLE_AUDIT.md` and
`order_role_audit_2026-11-05_corrected/all_buy_sample1000.json`.

## 23. Exploratory event-ladder and pair screens — 2026-11-05

Two mechanisms were screened after the fill-following branch was closed.

### Event-level contiguous top-5 ladder

Signal: first target BUY in an event. At signal +30s, select the best
contiguous 5-bucket window by causal YES mid and quote both sides at best bid
with FIFO queue-ahead.

- 2026-10-15..21: 43 selected events, 453 fills, **-$46.75**, -2.40c/share;
- 2026-10-27..11-03: 84 selected events, 746 fills, **-$148.99**,
  -4.77c/share, event CI entirely below zero.

### Target-price paired maker

Signal: target first BUY side and price. At signal +30s, quote the target side
at its observed price and the opposite side at `1 - price - 0.01`, with 25%
shared print capture.

- 2026-10-15..21: 912 fills, 4,034.36 shares, **-$81.15**, -2.01c/share,
  event CI entirely below zero.

Both screens are **REJECTED**. They are archived under
`exploratory_2026-11-05/`.

## 24. Stage T fresh-cheap taker copy — 2026-11-05

Stage T asks whether the target's separate taker branch is copyable. It uses
the target's observed taker order as a signal, waits 30 seconds, and buys the
same leg at the visible ask plus one tick, capped by displayed depth and a 1c
adverse-slippage limit. The current run resolves same-second maker/taker order
with `block_number + log_index`, shares displayed depth by stable book snapshot
`(condition, side, book.ts)`, and filters signals by the target order's
signal date rather than the weather event date.

The primary branch is deliberately simple:

- no prior target maker order in the same condition within 1h;
- target taker VWAP < 0.30;
- select-only inventory; no MERGE/CONVERSION.

Provenance-verified exact YES/NO outcomes are unioned from exact `CLOSED` rows
in the target live `closed.jsonl`, exact `REDEEMABLE` rows in `open.jsonl`, and
only the 707 CLOB-verified rows in `data/settled_cache.json`. The strict union
has 62,412 conditions and zero source conflicts; 20,747 legacy winner-only
settled-cache rows were excluded. The prior `outcomes_extended.json` map is
only a cross-check: all 675 of its primary signal conditions are covered by
the strict union. No signal is filtered by outcome availability.

| scenario | requests | fills | shares | net | unit | coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---:|---|---|
| all taker | 9,613 | 2,386 | 21,564.55 | -$601.47 | -2.79c | 94.16% | [-$2.436, +$0.005] | DATA_BLOCKED |
| fresh, any price | 5,748 | 1,409 | 12,609.13 | -$208.74 | -1.66c | 94.75% | [-$1.550, +$0.563] | DATA_BLOCKED |
| **fresh, price <0.30** | **2,108** | **398** | **5,277.30** | **+$305.35** | **+5.79c** | **95.00%** | **[+$0.021, +$1.695]** | **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO** |

The full-sample zero-fee result is positive and the event-bootstrap CI lower
bound is above zero. At 0.5c/share it is +$278.96 / +5.29c with CI
[-$0.044, +$1.622], so the fee-stressed verdict is
`EXPLORATORY_POSITIVE_NOT_PROMOTABLE`; at 1c it is +$252.58 / +4.79c with CI
[-$0.112, +$1.549]. The observed target taker fee is only about
0.001266/share, but the result is not being promoted on that basis.

The selected target taker orders themselves produced **+$715.633 / +2.3715c**
on 30,175.822 shares at actual target fees. The copy captured **42.7% of that
net on 17.5% of those shares** after causal execution constraints.

Coverage is exactly at the existing 95% boundary: 190/200 filled conditions
resolved, with 10 unresolved and $13.484 unresolved cost (5.24% of buy cost).
The development half has 100% coverage, but the post-hoc 2026-10-31..11-03
half has only **89.90%** coverage and remains `DATA_BLOCKED`. This is not a
pristine forward holdout. The result is concentrated: the copy has only **19 positive events out of
382**; removing the top-1 positive event leaves **+$222.340**, but removing the
top-5 leaves **-$28.336**. The target selected orders are also tail-dependent:
63 positive events, top-5 positive share 45.68%, and removing top-5 leaves
**-$126.237**. See `CONCENTRATION.json`. Fee-stressed CIs cross zero.

The frozen 2026-11-04 slice is now tracked in a separate
`stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/`
package. The original package remains frozen at 4/39 coverage. The strict
verified-only refresh has **10/39** coverage, 29 unresolved conditions, and
**-$39.4338 worst-case / +$698.5809 best-case** on the same 244 requests, 82
fills, and 1,043.704208 shares. The resolved subset is +$3.3116, but only one
of ten resolved conditions wins and that single YES condition supplies the
entire $16.00 payout. This remains **DATA_BLOCKED**, not a completed OOS test.

The 2026-11-06 settlement refresh resolved 19 more conditions: **32/39 =
82.05%** coverage. The frozen 244-request sample still has 82 fills and
1,043.704208 shares. Net worst/best is **-$24.4338 / +$369.4095**. The
resolved-only subset is **-$0.6079 / -0.09c/share** on 62 fills and 649.8609
shares, with **2 wins / 30 losses** and event CI **[-$1.2948, +$1.7958]**.
The two positive events are Jeddah and Toronto; removing the top five positive
contributions leaves **-$28.70**. The discovery-side `PRIOR_YES_ONLY` context
is **-$20.25 / -4.03c** on 45 resolved fills, while `BOTH_SIDES` (+$7.78 on 13)
and `PRIOR_NO_ONLY` (+$12.58 on 3) are too small and concentrated to promote.
The seven unresolved conditions keep the sample `DATA_BLOCKED`, but the current
evidence is break-even/tail-dependent rather than a demonstrated durable edge.
See `STAGE_T_FORWARD_SETTLEMENT_REFRESH_2026-11-06_RESULT.md`.

The preregistered pooled 11-04..11-05 forward sample was refreshed at the same
time: **33/41 = 80.49%** settled, **280 requests / 92 fills / 1,155.374208
shares**. Net worst/best is **-$30.1302 / +$428.6132**. Its resolved-only
subset is **-$2.1099 / -0.303c/share** on 68 fills and 696.630874 shares, with
3 winning fills / 65 losing fills and only 2 winning conditions / 31 losing
conditions. Top-five positive events account for 100% of event PnL;
leave-top5 is **-$30.20**. The pooled extension therefore confirms the
single-day negative/tail-dependent result rather than rescuing it. See
`STAGE_T_FORWARD_POOLED_SETTLEMENT_REFRESH_2026-11-06_RESULT.md`.

Side/price decomposition shows the positive discovery branch is **cheap YES**:
YES fresh <0.30 is +$305.35 / +5.79c, while NO fresh is -$462.60 / -6.88c.
The 1c cap is supported by discovery sensitivity; wider caps add fills but lower
unit edge and make the CI cross zero. Delay 5s/15s have higher net but coverage
below 95%; 30s is the only tested delay that passes coverage and has CI above
zero. Prior same/opposite-buy context does not explain away the result, but the
add-on YES subset is only 94.89% covered and its forward counterpart is still
DATA_BLOCKED.

This is an exploratory candidate, not a GO. The next valid test is the frozen
forward protocol after exact settlement coverage reaches 95% and the existing
fill gate is met, with no change to signal, delay, price, slippage, depth, or
inventory rules. See `STAGE_T_RESULT.md` and the current union package's
`AUDIT.json`.

## 26. Stage V causal taker fill-window — 2026-11-05

The frozen Stage-T taker branch was replayed with one execution change: a
request could consume eligible displayed ask depth across causal snapshots in
a fixed 300-second window instead of only the first snapshot. The target's
single-fill lifecycle was not assumed; this tested whether our copy was
underfilled by the one-snapshot model.

| sample | signals | book matched | fills | shares | net fee=0 | unit | coverage | request coverage | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| historical 10/27–11/03 | 2,108 | 1,407 | 443 | 6,800.05 | +$300.51 | +4.42c | 94.84% | 66.75% | DATA_BLOCKED |
| forward 11/04–11/05 | 280 | 262 | 108 | 1,565.79 | -$64.66 | -4.13c | 29.55% | 93.57% | DATA_BLOCKED |

More fills did not improve unit economics: forward worsened from Stage-T
-$45.13 to -$64.66, and historical slipped just below the existing 95%
coverage gate. The independent audit passed all fill-sum, VWAP, price-cap,
time-window, request-coverage, and effective-outcome checks. Stage V is
**REJECTED as a promotion candidate**; no parameter or gate was changed. See
`stage_v_taker_fill_window_2026-11-05/README.md`.

## 27. Stage AJ authoritative denominator — 2026-11-06

Stage AJ re-decoded the complete Stage AI block-range target flow instead of
treating the pending-visible half as representative. The fixed denominator is
**819 fill rows / 788 unique orders / 241 conditions**; every fill row decodes
to a target-owned `matchOrders` order with zero amount mismatches. Eleven
unmined target attempts are archived separately and excluded.

Pending coverage is **398 / 819 = 48.60%** of fill rows and **389 / 788 =
49.37%** of unique orders. It is transaction-shaped: 356 target transactions
are fully observed, 374 are completely absent, and none are mixed. The
condition subset is 168 / 241, leaving 73 conditions entirely unobserved.

The selection bias is especially severe for pair assembly. Of 57 conditions
with realized YES and NO BUY inventory, only 32 remain two-leg in the observed
subset; 16 appear one-legged and 9 are entirely absent. Pair-completion
coverage is therefore only **32 / 57 = 56.14%**. Category coverage also
underrepresents taker/YES (30.0%), prices at 0.90–1.00 (35.9%), and original
sizes of 10–25 shares (23.1%).

The full target flow in this window is all BUY: 724 maker and 95 taker fills,
with **$2,011.34 cash and 4,130.14 shares**. Realized gross pair accounting is
485.54 paired shares, median pair cost 0.96659, and **+$26.17 gross pair lock
before fees and settlement**. This is not strategy PnL. The dominant
completion path is maker→maker (42 / 57), and the median first-to-opposite gap
is 62.4 minutes: target behavior is passive pair assembly, not instant taker
copying.

The producer passed 17 internal checks and the independent auditor passed 28
checks. Stage AI remains invalid for strategy/PnL because its 48.60% observer
is still incomplete. See `STAGE_AJ_RESULT.md` and
`stage_aj_authoritative_denominator_2026-11-06/AUDIT.json`.

## 25. Current boundary



The evidence now closes these public-data execution branches:

- taker copy after a target fill;
- maker copy at current best bid;
- target-price one-sided maker quote;
- maker-only target-price quote after corrected role attribution;
- two-sided static/dynamic quote;
- FIFO queue-ahead quote;
- event-level top-5 ladder quote;
- target-price paired maker;
- all-taker copy;
- fresh-cheap taker copy (exploratory positive, concentrated, not promotable).

The target's own activity is positive, but its edge depends on order
selection, inventory path, and queue priority that public fills do not reveal.
The corrected data show a majority maker branch with a material taker branch;
neither branch is a simple copy signal. Further public-print parameter sweeps
are not justified. Stage AJ shows that the pending-visible subset is
transaction-biased and that realized pair completion mostly develops over
tens of minutes through maker→maker inventory assembly. Any next strategy test
must either observe the target's order lifecycle/queue state or explicitly
model passive pair quoting out of sample; the frozen fresh-cheap taker
forward test remains `DATA_BLOCKED` until its settlement coverage gate is met.
Production remains **NO-GO**.


## 26. Stage AK settlement readiness — 2026-11-06

Stage AK does not add a strategy result. It makes two evidence boundaries
reproducible:

- the generic resolved-vs-unresolved forward attribution now has an
  independent auditor, and the canonical pooled artifact passes **42 / 42**
  checks;
- the Stage AI visible-signal paper settlement path now has a tested refresher,
  but all **40** paper conditions remained open at
  `2026-11-06T01:17:37Z`; all **58** fills remain unresolved, so the result is
  **PNL_PENDING**, net worst **-$161.96728**, net best **+$128.03272**.

Official documentation confirms that `/data/order/{id}` and the user stream are
authenticated-account only. Public wallet activity exposes fills and inventory
operations, not another wallet's placements, cancels, replaces, or queue
priority. This closes exact public-data maker-lifecycle reconstruction as an
identified data path, while leaving the Stage AI visible-subset PnL as an
observational question once markets close.
