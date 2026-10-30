# Deep-cause audit: why positive historical replays failed forward

Snapshot: 2026-10-30 16:05 CST. This is a read-only analysis of the frozen
tape, research fills, forward paper ledgers and the current replay code. No
strategy parameter was changed, no live order was placed and no fill was
backfilled. The only production change made during the wider audit was the
separately documented recorder empty-book fix.

## 1. Bottom line

There is **no single ledger or settlement bug that explains the reversal**.
The positive historical result was a combination of:

1. **unproven print arrivals** in the historical tape;
2. a short, shared, unusually NO-favourable weather-outcome regime;
3. a strategy that often quoted NO **above its own weather-model fair value**;
4. adverse fill selection: forward losers received larger fills than winners;
5. shared negative tails across many parameter variants; and
6. candidate selection on the same eight daily windows.

The first two items are the largest. The historical headline is not a clean
measure of executable alpha.

## 2. The cleanest apples-to-apples result: q8590

Same frozen tape, same config, same eight-day window, current code:

| Replay | fills | buy | shares | realized | unit edge | NO win rate |
|---|---:|---:|---:|---:|---:|---:|
| prereg historical headline (older code) | 521 | $17,181 | 20,810.5 | **+$2,174.05** | **+10.45c** | 91.1% events |
| current continuous 8d, baseline | 456 | $15,470.45 | 18,919.1 | **+$1,575.18** | **+8.33c** | 93.0% shares |
| current 8d, `--require-arrival-proof` | 82 | $3,900.46 | 4,601.0 | **+$44.73** | **+0.97c** | 86.2% shares |
| current 8d, arrival proof + `--sweep-dedup` | 82 | $3,900.46 | 4,601.0 | **+$44.73** | **+0.97c** | 86.2% shares |
| forward q8590 paper, 120h | 311 | $8,694 | 10,676.7 | **-$709.80** | **-6.65c** | 75.0% events |
| same forward window, current replay | 290 | $7,892.43 | 9,781.1 | **-$664.05** | **-6.79c** | n/a |

The strict historical run keeps only prints with a real-time-feed match or an
exact `ingest_ts` proving arrival within two hours. It removes 82% of fills
and about 88% of the current-baseline unit edge (8.33c -> 0.97c). This does not prove every dropped print was
late; it proves the positive headline depends on prints whose visibility was
not independently demonstrated.

The same-window replay confirms the forward loss is not a paper-ledger
artifact.

## 3. The strategy's own weather model did not predict the historical profit

For every NO fill, the point-in-time `q_pyes` snapshot was joined to the fill.
The model-implied fair NO value is `1 - q_pyes`. The model-expected P&L is the
fill-size-weighted `(1 - p_yes) - entry_price`; actual P&L uses the final 0/1
winner. This is a fill-set counterfactual, not a shared-inventory replay, but
for the historical prereg fill set its actual P&L reproduces the ledger
exactly (+$2,174.05).

| Dataset | model expected | model c/sh | actual final | actual c/sh | actual minus model |
|---|---:|---:|---:|---:|---:|
| historical prereg fills | **-$370.60** | -1.78c | **+$2,174.05** | +10.49c | **+$2,544.65** |
| current 8d baseline | **-$344.48** | -1.82c | **+$1,575.18** | +8.33c | **+$1,919.66** |
| current 8d arrival proof | **-$181.05** | -3.94c | **+$44.73** | +0.97c | **+$225.78** |
| forward, finally settled fills | **-$275.03** | -2.52c | **-$677.34** | -8.12c | **-$402.31** |

Interpretation:

- The historical fills were **not priced below the weather model's fair
  value**. The model expected a loss even in the historical sample.
- The historical profit came from realised NO outcomes being much better than
  the model: 91.1% positive city-date events and 95.4% share-weighted NO wins,
  versus a model-implied NO probability near 82%.
- Under arrival proof, the outcome windfall shrinks from about $2,545 to
  about $226, and the unit edge falls below the 3.83c gate.
- Forward, realised outcomes were worse than the model rather than better.

This is the main answer to "why did a positive backtest fail": the backtest
was partly a **realised-outcome bet**, not a verified model/fair-value edge.

## 4. Fill selection and adverse selection

Losers were not filled uniformly:

| Dataset / sleeve | avg shares on losing conditions | avg shares on winning conditions | loss/win size ratio |
|---|---:|---:|---:|
| historical low 0.80-0.85 | 44.5 | 169.0 | **0.26x** |
| historical q 0.85-0.90 | 81.9 | 79.2 | 1.03x |
| forward low sleeve | 124.4 | 107.5 | **1.16x** |
| forward q sleeve | 134.2 | 84.4 | **1.59x** |

In the forward sample, larger fills were preferentially the eventual losers.
For the low sleeve, losing fills also arrived after a larger short-horizon
weather deterioration: mean `p_yes` change over the prior 15 minutes was
+0.63pp on losing shares versus +0.05pp on winning shares; 35.7% of losing
shares had a positive revision versus 4.0% of winning shares. This is the
signature of being picked off by fresher information.

Historical low-band losers, by contrast, received only about one quarter of
the fill size of winners. The historical replay therefore benefited from a
favorable fill/outcome relationship that did not persist.

## 5. Model fair-value split

Using the fill-time model edge `(1 - p_yes) - price`:

| Forward group | fills | shares | actual c/sh | NO win rate |
|---|---:|---:|---:|---:|
| q sleeve, model edge <= -10c | 44 | 1,825.2 | **-34.25c** | 54.4% |
| q sleeve, model edge > +5c | 40 | 1,450.5 | **+9.30c** | 97.2% |
| low sleeve, model edge <= -5c | 33 | 1,977.7 | **-10.74c** | 72.2% |
| low sleeve, model edge > +5c | 17 | 798.4 | **+14.87c** | 96.3% |

The current arm's `--value-gate` option exists but is **off**. A post-hoc
counterfactual keeping only fills at or below the weather fair value gives:

- forward: 76 fills, 2,772 shares, **+$167.88, +6.06c**, 91.4% NO wins;
- historical prereg: 181 fills, 8,449 shares, **+$1,106.92, +13.10c**, 96.5% NO wins.

This is promising but **not a validated strategy**: it is post-hoc, only 76
forward fills, below the 200-fill gate, and the weather model itself is not a
proven calibrated fair-value source. It should only be preregistered as a
separate research arm, not used to change a running arm.

## 6. Outcome regime and shared tails

The forward failures are not independent discoveries:

- historical q8590: 143/157 positive city-date events (91.1%);
- forward q8590: 48/64 positive events (75.0%);
- a simple two-proportion test gives p ~= 0.006, though event correlation means
  this is diagnostic rather than a formal independent-sample test.

The same city families reversed:

| city | historical NO win rate | forward NO win rate |
|---|---:|---:|
| Munich | 100% | 24.5% |
| Tel Aviv | 100% | 17.7% |
| Amsterdam | 89.3% | 0% |
| Guangzhou | 100% | 31.8% |
| NYC | 100% | 0% |

The forward top losses are concentrated in Munich 10/29, Tel Aviv 10/29,
Amsterdam 10/27, Guangzhou 10/28 and NYC 10/27. Across the first 24 terminal
arms, removing the top three losing city-date events makes 18/24 positive.
That is the expected payoff shape of a high-win-rate, negative-skew NO carry
book, not an accounting anomaly.

## 7. Settlement horizon cannot rescue the terminal arms

At the 27-terminal-arm snapshot (16:05 CST):

- 27 FAIL / 0 PASS;
- the 27th arm, `qbase5_tail5_low_m3_s150_lowfirst`, had 877 fills, -4.59c,
  realized -$574.49, eq_mkt -$662.91 and 99.0% coverage;
- using all settlements currently known after each official cutoff, 25/27
  final cash P&L remain negative;
- the two positive final arms are only **+$1.76 / +0.01c** and
  **+$458.51 / +2.83c**, both below the 3.83c unit gate;
- even an impossible "every still-unresolved position wins" upper bound does
  not reach 3.83c for any of the 27 arms.

The all-win upper-bound calculation is in `q8590_deep_dive/allwin_upper.txt`.
Thus late settlement, mark-to-market, or a delayed winner cannot turn these
arms into passes.

Ledger reconciliation remains clean: report-vs-event realised cash differs by
at most $0.0047 across the 27 arms. The known duplicate-fill caveat is too
small to change any verdict.

## 8. Selection and reuse of the same eight days

- The watchdog contains **115 unique named shadow configurations**.
- There are **43 strategy preregistration memos** created around the same
  research burst.
- Most finalists were evaluated on the same **2026-10-14..21 eight-day
  window**.
- The q8590 `OOS 10-13` check has only **21 fills**; the q8090 10-13 check has
  only **26 fills**, and its post-hoc top-five event share is 98.72%.
- The prereg historical headline itself was generated by older code; the
  current continuous replay reduces it from +$2,174.05 to +$1,575.18 even
  before arrival proof.

Cross-config positivity is therefore not 115 independent confirmations. It is
mostly the same weather outcomes expressed through different quote bands and
sizes.

## 9. What is confirmed and what is not

Confirmed:

- forward cash losses are real at the paper-ledger level;
- current replay on the forward window also loses;
- strict arrival proof collapses the historical q8590 edge to +0.97c;
- the strategy had negative model-expected edge in both historical and
  forward samples;
- losers received disproportionately larger forward fills;
- settlement finalisation cannot rescue any terminal arm to the 3.83c gate;
- there is no single ledger/settlement bug that explains all failures.

Not confirmed:

- every gt-only historical print was late;
- the weather model is perfectly calibrated;
- a value gate will work forward;
- paper results equal live fills (there are still no account-confirmed live
  fills).

## 10. Decision

**NO-GO.** Keep the three target profiles running to their unchanged 120h
gates, keep all terminal fail markers and evidence, do not lower the
120h/30d/coverage/acceptance/maxDD gates, do not change running parameters,
and do not deploy live money or leverage.

Evidence: this directory and `q8590_deep_dive/`.
