# Investigation B: repeatable mechanism of `0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`

**Date:** 2026-10-30 (Asia/Shanghai)  
**Mode:** read-only investigation; this is the only file written. Python was run with `-B` / `PYTHONDONTWRITEBYTECODE=1` so no `__pycache__` or runtime state was created.

## Verdict first

**Best single classification: a multi-leg inventory-conversion desk with a real but small weather-favorite-carry core, whose headline net profit is materially amplified by a concentrated directional YES/tail residual.**

This is **not** best described as a cheap-YES market maker. Cheap YES is a large persistent loss. It is also **not purely** a favorite-carry desk: clean single-leg NO 0.80-0.95 persisted in the observed six-month sample but contributes only about 22% of the all-book net; its durability and transferability are unproven. The operation is genuinely multi-leg and conversion-heavy, but MERGE and CONVERSION themselves are not independent alpha:

- pair lock is the most persistent observed multi-leg component (6/6 months), with durability unproven;
- residual/outcome selection supplies the large upside and most of the tail dependence;
- MERGE recycles matched capital;
- CONVERSION is value-neutral inventory rebalancing;
- cheap YES, pair cost >1, and late SELL are not profit engines.

**Confidence in the classification: 0.78.**  
Alternative labels: collection of tails 0.14, favorite-carry desk 0.07, cheap-YES market maker 0.01.

The genuinely copyable *shape* is narrow passive NO carry plus merge only when the pair is cheap. The target's actual executable edge under maker queue/adverse selection is **not demonstrated**; our own strict/forward tests fail.

## 1. Scope, inputs, and accounting bases

Current input hashes:

```text
448774a5f8b61612faea67d3daa92aefbcdd68c2dfe78957a3b4bb838c610473  data/target_closed.jsonl
5ca3061fcf1d8e7c6086d2dee6e0d9fcbc3566bf40f8e9e72d5c49216da17962  data/target_closed_2026-10-28.jsonl
596f85ed62cb69ae96c29173adb19071ce67d99eaad8cc3b0e81b2eff76ddb8c  data/target_open.jsonl
8da99cdf63aaadd6e9d5f52dd935d1b9c0a563d88ed7ae6cfad4131e1f847a22  data/settled_cache.json
```

The audit began with `settled_cache` hash `8cbb...`; the committed manifest now records the current `8da9...` hash, and settlement-dependent figures were reproduced against it. Snapshot-position counts below use the current files.

Three accounting bases are kept separate:

1. **Lifetime snapshot:** closed-leg `realizedPnl`, plus open `realizedPnl + currentValue - initialValue`. This is the authoritative condition-level all-book basis.
2. **Pair attribution:** matched shares x `(1 - YES VWAP - NO VWAP)` is synthetic pair lock; residual is actual condition P&L minus that lock. This is descriptive, not an actual cash ledger. Multiple buy/merge/conversion cycles can make VWAP-based lock differ from realized cash.
3. **Recorded 24h-window activity:** BUY cost, MERGE cash, and final residual settlement. CONVERSION is treated as value-neutral by the NegRisk identity. Windows are sampled, not a continuous lifetime ledger.

## 2. What the target actually does

### 2.1 Current execution footprint

From the 9 recent full 24h windows in `target_pair_selection_9w_2026-10-27.json`:

- 2,719 resolved conditions across 515 city-date events.
- 2,030 conditions were paired in the window: **74.7% completion**.
- 1,399/2,030 paired conditions had pair cost **<=1.00** (68.9%); 631 had pair cost >1 (31.1%).
- Median first trade price: NO **0.84**, YES **0.10**.
- Median first-trade size: **5 shares**; p90 **8 shares**.
- Median first trade was **37.4h before resolution**; 75.2% of paired conditions were first entered 24-48h before resolution.
- Median time to opposite leg: **6.95h**; only **5.4%** completed within 15m and **30.2%** took 12h or more.
- Median event universe was **11 buckets**, but the target traded a median of **5 conditions per event** (p90 7). It selected roughly half the ladder, not the whole event.
- 49-51 cities were active in the sampled current windows; almost all early activity was highest-temperature, with lowest-temperature rising to 482 of 6,452 traded conditions in October.

First-leg book tape where available (9w, 50-52% coverage):

- median first price minus mid: **-1.0c**;
- paired NO first legs: **65.5% at/inside bid**, 12.9% inside spread, 21.5% at/above ask;
- paired YES first legs: **53.1% at/inside bid**, 19.2% inside spread, 27.7% at/above ask.

This is consistent with a mostly passive maker/acquirer, but trade prints do not prove queue position or fill priority.

### 2.2 Monthly activity footprint (65 full 24h windows, sampled)

This is **per sampled 24h window**, not full calendar-month totals. Source: `target_longterm_persistence.py` plus deduplicated activity rows.

| month | windows | buys/day | median size | buy$/day | MERGE$/day | CONVERSION$/day | SELL/window | rebate+reward/window | median pair cost | median leg gap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-05 | 2 | 374 | 5.7 | $593 | $0 | $0 | 254.5 | $3.06 | n/a | n/a |
| 2026-06 | 6 | 526 | 6.0 | $1,141 | $0 | $0 | 463.8 | $6.74 | 0.898 | 4.77h |
| 2026-07 | 12 | 2,094 | 5.0 | $7,556 | $68 | $995 | 1,841.2 | $36.52 | 0.955 | 6.80h |
| 2026-08 | 12 | 6,905 | 5.0 | $18,493 | $12,511 | $3,432 | 242.8 | $58.57 | 0.967 | 5.22h |
| 2026-09 | 12 | 9,355 | 5.0 | $26,131 | $18,751 | $4,614 | 0 | $96.42 | 0.969 | 4.19h |
| 2026-10 | 21 | 7,493 | 5.0 | $20,835 | $14,608 | $3,384 | 0 | $63.31 | 0.978 | 4.30h |

The regime shift is clear: May-June was low-frequency, two-way trading with SELLs and no MERGE/CONVERSION; late July transitioned; August-October became broad, small-size BUY + MERGE/CONVERSION/REDEEM with no SELLs.

### 2.3 Inventory lifecycle

Observed lifecycle:

1. Buy YES and/or NO in selected buckets, usually 24-48h before resolution.
2. Complete the opposite side over hours; median ~4-7h, not seconds.
3. MERGE matched YES+NO sets for $1/pair.
4. Use CONVERSION to turn multiple NO buckets into cash plus the remaining YES basket.
5. Redeem winning legs; hold losing/residual legs to zero.
6. No SELL after 2026-08-05.

In the clean 8-window activity accounting (`target_8w.json`):

- 304,881 buy shares;
- 74,301 merged shares;
- **merge/buy share ratio 24.37%**;
- pair lock **+$1,304.99** (activity cash reconstruction);
- residual **-$8.50**;
- total **+$1,296.49**, or **0.425c/share**.

The C execution-gap report's **+$1,409.39** pair lock for the same total comes
from per-condition VWAP synthetic locking, not the activity cash reconstruction.
The two components are not directly comparable; both preserve the same
`+$1,296.49` total and `304,881` buy shares.

Thus MERGE recycles about a quarter of gross buy shares, but most shares still become residual inventory. `merged_pct = 98.5%` in the 9w selection file means nearly every already-paired condition eventually had a MERGE event; it does **not** mean 98.5% of purchased shares were matched.

The 10/24 open-position snapshot still contains 21,550 open YES rows with cost **$162,670**, current value **$4,470**, realized P&L **$145,581**, and net mark **-$12,618**. The open NO tail is 448 rows, cost $6,067, net -$3,417. This is the cheap-YES/long-tail inventory that survives the conversion engine.

## 3. Profit decomposition

### 3.1 All-book structure by month

Lifetime closed+open-mark basis, 56,984 conditions, total **+$33,484**:

| month | paired conditions | YES-only | NO-only | total | total ex-top1% conditions |
|---|---:|---:|---:|---:|---:|
| 2026-05 | -$27 | +$2,020 | +$280 | +$2,273 | +$1,559 |
| 2026-06 | +$95 | +$1,827 | +$434 | +$2,355 | +$1,855 |
| 2026-07 | +$7,964 | -$4,132 | +$3,658 | +$7,489 | +$2,819 |
| 2026-08 | +$36,706 | -$31,895 | +$1,055 | +$5,866 | -$5,629 |
| 2026-09 | +$73,691 | -$63,578 | +$228 | +$10,341 | -$10,044 |
| 2026-10 | +$46,810 | -$41,982 | +$332 | +$5,159 | -$11,422 |
| **all** | **+$165,238** | **-$137,749** | **+$5,995** | **+$33,484** | n/a |

Facts:

- The paired-condition engine is positive from June onward and broad. After removing each month's top 1% conditions, July-October paired P&L is still approximately +$6.1K, +$30.4K, +$62.4K, and +$38.1K.
- Naked YES is the large offset: **-$137,749** all-book. Cheap YES is not a profit engine.
- The all-book monthly total is positive 6/6, but after removing the top 1% conditions it turns negative in August-October. The headline is tail-amplified.

### 3.2 Pair lock versus residual by month

Resolved paired conditions, 22,970 conditions, 5,139 events:

| month | n | total | pair lock | residual |
|---|---:|---:|---:|---:|
| 2026-05 | 5 | -$27 | +$15 | -$42 |
| 2026-06 | 61 | +$95 | +$36 | +$59 |
| 2026-07 | 2,525 | +$7,964 | +$8,347 | -$384 |
| 2026-08 | 6,864 | +$36,706 | +$18,623 | +$18,083 |
| 2026-09 | 7,750 | +$73,691 | +$33,170 | +$40,521 |
| 2026-10 | 5,765 | +$44,932 | +$18,796 | +$26,136 |
| **total** | **22,970** | **+$163,360** | **+$78,988** | **+$84,372** |

Persistence:

- Pair lock is positive in **6/6 months**.
- Residual is positive in only **4/6 months** (negative May and July).
- Event-cluster bootstrap on the resolved snapshot: pair lock 95% CI **[$74,815, +$83,166]**, residual **[$79,093, +$89,683]**, total **[$158,163, +$168,491]**. This is an in-sample target-book bootstrap, not a transferable alpha estimate.

### 3.3 Pair cost <=1 versus >1 by month

Resolved paired conditions. “Total” is actual paired-condition P&L; “lock” is synthetic pair lock.

| month | n <=1 | total <=1 | lock <=1 | n >1 | total >1 | lock >1 |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 5 | -$27 | +$15 | 0 | $0 | $0 |
| 2026-06 | 44 | +$103 | +$50 | 17 | -$8 | -$14 |
| 2026-07 | 1,831 | +$8,585 | +$9,134 | 694 | -$621 | -$786 |
| 2026-08 | 3,663 | +$35,686 | +$33,770 | 3,201 | +$1,020 | -$15,147 |
| 2026-09 | 4,072 | +$75,052 | +$44,097 | 3,678 | -$1,361 | -$10,927 |
| 2026-10 | 3,254 | +$46,313 | +$24,852 | 2,511 | -$1,381 | -$6,056 |
| **total** | **12,869** | **+$165,712** | **+$111,918** | **10,101** | **-$2,351** | **-$32,930** |

Facts:

- Pair lock on <=1 conditions is positive in **6/6 months**.
- Pair lock on >1 conditions is negative in **5/5 months with observations**.
- Total <=1 is positive in 5/6 months; May is five negligible conditions.
- >1 conditions are 44% of all-time resolved paired conditions but only 31% in the cleaner recent 9w window. Even in the recent window, >1 total was **-$2,350.9 / -2.28c**, while <=1 was **+$3,650.9 / +1.73c**.
- Therefore a strict pair cap is a real rule, but accepting >1 is not a hidden profit center.

### 3.4 YES entry bands and residual selection

Resolved paired conditions by YES VWAP:

| YES entry band | n | YES win rate | pair lock | residual | total |
|---|---:|---:|---:|---:|---:|
| 0.00-0.05 | 1,084 | 2.5% | +$3,569 | -$523 | +$3,046 |
| 0.05-0.10 | 10,395 | 7.3% | +$18,858 | -$21,817 | -$2,959 |
| 0.10-0.20 | 4,197 | 20.6% | +$27,903 | +$11,963 | +$39,866 |
| 0.20-0.30 | 2,641 | 39.5% | +$19,736 | +$20,547 | +$40,283 |
| 0.30-0.50 | 3,336 | 55.3% | +$13,366 | +$45,015 | +$58,381 |
| 0.50-0.70 | 1,211 | 74.7% | -$2,234 | +$26,332 | +$24,099 |
| 0.70-0.90 | 86 | 83.1% | -$1,560 | +$2,089 | +$529 |
| 0.90-1.01 | 20 | 95.0% | -$651 | +$766 | +$115 |

The residual is not a generic “YES edge.” It is a selected-inventory/outcome term:

- 4,599 YES-win conditions (20.0% of resolved paired conditions) produced **+$157,738**, or **96.6%** of paired P&L.
- 18,371 NO-win conditions produced only **+$5,623**.
- The mid-YES 0.10-0.70 bands earn residual, but the mechanism is target-specific bucket/outcome selection; it is not safely inferable from the entry price alone.

### 3.5 Tail concentration

All-book, 56,984 conditions, +$33,484:

| slice | P&L | remainder |
|---|---:|---:|
| top 1% conditions (570) | +$58,718 | -$25,234 |
| top 5% conditions (2,850) | +$163,267 | -$129,783 |
| top 10% conditions | +$223,584 | -$190,100 |

Paired residual, 22,970 conditions, +$84,372:

- top 5% conditions contribute **+$80,513**; the remaining 95% contribute only **+$3,860**;
- top 5% city-date events contribute **+$28,655**, about **34%** of residual;
- top 10% events contribute approximately all of all-book P&L; the rest is approximately zero.

**Answer to “does a small number of events explain it?”** A small fraction of conditions explains almost all residual, and the top decile of events explains essentially all all-book net. It is not one or two events: top 5% events are 257 events and still leave +$55.7K residual. The correct description is “many small positions with a broad thin base plus a heavy, concentrated condition tail,” not “five lucky events.”

## 4. Candidate engine scorecard

### 4.1 Clean single-leg NO carry

Definition: closed condition has only NO, condition is absent from the final open snapshot, and final price is strictly 0/1. This excludes paired/merged lifecycle legs.

| month | 0.80-0.90 shares | 0.80-0.90 settle edge | 0.90-0.95 shares | 0.90-0.95 settle edge | combined settle$ | combined realized$ |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 1,647 | +12.03c | 77 | +8.14c | +$204.40 | +$115.25 |
| 2026-06 | 7,835 | +3.77c | 757 | +1.82c | +$309.02 | +$232.86 |
| 2026-07 | 45,452 | +6.90c | 20,980 | +5.61c | +$4,313.99 | +$2,345.04 |
| 2026-08 | 8,521 | +12.86c | 11,188 | +6.99c | +$1,878.05 | +$735.33 |
| 2026-09 | 458 | +13.74c | 4,570 | +6.65c | +$366.95 | +$128.55 |
| 2026-10 | 1,149 | +12.84c | 3,926 | +6.36c | +$397.15 | +$214.47 |
| **total** | **65,062** | **+7.59c** | **41,499** | **+6.10c** | **+$7,469.56** | **+$3,771.50** |

Combined 0.80-0.95: 2,191 conditions, 106,561 shares, settlement **+7.01c**, realized **+3.54c**, positive in **6/6 months** on both bases in the current rerun. Current event bootstrap for settlement is **+5.91c to +8.00c** and for realized **+3.12c to +3.94c**. In the 0.85-1.00 city screen, 49/49 cities with sufficient data were majority-positive and 38 were all-positive.

This is the most durable independent-looking component, but it is small: **$7.47K** of settlement P&L versus **$33.48K** all-book net. The activity-window version is weaker: first-leg NO 0.80-0.90 over 65 sampled windows is +$4,537 / +1.71c, with residual +$4,393 and pair lock only +$144. Pair completion consumes much of the clean single-leg edge.

NO 0.95-1.00 should not be widened: settlement +2.69c but realized **-2.01c**.

### 4.2 MERGE

Observed 65-window deduplicated sample: 78,180 MERGE rows and **$674,682** returned. This is 35.0% of sampled buy shares and 63.6% of sampled buy notional. In the clean 8-window scope, merge/buy share ratio is **24.37%**.

MERGE itself is not alpha: it returns $1 per matched pair. Profit comes from the acquisition cost of the two legs. In the current 8-window scope, pair lock is +$1,305 but residual is -$8.5. The desk uses MERGE to recycle capital, not as an independent spread.

Capital-cycle evidence: median buy notional is about **$20.4K/day**, median peak net cash out is **$637**, p90 **$1,347**, max **$2,099**. That high turnover is a real operational feature.

### 4.3 CONVERSION

Observed 65-window deduplicated sample: 18,872 CONVERSION rows, **$178,347** API notional. Earlier decoded sample: 373 conversions, of which 354 had popcount 2, 18 had popcount 3, and 1 had popcount 4.

Under the NegRisk identity, burning `k` NO legs of amount `a` returns `(k-1)*a` cash plus an `a`-sized YES basket on the remaining buckets. Cash plus basket value equals the current cost of the burned NO inventory. **CONVERSION is value-neutral inventory rebalancing, not free profit.** It can change which residual YES inventory is held to settlement, so it can change realized outcomes, but no independent conversion arbitrage is demonstrated.

### 4.4 Cheap YES tail

Clean closed single-leg YES 0.05-0.10:

- 12,075 conditions;
- 619,074 shares;
- settlement **-$49,146 / -7.94c**;
- realized **-$50,647 / -8.18c**.

Monthly settlement edge: May -1.42c, June +4.16c, July -4.94c, August -8.89c, September -8.59c, October +88.64c on only 19 conditions / 1,353 shares. The October print is a tiny-sample exception, not persistence.

Paired conditions with YES VWAP 0.05-0.10 have pair lock +$18,858 but residual **-$21,817** and total **-$2,959**. Cheap YES can help complete a pair, but the standalone tail is a major loss. It is not the profit engine.

### 4.5 SELL exits

65-window deduplicated sample:

| month | SELL rows | SELL notional |
|---|---:|---:|
| 2026-05 | 509 | $1,431 |
| 2026-06 | 2,783 | $8,160 |
| 2026-07 | 22,094 | $69,386 |
| 2026-08 | 2,914 | $9,555 |
| 2026-09 | 0 | $0 |
| 2026-10 | 0 | $0 |

After 2026-08-05 there are **0 SELLs** in 44 full 24h windows and 55 activity files. Conditions that ever had a SELL show +$13,849 realized versus +$73,126 for buy-only conditions, but this is selection-biased. There is no evidence of a current sell-exit alpha; the target abandoned selling.

### 4.6 Rebates and rewards

65-window deduplicated sample:

- MAKER_REBATE: **$3,036.00**;
- TAKER_REBATE: **$308.09**;
- REWARD: **$330.04**;
- total **$3,674.13**, about **0.35%** of sampled buy notional.

The earlier 22-window rebate study measured maker rebate at about **29.5bp** of buy notional and $147.77 of rewards on one day. These amounts are too small to explain the target's $33.5K net or the $165K paired-condition gross. They are a secondary volume rebate, not the mechanism.

## 5. Facts versus hypotheses

### Facts

- The current target is broad and small-size: 49-51 cities, median 5 shares, roughly 5 of 11 buckets per event.
- Most entries are 24-48h before resolution; median first trade is about 37-39h before resolution.
- Pairing is slow: median opposite-leg delay about 4-7h, only about 5-6% within 15m.
- Recent completion is 74.7%; 68.9% of paired conditions have pair cost <=1.
- Pair lock is positive in every month; >1 pair lock is negative in every observed month.
- Clean single-leg NO 0.80-0.95 is positive in 6/6 months on settlement.
- Cheap YES is a large negative carry.
- Conversion is value-neutral by contract identity.
- MERGE is mostly capital recycling.
- No SELL after 2026-08-05.
- Rebates/rewards are small relative to P&L.
- All-book profit is heavily condition-tail dependent; residual is even more so.
- In our own execution evidence, the historical replay edge collapses under arrival proof and forward paper fills turn negative.

### Hypotheses, not proven facts

- The target has a local weather nowcast/bucket-selection edge in the mid-YES bands. The P&L pattern is consistent with it, but the target's fills and weather model are not observable.
- The target's first-leg prints below mid reflect maker queue priority and informed order placement. Trade prints alone cannot prove this.
- Conversion is used to reshape residual inventory toward selected outcome buckets. The identity proves value neutrality, not the target's intent.
- The target's pair completion is deliberately inventory-driven rather than opportunistic. The timing and merge ratio are consistent, but no order-level intent is available.
- The historical outcome regime (high favorite-NO win rates, favorable YES tail) persists. Our forward sample shows it did not persist.

## 6. Is the apparent profit repeated small non-risk-free directional exposure?

**Yes, materially.** There are two layers:

1. **Thin broad base:** pair lock +$78,988 and clean NO carry +$7.47K persisted in the observed sample; their durability and transferability remain unproven. Pair lock is about 2.0c per paired buy share; clean NO carry is about 7c per share but only on 106K shares. These require many small positions to matter.
2. **Directional/tail layer:** paired residual +$84,372, with top 5% conditions contributing +$80,513. YES-win conditions are only 20% of paired conditions but produce 96.6% of paired P&L. All-book ex-top-5% conditions are **-$129,783**.

So the target is **not** a risk-free merge arbitrage. Its current 8-window accounting is close to pair-lock-only (+$1,305 lock, -$8.5 residual), but its lifetime headline requires repeated non-risk-free residual exposure and favorable tail outcomes. The broad pair lock keeps the strategy alive; the tail explains the size of the reported profit.

## 7. Reproducibility under maker queue and adverse selection

### What we can reproduce mechanically

- Passive NO quotes in 0.80-0.90, smaller 0.90-0.95.
- 24-48h entry window.
- Small size and per-event caps.
- Hold NO to final settlement.
- MERGE only when matched pair cost is <=1.00.
- No cheap YES, no 0.95+ widening, no pair-cost >1 chase, no CONVERSION alpha claim.

### What is not demonstrated

The target's *profitability* is not reproduced end-to-end by copying these mechanics:

- Recent 9w target pair cost <=1 earned +$3,650.9 / +1.73c; pair cost >1 lost -$2,350.9 / -2.28c.
- Our pair-engine ladder at size 20: 0c +$51.29, 1c +$34.65, 2c +$31.94, 3c +$145.04 on clean-six. At size 250, the 0c arm lost **-$1,364.33**, with residual **-$1,520.56**: scaling added naked residual risk, not pair lock.
- Our merge-first test lost **-$580.85** at 0c on clean-six; only 3c edge became positive (+$564.30), far below the target-like candidate.
- Our target-like mid-band NO 0.50-0.70 test was **-$126.08** on clean-six.
- Strict arrival-proof q8590 replay: 456 fills / +$1,575.18 / **+8.33c** becomes 82 fills / +$44.73 / **+0.97c**; 82% of fills disappear.
- Forward q8590 paper: **-$709.80 / -6.65c**. Same-window replay: -$664.05 / -6.79c.
- As of 2026-10-30 16:05 CST, **27/27 terminal arms fail**; even the impossible “all unresolved positions win” upper bound does not reach the 3.83c gate.
- Forward losing fills were larger than winning fills: q sleeve loss/win size ratio **1.59x**, low sleeve **1.16x**. Historical low-band losers had only 0.26x the winning fill size. This is the adverse-selection signature that cannot be copied from the target's public prints.

### What cannot be copied

1. The target's queue position and fill selection at 5-share scale across many cities.
2. Its 74.7% pair completion with 68.9% pair cost <=1. Our own pair completion and residual outcomes do not match this.
3. Its mid-YES bucket/outcome selection, which drives the large YES-win tail.
4. Its historical outcome regime: 91-95% NO win rates in favorable samples did not persist forward.
5. Any claim that CONVERSION or MERGE is free alpha.
6. The cheap-YES tail as a strategy; it is a persistent loss.

**Bottom line on reproducibility:** the only genuinely plausible mechanism for us is the **narrow NO favorite-carry template with strict cheap-pair merge and per-event risk caps**. Under actual maker queue/adverse selection, even that is currently a research hypothesis, not a validated edge: strict arrival proof reduces the historical edge to +0.97c and forward paper loses -6.65c. The target's full multi-leg P&L is not copyable from public prints.

## 8. Classification and confidence

### Why multi-leg inventory conversion wins

- The operational center is unmistakably multi-leg: 23,465 paired conditions, 4.0M paired buy shares, 74.7% recent completion, median 5 of 11 buckets per event.
- Pair lock is positive 6/6 months and remains positive after removing top tails.
- MERGE returns 24.4% of clean-window buy shares and CONVERSION is a recurring inventory tool.
- The target is not a simple favorite-carry book: clean NO carry is only about 22% of all-book net.
- It is not a cheap-YES market maker: cheap YES loses about -$49K.
- It is not merely a collection of tails operationally, although the headline P&L is tail-amplified.

### Why “collection of tails” is a real competing description

- Top 5% conditions contribute +$163K versus +$33K total.
- Ex-top-5% all-book P&L is -$130K.
- Paired residual ex-top-5% conditions is only +$3.9K.
- YES-win conditions produce 96.6% of paired P&L.

The resolution is: **multi-leg inventory conversion is the operating mechanism; the tail is the profit amplifier, not the repeatable base.** A label that omits either half is misleading.

### Confidence

- Operational classification: **0.78**.
- Component direction (pair lock / clean NO positive; cheap YES negative; conversion neutral): **0.85-0.90**.
- Tail-dependence claim: **0.90**.
- Target's causal weather-selection skill: **0.35** (consistent, not identified).
- End-to-end copyability under maker queue/adverse selection: **0.20-0.30** with current evidence.

## 9. Uncertainty and limitations

- Activity windows are selected 24h samples, not a continuous account ledger. Monthly activity tables are per sampled window, not full calendar totals.
- The 24h windows include a shared boundary row; results here are deduplicated by row key.
- The closed/open position snapshots are API snapshots. Open marks are not final settlements.
- `target_closed_2026-10-28.jsonl` is a refreshed partial/recent snapshot, not a complete six-month replacement for `target_closed.jsonl`.
- Pair lock and residual use VWAP and matched shares. They are economic attribution, not proof of intended hedges. Multiple merge/conversion cycles can make them differ from actual cash.
- CONVERSION true cash can differ from API `usdcSize`; the identity makes it value-neutral, but it changes residual inventory.
- Event bootstrap removes condition pseudo-replication but not cross-city weather correlation.
- The target's queue priority, cancellation behavior, and fill selection are not observable from prints.
- Our historical replay evidence is not forward-validated; the 27/27 terminal failures and strict-arrival collapse are material negative evidence.

## 10. Exact commands used

Run from `/Users/ww/Project/poly_weather`. No output files were written during this audit except this report.

```bash
export PYTHONDONTWRITEBYTECODE=1

shasum -a 256 \
  data/target_closed.jsonl \
  data/target_closed_2026-10-28.jsonl \
  data/target_open.jsonl \
  data/settled_cache.json

python3 -B scripts/target_longterm_structure.py
python3 -B scripts/target_longterm_persistence.py
python3 -B scripts/target_regime_analysis.py
python3 -B scripts/target_pair_attribution.py
python3 -B scripts/target_activity_econ.py \
  --glob 'data/activity_windows/*_24h.jsonl'
python3 -B scripts/target_residual_robustness.py \
  --closed data/target_closed.jsonl \
  --open data/target_open.jsonl
```

Committed-output regeneration commands for the recent selection/band studies (these read the frozen tape and can be run with `--json`/`--markdown` pointed at `/tmp`; they were not rerun here):

```bash
python3 -B scripts/target_pair_selection.py \
  --glob 'data/activity_windows/2026-10-1[4-9]_24h.jsonl' \
  --glob 'data/activity_windows/2026-10-2[0-2]_24h.jsonl'

python3 -B scripts/target_no_favorite_band.py \
  --rows data/research/end_horizon/target_pair_selection_8w_2026-10-27.json \
  --json /tmp/target_no_favorite_band.json \
  --markdown /tmp/target_no_favorite_band.md
```

Key committed evidence read:

```text
data/research/end_horizon/target_longterm_structure_2026-10-28.txt
data/research/end_horizon/target_longterm_persistence_2026-10-24_expanded.txt
data/research/end_horizon/target_regime_expanded_2026-10-24.txt
data/research/end_horizon/target_pair_attribution_2026-10-28.txt
data/research/end_horizon/target_pair_selection_9w_2026-10-27.log
data/research/end_horizon/target_activity_band_2026-10-28/README.md
data/research/end_horizon/target_activity_regime_2026-10-28/README.md
data/research/end_horizon/target_residual_robustness_2026-10-28/README.md
data/research/end_horizon/target_rebates_22w_2026-10-24.json
data/research/end_horizon/target_band_settlement_2026-10-24.json
data/research/end_horizon/clean6_final_2026-10-27/target_clean6.json
data/research/end_horizon/clean6_final_2026-10-27/target_8w.json
data/research/end_horizon/pair_engine_ladder_2026-10-28/README.md
data/research/end_horizon/merge_first_2026-10-28/README.md
data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md
data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_24_TERMINAL_20261030T0255Z.md
```

## 11. Final answer

- **Operating mechanism:** multi-leg inventory conversion plus a small favorite-carry core.
- **Profit base:** pair lock +$78,988 (6/6 months) and clean NO 0.80-0.95 +$7,470 settlement (6/6 months).
- **Profit amplifier:** directional residual +$84,372, with 95% of residual in the top 5% of conditions; YES-win conditions produce 96.6% of paired P&L.
- **Non-engines:** cheap YES -$49,146, pair cost >1 lock -$32,930, CONVERSION value-neutral, rebates/rewards only $3,674 in sample, no SELL after 2026-08-05.
- **Copyability:** only narrow NO carry/cheap-pair merge is structurally plausible; under maker queue/adverse selection it is not yet validated. The target's tail selection and fill quality cannot be copied.
- **Overall confidence:** 0.78 operational classification; 0.20-0.30 that an end-to-end profitable version is currently reproducible by us.
