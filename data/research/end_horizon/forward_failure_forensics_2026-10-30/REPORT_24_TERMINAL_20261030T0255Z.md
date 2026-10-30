# poly_weather 120h forward-gate forensic report

- Generated: **2026-10-30T02:55:58Z** (all latest-state figures are an as-of snapshot; shadow arms continue to run).
- Root: `/Users/ww/Project/poly_weather`; branch `main`; read-only analysis. Temporary outputs live under `/tmp`.
- Terminal failures analyzed: **24**. Active/non-terminal snapshot arms: **17**.
- Gate thresholds: age>=120h, fills>=200, buy>=$2,000, realized>0, eq_mkt>0, realized-cash DD<25%, settlement coverage>=95%, unit edge>=3.83c.

## Executive findings

- **Not an accounting failure.** Raw-event replay reproduces headline values and a large majority of exact report rows; ledger audits report 0 real mismatches, 0 stale-replay conditions and 0 bad lines. The few fill deltas are late event appends, quantified below.
- **Broad economics failure.** 23/24 had negative report realized PnL, 24/24 negative `eq_mkt`, and 24/24 unit edge below 3.83c. 16/24 also missed 95% settlement coverage; none failed the cash-DD gate.
- **Favorite-tail skew is the core mechanism.** Event win rates are 74–86%, but average wins are only 0.09–0.27x the average loss. Top-three losing city-date events account for 31–56% of gross losses; excluding them makes 18/24 arms positive. That is negative skew, not a one-off reconciliation bug.
- **NO 0.90–0.95 is the recurring band failure.** Every one of the 20 arms that traded that band lost money in it; aggregate arm-ledger PnL there is about -$8.4K. The 0.80–0.85 band lost in 18/24 arms; 0.85–0.90 was positive in 16/24 but did not offset the tails.
- **No 120h freeze rescue.** At the exact +120h cutoff, 0/24 had positive equity and 0/24 reached 3.83c. The best unit edge was +1.87c (`h12s4j200m3c500_8090`), which still had eq -$37.09 and 88.5% coverage. `h12j100` was +$13.64 realized at +120h but eq -$487.04, 0.09c and 86.4% coverage.
- **Post-gate settlement does not salvage the set.** As of the snapshot, no failed arm has positive current `eq_mkt`. Only `h12s4j200m3c500_8090` retains positive realized PnL; its 120h-cohort mark proxy is +$129 (+0.62c), still far below the threshold, and 54 cohort conditions remain open. No other failed cohort turns positive.
- **Historical edge did not transfer.** Pre-registered eight-window edges were +5.5c to +12.3c, often with bootstrap intervals above 3.83c. The same policies printed -0.1c to -9.2c forward. The historical event win rate was ~89–91% with much smaller tails; forward was 74–86% with larger loss tails.

## 1. Terminal gate headline (24/24 FAIL)

| arm | report UTC | fills | buy $ | realized $ | eq_mkt $ | c/sh | cov | cashDD $ | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `combined_q200_low_m3_s150` | 2026-10-29T21:14Z | 363 | 9,257 | -205.26 | -898.39 | -1.79 | 79.4% | 529.17 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q200_low_s300_c1000` | 2026-10-29T23:04Z | 368 | 10,084 | -385.87 | -932.85 | -3.10 | 87.3% | 570.63 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q200h2_low_m3_s150` | 2026-10-29T20:54Z | 855 | 18,179 | -857.36 | -1,903.27 | -3.85 | 85.2% | 1,007.13 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q200h2_low_s100` | 2026-10-29T19:54Z | 981 | 19,970 | -1,159.67 | -2,286.06 | -4.65 | 84.8% | 1,283.98 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q200h2_low_s300_c1000` | 2026-10-29T23:04Z | 863 | 18,923 | -1,105.83 | -1,921.47 | -4.74 | 89.8% | 1,109.59 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q8590_low_s300_c1000` | 2026-10-29T23:54Z | 311 | 8,694 | -709.80 | -1,152.97 | -6.65 | 89.2% | 756.12 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q8590_low_s300_c1000_q200_lowfirst` | 2026-10-30T01:14Z | 298 | 8,449 | -624.00 | -1,020.14 | -6.01 | 88.5% | 670.63 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q8590_low_s300_c1000_q25_lowfirst` | 2026-10-30T00:54Z | 324 | 6,712 | -443.29 | -672.07 | -5.31 | 94.0% | 521.16 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `combined_q8892_low_s300_c1000_q200_lowfirst` | 2026-10-30T01:54Z | 407 | 9,695 | -523.14 | -849.14 | -4.34 | 92.0% | 670.58 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `h12j100_8095` | 2026-10-29T06:22Z | 841 | 13,467 | -1.30 | -326.42 | -0.01 | 97.7% | 368.75 | `FAIL:realequnit [dd=realized_cash]` |
| `h12j20_8095` | 2026-10-29T06:22Z | 918 | 5,825 | -47.81 | -192.52 | -0.57 | 97.6% | 162.55 | `FAIL:realequnit [dd=realized_cash]` |
| `h12q200m3c500_8095` | 2026-10-29T06:22Z | 1,113 | 20,940 | -555.92 | -1,174.19 | -2.10 | 97.0% | 969.89 | `FAIL:realequnit [dd=realized_cash]` |
| `h12q200m3c500d100_8095` | 2026-10-29T06:22Z | 1,087 | 20,750 | -477.29 | -1,152.37 | -1.85 | 97.1% | 950.36 | `FAIL:realequnit [dd=realized_cash]` |
| `h12q200m3c500h2_8095` | 2026-10-30T00:04Z | 786 | 15,714 | -1,039.08 | -1,417.36 | -5.35 | 93.8% | 1,059.39 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `h12q200m3c500h3_8095` | 2026-10-30T00:04Z | 295 | 7,691 | -374.45 | -582.02 | -4.26 | 93.7% | 385.27 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `h12s4j200m3c500_8090` | 2026-10-29T06:22Z | 852 | 15,662 | 431.31 | -118.84 | +2.08 | 96.8% | 270.30 | `FAIL:equnit [dd=realized_cash]` |
| `h12s4j200m3c500_8095` | 2026-10-29T06:22Z | 2,602 | 36,634 | -457.58 | -1,246.81 | -0.87 | 97.9% | 1,133.47 | `FAIL:realequnit [dd=realized_cash]` |
| `h12s4j300_8095` | 2026-10-29T06:22Z | 3,236 | 45,263 | -1,077.68 | -2,304.95 | -1.64 | 93.9% | 1,334.32 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `h12s4j300c500_8095` | 2026-10-29T06:22Z | 3,117 | 43,582 | -940.35 | -1,980.15 | -1.50 | 95.7% | 1,174.36 | `FAIL:realequnit [dd=realized_cash]` |
| `h12s4j300m3c500_8095` | 2026-10-29T06:22Z | 2,370 | 36,030 | -210.62 | -1,054.00 | -0.41 | 97.4% | 875.26 | `FAIL:realequnit [dd=realized_cash]` |
| `low24_48_8085` | 2026-10-29T17:04Z | 408 | 3,697 | -87.19 | -217.53 | -1.77 | 85.3% | 190.92 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `low24_48_8085_h2` | 2026-10-29T17:24Z | 230 | 2,139 | -158.93 | -233.03 | -5.72 | 86.3% | 244.97 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `low24_48_8085_h2_s100` | 2026-10-29T18:34Z | 228 | 6,074 | -707.71 | -1,035.85 | -9.22 | 88.7% | 935.00 | `FAIL:realeqcovunit [dd=realized_cash]` |
| `low24_48_8085_h2_s30` | 2026-10-29T18:14Z | 222 | 2,846 | -238.64 | -390.73 | -6.48 | 86.8% | 351.35 | `FAIL:realeqcovunit [dd=realized_cash]` |

Counts: realized<0 **23/24**; eq<0 **24/24**; coverage<95% **16/24**; unit<3.83c **24/24**; cash-DD failure **0/24**.

## 2. Band and event-tail attribution

Cells are attributed realized PnL by entry band. NO bands use actual NO price; YES hedges are shown separately. Values are arm-ledger dollars at the terminal report snapshot.

| arm | NO 80–85 | NO 85–90 | NO 90–95 | NO ≥95 | YES hedge | worst city-date | top3/gross loss | ex-top3 PnL |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| `combined_q200_low_m3_s150` | -222 | +196 | -174 | — | -5 | amsterdam 2026-10-27 -153 | 35.5% | +182 |
| `combined_q200_low_s300_c1000` | -248 | +41 | -173 | — | -5 | tel aviv 2026-10-29 -219 | 42.1% | +193 |
| `combined_q200h2_low_m3_s150` | -234 | +99 | -745 | +29 | -5 | manila 2026-10-26 -322 | 37.0% | -48 |
| `combined_q200h2_low_s100` | -543 | +99 | -738 | +29 | -7 | madrid 2026-10-27 -320 | 34.4% | -285 |
| `combined_q200h2_low_s300_c1000` | -228 | -87 | -814 | +29 | -6 | manila 2026-10-26 -301 | 30.9% | -318 |
| `combined_q8590_low_s300_c1000` | -275 | -259 | -173 | — | -3 | munich 2026-10-29 -299 | 48.8% | +2 |
| `combined_q8590_low_s300_c1000_q200_lowfirst` | -295 | -213 | -114 | — | -3 | munich 2026-10-29 -299 | 49.7% | +35 |
| `combined_q8590_low_s300_c1000_q25_lowfirst` | -233 | -147 | -57 | — | -7 | amsterdam 2026-10-27 -194 | 46.6% | +55 |
| `combined_q8892_low_s300_c1000_q200_lowfirst` | -341 | -163 | -19 | — | -1 | amsterdam 2026-10-27 -194 | 40.7% | -4 |
| `h12j100_8095` | -40 | +228 | -54 | -127 | -9 | moscow 2026-10-27 -193 | 55.8% | +482 |
| `h12j20_8095` | -12 | +87 | -101 | -21 | -2 | moscow 2026-10-27 -117 | 49.1% | +154 |
| `h12q200m3c500_8095` | +36 | +202 | -736 | -37 | -22 | manila 2026-10-26 -302 | 44.5% | +272 |
| `h12q200m3c500d100_8095` | +56 | +259 | -697 | -74 | -22 | manila 2026-10-26 -380 | 49.5% | +424 |
| `h12q200m3c500h2_8095` | +19 | -302 | -763 | +16 | -9 | manila 2026-10-26 -318 | 39.2% | -183 |
| `h12q200m3c500h3_8095` | -12 | -149 | -217 | +4 | -0 | kuala lumpur 2026-10-25 -249 | 51.3% | +133 |
| `h12s4j200m3c500_8090` | +206 | +361 | -123 | — | -13 | panama city 2026-10-25 -140 | 41.5% | +828 |
| `h12s4j200m3c500_8095` | +147 | +321 | -702 | -200 | -24 | beijing 2026-10-24 -480 | 39.3% | +605 |
| `h12s4j300_8095` | -176 | +331 | -880 | -300 | -54 | beijing 2026-10-24 -584 | 33.0% | +162 |
| `h12s4j300c500_8095` | -145 | +292 | -773 | -263 | -52 | beijing 2026-10-24 -498 | 30.8% | +163 |
| `h12s4j300m3c500_8095` | +116 | +328 | -393 | -243 | -19 | beijing 2026-10-24 -498 | 37.0% | +713 |
| `low24_48_8085` | -100 | +11 | — | — | +2 | busan 2026-10-27 -70 | 43.8% | +110 |
| `low24_48_8085_h2` | -159 | -0 | — | — | +1 | dallas 2026-10-27 -62 | 51.1% | +11 |
| `low24_48_8085_h2_s100` | -754 | +45 | — | — | +1 | madrid 2026-10-27 -234 | 52.8% | -93 |
| `low24_48_8085_h2_s30` | -250 | +10 | — | — | +1 | beijing 2026-10-29 -84 | 51.7% | +1 |

NO 0.90–0.95 detail: **20 arms traded it, 20 lost**; total -$8,444.86 on $189,196 buy. NO 0.80–0.85: **18/24 lost**. NO 0.85–0.90: **16/24 positive**, aggregate +$1,591.95 across arm ledgers.

The band totals repeat across correlated variants; they are not independent observations. The consistent sign across variants is the evidentiary value.

## 3. Time evolution and post-gate cohort settlement

`120h` is recomputed at exactly since+120h. `report` is the frozen gate snapshot. `cohort mark` replays only the report-time cohort after the gate, ignores new post-gate trades, applies later settles/merges to that cohort, and marks remaining cohort positions at the latest book. It is a proxy, not a final settlement assertion.

| arm | 24h | 48h | 72h | 96h | 120h | report | post-gate settle Δ | remaining cohort $ | cohort mark PnL | latest cohort all-settled? | latest eq_mkt |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `combined_q200_low_m3_s150` | -82 | -34 | +15 | -180 | -205 | -205 | -461 | 1,584 | -678 | no (43 cond) | -1,660 |
| `combined_q200_low_s300_c1000` | -82 | -32 | +97 | -333 | -386 | -386 | -294 | 2,109 | -725 | no (48 cond) | -1,730 |
| `combined_q200h2_low_m3_s150` | -409 | -695 | -599 | -663 | -857 | -857 | -479 | 1,475 | -1,356 | no (74 cond) | -2,538 |
| `combined_q200h2_low_s100` | -414 | -684 | -607 | -949 | -1,160 | -1,160 | -474 | 2,399 | -1,636 | no (94 cond) | -3,141 |
| `combined_q200h2_low_s300_c1000` | -388 | -671 | -422 | -780 | -1,106 | -1,106 | -260 | 2,172 | -1,417 | no (79 cond) | -2,687 |
| `combined_q8590_low_s300_c1000` | -82 | -75 | -187 | -342 | -710 | -710 | +5 | 2,106 | -750 | no (42 cond) | -1,640 |
| `combined_q8590_low_s300_c1000_q200_lowfirst` | -22 | -8 | -191 | -368 | -624 | -624 | +5 | 2,275 | -661 | no (44 cond) | -1,556 |
| `combined_q8590_low_s300_c1000_q25_lowfirst` | -67 | -50 | -143 | -357 | -443 | -443 | +3 | 1,685 | -484 | no (35 cond) | -1,126 |
| `combined_q8892_low_s300_c1000_q200_lowfirst` | -17 | +60 | -78 | -354 | -524 | -523 | +5 | 2,199 | -535 | no (45 cond) | -1,494 |
| `h12j100_8095` | -151 | -32 | +125 | -128 | +14 | -1 | -152 | 789 | -122 | no (38 cond) | -1,001 |
| `h12j20_8095` | -26 | +13 | +50 | -65 | -32 | -48 | -20 | 297 | -56 | no (19 cond) | -429 |
| `h12q200m3c500_8095` | -318 | -627 | -703 | -715 | -544 | -556 | -564 | 1,089 | -1,128 | no (72 cond) | -2,108 |
| `h12q200m3c500d100_8095` | -287 | -548 | -674 | -722 | -509 | -477 | -446 | 994 | -907 | no (72 cond) | -2,281 |
| `h12q200m3c500h2_8095` | -377 | -672 | -657 | -561 | -1,039 | -1,039 | +4 | 803 | -1,026 | no (63 cond) | -1,843 |
| `h12q200m3c500h3_8095` | -272 | -278 | -304 | -252 | -374 | -374 | +14 | 335 | -351 | no (35 cond) | -718 |
| `h12s4j200m3c500_8090` | +81 | +219 | +287 | +259 | +303 | +431 | -211 | 1,355 | +129 | no (54 cond) | -222 |
| `h12s4j200m3c500_8095` | -575 | -830 | -869 | -783 | -543 | -458 | -321 | 1,241 | -784 | no (103 cond) | -1,963 |
| `h12s4j300_8095` | -662 | -903 | -794 | -1,137 | -794 | -1,078 | -356 | 872 | -1,576 | no (110 cond) | -2,718 |
| `h12s4j300c500_8095` | -584 | -741 | -632 | -987 | -648 | -940 | -444 | 905 | -1,453 | no (115 cond) | -2,484 |
| `h12s4j300m3c500_8095` | -597 | -679 | -600 | -514 | -329 | -211 | -470 | 1,051 | -698 | no (96 cond) | -1,841 |
| `low24_48_8085` | +1 | +28 | +63 | -81 | -87 | -87 | -88 | 1,006 | -218 | no (54 cond) | -682 |
| `low24_48_8085_h2` | +1 | +14 | +66 | -117 | -159 | -159 | +7 | 697 | -151 | no (35 cond) | -468 |
| `low24_48_8085_h2_s100` | +1 | +17 | +175 | -555 | -708 | -708 | +27 | 2,095 | -669 | no (40 cond) | -1,690 |
| `low24_48_8085_h2_s30` | +1 | +14 | +98 | -168 | -239 | -239 | +11 | 956 | -227 | no (37 cond) | -651 |

Exact +120h gate check: **0/24** positive equity, **0/24** unit>=3.83c. Two arms had positive realized at exact 120h: `h12j100` (+$13.64; 0.09c, eq -$487.04, cov 86.4%) and `h12s4j200m3c500_8090` (+$303.06; 1.87c, eq -$37.09, cov 88.5%). Neither would pass. At the report freeze only the latter remained realized-positive (+$431.31, 2.08c), but eq was -$118.84 and later cohort mark PnL is +$129 (0.62c).

Settlement coverage failure is not the whole result: 8/24 passed 95% coverage at the report and still failed realized/eq/unit. First-settle delay for the report cohorts has median 9.3–12.7h and max 20–39h, so a 0h-lag gate often catches normal settlement lag; that explains some coverage misses, not the PnL failure.

## 4. Historical vs forward

| arm | historical edge c/sh | historical event CI95 | forward c/sh | shift | historical source |
|---|---:|---|---:|---:|---|
| `combined_q200_low_m3_s150` | +8.74 | — | -1.79 | -10.53 | `data/research/end_horizon/prereg_combined_q200_8090_low_m3_s150_2026-10-25.json` |
| `combined_q200_low_s300_c1000` | +9.09 | [4.72, 12.70] | -3.10 | -12.19 | `data/research/end_horizon/prereg_combined_q200_8090_low_s300_c1000_2026-10-25.json` |
| `combined_q200h2_low_m3_s150` | +7.48 | — | -3.85 | -11.33 | `data/research/end_horizon/prereg_combined_q200h2_low_m3_s150_2026-10-25.json` |
| `combined_q200h2_low_s100` | +5.53 | — | -4.65 | -10.18 | `data/research/end_horizon/prereg_combined_q200h2_low_s100_2026-10-25.json` |
| `combined_q200h2_low_s300_c1000` | +7.26 | [4.10, 9.95] | -4.74 | -12.00 | `data/research/end_horizon/prereg_combined_q200h2_low_s300_c1000_2026-10-25.json` |
| `combined_q8590_low_s300_c1000` | +10.45 | [5.94, 13.76] | -6.65 | -17.10 | `data/research/end_horizon/prereg_combined_q8590_low_s300_c1000_2026-10-25.json` |
| `combined_q8590_low_s300_c1000_q200_lowfirst` | +10.84 | [6.46, 14.04] | -6.01 | -16.85 | `data/research/end_horizon/prereg_combined_q8590_low_s300_c1000_q200_lowfirst_2026-10-25.json` |
| `combined_q8590_low_s300_c1000_q25_lowfirst` | +12.31 | [8.59, 14.90] | -5.31 | -17.62 | `data/research/end_horizon/prereg_combined_q8590_low_s300_c1000_q25_lowfirst_2026-10-25.json` |
| `combined_q8892_low_s300_c1000_q200_lowfirst` | +11.07 | [7.91, 13.36] | -4.34 | -15.41 | `data/research/end_horizon/prereg_combined_q8892_low_s300_c1000_q200_lowfirst_2026-10-25.json` |
| `low24_48_8085` | +9.07 | — | -1.77 | -10.84 | `data/research/end_horizon/prereg_q20_low24_48_8085_2026-10-24.json diagnostics` |
| `low24_48_8085_h2` | +6.26 | — | -5.72 | -11.98 | `data/research/end_horizon/prereg_q20_low24_48_8085_h2_2026-10-25.json q1` |
| `low24_48_8085_h2_s100` | +6.43 | — | -9.22 | -15.65 | `data/research/end_horizon/prereg_q20_low24_48_8085_h2_s100_2026-10-25.json` |
| `low24_48_8085_h2_s30` | +6.55 | — | -6.48 | -13.03 | `data/research/end_horizon/prereg_q20_low24_48_8085_h2_s30_2026-10-25.json` |

The h12 queue-free controls were also positive historically (roughly +3.5c to +6.5c in the watchdog comments). In the forward gate, 10/11 legacy h12 variants were negative (range -5.35c to -0.01c); the single positive one was +2.08c and still failed eq/unit. The historical window was only eight daily windows; the forward sample is a different five-day weather regime.

## 5. Statistical interpretation

| statistic | result | reading |
|---|---:|---|
| report realized negative | 23/24 | broad sign consistency |
| report equity negative | 24/24 | no arm had a positive marked book |
| report unit edge < 3.83c | 24/24 | no target-edge survivor |
| event-cluster bootstrap upper CI < 3.83c | 21/24 | target edge strongly unsupported |
| event-cluster bootstrap CI includes zero | 24/24 | cannot statistically prove mean <0 from this short sample |
| positive after dropping top-3 losing events | 18/24 | tails dominate; negative skew |
| positive after dropping top-1 losing event | 5/24 | usually more than one tail matters |

The correct conclusion is **systematic in this sample, but not statistically settled as a permanent negative expectation**. Variants share events and are correlated, so 24 failures are not 24 independent trials. Event-cluster CIs are wide; nevertheless all point estimates are below the required target, 21/24 exclude 3.83c at the upper bound, and the loss mechanism repeats by band and payoff shape.

## 6. Active / extra arms snapshot

| group | arms | age h | report-like c/sh range | equity range $ | current read |
|---|---:|---|---:|---:|---|
| q200 tail5 | 5 | 59.5–79.6 | -4.75–-1.63 | -1,328–-1,085 | negative sample so far |
| q3tier | 2 | 119.5–120.0 | -4.55–-3.97 | -1,559–-1,491 | at gate now; both negative |
| qbase5 | 1 | 115.8 | -5.41–-5.41 | -1,476–-1,476 | negative sample so far |
| lowonly | 1 | 34.8 | +0.17–+0.17 | -465–-465 | tiny 35-fill sample; realized +$2.62 but eq -$465 |
| cap1000 | 1 | 33.2 | -5.60–-5.60 | -286–-286 | negative sample so far |
| q25 independent | 1 | 62.9 | -2.37–-2.37 | -288–-288 | negative sample so far |
| h8 extras | 6 | 158.5–158.5 | -1.41–-0.24 | -3,273–-1,628 | >158h, all negative; no h12 .fail marker |

Full active-arm rows are in `poly_weather_forensic_output.json` and `poly_weather_forensic_active.csv`. The two q3tier arms were at/near 120h in this snapshot and already material losers; the h8 arms are retained legacy controls, not part of the official h12 terminal registry.

## 7. Reconciliation and evidence quality

- `scripts/ledger_audit.py` (read-only, no `--prune-dups`): **OK**, 0 real mismatches, 0 stale replays, 0 bad lines for all 24 failed arms and all included active arms.
- State cash reconciles to raw events when merge cash is treated as `$1 * merge size` (not just the event `gain`): max absolute difference $0.00081 across failed arms. State vs event realized differs by <=$0.0011. Fill counts match exactly.
- Replayed open cost differs from state by at most $1.10 on failed arms (rounding / average-cost representation), with open shares differing by <0.004 shares. No end-date metadata is missing.
- Report replay reproduces fills exactly for 16/24 arms. Eight arms have 1–7 late-appended fills whose `print_ts` predates the report but which were booked later; buy differs by $16–$74 while realized differs by <$0.004. This is event-ingest timing, not a ledger mismatch.
- `ledger_audit` flags 1–5 same-print duplicate groups in five `h12s4j*` arms (incremental buy cost $7.56–$35.43) and 1–6 such groups in the h8 extras (up to $122.48). State and event log both include them, so this is not a reconciliation mismatch; it is a source-print/event-duplication caveat. It is too small to change any verdict.
- No duplicate settle events were found. No condition metadata is missing.

### Gate report path pattern

- `data/forward_h12/gate/<arm>_120h.fail`
- `data/forward_h12/gate/<arm>_120h_<UTCSTAMP>.txt`
- State/events: `data/<arm>/state.json`, `data/<arm>/events.jsonl`

### Key evidence files

- `/tmp/poly_weather_forensic_output.json` — complete machine-readable tables, per-band rows, time series, bootstrap, reconciliation.
- `/tmp/poly_weather_forensic_report.md` — this report.
- `/tmp/poly_weather_ledger_audit_failed.txt` — 24-arm ledger audit.
- `/tmp/poly_weather_ledger_audit_active.txt` — active/extra ledger audit.
- `/tmp/poly_weather_forensic_failed_bands.csv`, `/tmp/poly_weather_forensic_failed_events.csv`, `/tmp/poly_weather_forensic_failed_groups.csv`, `/tmp/poly_weather_forensic_active.csv`

### Exact core commands

```bash
python3 /tmp/poly_weather_forensic.py --root /Users/ww/Project/poly_weather --out-json /tmp/poly_weather_forensic_output.json --bootstrap-n 10000
python3 /tmp/poly_weather_build_report.py --json /tmp/poly_weather_forensic_output.json --out /tmp/poly_weather_forensic_report.md
args=(); for f in data/forward_h12/gate/*.fail; do arm=$(basename "$f" .fail); arm=${arm%_120h}; args+=(--state-dir "data/$arm"); done; python3 scripts/ledger_audit.py "${args[@]}" > /tmp/poly_weather_ledger_audit_failed.txt 2>&1
args=(); for arm in $(jq -r '.active_arms[].arm' /tmp/poly_weather_forensic_output.json); do [ -f "data/$arm/state.json" ] && args+=(--state-dir "data/$arm"); done; python3 scripts/ledger_audit.py "${args[@]}" > /tmp/poly_weather_ledger_audit_active.txt 2>&1
```
