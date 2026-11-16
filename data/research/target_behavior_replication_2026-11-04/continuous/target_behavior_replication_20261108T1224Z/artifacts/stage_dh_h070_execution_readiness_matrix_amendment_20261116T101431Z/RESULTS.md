# H-070 Results

- **Verdict:** `OFFLINE_EXECUTION_SEMANTICS_SUPPORTED_EXTERNAL_E2E_BLOCKED`
- **Lifecycle:** `COMPLETE`
- **Production:** `NO-GO`
- **Matrix result:** 12/12 scenarios passed; 74/74 unique tests passed.
- **Independent audit:** 24/24 checks passed.
- **Network attempts:** 0; outbound internet connects were denied and logged.
- **Orders / signatures / credential values:** 0 / 0 / 0.
- **PnL computed:** no.
- **Production code changed by this experiment:** no.

## Scenario matrix

| Scenario | Mapped tests | Result |
|---|---:|---|
| S01 dry-run / pre-client fail-closed | 6 | PASS |
| S02 submit | 3 | PASS |
| S03 cancel and cancel/replace | 7 | PASS |
| S04 partial fill / order state | 6 | PASS |
| S05 conversion intent and lifecycle | 5 | PASS |
| S06 merge/redeem inventory and cash deltas | 6 | PASS |
| S07 post-operation reconciliation and parity | 8 | PASS |
| S08 price/size/tick/rounding | 6 | PASS |
| S09 fee source / unresolved fee | 8 | PASS |
| S10 risk caps | 7 | PASS |
| S11 heartbeat / stale-state monitoring | 8 | PASS |
| S12 restart/reconnect/ambiguous/duplicate recovery | 10 | PASS |

The mapped-test counts sum above 74 because a regression can support more than
one scenario. The runner deduplicates execution and the audit recomputes the
mapping from frozen node IDs.

## Important evidence

- The full recovery test drives the real `live_combined.run_cycle` path against
  a stateful synthetic exchange through pending fill protection, confirmed
  booking, placement, cancel verification, merge, settlement, redeem and
  restart/reconciliation.
- Conversion tests exercise cancellation before conversion, single-use plan
  blocking, ambiguous submission, restart recovery, same-cycle conversion to
  merge, and exact synthetic NO/YES/cash deltas.
- Fee tests distinguish `ACCOUNT_TRADE`-attested fees from missing attestation;
  the latter yields `DATA_BLOCKED` rather than an estimated PnL.
- Dry-run tests create no live client, while authorization, inventory, tick,
  quote, cash, heartbeat and stale-state failures block placement.
- Duplicate protection is tested both through deterministic ledger natural keys
  and restart cursor recovery.

## Resource result

- Matrix elapsed: 31.16 s of pytest time; 31.34 s wall clock.
- Pytest child peak RSS: 106,594,304 bytes = 101.656 MiB.
- Outer `/usr/bin/time -l` swaps: 0.
- Artifact disk growth during execution: 47,964 bytes, below the 5 MiB bound.
- No collector, watchdog, paper runner or launchd process was started.

## What this does not prove

- It does not prove Polymarket server acceptance, latency, rate-limit behavior or
  live reconnect behavior.
- It does not observe maker queue priority, cancel acknowledgement timing, real
  fills or adverse selection.
- It does not prove account-attested fees, wallet final positions, funded merge
  or redeem receipts, official settlement cash, or funded cash parity.
- It does not validate target behavior, target economics or any profitable
  strategy.
- It does not move production from `NO-GO`.

The remaining external blockers are named in `SCENARIO_MANIFEST.json` and
`SUMMARY.json`. Their presence is expected and does not invalidate the offline
matrix.
