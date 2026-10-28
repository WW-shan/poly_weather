# Drawdown attribution for the current candidate (2026-10-28)

> **2026-10-29 update:** this file explains the mark-to-market path.  It is
> not the primary cash-loss metric for a hold-to-settlement book.  The
> settlement-realized recomputation is in
> `../realized_drawdown_2026-10-29/README.md`.

## Question

Why do the b19/b21 windows show large maxDD while the aggregate candidate is
positive?  Is it one bad event/city, a real cost-basis loss, or a marking
artifact from stale books?

## Method

`scripts/drawdown_attribution.py` reconstructs the intraday marked equity of
the post-tickfix `b250_atcap3c` payloads using the frozen books and the same
300s fresh-book convention.  It reports three different marks:

- `maxdd_mkt_last_mid`: formal last-known-mid drawdown;
- `maxdd_mkt`: missing fresh books marked at 0.5 (flat/fallback);
- `maxdd_mkt_cost`: cost-basis drawdown (no mark-to-market).

## Results

| window | total | last-mid maxDD | flat maxDD | cost-basis maxDD | stale positions at trough |
|---|---:|---:|---:|---:|---:|
| b19 2x | +$85.44 | **$427.42 (8.55%)** | $1,114.38 (22.3%) | **~$0** | 34/37 |
| b21 2x | -$74.77 | **$187.64 (3.75%)** | $461.64 (9.23%) | $76.60 (1.53%) | 13/23 |

### b19

The formal last-mid drawdown is $427, but the cost-basis drawdown is zero:
the inventory is held to settlement and the intraday move is a mark, not a
realized loss.  The flat-mark $1,114 is an artifact: 34 of 37 positions had no
fresh book at the trough and were conservatively marked at 0.5.  The realized
window is still positive (+$85.44).

The loss is also not one city: Shanghai -$184.6, Chicago -$114.4, Denver
-$105.9, Wuhan -$85.6, Hong Kong -$80.2, Buenos Aires -$74.0, Beijing
-$72.5, Chongqing -$61.0.  A city filter fitted to this window would be
overfitting.

### b21

The formal last-mid drawdown is $187.64 and the cost-basis drawdown is
$76.60; the flat $461.64 is again inflated by missing fresh books.  The
window is negative (-$74.77) but the losses are broad: Tokyo -$199.7,
Chongqing -$75.0, Atlanta -$59.5, Istanbul -$27.5, Beijing -$26.0, Hong Kong
-$19.3, Houston -$12.6.  No single event explains the result.

## Read

- The headline maxDD is a **mark-to-last-mid** number, not cash loss.  The
  flat 0.5 fallback overstates it when books are stale.
- Do not add an intraday mark-based filter or a city blacklist from b19/b21;
  it would fit stale-book artifacts and a broad, non-concentrated loss.
- The real risk to control is terminal settlement / event concentration and
  inventory cost, not the next stale mark.  The current $5K test already has
  event caps and a $427 last-mid worst mark; that is the number to size
  against, not the $1.1K flat artifact.

Status: **diagnostic only; no strategy parameter changed; NO-GO for real money.**
