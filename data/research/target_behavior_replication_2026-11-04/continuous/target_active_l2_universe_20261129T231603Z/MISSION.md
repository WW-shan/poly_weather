# Mission — Point-in-Time Target-Active Weather L2 Universe

## Requirement

Implement and safely deploy a point-in-time target-active weather L2 universe
covering listed and newly listed target-related conditions without lookahead;
produce a new naturally completed, clean, admitted session and use the unchanged
read-only target-taker protocol to achieve request coverage >=50%, fills >=100,
fee coverage 100%, and causal depth reconciliation 100%. Keep private
lifecycle/queue/fees DATA_BLOCKED, PnL PENDING, and production NO-GO.

## Effect

One future session selected after preregistration reaches its natural 24-hour
stop and passes the existing admission, replay, fee, trade-coverage and boundary
gates. The unchanged target-taker protocol then reports all frozen execution
gates. Missing any gate is `DATA_INCOMPLETE`; no threshold may be relaxed.

## Evidence

- Frozen snapshot and source hashes in this mission directory.
- Natural L2 start/stop boundaries, start/final manifests and append-only
  membership journal.
- Gap-aware replay 21/21 and trade coverage 27/27.
- Session boundary and fee gate 11/11.
- Unchanged selector/replay/gate outputs with an independent audit.
- Exact 30-second primary delay; 5/15/60 seconds are diagnostics only.

## Scope

Public Weather highest/lowest-temperature CLOB markets in events where the
target had a public TRADE during the preceding 24 hours. Startup includes every
active bucket in each selected event. Mid-session discovery polls the full active
catalog every 10 seconds and public target activity every 2 seconds, adding only
new conditions through append-only membership epochs and late shards.

## Allowed

- Public read-only Gamma, Data API and CLOB WebSocket collection.
- Local replay, tests, hashes, deterministic admission and execution analysis.
- Restart the local research collector from committed code.
- Explicit-path git commit and push.

## Prohibited

- Reading credentials, private APIs, order signing/submission, or production
  promotion.
- Settlement-based PnL, future-price inference, or maker-queue claims.
- Post-signal backfill, synthetic depth, threshold relaxation, repeated tuning,
  or using diagnostic delays to select the branch.
- `git add -A`; unrelated dirty workspace files.
- Editing, relabeling or repairing d40/b272 tapes.

## Metric Contract

Primary: request coverage >=0.50 on the single preregistered protocol run.
Required conjunctive gates: fills >=100; fee schedule coverage 100%; causal
book/depth reconciliation 100%; limit/shared-depth audit 100%.

## Baselines

- d40: 39 signals, 21 covered, request coverage 46.15%, 6 fills.
- b272: 16 signals, 3 covered, request coverage 18.75%, 2 fills.

## Budget And Confirmation

One 24-hour session and one protocol execution. No second tuning run. The new
session window is the untouched confirmation slice; diagnostic delays cannot
change the selected branch.

## Stop Rules

Complete only when every admission and execution gate passes. Keep PnL
`PNL_PENDING`; private lifecycle/queue/fees `DATA_BLOCKED`; production `NO-GO`.
Stop as `DATA_INCOMPLETE` on transport loss, missing membership evidence, <50%
request coverage or <100 fills.
