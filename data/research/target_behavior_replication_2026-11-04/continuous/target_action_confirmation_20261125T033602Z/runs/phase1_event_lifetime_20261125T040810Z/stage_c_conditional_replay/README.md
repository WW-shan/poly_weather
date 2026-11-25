# Target Action-Sequence Conditional Replay

> Research-only behavioral replay. No settlement, fees, or PnL are read.

- status: `EXPLORATORY_NOT_PREREGISTERED`
- verdict: `EXPLORATORY_RULES_SUPPORTED_NOT_PROMOTABLE`
- sample: 2026-11-25..2026-11-26
- target events selected from the ledger: **47**
- events with actions: **47**
- events with reconciled final inventory: **47**
- evaluable events: **47**

## Conditional action rules

The target BUYs and REDEEMs are treated as exogenous fills. At each
observed MERGE/CONVERSION timestamp, the replay predicts the action from
the current inventory only:

- MERGE when the largest matched YES/NO inventory is at least 1 share;
- otherwise CONVERT the pair of NO positions that maximizes immediate
  mergeable shares;
- conversion amount equals the smaller NO balance in the selected pair;
- MERGE sweeps the full matched inventory on the chosen condition.

This is a conditional action replay. It does **not** predict when a BUY
fill will arrive, and it is not a PnL result.

## Gate-style diagnostics

| metric | development | validation | all |
|---|---:|---:|---:|
| pair completion | 76.2% | — | 76.2% |
| merge / buy shares | 33.0% | — | 33.0% |
| conversion bit exact | 92.5% | — | 92.5% |
| conversion k exact | 92.5% | — | 92.5% |
| post-conversion selected merge | 100.0% | — | 100.0% |
| inventory path cosine | 99.8% | — | 99.8% |

## Event bootstrap

| metric | observed | event bootstrap 95% |
|---|---:|---:|
| pair completion | 76.2% | 70.5%..80.8% |
| MERGE exact | 92.5% | 91.3%..95.1% |
| conversion bit exact | 92.5% | 86.1%..96.6% |
| conversion k exact | 92.5% | 86.1%..96.6% |
| inventory path cosine | 99.8% | 99.7%..99.9% |

## Endogenous action accuracy

| split | MERGE type | MERGE condition | MERGE size | MERGE exact | CONVERSION bits | CONVERSION amount | CONVERSION exact |
|---|---:|---:|---:|---:|---:|---:|---:|
| development | 99.9% | 93.9% | 93.5% | 92.5% | 92.5% | 89.7% | 89.7% |
| validation | — | — | — | — | — | — | — |
| all | 99.9% | 93.9% | 93.5% | 92.5% | 92.5% | 89.7% | 89.7% |

## Action counts

| split | events | MERGE actions | CONVERSION actions | actual k | predicted k |
|---|---:|---:|---:|---|---|
| development | 47 | 935 | 253 | {2: 245, 3: 8} | {2: 242, 3: 9, 4: 1} |
| validation | 0 | 0 | 0 | {} | {} |
| all | 47 | 935 | 253 | {2: 245, 3: 8} | {2: 242, 3: 9, 4: 1} |

## Date stability

| date | events | pair completion | conversion bit exact | inventory cosine |
|---|---:|---:|---:|---:|
| 2026-11-25 | 35 | 77.3% | 92.9% | 99.8% |
| 2026-11-26 | 12 | 72.5% | 90.5% | 99.8% |

## Draft gate evaluation

| gate | threshold | observed | result |
|---|---:|---:|---|
| clean evaluable events | 30 | 47 | PASS |
| pair completion | 0.6 | 0.7623318385650224 | PASS |
| merge / buy shares | 0.15 | 0.3296051381644162 | PASS |
| conversion bit exact | 0.5 | 0.924901185770751 | PASS |
| post-conversion selected merge | 0.95 | 1.0 | PASS |
| inventory path cosine | 0.75 | 0.997948873172847 | PASS |

## Interpretation boundary

- The replay is conditional on observed target action timestamps; it does not predict fill arrival.
- BUYs and REDEEMs are treated as exogenous target fills, not as a causal strategy.
- Public fills do not contain order submissions, cancels, replaces, or queue position.
- The development/validation split is post-hoc and exploratory, not a pristine holdout.
- The sample overlaps prior target research and is not a PnL holdout.
- No settlement outcome, fee, markout, or PnL is read.
- CONVERSION is value-neutral inventory reshaping; it is not alpha.
- MERGE is capital recycling; it is not alpha.
