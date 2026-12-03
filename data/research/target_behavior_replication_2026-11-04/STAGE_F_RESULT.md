# Stage F Result — Conditional Two-Sided Passive Quote Replay

- **Date:** 2026-11-04
- **Status:** preregistered exploratory execution replay; not promotable.
- **Verdict:** **REJECTED** at the primary base-case gate.
- **Production:** NO-GO.
- **Protocol:** `STAGE_F_PROTOCOL.md`
- **Primary artifact:** `stage_f_two_sided_quote_2026-10-14_21/`
- **Reproducer:** `scripts/target_fill_copy_backtest.py --maker
  --two-sided-first-buy`
- **Tests:** `scripts/test_target_fill_copy_backtest.py`

## 1. Question

Stage B showed that the target's observed first side is better interpreted as a
fill outcome than a causal side decision. Stage F therefore tested the
corresponding behavioral model:

> At the target's first-entry time for each selected condition, quote both YES
> and NO passively, and let the public print stream determine which side fills
> first.

This is a conditional execution replay. The target supplies the selected
condition, entry time, and first size; it does not supply the side used by our
quotes.

## 2. Frozen protocol

- sample: 2026-10-14..21;
- signal: first target BUY per `(event, condition)`;
- 2,333 source first-buy requests;
- quote time: `t+30s`;
- quote price: current best bid for each side;
- quote size: target first size on each side;
- resting window: 8 hours, taken from the target's observed median time to the
  opposite BUY;
- fill source: direct SELL and complement BUY prints;
- queue/fill haircut: 25% of each public print, shared across all competing
  resting orders;
- no cancel/replace in the primary run;
- inventory: Stage C MERGE/CONVERSION rules;
- fees: zero base;
- unresolved positions: zero in `net_worst`.

## 3. Primary result

The two-sided expansion produced 2,102 quote requests with a causal book. All
2,102 had a valid book; 1,360 quote requests filled.

| metric | value |
|---|---:|
| source first-buy requests | 2,333 |
| quote requests with causal book | 2,102 |
| filled quote requests | 1,360 |
| maker fill events | 2,781 |
| events with fills | 344 / 346 |
| BUY cost | $3,290.90 |
| BUY shares | 6,962.84 |
| MERGE / BUY shares | 21.9% |
| CONVERSION actions | 85 |
| settlement coverage | 100.0% |
| top-5 event share | 11.0% |
| net worst | **-$158.77** |
| unit edge | **-2.28c/share** |
| event bootstrap 95% net | **[-$0.88, -$0.10]** |

The sample and coverage gates passed, but the economic gate failed:
`net_worst < 0` and the entire event bootstrap CI is below zero.

## 4. Protocol stop

The frozen protocol says to stop if the primary base case is negative. No fee
stress, slippage filter, alternate delay, quote offset, resting window, or
2026-10-22..24 extension was run after seeing this result.

## 5. Interpretation

### Supported

1. Quoting both sides at the current best bid is not sufficient to reproduce
   the target's economics.
2. The negative sign is not explained by copying the observed side: Stage F
   ignores that side.
3. The negative sign is not explained by a lack of fills: 1,360 quote requests
   filled and settlement coverage was 100%.
4. Static 8-hour quotes likely suffer from stale-price adverse selection; the
   target's cancel/replace and queue behavior remain unmodeled.

### Not supported

- no claim that two-sided quoting is a durable edge;
- no claim that the target's selected range or first-entry timing is causal;
- no claim that the target's queue position is replicable;
- no claim that MERGE or CONVERSION is alpha;
- no authorization for paper or live trading.

## 6. Decision

**Reject Stage F.** Do not tune the static quote policy on this sample. The next
valid execution experiment requires order lifecycle data: submissions,
cancels, replaces, queue position, and account-confirmed fills.

## 7. Reproduce

```bash
python3 scripts/target_fill_copy_backtest.py \
  --activity 'data/activity_windows/*.jsonl' \
  --ledger data/research/conversion_inventory_2026-11-01/ledger_all/ledger_events.jsonl \
  --prints data/tape/gt.jsonl --prints data/tape/trades.jsonl \
  --start-date 2026-10-14 --end-date 2026-10-21 \
  --output-dir data/research/target_behavior_replication_2026-11-04/stage_f_two_sided_quote_2026-10-14_21 \
  --delay-seconds 30 --maker --fill-fraction 0.25 --max-wait 28800 \
  --two-sided-first-buy
```
