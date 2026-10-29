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
- an order accepted by the exchange is never treated as absent merely because
  the local ledger could not persist its result.  The desk cancels that exact
  `order_id`, verifies it left the open-order view across the settle window,
  and falls back to a token-scoped cleanup only if the exact-id cancel cannot
  be proven.  The cycle still fails closed even when cleanup succeeds;
- protective cancellation of the opposite leg when a trade is detected;
- if the token-wide protective cancel fails, cancel all managed orders and
  verify the result before advancing the fill cursor; otherwise the cursor is
  held back and placement stays blocked;
- cancellation is never skipped just because a ledger write fails.  The desk
  performs the exchange cancel, verifies the affected order ids are no longer
  in the open-order listing, and keeps placement blocked when the durable
  evidence could not be written;
- an ambiguous batch (lost/timeout/short response) always runs the
  token-scoped cleanup cancel even when the `order_batch_error` ledger append
  fails.  The same cleanup applies to the single-order fallback and the
  allowance-retry path.  If cleanup or its ledger evidence cannot be confirmed,
  the cycle fails closed instead of retrying and risking a duplicate order.
  Because open-order visibility can lag the POST response, the cleanup checks
  a short settle window (up to about two seconds) before concluding that no
  accepted order exists, then rechecks after cancellation;
- confirmed-fill detection from the account-trades feed;
- the account-trades poll uses the official Unix-timestamp `after` filter from
  the oldest non-terminal cursor; pending rows hold that cursor back, so
  out-of-order confirmations are not lost as history grows;
- the ledger is also a cursor floor for a pending trade that disappears from
  one account-trades poll.  Its normalized row is replayed idempotently, its
  opposite quote is protected again, and placement stays blocked until the
  feed shows `CONFIRMED` or `FAILED`;
- pre-fill guard writes and the pending-transaction read are not allowed to
  skip the authoritative fill pass.  A failed guard append or unknown pending
  state keeps the block in memory, prints the failure, and still runs fill
  detection and protective cancellation before the cycle exits;
- maker fills are attributed to this wallet's own `maker_orders` slice before
  token scoping or ledger booking.  On a maker row the top-level `size`,
  `side`, `asset_id` and `outcome` describe the taker; the owned economic fill
  comes from slices whose `maker_address` or `owner` matches the funder.  The
  slice's `matched_amount`, `price`, `side`, `asset_id` and `outcome` are used
  because a mint can fill our maker order on the opposite outcome.  Missing,
  malformed or conflicting owned slices fail closed; they are never guessed;
- every incremental context load stamps the newest local book timestamp.  In
  live mode a tape older than `PM_MAX_BOOK_AGE_S` (default 600s, based on the
  recorder's observed 140-300s cadence) cancels this desk's managed orders and
  blocks new placement.  A failed stale-tape cancel blocks merge/redeem as
  well.  The cycle JSON reports `tape_fresh`, `tape_age_s` and
  `tape_latest_ts`; dry-run reports the same values without sending anything;
- an authenticated user-stream wake-up (`UserSpec`) shortens fill detection
  latency: a trade event, a `MATCHED` order event, or a positive
  `size_matched` wakes the desk immediately.  Fill protection runs before the
  book-tape context load, so the protective cancel is not delayed by the large
  local tape.  The websocket is only a wake-up signal: the account-trades feed
  remains authoritative, a dropped stream falls back to the 30-second poll, and
  `--no-fill-ws` disables the stream explicitly;
- websocket events also carry a protection-only signal (asset, side, size,
  price, event id).  The desk cancels the opposite quote and blocks placement
  immediately, then waits for the REST account-trade row to cover that exact
  order/trade id before clearing the guard.  A websocket event never books P&L;
  if REST never confirms it, the desk stays blocked instead of guessing;
  a failure to append the `fill_signal_guard` ledger event does not skip the
  protective cancel; the desk performs the cancel first, then stays blocked;
- a pending `MATCHED`/`MINED` trade blocks new placement until it reaches
  `CONFIRMED`; opposite orders that would make the pair cost exceed
  `1 - min_edge` are cancelled immediately, while pair-cap-safe opposite orders
  may remain resting exactly as the paper `cap_ok` rule allows;
- a protective cancel does not itself prove a pending trade is finished.  On
  restart the fill cursor remains pinned at that pending trade until a later
  `fill_confirmed` or `trade_failed` event exists; once the trade confirms, the
  pending event no longer pins the cursor and the normal out-of-order recovery
  path can book it;
- a failed protective cancel blocks placement, merge and redeem for that cycle;
  the desk does not state-change while an unsafe opposite order may still rest;
- after a confirmed fill, the desk verifies the fill is visible in the current
  wallet position view before placing the next quote; a lagging data API keeps
  placement blocked and the fill cursor uncommitted until the position appears,
  so the same fill is re-checked next cycle instead of being silently skipped;
- append-only JSONL ledger for intents, order responses, cancels, fills,
  position snapshots, final settlements, merge/redeem, sells and audit
  results;
- restart recovery of the trade cursor and idempotent fill booking;
- merge complete sets before new quoting, with pre-merge cancellation;
- on-chain relayer waits are bounded to 15 seconds instead of the SDK default
  of 200 seconds (`100 x 2s`).  A slower merge/redeem remains a pending ledger
  event, blocks new placement, and is recovered from wallet activity on a
  later cycle rather than freezing fill protection for minutes;
- after a merge attempt and before the next placement, the authoritative
  account-trades pass runs again.  A fill that arrived while the chain
  transaction was pending therefore gets its protective opposite-leg cancel
  and wallet-position reflection check before any new quote is sent;
- condition-wide pre-cancel for merge, redeem and flatten is not considered
  confirmed unless both the exchange cancel and its ledger request/result are
  durable.  A confirmed exchange cancel with a failed ledger write blocks the
  dependent on-chain operation; the cancel itself is still performed;
- merge re-reads pUSD immediately after chain confirmation and verifies the
  merged pair is gone from the wallet position view; a failed or lagging merge
  blocks placement rather than quoting from stale inventory;
- record final settlements every cycle and redeem resolved positions after
  quoting; a newly booked settlement is redeemed in the same cycle so returned
  pUSD is available as soon as the chain confirms it.  The periodic redeem
  rotation remains a fallback for an earlier failed redeem; a failed settlement
  read blocks new quotes until a later read succeeds;
- final settlement books `REDEEMABLE` shares at exactly 1.0/share and
  `REDEEMABLE_LOST` at zero; it never uses an order-book mark or the data API's
  transient `current_value` as final cash P&L.  The SDK's
  `REDEEMABLE_LOST` value is a filter, not the row's reported status, so the
  desk queries the lost filter first and prevents an overlapping row from being
  booked as a win;
- every resolved condition is redeemed, including a zero-payout losing leg;
  otherwise the losing CTF token would remain in the wallet forever and live
  inventory would never match paper's zeroed position.  A failed redeem is
  retried on the next cycle; a confirmed redeem is skipped until a later
  settlement revision proves a new residual leg exists;
- settlement revisions are tracked per held leg.  A later snapshot with fewer
  rows after a winning leg is redeemed cannot replace the complete final
  settlement with a residual-only loss; a genuinely new losing leg is added to
  the cumulative cost/payout, not substituted for the prior win;
- operator-controlled `SELL`/flatten with pre-sell cancellation and a
  best-bid-minus-slippage floor, gross realized P&L, fee-rate evidence and
  post-sell position reconciliation;
- pUSD collateral guard: new BUY intents are capped to the wallet's available
  pUSD, and placement stops rather than relying on paper-only cash reuse;
- live startup seeds only the paper arm's `_mid_hist` market history (not its
  positions/orders), so the stable-3h q gate starts from the same evidence as
  the continuously running paper arm.  An empty paper history remains empty
  rather than being replaced by a different prewarm;
- preflight reads both the CLOB collateral balance and the on-chain pUSD
  `balanceOf(wallet)`; a CLOB balance above the on-chain balance fails the
  check, so the live cash guard cannot silently overstate usable collateral.
  For a live profile with a required collateral amount, an RPC/unknown
  approval or balance read fails closed instead of declaring the account ready;
- startup and on-demand reconciliation against wallet positions, account
  trades, open orders and activity; startup refuses OPEN positions/orders
  outside the persisted managed-token scope instead of silently ignoring them.
  Resolved `REDEEMABLE`/`REDEEMABLE_LOST` legs are scope-checked too, so a
  manual resolved leg cannot be left permanently unredeemed while the desk
  claims live/paper parity;
  If any startup step fails before the loop begins (scope check, trade
  baseline, fill recovery, settlement read, state save, or audit), the desk
  cancels its managed resting orders before re-raising.  Unmanaged wallet
  assets are never touched;
- first-run trade baseline starts at the oldest non-terminal
  `MATCHED`/`MINED`/`RETRYING` trade and marks only terminal history as seen;
  an older pending trade can therefore confirm later without being skipped;
- startup fill recovery deliberately leaves the fill cursor uncommitted; the
  first loop cycle re-detects the same fill and advances it only after the
  wallet position view reflects the change;
- pending merge/redeem transactions are reconciled from wallet activity when
  possible; otherwise new placement stays blocked until confirmation.
- an ambiguous merge/redeem SDK submission (transport loss, connection loss,
  timeout, 408/409 or 5xx) is recorded as pending, not failed.  Because no tx
  hash is available, it is auto-recovered only when wallet activity shows
  exactly one later MERGE/REDEEM for the same condition within one hour with
  a tx hash;
  otherwise it keeps placement blocked for operator audit.  Clear 4xx,
  signing, input-validation and terminal on-chain failures remain terminal
  and retryable;
- a terminal on-chain revert is recorded as `*_failed`, not as an eternal
  pending transaction.  The next cycle can retry from fresh wallet balances;
  timeouts and unknown submission outcomes remain pending and block placement.
- order-heartbeat safety on live loops: SDK 0.14+ sends an authenticated
  heartbeat every four seconds; eight seconds without a success blocks new
  placement, and the server-side ten-second deadline is the crash cancel-all
  backstop.  Graceful exit also cancels and verifies managed orders explicitly.
  If the heartbeat cannot be established at startup, managed orders are
  cancelled before the process exits.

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
10. the paper runtime cadence and operations: 30s cycle, redeem rotation 40,
    and merge/redeem both enabled.  `--no-merge`/`--no-redeem` are rejected in
    live mode because they would silently diverge from the paper arm.

The 1K profile is `cap1000_atcap3c` and its paper state is
`data/shadow_combined_cap1000_q25_low20_atcap3c_8095`.

Live mode (loop or single cycle) requires the official
`polymarket-client==0.14.0`; 0.13 lacks the order-heartbeat endpoint and is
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

`cash_balance_parity` compares the live pUSD balance delta with the paper cash
flow delta over the same `--since` interval, not with paper's absolute
cumulative cash.  This matters when live starts after the paper arm has already
bought inventory.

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
FAK by default, floors the share quantity to the CLOB's 2-decimal precision,
and uses an on-grid minimum price derived from
`max(tick, best_bid-slippage[, explicit_min_price])`.  The minimum is rounded
up to the market tick so an explicit user floor is never violated; a floor
above the best bid aborts that leg instead of dumping below the requested
price.  It never sells a book with no bid.  Post-sell reconciliation treats a
remainder smaller than the exchange minimum as unsellable dust (reported in
`dust_remaining`) and still fails when a sellable remainder exists.
Confirmed SELL fills are booked as `sell_realized` with gross proceeds, cost
basis, P&L, the exchange-reported fee rate and a transparent fee estimate.
An ambiguous SELL submission (for example a transport timeout after the SDK
may already have posted it) triggers the same token-scoped cleanup/verification
used by BUY placement and never reports success.  A matched SELL whose
on-chain settlement waiter times out, or whose trade row is still
`pending`/`failed`, also makes the command return non-zero.
Live flatten also starts the order heartbeat and runs the same managed-order
cancel/verify shutdown path on exit; a failed shutdown returns non-zero.

## Reconciliation

`--audit-live` checks (and may append a recovered confirmation when the wallet
activity already proves a pending merge/redeem):

- every ledger-confirmed fill exists in the wallet trade feed with
  `CONFIRMED` status, and its asset, condition, side, price, size and tx hash
  match the wallet row exactly;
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

## External implementation review

Reviewed on 2026-10-29 against the installed official `polymarket==0.14.0`
SDK, public GitHub repositories and their actual source/tests:

The full source-level review, including newer low-latency clients and
weather-specific projects, is in
[`docs/EXTERNAL_PROJECT_REVIEW.md`](EXTERNAL_PROJECT_REVIEW.md).  In
particular, the official SDK's activity pagination was verified, NautilusTrader
was reviewed for snapshot-gated book recovery, `polymm` was reviewed as a
real-money post-mortem on adverse selection and residual legs, and
`polyfill-rs` was reviewed for exchange timestamp/hash provenance.  The
weather-only projects were used as research checks, not as live-execution
references.

- [`jake-owen-p/polymarket-boilerplate`](https://github.com/jake-owen-p/polymarket-boilerplate)
  (MIT): confirmed that a maker trade's top-level size is the taker total and
  that fills must be read from our own `maker_orders` slice; also reviewed its
  heartbeat and explicit quote-rail/kill-switch patterns.
- [`axsxyz/polymarket-lp-bot`](https://github.com/axsxyz/polymarket-lp-bot)
  (MIT): reviewed its async SDK facade, smart order diff, fill watermark,
  scoring monitor and inventory reconciliation.  The async transport is useful
  for scale, but the current 30s desk cadence is not latency-bound; the
  existing synchronous SDK calls remain simpler and safer.
- [`warproxxx/poly-maker`](https://github.com/warproxxx/poly-maker) (MIT,
  actively used): reviewed heartbeat handling, REST reconciliation, quote
  sizing and shutdown behavior.
- [`tfrmma/prediction-market-maker`](https://github.com/tfrmma/prediction-market-maker)
  (MIT): reviewed EIP-712 signing, startup cancel, reconciliation and
  kill-switch structure.
- [`tosmart01/poly-web3`](https://github.com/tosmart01/poly-web3): reviewed
  proxy/deposit-wallet split/merge/redeem handling.  The implementation
  confirms that proxy-wallet operations must not be sent as EOA contract calls.
- [`mbordash/DRADIS`](https://github.com/mbordash/DRADIS) (AGPL-3.0): reviewed
  its ghost-first deployment posture, 50ms decision loop and multi-strategy
  isolation.  It is a useful architecture reference, but its code is not
  copied; this repository is not relicensed.
- [`WW-shan/PolyHermes`](https://github.com/WW-shan/PolyHermes) (MIT): reviewed
  the existing Kotlin real-money path for SELL FAK pricing, tick validation,
  2-decimal share flooring, position revalidation, relayer-based redeem and
  on-chain receipt checks.  Its SELL precision/tick rules are reflected in the
  Python flatten path; its multi-wallet/UI architecture is not imported.
- [`WW-shan/poly_strategy`](https://github.com/WW-shan/poly_strategy) (MIT):
  reviewed the CLOB v2 order submission and partial/unknown-fill
  reconciliation.  It is useful as an independent signing cross-check, but it
  does not contain the full cancel/merge/redeem live lifecycle.

One community claim is deliberately **not** adopted: `get_orders_scoring`
reports reward eligibility, not whether an order is still live.  A legitimate
order can be non-scoring because of spread, size or reward-program rules.  Live
cancel verification therefore continues to use a successful cancel response
plus the authenticated open-order view, and any unresolved/unknown state blocks
new placement.  If the open-order view is stale, the desk fails closed rather
than treating a scoring boolean as proof of cancellation.

## Order heartbeat and shutdown

In any `--live` mode, including a single non-loop cycle, the desk creates a
second authenticated SDK client for heartbeat traffic only.  It explicitly
reuses the main client's `ApiKeyCreds`; creating a second client without those
credentials could mint or derive a different L2 key and leave the heartbeat
cancel-all outside the order-owning key.  The first accepted heartbeat enables API-key-wide
server-side timeout cancellation, so this desk must use a dedicated
Polymarket account/API key.  If the process is killed, the server attempts to
cancel all open orders after ten seconds.  Heartbeat timing is best effort and
is a backstop, not a substitute for explicit exits.

In live loop mode the desk also creates a third authenticated client for the
user event stream.  That client only subscribes and reads events; all order,
cancel, merge, redeem and sell calls stay on the main client.  A stream failure
never blocks the polling path.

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

Loop-mode shutdown uses the same nonzero-exit rule as a single cycle: if the
managed cancel is not confirmed, the process exits with status 2 even though
the heartbeat remains the final server-side backstop.

## Paper/live parity status

Proven offline:

- identical tick, price, size, sleeve split and shared event-cap quote plan;
- identical post-only BUY intent and partial-fill sticky semantics;
- protective cancel happens before placement after a detected fill;
- maker fills use only our own wallet slice, including opposite-outcome mints;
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

The fill-finality, fill-reflection and merge-reflection guards are deliberately
stricter than the paper desk.  Paper applies fills and merges synchronously;
live waits for the authoritative wallet view when the data API lags.  This can
pause live quoting for a cycle, but it prevents a cancelled opposite leg from
being recreated from stale inventory.  It is a safety difference, not a change
to the quote strategy.

Dry-run inventory defaults to the selected profile's paper state directory;
pass `--no-shadow-state` only for an explicit empty-portfolio rehearsal.  Use
`--preflight` for a read-only account approval/collateral check before live
startup.  For `cap1000_atcap3c` it requires at least **$1,000 pUSD**, matching
the profile's exposure cap.  The official SDK env names `POLYMARKET_PRIVATE_KEY` and
`POLYMARKET_DEPOSIT_WALLET` are accepted as aliases for this repo's
`PRIVATE_KEY` and `POLY_FUNDER`.

## pUSD collateral path

Polymarket v2 orders use **pUSD** as collateral.  Current Polymarket protocol
documentation states that merge and redeem return **pUSD** for both Protocol V2
and CTF/neg-risk positions; the CTF collateral adapter re-wraps released
USDC.e internally.  The returned collateral is therefore immediately usable
for new BUY orders and follows the same compounding path as the paper desk.

Do not rely on an old assumption that merge/redeem pays USDC.  The authoritative
source is the current protocol documentation (Positions & Tokens: merge/redeem
to pUSD) and the SDK's merge/redeem route, not historical notes in this repo.

`run_cycle` reads the pUSD collateral balance and the open-order snapshot every
cycle.  A resting BUY reserves `(original_size - size_matched) * price` against
that balance.  The cash planner uses the same snapshot as `reconcile`, counts
open BUY orders outside this desk's managed token set, and does not double-count
a managed target order that will remain resting.  Stale managed orders are
cancelled by `reconcile` before placement, so their reservation is freed rather
than charged to the new target.

If the planner wants more than the remaining pUSD, it drops those intents
(planner order preserved) and records a `collateral_guard` event with
`resting_buy_usd`, `unmanaged_resting_usd`, `available_for_target`, and
`cash_reserved`.  If the balance or open-order snapshot is unknown, it places no
new BUY orders and does not reconcile (cancel/replace) existing orders on a
transient read failure.  A known zero balance trims the target to zero, so stale
managed BUY orders are cancelled.  Fills, merge, redeem and protective cancels
continue in both cases.  The same guard is applied even when the caller does not
supply a ledger object; an unknown balance or order snapshot is never treated as
unlimited cash.

Operationally, watch `collateral_usd` and `cash_guard_ok` in the cycle JSON.
When `cash_guard_ok` is false, inspect the pUSD balance and any pending
merge/redeem finality before expecting new quotes.  The guard is a safety check
against stale or unavailable collateral data, not a permanent live/paper
strategy difference.
