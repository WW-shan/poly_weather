# Stage Z — On-Chain Signal Latency

- **Date:** 2026-11-05
- **Status:** read-only live chain probe; completed.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_chain_signal_latency.py`
- **Breakdown:** `stage_z_chain_signal_latency_2026-11-05T0348Z/BREAKDOWN.json`
- **Output:** `stage_z_chain_signal_latency_2026-11-05T0348Z/`

## Scope

The probe watched CTFExchange `OrderFilled` logs for the target on Polygon,
decoded the target's token/side/role/fill, mapped tokens through the local
asset index, fetched the current CLOB book, and measured five-share copyability
within a strict one-cent adverse-slippage budget. No order was signed or
submitted.

## Result

- duration: 30 minutes;
- polls: **804**;
- errors: **0**;
- target BUY fill rows: **142**;
- unique transactions: **121**;
- unique conditions: **59**;
- mapped: **142/142**;
- copyable at 5 shares within 1c: **29/142 = 20.4%**;
- copyable unique transactions / conditions: **22 / 14**;
- orders submitted: **0**.

| metric | p50 | p90 | max |
|---|---:|---:|---:|
| chain detection age | **2.44s** | 4.95s | 7.73s |
| book timestamp minus block time | 2.10s | 4.44s | 8.44s |
| executable slippage vs target | 3.05c | 8.90c | 15.00c |

The minimum chain detection age was 0.60s. Every one of the 29 copyable rows
used a book snapshot timestamped at or after the target fill block; none of the
13 pre-block book snapshots was classified copyable. Book timestamps have
block-level, not transaction-level, precision, so this is a necessary but not
sufficient intra-block ordering check.

## Breakdown

| group | signals | copyable | rate |
|---|---:|---:|---:|
| all | 142 | 29 | 20.4% |
| YES | 54 | 8 | 14.8% |
| NO | 88 | 21 | 23.9% |
| target maker order | 126 | 25 | 19.8% |
| target taker order | 14 | 4 | 28.6% |
| cheap YES (<0.30) | 38 | 4 | 10.5% |
| target taker + cheap YES | 6 | 2 | 33.3% |

The six target-taker cheap-YES fills span four conditions, but both copyable
fills are two separate transactions on the same condition.
That is far too concentrated to support promotion.

Two additional rows show the target wallet as the event taker against another
maker's order. They are not target-signed orders and are reported separately
in the breakdown; neither was copyable.

## Activity-feed comparison

Stage Y and Stage Z share **23** exact target fills by
`(tx, condition, token, side, price, size)`.

| matched-fill metric | result |
|---|---:|
| Stage Y activity detection age p50 | **16.46s** |
| Stage Z chain detection age p50 | **3.42s** |
| chain speedup p50 | **11.19s** |
| copyable in Stage Y | 5/23 |
| copyable in Stage Z | 5/23 |

Faster detection alone did not increase copyability on the matched fills.
The target's fill already moved the book beyond the 1c budget in most cases.
This does not invalidate chain detection; it shows that latency is not the only
execution constraint.

## Decision

Chain detection is operationally viable and faster than the public activity
feed, but the live copyability rate is still only 20.4%. The cheap-YES taker
subset has only six observations. No strategy is promoted. Stage AA separately
tests the historical economics of the unfiltered taker cheap-YES signal.
