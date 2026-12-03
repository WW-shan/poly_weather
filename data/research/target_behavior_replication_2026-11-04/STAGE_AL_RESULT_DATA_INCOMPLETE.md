# Stage AL — Data-Incomplete Partial

- **Status:** `DATA_INCOMPLETE`
- **Production:** **NO-GO / no real money / no leverage**
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**
- **Observed window:** `2026-11-06T01:35:39.835702+00:00` through `2026-11-06T02:11:03.339830+00:00`
- **Partial SHA-256:** `310f0cbb4291b2825e84b3a6ab09590b5c187c9047ff4739bd85a4f632a947b4`

## Counts

| metric | value |
|---|---:|
| target BUY signals | 104 |
| paper fills | 20 |
| paper shares | 100 |
| paper notional | $45.64500 |
| paper fees | $0.79957 |
| unique transactions | 89 |
| unique conditions | 40 |
| unique order hashes | 99 |

Reject/outcome counts: `{"cache_not_ready": 4, "filled": 20, "insufficient_visible_depth": 1, "slippage_exceeds_limit": 79}`.

## Why this is not a result

The preregistered fixed eight-hour probe stopped after about 35 minutes. It has
no `SUMMARY.json`, `README.md`, `PAPER_FILLS.jsonl`, `UNIVERSE.jsonl`, or final
`SHA256SUMS`. It must not be described as a complete run, a strategy verdict,
or a PnL result. The surviving `SIGNALS.partial.jsonl` is retained exactly as
found and is the only input to these counts.

Do not resume this directory in place. A future replacement must be a fresh
preregistered run after the user explicitly resumes research.
