# Target activity regime: sells were abandoned (2026-10-28)

## Question

The public target description says it “takes profit as prices move.”  Does
the target actually use systematic SELL exits that our buy/merge/settlement
engine is missing?

## Method

- Read all `data/activity_windows/*.jsonl` activity files (79 files).
- Count `TRADE BUY`, `TRADE SELL`, `MERGE`, `CONVERSION` and `REDEEM` by
  month.
- For conditions appearing in the activity sample, join the target's
  `data/target_closed.jsonl` realized P&L by `conditionId`.  This is
  descriptive: selected conditions and incomplete windows prevent a causal
  sell-vs-buy comparison.
- Split at the observed regime change on **2026-08-05**.

Machine-readable result: `summary.json`.

## Result

Monthly trade activity:

| month | TRADE | BUY | SELL | MERGE | CONVERSION | REDEEM |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 3,603 | 2,169 | 1,434 | 0 | 0 | 4 |
| 2026-06 | 5,937 | 3,154 | 2,783 | 0 | 0 | 6 |
| 2026-07 | 47,220 | 25,126 | 22,094 | 93 | 404 | 2,226 |
| 2026-08 | 85,770 | 82,856 | 2,914 | 14,263 | 3,144 | 2,538 |
| 2026-09 | 112,257 | 112,257 | **0** | 25,482 | 6,120 | 4,433 |
| 2026-10 | 174,711 | 174,711 | **0** | 43,693 | 10,217 | 3,259 |

After **2026-08-05**, 44 full 24h windows and 55 activity files contain
**366,673 BUY trades and 0 SELL trades**.  The current target is not a
sell-to-take-profit engine; it buys and uses MERGE/CONVERSION/REDEEM.

Conditions in the sampled activity that ever had a SELL:

- 4,068 conditions, **+$13,849.31** realized P&L;
- 171,191 sold shares / $91,231.71 sell notional;
- 19,823 buy-only conditions, **+$73,126.32** realized P&L.

This does not support the hypothesis that early sells were a superior,
missing alpha source.  It also does not prove the opposite causally, because
the samples and conditions are selected.

## Decision

**Do not add a systematic sell-exit sleeve.**  The target itself stopped
selling on 2026-08-05 and remained profitable in the buy/merge regime.  Our
current buy/merge/settlement engine already matches the current target's
trade direction; the remaining difference is completion quality, pair cost
and residual selection, not a missing sell button.
