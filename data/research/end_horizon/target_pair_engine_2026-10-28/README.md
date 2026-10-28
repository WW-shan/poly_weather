# Target-like pair engine diagnostic (2026-10-28)

## Question

Can a separate target-like pair engine beat the current low85 at-cap 3c
arm on the same frozen tape?  The target address earns a large part of its
long-run P&L from pair lock, so this test isolates that structure instead of
adding more completion to the existing NO-carry sleeve.

This is a diagnostic, not a paper/live arm.  No state, profile, watchdog, or
real order was touched.

## Setup

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Frozen settlement: `data/research/_frozen/resolution_20261026T2042Z/`
- Settlement cutoff: `2026-10-26T20:42:00Z`
- Clean-six: b15, b16, b18, b19, b20, b21; half-open `[12:00Z, next 12:00Z)`.
- OOS: b22, b23.  b23 has only **75.48%** settlement coverage at the frozen
  cutoff, so it is not a full OOS sample; b22 is the only complete OOS window.
- Every run uses `--sweep-dedup`, `--queue --queue-mult 2`, `--sticky`,
  `--cycle 30`, `--book-age 300`, and the same frozen inputs.
- Target-like parameters: size **20**, 24–48h, both sides, pair cap **0.98**,
  initiation edge **2c**, completion edge **2c**, `--allow-single-leg`,
  `--pair-at-cap`, passive YES hedge, `max_quotes=300`, `max_event=500`,
  exposure `$7,500`, YES mid floor **0.10**, no weather model gate.
- The 0.10 YES floor and 0.98 pair cap are not arbitrary tightening: target
  long-term data has negative residual edge in YES 0.05–0.10 and negative
  pair-lock in its pair-cost >1 subset.

## Results

All values are USD unless marked.  `merge` is pair-lock P&L; `settle` is the
residual settlement P&L; `resid` is remaining shares after merge.

| window | fills | buy$ | shares | total$ | edge | merge$ | settle$ | merge/buy | resid sh | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | 420 | 1,862.56 | 3,460.66 | **+193.91** | 5.603c | +20.75 | +173.16 | 13.0% | 2,563 | 100.0% |
| b16 | 420 | 1,819.51 | 3,475.30 | +13.12 | 0.377c | +20.99 | -7.87 | 14.9% | 2,441 | 100.0% |
| b18 | 444 | 1,973.75 | 3,423.36 | +9.21 | 0.269c | +23.35 | -14.14 | 15.5% | 2,361 | 100.0% |
| b19 | 377 | 1,943.84 | 3,425.22 | -34.21 | -0.999c | +19.33 | -53.54 | 12.4% | 2,577 | 100.0% |
| b20 | 468 | 2,391.79 | 4,215.77 | -72.00 | -1.708c | +29.93 | -101.93 | 13.8% | 3,052 | 100.0% |
| b21 | 339 | 1,611.09 | 2,821.45 | -78.09 | -2.768c | +14.47 | -92.56 | 10.2% | 2,245 | 100.0% |
| b22 | 324 | 1,435.24 | 2,743.84 | +84.32 | 3.073c | +18.30 | +66.02 | 14.6% | 1,940 | 100.0% |
| b23 | 385 | 1,750.58 | 3,010.07 | +66.88 | 2.222c | +16.10 | +50.78 | 12.9% | 2,235 | 75.5% |

Clean-six aggregate: **+$31.94** on **$11,602.55** buys / **20,821.76**
shares = **0.153c/share**, only **3/6 positive**.  Pair lock is
**+$128.83**, but residual settlement is **-$96.88**; merge/buy is **13.4%**
and residual shares are **15,239**.  Pair lock is **4.62c per merged share**,
but there are too few completed pairs to cover the residual inventory.

The b22+b23 aggregate is **+$151.20 / 2.628c** but b23 is only 75.5% settled;
it cannot be used as a clean OOS pass.  b22 alone is **+$84.32 / 3.073c**.

## Controls (b15)

| variant | total$ | edge | merge/buy | note |
|---|---:|---:|---:|---|
| size 20, pair cap 0.98, YES floor 0.10 | **+193.91** | 5.603c | 13.0% | base |
| size 20, YES floor 0.05 | +185.43 | 5.503c | 10.9% | cheaper YES worse |
| size 20, pair cap 0.99 + completion 1c | +185.42 | 5.054c | 17.0% | more merge, lower total |
| size 20, max_quotes 1000 | +193.91 | 5.603c | 13.0% | identical; 300 not binding |
| size 20, min_vol24 25 | +193.91 | 5.603c | 13.0% | identical; no effect |
| size 5, max_quotes 1000 | +61.99 | 5.329c | 18.8% | higher unit edge, tiny absolute |

The 900-second `book_age` diagnostic is not used as evidence; the current
paper/live and audited clean-six replay use 300 seconds.  It produced a
slightly different negative result and is retained only under `raw/` for
debugging, not as a candidate.

## Independent audit

`scripts/audit_replay.py` rebuilt every fill, buy, merge, settlement, mark,
quote-book row, tick, and event-cap total from the frozen inputs:

```
audited=8 failed=0
```

The audit is `audit.json`; each payload now carries its effective execution
`config` so the fill log can be checked against the same cycle/book-age/cap
semantics.  Targeted tests: **128 passed**; full regression: **643 passed**;
`compileall` and `git diff --check` pass.

## Decision

**Reject this target-like pair engine.**  It captures positive pair lock but
does not complete enough pairs, and the residual settlement losses consume
most of the lock.  It is far below the current low85 at-cap 3c candidate
(clean-six **+$1,359.66 / 7.063c**, cycle OOS b22+b23
**+$381.33 / 8.463c**).  This directory's engine payload predates the
cycle-mode audit and must not be used as a clean A/B against the current
baseline; its standalone negative result remains a diagnostic only.

Do not register a paper/live profile, do not add a new gate, and do not
continue tuning this engine.  The result supports the existing conclusion:
merge ratio is not a risk metric; completion rate, residual selection, and
unit edge must improve together.  Keep **low85 at-cap 3c** as the only main
candidate and continue the existing paper gates.
