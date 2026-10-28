# Time-to-end replay (2026-10-23)

> **2026-10-29 realized-drawdown correction:** the `maxDD` values in the
> 2026-10-28 sleeve-isolation block below are **mark-to-market**, not cash
> realized loss.  Recomputing only definite final settlements gives low-only
> 5K 2x **$200.00 (4.00%)** and 4x **$116.47 (2.33%)**; combined 5K 2x is
> **$299.00 (5.98%)** in its worst single window, not the lower stitched
> `$256.05`.  The 1K clean-six 2x worst-window value is **$57.20 (5.72%)**,
> not the stitched `$86.53 (8.65%)`.  Low-only books 60 winning and 10 losing
> settlements; combined books 278 winning and 40 losing settlements.  The old
> `settle_log`-only realized metric was empty for these payloads and is
> superseded.  The formal forward gate now uses the same realized-cash
> principle for `cashDD`; mark-to-market maxDD is diagnostic only.  See
> `realized_drawdown_2026-10-29/README.md`.

> **2026-10-28 sleeve isolation (new risk-first candidate):** with the exact
> current config, clean-six 2x separates sharply: q-only **+$326.68 / 3.337c /
> 4-of-6**, low-only s250 **+$1,035.84 / 10.716c / 6-of-6 / maxDD $187.64**,
> combined **+$1,322.50 / 6.939c / 5-of-6 / maxDD $427.42**.  At 4x, low-only
> is **+$910.69 / 13.080c / 6-of-6** versus combined **+$1,021.12 / 7.742c /
> 6-of-6 / maxDD $386.85**.  On clean-six+b22+b23+settled-b24, low-only is
> **9/9 positive at both 2x and 4x**: 2x **+$1,379.30 / 10.591c**, 4x
> **+$1,225.95 / 13.045c**; combined 4x is +$1,250.69 / 7.057c / 8-of-9 /
> maxDD $421.05.  Low-only s250 is now an independent paper arm (PID 61802,
> q disabled, $5K, 2x); it had 0 quotes at cycle 7 because no qualifying
> low-band touch, so it has no forward result yet.  Core+b24 audit **32/32,
> 0 errors**.  Keep PID 73832 and `b250_atcap3c` unchanged; no real money.
> See `sleeve_isolation_2026-10-28/`.

> **2026-10-28 q high-band / tail audit (watchlist only):** the refreshed
> target closed book still supports the band.  Recent clean single-leg NO
> 0.90–0.95 is **+$293.90 / +7.198c** (63 rows); the new-only delta is
> **58 rows / +7.273c**, and 0.92–0.95 is **+6.240c**.  On our frozen tape,
> `q_max_leg=0.92` is neutral-to-slightly-better: clean-six 2x **+$1,322.55
> / 7.177c / 496 fills** versus baseline **+$1,322.50 / 6.939c / 640**, 4x
> **+$1,016.74 / 7.867c** versus **+$1,021.12 / 7.742c**, OOS 2x/4x
> **+$406.12 / +$315.02** versus **+$380.50 / +$300.83**.  `q_max_leg=0.90`
> cuts total to +$1,211.99 but lowers worst maxDD from $427.42 to $320.16.
> `q_tail_size=0` is rejected because it raises the 0.92+ size from 5 to 67.
> After fetching 13 missing closed times, b24 2x settles 100% and is a
> negative OOS day: baseline **-$105.96**, qmax92 **-$84.05**, qmax90
> **-$86.13**; qmax92 loses less but the carry still has a losing day.
> No promotion, no restart; 38+3 payloads audited, 0 errors.  See
> `q_premium_2026-10-28/`.

> **2026-10-28 both-side pair-engine edge ladder (rejected):** the stronger
> version of “merge first, add edge later” was tested on the target-like
> both-side engine.  At size 20 and 2x FIFO, clean-six is **0c +$51.29**
> (0.199c, 4/6), **1c +$34.65**, **2c +$31.94**, **3c +$145.04** (0.952c,
> 3/6, maxDD $73.94).  The best point is still only 11% of the current
> candidate’s total and positive in half the windows.  Scaling the 0c arm to
> size 250 gives b15 +$280 but clean-six **-$1,364.33** (2/6, maxDD $655.11,
> residual -$1,520.56, merge/buy 11.4%): the extra P&L was naked residual
> risk, not more pair lock.  The 2c b15 control reproduces the old audited
> 420 fills / +$193.91 exactly with `--hedge-yes`; all 30 new payloads pass
> `audit_replay.py` (30/30, 0 errors).  No promotion; PID 73832 and
> `b250_atcap3c` unchanged.  See `pair_engine_ladder_2026-10-28/`.

> **2026-10-28 merge-first test (post-tickfix):** a true merge-first arm
> (quote/fill edge 0, pair cap 1.00, broad NO 0.80–0.95, 3–48h, size 20)
> loses on clean-six: 0c **-$580.85**, 2c **+$226.50**, 3c **+$564.30**.
> At 3c, merge P&L is +$404.44 but total/unit edge are far below the current
> `b250_atcap3c` candidate (**+$1,322.50 / 6.939c** at 2x; **+$1,021.12 /
> 7.742c** at 4x).  Target-like mid-band NO 0.50–0.70 is **-$126.08** on
> clean-six.  The independent audit caught and we fixed an off-grid tick bug
> in `shadow.make_quotes`; all final payloads are post-fix and audited
> 16/16 + 19/19 + 18/18 + 6/6 with 0 errors.  See
> `merge_first_2026-10-28/README.md`.  No promotion; current candidate and
> paper PID 73832 unchanged.

> **2026-10-28 hybrid merge tranche (rejected):** adding a small
> 0.80–0.90 / 3–48h merge sleeve to the current q+low candidate helped b15
> (+$358→+$412 at 5/10/20 shares) but failed clean-six at every dose:
> **+$1,085.95 / 5.265c (5)**, **+$1,050.28 / 4.803c (10)**,
> **+$1,034.07 / 4.380c (20)** versus base **+$1,322.50 / 6.939c**;
> worst maxDD rose from $427 to $435/$440/$461.  No OOS/4x expansion.
> See `hybrid_merge_2026-10-28/README.md`.

> **2026-10-28 drawdown attribution:** the b19 `$427` worst maxDD is a
> **last-mid mark**, not cost-basis loss: `maxdd_mkt_cost≈0`, and the flat
> `$1,114` is a stale-book artifact (34/37 positions marked at 0.5).  b21
> last-mid maxDD is `$187.64` vs flat `$461.64`, with broad city losses, not
> one event.  Do not add a mark/city filter from these windows.  See
> `drawdown_2026-10-28/README.md`.

> **2026-10-28 lowest-temperature check (watchlist only):** the refreshed
> target closed delta has lowest NO 0.80–0.90 at **+$483.85 / 13.7c**
> (59 rows, realizedPnl incl. merge), and recent lowest overall
> **+$1,403.09 / 11.88c**.  But our frozen tape gives **0/5/0 fills** in
> b15/b16/b18 for the same band; b16's five fills total -$13.75.  Keep lowest
> as post-gate watchlist; no sleeve, no parameter change.  See
> `lowest_2026-10-28/README.md`.

> **2026-10-28 target first-leg NO bands:** `scripts/target_no_favorite_band.py`
> shows the target's own NO 0.80-0.90 first-leg band earns **+$629.2 / 1.73c**
> with pair lock only **+$33.4** and residual **+$595.8** (7/9 days).  Its
> NO 0.50-0.70 first leg has positive pair lock **+$374.0** but residual
> **-$1,130.0** and total **-$756.0** (3/9 days).  This supports the low85
> carry direction, not a merge-heavy mid-price sleeve.  See
> `target_no_favorite_band_2026-10-28/`.

> **2026-10-28 all-24h first-leg correction:** the 8-window negative
> 0.50-0.70 result does not extrapolate.  Across 65 `*_24h.jsonl` windows,
> NO 0.80-0.90 is **+$4,537.3 / 1.706c (6/6 months)**, with 0.85-0.90
> **+$4,094.4 / 2.904c** and 0.80-0.85 only **+$0.354c**; NO 0.50-0.70
> is **+$2,381.4 / 0.725c** (5/6 months, event CI crosses zero) with
> pair lock **+$2,273.0** and residual **+$108.4**.  So 0.50-0.70 is not
> a guaranteed loser, but its unit edge and stability are clearly lower.
> Unpaired NO 0.80-0.90 is **+4.061c / 6/6 months**, paired only
> **+1.047c**; pairing consumes leg edge.  See
> `target_activity_band_2026-10-28/`.

> **2026-10-28 residual robustness round 13:** `scripts/target_residual_robustness.py`
> reconstructs 23,465 target paired conditions and splits pair lock from residual.
> Pair lock is positive in all six monthly cohorts; residual is positive overall
> but negative in July and concentrated in the top 5% of conditions (+$80,513 of
> +$84,372; ex-top-5% only +$3,860).  The recent 8-window activity sample is
> pair-lock dominated (+$1,409 pair lock, -$113 residual, +$1,296 total).  The
> target is therefore not a pure merge desk, and its residual is not a transferable
> price-band rule.  See `target_residual_robustness_2026-10-28/` and
> `external_views_2026-10-28.md` §20.  No new arm was promoted.

> **2026-10-28 merge/edge round 11:** HN/GitHub re-check plus a target
> 8-window tail audit are in `external_views_2026-10-28.md` §18.  The
> evidence still does not support "more merge = lower portfolio risk":
> completed pairs lock only a small edge, unwind costs 3-6c, and target's
> pair-cost > 1 conditions lose $2,123.53.  No new merge-heavy arm was
> promoted; `b250_atcap3c` remains the paper candidate and the project
> remains NO-GO for real money.

> **2026-10-28 cheap-YES execution diagnostic (rejected):** allowing
> taker completion lifts condition completion from 13% to 64-71%, but after
> the weather taker fee the best c98 variant is only +$1.42 over six days
> (0.034c/share); c99 is negative.  Target's cheap-YES edge also depends on
> repeated accumulation (median ~8 YES and ~8 NO buys per condition) and
> residual selection, which our one-shot 5-share quote does not replicate.
> The pre-fix completion payloads are quarantined.  See
> `cheap_yes_execution_2026-10-28/`.

> **2026-10-28 true merge-primary (rejected):** after fixing completion
> ordering, pure 0c both-side merge completes 48.6% of shares and recovers
> 97.2% of buy notional, but loses -$193.67 after taker fees.  The edge
> ladder is non-monotonic: 1c -$274.80, 2c +$94.06 (0.316c, 4-of-6), 3c
> -$89.88; 2c's CI crosses zero.  4x FIFO and size scaling are worse.  The current
> `b250_atcap3c` remains far ahead.  See
> `merge_primary_2026-10-28/`.

> **2026-10-28 target 30-42h transfer test (rejected):** target NO-first
> 30-42h looks positive (+$507.59), but pair lock is only +$189.89 and
> residual is +$317.70; 42-48h still has positive pair lock (+$114.76) and
> loses on residual (-$551.06).  In the actual NO 0.80-0.85 band, 30-42h is
> -$9.84 vs +$22.61 at 24-30h.  A single-variable low-sleeve filter loses
> $780.61 clean-six 2x (6/6 windows worse; 95% CI [-$241.94, -$18.27]) and
> $709.71 at 4x (6/6 worse).  18/18 payloads audit clean.  Keep 24-48h.
> See `hours_30_42_2026-10-28/`.

> **2026-10-28 low-sleeve completion removal (rejected):** disabling low
> YES completion loses $310.74 clean-six 2x (5/6 windows worse) and $112.40
> at 4x; OOS also falls.  The switch also reduces some subsequent NO fills,
> so it is not a pure hold-same-inventory control.  Keep at-cap 3c
> completion.  See `no_low_completion_2026-10-28/`.

> **2026-10-28 NO continuation 150 (watchlist):** `cont150_nocomp`
> adds $106.13 clean-six 2x and +0.757c edge, but is -$4.66 at 4x and
> -$7.09 OOS 2x.  `cont150_comp` adds $71.51 clean-six 2x but loses on
> 4x/OOS.  Neither is promoted; the old continuation line is closed.
> See `no_continuation_2026-10-28/`.

> **2026-10-28 pre-live read-only checks:** SDK merge+redeem route is
> verified (`merge_path_sdk_2026-10-28_1315CST.txt`); the current atcap
> paper ledger has 0 real mismatches / 0 duplicate fills / 0 bad events
> (`ledger_audit_atcap_2026-10-28_1315CST.json`).  A single target 24h
> activity window still cannot pass share conservation without opening
> positions (2,227 negative violations), so target window data is not a
> complete wallet ledger.  The only live-gate failure remains the 120h
> forward gate.

> **2026-10-27 settlement-fixed evidence (current):** every `*_2026-10-25`
> result below predates the clean frozen tape and all paper/live parity fixes.
> Treat those numbers as historical hypotheses, not valid B evidence.  The
> current valid B evidence is
> `final_audit_2026-10-27_frozen_settlementfix/`, the 37-window rerun using one
> immutable tape snapshot, causal per-cycle `universe_hist.vol24` and tick
> lookups, the 0.70 YES-mid cap, cycle-boundary `_mid_hist`, paper/live
> quote-then-settle ordering, one post-print merge pass, and in-window
> settlement after `endDate + 3600s` plus the real resolution time.  It uses
> the complete settlement supplement
> `data/research/_frozen/resolution_20261026T2042Z/`, which covers all 349
> conditions with fills in these windows, and marks only fresh books at the
> cutoff.  It also applies the paper desk's 2h print-arrival rule using
> the sweeper fetch-batch lower bound, retaining matching real-time
> `trades.jsonl` rows.  All 4,515 fills have causal ticks, zero fills use a
> provably paper-invisible late print, and the independent audit is 37/37 OK.
> The previous grace-settlement run was superseded because its resolution
> sidecar stopped at a 2026-10-23T16:30Z allow-list (Kuala Lumpur 30C).  The
> next resolutionfix run was itself incomplete: its frozen settled cache was
> missing the definite Houston 82-83F NO winner, so 48h/72h `b23_oos` were
> under-settled by another $5.5471 each.  The 2042Z supplement fixes both.
> Strict 24h/OOS, 120h and the 48h/72h 8w scopes are unchanged.  Current
> headlines: strict 120h **+$1,772.39 / 4.299c / 4-of-4**; strict 8w
> **-$388.68 / 3-of-8 / maxDD $1,029.67**; strict OOS **-$154.11 / 0-of-3**;
> 48h 8w **+$1,015.40 / 5.130c / 7-of-8**; 48h OOS **+$307.03 / 7.184c /
> 3-of-3**; 72h OOS **+$332.64 / 7.783c / 3-of-3**.  The superseded
> resolutionfix tree is under
> `data/research/_quarantine_2026-10-27/pre_settlementfix/`; the earlier
> grace-settlement tree is under
> `data/research/_quarantine_2026-10-27/pre_resolutionfix/`; the original
> tickprovenance tree remains under
> `data/research/_quarantine_2026-10-27/pre_gracesettle/`.
>
> **2026-10-28 completion-delay experiment (rejected):** a single-variable
> test of `low.pair_complete_min_hold_hours=3h/6h` on the frozen at-cap
> configuration is in `completion_delay_2026-10-28/`.  Corrected cycle-mode
> results: 3h loses **$44.53** in clean-six (1/6 positive, 95% CI
> [-$21.40, +$6.56]) and **$43.13** OOS; 6h loses **$136.51** clean-six and
> **$42.37** OOS; 4x 3h loses **$48.35** clean-six and **$52.19** OOS.  All
> 24 corrected payloads pass independent audit.  Keep no delay.
>
> **2026-10-28 cap-fraction experiment (not promoted):** interpolating the
> low completion bid from the ordinary touch (0) to the at-cap price (1)
> gives only a weak 2x signal at 0.25 (+$29.54 clean-six, +$2.97 OOS,
> 95% CI [-$0.92, +$10.77]); 4x 0.25 is -$0.86 all-eight and 0.50 loses
> $7.87 OOS.  Keep fraction absent / equivalent to 1.0.  See
> `cap_fraction_2026-10-28/`.
>
> **2026-10-28 low90 / q-at-cap recheck (not promoted):** widening only the
> low sleeve to NO 0.80-0.90 raises clean-six 2x P&L by +$107.99 but lowers
> edge from 7.063c to 5.190c, raises worst maxDD from $1,128.10 to $1,370.57,
> and on the fully covered b22 OOS it adds only $3.50 at 2x with edge
> 6.065c vs 7.031c; the original b23 was under-settled (0.789/0.742), later
> corrected to coverage 1.0 by the supplement below.  Lifting the q-sleeve completion to at-cap
> 3c is mixed: +$50.82
> clean-six 2x / +$64.68 OOS 2x, but -$4.23 OOS 4x and lower clean-six 2x
> edge.  Neither is promoted.  See
> `target_qatcap_cycle_2026-10-28/README.md` and
> `target_low90_cycle_2026-10-28/README.md`.
>
> **2026-10-28 `$5K` q-at-cap follow-up (watchlist):** the same q-at-cap
> rule was rerun at the formal `$5K` size on clean-six and OOS.  Merge P&L
> rises in every scope, but clean-six total deltas (+$84.58/+$60.94) have
> t=1.43/1.31 and 95% CIs crossing zero; OOS 2x gains total but loses
> 0.316c unit edge, and OOS 4x loses $7.09 and 0.569c edge.  All 16
> payloads pass independent audit, but q-at-cap remains **not promoted**.
> See `q_atcap_5k_2026-10-28/README.md`.
>
> **2026-10-28 continuous carry and cheap YES (both rejected):** continuous
> b18..b23 inventory gives **+$1,066.46 / 6.788c** at 2x and
> **+$706.13 / 6.785c** at 4x, slightly below the daily-window sums; 4/4
> audit OK.  The standalone cheap YES 0.05-0.10 replay has only about 20%
> completion and is negative in every scope (**-$4.88 to -$9.67**); 3/3
> audit OK.  Neither changes the main candidate.  See
> `continuous_carry_2026-10-28/README.md` and
> `cheap_yes_diag_2026-10-28/README.md`.
>
> **2026-10-28 cheap-YES at-cap follow-up (rejected):** on continuous
> b18..b23 at 2x, adding at-cap 3c completion moves merge/buy only
> 12.11%→12.60% and total −$5.57→−$9.52.  The 2x control is already negative,
> so no 4x expansion is warranted.  See
> `cheap_yes_atcap_6d_2026-10-28/README.md`.
>
> **2026-10-28 target sell regime (no sell sleeve):** across all 79 activity
> windows the target stopped all SELL trades on 2026-08-05; the 44 complete
> 24h windows after that contain 366,673 BUY and 0 SELL.  Sampled conditions
> with sells total +$13,849 realized versus +$73,126 for buy-only conditions,
> but selection bias prevents a causal comparison.  The current target is a
> buy/MERGE/CONVERSION/REDEEM engine, so do not add a sell-exit sleeve.  See
> `target_activity_regime_2026-10-28/README.md`.
>
> **2026-10-28 12:05 paper/live parity:** at cycle 1521 with 68 fills and 26
> positions, quote preview is **98/98 exact** (98/98 kept), with 82 q rows
> and 16 low rows; off-grid/undersized/price-snapped are zero.  `audit_fills`
> is **68 checked / 0 violations** and `ledger_audit` has 0 real mismatch,
> 0 duplicate fill and 0 bad event.  Only the 120h forward gate remains.
> Live fills do not exist yet, so fill-level paper/live comparison is still
> pending.  See `paper_live_parity_atcap_2026-10-28_1205CST.json`.
>
> **2026-10-28 low90 b23 settlement correction:** the frozen cache missed
> four b23 NO winners, all resolved before the cutoff.  With
> `target_low90_cycle_2026-10-28/supplement_resolution_20261028/`, b23 is
> **+$305.19 / +$202.96** (2x/4x) at coverage **1.0**; corrected OOS
> b22+b23 is **+$448.43 / 7.121c** (2x) and **+$396.36 / 8.974c** (4x).
> Low90 still has lower unit edge and worse worst maxDD than low85, so it
> remains **not promoted**.
>
> **2026-10-28 seventh external-evidence round and live fill finality:** the
> new review in `external_views_2026-10-28.md` section 14 covers pure
> arbitrage capacity (NBA: median 3.6s, 76.9% of combinatorial opportunities
> capped at 14.8 shares), decaying converter profit (median about $1 to
> $0.08 per conversion), weather UMA dispute rates (science_weather 1.755%),
> and ghost fills.  The live account-trades path now books only `CONFIRMED`
> fills, still cancels the opposite quote immediately for pending statuses,
> holds the cursor behind any non-terminal row, and fails closed on unknown
> explicit statuses.  Full regression: **662 passed**.  Main candidate remains
> **low85 at-cap 3c**; still **NO-GO**, no real money and no leverage.
>
> **Input-mode correction:** current valid A/Bs use the frozen pyes ledger
> plus `--mid-hist-mode cycle`.  The older OOS values **+$372.98** (2x) and
> **+$292.79** (4x) are book-mode and must not be mixed with the cycle
> baseline **+$381.33 / +$303.68**.  The atcap-dose, yes24 and target-YES
> cycle reruns are complete and audited **32/32, 0 errors**; the older
> book-mode payloads and low90 remain historical only.  The fifth
> external-evidence round is in
> `external_views_2026-10-28.md` section 12.
> Full input-mode inventory: `input_mode_audit_2026-10-28.md`.
> The old B paper ledger (1x, no config fingerprint) is archived under
> `_quarantine_2026-10-27/pre_queue_mult_1x/`; the clean paper ledger now runs
> at 2x with `config_version=2` and exact quote-row parity.
> The previous tickcausal run is quarantined under
> `data/research/_quarantine_2026-10-26/pre_paper_arrival/`; earlier max_mid,
> cycle/settle, `vol24`, tick and pairfix runs remain under their older
> `pre_*` quarantine directories.  New recorder/sweeper rows stamp `ingest_ts`
> after each fetch so future tapes have exact arrival provenance.
>
> **Current live paper snapshot (2026-10-27 10:30 CST):** this file is not part
> of the frozen replay evidence.  The read-only B snapshot is
> `paper_live_parity_current_2026-10-27.json`: 46 fills / 18 positions,
> 77/77 quote rows exact, 46 fills audited with 0 violations (11 have a
> pruned 2h quote interval, so only print provenance is verifiable).  The
> older 06:42 snapshot inside `final_audit_2026-10-27_frozen_settlementfix/`
> is retained as historical evidence.
> The older `final_audit_2026-10-26_frozen/` is
> quarantined under
> `data/research/_quarantine_2026-10-26/pre_fresh_mark/`; its headline total
> mixed stale marks into P&L.
> The older `final_audit_2026-10-26_cutoff*` directories are quarantined under
> `data/research/_quarantine_2026-10-26/pre_mark_cutoff/`; their 48h/72h marks
> and coverage were measured at the wrong instant.
> `resolution_times_2026-10-26.json` is retained only because the frozen tape
> manifest names it as the source of `resolution_times.json`. Use the immutable
> complete copy under `data/research/_frozen/resolution_20261026T2042Z/` for
> replay. The incomplete 1958Z and 0450Z snapshots were moved out of the
> active `_frozen/` path to
> `data/research/_quarantine_2026-10-27/pre_settlement_supplement_20261027/`
> and must not be used.
>
> **2026-10-26 16:31 CST gate recheck（historical）:** 10-23/10-24/10-25 are 159/159,
> 135/135 and 30/30.  The 16 previously unresolved Hong Kong markets are
> CLOB-closed with definite winners, and 16/16 winners match
> `data/settled_cache.json`.  LA 58-59F closed No=1 at 16:19 CST; all 30
> conditions now have definite winners and the post_settle marker is final.
> `final_audit.py` remains NOT READY on supervision and the CLOB registration
> probe, but coverage is 100%.  `CONCLUSION_READY` is false because criterion-1
> direction is inconsistent in 10-21/10-22.

> **2026-10-24 16:4x data correction:** the 24–48h scans cover eight 24h
> windows (10-14T12Z→10-22T12Z). Earlier artifacts divided shares by seven
> days, overstating shares/day by 14.3%. Totals, edge and gate thresholds are
> unchanged. Use `low24_48_day_count_correction_2026-10-24.json` and
> `scripts/low_band_queue_lower.py`; corrected narrow low-band capacity is
> **683.4 shares/day** on the old settlement snapshot, not 781.

All runs use 300s books, ladder3 + ladder budget, sticky FIFO, $7.5K exposure,
NO 0.80-0.95, stable3h <= 3c, NO spread < 2c, settlements through
2026-10-23T11:00:00Z. `aggregate_horizons.json` is the machine-readable summary.

| run | windows | shares | realized | edge | positive | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| full size20 q1 | 6 | 14,239 | +$556 | 3.90c | 5/6 | $385 |
| full size100 q1 | 6 | 33,497 | +$1,177 | 3.51c | 4/6 | $945 |
| full size300 q1 | 6 | 45,051 | +$1,556 | 3.45c | 4/6 | $1,054 |
| max6 size100 q1 | 6 | 2,958 | +$267 | 9.03c | 5/6 | $348 |
| max12 size20 q1 | 7 | 4,424 | +$282 | 6.37c | 6/7 | $194 |
| max12 size100 q1 | 7 | 9,822 | +$637 | 6.49c | 6/7 | $444 |
| max12 size100 q2 | 7 | 7,102 | +$530 | 7.46c | 5/7 | $384 |
| max12 size100 q5 | 7 | 3,935 | +$439 | 11.16c | 7/7 | $286 |
| max12 size300 q1 | 7 | 15,735 | +$726 | 4.61c | 6/7 | $585 |
| max24 size100 q1 | 6 | 22,523 | +$916 | 4.07c | 4/6 | $687 |
| full size100 + late300 (12h) | 6 | 33,815 | +$1,229 | 3.63c | 4/6 | $945 |
| max12 size100, no stable filter | 7 | 27,099 | +$341 | **1.26c** | 5/7 | $554 |
| max12 size100, NO spread<4c | 7 | 34,609 | +$1,365 | **3.94c** | 5/7 | $750 |
| max12 size100, stable5c | 7 | 13,175 | +$393 | 2.98c | 6/7 | $473 |
| max12 size100, stable6c | 7 | 14,713 | +$267 | 1.81c | 4/7 | $490 |
| max12 size100, NO spread<3c | 7 | 24,708 | +$888 | 3.59c | 4/7 | $714 |
| max12 size200, NO spread<4c | 7 | 38,800 | +$1,503 | 3.87c | 5/7 | $789 |
| **max12 size300, NO spread<4c** | **7** | **39,540** | **+$1,569** | **3.97c** | **6/7** | **$1,002** |
| max12 size200 spread4 min3 cap500, NO 0.80-0.90 | 7 | 18,400 | +$1,248 | **6.78c** | 6/7 | $499 |
| max12 size500, NO spread<4c | 7 | 35,780 | +$1,353 | 3.78c | 4/7 | $886 |
| max12 size300 spread4, ladder5 | 7 | 39,098 | +$1,511 | 3.86c | 6/7 | $1,002 |
| max12 size300 spread4, nontoxic/no-stable | 7 | 45,365 | +$1,404 | 3.09c | 6/7 | $1,228 |
| max12 size300 spread4, nontoxic+stable3 | 7 | 33,503 | +$1,279 | 3.82c | 6/7 | $874 |
| max24 size300 spread4 | 6 | 55,462 | +$1,059 | 1.91c | 5/6 | $1,114 |
| max12 size300 spread4 + hedge-yes | 7 | 40,041 | +$1,477 | 3.69c | 6/7 | $1,002 |
| max12 tier 100/300/100, min leg 0.75 | 7 | 37,989 | +$1,187 | 3.12c | 6/7 | $874 |
| max12 size300 spread4, cycle15 | 7 | 39,476 | +$1,538 | 3.90c | 6/7 | $1,000 |
| max12 size300 spread4, cycle30 | 7 | 39,541 | +$1,569 | 3.97c | 6/7 | $1,002 |
| max12 size300 spread4, cycle45 | 7 | 39,748 | +$1,403 | 3.53c | 5/7 | $971 |
| max12 size300 spread4, cycle60 | 7 | 39,713 | +$1,682 | 4.24c | 6/7 | $974 |
| max12 size300 spread4, cycle90 | 7 | 39,169 | +$1,367 | 3.49c | 5/7 | $960 |
| max12 size300 spread4, book-age120 | 7 | 25,115 | +$854 | 3.40c | 5/7 | $794 |
| max12 size300 spread4, event cap $300 | 7 | 34,932 | +$1,251 | 3.58c | 5/7 | $300 |
| max12 size300 spread4, event cap $500 | 7 | 38,452 | +$1,580 | 4.11c | 6/7 | $500 |
| max12 size300 spread4, event cap $600 | 7 | 38,963 | +$1,565 | 4.02c | 6/7 | $599 |
| max12 size300 spread4, event cap $500, queue2x | 7 | 27,937 | +$1,121 | 4.01c | 5/7 | $499 |
| max12 size300 spread4, min leg 0.70 + hedge-yes | 7 | 42,163 | +$1,364 | 3.24c | 6/7 | $1,048 |
| max12 size300 spread4, pair-at-cap | 7 | 44,648 | +$1,352 | 3.03c | 5/7 | $940 |

`max6` is too thin (first window had zero fills); `max12/q5` has too few fills
for the 120h gate (about 100). `max12/q1` is the live candidate; q2 is the
queue-stress result. The seventh live full-horizon window is not scored because
markets ending 2026-10-22 are only 26.6% resolved. Marks are never used.

The `max24 size100` run reproduces the old same-day-expiry `max-end` table
exactly; it is a restricted universe, not the live full-horizon arm.
The late-size-only variant barely improves the full-horizon arm because the
250 quote slots are still dominated by long-dated conditions; a dedicated
max12 arm is the cleaner implementation.

The no-stable-filter run removes the three-hour mid stability test. It raises
turnover but collapses unit edge to **1.26c** and fails the 3.83c survival
gate; stable3h is a genuine filter. Widening the NO spread cap to 4c raises
absolute realized to **+$1,365** but lowers unit edge to **3.94c** and positive
windows to **5/7**, with maxevent **$750**. It clears the 3.83c floor only by
0.11c and is kept only as a capacity fallback, not as the primary forward
configuration. Machine-readable details:
`capacity_ab_2026-10-23.json`.

The spread-4c size sweep peaks at **size300**: seven windows **+$1,569 /
39,540 shares / 3.97c / 6-of-7**, maxevent **$1,002**. Window alignment matters:

A later fill-level attribution found the last three hours were **-2.56c/share**
while 3-12h carried the edge. Adding `--min-hours-to-end 3` (and a $500 event
cap) gives **+$1,724 / 33,011 shares / 5.22c / 6-of-7**, maxevent **$500**;
2x FIFO gives **+$1,306 / 24,353 / 5.36c / 6-of-7**. The m2/m3/m4 neighborhood
is flat at 4.87-5.01c, and the A/B halves are 5.42c/4.90c. This was discovered
on the same seven windows, so it is a forward hypothesis, not an approval:
`shadow_h12s4j300m3c500_8095` is the deciding arm. Details:
`m3_filter_2026-10-23.json`, `size300_max12_m3c500_7w_queue.txt`.

The size-200 point of the same rule is stronger: **+$1,791 / 31,566 shares /
5.67c / 6-of-7**, maxevent **$499**; 2x FIFO **+$1,397 / 23,322 / 5.99c /
6-of-7**, 5x **+$890 / 6.96c / 5-of-7**. It is now a separate forward arm,
`shadow_h12s4j200m3c500_8095`; size300 remains the capacity A/B.

Removing the 0.90-0.95 premium tail (NO 0.80-0.90 only) gives **+$1,248 /
18,400 shares / 6.78c / 6-of-7**, maxevent **$499**. On the target's
hold-to-settlement basis, 0.80-0.90 is **+7.63c**, 0.90-0.95 is **+6.16c**,
and full 0.80-0.95 is **+7.05c**, all positive in **6/6 months**. The lower
`realized` numbers (+3.98c / +0.92c) include the target's MERGE/CONVERSION
cash and are not the right prior for our carry. The local band-only arm has
higher unit edge but lower absolute profit. A fully independent
`10-13 14:08Z..10-14 12Z` pre-window
earned **+$48 / 420 shares / 11.43c**, with all 3 events positive, but
**$45.16 (94%) came from one Seattle event**; this is weak out-of-sample
support, not proof. This is a pre-registered forward A/B
(`shadow_h12s4j200m3c500_8090`), not a replacement for the full-band size200
arm. Evidence: `band8090_2026-10-24.json`,
`size200_m3c500_8090_7w_queue.txt`,
`prewindow_1013_size200_m3c500_8090_queue.txt`.
The monthly settlement correction is in `target_band_settlement_2026-10-24.json`.

FIFO queue stress keeps the unit edge intact while reducing capacity: 2x gives
**+$884 / 13,452 shares / 6.57c / 5-of-7** (356 fills); 5x gives **+$542 /
8,114 / 6.68c / 4-of-7** but only 176 fills, below the 120h 200-fill pace.
Evidence: `size200_m3c500_8090_7w_q2_queue.txt`,
`size200_m3c500_8090_7w_q5_queue.txt`.

Long-horizon settlement risk (`target_longterm_risk.py --basis settlement`) at
our local daily share pace: independent-day 30-day bootstrap looks strong
(full band median **+$10.6K**, p05 **+$6.7K**), but overlapping 30-day
windows are much weaker (full band p05 **2.35c**, worst **1.63c**, roughly
$3.2K/$2.2K at 4,510 shares/day). The 30-day 4.0c gate must not be lowered.
Evidence: `risk_summary_2026-10-24.json`.

Adding NO 0.95-1.00 at 67 shares to the full-band rule was rejected: it raises
turnover to 37,452 shares but lowers realized to **+$1,619 / 4.32c / 5-of-7**
versus **+$1,791 / 5.67c / 6-of-7**, and leaves $70 unresolved. Even if that
unresolved cost pays fully, the variant is only +$1,689 / 4.51c. Evidence:
`size200_m3c500_8095100_67_7w_queue.txt`, `exp_095_100_2026-10-24.json`.

Raising the 0.90-0.95 premium from 67 to 100 shares also fails:
**+$1,741 / 32,170 / 5.41c / 6-of-7** versus **+$1,791 / 31,566 / 5.67c**.
More turnover, lower realized and lower unit edge; keep 67. Evidence:
`size200_m3c500_premium100_7w_queue.txt`, `exp_premium100_2026-10-24.json`.

Band-only size300 is also rejected: **+$1,195 / 19,109 / 6.25c / 6-of-7**
versus size200 **+$1,248 / 18,400 / 6.78c**. Keep the band-only arm at 200.
Evidence: `size300_m3c500_8090_7w_queue.txt`,
`exp_8090_size300_2026-10-24.json`.

Expanded target activity sample (43 files / 2,858 fills / 17,190 shares; four
new independent 24h windows) keeps 0.80-0.90 0-12h at **+13.5 to +15.0c**,
positive in every month; 0.90-0.95 is also positive in every month, while
48h+ is **-0.57c**. This supports the max12/min3 horizon. Target 10-20 share
fills are -0.83c, but that is target execution, not our size200 replay.
Evidence: `expanded_activity_2026-10-24.json`.

Seven-window fill-size aggregation (NO-only, settled 0.80-0.95): 50-100 shares
**+6.34c** (6,585 shares) and 100+ **+6.60c** (5,130), both better than the
5-10 bucket. The 10-14 bad window's negative large fills are regime variance,
not a full-sample capacity failure. Keep size200. Evidence:
`fill_size_7w_2026-10-24.json`.

Event-cluster bootstrap on the 43-file activity sample: 0.80-0.90 0-12h is
**+14.17c, CI [+13.34,+15.18], P(<=0)=0.000** on 627 shares; 12h+ is +4.70c
with CI **[-0.93,+9.59]**. The near-expiry target edge is real but is target
maker flow; our late-only queue still loses, so max12/min3 remains an
adaptation. Evidence: `activity_lead_ci_2026-10-24.json`.

A late-only (0-3h) satellite was also rejected: size5 **-2.20c**, size20
**-1.94c**, size100 **-5.34c** over seven windows, each only 3/7 positive.
The target's late-window edge does not transfer through our queue/fill model;
skipping the last three hours is the adaptation.

| same-window comparison | ours | target | ours / target |
|---|---:|---:|---:|
| **seven windows: ours 10-14..20 / target files 10-15..21** | +$1,568.91 / 39,540.7 sh / 3.97c | +$1,494.73 / 267,354.4 sh / 0.56c | **105.0% absolute** |
| six-window sensitivity: ours 10-15..20 / target files 10-16..21 | +$1,805.97 / 35,841.8 sh / 5.04c | +$1,268.27 / 227,188.5 sh / 0.56c | 142.4% absolute |

Target activity files are named by their **END** date: `2026-10-15_24h` covers
10-14 12Z..10-15 12Z. The correct same-seven comparison is therefore ours
10-14..20 vs target files 10-15..21, giving **+$1,569 vs +$1,495 (105.0%)**;
the +$1,789 figure was target's earlier 10-13..19 set. The seven-window lead is
only **+$74**, not a stable exceed. The candidate still misses the 4.0c 30-day
gate. Event concentration is acceptable (top event **6.75%** of total; top-5
**29.3%**).

`scripts/compare_target_windows.py` is the enforced alignment check (exit 2
on any missing date). Machine-readable outputs:
`target_alignment_7w_2026-10-23.json` and
`target_alignment_6w_2026-10-23.json`.
The 50/250/500 quote-cap panel is identical, so the capacity limit is the
stable/spread/price filters, not the quote-slot cap. Details:
`capacity_sweep_spread_2026-10-23.json`.

FIFO stress: 2x queue gives **29,347 shares / +$1,210 / 4.12c / 5-of-7**;
5x gives **16,518 / +$779 / 4.72c / 5-of-7**. The candidate survives 2x, but
the recent B half (10-18..20) is only **2.45c**; absolute P&L in that half is
**71.6%** of the target's same-period **+$536.06**. City concentration is
41/49 positive, top city 13.2%, top-5 52.5%; no city exclusion. Details:
`max12_spread4_size300_robustness.json`.

Quote cadence is noisy: 15/30/45/60/90s produce +$1,538/+$1,569/+$1,403/
+$1,682/+$1,367; the 60s peak has no plateau and is rejected as selection
noise. Keep the pre-registered 30s cadence.

Book-age sensitivity: requiring 120s freshness yields only **25,115 shares /
+$854 / 3.40c / 5-of-7**, versus 300s **39,540 / +$1,569 / 3.97c / 6-of-7**.
The 300s result is not an artifact of stale-book edge, and the live 300s gate
is retained.

Event-exposure sweep: cap300 is too tight (**3.58c**); cap500 and cap600 form
a plateau at **+$1,580 / 4.11c** and **+$1,565 / 4.02c** with maxevent exactly
$500/$599. Cap500 is a separate forward A/B (`h12s4j300c500_8095`), not a
replacement for the uncapped arm. Under 2x FIFO it still earns **4.01c** but
only **27,937 shares / +$1,121 / 5-of-7**.

The target's lower-band pair (NO 0.719 + YES 0.257 on LA 87°F) motivated a
0.70–0.95 + passive YES hedge test. It raises shares to **42,163** but edge
falls to **3.24c** and maxevent rises to **$1,048**; keep the 0.80 floor.

`--pair-at-cap` reaches **18% merge/buy** (7,949 merged shares) but only
**+$1,352 / 3.03c / 5-of-7**; target-style merge volume is not free alpha.
The target's latest 3h snapshot is in
`target_recent_3h_2026-10-23.json`: 939 buys / 4,975 shares / 29.1% merge-buy,
median 5 shares, 221 conditions, 79 events, still buying both YES and NO.

Two later capacity/model attempts were rejected. A separate 12-48h horizon arm
earned only **+$610 / 24,513 shares / 2.49c / 4-of-6** over six complete
windows (the 10-20 window was only 48.2% settled and is excluded). A six-model
Previous-Runs ensemble (ECMWF/GFS/ICON/GEM/Météo-France/UKMO) was also not
tradeable: on the 2,866 conditions with a matching book its paired Brier was
worse than the market by **+0.0269** (raw) or **+0.0148** (Gaussian sigma 1.0);
the 15c-disagreement taker subset was +1.50c on 767 bets, and a maker replay was
only **+0.41c** over 2,269 shares. See FINDINGS §324 and
`ensemble_*_2026-10-23.json`.

Deeper ladder5 and both nontoxic combinations were rejected: none beat the
ladder3/spread4/size300 arm, and the higher-volume nontoxic/no-stable run falls
to 3.09c and fails the survival gate. The 10-22 expiry cohort is still only
**26.6% resolved** (138/519); the **91.68% (4,278/4,666) figure is aggregate
coverage across all due cohorts**, not 10-22 coverage. The next live
full-horizon window therefore remains unscored; marks are not used.

Extending the same spread4/size300 arm to 24h raises six-window volume to
55,462 shares but collapses edge to **1.91c**; the 12h cutoff is the capacity
and adverse-selection boundary, not an arbitrary parameter.

The target-style YES hedge and the 0.75 lower bound both fail the same test:
hedge-yes adds volume but merge P&L is only $120 and edge falls to 3.69c;
the 0.75-0.80 tier adds events but edge falls to 3.12c. Neither replaces the
0.80 floor or the ladder3/spread4/size300 candidate.

Event concentration for max12 size100 is in
`max12_event_concentration.json`: 123 events, top event +$70.48 = 11.1% of
total realized (7.7% of positive-event sum), top-5 = 41.8%. This passes the
25% top-event gate but still needs forward monitoring.

City review is in `max12_city_concentration.json` and
`city_filter_review.json`: 43/47 cities positive, top city 15.7%, top-5 59.2%.
Moscow/Paris are positive in the target's six-month clean-NO sample, so the
local seven-day losses are not used to build an exclusion list. Mexico City is
negative in both target bands but only has two local events; watch only.

## 2026-10-24: first-leg sequence and weather-family capacity

`scripts/target_first_leg.py` decomposes 15 complete, well-covered 24h target
activity windows by first leg and pair-completion delay. Results:

- 7,978 resolved highest-temperature conditions; 329 unresolved excluded.
- Paired conditions: NO-first **0.43c** (270,409 shares), YES-first
  **0.83c** (177,209 shares). First-leg directional settlement edge is only
  **+1.54c / +1.37c**, so first-leg side is not an independent alpha.
- First-leg NO 0.80-0.90 / 0.90-0.95 remains positive at **+1.23c / +1.82c**;
  0.50-0.70 is flat and 0.95+ is negative.
- Fast pairing is not better: 0-15m **-0.28c**, 1-3h **-0.08c**, 6-12h
  **+1.30c**, 12h+ **+0.36c**. Do not add a 15-minute flatten rule.

Artifacts: `target_first_leg_15w_2026-10-24.txt/.json`. This line is closed;
no forward arm was added or changed.

The current-book capacity screen is in
`weather_family_capacity_2026-10-24T0416Z.json`. With NO 0.80-0.95,
spread <=4c and 3-12h to expiry, only highest has meaningful near-term
capacity (44 conditions); lowest has 1; precipitation, snow, typhoon and wind
have none. Non-highest families remain out of the current strategy, with
lowest only as a post-gate watchlist.

Target's closed single-leg lowest NO 0.80-0.95 sample is positive but short:
119 conditions, 3,899 shares, **+$455.17 / +11.67c**, 26/26 days and 9/9 cities
positive, top1 14.1%, top5 28.7%. It covers only 2026-09-25..10-22 and local
replays of the same rule were negative, so it remains a post-gate watchlist.
Evidence: `target_lowest_watchlist_2026-10-24.json`; FINDINGS §352.

Latest target snapshot (3.3h ending 2026-10-24T04:55Z): 1,386 activity rows,
1,025 BUY / 0 SELL, 272 MERGE, 29 CONVERSION, 60 REDEEM, 224 conditions, 83
events, median 5 shares. Highest 1,300 vs lowest 86; YES 0.05-0.70 437,
NO 0.80-0.95 135. The target still runs its paired YES+NO engine; this does not
change our NO-carry arms. Evidence: `target_recent_3h_2026-10-24.json`;
FINDINGS §354.

Live coverage check versus q200 (about 2h of overlapping intervals): of 79
target NO 0.80-0.95 buys, q200 quoted 17 at the same instant. 46 were inside
3-12h, but only 18 had current spread <=4c; 8 met both and q200 quoted 5.
Most misses are 12h+ (33) or spread>4c (26), both deliberately outside the NO
carry. Do not relax those gates to chase target coverage. Evidence:
`target_coverage_q200_2026-10-24.json`; FINDINGS §355.
