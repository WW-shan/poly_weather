# Stage AG — Pre-subscribed CLOB Book Copyability Result

- **Date:** 2026-11-05
- **Status:** read-only forward execution diagnostic; **NO-GO**.
- **Protocol:** `STAGE_AG_CACHED_CLOB_COPYABILITY_PROTOCOL.md`
- **Plan:** `docs/superpowers/plans/2026-11-05-stage-ag-cached-clob-copyability.md`
- **Artifact:** `stage_ag_cached_clob_copyability_20261105T1032Z/`
- **Production:** **NO-GO / no real money / no leverage**.
- **Orders submitted:** **0**.
- **Live-account orders signed:** **0**.
- **Ephemeral benchmark signatures:** **21**, all in memory.

## 1. Fixed experiment

The probe ran read-only for about 61 minutes (3,655 seconds). It subscribed
the complete active-weather CLOB universe, consumed full-transaction Polygon
pending data over WebSocket, mined the target's successful `OrderFilled` rows
for the same block range, and evaluated the unchanged copy rule:

- five shares;
- best visible level;
- one adverse tick;
- maximum adverse move of one cent;
- FOK benchmark order using an ephemeral in-memory key and no submission.

The frozen universe contained **6,814 tokens** in four deterministic shards
(2,000 / 2,000 / 2,000 / 814). Complete prewarm took **18.13 seconds**.

## 2. Target denominator and timing boundary

The independent, freshly mined denominator contains **157 target-owned orders**
in blocks `96,779,552..96,781,952`.

| measure | observed | denominator | coverage |
|---|---:|---:|---:|
| all target orders | 132 | 157 | **84.08%** |
| maker | 109 | 124 | **87.90%** |
| taker | 23 | 33 | **69.70%** |

All **132/132** observed orders reconciled to successful receipts and matching
target `OrderFilled` rows. The pending stream therefore still missed **25**
target orders before inclusion. This is an observer coverage limit, not a cache
limit.

The cache was ready for all **132/132** signals. All observed orders were BUY:
**109 maker / 23 taker**, and **64 YES / 68 NO**.

## 3. Cache health and correctness

| metric | result |
|---|---:|
| registered / ready tokens | **6,814 / 6,814** |
| market-stream messages | **5,848,827** |
| bytes decoded | **3,595,506,116** |
| parse errors | **0** |
| buffer drops | **0** |
| cache rejections | **0** |
| gaps / reconnects | **5 / 5** |
| shard generations | **3 / 2 / 2 / 2** |

Every disconnect invalidated the affected shard and forced a fresh initial
dump; final readiness returned to **6,814/6,814**. Five reconnects in an hour
are an operational reliability constraint, not a clean zero-gap result.

Stable cache/REST validation produced:

| status | rows |
|---|---:|
| match | **1,463** |
| mismatch | **1** |
| mutated (excluded) | 153 |
| unavailable | 3 |

Stable agreement was **1,463/1,464 = 99.93%**. The mismatch remained on a
stable cache version: cache best ask `0.054 x 20` versus REST best ask
`0.099 x 5`. The evidence does not distinguish a missed stream update from a
REST snapshot race, so the correct interpretation is **one unexplained cache
mismatch**, not zero mismatches.

## 4. Copyability and timing

The unchanged rule marked **21/132 = 15.91%** of observed events copyable.
The copyable set contained **10 maker / 11 taker**, **14 YES / 7 NO**, and all
were BUY. Target prices ranged from **0.017 to 0.92** (median **0.40**);
execution prices after one tick ranged from **0.027 to 0.93** (median
**0.41**).

All **21/21** copyable events were ready locally before receipt and fit both
arrival budgets:

| metric | min | p50 | p90 | max |
|---|---:|---:|---:|---:|
| detection to local ready | 0.0058s | **0.0078s** | 0.0095s | 0.0142s |
| remaining after local ready | 0.827s | **1.099s** | 2.294s | 2.591s |
| one-way arrival budget | 0.662s | **0.929s** | 2.131s | 2.423s |
| full-RTT arrival budget | 0.497s | **0.762s** | 1.916s | 2.254s |

Local build/sign/serialize latency was p50 **6.81ms**, p90 **7.96ms**, max
**12.38ms**. Read-only CLOB `/time` RTT was p50 **0.333s**, p90 **0.380s**,
max **0.919s** over 1,534 successful samples.

The secondary mined-block-time check also marked **21/21** copyable events as
fitting both budgets. Its minimum one-way budget was **0.352s** and minimum
full-RTT budget was **0.189s**. Block timestamps have one-second granularity,
so this is only a conservative cross-check.

These are time-window measurements. They do **not** prove that a live order
would be accepted, win queue priority, or fill.

## 5. Post-run universe check

A separate active-weather universe fetch at
`2026-11-05T11:35:41Z`, shortly after the probe ended, found **6,968 tokens**
versus the frozen **6,814**: **198 added / 44 removed**. No observed signal
token and no mined target-fill token appeared in either the added or removed
set. The target's measured orders were therefore inside the frozen universe.

This does not remove the operational requirement to refresh subscriptions in a
longer paper/live-parity run. Evidence is in `POST_RUN_UNIVERSE.json`.

## 6. Audit and boundary

The independent audit re-fetched the 157-order denominator and returned
**ok: true** with **41/41 checks passed**, **24/24** artifact hashes verified,
and **10/10** frozen source hashes verified. The denied-action boundary held:
zero live-account signatures, zero orders, zero cancels, zero merges, zero
redeems, and no production credentials.

The protocol verdict is **`CACHE_PATH_FEASIBLE_DESCRIPTIVE`**. Operationally:

`CACHE_REMOVES_REST_BOOK_BOTTLENECK_BUT_COVERAGE_AND_FILL_ARE_UNPROVEN`

## 7. Supported and not supported

### Supported

1. A pre-subscribed cache can be ready for every observed target token.
2. CLOB cache agreement is high but not perfect in a one-hour run.
3. For 21 copyable events, local construction and network timing left positive
   time budgets under both receipts and mined block timestamps.
4. The WebSocket pending feed materially improves target-order coverage over the
   earlier HTTP pending poll, but still missed 25/157 orders.

### Not supported

1. That all target orders can be observed.
2. That cache/REST agreement is error-free.
3. That a positive time budget produces an exchange acceptance or fill.
4. That this rule is profitable after fees, queue position, settlement, and
   unresolved inventory.
5. That any price, role, size, or latency filter should be added.

## 8. Decision

No real order is authorized and production remains **NO-GO**. The next valid
experiment is a realistic paper-fill/PnL study using the same five-share,
one-cent rule and the observed timing distribution, with explicit pending
coverage, cache disagreement, reconnect, queue, and fill assumptions. Do not
tune the copy rule from these 21 descriptive events.
