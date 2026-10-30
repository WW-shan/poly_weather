# Forward failure forensics — 2026-10-30

Investigation snapshot. No live-money order, strategy parameter change,
evidence deletion, or historical fill backfill was performed. One recorder
restart was required after fixing a separately discovered empty-book bug; see
the runtime incident below.

## Scope

- Snapshot: 2026-10-30 03:04:56Z / 11:04:56 CST.
- Forward h12 terminal registry at snapshot: **25 FAIL, 0 PASS**.
- Detailed 24-arm forensic report: `REPORT_24_TERMINAL_20261030T0255Z.md`.
- The 25th terminal arm is
  `shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095`:
  476 fills, -3.97c/share, realized -$489.42, eq_mkt -$1,491.19,
  coverage 92.7%, `FAIL:realeqcovunit`.
- The remaining active-profile gates are still pending; this report does not
  promote or stop any strategy by itself.

## Answer: why many positive historical backtests failed forward

This is **not primarily a ledger or settlement bug**. State cash, events,
fills and settlements reconcile; no active tape corruption was found. The
historical-positive to forward-negative reversal is explained by the
combination below.

### 1. Large adaptive search over a short, correlated historical sample

- The watchdog registry contains **115 named shadow configurations**; research
  JSON contains at least **76 distinct configuration signatures** and 43
  strategy preregistration memos.
- A curated set of 120 aggregate research cells was **96.7% positive**, with
  median edge 4.34c. That uniformity is a sign of one common favorable
  regime, not 120 independent discoveries.
- Most finalists were selected on the same 6–8 daily windows. Several “OOS”
  checks were tiny and concentrated: the q8090 10-13 check had top-5 events
  equal to **98.72%** of P&L; q8590/q8892 checks had only 10–27 fills.
- The combined b24 (10-24→25) OOS was already **-$105.96** before the forward
  sample. This was an early warning, not a surprise discovered after the fact.
- A conservative selection-bias haircut is **30–50% of the headline
  historical edge**, not an exact statistical correction.
- More importantly, the historical positive was not robust to arrival proof.
  Re-running the same clean-six with `--require-arrival-proof` reduced fills
  from **640 to 113** and PnL from **+$1,322.50 to -$49.66**. The eight-window
  set fell from **+$1,703.01 to +$102.81** (809 to 153 fills); the b22+b23
  OOS set fell from **+$380.50 to +$152.47** (169 to 40 fills).
  This does not prove that every dropped print was late; it proves the strong
  historical headline depends on fills whose real-time observability is not
  independently demonstrated.

### 2. Weather-regime and outcome-composition shift

The strategies are high-win-rate / negative-skew NO favorites. A small
premium is earned on many wins, while one loss can erase many wins.

- Across the first 24 terminal arms, event win rates were **74–86%**, but
  average winning-event PnL was only **0.09–0.27x** average losing-event PnL.
- Removing the top three losing city-date events makes **18/24** arms positive;
  the forward loss is heavily tail-driven, but the tail is the strategy's
  expected payoff shape, not an accounting anomaly.
- The 0.90–0.95 NO band lost in **all 20 arms that traded it**.
  The 0.80–0.85 band lost in **18/24**.
- The same city-date weather outcomes occur across many arms: 392 settled
  conditions map to 233 city-date events, with median same-family event-set
  overlap (Jaccard) of 0.54–0.81. Twenty-four failures are therefore not 24
  independent trials.

Representative event attribution for q8590:

| Item | Value |
|---|---:|
| settled events | 65 |
| positive / negative events | 49 / 16 |
| gross positive PnL | +$748.11 |
| gross negative PnL | -$1,457.82 |
| top-5 losses | -$1,013.38 |
| top-5 losses / gross positive PnL | 135.5% |
| final realized PnL | **-$709.71** |

The largest losses were Munich 10/29, Tel Aviv 10/29, Amsterdam 10/27,
Guangzhou 10/28 and NYC 10/27. They are different cities, but they are the
same economic event type: high-price favorite NO losing at settlement.

### 3. Adverse selection at fill time, amplified by size

The quoted NO price was often above the weather model's implied NO fair value.
The quote engine's weather gate only blocks near-dead legs; it does **not**
enforce the optional value gate. Those above-fair fills are exactly the ones
that were picked off.

Low-band size dose-response in the same forward window:

| Low-band arm | model P(NO) | realized NO wins | avg entry | forward edge |
|---|---:|---:|---:|---:|
| base size 20 | 82.8% | 75.6% | 0.818 | -1.77c |
| hedge size 30 | 83.2% | 70.2% | 0.821 | -6.48c |
| hedge size 100 | 83.5% | 65.4% | 0.820 | -9.22c |

Larger orders did not merely add capacity; they filled disproportionately on
the conditions that later lost. In low24 h2 s100, settled losing conditions
received average fills of **41.8 shares** versus **34.7 shares** for winners.

A post-hoc split against the fill-time `q_pyes` confirms the mechanism (this
is diagnostic, not a validated new gate):

- q8590: fills priced at/below model NO fair value were **+5.45c**; above-fair
  fills were **-17.69c**.
- q200h2 + low s100: **+4.21c** versus **-13.89c**.
- low24 h2 s100: **+0.48c** versus **-23.29c**.

Most arms do not complete pairs often enough to neutralize this directional
risk. Forward pair rates were roughly 13–63% of filled conditions; the low and
q8590 families were around 13–30%. Merge P&L was too small to offset naked
favorite losses.

### 4. Historical accounting was more optimistic than the executable gate

- `low_band_queue_lower.py` explicitly calls its output a **capacity bound,
  not a fill replay**; it ignores queue decay and cancellation.
- True replay fills still assume that every print reaching the bid fills up to
  recorded touch depth. This is not a real queue simulator.
- Some historical studies used overlapping 120h windows or settlement beyond
  the decision horizon. The forward gate correctly freezes at 120h and uses
  cash for realized PnL/drawdown.
- This explains why historical numbers are **upper bounds**, but it is not the
  whole forward reversal: forward paper had ample fills and the same replay
  engine reproduced the loss.

## Decisive cross-check: same tape, same window, same engine

We replayed the failed q8590 forward window with the same parameters using the
current historical replay engine:

| Metric | Paper forward | Historical replay of same window |
|---|---:|---:|
| fills | 311 | 290 |
| buy | $8,694 | $7,892 |
| realized PnL | -$709.80 | -$664.05 |
| edge | -6.65c | **-6.79c** |
| coverage | 89.2% | 93.3% |

The replay reproduces the forward economic loss. Therefore the primary failure
is **strategy economics / selection / regime**, not a live-vs-backtest fill
bug.

## What is confirmed vs not confirmed

Confirmed:

- No evidence of a live fill, settlement-winner, cash-reconciliation or
  decision-ledger bug in the terminal samples.
- All terminal arms fail the unit-edge requirement; almost all fail realized
  PnL; all fail marked equity.
- Failures are broad across methods and concentrated in favorite-tail losses.
- The same-window replay independently produces the negative edge.
- 120h freeze is not the rescue explanation: 8/24 arms passed 95% coverage and
  still failed economics.
- The historical headline is not arrival-proof robust: requiring explicit
  real-time arrival evidence removes most fills and turns clean-six negative.
- The active book feed was stale from 10:31 to 11:13 CST because four valid
  weather tokens had genuinely empty books while the main feed still rejected
  confirmed empty responses. This is a real recorder bug and has been fixed
  and regression-tested.

Not confirmed:

- That the strategy has permanently negative expectancy. Event-cluster
  confidence intervals are wide and all include zero in this short sample.
- How much of the historical headline was lookahead versus merely
  unverifiable but legitimate late sweeper data.
- The exact split between regime shift and unmodelled execution/adverse
  selection. No clean multi-week holdout exists.
- That a value gate would preserve capacity after removing above-fair fills.
  It improves the fill-level economics in this sample but would cut fill count
  sharply and must be preregistered and forward-tested.

## Runtime incident found during the audit

From 10:31:48 to 11:13:49 CST the main book receipt was stale. The recorder
saw `2648/2652` tokens returned. A read-only single-token probe confirmed the
four missing weather tokens each returned `{}` (a legitimate empty book), not
an API error. The main feed still used `allow_empty=False`, so it could never
publish another complete snapshot.

Fix: `snap_main_books()` now accepts only individually verified empty tokens
for the weather main feed and writes them to the existing tombstone sidecar.
Malformed/foreign/error responses still fail closed. Regression test:
`test_snap_main_books_accepts_confirmed_empty_weather_tokens`.

After the controlled recorder restart, a complete commit resumed
(903 normal + 423 tombstone rows for 1,326 conditions), and
`verdict_preflight.py` returned **READY**.

## Research consequences

1. Do not treat a positive replay as executable edge without a fresh,
   family-level forward test.
2. The unit of evidence is a **city-date weather event**, not a fill. Report
   event-cluster confidence, tail concentration and effective sample size.
3. The next candidate must have positive expected value on the naked leg, not
   just a locked edge if the opposite leg eventually fills.
4. Require a hard fair-value/single-leg edge check, measured completed-pair
   rate, and value at the decision horizon.
5. Do not scan more adjacent bands on the same eight days and call the result
   independent validation.

## Decision

**NO-GO.** Keep paper/shadow research running only where it is still needed.
Do not deploy live money, leverage, or lower the 120h / 30d / coverage /
acceptance / maxDD thresholds. Do not delete terminal fail markers or reports.

## Evidence files

- `REPORT_24_TERMINAL_20261030T0255Z.md`
- `REPORT_DEEP_CAUSE_20261030.md`
- `q8590_deep_dive/`
- `arrival_proof/`
- `poly_weather_forensic_failed_headline.csv`
- `poly_weather_forensic_failed_bands.csv`
- `poly_weather_forensic_failed_events.csv`
- `poly_weather_forensic_failed_groups.csv`
- `poly_weather_forensic_active.csv`
- `poly_weather_ledger_audit_failed.txt`
- `poly_weather_ledger_audit_active.txt`
- `q8590_deep_dive/q8590_forward_window_replay.json` (same-window replay output)

Raw source of truth remains `data/<arm>/events.jsonl`,
`data/<arm>/state.json`, `data/forward_h12/gate/*`, and
`data/settled_cache.json`.

## Deep-cause update (2026-10-30 16:05 CST)

The terminal registry is now **27 FAIL / 0 PASS**. The 26th arm is
`shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095`: 439 fills, -4.52c,
realized -$523.85, eq_mkt -$839.47, coverage 92.7%,
`FAIL:realeqcovunit`. The 27th arm is
`shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095`: 877 fills, -4.59c,
realized -$574.49, eq_mkt -$662.91, coverage 99.0%,
`FAIL:realequnit`.

The deeper replay/model audit is in
`REPORT_DEEP_CAUSE_20261030.md` and `q8590_deep_dive/`. Key results:

- Same frozen tape and config, current continuous 8-day q8590 replay:
  456 fills / +$1,575.18 / +8.33c.
- Adding `--require-arrival-proof` (and `--sweep-dedup`, which makes no
  further difference on this subset): 82 fills / +$44.73 / **+0.97c**.
- The historical prereg fills had model-expected P&L **-$370.60 (-1.78c)** but
  actual final P&L **+$2,174.05 (+10.49c)**. The profit came from realised NO
  outcomes beating the weather model, not from entry prices below model fair
  value.
- Forward q8590 had model-expected P&L about -$275 and final-known actual P&L
  about -$677 on the settled fill subset.
- Forward losing fills were larger than winning fills (q sleeve loss/win size
  ratio 1.59x; low sleeve 1.16x), the opposite of the historical low sleeve
  (0.26x).
- All 27 terminal arms fail even under an all-unresolved-positions-win upper
  bound; settlement timing cannot rescue the 3.83c gate.

No strategy parameter was changed. The decision remains NO-GO.
