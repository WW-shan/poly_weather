# Combined live execution pipeline

The live desk is `scripts/live_combined.py`.  It is the real-money sibling of
`scripts/combined_shadow.py` and uses the official `polymarket` SDK.  Real
orders are disabled by default and require all operator gates below.

## What is covered

- shared quote planner with the paper desk (`combined_shadow.quote_combined`
  via `combined_live_preview`);
- post-only maker BUY orders and idempotent reconcile;
- strategy-owned token scoping derived from persisted quotes plus append-only
  ledger order/fill evidence; manual wallet orders and positions outside that
  scope are never merged, redeemed or used as quote inventory;
- official SDK batch submission (15 signed orders per HTTP request) with a
  single-order allowance-recovery fallback only for safe `not_enough_balance`
  rejections;
- protective cancellation of the opposite leg when a trade is detected;
- if the token-wide protective cancel fails, cancel all managed orders and
  verify the result before advancing the fill cursor; otherwise the cursor is
  held back and placement stays blocked;
- confirmed-fill detection from the account-trades feed;
- append-only JSONL ledger for intents, order responses, cancels, fills,
  position snapshots, final settlements, merge/redeem, sells and audit
  results;
- restart recovery of the trade cursor and idempotent fill booking;
- merge complete sets before new quoting, with pre-merge cancellation;
- record final settlements every cycle and redeem resolved positions after
  quoting; redeem transactions remain rate-limited, matching paper ordering;
  a failed settlement read blocks new quotes until a later read succeeds;
- final settlement books `REDEEMABLE` shares at exactly 1.0/share and
  `REDEEMABLE_LOST` at zero; it never uses an order-book mark or the data API's
  transient `current_value` as final cash P&L;
- operator-controlled `SELL`/flatten with pre-sell cancellation and a
  best-bid-minus-slippage floor, gross realized P&L, fee-rate evidence and
  post-sell position reconciliation;
- pUSD collateral guard: new BUY intents are capped to the wallet's available
  pUSD, and placement stops rather than relying on paper-only cash reuse;
- startup and on-demand reconciliation against wallet positions, account
  trades, open orders and activity; startup refuses OPEN positions/orders
  outside the persisted managed-token scope instead of silently ignoring them.
- pending merge/redeem transactions are reconciled from wallet activity when
  possible; otherwise new placement stays blocked until confirmation.
- order-heartbeat safety on live loops: SDK 0.14+ sends an authenticated
  heartbeat every four seconds; eight seconds without a success blocks new
  placement, and the server-side ten-second deadline is the crash cancel-all
  backstop.  Graceful exit also cancels and verifies managed orders explicitly.

It does not auto-sell positions.  The strategy remains hold-to-settlement; the
flatten command is an explicit risk-reduction operation.

## Default state and ledger

- Live state: `data/live_combined_state.json`
- Ledger: `data/live_combined_state_ledger.jsonl`

Override both with `--state-path` and `--ledger-path`.  The ledger is
append-only and fsynced on every event.  A partial final line from a crash is
truncated at startup; any malformed complete line aborts startup.

Stable identities:

- fills: CLOB trade id (or the economic fallback key);
- order responses: order id;
- merge/redeem: transaction hash where available;
- position snapshots: run id + cycle + phase.

Replaying the same event returns without appending a duplicate.

## Required gates for real BUY orders

`--live --confirm-live` additionally requires:

1. an explicit frozen `--profile`;
2. a matching live and paper configuration fingerprint;
3. a live paper heartbeat younger than five minutes;
4. the profile's official first-quote timestamp;
5. a PASS marker for the 120h forward gate;
6. `data/CONCLUSION_READY.json` with `symmetric_ready=true`;
7. `ALLOW_LIVE` or `POLY_ALLOW_LIVE=1`;
8. the single-process live lock;
9. a clean startup ledger/wallet reconciliation, no unmanaged OPEN wallet
   assets, and no unconfirmed merge/redeem transaction.

The 1K profile is `cap1000_atcap3c` and its paper state is
`data/shadow_combined_cap1000_q25_low20_atcap3c_8095`.

Live mode (loop or single cycle) requires the official
`polymarket-client>=0.14`; 0.13 lacks the order-heartbeat endpoint and is
refused by the deployment preflight.

## Read-only checks

```bash
python3 scripts/live_combined.py --profile cap1000_atcap3c --show-config
python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates
python3 scripts/live_combined.py --profile cap1000_atcap3c --audit-live
python3 scripts/live_parity_report.py \
  --ledger data/live_combined_state_ledger.jsonl \
  --state-dir data/shadow_combined_cap1000_q25_low20_atcap3c_8095
python3 scripts/live.py --preflight
python3 scripts/live.py --sign-check
python3 scripts/live.py --probe-order          # dry run
```

The parity report also exposes `cash_parity` (live realized settlement +
merge + sell - fee estimate vs paper merge/settle/sell cash recomputed from
the same ledger start time).  Add `--strict-cash` to make a cash mismatch exit
non-zero; the default remains a diagnostic until real fills make the
comparison meaningful.

`--audit-live` needs the authenticated wallet (set `PRIVATE_KEY`; set
`POLY_FUNDER` when the account uses a proxy/deposit wallet).  It is read-only
with respect to orders and appends only an `audit_result` event to the ledger.

The probe is the only test that submits an order; its dry run places nothing.
With `--live --confirm-live --probe-order` it places one far-from-mid
post-only BUY and immediately cancels it.

## Flatten / emergency exit

Dry-run the managed/weather positions:

```bash
python3 scripts/live_combined.py --profile cap1000_atcap3c --flatten
```

Target one condition:

```bash
python3 scripts/live_combined.py --profile cap1000_atcap3c \
  --flatten-condition 0xCONDITION
```

Real exit requires the live unlock and explicit confirmation:

```bash
POLY_ALLOW_LIVE=1 python3 scripts/live_combined.py \
  --profile cap1000_atcap3c --live --confirm-live --flatten
```

`--flatten-all` is the only mode that ignores the managed-token filter and
targets every OPEN wallet position.  `--flatten` without a condition uses the
persisted managed-token set.  Every selected condition is cancelled and the
cancel response must be fully confirmed before any SELL is sent.  SELL uses
FAK by default, `shares=position_size`, and
`min_price=max(tick, best_bid-slippage)`.  It never sells a book with no bid.
Confirmed SELL fills are booked as `sell_realized` with gross proceeds, cost
basis, P&L, the exchange-reported fee rate and a transparent fee estimate.
Live flatten also starts the order heartbeat and runs the same managed-order
cancel/verify shutdown path on exit; a failed shutdown returns non-zero.

## Reconciliation

`--audit-live` checks (and may append a recovered confirmation when the wallet
activity already proves a pending merge/redeem):

- every ledger-confirmed fill exists in the wallet trade feed with
  `CONFIRMED` status;
- every confirmed wallet trade in a managed token since the ledger started is
  booked in the ledger;
- the latest ledger position snapshot matches current OPEN positions;
- accepted/open orders are attributable to ledger evidence;
- merge/redeem/sell transaction hashes appear in wallet activity when the
  activity endpoint returns them.

Errors block live placement.  In particular, an unconfirmed merge/redeem is a
hard error even if it appears in the activity page; startup tries to append the
matching confirmation from activity first.  An OPEN order in the managed scope
without `order_accepted` ledger evidence is also a hard error.  API-lag
warnings do not block, but remain in the ledger as `audit_result` events.

## Order heartbeat and shutdown

In any `--live` mode, including a single non-loop cycle, the desk creates a
second authenticated SDK client for heartbeat traffic only.  The first accepted heartbeat enables API-key-wide
server-side timeout cancellation, so this desk must use a dedicated
Polymarket account/API key.  If the process is killed, the server attempts to
cancel all open orders after ten seconds.  Heartbeat timing is best effort and
is a backstop, not a substitute for explicit exits.

The heartbeat thread is serialized on one client.  A stale heartbeat blocks new
BUY placement but fill protection, merge, redeem and audit still run.  On a
graceful exit, `shutdown_cancel` cancels every open order whose asset is
in the persisted/ledger managed set, verifies the cancel response, then stops
the heartbeat.  `SIGTERM` and `SIGINT` request that same path.  `SIGKILL` or
host loss cannot run the graceful step; the heartbeat deadline remains the
final protection.  Deployment restarts wait 20 seconds, longer than the
10-second server cancel window.  A single-cycle `--live` run also performs the
same cancel/verify shutdown before returning; it cannot leave resting orders
behind merely because `--loop` was omitted.

## Paper/live parity status

Proven offline:

- identical tick, price, size, sleeve split and shared event-cap quote plan;
- identical post-only BUY intent and partial-fill sticky semantics;
- protective cancel happens before placement after a detected fill;
- merge/redeem ordering matches the paper cycle;
- deterministic fake-exchange order, cancel, fill, restart and flatten tests.
- startup scope refusal, pending merge/redeem placement blocking, and
  single-cycle heartbeat/shutdown tests.

Still requires real fills before it can be called fully proven:

- actual exchange fill price/partial-fill parity against the paper tape;
- real account-trade finality timing;
- real merge/redeem and pUSD payout latency;
- live cash/allowance reconciliation over a multi-cycle run.

The ledger is the source for that last check; do not claim fill-level parity
from quote-plan parity alone.

## pUSD collateral path

Polymarket v2 orders use **pUSD** as collateral.  Current Polymarket protocol
documentation states that merge and redeem return **pUSD** for both Protocol V2
and CTF/neg-risk positions; the CTF collateral adapter re-wraps released
USDC.e internally.  The returned collateral is therefore immediately usable
for new BUY orders and follows the same compounding path as the paper desk.

Do not rely on an old assumption that merge/redeem pays USDC.  The authoritative
source is the current protocol documentation (Positions & Tokens: merge/redeem
to pUSD) and the SDK's merge/redeem route, not historical notes in this repo.

`run_cycle` reads the pUSD collateral balance every cycle and caps new BUY
intents to it.  If the planner wants more than the available pUSD, it drops
those intents (planner order preserved) and records a `collateral_guard` event.
If the balance is unknown it places no new BUY orders and does not reconcile
(cancel/replace) existing orders on a transient read failure.  A known zero
balance trims the target to zero, so stale managed BUY orders are cancelled.
Fills, merge, redeem and protective cancels continue in both cases.

Operationally, watch `collateral_usd` and `cash_guard_ok` in the cycle JSON.
When `cash_guard_ok` is false, inspect the pUSD balance and any pending
merge/redeem finality before expecting new quotes.  The guard is a safety check
against stale or unavailable collateral data, not a permanent live/paper
strategy difference.
