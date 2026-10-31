# Post-Hoc Exploration Log

- **Study:** target event-level logic, 2026-11-01.
- **Status:** post-hoc, not preregistered, not proof.
- **Parent pilot:** `../backtest/PREREG.json` and
  `../backtest/RESULTS.md`.
- **Production decision:** **NO-GO**.

This log archives exploratory analyses performed after the preregistered
event-range pair-assembly pilot. It records what was tried, what the frozen tape
showed, and why none of these results is yet a validated strategy. The
preregistered pilot is unchanged and remains the controlling result.

## Frozen reference: original pilot

The original pilot used a frozen decision time, a contiguous five-bucket range,
passive two-sided quotes, a pair cap, and settlement of the residual. It must
not be retroactively reclassified based on the post-hoc slices below.

| metric | value |
|---|---:|
| eligible events | 41 |
| accepted fills | 1,895 |
| buy cost | $3,635.13 |
| pair completion | 79.0% |
| merge lock | +$136.29 |
| residual P&L | -$140.81 |
| **net P&L** | **-$4.52** |
| unit edge | -0.057c/share |
| event-bootstrap 95% CI | [-$53.34, +$45.67] |
| winner in selected range | 41/41 |

The pilot failed its preregistered net-P&L continuation rule. Its verdict is
**STOP / INCONCLUSIVE**, not profitable. The exploratory results below do not
replace this result.

## E1. Complement NO basket

**Status: post-hoc, not preregistered, not proof.**

### Construction

Select the same five-bucket range and buy NO on every remaining bucket in the
event. If at least one complement bucket can lose, the worst-case basket payout
is `(number_of_complement_buckets - 1)` per share. The script reports the mean
of this guaranteed payout minus the sum of complement NO asks as
`guaranteed_edge`. Total P&L also credits the additional complement-NO payout
when the eventual winner falls inside the selected five-bucket range.

### Observed result

- Events with complete complement books: **9**.
- Winner in the selected range: **9/9**.
- Mean guaranteed edge: **-0.9767**.
- Total P&L: **+$0.92**, but this is outcome-dependent.

### Interpretation

The basket was not a guaranteed arbitrage: its mean worst-case edge was
negative by almost one dollar per share. The small positive P&L came from the
realized outcome in all nine events, not from a positive guaranteed basket.
This is too few events and too outcome-dependent to support a strategy.

## E2. Conditional complete-set

**Status: post-hoc, not preregistered, not proof.**

### Construction

After a simulated first-leg fill, require an immediately executable opposite
ask such that the pair cost is at most 1 minus the minimum edge. This avoids
holding an unpaired residual if the completion cannot be made economically.

### Observed result

- **0 pairs / 0 events with fills.**

### Interpretation

No qualifying pair was executable in the observed tape under this strict
condition. The probe therefore provides no P&L evidence. It does indicate that
an immediate complete-set policy was not available in this sample, but the
absence of pairs is not evidence that the policy would be unprofitable in other
states or with a different execution model.

## E3. Edge/middle split of the pilot range

**Status: post-hoc, not preregistered, not proof.**

### Construction

Reuse the frozen pilot simulator, but select only a post-hoc subset of positions
within each already-selected five-bucket range. Position 0 is the bottom edge
and position 4 is the top edge. This is a decomposition of the same 41 events,
not a new independent experiment.

| slice | positions | fills | merge lock | residual P&L | net P&L | unit edge | event-bootstrap 95% CI |
|---|---|---:|---:|---:|---:|---:|---:|
| edges | {0,4} | 475 | +$22.85 | -$12.00 | **+$10.86** | +0.523c | [-$5.69, +$28.29] |
| middle3 | {1,2,3} | 1,423 | +$111.28 | -$131.17 | **-$19.90** | -0.339c | [-$65.65, +$28.10] |
| top edge | {4} | 261 | +$13.81 | -$0.90 | **+$12.92** | +1.176c | **[+$3.04, +$27.45]** |
| bottom edge | {0} | 214 | +$9.04 | -$11.10 | **-$2.06** | -0.211c | [-$13.80, +$7.34] |

### Interpretation

- The `edges {0,4}` result is positive but its confidence interval crosses
  zero.
- The `middle3` result is negative.
- The `top edge {4}` result has a confidence interval above zero, but it is a
  post-hoc slice of only 41 events and is highly concentrated: the top five
  events account for approximately **88.4%** of its net P&L.
- The bottom edge alone is slightly negative.
- `winner_in_range` is not a meaningful validation metric for these subsets,
  because a single position does not cover the complete five-bucket range.

The top-edge-only pair-assembly slice is the strongest exploratory signal, but
it is not an independently validated strategy. It has not been tested on a
holdout, with conversion, or with queue/fee/arrival stress.

## E4. Top-edge NO carry

**Status: post-hoc, not preregistered, not proof.**

### Construction

Select the top bucket of the same five-bucket range and buy only that bucket's
NO, holding it to settlement. This is a simpler carry probe, not a pair-assembly
strategy.

### Observed result

- Events: **41**.
- NO wins: **40/41**.
- Buy cost: **$198.725**.
- Net P&L: **+$1.275**.
- Unit edge: **+0.622c/share**.
- Event-bootstrap 95% CI: **[-$9.235, +$7.525]**.
- Average NO ask: **0.969**; median: **0.985**.
- Per-share fee stress: 0.1c -> **+$1.07**; 0.5c -> **+$0.25**;
  1c -> **-$0.775**.
- By date: 2026-10-15 **+$0.695**, 2026-10-23 **-$1.605**,
  2026-10-24 **+$2.185**.

### Interpretation

The result is small relative to uncertainty, has a confidence interval that
crosses zero, and becomes negative under a 1c per-share fee stress. A single
losing event can erase many small wins. This is not a robust carry strategy and
must not be treated as a viable replacement for the failed pilot.

## Cross-exploration assessment

All four explorations are **post-hoc, not preregistered, and not proof**. They
share the same small 41-event universe, and the edge/middle and top-edge results
were selected after inspecting that universe. They do not establish:

- a durable out-of-sample edge;
- conversion-aware inventory value;
- queue position or fill probability under adverse selection;
- arrival proof or account-confirmed execution;
- fee-robust profitability; or
- suitability for live trading.

The complement basket is not a guaranteed arbitrage in the observed sample.
The conditional complete-set probe produced no executable pairs. The top-edge
pair-assembly slice is the most promising exploratory lead, but its concentration
and post-hoc selection prevent promotion. The top-edge NO carry is too small and
fee-fragile to stand alone.

## Required validation before any promotion

1. Freeze the top-edge rule without further tuning on the same 41 events.
2. Evaluate it on an independent date/city holdout or leave-one-date-out
   partitions.
3. Add conversion-aware inventory accounting where the chain data can support
   it; otherwise record the blocker explicitly.
4. Add realistic fees, queue/adverse-selection assumptions, and arrival proof.
5. Compare the full range, edge subsets, top-edge-only, and NO-carry variants
   under the same frozen protocol.
6. Require positive net P&L, a positive event-bootstrap confidence lower bound,
   low event concentration, multiple positive regimes, and fee robustness
   before considering a forward paper pilot.

Until then, the production decision remains **NO-GO**.

## Provenance

The four scripts were copied verbatim from `/tmp` into
`../explorations/scripts/` on 2026-11-01. Their byte counts and SHA-256 hashes
are recorded in `../explorations/EXPLORATION_MANIFEST.tsv`. No production
scripts, v4 state, existing archive manifests, or prior evidence were modified
by this archive.

---

## E5. Execution-gate correction (2026-11-01)

**Status: audit correction. The earlier exploratory values are preserved but
superseded for inference.**

A final code audit found that `simulate_event` did not enforce the frozen
24-hour entry cutoff, and the pilot runner hardcoded a 300-second book age
instead of the preregistered 3,600 seconds. Both defects were fixed with
regression tests.

### Corrected pilot and edge split

| run | fills | net P&L | 95% CI | top-5 share |
|---|---:|---:|---:|---:|
| original archived pilot (no gate, 300s) | 1,895 | -$4.52 | [-$53.34, +$45.67] | n/a |
| intermediate gate-only fix (24h, 300s) | 540 | +$17.37 | [-$30.38, +$65.19] | 176.4% |
| prereg-consistent pilot (24h, 3600s) | 572 | **+$4.84** | **[-$40.87, +$52.44]** | 641.3% |
| top edge (24h, 3600s) | 94 | +$5.42 | [-$1.77, +$16.61] | 135.3% |
| edges {0,4} (24h, 3600s) | 158 | +$5.73 | [-$2.82, +$17.67] | 133.1% |
| middle3 (24h, 3600s) | 414 | -$0.89 | [-$45.62, +$42.93] | n/a |
| bottom edge (24h, 3600s) | 64 | +$0.31 | [-$2.91, +$3.59] | 736.4% |
| top-edge NO carry | 41 | +$1.275 | [-$9.235, +$7.525] | 196.1% |

The corrected top-edge result is **+$5.42**, not the earlier **+$12.92**. Its
confidence interval crosses zero and its top-five concentration is above 100%
of net P&L.

### Full-5 fee and fill stress on the corrected pilot

| stress | net P&L | 95% CI |
|---|---:|---:|
| base | +$4.84 | [-$40.87, +$52.44] |
| 0.5c fee | -$2.16 | [-$47.33, +$43.66] |
| 1c fee | -$26.92 | [-$74.95, +$21.40] |
| 50% print fill | -$2.49 | [-$47.79, +$41.49] |

The corrected full-5 result does not survive 0.5c fees or 50% print fills.
The post-hoc candidate family remains **not validated**.

### Post-study and replication outcomes

- 2026-10-25 primary holdout: top-edge **+$0.55**, CI
  **[-$12.93, +$14.53]**, 71 fills, top-5 share **1361.1%**, 1c fee
  **-$0.23**; verdict **INCONCLUSIVE**.
- 2026-10-16–22 replication: top-edge **+$0.97**, CI
  **[-$19.80, +$22.25]**, 0.5c fee **-$2.38**, 3/7 positive dates; verdict
  **REPLICATION_INCONCLUSIVE**.
- Full-5 control on 10/25: **+$28.68**, CI **[-$15.17, +$73.02]**; 0.5c fee
  **+$13.64**, 1c fee **+$5.17**, 50% fill **+$22.64**.
- Full-5 control on replication: **+$10.71**, CI **[-$84.11, +$105.40]**;
  0.5c fee **+$6.53**, 1c fee **-$43.80**, 50% fill **+$16.81**.

No variant clears the confidence and robustness gates. The full-5 control is
the strongest remaining research lead, but it is not a validated strategy and
must not be promoted from these samples.
