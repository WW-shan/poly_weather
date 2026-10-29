# Settlement-realized drawdown correction (2026-10-29)

## Why this report exists

The earlier `maxDD` headlines were mark-to-market drawdowns.  They are not
cash losses for a strategy that holds residual legs to final settlement.  The
old `drawdown_attribution.py` also read only `settle_log`; these replay
payloads settle their residual legs in a final pass, so `settle_log` is empty
and the "realized" drawdown was incorrectly reported as zero.

This report uses **only settled/merged cash P&L**:

- a position is booked only when the winner is a definite one-hot 0/1 result;
- the Gamma `closedTime` must be at or before the replay cutoff;
- missing or future winners go to `unresolved_cost` and are never treated as
  wins, zeros, or losses;
- open-position marks are ignored;
- cashflows sharing one timestamp are netted before the curve is updated;
- fills are grouped by cycle, with completion before maker, and merges occur
  at the same cycle boundary as the replay.

Script: `scripts/realized_drawdown.py`.

## Results

`realized maxDD` is the peak-to-trough fall of cumulative realized P&L.  It is
not the same as falling below starting capital.  A completed merge is also
realized cash, not a mark; `settlement-only maxDD` removes those merge cash
events.  The risk headline below is the **worst independently funded window**,
not a curve that stitches windows together after the fact.

| profile | windows | realized P&L | merge | settle | settled wins / losses | gross losing settlements | negative windows |
|---|---:|---:|---:|---:|---:|---:|---:|
| low-only s250, 5K, 2x | 9 | +$1,379.30 | +$23.99 | +$1,355.31 | 60 / 10 | -$663.57 | 0 / 9 |
| low-only s250, 5K, 4x | 9 | +$1,225.95 | +$18.20 | +$1,207.75 | 47 / 6 | -$288.66 | 0 / 9 |
| combined b250, 5K, 2x | 9 | +$1,597.05 | +$45.65 | +$1,551.40 | 278 / 40 | -$1,761.41 | 2 / 9 |
| combined b250, 5K, 4x | 9 | +$1,250.69 | +$28.08 | +$1,222.61 | 196 / 20 | -$1,166.40 | 1 / 9 |
| 1K q25/low20, all-eight, 2x | 8 | +$462.05 | +$29.04 | +$433.01 | 245 / 36 | -$356.81 | 1 / 8 |
| 1K q25/low20, clean-six, 2x | 6 | +$385.04 | +$23.83 | +$361.21 | 194 / 28 | -$280.62 | 1 / 6 |
| 1K q25/low20, OOS b22+b23, 2x | 2 | +$77.01 | +$5.21 | +$71.80 | 51 / 8 | -$76.19 | 0 / 2 |
| 1K q25/low20, OOS b22+b23, 4x | 2 | +$53.36 | +$1.96 | +$51.40 | 36 / 3 | -$49.71 | 1 / 2 |

| profile | worst-window realized maxDD | worst-window settlement-only maxDD | worst-window loss vs start (all cash) | worst-window loss vs start (settlement-only) | stitched-path maxDD (diagnostic) |
|---|---:|---:|---:|---:|---:|
| low-only s250, 5K, 2x | **$200.00 (4.00%)** | $200.00 | $99.39 (1.99%) | $99.39 | $200.00 |
| low-only s250, 5K, 4x | **$116.47 (2.33%)** | $116.47 | $27.95 (0.56%) | $31.08 | $116.47 |
| combined b250, 5K, 2x | **$299.00 (5.98%)** | $299.00 | $296.95 (5.94%) | $299.00 | $256.05 |
| combined b250, 5K, 4x | **$247.95 (4.96%)** | $247.95 | $247.03 (4.94%) | $247.95 | $271.99 |
| 1K q25/low20, all-eight, 2x | **$57.20 (5.72%)** | $57.20 | $45.45 (4.55%) | $47.45 | $86.41 |
| 1K q25/low20, clean-six, 2x | **$57.20 (5.72%)** | $57.20 | $45.45 (4.55%) | $47.45 | $86.53 |
| 1K q25/low20, OOS b22+b23, 2x | **$35.92 (3.59%)** | $35.92 | $27.60 (2.76%) | $32.69 | $51.84 |
| 1K q25/low20, OOS b22+b23, 4x | **$32.91 (3.29%)** | $32.91 | $26.31 (2.63%) | $28.27 | $32.91 |

The low-only sample contains **10 losing settled markets**; the combined 2x
sample contains **40** and the combined 4x sample contains **20**.  A losing
market reduces realized P&L by its full residual cost when its NO side loses.
For example, the largest low-only settlement loss is `-$200.00`, not zero and
not ignored.

The 1K clean-six headline is **$57.20 / 5.72%** in its worst single window.
That window also went **$45.45** below its starting cash before finishing at
`-$25.50`; it is not a no-loss profile.  The previous **8.65%** figure was the
stitched event path and is withdrawn as a risk headline.  OOS 2x is
**$35.92 / 3.59%** worst-window; OOS 4x is **$32.91 / 3.29%** and has one
negative window.  The combined 5K 2x profile is **$299.00 / 5.98%**, not the lower stitched
`$256.05`; combined 4x is **$247.95 / 4.96%** (stitched `$271.99`).  The
low-only profile's worst window is
**$200.00 / 4.00%** and its within-window loss vs start is **$99.39**; it is
lower-risk in this sample, not risk-free.

## Verification

- All 9 low-only 2x/4x payloads, the combined 2x/4x tickfix sets, and the 1K
  sets reproduce `realized_total`, `merge_pnl`, `settle_pnl`,
  `unresolved_cost`, and settlement coverage from their payload summaries.
  The combined corrected outputs are
  `realized_drawdown_combined_2x_tickfix_2026-10-29.json` and
  `realized_drawdown_combined_4x_tickfix_2026-10-29.json`.
- The four new extreme fields in `aggregate_results` are computed directly
  from per-window results; a regression test proves a stitched drawdown cannot
  hide a worse independent window.
- `audit_all_core.json` covers the core payloads **30/30, 0 errors**; the b24
  supplemental payloads are **2/2, 0 errors**, and the previously missing
  combined b24 4x payload is now **1/1, 0 errors**
  (`audit_b24_combined_4x.json`).
- Fresh Gamma/cache/time/replay cross-check: **8,416 conditions, 0 errors**.
  The 8,408-condition frozen set plus four b23 supplement conditions and four
  b24 fill conditions all have definite winners and agree across Gamma,
  `settled_cache.json`, `resolution_times.json`, and replay settlement.
- All nine low-only windows have settlement coverage **1.0** and
  `unresolved_cost = $0`.

## What remains true and what changes

- The mark-to-market drawdown is still a valid **liquidity/mark path** and is
  relevant if positions could be liquidated or cannot be held.
- For an unlevered hold-to-settlement book, the realized settlement drawdown
  above is the primary cash-risk number.  It includes losing settlements; it
  does not silently count only winners.
- The forward `carry_gate.py` now uses the same realized-cash principle for
  its formal `cashDD`: only booked merge/settle/flatten events, starting from
  zero.  Its `maxdd_mark` remains a diagnostic and cannot change PASS/FAIL.
- Settlement timestamping uses Gamma `closedTime`; actual wallet payout can
  lag.  The final P&L is unaffected, but the intraday timing of a realized
  curve is an approximation.
- The nine-window aggregate is a P&L event path sorted by resolution time,
  not a single continuous account ledger.  It can be either larger or smaller
  than the worst real window (here combined 5K is smaller), so it is only a
  diagnostic.  Continuous capital/overlap still requires a separate carry test.

Status: **accounting correction only; no strategy parameter changed; still
NO-GO for real money.**
