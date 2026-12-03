# Target Behavior Replication — Authoritative Status

- **As of:** 2026-11-10T05:52:32Z
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Active mission:** `continuous/target_behavior_replication_20261108T1224Z`
- **Goal:** active continuous research
- **Production:** **NO-GO**
- **Orders submitted:** **0**
- **Live-account orders signed:** **0**
- **Credential values read:** none

This status supersedes `RESEARCH_STATUS_2026-11-08.md` only for the explicitly
authorized continuous mission. It does not authorize live money.

## Active public-data processes

| stage | purpose | process | latest evidence |
|---|---|---|---|
| Stage CJ | H-041 independent 72h forward inventory confirmation | launchd `com.polyweather.stage-cj-20261109-a6`, PID 30033 | 31 complete public windows, 1,140 rows, 107 HTTP requests, 62 retries, 0 failures; frozen end `2026-11-12T15:05Z` |

Stage BH and Stage BL are terminal. Stage CJ is a bounded public read-only
collector; its H-041 outcomes remain uninspected until close. Attempts 3 and 4
of the collector were lost during their initial fetch and remain preserved.
Attempt 5 proved a macOS host-sleep stall in `time.monotonic`; its stack sample
and terminal state remain. Attempt 6 uses the frozen wall-clock amendment 3 and
is detached from the agent session.

## New execution-semantics result

Stage BO verified the live fee-accounting path offline:

- 78 archived weather events contain 858 fee records with one taker-only
  schedule: rate `0.05`, exponent `1`, rebate rate `0.25`;
- the pinned SDK applies `rate * (p*(1-p))^exponent` per share;
- the former `notional * fee_rate_bps / 10000` fallback was rejected and removed;
- realized SELLs now require account-attested `actual_fee_usdc`;
- missing attested fees remain `DATA_BLOCKED` and block cash parity;
- 7 new tests, 131/131 relevant, 133/133 lifecycle, full suite
  **3,097 passed / 5 skipped / 0 failed**, peak RSS **1.734 GiB**, zero swaps,
  independent audit **42/42**.

This is offline parity evidence, not exchange-attested live readiness.

## Order-construction correction

Stage BP rejected the independent reference builder on the frozen amount matrix:
500 mismatch rows were retained (display cap) out of 280,896 comparisons.
Example: BUY `10.019 @ 0.30` on tick `0.10` produced `3,002,900` instead of the
pinned SDK's `3,003,000`.

Stage BQ corrected the builder with Decimal tick, size and six-decimal amount
arithmetic. It now matches **280,896/280,896** amount pairs,
**140,448/140,448** share floors and **11,704/11,704** SELL-floor cases.
Relevant tests pass 442/442; the full suite passes
**3,098 / 5 skipped / 0 failed**, peak RSS **1.734 GiB**, zero swaps; independent
audit passes 21/21. This remains offline construction evidence only.

## Isolated live-combined dry run

Stage BR executed one `live_combined` cycle without `--live`, credentials or
canonical state mutation. It exited 0, printed the no-order banner, created no
live ledger, placed zero orders, used 160.25 MiB peak RSS with zero swaps, and
passed audit 13/13.

The historical local tape produced `rows=0`, `intents=0` and
`tape_fresh=false`. This verifies the isolated no-side-effect boundary, not
current-market quote generation. Intent validity, fill probability, queue,
fees, merge/redeem and live economics remain unverified.

## Current behavior evidence

| hypothesis | status | evidence |
|---|---|---|
| H-009 first-leg size/timing | `SUPPORTED_DESCRIPTIVE_FORWARD` | median 5 shares, 36.22h, 83.33% in 24–48h |
| H-011 conditional inventory replay | `SUPPORTED_FORWARD_NOT_PNL` | 78 events; inventory cosine .99928; six existing gates pass |
| H-012 pre-operation exact range | `REJECTED` | stable in 17/78; contiguity censored |
| H-013/H-017 expansion order | H-013 supported; H-017 `DATA_INCOMPLETE` | 250 transitions 56.4% vs 33.25%; post-cutoff 64/100 scored transitions, accuracy .703 vs .395 baseline |
| H-014/H-015 conditional exact set | recovery supported, not confirmation | exact 56/78, IoU .8768, coverage .9175 |
| H-042 exact-k probability stop | `REJECTED` | conditional adjacent q>=0.5 stops early; exact k 2/78 vs constant k=4 20/78; audit 22/22 |
| H-043 first-leg size/timing replication | `SUPPORTED_DESCRIPTIVE` | 45 events disjoint from H-009; median 5 shares, 35.28h, 84.44% in 24–48h; audit 18/18; side DATA_BLOCKED |
| H-044 selected range as residual tail | `REJECTED` | mean inventory cosine .4899 < .75 and < all-ladder .7663; mass coverage .4395; audit 21/21 |
| H-045 outside-tail provenance | `SUPPORTED_DESCRIPTIVE` | 392/410 outside conditions (95.61%) and 95.04% of outside mass never directly bought; audit 20/20; conversion causation unproven |
| H-018 cheaper first-leg side | `REJECTED` | 33/78 = 42.31% |
| H-019 residual side persistence | `REJECTED` | 27/78 = 34.62% |
| H-020/H-021 pre-op NO -> final YES | strong direction; confirmation collecting | complete 45/45 ledgers give 19/22 = 86.36% pre-op-NO -> final YES; 60-event gate unmet; Stage CJ pending |
| H-022 offline live lifecycle | `SUPPORTED_OFFLINE_EXTERNAL_BLOCKED` | 13/13, audit 8/8 |
| H-023 account-attested fee accounting | `SUPPORTED_OFFLINE` | full suite and independent audit pass; production still NO-GO |
| H-024 order-construction parity | `REJECTED` | float rounding mismatches against pinned SDK |
| H-025 Decimal construction correction | `SUPPORTED_OFFLINE` | 280,896/280,896 amount pairs; full suite and audit 21/21 |
| H-026 isolated live-combined dry run | `SUPPORTED_OFFLINE_ZERO_INTENT_STALE_TAPE` | no client/order/state side effect; stale tape produced zero intents |

## Execution and live boundary

- Public account/order endpoints require Level-2 authentication. Exact
  placement, cancel/replace, queue priority and maker lifecycle remain
  **DATA_BLOCKED**.
- No funded/authorized account, credentials, exchange-attested fills, real fee
  receipts or account reconciliation exist on this host.
- Exact-`k` stopping remains unresolved; all tested static single-time mechanisms
  are rejected and observed expansion continues as fills arrive.
- Stage T remains below its 100-fill gate; Stage AI full-target interpretation
  remains invalidated; Stage AL remains data-incomplete.
- `CONCLUSION_READY.json` remains false. The current candidate is not promoted and
  no allowlist change is authorized.

## Closed routes

Do not rerun the 27-arm family, target-v4, merge-only/conversion-only strategy
arms, static/dynamic maker branches, or overlapping public-tape copy variants as
new confirmation.

## Next action

1. Keep Stage CJ running and outcome-blind through `2026-11-12T15:05Z`; poll
   launchd state, receipts and resources only.
2. Keep H-042 closed. The single same-timestamp `q>=0.5` stopping mechanism is
   rejected; do not sweep its threshold on the reused sample.
3. Freeze the next highest-information first-leg side/size/timing discriminator
   on existing point-in-time data, with a simple baseline and independent audit.
4. Continue offline `live_combined` parity, reconnect and recovery tests without
   promoting fake-exchange results to live readiness.

## 2026-11-09T02:35Z — accidental scan partial preserved

- An accidental `python3 scripts/scan.py --help` entered the full scan path because
  `scan.py` has no argparse help contract. It was interrupted during public CLOB
  book fetching.
- The partial is preserved at
  `continuous/target_behavior_replication_20261108T1224Z/artifacts/tooling_failure_scan_help_20261109T022612Z`.
- Retained evidence: 4 Gamma event pages, 25 `/books` chunks, 29 successful
  response bodies, 2,876 active market pairs. Reconstructed books coverage is
  2,500/5,752 tokens; successful request-body mapping is reconstructed, while
  failed/retried request count remains `UNKNOWN`.
- No final snapshot exists. The partial is `DATA_INCOMPLETE` / `TOOLING_FAILURE`
  and must not be used as a current-market or independent strategy sample.
  Independent audit passes **166/166**. Zero orders and zero credentials.
- Next action is a preregistered Stage BS bounded snapshot with hard request and
  wall-clock ceilings and artifact-local outputs.


## Latest checkpoint — Cycle 41 (2026-11-09T12:28Z)

- **Production remains NO-GO; zero orders signed/submitted; zero credentials read.**
- H-028 is **REJECTED_ZERO_INTENT_ON_COMPLETE_FRESH_SAMPLE**. Stage CD completed
  a fresh two-page LOW-only snapshot: 84 conditions, 66 valid LOW books,
  168/168 token books, 0 unconfirmed missing, 5 requests, 96.17 MiB peak RSS,
  0 swaps. The immediate isolated dry-run exited 0, was 0.7s fresh and ran with
  `weather_gate=false`, but produced 0 rows/intents and no side effects.
- The three Stage CD audit failures (60/63) are all downstream of zero intents.
  Only two books had `no_bid` in `[0.80,0.85]`; their spreads were 0.05 and 0.06
  versus the frozen `max_no_spread=0.04`. This is a valid no-quote outcome and
  is not PnL evidence or proof that the order builder is wrong.
- Stage BX/BY/BZ/CA/CB/CC are preserved. BX was a pre-network path-resolution
  failure. BY/BZ/CA hit the 25s Gamma timeout; transport probing showed direct
  access unreachable, SOCKS gzip usable, and a 60s timeout sufficient. CB
  completed Gamma but crossed the daily 12:00Z rotation with no strict-window
  events. CC fetched pages 0+1 but fell below the inherited 100-condition floor.
- Page-2 coverage probe found 21 strict LOW 24–48h events and 0 Q 3–12h events;
  the probe body was not reused as an H-028 snapshot.
- Stage BH: PID 19467, 16 complete windows, 64 new frozen conditions, 33 events,
  0 failures, last end 2026-11-09T12:13:00Z.
- Stage BL: PID 20195, 14 complete windows, 6,859 rows, 64 HTTP requests,
  28 retries, 0 failures, last end 2026-11-09T12:16:36Z; close remains
  2026-11-09T15:05:00Z.
- Next: pre-register one deterministic quote-eligible H-029 construction test;
  continue BH/BL closeout; full suite after the H-029 harness is frozen.
- Q three-hour history, exact maker lifecycle/queue, and live account evidence
  remain DATA_BLOCKED. H-017 and H-021 remain pending their frozen gates.


## Latest checkpoint — Cycle 42 (2026-11-09T13:00Z)

- Production remains **NO-GO**; zero orders signed/submitted; zero credentials
  read.
- Stage CE / H-029 is invalidated as a fixture: bid depth 200 exceeded frozen
  LOW `max_touch_depth=100`, so no intent was constructed (audit 23/30).
- Stage CF / H-030 produced four valid NO ladder intents at 0.83/0.82/0.81/0.80,
  size 150. Exact first-rung pinned-SDK amounts passed. Audit 27/30; failures
  were only the incorrectly frozen exact-one/zero-placed expectations. Paper
  `placed=4` is not live submission.
- Stage CG / H-031 produced zero intents. Pure-function trace isolates
  `quote_engine.py:200`: nominal edge `1-(0.17+0.80)` is binary
  `0.029999999999999916`, below `min_edge=0.03`; no spread, depth or horizon
  gate failed. Audit 22/30. No production gate was changed.
- Stage BH: 18 complete windows, 64 frozen new conditions across 33 events,
  0 failures, last end `2026-11-09T12:43:00Z`. Stage BL: 16 complete windows,
  6,994 rows, 72 requests, 32 retries, 0 failures; outcome-blind until
  `2026-11-09T15:05:00Z`.
- Next: one non-boundary synthetic single-rung construction fixture, then the
  full test suite and frozen BH/BL closeouts.


## Latest checkpoint — Cycle 43 (2026-11-09T13:09Z)

- Stage CH / H-032 passed **30/30** as synthetic, offline construction evidence:
  exactly one NO `.80 x150` intent, tick `.01`, with exact pinned-SDK amounts.
- Exit 0, tape age 157.5s, peak RSS 59.24 MiB, 0 swaps, 0 network/live/credential
  side effects. `placed=1` is paper reconcile only.
- Focused tests 137/137. Full suite **3103 passed / 5 skipped / 0 failed**,
  peak RSS 1.699 GB, 0 swaps.
- Stage BH now has 19 complete windows and remains at 64 frozen new conditions
  across 33 events. Stage BL has 17 complete windows and remains outcome-blind
  until `2026-11-09T15:05Z`.
- The next engineering decision is a tested precision fix for the nominal 3c
  float-boundary rejection observed in Stage CG. No gate has been changed.
- Production remains **NO-GO**; zero orders and zero live-account signatures.


## Latest checkpoint — Cycle 44 (2026-11-09T13:21Z)

- TDD H-033 fixed the Stage CG float-boundary suppression: `EDGE_EPS=1e-9` at
  the two ordinary `min_edge` comparisons. RED failed as predicted, then the
  targeted test passed.
- Focused tests 179/179; full suite **3104 passed / 5 skipped / 0 failed**,
  peak RSS 1.644 GB, zero swaps; independent audit **15/15**. Only
  `scripts/quote_engine.py` and `scripts/test_deep_quote.py` changed.
- Stage CH remains an immutable artifact at its pre-fix source identity; the
  current quote-engine hash is recorded separately.
- Next: one integration dry-run of the exact Stage CG `.03` fixture under the
  patched source. No gate or strategy promotion.
- Production remains **NO-GO**; zero orders and zero live-account signatures.


## Latest checkpoint — Cycle 45 (2026-11-09T13:26Z)

- Stage CI / H-034 passed **30/30**: the exact original nominal 3c fixture now
  produces one NO `.80 x150` paper intent through `live_combined` under the
  patched source. Exit 0, tape age 112.8s, peak RSS 59.72 MiB, 0 swaps, no
  live/network/credential/canonical side effects.
- This is synthetic construction-only evidence. It closes the integration loop
  for the H-033 precision fix, not a strategy or live-readiness claim.
- Stage BH: 20 complete windows, 64 frozen new conditions / 33 events, 0
  failures. Stage BL: outcome-blind at 18 complete windows, 0 failures.
- Next: review frozen BH/BL closeout mechanics without early execution, and
  choose a non-overlapping analysis while the fixed close approaches.
- Production remains **NO-GO**; zero orders and zero live-account signatures.


## Latest checkpoint — Cycle 46 (2026-11-09T13:31Z)

- Outcome-blind closeout readiness passes **15/15**: Stage BM source hashes
  10/10 and Stage BL 12/12 match; artifact tests pass 12/12 and 20/20; no
  outcome data was read or pipeline executed.
- Public CLOB `/time` transport was variable: one direct timeout, a later direct
  200 and an env-proxy/User-Agent 200. This is retained as operational evidence,
  not a data gate.
- Stage BH/BL remain alive. Next is an offline live lifecycle coverage matrix,
  while keeping H-021 outcome-blind until `2026-11-09T15:05Z`.
- Production remains **NO-GO**; zero orders and zero live-account signatures.


## Latest checkpoint — Cycle 47 (2026-11-09T13:43Z)

- Offline live lifecycle matrix: **324 passed / 0 failed**, 42.99s, peak RSS
  107.5 MiB, 0 swaps. It links 16 requirements to existing tests/code and
  passes independent structural audit 13/13.
- All real-account requirements remain `EXTERNAL_BLOCKED`; queue remains
  `DATA_BLOCKED`. This is not line/branch coverage or live readiness.
- Next is a frozen, non-executing small-size live validation/abort plan, ready
  for the moment external account resources are supplied.
- Stage BH: 21 complete windows / 64 frozen conditions. Stage BL: outcome-blind
  at 19 complete windows. Production remains **NO-GO**.


## Latest checkpoint — Cycle 48 (2026-11-09T13:58Z)

- Identified a first-live bootstrap deadlock: `live_combined` requires a P4
  `READY` status that the current evidence audit never emits, while the legacy
  live probe path is disabled.
- A design-only small-capital validation plan now fixes evidence fields, hard
  caps ($10 total / $5 per order), one-run authorization, abort actions and
  independent attestation requirements. Design audit passes 14/14.
- No credentials, order endpoints, signing or submission occurred. Next is an
  offline TDD implementation of a dedicated one-shot bootstrap harness.
- Production remains **NO-GO**; zero orders and zero live-account signatures.


## Latest checkpoint — Cycle 49 (2026-11-09T14:38Z)

- H-038 / T-065 passed offline phase-1 bootstrap coverage: **12/12** bootstrap
  tests, **480/480** live-family tests, full suite **3,116 passed / 5 skipped /
  0 failed**, and independent audit **38/38**.
- The harness now refuses CLI/client wallet mismatch before live client creation,
  refuses nonempty one-run ledgers, persists a clean preflight account snapshot,
  reads the current book, requires the post-only price to be strictly below the
  best bid, and verifies acceptance/cancel/replacement plus bounded cleanup.
- Full-suite peak was 1,647,886,336 bytes with zero swaps. No credential, network
  order call, signature or live order occurred. All RED/GREEN and failed audit
  attempts remain in `artifacts/tooling_live_bootstrap_phase1_tdd_20261109T1402Z`.
- Stage BH PID `19467` remains RUNNING at 25 complete windows / 64 frozen new
  conditions / 33 events / 0 failures. Stage BL PID `20195` remains outcome-blind
  at 23 complete windows / 7,424 rows / 100 requests / 46 retries / 0 failures;
  fixed close remains `2026-11-09T15:05:00Z`.
- Next: monitor both collectors to terminal close, then execute each frozen
  pipeline exactly once. Production remains **NO-GO**; zero orders and zero
  live-account signatures.


## Latest checkpoint — Cycle 50 (2026-11-09T14:55Z)

- H-039 / T-066 added phase-1 bootstrap safety guards for replacement
  token/condition identity, fresh-book tick identity and all non-OPEN inventory
  statuses. RED/GREEN and audit failures are preserved.
- Bootstrap tests pass **15/15**, live-family **483/483**, full suite **3,119
  passed / 5 skipped / 0 failed**, independent audit **15/15**. Full-suite peak
  is 1,735,311,360 bytes with zero swaps; no live side effect occurred.
- Stage BH PID `19467` is at 27 complete windows and is awaiting its final poll;
  Stage BL PID `20195` is at 25 complete windows / 7,529 rows / 108 requests /
  50 retries / zero failed windows and is awaiting its final `15:05Z` window.
- Next is terminal closeout verification and one-time execution of the frozen
  BM/BL pipelines. Production remains **NO-GO**.


## Latest checkpoint — Cycle 54-55 (2026-11-09T19:12Z)

- H-041 / Stage CJ: collector attempts 3 and 4 failed during initial fetch and
  are preserved with empty window logs and no recorded requests. Attempt 5 is
  launchd-owned (`com.polyweather.stage-cj-20261109`, PID `29501`) and has one
  complete public window: 997 rows, 5 requests, 2 retries and 0 failures.
- H-042 / Stage CK tested one conditional exact-k stopping rule on the reused
  78-event Stage AW cohort with Stage BD complete histories. Exact k was
  **2/78 = 2.56%**, below constant `k=4` at **20/78 = 25.64%**; exact set was
  2.56%, mean IoU .3125 and target coverage .3253. The mechanism is rejected.
- Independent raw-data audit passes **22/22** with zero future-price selections,
  554.3 MB evaluator peak RSS and zero swaps. Three failed audit attempts over
  int-vs-string JSON counting keys remain preserved.
- This is development reuse, not untouched confirmation. No side, execution,
  queue, fee, inventory, settlement, PnL or live-readiness claim follows.
  Production remains **NO-GO** with zero orders/signatures/credentials.


### Cycle 55 Stage CJ wall-clock correction

- PID 29501 remained alive in `time_sleep` with no progress for 2h29m.
  `mach_continuous_time` exceeded `mach_absolute_time` by **226,182.47s**, which
  explains why Python `time.monotonic()` excluded host sleep from the 900s poll.
- A RED wall-clock test, one retained invalid green test, and corrected GREEN
  tests pass collector+recovery **8/8**. Amendment 3 changes scheduling only.
- Attempt 5 was stopped gracefully; terminal state is preserved. Attempt 6
  (`com.polyweather.stage-cj-20261109-a6`, PID 30033) has two complete windows,
  1,099 rows, 9 requests, 4 retries and zero failures. Outcomes remain unread.


## Latest checkpoint — Cycle 56 (2026-11-09T21:37Z)

- H-043 replicated the existing first-leg size/timing gates on 45 Stage BL
  events with zero overlap against H-009's Stage AW cohort. Median size was 5.0
  shares, median entry 35.28h, and 38/45 (84.44%) entered in 24–48h. Independent
  audit passes 18/18.
- This is descriptive first-BUY-fill evidence only. Stage BL was reused for
  H-021, so it is not a global holdout. Causal side remains `DATA_BLOCKED`.
- Stage CJ attempt 6 has 4 complete windows, 1,101 rows, 16 requests, 8 retries
  and zero failures. H-041 outcomes remain unread.


## Latest checkpoint — Cycle 57 (2026-11-10T02:06Z)

- H-044 rejects the H-015 conditional selected range as a residual-tail model.
  On 75 evaluable events, mean final-residual inventory cosine is 0.4899 versus
  the existing 0.75 gate and 0.7663 all-ladder baseline. Residual mass coverage
  is 43.95%, mean tail IoU 0.3527, and final tail width 8.77 versus 4.44
  predicted conditions. Audit passes 21/21.
- The three events without material positive net-YES residual remain explicit
  DATA_INCOMPLETE for this question. No PnL, settlement or side claim is made.
- Stage CJ has 18 complete windows, 1,128 rows, 65 requests, 36 retries and zero
  failures. H-041 outcomes remain unread.


## Latest checkpoint — Cycle 58 (2026-11-10T05:52Z)

- H-045 shows the material outside-range residual tail is overwhelmingly
  never directly bought: 392/410 conditions (95.61%) and 12,588.58/13,245.70
  net-YES shares (95.04%). The minimal majority gates pass; audit is 20/20.
- This supports an inventory-created tail premise but does not prove conversion
  causation. Five events have no outside tail and three no positive net-YES
  residual; all eight remain DATA_INCOMPLETE for the question.
- Stage CJ has 31 complete windows, 1,140 rows, 107 requests, 62 retries and
  zero failures. H-041 outcomes remain unread.
