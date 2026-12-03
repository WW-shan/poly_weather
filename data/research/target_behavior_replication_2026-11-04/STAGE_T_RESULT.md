# Stage T — Fresh-Cheap Taker Order Copy

- **Date:** 2026-11-05
- **Revision:** signal-date corrected; exact-outcome union; stable book-depth key
- **Status:** post-hoc behavioral replication; not a production strategy.
- **Verdict:** **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO** at zero fee; not
  promotable.
- **Fee-stressed verdict:** **EXPLORATORY_POSITIVE_NOT_PROMOTABLE** at
  0.5c/share and 1c/share.
- **Production:** NO-GO.
- **Reproducer:** `scripts/target_taker_order_copy_oos.py`
- **Tests:** `scripts/test_target_taker_order_copy_oos.py`,
  `scripts/test_target_fill_copy_backtest.py`,
  `scripts/test_target_taker_forward_status.py`
- **Current output:** `stage_t_signal_date_outcome_union_2026-10-27_11-03/`
- **Independent audit:** `stage_t_signal_date_outcome_union_2026-10-27_11-03/AUDIT.json`
- **Forward status:** `stage_t_forward_2026-11-04/FORWARD_STATUS.json`

## 1. Question

Stage S rejected the maker-only target-price quote. Stage Q/R showed that the
target has a separate taker branch with variable size, fees, and positive
order-level settlement P&L. Is any part of that taker branch copyable after a
causal delay?

The audit uses the target's own observed taker order as the signal. It is not a
predictor of target orders and does not use settlement outcomes to select
entries.

## 2. Protocol

- source: corrected Stage-Q target-owned orders and fills;
- sample window: **2026-10-27..2026-11-03 UTC**;
- sample basis: target order **signal date** from the first public fill, not
  the weather event date;
- signal: target-owned taker order first fill;
- freshness: no prior target maker order in the same condition within 1h;
- same-second ordering: `block_number + log_index` from the earliest target
  fill; missing positions are ambiguous and excluded;
- primary price: target taker VWAP **< 0.30**;
- delay: **30 seconds**;
- execution: first causal book at/after execution, max wait 300s;
- price: visible ask + **1 tick**;
- size: target filled shares, capped by displayed depth;
- displayed depth: shared per stable causal book snapshot
  `(condition, side, book.ts)`, not per request time;
- max adverse slippage: **1c**;
- inventory: **select-only**; MERGE/CONVERSION disabled;
- primary fee: 0; stress fees: 0.005 and 0.01 per share.

No price, concentration, or parameter gate was added. The existing Stage-T
data-quality gates remain: settlement coverage >=95%, request coverage >=50%,
and fills >=100.

## 3. Exact-outcome coverage repair

The previous signal-date run used only
`stage_l_first_buy_copy_oos_2026-10-26_11-03/outcomes_extended.json` and had
**92.5%** settlement coverage, so it was `DATA_BLOCKED`.

This run unions only provenance-verified exact YES/NO settlement observations:

| source | accepted evidence | notes |
|---|---:|---|
| target live snapshot `closed.jsonl` | 71,657 rows / 51,294 conditions | `status=CLOSED`, exact `curPrice` 0.0/1.0, explicit `outcome=Yes/No` |
| target live snapshot `open.jsonl` | 16,496 rows / 16,478 conditions | `status=REDEEMABLE`, `redeemable=true`, exact `curPrice` 0.0/1.0, explicit `outcome=Yes/No` |
| `data/settled_cache.json` | **707 verified rows** | only rows with verified CLOB provenance |
| **strict union** | **62,412 conditions** | **0 source conflicts** |

The strict union excludes **20,747 legacy winner-only** settled-cache rows,
445 non-exact closed rows, and all near-0/1 marks. The previous
`outcomes_extended.json` map was used only as a cross-check: all **675** of its
primary signal conditions are also covered by the strict union. No signal was
dropped. Source hashes, exactness rules, and per-source coverage are in
`stage_t_signal_date_outcome_union_2026-10-27_11-03/SOURCE_AUDIT.json`.

## 4. Sample and order filtering

Discovery order accounting from the current code:

- raw order rows: **44,560**
- admitted target-owned orders: **44,559**
- raw taker rows: **9,614**
- admitted taker rows: **9,613**
- dropped taker rows: **1**, reason `no_asset_leg`
- taker events: **501**
- taker signals after transaction dedupe: **9,613**
- fresh-any: **5,748**
- primary fresh-cheap signals: **2,108**
- primary signals with a causal book: **1,407 (66.7%)**

The missing token-leg mapping is recorded explicitly instead of being silently
dropped.

## 5. Main result

Primary fee = 0:

| metric | result |
|---|---:|
| requests | **2,108** |
| fills | **398** |
| events | **382** |
| events with fills | **166** |
| shares | **5,277.295429** |
| buy cost | **$257.493343** |
| payout | **$562.842689** |
| net worst (unresolved at zero) | **+$305.349346** |
| unit edge | **+5.7861c** |
| request coverage | **66.7457%** |
| settlement coverage | **95.0% (190/200)** |
| unresolved conditions | **10** |
| unresolved cost | **$13.484220 (5.24% of buy cost)** |
| event bootstrap CI95 | **[$0.020517, +$1.695257]** |
| top-1 event share | **16.30%** |
| top-5 event share | **65.52%** |
| verdict | **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO** |

The full-sample 95% coverage gate passes exactly. The unresolved 10 conditions
are marked at zero payout in `net_worst`; `net_best` is **+$440.569346**.

## 6. Fee stress

| fee/share | net | unit | CI95 net | verdict |
|---:|---:|---:|---|---|
| 0.000 | +$305.349 | +5.786c | [+$0.0205, +$1.6953] | EXPLORATORY_POSITIVE_CI_ABOVE_ZERO |
| 0.005 | +$278.963 | +5.286c | [-$0.0435, +$1.6221] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |
| 0.010 | +$252.576 | +4.786c | [-$0.1116, +$1.5486] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |

The zero-fee point estimate is positive, but the fee-stressed CI crosses zero.
This is not enough for paper or live promotion.

## 7. Threshold sensitivity

| target VWAP threshold | requests | fills | shares | net | unit | coverage | CI95 net | verdict |
|---:|---:|---:|---:|---:|---:|---:|---|---|
| < 0.10 | 1,558 | 341 | 4,884.12 | +$288.970 | +5.92c | 96.34% | [+$0.0143, +$1.9505] | EXPLORATORY_POSITIVE_CI_ABOVE_ZERO |
| < 0.20 | 1,801 | 353 | 4,961.73 | +$294.544 | +5.94c | 96.57% | [+$0.0445, +$1.7517] | EXPLORATORY_POSITIVE_CI_ABOVE_ZERO |
| **< 0.30** | **2,108** | **398** | **5,277.30** | **+$305.349** | **+5.79c** | **95.00%** | **[+$0.0205, +$1.6953]** | **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO** |
| < 0.40 | 2,396 | 438 | 5,556.28 | +$294.452 | +5.30c | 95.65% | [+$0.0133, +$1.5754] | EXPLORATORY_POSITIVE_CI_ABOVE_ZERO |
| < 0.50 | 2,620 | 474 | 5,804.25 | +$286.337 | +4.93c | 95.62% | [-$0.0353, +$1.5110] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |

The sign is stable across 0.10–0.50. The CI lower bound crosses zero at 0.50.
No threshold was optimized on this sample.

## 8. Temporal stability

| segment | fills | shares | net | unit | coverage | CI95 net | verdict |
|---|---:|---:|---:|---:|---:|---|---|
| 10-27..10-30 development | 192 | 2,834.62 | +$88.713 | +3.13c | 100.00% | [-$0.2966, +$1.4217] | EXPLORATORY_POSITIVE_NOT_PROMOTABLE |
| 10-31..11-03 post-hoc OOS | 206 | 2,442.68 | +$216.636 | +8.87c | 89.90% | [+$0.0542, +$2.5212] | DATA_BLOCKED |

**Important:** the full-sample 95% coverage is carried by the development half.
The post-hoc later half is below 95% and remains `DATA_BLOCKED`. This is not a
pristine forward holdout.

## 9. Date detail

| signal date | requests | fills | shares | net | unit | coverage | request coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10-27 | 227 | 38 | 572.92 | -$8.716 | -1.52c | 100.0% | 89.9% |
| 10-28 | 167 | 23 | 343.81 | -$0.326 | -0.09c | 100.0% | 90.4% |
| 10-29 | 213 | 54 | 679.57 | +$48.820 | +7.18c | 100.0% | 74.6% |
| 10-30 | 319 | 77 | 1,238.31 | +$48.935 | +3.95c | 100.0% | 72.1% |
| 10-31 | 350 | 90 | 1,312.59 | +$132.824 | +10.12c | 100.0% | 85.1% |
| 11-01 | 260 | 61 | 683.71 | +$83.458 | +12.21c | 100.0% | 75.4% |
| 11-02 | 310 | 17 | 124.83 | +$16.510 | +13.23c | 87.5% | 17.7% |
| 11-03 | 262 | 38 | 321.54 | -$16.156 | -5.02c | 57.1% | 43.5% |

## 10. Concentration audit

`CONCENTRATION.json` records a descriptive leave-top-k audit; it is not a new
gate.

| branch | positive events | remove top-1 | remove top-5 | remove top-10 |
|---|---:|---:|---:|---:|
| copy | 19 / 382 | +$222.340 | **-$28.336** | -$139.220 |
| target selected orders | 63 / 382 | +$472.558 | **-$126.237** | -$529.726 |

The copy's top-5 positive contribution is **65.52%** of its positive total;
the target's selected-order top-5 share is **45.68%**. Both branches are
tail-dependent. The copy is not a diversified edge and must not be promoted on
the aggregate total alone.

## 11. Target-order comparison

The selected target taker orders themselves:

- **2,108 orders**
- **30,175.822 shares**
- cost **$1,688.079**
- actual fee **$27.057**
- payout **$2,430.769**
- net **+$715.633**
- unit **+2.3715c**

The copy captured **42.7% of target net on 17.5% of target shares**, after
30s delay, one-tick execution, depth caps, and select-only inventory. MERGE and
CONVERSION are zero in the primary scenario.

## 12. Independent audit

`AUDIT.json` passes all checks:

- 2,108 / 2,108 signals present;
- 398 / 398 copy fills;
- 5,277.295429 shares;
- buy cost **$257.493343**;
- payout **$562.842689**;
- net **+$305.349346**;
- depth not reused;
- no MERGE / no CONVERSION;
- all source orders are taker;
- target selected orders reconcile to **+$715.633**.

The audit was rerun after the stable book-depth key fix. A separate regression
test covers equivalent deserialized book snapshots, preventing the 99-fill
overcount that occurred when `id(book)` was used.

## 13. Forward-only 2026-11-04 status

Frozen prereg SHA-256:
`055a643952f68090190574904e758618349ff0f87a23355b7e7b234fbc907769`.

Current forward result remains **DATA_BLOCKED**:

- 244 primary requests;
- 82 fills;
- 1,043.704208 shares;
- net **-$55.434**;
- unit **-5.31c**;
- request coverage **93.03%**;
- settlement coverage **10.2564%**;
- 39 traded conditions, 4 resolved, 35 unresolved;
- event CI95 **[-$1.5442, -$0.4775]**.

`FORWARD_STATUS.json` recomputes the result and matches it exactly. It reports
`ready_for_frozen_rerun=false`; settlement coverage is below 95% and fills are
below the existing 100-fill gate. `FORWARD_STATUS_UNION.json` shows that the
same outcome union does not improve the 2026-11-04 slice: coverage remains
10.2564%.

Forward filter accounting:

- raw order rows: **5,218**; admitted: **5,202**;
- raw taker rows: **872**; admitted: **866**;
- dropped rows: **16**, all `no_asset_leg` (6 taker, 10 maker).

Do not interpret the forward loss as a final rejection while coverage is
10.3%; it is `DATA_BLOCKED`, not a completed OOS test.

### 13.1 2026-11-05 verified settlement refresh

The original 2026-11-04 forward package remains frozen at 4/39 coverage.
A separate strict refresh copies `selected_signals.jsonl` byte-for-byte and
uses only provenance-verified outcomes:

- 10/39 resolved, 29 unresolved;
- requests / fills / shares unchanged: 244 / 82 / 1,043.704208;
- worst-case net **-$39.4338**; best-case net **+$698.5809**;
- resolved subset: **+$3.3116** on **$12.6884** cost, but only 1 of 10
  conditions wins and that single YES win supplies the entire $16.00 payout;
- all 244 primary requests are YES;
- 128/227 matched-book requests fail the 1c slippage cap; widening the cap
  adds fills but lowers unit edge in discovery and forward partial data;
- status remains **DATA_BLOCKED**, no promotion gate changed.

Artifact:
`stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/`.

### 13.1a 2026-11-06 settlement refresh

A targeted official-CLOB pass resolved **19 more conditions**, moving the same
frozen forward sample to **32 / 39 = 82.05%** settlement coverage. The seven
remaining conditions are six November-6 events and one November-5 Sao Paulo
condition.

Artifact:
`stage_t_forward_settlement_refresh_frozen_signals_2026-11-06T0052Z/`.

- requests / fills / shares: **244 / 82 / 1,043.704208**;
- net worst / best: **-$24.4338 / +$369.4095**;
- full-net unit: **-2.341c/share**;
- resolved fills: **62 / 82**, resolved shares **649.8609**;
- resolved-only PnL: **-$0.6079 = -0.09c/share**;
- resolved conditions: **32**, with **2 wins / 30 losses**;
- resolved event CI95: **[-$1.2948, +$1.7958]**;
- top-5 positive contributions: **100%**, leave-top5 **-$28.70**;
- unresolved cost: **$23.8260 (42.98% of buy cost)**.

The discovery-side `PRIOR_YES_ONLY` context is **-$20.25 / -4.03c** on 45
resolved fills. `BOTH_SIDES` is +$7.78 on 13 resolved fills and `PRIOR_NO_ONLY`
is +$12.58 on 3 resolved fills; both are too small and concentrated to promote.
No filter or gate is added. This remains `DATA_BLOCKED` until the final seven
conditions resolve. See
`STAGE_T_FORWARD_SETTLEMENT_REFRESH_2026-11-06_RESULT.md`.

The preregistered pooled 11-04..11-05 extension was refreshed at the same
time: **33/41 = 80.49%** settled, 280 requests / 92 fills / 1,155.374208
shares, net worst/best **-$30.1302 / +$428.6132**. Its resolved-only subset is
**-$2.1099 / -0.303c/share** on 68 fills, with 3 winning fills / 65 losing
fills and 2 winning conditions / 31 losing conditions. Top-five positive
events account for 100% of event PnL; leave-top5 is **-$30.20**. The pooled
extension confirms the single-day negative/tail-dependent result. See
`STAGE_T_FORWARD_POOLED_SETTLEMENT_REFRESH_2026-11-06_RESULT.md`.

### 13.2 Side / price decomposition

Using the same execution model and exact-outcome union, the discovery sample
splits cleanly by side:

- YES fresh <0.30: 398 fills, **+$305.35 / +5.79c**, CI [+$0.021, +$1.695];
- YES fresh <0.20: 353 fills, **+$294.54 / +5.94c**, CI [+$0.045, +$1.752];
- YES fresh <0.10: 341 fills, **+$288.97 / +5.92c**, CI [+$0.014, +$1.950];
- NO fresh: 924 fills, **-$462.60 / -6.88c**, CI [-$2.148, -$0.190];
- NO fresh >0.90: 673 fills, **-$307.15 / -6.38c**, CI [-$2.153, -$0.091],
  `REJECTED`.

All 2,108 primary signals are YES. The positive result is therefore a cheap-YES
target-taker branch, not broad two-sided replication. This is descriptive; the
frozen protocol is unchanged. Artifact:
`stage_t_signal_date_outcome_union_2026-10-27_11-03/SIDE_PRICE_DECOMPOSITION.json`.

### 13.3 Parameter stability and inventory context

The cheap-YES branch was not rescued by arbitrary gates:

- freshness 1h and 2h are positive with CI lower bounds +$0.021 and +$0.033;
  0–0.5h CIs cross zero, and 6h has only 94.07% coverage;
- delay 5s/15s have higher net but coverage 94.50%/94.69%; 30s is the only
  tested delay that passes 95% coverage and has CI above zero; 60s CI crosses
  zero;
- 1,031/2,108 signals have a prior same-condition NO BUY and 1,724/2,108 have
  a prior YES BUY in the available 10-25..11-03 activity capture;
- both prior-NO subsets are positive, so the branch is not purely a
  completion-leg artifact;
- the prior-YES add-on subset is +$291.85 / +6.14c but coverage is 94.89% and
  its forward counterpart remains DATA_BLOCKED.

These are descriptive sensitivities. No threshold, freshness, delay, side, or
inventory rule was changed in the frozen protocol. Artifacts:
`FRESHNESS_SENSITIVITY.json`, `DELAY_SENSITIVITY.json`,
`INVENTORY_CONTEXT.json`, and `SIDE_PRICE_DECOMPOSITION.json`.

## 14. Decision

**Stage T discovery is an exploratory positive at zero fee, but it is not a
GO.** The zero-fee CI lower bound is positive, the result survives
0.10–0.40 thresholds, and the order-level copy reconciles. However:

- the full-sample settlement coverage is exactly 95.0%, not comfortably above
  the existing gate;
- 10 filled conditions remain unresolved;
- the post-hoc later half is 89.9% covered and `DATA_BLOCKED`;
- fee-stressed CIs cross zero;
- the result is post-hoc and concentrated;
- the forward 2026-11-04 slice is only 10.3% settled and has fewer than 100
  fills.

No paper or live arm is authorized. The next valid action is to rerun the
frozen forward protocol only after its exact settlement coverage reaches 95%
and its existing fill gate is met, without changing the signal, delay, price,
slippage, depth, or inventory rules.

## 15. Artifacts

Current:

- `stage_t_signal_date_outcome_union_2026-10-27_11-03/README.md`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/PROTOCOL.md`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/SOURCE_AUDIT.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/outcomes_union.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/result.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/selected_signals.jsonl`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/AUDIT.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/AUDIT.md`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/CONCENTRATION.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/SIDE_PRICE_DECOMPOSITION.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/FRESHNESS_SENSITIVITY.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/DELAY_SENSITIVITY.json`
- `stage_t_signal_date_outcome_union_2026-10-27_11-03/INVENTORY_CONTEXT.json`
- `stage_t_forward_2026-11-04/FORWARD_STATUS.json`
- `stage_t_forward_2026-11-04/FORWARD_STATUS_UNION.json`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/README.md`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/RESEARCH_2026-11-05.json`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/AUDIT.json`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/VERIFIED_OUTCOMES.json`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/INVENTORY_CONTEXT.json`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/CONSISTENCY_AUDIT.json`
- `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z/SETTLEMENT_REFRESH_RUNBOOK.md`
- `scripts/target_taker_order_copy_oos.py`
- `scripts/target_taker_forward_status.py`
- `scripts/target_taker_settlement_refresh.py`
- `scripts/test_target_taker_order_copy_oos.py`
- `scripts/test_target_taker_settlement_refresh.py`
- `scripts/test_target_fill_copy_backtest.py`
- `scripts/test_target_taker_forward_status.py`

Historical / superseded:

- `stage_t_fresh_cheap_taker_signal_date_2026-10-27_11-03/` — 92.5%
  coverage, `DATA_BLOCKED`; superseded by the exact-outcome union.
- `stage_t_fresh_cheap_taker_chain_depth_2026-10-27_11-03/` — event-date
  sample; superseded.
- `stage_t_fresh_cheap_taker_2026-10-27_11-03/` — pre-chain/depth correction;
  superseded.
