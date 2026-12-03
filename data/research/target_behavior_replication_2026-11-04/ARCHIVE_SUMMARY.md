# Archive Summary — Target Behavior Replication

- **Date:** 2026-11-05
- **Status:** behavioral research, conditional action replay, and execution
  backtests; no paper or live arm.
- **Production:** **NO-GO**.
- **Current manifest:** `../ARCHIVE_MANIFEST_2026-11-05.tsv`
- **Latest resource cleanup:** `../cleanup_2026-11-06/README.md`
- **Prior resource cleanup:** `../cleanup_2026-11-05s/README.md`
- **Latest memory audit:** `../memory_audit_2026-11-05/README.md`
- **Manifest rows:** **1,749** after the 2026-11-05s cleanup boundary
- **Manifest SHA-256:** see `../ARCHIVE_MANIFEST_2026-11-05.tsv.sha256`
- **Manifest sidecar:** `../ARCHIVE_MANIFEST_2026-11-05.tsv.sha256`
- **Target package manifest rows:** **1,190**, including Stage AE, Stage AF, and Stage AG
- **Manifest verification:** current-tree size/mtime audit has 0 missing, 0 size
  mismatch, 0 mtime mismatch, and 0 hash mismatch; newly hashed rows are
  verified before replacement.
- **2026-11-05g payload boundary:** 20 superseded/terminal derived files
  (202,043,498 bytes) were archived to six verified gzip archives
  (28,604,676 bytes); current Stage T/Forward, corrected Stage Q/O, compact
  results, audits, and preregistrations remain expanded.

## What is in this package

- target behavior synthesis and prior-experiment audit;
- selection-match analysis at >=70% and >=50% book coverage;
- extended 2026-10-24..26 P&L-free behavior sample;
- first-leg side/size/timing analysis;
- causal first-leg replay showing the observed-price side rule is non-causal;
- side-as-fill-outcome diagnosis and reproducible exploratory side model;
- conversion behavior and decoded bit-choice analysis;
- Stage C conditional MERGE/CONVERSION action-sequence replay;
- 2026-10-22..24 temporal extension, marked DATA_BLOCKED;
- Stage D corrected print-level execution pilot and capacity audit;
- Stage E target-price passive quote replay and 100% capacity upper bound;
- Stage F conditional two-sided passive quote replay;
- Stage G dynamic two-sided quote replay with book-update refresh;
- Stage H inventory-aware dynamic two-sided quote replay;
- Stage I FIFO queue-ahead dynamic quote replay;
- Stage J longer-delay copy and target-price NO-band robustness screens;
- Stage O maker quote-topology audit;
- Stage P true first-buy history audit;
- Stage Q corrected on-chain order-lifecycle audit;
- Stage R matchOrders original-order-parameter audit;
- Stage S maker-only target-price quote attribution;
- Stage T fresh-cheap taker-order copy audit;
- Stage U causal inventory ledger and forward inventory-context replay;
- Stage AC target-vs-copy attribution diagnostic;
- Stage AD pre-book copyability diagnostic;
- Stage AE pending-order observability probe and independent audit;
- Stage AF WebSocket pending-order coverage/timing comparison and independent audit;
- Stage AG full-universe cached CLOB copyability probe and independent audit;
- Stage U selection-shift diagnostic and 2026-11-05T0830Z settlement refresh;
- Stage U forward execution-delay sensitivity (5s/15s/30s/60s);
- Stage U pooled forward extension for 2026-11-04..2026-11-05T01:20Z;
- Target action-economics audit by role, leg, price, and event;
- Forward full-order action-economics diagnostic with partial settlement;
- all-buy on-chain role sample and event-ladder/pair exploratory screens;
- external literature search plus targeted action-control search;
- queue-position/fill-probability literature search;
- behavioral replication protocol and post-Stage-A/C revisions;
- reproducible scripts and focused tests;
- explicit `SUPERSEDED / NOT RUN` marker for the old YES-first sample.

## Key behavioral results

### Stage A — static range selection

Closed as failed:

- validation range exact: **18.2%**;
- constant `k=5`: **17.4%**;
- oracle-`k`: **63.6%**;
- verdict: **`BEHAVIORAL_SELECTION_NOT_REPLICATED`**.

The oracle-`k` result shows that top-k by mid is not the target's exact window
rule even when the target's own range size is known. The final selected set is
an outcome of a sequential action path.

### Extended 10/24–26 sample

- 177 events / 800 target conditions;
- 82 events at >=50% decision-time book coverage;
- top-k with oracle `k`: **63.2%** exact / **0.833** IoU / **88.3%**
  target coverage;
- fixed top-5: **17.5%** exact;
- observed-price side mapping: **94.4%** (non-causal);
- causal pre-trade YES-mid side accuracy: **50.9%**;
- median first size: **5 shares**;
- median entry time: **37.7h**;
- 24–48h entry share: **75.6%**.

The extended sample is descriptive, not a pristine economic holdout.

### Stage B — first-leg side

The reproducible side model is archived in `stage_b_side_model/`:

- train: 1,198 pair rows from 2026-10-14..22;
- test: 639 replay rows from 2026-10-24..26;
- best test accuracy: **56.7%**;
- majority baseline: **50.1%**;
- frozen side gate: **90%**;
- verdict: **`DATA_BLOCKED_SIDE_IS_FILL_OUTCOME`**.

The observed `first_side` is treated as a fill outcome, not a causal side
decision. Public fills do not contain submissions, cancels, replaces, or queue
position.

### Stage C — conditional action replay

The replay treats target BUYs/REDEEMs as exogenous and predicts endogenous
MERGE/CONVERSION actions from current inventory.

Integrity:

- 431 inventory-complete events from 2026-10-14..21;
- **417** fully reconciled to the ledger's final balances;
- 14 excluded rather than patched.

Rules:

- MERGE the condition with the largest matched YES/NO inventory, sweeping the
  full matched amount, once matched inventory is at least 1 share;
- otherwise choose a NO-amount threshold and CONVERT all conditions at or
  above it, selecting the threshold that maximizes immediate mergeable
  inventory;
- conversion amount equals the minimum NO balance in the selected set.

Results on 417 events:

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

The post-hoc validation split (149 events) is similar: MERGE exact **90.6%**,
CONVERSION bit exact **83.3%**, inventory cosine **99.86%**. Date-level
CONVERSION bit accuracy ranges from **79.3% to 89.0%** across the eight dates.

The 2026-10-22..24 extension has only **12** fully reconciled events out of 82
and is **`DATA_BLOCKED_INSUFFICIENT_CLEAN_EVENTS`**. Among those 12,
CONVERSION bit exact is **83.5%** and inventory cosine **99.72%**, but the
sample is underpowered and not independent confirmation.

Stage C is exploratory, not formally passed. BUY arrival is exogenous; side,
queue position, execution, and PnL remain unidentified.

### Stage D — target-fill copy execution

The execution pilot copied the target's observed BUY fills with a 30-second
delay and visible depth, then applied the Stage C inventory rules. All Stage D
numbers below are from the corrected print-level fill model; earlier numbers
are superseded.

- 431 inventory-complete events and 59,342 target BUY signals;
- 38,163 signals had a causal book at `t+30s` (64.3%);
- unfiltered taker copy: **-$5,796.97**, **-3.16c/share**, CI negative;
- unfiltered maker copy with a 25% queue haircut: **-$1,101.97**,
  **-4.47c/share**, CI negative;
- 1c adverse-slippage-filtered taker copy: **+$346.51**, **+0.77c/share**,
  but CI **[-$0.80, +$2.15]**;
- same variant at 0.5c fee: **+$122.69**; at 1c fee: **-$101.13**;
- later 2026-10-22..24 extension: **-$139.92**, **-2.02c/share**.

The target's exact activity P&L on the same eight windows is **+$1,449.98**
(+0.47c/share). The execution gap dominates the inventory rule.

The correction also found and fixed three capacity/timestamp defects: maker
fills were used before their public prints, the same print could fill multiple
resting orders, and simultaneous taker requests could reuse one visible depth
snapshot. The corrected maker result is more negative than the superseded one.

Verdict: **REJECTED** for robust variants; the 1c filtered taker copy is an
in-sample near-miss, `EXPLORATORY_POSITIVE_NOT_PROMOTABLE`. No PnL, paper, or
live arm is authorized.

### Stage E — target-price passive quote replay

Stage E tested a distinct execution hypothesis: quote at the target's observed
fill price after 30 seconds, reject crossing quotes, and use the same shared
print-capacity model. This is not a merge thesis; it isolates whether the
target's price is reachable after our delay.

- 431 events, 59,342 target BUY requests, 38,163 with a causal book;
- 25% print capture: 6,559 filled requests, net **-$799.30**, unit edge
  **-3.44c/share**, CI **[-$2.94, -$0.86]**;
- 100% print-capture upper bound: 7,891 filled requests, net **-$869.14**,
  unit edge **-2.43c/share**, CI **[-$3.37, -$0.68]**;
- 2026-10-22..24 extension: 849 fills, net **-$50.40**, DATA_BLOCKED by fill
  count.

Target-price quoting improves on the best-bid maker variant but does not close
the sign. Even the implausible 100% print-capture bound is negative. Stage E is
**REJECTED** and does not authorize paper or live trading.

### Stage F — conditional two-sided passive quote replay

Stage F tested the fill-outcome interpretation directly: at each target first
entry, quote both YES and NO at the current best bid, ignore the observed first
side, and let the print stream choose the first fill.

- 2,333 source first-buy requests;
- 2,102 quote requests with a causal book;
- 1,360 filled quote requests and 2,781 fill events;
- 346 events with fills; settlement coverage 100%;
- net **-$158.77**; unit edge **-2.28c/share**;
- event bootstrap 95% net **[-$0.88, -$0.10]**;
- top-5 event share **11.0%**.

The primary base case failed. Per the frozen protocol, no fee stress,
parameter tuning, or later-date extension was run. Stage F is **REJECTED**.

### Stage G — dynamic two-sided quote replay

Stage G tested whether refreshing both quotes on every causal book update
changes the Stage F sign.

- 2,333 source first-buy conditions and 431 source events;
- 1,934 conditions had a causal book update in the window (82.9% any-book
  coverage; 1,051 had an initial book within 300s);
- 237,336 quote updates; 15,522 filled quote events;
- 1,719 filled source conditions; 387 events with fills;
- BUY cost $18,089.72; BUY shares 42,311.69;
- MERGE / BUY shares 29.6%; 616 conversions;
- net **-$143.11**; unit edge **-0.338c/share**;
- event CI95 **[-$1.15, +$0.45]**; settlement coverage 100%;
- top-5 event share 17.0%; peak event capital $70.18.

Dynamic refresh improved the unit edge versus Stage F static quoting
(`-2.28c` to `-0.338c`) but did not change the sign. The primary base case
failed, so the frozen protocol stopped before fee stress or extension. Stage G
is **REJECTED**.

### Stage H — inventory-aware dynamic quote replay

Stage H added inventory feedback to Stage G: each side was capped at one
target-size lot of current open inventory, with Stage C actions applied
immediately after every fill.

- 2,333 source first-buy conditions; 1,934 with any causal book (82.9%);
- 238,387 quote updates; 10,957 filled quote events;
- 1,690 filled source conditions; 387 events with fills;
- BUY cost $14,142.08; BUY shares 28,120.02;
- MERGE / BUY shares 38.6%; 642 conversions;
- net **-$239.11**; unit edge **-0.850c/share**;
- event CI95 **[-$0.88, -$0.24]**; settlement coverage 100%;
- top-5 event share 11.2%; peak event capital $41.88.

Inventory sizing reduced fills and capital but worsened unit economics versus
Stage G. The frozen protocol stopped before fee stress or extension. Stage H is
**REJECTED**. The public-tape-only quote-replay family is exhausted.

### Stage I — FIFO queue-ahead dynamic quote replay

Stage I replaced the fixed 25% print haircut with a conservative queue-ahead
model: our order sits behind displayed best-bid depth, and a print fills only
the excess over that queue.

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 237,336 quote updates; 4,714 filled quote events;
- 1,367 filled source conditions; 376 events with fills;
- BUY cost $10,530.51; BUY shares 22,244.01;
- MERGE / BUY shares 27.5%; 177 conversions;
- net **-$177.15**; unit edge **-0.796c/share**;
- event CI95 **[-$1.02, +$0.14]**; settlement coverage 100%;
- top-5 event share 14.9%; peak event capital $99.47.

The FIFO model cut fills versus Stage G but remained negative. The remaining
fills were adversely selected. Stage I is **REJECTED**, and the public-tape-only
execution replication family is exhausted.

### Stage O-T corrected execution boundary

- Stage O corrected role split: **1,512 maker / 658 taker / 336 missing**;
  fresh maker-role fills are 81.0% at/below bid and 2.4% at/above ask, while
  fresh taker fills are 71.8% at/above ask.
- Stage P true-first taker copy: 316 fills, 2,040.23 shares, **-$29.27**,
  -1.43c/share; maker-only **-$4.678**, taker-only **-$24.935**. Both
  **REJECTED**.
- Stage Q corrected population: **34,946 maker + 9,614 taker** target-owned
  orders, **36,451 maker + 9,614 taker** target-order fills. 96.8% of orders
  are single-fill; all multi-fill orders are maker.
- Stage R: sampled maker original size is fixed at **5 shares**; taker sizes
  are variable (p50 8) and pay fees. All 3,427 sampled orders reconcile.
- Stage S: maker-only target-price quote is **REJECTED** (123 fills, 379.86
  shares, -$1.512, -0.398c/share). Select-only scenario results are identical; MERGE and
  CONVERSION are not the cause.
- Stage T: signal-date + exact-outcome-union fresh-cheap taker copy is
  **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO** at fee=0: 9,613 taker signals, 2,108
  primary signals, 398 fills, **+$305.35 / +5.79c**, settlement coverage
  **95.0%**, CI **[$0.021, +$1.695]**. Only 19/382 events are positive;
  removing the top-5 positive events gives **-$28.34**. At 0.5c fee it is
  +$278.96 / +5.29c with CI [-$0.044, +$1.622], so it is not promotable. The
  earlier +$319.98 event-date result and the 92.5% signal-date-only
  `DATA_BLOCKED` result are superseded. The 2026-11-04 forward-only early
  slice remains DATA_BLOCKED (82 fills, coverage 10.2564%, -$55.43).
- All-buy role sample: **772 maker / 228 taker / 0 both**; the old
  “959 maker / 41 both / 0 pure taker” result was a role-topic bug.

### Stage T behavioral sensitivities and forward refresh

- **Side/price decomposition:** the positive branch is cheap YES. YES fresh
  <0.30 is **+$305.35 / +5.79c**; NO fresh is **-$462.60 / -6.88c**, and NO
  fresh >0.90 is **-$307.15 / -6.38c, REJECTED**.
- **Slippage:** 1c is the best tested cap. 2c adds fills (398→641) but lowers
  unit edge from 5.79c to 4.01c and makes the CI cross zero.
- **Freshness:** 1h and 2h are positive; 0–0.5h CIs cross zero; 6h coverage is
  94.07%.
- **Delay:** 5s/15s have higher net but coverage below 95%; 30s is the only
  tested delay that passes the existing coverage gate and has CI above zero;
  60s CI crosses zero.
- **Inventory context:** 1,031/2,108 signals have a prior same-condition NO
  BUY and 1,724/2,108 have a prior YES BUY. Both prior-NO subsets are positive,
  so the result is not purely a completion-leg artifact; the prior-YES add-on
  subset is +$291.85 / +6.14c but only 94.89% covered.
- **Forward refresh:** 10/39 verified conditions resolved, **-$39.4338
  worst-case / +$698.5809 best-case**, still `DATA_BLOCKED`. The resolved
  subset is +$3.3116 but contains 1 YES win and 9 losses; the one YES win
  supplies the entire $16.00 payout.

No strategy parameter or promotion gate was changed by these diagnostics.
Artifacts: `SIDE_PRICE_DECOMPOSITION.json`, `FRESHNESS_SENSITIVITY.json`,
`DELAY_SENSITIVITY.json`, `INVENTORY_CONTEXT.json`, and
`stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/`.

### Stage U forward inventory context

The frozen 244-signal / 60-event forward slice reproduces the verified-only
refresh exactly: **82 fills / 1,043.704208 shares**, 0 differences. The causal
inventory ledger is complete for 60/60 events, with 386/386 conversions decoded,
887/887 required chain positions captured, 0 ledger errors, and 0 unapplied
rows.

The sample remains **DATA_BLOCKED** at **25.64% (10/39)** settlement coverage
and 82 fills. Net worst is **-$39.43**, net best **+$698.58**, and the
unresolved tail dominates. Inventory attribution at fee=0:

- `PRIOR_YES_ONLY`: 62 fills, **-$40.50**, 0 positive / 24 negative events;
- `BOTH_SIDES`: 13 fills, **-$7.22**, 0 positive / 7 negative events;
- `PRIOR_NO_ONLY`: 4 fills, **+$11.38**, but 100% top-event concentration and
  leave-top5 **-$2.22**;
- `NO_OBSERVED_INVENTORY`: 3 fills, **-$3.09**.

The forward slice does not reproduce the historical positive YES add-on result
yet. No gate was added. See `STAGE_U_FORWARD_RESULT.md` and
`stage_u_forward_inventory_context_2026-11-04/`.

### Stage U resolution attribution

The frozen copy fills were split into resolved PnL and unresolved cost:

| sample | resolved fills | unresolved fills | resolved PnL | resolved unit | unresolved cost | resolved-only CI |
|---|---:|---:|---:|---:|---:|---|
| historical | 379 / 398 | 19 | +$318.83 | +6.20c | $13.48 | [+$0.28, +$4.18] |
| forward | 22 / 82 | 60 | +$3.31 | +1.08c | $42.75 | [-$2.51, +$5.16] |

The historical result is not promotable: leave-top5 is -$14.85 and the main
context CIs cross zero. The forward resolved PnL is one Jeddah event (+$13.60);
all other resolved events sum to -$10.29. `PRIOR_YES_ONLY` and `BOTH_SIDES` are
negative on forward resolved fills. No gate was added. Execution gap is
small: forward copy pays **+0.60c** versus the target signal on average,
fills **82.0%** of target size, and incurs **$5.88** extra cost. The
recorded-book wait averages 75.4s after the 30s copy delay; this is a
backtest tape-latency measure, not live-feed latency. See
`STAGE_U_RESOLUTION_ATTRIBUTION_RESULT.md` and
`stage_u_resolution_attribution_2026-11-05/`.

### Stage U selection-shift diagnostic

The new causal diagnostic compares actual target-order economics with
the frozen copy simulation. Historical target net-worst is **+$715.63**
(2,108 orders) and historical copy net-worst is **+$305.35** (398
fills, 95.0% coverage). The latest forward refresh has **13/39 (33.33%)**
coverage, target net-worst **-$166.90** (244 orders), target resolved PnL
**-$15.20**, copy net-worst **-$39.43** (82 fills), and copy resolved PnL
**-$0.66**. The three newly resolved conditions were losses, so the net-worst
did not improve; unresolved cost is **$38.77**. The forward target is negative
before copy execution.

Target and copy are each positive on five of eight historical signal
dates, but not the same dates. The last two historical dates are
negative for target net-worst, and every forward signal-price bin is
negative for both target and copy. The copy branch captures only
17.49% of historical target shares versus 29.74% forward, and request
coverage is 66.75% versus 93.03%; the historical copy is therefore a
more book-selected subset. No gate was added. See
`STAGE_U_SELECTION_SHIFT_REFRESH_2026-11-05T0830Z.md` and
`stage_u_selection_shift_diagnostics_2026-11-05T0830Z/`.

The forward resolved subset is maturity-selected: all 56 resolved target
orders and all 28 resolved copy fills are at `days_to_event=0`; the day-1 and
day-2 buckets contain 138 target orders and 39 copy fills combined, with zero
resolved rows.

### Target action economics

The full historical target-order audit covers **44,559 admitted orders** from
44,560 raw rows (one no-asset-leg row dropped), 2,589 conditions, and 94.10%
order coverage. Net-worst by role/leg is:

- `maker/no`: **-$3,872.18** on 19,478 orders;
- `maker/yes`: **-$963.92** on 15,468 orders;
- `taker/no`: **-$1,601.87** on 5,022 orders;
- `taker/yes`: **-$131.36** on 4,591 orders.

Overall net-worst is **-$6,569.33** and net-best is **+$8,473.37**. Broad
maker and taker behavior are not a demonstrated positive branch; the narrow
Stage-T fresh cheap-YES taker subset remains the only historical positive
result. Small positive low-price cells are tail-concentrated and not promoted.
See `STAGE_U_TARGET_ACTION_ECONOMICS_RESULT.md` and
`stage_u_target_action_economics_2026-11-05/`.

### Literature

Targeted arXiv searches are archived in `literature_action_control/`:

- no direct behavioral-cloning or inverse-RL prediction-market paper was found;
- optimal market-making papers require inventory, belief, time, and
  adverse-selection state;
- order-level Polymarket market-making research still fails to establish
  positive held-out portfolio value;
- a 43-feature Polymarket/Binance model does not beat the market-implied
  probability out of sample.

Queue-reactive and fill-probability searches are archived in
`literature_queue_fill/` and summarized in
`LITERATURE_QUEUE_FILL_2026-11-04.md`. Their central implication is that fill
probability depends on queue position and order lifecycle, which public prints
do not identify. Stage E is therefore a conditional counterfactual, not an
account-confirmed execution proof.

External papers constrain claims; they do not prove a local edge.

## Verification

- cleanup-focused tests: **68 passed**;
- selection-shift diagnostic focused tests: **17 passed**;
- action-economics focused tests: **4 passed**;
- full suite: **2,895 passed, 5 skipped in 142.01s**;
- `compileall`: PASS;
- `git diff --check`: PASS;
- target package manifest verification: 0 missing / 0 size / 0 mtime / 0 hash;
- Stage C event bootstrap and date stability are included in `result.json`.

## What was not done

- no paper or live PnL arm;
- no order submission;
- no private keys or live credentials;
- no leverage;
- no restoration of old 27 arms, target-v4, failed b250, or terminal-failed
  120h finalists;
- no use of the superseded YES-first frozen sample;
- no claim that MERGE or CONVERSION is alpha.

## Next step

Stage B side and fill-arrival replication remain **DATA_BLOCKED** without
account-level submission/cancel/queue data. Stage C's conditional rules are
supported in the exploratory sample but are inventory operations, not alpha.

Stage D through Stage S execution branches are complete and rejected. Stage T
has an exact-outcome-union discovery result that is exploratory-positive at zero
fee but not promotable. Stage U reproduces the discovery primary exactly and
shows that the historical positive branch is YES add-on, but the frozen forward
slice is still DATA_BLOCKED at 25.64% settlement coverage and 82 fills; the
early forward context is negative for `PRIOR_YES_ONLY` and `BOTH_SIDES`. Do not
launch a paper or live arm. The next valid test is to rerun the frozen
forward-only 2026-11-04 protocol after settlement coverage reaches 95% and the
existing fill gate is met, with the same 30s delay, 1c slippage cap, and
select-only inventory. Exact replication still requires account-confirmed
submission, cancellation, and queue position.

## 2026-11-05 Stage V-AA closeout

- Stage X strict non-overlap repair: early `2026-10-14..26` and late
  `2026-10-27..11-03`; the old early outputs with a 2h40m overlap are marked
  superseded and no longer support the report.
- Stage X primary cheap-YES size>5: early **-$278.15 / -3.10c** over 658 fills;
  late **+$209.69 / +2.42c** over 592 fills with CI crossing zero. All-size
  control: early **-$504.84**, late **-$11.24**. All four canonical outputs
  pass the independent live-copy audit.
- Stage Y public activity latency: **13.14s / 19.30s** p50/p90; 15/73
  copyable within 1c.
- Stage Z Polygon chain latency: **2.44s / 4.95s** p50/p90; 29/142 copyable.
  On 23 exact fills matched against Stage Y, chain detection was 11.19s faster
  but copyability was unchanged at 5/23. Every copyable row used a book snapshot
  timestamped after the fill block.
- Stage AA unfiltered target-taker cheap-YES: 3,548 requests / 692 fills at 5s,
  **+$239.18 / +2.52c**, CI **[-$152.76, +$1,475.23]**, later-half coverage
  **89.61%**. Fee sensitivity and all three delay outputs pass independent
  audit but remain non-promotable.
- Verified live strategies remain **0**. No paper/live arm, no order submission.

- Stage AB earlier-window role reconstruction: 84,200 target-owned orders,
  15,398 taker orders (all single-fill), 4,649 unfiltered taker cheap-YES
  requests. At the frozen 5s delay: 810 fills, **-$280.89 / -2.69c**, 100%
  coverage, CI **[-$0.694, -$0.149]**, with both halves negative. This rejects
  the Stage AA branch despite its later-window positive point estimate. Three
  delay outputs pass independent audits.

- Stage AC exact three-way attribution: early target **+$257.87 / +0.41c**
  and copy **-$280.89 / -2.69c**; copy-filled target requests themselves were
  **-$277.03 / -2.04c**. The early selection/copyability gap was **-$534.90**,
  versus only **-$25.70** execution gap. Stage AC is
  **POST_HOC_DIAGNOSTIC_ONLY** with **277 checks / 0 failed**.
- Stage AD pre-book copyability found consistent descriptive associations with
  larger target size, lower YES ask/spread, and narrower spread, but no
  actionable gate. The prior `pre_book_age` result was contaminated and
  discarded after fixing a tombstone-age bug. Audit: **195 aggregate +
  206,426 row checks / 0 failed**. No tuning or promotion was authorized.
- Stage AE public pending-block observation decoded 3,204 `matchOrders` calls
  and reconciled **74/74** target fills, but observed only **74/254 = 29.1%**
  of mined target orders. Pre/post copyability was 27/23 events, with only
  **4 pre-only** events, and a sequential estimate of about 1.1s remaining
  after the pre-book fetch. Stage AF later measured only 0.193s concurrently.
  Verdict:
  **OBSERVABLE_BUT_INCOMPLETE_COVERAGE_AND_MARGINAL_PAIRED_GAIN**. Audit:
  **3,555 checks / 0 failed**. No strategy, gate, or order was authorized.
- Verified live strategies remain **0**. No paper/live arm, no order submission.

## 2026-11-05 Stage AE closeout

The pending-block channel is real and auditable but not a complete target-order
stream. Polling missed 70.9% of the mined target orders, and the only paired
gain was four pre-only copyable events. The taker cheap-YES branch remains
**DATA_BLOCKED**, not tunable. The next technical test is a lower-latency,
more-complete pending-transaction feed measured against the same mined-order
completeness denominator. If that feed still misses most target orders, close
the pre-inclusion observation channel. Production remains **NO-GO**.
## 2026-11-05 Stage AF closeout

Full-transaction WebSocket delivery raised target-order coverage from
**105/310 = 33.87%** to **277/310 = 89.35%** on the same independently mined
denominator (**+55.48 percentage points**). It also detected orders earlier:
common-order lead p50/p90 was **0.676s / 1.643s**, and detection-to-receipt
p50/p90 was **1.102s / 2.271s** versus HTTP **2.035s / 6.399s**.

WebSocket produced **43** pre-copyable orders, but only **3** were pre-only and
**29** belonged to orders HTTP never saw. The critical limiting result is that
REST pre-book retrieval consumed p50 **0.908s**, leaving only **0.193s** before
local receipt (**0.189s** on pre-copyable events). The verdict is
**WEBSOCKET_COVERAGE_IMPROVED** with operational interpretation
**COVERAGE_IMPROVED_BUT_REST_BOOK_LATENCY_BLOCKS_IMMEDIATE_COPY**. The WebSocket
feed is retained as a behavioral observer; no strategy or gate is authorized.
The next test is a pre-subscribed CLOB book cache followed by the unchanged
copyability and local order-construction/submission-latency checks. Production
remains **NO-GO**.

## 2026-11-05 Stage AG closeout

A pre-subscribed CLOB cache covered the full **6,814-token** active-weather
universe and removed the per-signal REST book bottleneck from the critical
path. The read-only 61-minute run observed and receipt-reconciled **132/157
(84.08%)** independently mined target orders: **109/124 maker** and **23/33
taker**. The pending stream still missed 25 target orders.

All 132 observed signals had a ready cache. The unchanged five-share/1c rule
marked **21/132 (15.91%)** copyable; all 21 fit one-way and full-RTT arrival
budgets, and the stricter mined-block check also passed 21/21. Local
build/sign/serialize latency was p50/p90 **6.81ms / 7.96ms**; read-only
`/time` RTT was **0.333s / 0.380s**.

This was not a clean zero-error obstacle removal. Stable cache/REST agreement
was **1,463/1,464 = 99.93%**, with one unexplained mismatch; 153 mutated and 3
unavailable comparisons were excluded. The market stream had **5 reconnect
gaps**, zero parse errors, and returned all 6,814 tokens to readiness. A
post-run universe fetch found 198 additions and 44 removals, but no observed
signal or mined target fill was in either changed set.

The independent audit returned **41/41 checks**, **24/24** artifact hashes, and
**10/10** source hashes, with zero submissions and zero live-account
signatures. Verdict: **`CACHE_PATH_FEASIBLE_DESCRIPTIVE`**, operationally
**cache removes the REST book bottleneck but coverage and fill remain
unproven**. No PnL, server acceptance, queue, or production edge is claimed.
Production remains **NO-GO**.

