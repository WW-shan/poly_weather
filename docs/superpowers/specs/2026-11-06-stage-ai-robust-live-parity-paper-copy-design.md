# Stage AI — Robust Live-Parity Target-Copy Paper Design

- **Date:** 2026-11-06
- **Status:** approved by the standing objective; research-only.
- **Production:** **NO-GO / no real money / no leverage**.
- **Protocol:** `data/research/target_behavior_replication_2026-11-04/STAGE_AI_ROBUST_LIVE_PARITY_PAPER_COPY_PROTOCOL.md`

## Intent

Stage AI keeps the Stage AH target-copy hypothesis and fixed five-share FOK
rule unchanged. It repairs only measured execution-evidence defects so a
future formal run cannot treat stale latency, dropped pending hashes, or an
unrecoverable HTTP client as executable evidence.

The question remains:

> At a plausible order-arrival time, does the live cached CLOB still contain
> five shares inside the detection-fixed one-cent adverse bound, and what is
> the fee-aware PnL after verified settlement?

## What changes from Stage AH

1. A recoverable `/time` RTT sampler rotates its HTTP client after any failed
   request.
2. Paper plans fail closed when the latest causal RTT sample is older than 15
   seconds.
3. Pending hash resolution has bounded retries, reconnect resubmission, and
   exact resolved/failed/unresolved accounting.
4. drpc hash observations and publicnode full-transaction observations run
   concurrently and deduplicate target events.
5. The independent auditor checks RTT freshness, hash accounting, and
   per-provider statistics in addition to the Stage AH execution checks.

## What does not change

- no new entry filter;
- target BUY-only signal rule;
- five shares;
- FOK;
- detection-fixed best-ask-plus-one-tick limit;
- one-cent maximum adverse move;
- full-depth requirement;
- Weather taker fee formula;
- no merge/conversion in primary PnL;
- no real order or live-account signature.

## Evidence requirements

- all signal, plan, attempt, fill, receipt, cache, RTT, provider, and settlement
  rows are persisted;
- no stale RTT plan is attempted;
- each provider's hash states equal its observed unique hashes;
- aggregate hash states equal the sum of provider states;
- source hashes and collector PIDs/liveness are stable start to end;
- final on-chain target denominator covers the exact collected block range;
- PnL retains unresolved fills and never filters entries by outcome;
- independent audit must return `ok=true`.

## Limitations

- `/time` RTT is an HTTP latency proxy, not proof of `/order` acceptance.
- Visible-depth fills do not model hidden liquidity or queue priority.
- Public pending feeds can still miss target transactions; final coverage is
  reported, never hidden.
- Provider rate limits can reduce coverage; results from a low-coverage run are
  not strategy evidence.
- Holding to settlement is not a full replication of every target inventory
  action.
