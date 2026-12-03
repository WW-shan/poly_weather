# Stage AC — Target-vs-Copy Attribution Protocol

- **Registered:** 2026-11-05.
- **Status:** post-hoc diagnostic; production **NO-GO**.
- **Promotion authority:** none.

## Post-hoc disclosure

Stage AA and Stage AB already fixed the signal, execution, outcome, and result
of the unfiltered cheap-YES branch. A brief exploratory calculation of target
economics was also inspected before this protocol was frozen. Stage AC is
therefore an explanatory attribution, **not** a preregistered confirmatory
test and cannot promote a strategy.

The protocol freezes the final formulas, strata, outputs, and audit so the
reported decomposition is reproducible and cannot drift after seeing results.

## Fixed samples

| label | signal window | Stage AA/AB 5s output |
|---|---|---|
| early | `2026-10-14..2026-10-26` UTC | `stage_ab_unfiltered_taker_cheap_yes_delay5_2026-10-14_10-26/` |
| late | `2026-10-27..2026-11-03` UTC | `stage_aa_unfiltered_taker_cheap_yes_delay5_2026-10-27_11-03/` |

Each sample uses its existing:

- `selected_signals_unfiltered.jsonl`;
- raw `orders.jsonl`, `fills.jsonl`, and exact outcome union named in
  `result.json`;
- raw causal book/empty-book/universe metadata;
- frozen `AUDIT_UNFILTERED.json`.

No signal is added, removed, reweighted, or re-filtered.

## Frozen economics

### Target actual

For every selected signal, sum the actual source-order shares and cost from the
corrected order lifecycle and the target-owned fill fees. For each YES leg:

```text
resolved payout = shares       if condition resolved YES
                = 0            if condition resolved NO
unresolved worst payout = 0
net worst = payout - source cost - source fee
unit worst = net worst / shares
```

Unresolved best-case payout is retained for completeness but is not used to
claim a win.

### Copy

Re-run the existing frozen Stage AA/AB copy protocol at the primary 5s delay:

- first causal book at or after execution, max wait 300s;
- ask + 1 tick, max 1c adverse slippage;
- displayed depth shared per `(condition, side, book timestamp)`;
- target observed share cap;
- select-only, zero MERGE/CONVERSION;
- fee 0 primary.

Recomputed requests, fills, shares, cost, net, coverage, request coverage, and
effective-outcome hash must match both the Stage AA/AB `result.json` and
`AUDIT_UNFILTERED.json`.

### Exact-fill target-price counterfactual

For each actual copy fill, hold the **same copy share quantity** and same
resolved outcome, but execute at the mapped target signal VWAP and charge the
source order's actual fee per share:

```text
target-price net = size * payout_unit - size * target_vwap
                   - size * target_fee_per_share
copy net          = size * payout_unit - size * copy_price       # copy fee=0
price-gap cost    = size * (copy_price - target_vwap)
fee credit        = size * target_fee_per_share
execution gap     = copy net - target-price net
                  = fee credit - price-gap cost
```

Unresolved fill payout is zero in this worst-case counterfactual.

## Fixed target strata

All strata are based on causal availability, never outcomes.

1. `FULL`: all selected target signals.
2. `COPY_FILLED_REQUESTS`: target signals that produced at least one copy fill.
3. `BOOK_MATCHED_UNFILLED`: target signals with a causal book but no copy fill.
4. `NO_BOOK`: target signals with no causal book within the frozen wait.
5. `UNFILLED`: union of strata 3 and 4.
6. `COPY_FILLED_CONDITIONS`: all selected target orders in conditions where at
   least one copy fill occurred, including orders from other requests.

Strata 2, 3, and 4 must form an exact, disjoint partition of `FULL`.
`COPY_FILLED_CONDITIONS` is a separate condition-level view and is not added to
that partition.

## Outputs

The canonical directory must contain:

- `RESULT.json` — early/late summaries, exact-fill counterfactual, strata,
  daily decomposition, source hashes, and checks;
- `TARGET_SIGNALS.jsonl` — one row per selected target signal with actual
  economics and causal stratum labels;
- `COPY_FILLS.jsonl` — one row per recomputed copy fill with target mapping and
  exact-fill counterfactual;
- `SOURCE_AUDIT.json`, `AUDIT.json`, `README.md`, `RUNBOOK.md`, and
  `SHA256SUMS`.

## Interpretation rules

The diagnostic answers only:

1. Is the full target-selected action set profitable in each window?
2. On the exact requests the copy actually fills, is target actual economics
   already negative?
3. How much of copy-minus-target is explained by same-fill execution price and
   fees versus different share/outcome composition?
4. Do strata 2–4 partition arithmetic and event-level concentration reconcile?

No threshold, city, date, price bin, inventory context, book feature, or
outcome stratum may be promoted from this diagnostic. Any next strategy must be
separately preregistered on forward-only, live-observable data.
