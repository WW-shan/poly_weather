# Live pipeline implementation audit (2026-10-29)

Status: **implementation complete for dry-run/fake-exchange verification; no
real order has been sent; 120h forward gate not yet due.**

## Implemented live path

- official `polymarket` SDK signing/posting (not the archived client);
- post-only maker BUY reconciliation with sticky/partial-fill semantics;
- protective opposite-leg cancel on every confirmed or pending account trade;
- fallback to cancel-all-managed-orders with verification when the token-wide
  opposite-leg cancel fails; the fill cursor advances only after protection is
  confirmed;
- confirmed-fill booking only after CLOB `CONFIRMED` status;
- append-only JSONL ledger (`scripts/live_ledger.py`) with fsync, deterministic
  event IDs, duplicate suppression and partial-tail recovery;
- restart recovery of the trade cursor, including retry of fills whose
  protective cancel previously failed;
- startup reconciliation against wallet positions, account trades, open orders
  and activity; startup refuses OPEN positions/orders outside the managed-token
  scope;
- pending merge/redeem transactions are recovered from matching wallet activity
  or block new placement until confirmed, with a one-cycle post-recovery
  cooldown;
- merge complete sets with pre-merge cancellation and tx evidence;
- merge P&L prefers the wallet's `MERGEABLE` rows and then the confirmed
  wallet-activity amount; local inventory is only the fallback;
- redeem resolved markets after quoting, matching paper cycle order;
- settlement P&L recording from `REDEEMABLE` and `REDEEMABLE_LOST` positions
  every cycle; redeem remains rate-limited, and a failed settlement read blocks
  the next placement until recovery;
- operator SELL/flatten: cancel all selected-condition orders, confirm the
  cancel, then FAK/FOK SELL with a best-bid-minus-slippage floor;
- live flatten starts the order heartbeat and runs managed-order cancel/verify
  shutdown on exit;
- pUSD collateral guard: new BUY intents are capped to the live collateral
  balance, with `collateral_guard` ledger evidence.
- SDK 0.14 order heartbeat for any live mode; single-cycle live runs also
  cancel/verify managed orders before returning.

## 1K forward arm

- profile: `cap1000_atcap3c`
- paper state: `data/shadow_combined_cap1000_q25_low20_atcap3c_8095`
- paper PID at audit: `61544`
- official first nonzero quote: `2026-10-28T17:41:30Z`
- 120h due: `2026-11-02T17:41:30Z` (`2026-11-03 01:41:30 CST`)
- paper config fingerprint: PASS
- quote-plan parity: exact at every recorded snapshot (earlier 5/5 and 13/13;
  latest snapshot 0/0 because no eligible low-band quote was live at that
  instant), with missing/extra=0 and off-grid/undersized=0
- latest parity snapshot: `paper_live_parity_final_live_hardening.json`
- current fills at audit: 1 paper fill, 0 live fills

## Gate status

| gate | status |
|---|---|
| frozen profile matches | PASS |
| paper config/heartbeat | PASS |
| official forward start recorded | PASS |
| 120h forward gate | PENDING |
| `CONCLUSION_READY.symmetric_ready` | true |
| live unlock marker | absent |
| PRIVATE_KEY / POLY_FUNDER in this shell | unset |

Real BUY orders remain refused until the 120h marker, live unlock, explicit
operator authorization, account preflight and sign/probe checks.

## Verification performed

- `python3 -m pytest -q`: **769 passed** after the pending-transaction and
  merge-accounting hardening;
- `python3 -m py_compile scripts/*.py`;
- `bash -n deploy/preflight.sh`;
- `git diff --check`;
- fake-client tests for order/cancel/fill/restart/merge/redeem/sell, pending
  activity recovery, unmanaged wallet scope, settlement-read blocking, and a
  fill→merge-pending→recover→settlement→redeem→restart lifecycle;
- regression tests for a later pending merge not being masked by an older
  confirmation, wallet-activity merge amounts, and unledgered managed
  MERGE/REDEEM activity;
- regression tests for unknown pUSD not cancelling existing orders and for the
  verified cancel-all fallback after a failed opposite-leg cancel;
- settlement revisions replace earlier partial snapshots, and an auto-redeem
  without a ledger tx is only a warning when its settlement is already booked;
- read-only 1K dry run and exact combined-live-preview parity.

Fill-level live/paper parity is instrumented in
`scripts/live_parity_report.py`, but cannot be marked proven until the first
real confirmed fill exists.  The report also emits `cash_parity` (settlement +
merge + sell - fee estimate vs paper cash recomputed from the same start
time) and supports `--strict-cash`.

## Protocol collateral path

pUSD is the order collateral. Current Polymarket protocol documentation states
that merge/redeem also returns pUSD (the CTF adapter re-wraps released USDC.e
internally), so returned collateral can fund the next BUY cycle. The live desk
still re-reads the on-chain pUSD balance every cycle and stops new BUY quotes
when it is insufficient or unreadable; this is a finality/accounting guard, not
a permanent paper/live difference. See `docs/LIVE_PIPELINE.md`.

## Required next checks after operator credentials are supplied

```bash
python3 scripts/live.py --sign-check
python3 scripts/live.py --preflight
python3 scripts/live.py --probe-order          # dry-run
python3 scripts/live_combined.py --profile cap1000_atcap3c --audit-live
python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates
```

Do not run `--probe-order --live --confirm-live` or the live loop until the
operator explicitly authorizes the account, amount and start time.
