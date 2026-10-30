# C — Execution gap: target desk vs our forward paper/replay

Status: **complete**. Read-only investigation except this report.
Target: `0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`.
Snapshot/current data: 2026-10-30 (Asia/Shanghai). All monetary numbers are USDC.

## 0. Verdict

**The negative forward result is real and is best explained by (e) absence of a
transferable edge in the selected high-priced NO carry, amplified by (b) adverse
fill/flow selection and (c) late/unproven-print fills. It is not explained by
capacity or pure queue position.**

Ranked mechanisms:

1. **(e) no transferable edge — primary, confidence 0.78.** Our q8590 actually
   bought NO at a share-weighted average of **0.8541** across all 311 fills;
   on the settled subset used for the outcome audit the average was **0.8597**
   and the realized NO frequency was **76.70%**. Even using the desk's own point-in-time
   weather model, the same 311 fills had model-expected P&L **-$248.97
   (-2.33c/share)**; **67.16%** of shares were bought above the model's fair NO
   value. The forward loss is therefore not an accounting artifact: the
   selected band was already negative under the model, and outcomes were worse
   than the model.
2. **(c) late/unproven-print fills — major accounting amplifier, confidence
   0.90 for magnitude, 0.05 for sign.** On the exact forward 120h tape, adding
   `--require-arrival-proof` changes the replay from **290 fills / -$619.93
   (-6.34c/sh)** to **258 fills / -$275.72 (-3.17c/sh)**. That removes 55.5%
   of the replay loss but leaves a clearly negative result. Historically the
   same proof collapses q8590 from **456 fills / +$1,575.18 (+8.33c)** to
   **82 fills / +$44.73 (+0.97c)**. Thus late-print credit explains the old
   positive headline and a large part of the paper magnitude, not the forward
   sign.
3. **(b) adverse-selection/flow gap — real contributor, confidence 0.70, but
   pure queue-capacity is rejected, confidence 0.85 against it as the root
   cause.** Target fills had positive post-fill markouts: **+0.80c at 10m,
   +0.40c at 1h**, pickoff **20.8% / 30.1%** across 1,705 matched fills. Our
   q8590 forward fills had **-0.94c at 10m, -2.03c at 1h**, pickoff **42.1% /
   49.2%**. Pre-fill 15m drift was similar (+0.26c ours vs +0.22 to +0.34c
   target), so the difference emerges after/through our fills, not before them.
   However, deeper FIFO stress improves q8590 unit edge (10.45c at 1x →
   16.43c at 10x), and actual forward fills exceeded replay fills. Queue depth
   alone is not what makes the result negative.
4. **(d) inventory/exit structure differs materially — confidence 0.80 that
   the gap is real, 0.35 that it alone explains the sign.** Target paired
   **61.6–74.6%** of conditions in the compared samples, merged **23.5–28.3%**
   of bought shares, and did **71 conversions in one 4h window**. Our q8590 had
   only **20/96 = 20.8%** paired conditions, merged **491/10,672 = 4.6%** of
   bought shares, and **0 conversions**. But target pair lock is thin
   (+$1,409 on 304,881 shares in the eight-window sample), while our residual
   settlement was -$695.54 on 9,781 replay shares. More merge alone does not
   plausibly turn -6c into +3.83c.
5. **(a) target-like selection is not implemented — confidence 0.90, but it is
   not sufficient as an explanation, confidence 0.30 that it explains the
   forward sign.** Our arm is a narrow, fixed NO band: NO 0.80–0.95, one
   condition per city-date event, mostly q 3–12h and low 24–48h, size 200/300,
   median NO fill 19.85 shares. Target is a broad two-sided small-size desk:
   NO 0.32–0.98 (median ~0.77), YES 0.00–0.69 (median ~0.22), median fill 5
   shares, ~4 buckets per event, ~49 cities, and median target-selected
   condition horizon ~37h. Target's own eight-window edge was still only
   **+0.425c/share**, and its actual recent 24h samples were near zero. A full
   target copy therefore would not obviously clear our 3.83c gate.

No single ledger, settlement, or merge bug explains the forward failure. The
dominant economic fact is that we paid ~0.85 for a 0.77-probability NO outcome,
with negative post-fill markout; the execution and inventory differences make
that worse, but do not originate the sign.

## 1. Samples and exact comparison basis

The target and the forward arm are **not fully contemporaneous**. I use the
following to avoid pretending they are:

- Target direct 4h overlap: `data/research/end_horizon/target_activity_2026-10-27_4h.jsonl`,
  window **2026-10-27 04:45:20Z–08:42:29Z**; 715 target trades.
- Target adjacent 24h samples:
  - `data/activity_windows/2026-10-24_1100_24h.jsonl`,
    2026-10-23 11:00Z–2026-10-24 10:59Z;
  - `data/activity_windows/2026-10-24_2130_24h.jsonl`,
    2026-10-23 21:30Z–2026-10-24 21:29Z.
- Our actual q8590 forward arm:
  `data/shadow_combined_q8590_low_s300_c1000_8095`, official start
  **2026-10-24T23:47:34Z**, 120h cutoff **2026-10-29T23:47:34Z**.
- Same-tape replay: `q8590_deep_dive/q8590_forward_window_replay.json`
  (frozen) and a current same-load A/B with the same flags and the current tape
  for arrival proof. The direct 4h overlap is the only exact time overlap.

The target 24h activity samples below have 99.8–99.9% settlement coverage after using `data/target_closed_2026-10-28.jsonl` as the fallback outcome source; the direct 4h sample has 97.9%.
Their unresolved-outcome accounting bounds are reported; they are not treated
as completed P&L.

## 2. Selection gap

### 2.1 Headline comparison

Target 24h is the `2026-10-24_2130_24h` file; q8590 is its 120h forward arm.

| Metric | Target (24h) | q8590 (120h) | Ratio / reading |
|---|---:|---:|---|
| Buys/fills | **7,268** | **311** | target has 23.4x count in 1/5 the time |
| Buy shares | **38,754.6** | **10,672.4** | 3.63x shares in 1/5 time |
| Buy dollars | **$17,930.5** raw / **$17,888.3** resolved | **$8,694.5** | target ~10.3x/day dollar turnover |
| Traded conditions | **598** | **96** | target daily breadth 6.2x |
| City-date events | **144** | **96** | target daily event count 1.5x our 5d count |
| Cities | **49** | **42** | target daily city breadth exceeds our 5d breadth |
| Market family | ~99% highest-temperature | 96/96 highest-temperature | same family |
| Median fill size | **5** | full q NO median **19.85** | 4x larger fills |
| p90 fill size | **8** | full q NO p90 **112.3** | 14x larger tail |

Target also has a much wider side mix:

| Side | Target 24h | q8590 120h |
|---|---:|---:|
| YES fills / shares / dollars | 3,596 / 20,368 / $4,295 | 64 / 547 / $46 |
| NO fills / shares / dollars | 3,672 / 18,386 / $13,635 | 247 / 10,126 / $8,649 |
| YES share of bought shares | **52.6%** | **5.1%** |
| YES share of buy dollars | **24.0%** | **0.5%** |

Target's YES buys are not a tiny pair-completion hedge: they are 0.21–0.23
average price and ~24% of buy dollars in the 24h sample. Our YES fills are
passive hedge completions at an average **0.084**, i.e. a different instrument
selection problem.

### 2.2 Price band and realized calibration

Target's 24h NO buys are mostly *below* NO 0.80; ours are entirely in
0.80–0.95.

Target 24h fill counts by raw price: NO <.80 **2,284**, .80–.85 **351**,
.85–.90 **349**, .90–.95 **419**, .95+ **269**. q8590 120h NO: **0**, **83**,
**128**, **36**, **0** in those same bands.

More important, target's fills are close to calibrated in the forward regime,
while ours are not:

| Sample | NO shares | NO avg price | NO realized win share | Raw NO edge |
|---|---:|---:|---:|---:|
| Target 10-23/24 24h | 18,722.7 | **0.7462** | **74.83%** | +0.21c |
| Target 10-23→24 21:30 24h | 18,386.2 | **0.7416** | **75.68%** | **+1.52c** |
| q8590 forward 120h (settled audit subset) | 7,812.8 | **0.8597** | **76.70%** | **-9.26c** |

Target YES is similar: 24h sample 2 YES avg **0.2172**, realized YES win share
**23.69%**; sample 1 YES avg **0.2328**, win **23.08%**. Target is buying near
the realized outcome frequency, not a high-probability favorite at a 95%+
historical win rate.

For q8590, the model was already negative before settlement: fill-price model
expectation **-$248.97 / -2.33c**; realized at the gate was **-$709.80 /
-6.65c**. In the old eight-window replay, model expectation was **-$370.60
(-1.78c)** but realized was **+$2,174.05 (+10.49c)**: the positive old result
was largely an unusually favorable NO outcome, not a favorable purchase price.

### 2.3 Horizon and breadth

Target's eight-window target-selected rows (`target_pair_selection_8w_2026-10-27.json`)
have median first-fill **37.2h** to expiry; 1,344 of 1,825 paired conditions are
in 24–48h. q8590's 120h NO fill distribution is:

- 0–6h: **51/247 = 20.6%**
- 6–12h: **102/247 = 41.3%**
- 12–24h: **4/247 = 1.6%**
- 24–48h: **90/247 = 36.4%**

Its median NO horizon is **9.62h** (share-weighted **11.63h**). The q sleeve is
therefore much shorter-horizon and one-bucket-per-event relative to the target
selector. Target's raw recent 4h windows still span 6–48h, so this is a
distributional gap, not a claim that every target fill is 37h.

## 3. Execution: price vs mid, size, timing, adverse selection

### 3.1 Fill price relative to the recorded book mid

Using `scripts/target_execution.py --max-age 900`:

| Sample | Matched buys | Mean mid−fill | Median | Below bid | At bid | At ask / above | Missing |
|---|---:|---:|---:|---:|---:|---:|---:|
| Target 10-23/24 24h | 6,645 / 7,268 | **+1.96c** | +1.50c | 25.8% | 40.2% | 14.2% / 3.4% | 8.6% |
| Target 10-27 4h | 702 / 715 | **+1.61c** | +1.50c | 22.2% | 42.6% | 13.8% / 3.8% | 1.8% |
| q8590 120h | 311 / 311 | **+1.55c** | +1.50c | 7.4% | 90.0% | 0.0% / 0.0% | 0.0% |

Target is not simply a "better passive join": 22–26% of its fills are below the
last recorded bid and ~14–22% are at/above the ask. Our recorded fills are
almost entirely at-bid maker fills. Some below-bid target observations may be
stale book or hidden-liquidity effects; they are descriptive, not an exchange
order-lifecycle proof.

### 3.2 Fill size and outcome asymmetry

Target median 5 / p90 8 shares in both the 24h and 4h samples. q8590's NO
fills are mean **40.99**, median **19.85**, p90 **112.34**, max **282.43**
shares. Large size is itself a selection variable.

From the forward size/outcome audit:

| Sleeve | Losing-condition average shares | Winning-condition average shares | Loss/win |
|---|---:|---:|---:|
| q8590 q | 134.19 | 84.38 | **1.59x** |
| q8590 low | 124.42 | 107.48 | **1.16x** |
| target 10-24 24h all legs | 39.74 | 38.50 | **1.03x** |
| target 10-24 11:00 24h all legs | 45.35 | 40.91 | **1.11x** |
| target 10-27 4h all legs | 18.17 | 17.03 | **1.07x** |

Our losers preferentially receive larger fills; target's recent samples show
only a weak size/outcome relationship.

### 3.3 Pre-fill vs post-fill drift

Markout definition: same-side book mid at fill/print time plus horizon minus
fill price; negative is adverse for a buy. The target calculation uses 1,705
matched fills from the two 4h windows (10-25 06:00–10:00Z and 10-27
04:45–08:42Z). q8590 uses its 311 actual 120h fills.

| Sample | Pre-fill mid move, 15m | Post-fill 10m | Post-fill 1h | Pickoff 10m / 1h |
|---|---:|---:|---:|---:|
| Target 10-25 4h | +0.22c | **+0.76c** | -0.03c | 21.4% / 31.1% |
| Target 10-27 4h | +0.34c | **+0.85c** | **+1.04c** | 19.8% / 28.8% |
| Combined target 4h | — | **+0.80c** | **+0.40c** | **20.8% / 30.1%** |
| q8590 actual 120h | **+0.26c** | **-0.94c** | **-2.03c** | **42.1% / 49.2%** |

The pre-fill drift is similar; the post-fill divergence is not. This is the
signature of target receiving less informed, smaller, better-priced flow, and
our quotes being picked off by post-fill repricing. It does not prove a target
queue-position advantage because the target order lifecycle is not observable.

### 3.4 Timing and cancel/replace

- q8590's configured cycle is **30s**, book keep **300s**, queue multiplier
  **1.0**, sticky quotes, q size 200/67, low size 300.
- In the same-window replay, fill-time quote age has median **92s**, p90
  **148s**, max **266s**. 263/290 replay fills are exactly at the recorded
  quote bid; this is a virtual maker fill.
- Actual shadow fills show print-to-event delay median **506s**, p90 **990s**,
  max **1,960s**. The tape is batch/late-delivered; fill matching uses the
  older print timestamp.
- Target's activity API gives executed trades, merges, conversions and
  redeems, but **not order submissions, cancels, replaces, exchange order IDs,
  or queue position**. Target cancel/replace frequency is therefore unknown.
- `fill_audit.py --window 7200` is `flagged: none` for currently audited arms,
  but this is an audit against our paper fill model, not account-confirmed
  exchange fills. `REPORT_24_TERMINAL` found no ledger mismatch (max report-vs-
  event difference $0.0047), so the negative result is not a bookkeeping
  failure.

## 4. Pair completion, inventory, merge, conversion, residual

### 4.1 Target's actual inventory machinery

Target is structurally a merge/convert/redeem desk, not a directional NO carry:

- 10-24 21:30 24h: **1,781 MERGE**, **290 CONVERSION**, **255 REDEEM** rows.
- 10-27 4h: **200 MERGE**, **71 CONVERSION**, **27 REDEEM**; resolved
  activity P&L **+$182.30 / +4.69c** (97.9% coverage, bound +$153.22..+$348.55).
- 10-24 21:30 24h resolved P&L: **+$664.59 / +1.75c** (99.8% coverage);
  the adjacent 10-23 11:00 24h sample is **-$4.14 / -0.01c** (99.9%).
- Long-run structure snapshot (`target_longterm_structure_2026-10-28.txt`):
  total **+$33,484**; paired conditions **+$165,238**; YES-only
  **-$137,749**; NO-only **+$5,995**. Pairing offsets the YES/NO single-leg
  losses; it is not itself a large per-share edge.

Target eight-window paired-condition sample: **1,825/2,447 = 74.6%** paired;
merge completion **98.5% of paired shares**; pair cost median **0.9806**;
68.7% of pairs cost <=1; pair lock **+$1,409.39**; residual **-$112.90**;
total **+$1,296.49 / +0.425c/share**.

B's activity cash reconstruction reports pair lock **+$1,304.99** for the same
total and buy shares. C uses per-condition VWAP synthetic locking; B uses
activity cash flows. The totals reconcile, but the lock/residual split is
method-dependent and must not be mixed across reports.

### 4.2 Our forward inventory

Reconstructing q8590 events through the official 120h cutoff:

- fills: **311**, shares **10,672.39**, buy **$8,694.46**
- conditions with both legs: **20/96 = 20.8%**
- merges: **33 events / 491.13 shares / +$21.45 merge P&L**
- settlements: **72 / -$731.25**
- residual: **2,556.46 NO shares**, cost **$2,144.35** (all residual is NO)
- realized: **-$709.80**; eq_mkt **-$1,152.97**; coverage **89.2%**

The same-window replay is close: **290 fills / 9,781.12 shares / +$31.50
merge / -$695.54 settlement / -$42.29 mark / -$706.34 total**. It had
577.43 merged shares (5.9% of bought shares), versus target's 23.5–28.3%.

The closest broad target-like replay available (YES 0.10–0.50 + NO 0.80–0.95,
six windows, queue/sticky) was still negative: size 5 **-$235 / -0.60c /
1-of-6 positive**; size 20 **-$625 / -0.45c / 3-of-6 positive**. Merge was
positive (+$915 / +$3,347) but residual settlement was more negative
(-$1,150 / -$3,972). This is only an approximation to the target, not a target
selector replay; it is why "add target-like bands" alone is not evidence of
transferable alpha.

## 5. Arrival proof and same-tape replay

### 5.1 Historical eight-window q8590

Frozen tape, current code, same q8590 config:

| Replay | Fills | Buy | Shares | Realized | Unit |
|---|---:|---:|---:|---:|---:|
| baseline | 456 | $15,470 | 18,919 | **+$1,575.18** | **+8.33c** |
| require-arrival-proof | 82 | $3,900 | 4,601 | **+$44.73** | **+0.97c** |
| model-expected, baseline | — | — | — | -$344.48 | -1.82c |

Strict proof removes **82% of fills and 88% of the reported edge**. The old
positive result therefore depended materially on fills whose arrival was not
independently demonstrated.

### 5.2 Forward 120h

The gate snapshot for q8590 is `FAIL:realeqcovunit`:

- **311 fills**, buy **$8,694**, shares **10,672**, realized **-$709.80**,
  eq_mkt **-$1,152.97**, unit **-6.65c**, coverage **89.2%**, cash DD
  **$756.12**, open **$2,144**.
- Same-window frozen replay: **290 fills**, **-$706.34 total**; same-window
  current-load baseline: **290 fills**, **-$619.93**, **-6.34c**.
- Same current-load replay with `--require-arrival-proof`: **258 fills**,
  buy **$7,073.92**, shares **8,710.11**, merge **+$25.49**, settlement
  **-$275.07**, mark **-$26.15**, total **-$275.72 (-3.17c)**.

Falsifier result: if unproven/late-print fills were the only reason for the
forward loss, the strict forward replay should be non-negative. It is still
negative. Falsifier for capacity/queue: our max inventory was **$4,081** below
the **$7,500** cap, and larger-size low arms lost more (s20 -1.77c, s30
-6.48c, s100 -9.22c), so more capacity was not the missing positive factor.

## 6. Capacity and capital-cycle gap

- Target 24h raw: **7,268 buys / 38,754.6 shares / $17,930.5**.
- q8590 120h: **311 buys / 10,672.4 shares / $8,694.5**, about **62 buys,
  2,134 shares and $1,739/day**.
- Target 28-window capital-cycle snapshot: peak working capital median
  **$636.96**, p90 **$1,347.46**, max **$2,099.09**; daily buys median
  **$20,433.8**.
- q8590 maximum inventory **$4,081**; residual cost **$2,144**;
  exposure cap **$7,500**. The cap did not bind.

Target gets much more turnover from smaller tickets because it pairs/recycles
across a much broader universe. Our narrow high-NO book has lower fill count,
less pairing, and more trapped residual per dollar traded. This is a capacity
and inventory-cycle difference, but not evidence that increasing our size would
help; the observed size/outcome relation runs the other way.

## 7. Mechanism scorecard

| Mechanism | Verdict | Decisive evidence | Confidence |
|---|---|---|---:|
| (a) target-like selection missing | **True structurally; false as sole explanation** | target NO .742–.746 vs our .854 all / .860 settled; target pairs 61.6–74.6% vs ours 20.8%; target own 8w edge only +0.425c | 0.90 / 0.30 |
| (b) queue/flow advantage | **Flow/adverse-selection gap real; pure queue depth rejected** | target post-fill +0.80c/+0.40c vs ours -0.94c/-2.03c; deeper queue raises our unit edge | 0.70 / 0.85 |
| (c) unfilled/late-print leakage | **Confirmed as a major magnitude/backtest mechanism; not the sign** | forward strict -$275.72 vs baseline -$619.93; historical +$1,575 → +$44.73; strict still negative | 0.90 |
| (d) inventory/exit differences | **Real and large; insufficient alone** | 4.6% vs 23.5–28.3% merged shares; 0 vs 71 conversions/4h; target pair lock thin | 0.80 / 0.35 |
| (e) no transferable edge | **Primary explanation** | settled NO bought at .860 vs 76.7% win; model expected -2.33c; actual -6.65c; historical edge collapses under arrival proof | **0.78** |

Overall confidence in the ranked verdict: **0.80**. Confidence that the paper
sign is not a ledger/accounting artifact: **0.90**. Confidence in the exact
percentage decomposition between (b)/(c)/(d)/(e): **0.65** because there are no
account-confirmed live fills and target order lifecycles are not public.

## 8. Unknowns / limits

1. **No real live fill sample.** All forward results are paper/shadow fills.
   There are no exchange-confirmed order IDs, fills, partial fills, rejections,
   or cancel acknowledgements. Real execution could be worse or better.
2. **Target cancel/replace and queue position are unobservable** from the
   Data API activity rows. The target's positive markout is evidence of a
   better fill selection; it does not identify whether the cause is queue,
   hidden orders, cancel speed, tick size, or condition selection.
3. **Target samples are discontinuous.** The 4h and 24h windows are not a
   complete same-period ledger. Target 24h known-outcome coverage is
   99.8–99.9%; unresolved accounting bounds are:
   - 10-23/24 24h (99.9% covered): **-$28.93 .. +$230.93**
   - 10-23→24 21:30 24h (99.8% covered): **+$622.48 .. +$1,397.25**
   - 10-27 4h (97.9% covered): **+$153.22 .. +$348.55**
4. **Target `realizedPnl` is contaminated by merge/conversion cash.** The
   activity-flow reconstruction used here excludes unresolved conditions and
   caps merge at `min(YES,NO)`; it is the cleanest available target ledger,
   not a literal per-trade cash account.
5. **Forward strict replay lacks exact `resolution_ts`.** The current strict
   run used the documented endDate + settle-grace fallback. Baseline and strict
   use the same fallback, so the A/B sign comparison is valid; exact settlement
   timing is not.
6. **Book-relative execution classes are descriptive.** A fill below the last
   recorded bid can be a stale snapshot or hidden liquidity. The target
   execution numbers are not an order-book reconstruction of target orders.

## 9. Exact commands used

Target activity/P&L:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_activity_econ.py \
  --closed data/target_closed_2026-10-28.jsonl \
  --glob 'data/activity_windows/2026-10-24_1100_24h.jsonl'
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_activity_econ.py \
  --closed data/target_closed_2026-10-28.jsonl \
  --glob 'data/activity_windows/2026-10-24_2130_24h.jsonl'
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_activity_econ.py \
  --closed data/target_closed_2026-10-28.jsonl \
  --glob 'data/research/end_horizon/target_activity_2026-10-27_4h.jsonl'
```

Target and shadow execution-vs-mid:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_execution.py \
  --glob 'data/activity_windows/2026-10-24_2130_24h.jsonl' --max-age 900
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_execution.py \
  --glob 'data/research/end_horizon/target_activity_2026-10-27_4h.jsonl' --max-age 900
PYTHONDONTWRITEBYTECODE=1 python3 scripts/target_execution.py \
  --glob '/tmp/no_target_activity_does_not_match' \
  --shadow-dir data/shadow_combined_q8590_low_s300_c1000_8095 --max-age 900
```

Shadow adverse selection:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/adverse_selection.py \
  --dir data/shadow_combined_q8590_low_s300_c1000_8095 --top 8
```

The target post-fill markout used the same
`adverse_selection.fill_drifts()` code. The exact driver was:

```bash
PYTHONPATH=scripts PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import json, statistics
import adverse_selection as ad
paths = ['data/activity_windows/2026-10-25_1800_4h.jsonl',
         'data/research/end_horizon/target_activity_2026-10-27_4h.jsonl']
fills = []
for p in paths:
    for line in open(p):
        r = json.loads(line)
        if r.get('type') == 'TRADE' and r.get('side') == 'BUY':
            leg = (r.get('outcome') or '').lower()
            if leg in ('yes', 'no'):
                fills.append(dict(cond=r['conditionId'], leg=leg,
                                  price=float(r['price']), size=float(r['size']),
                                  print_ts=float(r['timestamp']),
                                  slug=r.get('eventSlug', '')))
idx = ad.load_mid_index({f['cond'] for f in fills})
rows = ad.fill_drifts(fills, idx)
for h in (600, 3600):
    v = [r[f'drift_{h}'] for r in rows if r.get(f'drift_{h}') is not None]
    print(h, len(v), statistics.mean(v), statistics.median(v),
          sum(x < -0.01 for x in v) / len(v))
PY
```

q8590 cutoff filtering used `event.ts` in
`[2026-10-24T23:47:34Z, 2026-10-29T23:47:34Z)`. That filter gives 311 fills,
10,672.39 shares, $8,694.46 buy, 76.70% settled NO win rate, and the
markout values above.

Current-load same-tape A/B command flags (in-memory output shim used because
`combined_historical_replay.py` requires `--out` and the investigation was
allowed only one report write):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/combined_historical_replay.py \
  --start 2026-10-24T23:47:34Z --end 2026-10-29T23:47:34Z \
  --settle-cutoff 2026-10-29T23:47:34Z --family highest \
  --exposure 7500 --max-event 1000 --max-quotes 300 \
  --q-size 200 --q-min-leg 0.85 --q-max-leg 0.90 \
  --q-min-hours 3 --q-max-hours 12 --q-min-edge 0.02 --q-improve 0 \
  --sleeve-priority q-low --low-size 300 \
  --low-min-leg 0.80 --low-max-leg 0.85 \
  --low-min-hours 24 --low-max-hours 48 --low-min-edge 0.03 --low-improve 0 \
  --book-age 300 --mark-max-age 300 --cycle 30 --queue-mult 1 \
  --mid-hist-mode cycle --paper-arrival-filter --sweep-dedup --gate \
  --pyes-file data/weather/pyes_ledger.jsonl \
  --out /dev/stdout
```

Add `--require-arrival-proof` for the strict arm. The script's `/dev/stdout`
path guard writes `--out.tmp`; the in-memory shim intercepted only that write.
No replay payload was persisted.

Fill audit:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/fill_audit.py --window 7200
```

Result: `flagged: none` for the active audited arms; this is a paper-model
audit, not live-fill parity.

## 10. Primary evidence files consulted

- `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`
- `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_24_TERMINAL_20261030T0255Z.md`
- `data/research/end_horizon/forward_failure_forensics_2026-10-30/q8590_deep_dive/`
  (`q8590_forward_window_replay.json`, baseline/strict/arrival-proof JSON,
  `model_vs_actual.txt`, `size_outcome.txt`, `city_mix.txt`, `fairvalue_bins.txt`)
- `data/research/end_horizon/target_pair_selection_8w_2026-10-27.json`
- `data/research/end_horizon/target_longterm_structure_2026-10-28.txt`
- `data/research/end_horizon/target_live_behavior_2026-10-25_1000_4h.json`
- `data/research/end_horizon/target_live_behavior_2026-10-27_4h.json`
- `data/activity_windows/2026-10-24_1100_24h.jsonl`
- `data/activity_windows/2026-10-24_2130_24h.jsonl`
- `data/target_closed_2026-10-28.jsonl` (latest fallback final outcomes)
- `data/target_truth_2026-10-30/input_sha256.txt`
- `data/research/end_horizon/target_activity_2026-10-27_4h.jsonl`
- `data/shadow_combined_q8590_low_s300_c1000_8095/{state.json,events.jsonl,heartbeat.txt}`
- `data/forward_h12/start.json`
- `data/forward_h12/gate/shadow_combined_q8590_low_s300_c1000_8095_120h_20261029T235454Z.txt`
- `scripts/shadow.py`, `scripts/quote_engine.py`, `scripts/combined_historical_replay.py`,
  `scripts/target_execution.py`, `scripts/adverse_selection.py`, `scripts/fill_audit.py`
- `FINDINGS.md` §§585–586

**Final verdict:** (e) no transferable edge is primary, with (b) adverse flow/
pickoff and (c) late/unproven-print fill credit as amplifiers; (a) missing
target-like selection and (d) inventory/exit/conversion gaps explain why our
book looks unlike the target and why target capacity is not reached, but they
do not by themselves explain the forward negative sign. **Confidence 0.80.**
