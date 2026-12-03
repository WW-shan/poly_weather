# Stage O — Maker Quote Topology Audit

- **Date:** 2026-11-05
- **Status:** descriptive execution audit; not a PnL strategy.
- **Verdict:** confirms a majority maker branch and a material taker branch,
  but public snapshots cannot recover order placement or queue priority.
- **Production:** NO-GO.
- **Reproducer:** `scripts/target_maker_quote_audit.py`
- **Tests:** `scripts/test_target_maker_quote_audit.py`

## 1. Question

Stage L showed that copying target BUY fills as taker orders loses. The next
question was whether the target's observed fill price sits at the bid, inside
the spread, or at/through the ask, and whether that differs for on-chain
maker versus taker transactions after role correction.

## 2. Protocol

- sample: 2026-10-26..2026-11-03;
- signal: first target BUY per `(event, condition)`;
- 2,506 window-first signals;
- pre-fill snapshot: latest book at or before the signal, max age 300s;
- post-fill snapshot: first book at or after the signal, max wait 300s;
- same-side best bid/ask classification;
- on-chain role join from `order_role_audit_2026-11-05_corrected/first_buy_all_complete2.json`;
- no PnL estimate and no threshold optimization.

## 3. Coverage

- pre-fill valid quotes: **1,653 / 2,506 = 66.0%**;
- post-fill valid quotes: **1,674 / 2,506 = 66.8%**;
- pre-fill valid quote age: median **80s**, p90 **144s**, max **299s**;
- post-fill valid quote wait: median **79s**, p90 **146s**, max **297s**;
- 853 pre-fill and 832 post-fill signals had no valid causal snapshot.

The missing one-third is a book-sampling limitation, not a fill observation
problem.

## 4. Results

### Pre-fill price relative to same-side book

Among the 1,653 valid pre-fill snapshots:

| classification | count | share |
|---|---:|---:|
| below bid | 283 | 17.1% |
| at bid | 656 | 39.7% |
| inside spread | 337 | 20.4% |
| at ask | 309 | 18.7% |
| above ask | 68 | 4.1% |

So **56.8%** were at or below the contemporaneous best bid and **22.8%**
were at or above the ask. The latter is consistent with stale snapshots or an
order that was placed before the quoted ask moved, not with a taker-only
interpretation.

### By on-chain role

| role | signals | pre valid | at/below bid | inside spread | at/above ask |
|---|---:|---:|---:|---:|---:|
| maker | 1,512 | 924 | 74.4% | 23.1% | 2.6% |
| taker | 658 | 404 | 6.4% | 17.6% | 76.0% |
| missing role | 336 | 325 | 69.5% | 16.3% | 14.2% |

The corrected roles show two distinct execution branches: maker signals are
overwhelmingly at or below the bid, while taker signals are overwhelmingly at
or above the ask. There is no separate `both` group after reclassification;
the exchange-as-taker marker identifies a target-signed `takerOrder`.

### Fresh-book maker subset

For maker-role signals with a pre-fill book no older than 30 seconds:

- 168 valid signals;
- **81.0% at or below bid**;
- **64.3% exactly at bid**;
- 16.7% inside spread;
- 2.4% at or above ask.

This is the cleanest descriptive support for passive maker fills.

### Post-fill snapshots

Among valid post-fill snapshots:

- 37.4% at/below bid;
- 46.3% inside spread;
- 16.3% at/above ask.

After the fill, the target's price is more often inside the new spread,
consistent with the fill having consumed or changed the touch.

## 5. Interpretation

### Supported

1. The target's first BUY fills split into a majority passive-maker branch and
   a material aggressive-taker branch.
2. Fresh-book maker fills cluster at or below the best bid.
3. Taker fills cluster at or above the ask; a delayed taker copy is therefore
   structurally mismatched with the maker branch.
4. The taker branch must not be relabeled as maker behavior or merged into a
   maker-only execution claim.

### Not supported

- exact order placement time;
- queue position or priority;
- cancel/replace behavior;
- a claim that a snapshot-relative classification is causal at the moment the
  target originally placed the order;
- any positive PnL claim.

## 6. Decision

Stage O is **descriptive only**. It explains why Stage L's taker-copy result was
negative, but it does not authorize a maker strategy. The missing object is the
order lifecycle and queue state, which Stage Q then investigated on-chain.

## 7. Artifacts

- `stage_o_maker_quote_topology_corrected_2026-10-26_11-03/README.md`
- `stage_o_maker_quote_topology_corrected_2026-10-26_11-03/result.json`
- `stage_o_maker_quote_topology_corrected_2026-10-26_11-03/signals.jsonl`
- `scripts/target_maker_quote_audit.py`
- `scripts/test_target_maker_quote_audit.py`
