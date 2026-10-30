# D — Research leakage and backtest-optimism audit

- **Audit date:** 2026-10-30 (Asia/Shanghai)
- **Mode:** read-only inspection of existing artifacts and replay code; this is the only file written.
- **Primary comparison:** q8590 `combined_q8590_low_s300_c1000` on the frozen tape and the same 120h forward window.
- **Integrity:** all 58 files listed in the forensics `SHA256SUMS` verify; the 27 current gate text reports are all `FAIL`, with no `PASS`.

## Verdict

**NO-GO for treating the prior historical headline as executable alpha.** The positive historical result was inflated by three overlapping causes: fills whose real-time arrival was not proven, a favorable NO-outcome regime with favorable fill/outcome selection, and broad candidate selection over the same short sample. Old replay code also contained real look-ahead/accounting defects. There is no evidence that one ledger or settlement bug explains the reversal.

The cleanest apples-to-apples q8590 result falls from **+10.45c/share** in the old prereg headline to **+8.33c** with the current replay, then to **+0.97c** when arrival proof is required. The same-window forward replay is negative, matching the paper loss in sign and approximate size.

## Evidence table

Unit edge is **realized cash P&L / bought shares**, not ROI. Model edge is the fill-time weather-model expected edge; it is diagnostic, not a calibrated truth.

| Evidence / replay | Window and test | Fills | Buy $ | Shares | Realized $ | Unit edge | Outcome / model |
|---|---|---:|---:|---:|---:|---:|---:|
| Old q8590 prereg headline | 10-14..10-22, older code | 521 | 17,181.12 | 20,810.50 | **+2,174.05** | **+10.45c** | 143/157 events = 91.1% NO; model -1.78c |
| Current q8590 continuous 8d | Same 8d frozen tape, current code | 456 | 15,470.45 | 18,919.12 | **+1,575.18** | **+8.33c** | 93.0% shares NO; model -1.82c |
| Current 8d, arrival proof | `--require-arrival-proof` | 82 | 3,900.46 | 4,601.00 | **+44.73** | **+0.97c** | 86.2% shares NO; model -3.94c |
| Current 8d, proof + sweep dedup | Adds `--sweep-dedup` | 82 | 3,900.46 | 4,601.00 | **+44.73** | **+0.97c** | No incremental q8590 effect |
| Forward q8590 paper | 120h, 10-24T23:47Z..10-29T23:47Z | 311 | 8,694 | 10,676.7 | **-709.80** | **-6.65c** | 48/64 events = 75.0% NO; model -2.52c* |
| Same forward window, current replay | Same 120h tape/config | 290 | 7,892.43 | 9,781.12 | **-664.05** | **-6.79c** | 93.3% settlement coverage; total incl. marks -706.34 |
| Broader arrival-proof set | Eight b15..b23 windows, strict 2x | 153 | 4,257.71 | 5,059.14 | **+102.81** | **+2.03c** | Below 3.83c gate; baseline was 809 fills / +1,703.01 |

\* Forward model/actual comparison is on the finally settled fill subset; full paper realized P&L is -$709.80. The -2.52c model and -8.12c actual in `model_vs_actual.txt` are resolved-share figures, not the full-book -6.65c.

Key deltas:

- Old headline -> current replay: fills **-12.5%**, realized P&L **-27.5%**, edge **-2.12c**. The old number was already optimistic before arrival proof.
- Current replay -> arrival-proof replay: fills **-82.0%**, realized P&L **-97.2%**, edge **-7.35c**.
- Forward paper and forward replay differ by 21 fills and 0.14c/share, but both lose; the sign is not a paper-ledger artifact.
- All **27/27** terminal arms fail. Even an impossible "all unresolved positions win" bound reaches at most **+2.83c/share**, below the 3.83c gate.

## Search width, overlapping windows, and multiple testing

| Selection diagnostic | Verified count / evidence |
|---|---|
| Unique named shadow configurations | **115** distinct `shadow_*` entries in `scripts/watchdog.py` `PROCS` (126 total supervised entries) |
| Preregistration memos | **43** `prereg_*.json` files, **43** unique IDs/names |
| Primary evaluation windows | **8** adjacent 24h slices from 2026-10-14T12Z through 2026-10-22T12Z |
| Reuse of that span | **28** preregs reference the same 8d span; **16** explicitly enumerate all eight 24h slices |
| Explicit overlapping design | `prereg_tail_dose_2026-10-25.json` uses **4 x 5-day** windows shifted by one day, i.e. **80% time overlap** between adjacent tests |
| Tiny "OOS" checks | q8590 10-13: **21 fills**; q8590 10-22: **10 fills**; q8090 10-13: **26 fills** with top-5 events = **98.72%** of P&L |
| Correlated forward arms | Across the first 24 terminal arms, **10 city-date events** appear in all 24 arms; median pairwise event-set Jaccard = **0.39** |
| Broad scan positivity | The existing audit counts **120 aggregate research cells**, **96.7% positive**, median edge **4.34c** |

The 115/43 counts are not 115/43 independent discoveries. They are mostly adjacent quote bands, sizes, horizon switches, and completion rules applied to the same cities and weather outcomes. The adjacent 24h windows are also not independent for the 24-48h low sleeve because positions opened in one window can settle in a later one.

### Tail and regime concentration

- q8590 historical: **143/157 = 91.1%** positive city-date events; top-1 and top-5 event P&L shares were **7.9%** and **23.6%**. This was a favorable, low-loss regime.
- q8590 forward: **48/64 = 75.0%** positive events. The top five losses total **-$1,013.38**, equal to **135.5%** of gross positive event P&L; final event P&L was **-$709.80**.
- Across the first 24 terminal arms, removing the top three losing city-date events makes **18/24** arms positive. That is the expected negative-skew payoff of a favorite-NO carry book, not proof of an accounting error.
- The excluded high band was toxic: NO 0.90-0.95 lost in **20/20** arms that traded it. But NO 0.80-0.85 also lost in **18/24**, and q8590's 0.85-0.90 sleeve did not save it.
- Forward fills were adversely selected: q-sleeve loss/win average size ratio **1.59x** and low sleeve **1.16x**, versus historical q **1.03x** and low **0.26x**.

## Concrete data and code defects

These are real defects, but their individual contributions to the old headline were not fully isolated. They reinforce that the old headline is not a clean, audit-grade estimate.

1. **Future tick look-ahead in the old replay (confirmed).** The prereg/headline commit `61a65ae` used `load_meta()`, which stored each condition's **final observed tick** and reused it for every historical cycle. Commit `73ce81d` replaced this with `load_tick_history()` / `tick_at(ts)`. Current q8590 JSON records `tick_lookup="causal_universe_hist_at_cycle"` and `future_tick_used=false`.
2. **Duplicate tape identity (confirmed for earlier pipeline).** Commit `0eb7aa9` fixed `fill_model.load_prints()` identity: the old key included the caller-supplied condition, so the same asset trade written under two condition labels could be counted twice. Commit `a070580` also fixed historical fill sizing/sticky keys, including an old hard cap that used the base `size` (200) for larger low-sleeve orders.
3. **Arrival evidence was not required in the headline (confirmed).** `--require-arrival-proof` drops historical gt-only prints unless they match the real-time feed or carry `ingest_ts` proving delay <= 7,200s. This intentionally treats unknown arrival as unproven, so it is evidence that the headline depends on unverified prints, not proof that every dropped print was late.
4. **Recorder empty-book bug (confirmed, incidental).** The forward audit found the main book feed stale for 42 minutes because four genuinely empty books were rejected by `allow_empty=False`; it was fixed and regression-tested. This does not explain the historical optimism.
5. **Small duplicate-fill caveat (confirmed, not verdict-changing).** Ledger audits found same-print duplicate groups in some `h12s4j*` and `h8` arms, worth roughly $7.56-$122.48 of incremental buy cost. q8590 had **0 duplicate fill groups**, and no arm's verdict changes.
6. **No broad ledger/settlement defect (confirmed).** Across the failed-arm audits, real mismatches, stale-replay conditions, bad event lines, and duplicate settle events are **0**; state-vs-event cash differs by at most about $0.005. Late event appends explain small report-vs-replay fill deltas, not the sign reversal.

## Confirmed conclusions

1. The q8590 historical edge is **not arrival-proof robust**: 456 -> 82 fills and 8.33c -> 0.97c.
2. The forward q8590 loss is real at both paper-ledger and same-window replay levels; the direction is replicated.
3. The strategy was **not buying below its own point-in-time weather fair value**. Historical, current, and forward model-expected edges are negative; historical profit came from realized outcomes beating the model.
4. The forward sample has both a worse NO-outcome regime and adverse fill selection; losses are concentrated in a few city-date favorite tails.
5. Settlement finalization cannot rescue the 27 terminal arms: the all-win upper bound remains below the unit gate.
6. No single ledger, settlement, or duplicate-fill bug explains the reversal, and the frozen forensics artifacts verify byte-for-byte against `SHA256SUMS`.
7. Old replay code contained confirmed look-ahead and counting/sizing defects; the current replays use the corrected causal paths.

## Uncertain conclusions

1. **How much was true look-ahead versus legitimate but unverified late prints is unknown.** Arrival proof is conservative and drops unknown arrivals.
2. The exact split among regime shift, adverse selection, execution model error, and candidate-selection bias is not identified; the sample is too short.
3. Permanent negative expectancy is **not** established. Event-cluster confidence intervals are wide and include zero; the evidence supports failure of these candidates, not a general law.
4. Paper fills are not account-confirmed live fills. Queue position, partial fills, and real slippage remain unvalidated.
5. The post-hoc value gate is not validated: it improves the observed fill set but is small, selected after seeing outcomes, and would cut capacity sharply.
6. The exact incremental bias from the old future-tick, duplicate-identity, and fill-cap defects is not separately quantified.

## Strict protocol for future research

1. **Freeze the experiment before running it.** Record code commit, command, tape/allowlist hashes, pyes ledger hash, settlement `closedTime` source, start/end, and every config field.
2. **Use only decision-time information.** Require causal book, volume, tick, and weather snapshots; reject any run that uses final metadata as historical state; run the settlement-lookahead check and fail closed.
3. **Require arrival proof and sweep deduplication.** Keep only prints observable in the real-time feed or with exact `ingest_ts <= 7,200s`; report the retained fraction and never use raw per-print rows as an upper bound.
4. **Pre-register one primary hypothesis and a maximum variant count.** Log every attempted config, including failures. Apply a family-wise or max-statistic/Reality-Check correction across all variants; adjacent bands on the same tape are one family.
5. **Lock the holdout before inspecting it.** Use a genuinely forward, non-overlapping period. Once used, the period is burned; never select an adjacent band, size, or tail on the same eight days and call it independent.
6. **Treat city-date events as the unit of evidence.** Use event-cluster/block bootstrap intervals, report effective event count, and power the test on weather events rather than fills alone. Fill count is a capacity check, not independence.
7. **Account for overlap explicitly.** For 24-48h positions, group windows that share unresolved markets; for sliding-window designs, report overlap and use block resampling.
8. **Require a positive point-in-time naked-leg edge.** Measure `(1 - p_yes) - entry_price` at the fill decision time and pre-specify a minimum. Do not rely on eventual pair completion to make a negative first leg acceptable.
9. **Report the full risk surface.** Include realized and marked P&L separately, unit edge, settlement coverage, fill count, event win rate, completed-pair rate, fill-size/outcome ratio, top-1/top-5 tail contribution, cash drawdown, and an all-unresolved-win or all-loss bound.
10. **Preserve an untouched forward gate.** Require the pre-existing 120h and 30d gates, 95% coverage, positive realized and marked equity, drawdown limit, and unit edge. No post-gate settlement, mark-to-market, tail deletion, or all-win scenario can turn a fail into a pass.
11. **Do not deploy on historical or paper evidence.** Promotion requires account-confirmed fills and observed queue/slippage behavior; otherwise the result is still research.

## Evidence map

- `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`
- `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_24_TERMINAL_20261030T0255Z.md`
- `data/research/end_horizon/forward_failure_forensics_2026-10-30/q8590_deep_dive/`
- `data/research/end_horizon/forward_failure_forensics_2026-10-30/arrival_proof/`
- `data/research/end_horizon/prereg_*.json`
- `data/forward_h12/gate/*.fail` and matching timestamped gate reports
- `scripts/pair_shadow_replay.py`, `scripts/combined_historical_replay.py`, `scripts/fill_model.py`, `scripts/watchdog.py`
- Git evidence: `61a65ae`, `a070580`, `0eb7aa9`, `73ce81d`
