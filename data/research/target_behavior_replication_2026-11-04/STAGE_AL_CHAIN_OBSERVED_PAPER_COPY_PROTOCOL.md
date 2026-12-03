# Stage AL — Chain-Observed Target BUY Paper Copy Protocol

- **Date:** 2026-11-06
- **Status:** preregistered read-only forward execution experiment.
- **Production:** NO-GO / no real money / no leverage.
- **Reproducer:** `scripts/target_chain_paper_copy.py`
- **Tests:** `scripts/test_target_chain_paper_copy.py`

## Question

> If we observe every target BUY fill from complete on-chain `OrderFilled`
> logs, can a fixed five-share taker copy still execute within one cent of the
> target's fill price and produce a repeatable forward subset?

This is deliberately **not** a maker-queue replication claim. The signal
arrives after the target transaction is mined. It tests the executable
chain-observed branch, not the target's unobservable maker lifecycle.

## Fixed signal

- target wallet: `0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d`;
- CTFExchange `OrderFilled` logs only;
- every decoded target BUY fill, regardless of role, price, side, or event;
- deduplication by `(tx, log_index)`;
- poll interval: 2 seconds;
- no pending-feed dependency and no outcome-based signal selection.

## Fixed execution

- paper size: **5 shares**;
- order type: FOK;
- detection book: official CLOB `/book` for the target token;
- limit: visible best ask + **one tick**, capped at 1;
- reject if limit minus target fill price > **1 cent**;
- consume shared displayed depth across paper orders;
- fee: Weather taker fee `shares * 0.05 * price * (1-price)`, rounded per
  level to five decimals;
- hold all filled paper positions to verified settlement;
- no merge, conversion, redemption, sell, leverage, or real order.

## Fixed output schema

The run writes:

- `SIGNALS.jsonl` — every observed target BUY and its paper attempt;
- `PAPER_FILLS.jsonl` — only filled paper attempts, compatible with
  `target_paper_copy_settlement.py`;
- `UNIVERSE.jsonl` — condition/token/leg mapping;
- `SUMMARY.json` and `README.md` — counts and boundaries;
- `SHA256SUMS` — artifact manifest.

The artifact intentionally uses the condition as the fallback event key because
the on-chain fill log does not contain the Gamma event slug. PnL per condition
is exact; event grouping can be improved later from metadata without changing
fills.

## Run plan

1. Run a short smoke to validate RPC, log decoding, book fetch, and artifact
   compatibility.
2. If the smoke is clean, run the formal fixed **8-hour** probe at 2-second polling.
3. Settle only from official CLOB outcomes after markets close.
4. Report all fills, resolved-only PnL, unresolved cost, and concentration.
5. Do not tune size, price cap, role, side, event, or outcome after seeing the
   result.

The existing 100-fill / 95%-settlement evidence gates are reporting standards,
not entry filters. A sample below those gates can be reported but cannot be
promoted.

## Boundaries

- No order is signed or submitted.
- No live account credentials or private keys are read.
- The target's maker queue is not observed.
- A post-fill copy cannot recover the target's maker fill priority.
- A positive result would still require independent forward confirmation.
