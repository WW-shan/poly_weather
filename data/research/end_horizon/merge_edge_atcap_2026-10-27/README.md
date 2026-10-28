# Merge/edge and at-cap evidence (2026-10-27)

This directory tests one narrow change to the running s250 combined arm:
when the low sleeve already holds one leg and the opposite leg is being
completed, raise **only that completing bid** to the highest post-only price
that still locks the requested edge.  It does not add a price filter, a taker
order, or a new market family.

The engine branch is `quote_engine.py` `pair_complete_at_cap`; the replay and
paper entry points are `combined_historical_replay.py` and
`combined_shadow.py`.  The live/preview profile is `b250_atcap3c`.

## Inputs and controls

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Frozen settlement: `data/research/_frozen/resolution_20261026T2042Z/`
- Final settlement cutoff: `2026-10-26T20:42:00Z`
- Windows: clean-six `b15,b16,b18,b19,b20,b21`; each is half-open
  `[12:00Z, next 12:00Z)`.
- Same flags for every payload: frozen
  `tape_20261025T1850Z/pyes_ledger.jsonl`, `--gate --settle-during
  --paper-arrival-filter --sweep-dedup --mid-hist-mode cycle`.
- Baseline is the already-audited s250 replay under
  `data/research/end_horizon/clean6_final_2026-10-27/raw/`.
- The only changed low-sleeve keys are:
  `pair_complete_at_cap=true` and `pair_complete_min_edge=0.03` (2c and 1c
  sensitivity are also archived).

**Input-mode caveat:** the main at-cap baseline and the s150/s250/s300 dose
controls are cycle-mode.  The low90, yes24, narrow-YES and broad-YES
variants in this directory were produced with `--mid-hist-mode book`; their
numbers are historical and are not a clean A/B against the cycle baseline.
Use the cycle reruns under `yes24_oos_2026-10-28/cycle/` and
`target_yes_band_2026-10-28/cycle/` for current comparisons.

## Headline results

All values are USD unless marked shares.  `merge/buy` is merged shares divided
by all bought shares; `merge P&L share` is merge P&L divided by total P&L.

| s250 clean-six | fills | buy shares | merged shares | merge/buy | merge P&L | settle P&L | total |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline | 585 | 16,630.66 | 531.15 | 3.19% | +18.61 | +981.93 | +1,000.53 |
| at-cap 3c | 662 | 19,251.68 | 926.60 | 4.81% | +37.74 | +1,321.92 | +1,359.66 |
| at-cap 2c | 667 | 19,345.92 | 1,027.28 | 5.31% | +39.25 | +1,303.16 | +1,342.41 |

The 3c variant adds **+$359.13**, positive in **6/6** windows.  The paired
window increments are `[+12.15, +47.29, +163.92, +44.44, +83.51, +7.82]`,
mean `+59.85`, sd `57.91`, descriptive t `2.53`, 95% t-CI
`[-$0.92, +$120.63]`.  The interval still crosses zero; this is suggestive,
not statistically established.

The 2c variant adds **+$341.88** and is also 6/6 positive, but it does not
beat 3c on total P&L.  The 1c b15 pilot is identical to 2c because the tick
floor binds.

## Mechanism check

This is **not** a pure merge-alpha result.  Relative to baseline, the 3c
variant changes:

- low YES shares: `14.50 -> 378.03`
- low NO shares: `7,051.60 -> 9,288.14`
- q YES shares: `604.62 -> 636.54`
- q NO shares: `8,959.95 -> 8,948.97`

The completion bid gets more YES fills, and the low-NO quote engine also gets
more capacity.  Merge P&L is still only **2.78%** of total P&L (baseline
1.86%).  Do not relabel the strategy as merge-dominant.

## Controls and robustness

| control | baseline | at-cap 3c | increment |
|---|---:|---:|---:|
| s250, 4x FIFO | +882.58 | +1,052.34 | +169.76 (5/6 positive) |
| s150, 2x FIFO | +955.53 | +1,334.85 | +379.31 (6/6 positive) |
| s300, 2x FIFO | +994.38 | +1,338.30 | +343.92 (5/6 positive) |
| $1,000, 2x FIFO | +336.86 | +385.04 | +48.18 (5/6 positive) |
| $1,000, 4x FIFO | +237.90 | +265.88 | +27.98 (4/6 positive) |
| b14 (low coverage) | +167.07 | +167.63 | +0.56 |
| b17 (low coverage) | +182.26 | +227.78 | +45.52 |

The s300 control shows the effect is not merely “more low size”: s250 at-cap
still has higher total P&L than s300 at-cap.  The 4x stress remains positive
but weaker; b20 is the only negative 4x window (about -$9).

The s150 dose control is also positive in 6/6 windows (mean increment +$63.22,
t 2.74, t-CI `[+$4.01, +$122.43]`).  This is the strongest small-size
signal, but s250 remains the higher absolute-P&L candidate.  At-cap is a
capacity/completion effect, not a pathology of one low-size setting.

The $1,000 4x FIFO stress is only **+$27.98** and 4/6 positive; its t-CI
`[-$4.42, +$13.75]` crosses zero.  At-cap is therefore not a guaranteed
capacity effect under every pessimistic queue assumption.  The s250 4x
result (+$169.76, 5/6) is the relevant larger-cap stress, and it remains
weaker than the 2x result.

The b15 pilot also rules out the tempting pivot:

| b15 pilot | total |
|---|---:|
| baseline | +351.03 |
| no pair completion | +351.03 |
| at-cap 3c | +363.18 |
| pair-only 3c | +308.91 |
| pair-init, cheap YES floor 0.0 | +262.24 |

Stopping the NO quote and only chasing completion is negative.  The useful
combination is keeping the existing NO quote engine and improving completion
execution.  The pair-init pilot (allow the low sleeve to start cheap YES
quotes below 0.80) filled 223 prints, but only 127.52 merged shares and
$262.24 total, versus 205.61 merged shares and $363.18 for at-cap.  It added
unmatched cheap YES, not pair lock.

## Low90 merge-heavy control (rejected)

The next single-variable test extended only `low_max_leg` from 0.85 to 0.90,
with and without at-cap completion.  The low90 variants were rejected: they
bought more low-NO inventory, but did not convert it into enough merged
shares, had lower unit edge, and made the b20 tail worse.

| clean-six, 2x FIFO | fills | buy shares | merged shares | merge/buy | merge P&L | settle P&L | total | edge | total-positive windows | max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | 662 | 19,251.68 | 926.60 | 4.81% | +$37.74 | +$1,321.92 | +$1,359.66 | 7.063c | 5/6 | $1,128.10 |
| low90 baseline | 674 | 22,513.89 | 586.70 | 2.61% | +$21.72 | +$1,141.64 | +$1,163.36 | 5.167c | 5/6 | $1,115.83 |
| low90 at-cap 3c | 835 | 28,108.69 | 1,253.98 | 4.46% | +$54.38 | +$1,496.23 | +$1,550.61 | 5.517c | 5/6 | $1,285.53 |

The low90 at-cap increment over low90 baseline is +$387.24, but its paired
window values are `[+81.82, +102.14, +192.46, +77.73, -120.52, +53.60]`
(mean +$64.54, t 1.54, 95% t-CI `[-$43.12, +$172.20]`), so it is not
statistically established.  Against low85 at-cap the increment is +$190.95,
but the window values are `[+227.05, +47.60, +184.60, +70.59, -457.71,
+118.81]` (t 0.31, 95% t-CI `[-$229.66, +$293.31]`).  The b20 loss is not a
small outlier: low90 at-cap is -$69.93 at 2x and -$120.57 at 4x, while low85
at-cap is +$387.78 and +$178.04 in the same window.

Mechanically, low90 at-cap increases low NO from 9,288.14 to **18,704.93
shares** while low YES rises only from 378.03 to 833.16 and merged shares rise
from 926.60 to 1,253.98.  It buys more naked NO, not more pair lock.  The b20
negative event P&L is concentrated in Miami (-$272.01) and Karachi
(-$263.88).  This is correlated event risk, not a queue artefact.

The 4x FIFO stress confirms the same ordering:

| clean-six, 4x FIFO | fills | buy shares | merged shares | merge/buy | total | edge |
|---|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | 385 | 13,431.81 | 551.33 | 4.10% | +$1,052.34 | 7.835c |
| low90 at-cap 3c | 510 | 19,769.12 | 738.16 | 3.73% | +$1,283.14 | 6.491c |

More merge is therefore only risk-reducing when the added pairs are actually
completed at a favourable cost.  Forcing merge volume by paying up raises
naked-leg exposure, lowers edge, and can worsen the tail.  The target's
24.37% merged/buy ratio is not transferable by volume alone; its own
clean-six residual is -$61.70.

## Target decomposition

`target/target_clean6.json` and `target/target_8w.json` now expose pair lock,
residual and merged shares directly:

| target scope | total | pair lock | residual | merged/buy |
|---|---:|---:|---:|---:|
| clean-six | +925.20 | +986.90 | -61.70 | 24.37% |
| eight-window | +1,296.49 | +1,304.99 | -8.50 | 24.37% |

The target is clearly merge/pair-lock dominant, but its residual is negative
in the clean-six and its activity accounting is not a full wallet equity
curve.  Pair lock is not the same thing as risk-free arbitrage.

## YES sleeve / more-merge controls (2026-10-28)

The optional YES sleeve was tested as a separate hypothesis: small 5-share
cheap-YES initiation, 24-48h, with post-only NO completion.  All payloads use
the frozen `pyes_ledger.jsonl`; the earlier yes24 payloads were regenerated
because their `effective_config` lacked the YES sleeve block.

| clean-six, 2x | total | merge P&L | merged | edge | maxDD |
|---|---:|---:|---:|---:|---:|
| low85 at-cap 3c | +$1,359.66 | +$37.74 | 926.60 | 7.063c | $1,128.10 |
| yes24 0.10-0.20 | +$1,414.87 | +$41.18 | 979.88 | 7.250c | $1,003.36 |
| narrow yes + at-cap 2c | +$1,420.70 | +$42.38 | 1,035.13 | 7.242c | $1,003.36 |
| broad yes 0.10-0.50 + at-cap 2c | +$1,386.61 | +$62.77 | 1,440.03 | 6.438c | $945.41 |

The 4x FIFO controls:

| clean-six, 4x | total | merge P&L | merged | edge | maxDD |
|---|---:|---:|---:|---:|---:|
| yes24 0.10-0.20 | +$1,061.17 | +$24.47 | 585.00 | 7.905c | $689.02 |
| broad yes 0.10-0.50 | +$1,055.39 | +$37.62 | 864.59 | 7.177c | $653.48 |

The broad variant is a **risk-first trade**, not a proven upgrade: total is
lower, but maxDD is 5-6% lower in both queue stresses.  It also increases
unpaired YES from 409 to 1,272 shares and same-cycle stale naked NO from
about 3.4 to about 334 shares.  The b15 gain is concentrated in 0.30-0.50
residual YES wins, not pair lock.  See `variant_summary.json` and
`raw/yes_broad_atcap2c/pair_attribution.txt`.

External references checked for this decision:

- Polymarket, *Manage Positions* and *Market Making*: merge is a 1:1 complete
  set conversion; inventory must be tracked and stale quotes cancelled.
- arXiv:2607.17991: optimal prediction-market quotes control terminal
  settlement risk and inventory, reducing VaR/ES at a small expected-profit
  cost.
- arXiv:2608.00666: payoff no-arbitrage is not automatically executable;
  conversion paths and capital recycling matter.
- arXiv:2610.13593: Polymarket weather favorite/longshot bias is
  horizon-dependent; taker Buy-NO results are not maker-executable evidence.
- arXiv:2610.26789 and arXiv:2609.12878: thin-book adverse selection and
  longshot demand make unconditional inventory accumulation unsafe.

## Audit

`audit/audit_all.json` is an independent replay accounting audit over all 57
archived payloads.  It rebuilds fills, buy cost/shares, merges, settlement,
marks, quote-book causality, tick causality and event-cap usage.  Result:
**57/57 OK, 0 errors**.  See `audit/audit_all.log` for the line-by-line
status.

The s150 dose control adds 12 more audited payloads (`audit/audit_s150.json`,
12/12 OK) and the $1K 4x control adds another 12
(`audit/audit_cap1000_q4.json`, 12/12 OK).  The low90 2x/4x controls add 18
more (`audit/audit_low90.json`, `audit/audit_low90_4x.json`) and the q-at-cap
pilots add 4 (`audit/audit_q_pilots.json`); the pair-init pilot adds 1
(`audit/audit_pairinit.json`).  Total **104/104 payloads, 0 errors** for the
original evidence.  The yes24 rerun adds 12 (`audit/audit_yes24.json`), and
the narrow/broad/4x and pilot payloads add 23
(`audit/audit_merge_variants.json`).  The current total is **139/139
payloads, 0 errors**.

The live/preview layer is checked separately in `parity/`:

- `b250_atcap3c_quote_plan.json` and
  `paper_live_parity_2026-10-27T1540Z.json`: quote-plan row/kept parity
  exact (4/4 at the 15:40 snapshot; 6/6 in an earlier live check,
  0 missing/extra), `paper_config_ok=true`, budget/event caps OK;
- `live_gate_2026-10-27T1526Z.json`: only the 120h forward gate and the
  project-level conclusion remain red; no live fill exists yet.

## Reproduction

The archived payloads are the exact JSON outputs.  A representative replay
for one window is:

```text
python3 scripts/combined_historical_replay.py \
  --start 2026-10-15T12:00:00Z --end 2026-10-16T12:00:00Z \
  --books-file data/research/_frozen/tape_20261025T1850Z/books.jsonl \
  --gt-file data/research/_frozen/tape_20261025T1850Z/gt.jsonl \
  --trades-file data/research/_frozen/tape_20261025T1850Z/trades.jsonl \
  --universe-file data/research/_frozen/tape_20261025T1850Z/universe.json \
  --universe-hist-file data/research/_frozen/tape_20261025T1850Z/universe_hist.jsonl \
  --universe-old-file data/research/_frozen/tape_20261025T1850Z/universe_old.json \
  --pyes-file data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl \
  --settle-cutoff 2026-10-26T20:42:00Z \
  --resolution-times data/research/_frozen/resolution_20261026T2042Z/resolution_times.json \
  --settled-file data/research/_frozen/resolution_20261026T2042Z/settled_cache.json \
  --gate --settle-during --paper-arrival-filter --sweep-dedup \
  --mid-hist-mode cycle \
  --q-base-size 200 --q-fav-size 200 --q-fav-size-min 0.80 \
  --q-premium-size 67 --q-premium-size-min 0.90 \
  --q-tail-size 5 --q-tail-size-min 0.92 \
  --q-min-leg 0.80 --q-max-leg 0.95 --q-min-hours 3 --q-max-hours 12 \
  --low-size 250 --low-min-edge 0.03 --low-min-leg 0.80 \
  --low-max-leg 0.85 --low-min-hours 24 --low-max-hours 48 \
  --sleeve-priority low-q --queue-mult 2.0 \
  --low-pair-at-cap --low-pair-min-edge 0.03 \
  --out /tmp/b15_atcap3c.json
```

Then run the independent audit with the same frozen inputs and
`--json-out`.  The exact source/config hashes are in each payload; do not mix
the pre-final 72h payloads with this directory.

## Decision

Keep `b250_atcap3c` as the **main independent forward paper arm**, not as a
replacement for s250 and not as a live-money profile.  The low90 extension is
rejected and must not be registered as another live profile.  The broad YES
variant is a separate risk-first research candidate only; it is not registered
as a live/profile.  The surviving main arm still needs:

1. fresh paper state with the v2 fingerprint (including the pair flags);
2. a first-quote timestamp and 72h/120h forward gates;
3. quote-plan and fill-level paper/live parity;
4. settlement coverage and live fill evidence.

Until those pass, the project remains **NO-GO for real money**.  The
historically supported conclusion is only that at-cap completion is a
promising incremental execution improvement, not that the target's merge
strategy has been replicated.
