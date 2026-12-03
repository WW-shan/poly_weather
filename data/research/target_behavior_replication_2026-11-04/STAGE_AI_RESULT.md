# Stage AI — Robust Live-Parity Paper Copy Result

- **Date:** 2026-11-06
- **Status:** formal run completed; **INVALIDATED for strategy and PnL**.
- **Production:** **NO-GO / no real money / no leverage**.
- **Artifact:** `stage_ai_formal_20261105T202318Z/`
- **Protocol:** `STAGE_AI_ROBUST_LIVE_PARITY_PAPER_COPY_PROTOCOL.md`
- **Spec:** `docs/superpowers/specs/2026-11-06-stage-ai-robust-live-parity-paper-copy-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-06-stage-ai-robust-live-parity-paper-copy.md`
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**
- **Ephemeral benchmark signatures:** **60**

## 1. Run boundary

- start: `2026-11-05T20:23:19Z`
- end: `2026-11-06T00:28:39Z`
- duration: **14,720.68s = 245.34 minutes**
- block range: `96,803,184..96,812,906`
- source hash stable: **true**
- collector PIDs stable: **true**
- collector liveness stable: **true**

The execution infrastructure completed normally. This was not an OOM,
collector-death, stale-RTT, or cache-corruption failure.

## 2. Why it is invalid

| measure | observed | denominator | coverage |
|---|---:|---:|---:|
| filled target orders | 398 | 819 | **48.60%** |
| maker | 358 | 724 | 49.45% |
| taker | 40 | 95 | 42.11% |

The pending feeds missed **421 of 819** target fill rows. Stage AJ later
established that this is transaction-shaped selection: 356 target
transactions are fully observed and 374 are completely absent, with no mixed
transactions. The observed half cannot be treated as a random sample.

The original independent audit also failed on `signal_has_cache_snapshot`.
That failure was later traced to an auditor boundary bug: cache-not-ready
detection prechecks can legitimately have no snapshot and no paper attempt.
The corrected audit is stored as `AUDIT_POST_FIX.json` and passes all 65
checks, but it does not repair the missing 421 fills.

## 3. Transport and execution health

- drpc unique hashes: **319,283**
- drpc resolved / failed / unresolved: **137,961 / 2,897 / 178,425**
- publicnode full-transaction frames: **306,883**
- CLOB RTT successes / failures: **4,311 / 4**
- RTT rotations / recoveries: **4 / 1**
- stale-RTT plans or fills: **0**
- stable cache/REST comparisons: **5,315 match / 2 mismatch**

The repaired pending-hash state machine and dual-provider collector remained
accounted and operational. Public pending feeds were still insufficient for
high-coverage immediate-copy proof.

## 4. Paper execution result — non-strategy evidence

- paper attempts: **60**
- paper fills: **58**
- shares: **290**
- notional: **$159.72818**
- fees: **$2.23910**
- all-in cost: **$161.96728**
- status: **PNL_PENDING**
- net worst: **-$161.96728**
- net best: **+$128.03272**

All 58 fills remain unresolved. These values are retained only as execution
path evidence. They must not be used to estimate fill probability, strategy
edge, or expected PnL.

## 5. Engineering evidence retained

The formal run validates:

- concurrent drpc/publicnode processing with independent request state;
- event deduplication by `(tx, order_hash, role)`;
- hash retry and reconnect resubmission;
- exact resolved/failed/unresolved accounting;
- recoverable RTT sampling and stale-sample fail-closed planning;
- zero stale-RTT plans or fills;
- source and collector boundary stability;
- zero real orders and zero live-account signatures.

The five-minute smoke `stage_ai_smoke6_final_20261105T201418Z` achieved
23/23 target coverage with 64/64 audit checks, but five minutes is not formal
strategy evidence.

## 6. Supported and unsupported claims

### Supported

1. The repaired execution path can run for four hours without OOM or collector
   failure.
2. RTT freshness, pending hash accounting, cache health, and zero-submission
   boundaries can be persisted and audited.
3. Public pending feeds still miss the majority of target fill transactions.

### Not supported

1. That the 58 paper fills represent the target-copy strategy.
2. That the `-$161.97` to `+$128.03` bound is a valid strategy PnL interval.
3. That the observed 48.60% subset supports entry-filter tuning.
4. That the strategy can be promoted to paper PnL or live trading.

## 7. Decision

The formal artifact remains invalidated for strategy and PnL. Stage AJ now
provides the authoritative denominator for this block range, but it does not
make the observed copy subset complete. A future strategy test must use the
full denominator and must not infer results from the pending-visible half.

Production remains **NO-GO**.
