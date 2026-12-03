# Stage AD — Pre-Signal Book Copyability Diagnostic Protocol

- **Registered:** 2026-11-05, before Stage AD feature distributions were computed.
- **Status:** causal descriptive diagnostic; production **NO-GO**.
- **Promotion authority:** none.

## Question

For the frozen Stage AA/AB unfiltered taker cheap-YES signals, which
information observable before the target fill distinguishes requests that
remain copyable after 5s from requests whose liquidity disappears?

This is not a strategy search. It adds no gate, threshold, model, or order path.

## Fixed samples

- early: Stage AB `2026-10-14..2026-10-26`;
- late: Stage AA `2026-10-27..2026-11-03`;
- signals: the exact `selected_signals_unfiltered.jsonl` from each sample;
- copy stratum and target economics: the canonical Stage AC artifact.

No signal is added, removed, or reweighted.

## Pre-signal book construction

For each target signal, use the latest observed book row at or before the
target order `signal_ts`, with a maximum age of **300 seconds**.

Rules:

- a normal book row may be used at `book_ts <= signal_ts`;
- an empty-book tombstone means no pre-book, never fall through to an older row;
- no future row may be used;
- missing pre-book remains missing;
- `book_age = signal_ts - pre_book_ts`.

The pre-book is descriptive evidence of the last observable quote, not a claim
that the old quote remained executable at the target fill.

## Fixed features

Numeric features, computed only from the pre-signal book and target signal:

```text
pre_book_age
pre_yes_bid
pre_yes_ask
pre_yes_bid_sz
pre_yes_ask_sz
pre_yes_mid
pre_spread
target_size
target_notional
target_size_to_pre_ask_sz
target_notional_to_pre_ask_notional
signal_price_gap_to_pre_ask
signal_price_gap_to_pre_mid
signal_price_gap_to_pre_bid
days_to_event
ladder_position
```

Definitions:

```text
pre_yes_mid = (pre_yes_bid + pre_yes_ask) / 2
pre_spread = pre_yes_ask - pre_yes_bid
target_notional = target_size * signal_price
target_size_to_pre_ask_sz = target_size / pre_yes_ask_sz
target_notional_to_pre_ask_notional =
    target_notional / (pre_yes_ask_sz * pre_yes_ask)
signal_price_gap_to_pre_ask = signal_price - pre_yes_ask
signal_price_gap_to_pre_mid = signal_price - pre_yes_mid
signal_price_gap_to_pre_bid = signal_price - pre_yes_bid
```

No denominator near zero is imputed; the feature is missing unless the
denominator is strictly positive and finite.

## Fixed labels

Use Stage AC's 5s copy fill rows:

- `COPY_FILLED_REQUEST`: target request has at least one copy fill;
- `BOOK_MATCHED_UNFILLED`: Stage AC post-5s book exists but no copy fill;
- `NO_POST_BOOK`: no Stage AC post-5s book.

The label is future relative to the pre-book and is used only for descriptive
comparison, never as an input gate.

## Fixed metrics

For each window and numeric feature:

1. count, missing count/rate, mean, p10, p50, p90;
2. distributions separately for `COPY_FILLED_REQUEST` and unfilled requests;
3. standardized mean difference:
   `(mean_filled - mean_unfilled) / pooled_sd`;
4. rank AUC for `COPY_FILLED_REQUEST` vs unfilled;
5. Spearman correlation with `copy_fill_ratio` where both are present;
6. early/late sign replication of SMD and Spearman correlation.

Also report:

- pre-book coverage and age distribution per window;
- feature distributions by the three fixed strata;
- target net/unit by pre-book coverage and copyability stratum, for context
  only;
- no quantile-based gate or selected subset.

## Interpretation rules

- Same-direction early/late association is only a candidate for future
  preregistered research.
- A feature that predicts copyability but does not survive forward testing is
  not a gate.
- If pre-book size/depth ratios do not explain copyability, the next technical
  path is pre-inclusion transaction/order observation, not another price filter.
- No result from Stage AD can authorize paper/live trading.
