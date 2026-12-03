# Target Behavior Replication Protocol — Draft

- **Status:** DRAFT; not frozen, not run.
- **Production:** NO-GO.
- **Goal:** reproduce the target's observable action path before evaluating P&L.
- **Non-goal:** another merge-only or static-band strategy.

## 1. Hypothesis

A causal, state-dependent policy can reproduce the target's:

1. contiguous bucket-range selection;
2. first-leg side, size, and timing;
3. direct completion, conversion, and merge sequence;
4. selected residual inventory path.

If behavioral fidelity fails, P&L is not interpretable as target replication.

## 2. Unit of analysis

A **city-date weather event** and its condition-level inventory vector.

State at time `t`:

- event ladder and bucket index;
- decision-time YES mids and spreads;
- available depth at the touch;
- time to resolution;
- current YES/NO inventory per condition;
- pair cost per condition;
- selected range and position within range;
- conversion feasibility and decoded index sets;
- recent signed flow and trade activity;
- capital and exposure caps.

Action labels from target activity:

- BUY YES / BUY NO;
- size bucket (target median 5 shares);
- price relative to touch (at bid, inside spread, at/above ask);
- MERGE;
- CONVERT with decoded index set;
- REDEEM;
- no action.

## 3. Data splits

### Development

- **2026-10-14 through 2026-10-18**
- target activity, decoded conversions, event metadata, local book tape.
- used to fit selection, side, and conversion policies.

### Validation

- **2026-10-19 through 2026-10-21**
- never used to fit thresholds or model parameters.
- minimum 30 events with >=50% decision-time book coverage.

### Behavioral holdout

- **2026-10-22 through 2026-10-23**
- available target pair-selection rows: about 15 events in the current local
  selection analysis.
- this is too small for a definitive P&L claim; it is a behavioral holdout only.
- the 10/22–25 window was used by an earlier conversion-basket P&L study, so it
  is **not globally pristine** for economics.

### Future P&L holdout

A genuinely forward, non-overlapping target-activity window after the protocol
is frozen. Do not use the historical conversion-basket window as independent
P&L confirmation.

## 4. Stage A — selection replication

### Model

Predict the target range size `k` from causal features:

- event bucket count;
- YES-mid concentration and entropy;
- top-4/top-5/top-6 mass;
- max YES mid;
- spread and book coverage;
- city and time-to-resolution;
- recent flow.

Then choose the top-k contiguous window by YES mid.

### Metrics

- exact set match;
- mean IoU;
- target-bucket coverage;
- `k` mean absolute error and exact accuracy;
- per-size accuracy for `k=4,5,6,7`.

### Draft gates

- >=30 validation events with >=50% coverage;
- exact set match >= **50%**;
- mean IoU >= **0.75**;
- target-bucket coverage >= **0.85**;
- `k` exact accuracy >= **50%**.

These gates are draft. They must be frozen before validation is opened.

## 5. Stage B — first-leg side and timing

### Model

- two-sided quote/fill process, not a side classifier on fills;
- size 5 shares;
- entry window 24–48h before resolution;
- passive quote at best bid + one tick, with an observed-price ceiling;
- the observed first side is a fill outcome, not necessarily a chosen side.

### Metrics

- size MAE;
- entry-hour MAE;
- fill price minus mid;
- fraction at/inside bid;
- quote age at fill;
- side-specific fill probability and post-fill markout, only if order-lifecycle
  data are available.

### Draft gates

- median size within 5 ± 2 shares;
- median entry hour within 37 ± 8h;
- median fill price minus mid <= **-0.5c** (better than mid) or at least not
  worse than the target's observed +1.5c advantage after accounting for tape
  limitations;
- side replication is **DATA_BLOCKED** unless submissions, cancels, and queue
  position are observable.

## 6. Stage C — completion, conversion, and merge

### Model

- direct opposite BUY only when pair cost <= 1.00 - 0.01;
- conversion only when the required selected NO inventory exists;
- conversion bit choice predicted from inventory and merge feasibility;
- immediate merge when matched shares exist;
- no generic unselected-tail carry.

### Metrics

- direct pair completion;
- merge / buy shares;
- median time to opposite leg;
- conversion count and `k` distribution;
- conversion-bit exact match;
- post-conversion merge share on selected buckets;
- inventory-path L1 distance / cosine similarity.

### Draft gates

- pair completion >= **60%**;
- merge / buy shares >= **15%**;
- conversion-bit exact match >= **50%** on validation;
- post-conversion selected-bucket merge share >= **95%**;
- inventory-path similarity >= **0.75**.

## 7. Stage D — execution

### Metrics

- post-fill 10m and 1h markout;
- pickoff rate;
- fill-size/outcome ratio;
- queue-stressed fill fraction;
- arrival-proof fill fraction;
- unresolved inventory.

### Draft gates

- 10m markout >= **-0.5c**;
- 1h markout >= **-1.0c**;
- pickoff 10m <= **35%**;
- queue-stressed fills retained >= **50%**;
- unresolved cost fraction <= **25%**.

## 8. Stage E — economics

Only after Stages A–D pass:

- exact weather fee;
- one-tick slippage;
- 0.5c and 1c fee stress;
- 50% fill stress;
- event-level bootstrap;
- top-1/top-5 concentration;
- all-unresolved-win and all-loss bounds;
- date and city stability;
- cash drawdown and capital velocity.

No P&L result from Stage E may override a failed behavioral gate.

## 9. What would make this fail closed

- fewer than 30 validation events with adequate coverage;
- selection or side behavior not reproduced;
- conversion index-set coverage below the frozen threshold;
- inventory path not reproducible;
- post-fill markout worse than the frozen floor;
- unresolved or settlement coverage below 95%;
- concentration or fee stress failure;
- any use of future books, future prints, or future settlement in state.

## 10. What is explicitly excluded

- no live orders;
- no private keys or live credentials;
- no leverage;
- no paper/live arm;
- no restoration of old 27 arms, target-v4, failed b250, or terminal-failed
  120h finalists;
- no P&L-first parameter sweep.

## 11. Next action

Before freezing this protocol:

1. compute `k` features and a simple causal k model on development;
2. check validation coverage and event counts;
3. extend event metadata to 10/24–25 if a larger behavioral holdout is needed;
4. freeze the protocol and hashes;
5. run Stage A only.

Do not run Stage E before Stage A–D evidence exists.

## Update after Stage A exploratory run

The first causal `k` model failed the draft behavioral gate:

- CV-selected `rf_reg` validation range exact **18.2%**;
- mean IoU **0.792**;
- target coverage **87.2%**;
- constant `k=5` was **17.4% / 0.798 / 89.9%**;
- oracle-k was **63.6% / 0.877 / 92.6%**.

The model did not beat the constant baseline. Stage B–E must not run from this
model. The next iteration must either improve decision-time features (spread,
depth, weather uncertainty) or pre-register a coverage-oriented behavioral
target. Do not lower the exact-match gate after seeing validation.

---

## 2026-11-04 revision after Stage A failure

The original Stage A exact static-range gate is **failed and closed**. It is
not revised downward. The reason is documented in `STAGE_A_ROOT_CAUSE.md`: the
final selected set is an outcome of a sequential BUY/completion/conversion/
merge path, while Stage A treated it as a single-time `k` decision.

The next protocol is therefore a **new action-level hypothesis**, not a
relaxation of the failed exact-range gate.

### Stage B first: first-leg fill-process replay

Use only causal state at the first observed target BUY. Reproduce:

- size;
- entry time;
- quote placement relative to the touch;
- fill process and post-fill inventory response.

The observed side is treated as an execution outcome. A two-sided maker can
quote both sides; whichever quote fills first becomes `first_side`. Public fills
cannot identify the side decision without submissions, cancels, and queue
position.

Pre-registered behavioral gates for the new Stage B draft:

- median predicted size in **5 ± 2 shares**;
- median entry time in **37 ± 8h** before resolution;
- at least **70%** of entries in the 24–48h window;
- quote/fill process gates only if order-lifecycle data are available;
- otherwise side replication is **DATA_BLOCKED**, not passed by a classifier.

The existing 10/24–26 sample provides descriptive Stage B baselines:

- observed-price side mapping: **94.4%** (non-causal; the fill price contains
  the side);
- causal pre-trade YES-mid side accuracy: **50.9%** on 639 covered rows;
- reproducible mid + prior-inventory side model: **56.7%** on the 10/24–26
  holdout;
- median size: **5 shares**;
- median entry time: **37.7h**;
- 24–48h share: **75.6%**.

The size and timing baselines are supported descriptively. The old side gate is
replaced by a fill-process gate; without order-lifecycle data it is
**DATA_BLOCKED**. Passing the remaining gates would mean the first-leg process
is reproducible, not that the strategy is profitable. See
`SIDE_IS_FILL_DETERMINED.md`.

### Stage C second: action-sequence and inventory-path replay

At each target action timestamp, predict the next action:

- BUY YES / BUY NO;
- MERGE;
- CONVERT;
- no action.

Then evaluate:

- next-action accuracy;
- condition/action overlap;
- size error;
- conversion-bit overlap;
- selected-bucket merge share;
- inventory-path similarity.

Draft gates remain those in Stage C above, but the action type and inventory
path become the primary evidence. Exact final-set match remains a diagnostic,
not a substitute for the sequence path.

### Historical promotion gate: Stage D and E

No execution or PnL run is allowed until Stage B and Stage C pass their frozen
behavioral gates. The 10/24–26 sample is not a pristine economic holdout and
must not be used to promote a strategy. Stage D/E were later run as exploratory
diagnostics only; their rejection does not relax this gate.

### Freeze requirement

Before the new Stage B replay is run:

1. write the exact feature list and action-label definition;
2. freeze the date split and gates;
3. hash the source files;
4. run only the behavioral replay;
5. archive a zero-trade or negative result without tuning on the holdout.

---

## 2026-11-04 Stage C exploratory result

The conditional action replay has now been run. It is documented in
`STAGE_C_RESULT.md` and archived in `stage_c_action_sequence/`.

Rules:

- MERGE the condition with the largest matched YES/NO inventory once the
  matched amount is at least 1 share;
- otherwise choose the NO-amount threshold that maximizes immediate
  post-conversion mergeable inventory, and convert every condition at or above
  that threshold;
- conversion amount equals the minimum NO balance in the selected set.

On 417 fully reconciled events from 2026-10-14..21:

- MERGE exact: **91.1%**;
- CONVERSION bit exact: **83.4%**;
- endogenous action type: **99.8%**;
- post-conversion selected-bucket merge: **100.0%**;
- conditional inventory-path cosine: **99.88%**.

These are gate-style exploratory diagnostics, not a formal Stage C pass. The
split is post-hoc, the sample overlaps prior research, and BUY arrival is
exogenous. The 2026-10-22..24 extension has only 12 clean events and is
**DATA_BLOCKED_INSUFFICIENT_CLEAN_EVENTS**.

Stage B side remains **DATA_BLOCKED**. The reproducible side diagnostic reaches
only **56.7%** on 10/24–26 and is archived in `stage_b_side_model/`.

Stage D and Stage E were later run only as exploratory execution diagnostics
and were rejected. No paper arm, live order, private key, leverage, commit, or
push is authorized.

---

## 2026-11-04 Stage D execution pilot result

The target-fill copy pilot is documented in `STAGE_D_RESULT.md`.

On 2026-10-14..21, 59,342 target BUY signals produced 38,163 causal-book
requests at `t+30s`.

- unfiltered taker copy: **-$5,796.97**, **-3.16c/share**, event CI negative;
- unfiltered maker copy: **-$1,101.97**, **-4.47c/share**, event CI negative;
- taker with a 1c adverse-slippage filter: **+$346.51**, **+0.77c/share**, CI
  **[-$0.80, +$2.15]**;
- same variant at 0.5c fee: **+$122.69**; at 1c fee: **-$101.13**;
- later 2026-10-22..24 extension: **-$139.92**, **-2.02c/share**.

The target's exact activity P&L on the same eight windows is **+$1,449.98**
(+0.47c/share). The execution gap dominates the inventory rule.

Stage D remains **NOT PASSED**. The 1c filtered taker copy is an in-sample
near-miss, not a promotable strategy. No PnL, paper, or live arm is authorized.

---

## 2026-11-04 Stage E target-price quote result

Stage E quoted at the target's observed fill price after 30s and retained the
shared print-capacity model. It is documented in `STAGE_E_RESULT.md`.

- 25% print capture: 6,559 fills, net **-$799.30**, **-3.44c/share**, CI
  **[-$2.94, -$0.86]**;
- 100% print-capture upper bound: 7,891 fills, net **-$869.14**,
  **-2.43c/share**, CI **[-$3.37, -$0.68]**;
- 2026-10-22..24 extension: 849 fills, net **-$50.40**, DATA_BLOCKED by fill
  count.

Stage E is **REJECTED**. Public prints do not identify the target's queue
position, cancel/replace behavior, or account-level fill priority.

---

## 2026-11-04 Stage F two-sided quote result

Stage F ignored the observed first side and quoted both YES and NO at the
current best bid for each target first-entry condition. The static 8-hour
replay is documented in `STAGE_F_RESULT.md`.

- 2,333 source first-buy requests;
- 2,102 quote requests with a causal book;
- 1,360 filled quote requests; 2,781 fill events;
- net **-$158.77**, unit edge **-2.28c/share**;
- event CI **[-$0.88, -$0.10]**, settlement coverage 100%;
- top-5 event share 11.0%.

The primary base case failed. The frozen protocol stopped without fee stress or
later-date tuning. Stage F is **REJECTED**. Static two-sided quoting is not a
replication of the target's edge.

---

## 2026-11-04 Stage G dynamic two-sided quote result

Stage G refreshed both quotes on every causal book update. It is documented in
`STAGE_G_RESULT.md`.

- 2,333 source first-buy conditions; 1,934 with any causal book update (82.9%);
- 237,336 quote updates and 15,522 fills;
- net **-$143.11**, unit edge **-0.338c/share**;
- event CI **[-$1.15, +$0.45]**, settlement coverage 100%;
- top-5 event share 17.0%, peak event capital $70.18.

Dynamic refresh improved unit economics versus static Stage F but remained
negative. Stage G is **REJECTED**. The next distinct mechanism is
inventory-aware quote sizing, not another static parameter sweep.

---

## 2026-11-04 Stage H inventory-aware quote result

Stage H capped each side at one target-size lot of current open inventory and
applied Stage C actions immediately after every fill. It is documented in
`STAGE_H_RESULT.md`.

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 238,387 quote updates and 10,957 fills;
- net **-$239.11**, unit edge **-0.850c/share**;
- event CI **[-$0.88, -$0.24]**, settlement coverage 100%;
- top-5 event share 11.2%, peak event capital $41.88.

Inventory feedback reduced fills and capital but worsened unit economics.
Stage H is **REJECTED**. The public-tape-only quote-replay family is exhausted;
the next valid work requires order lifecycle/queue data or a different target
layer.

---

## 2026-11-04 Stage I FIFO queue-ahead result

Stage I replaced the fixed 25% haircut with displayed-depth queue-ahead. It is
documented in `STAGE_I_RESULT.md`.

- 2,333 source conditions; 1,934 with any causal book (82.9%);
- 237,336 quote updates and 4,714 fills;
- net **-$177.15**, unit edge **-0.796c/share**;
- event CI **[-$1.02, +$0.14]**, settlement coverage 100%;
- top-5 event share 14.9%, peak event capital $99.47.

The FIFO model cut fills by about 70% but remained negative. The remaining
fills were adversely selected. Stage I is **REJECTED**. Public-tape-only
execution replication is exhausted; the next valid work requires order
lifecycle/account data or a different target layer.
