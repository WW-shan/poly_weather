# H-070 — Offline `live_combined` Execution-Readiness Matrix

- **Status:** PLANNED; frozen before matrix execution.
- **Layer:** execution / engineering readiness.
- **Production:** NO-GO.
- **Orders submitted / signed / credentials read:** 0 / 0 / 0 by design.
- **Network:** denied for the pytest child process by `offline_guard/sitecustomize.py`.
- **Exchange:** synthetic, stateful fake clients only.

## Question

Does the current `live_combined` and support code expose measurable,
fail-closed semantics for every offline-testable part of the live path before
capital or credentials are involved?

## Required scenarios

| ID | Required behavior |
|---|---|
| S01 | Dry-run / pre-client fail-closed behavior |
| S02 | Submit path and accepted-order identity |
| S03 | Cancel and cancel/replace behavior |
| S04 | Partial fill and order-state transition semantics |
| S05 | Conversion intent, cancellation, single-use and lifecycle |
| S06 | Merge/redeem inventory and cash deltas |
| S07 | Post-operation reconciliation and cash parity |
| S08 | Price, size, tick and rounding semantics |
| S09 | Account-attested fee source and unresolved-fee blocking |
| S10 | Capital, authorization, inventory and event risk caps |
| S11 | Heartbeat, stale-state and alert/fail-closed monitoring |
| S12 | Restart/reconnect, ambiguous submission, duplicate protection and recovery |

Each scenario is mapped to exact existing pytest node IDs in
`SCENARIO_MANIFEST.json`. Tests may support more than one scenario; execution is
deduplicated while scenario mapping remains explicit.

## Frozen matrix gate

The run passes only when all of the following hold:

1. All 12 required scenario IDs exist and reference at least one node ID.
2. Every referenced node ID is collected and passes.
3. No referenced test is skipped, xfailed, errored or absent.
4. The independent audit recomputes every scenario result from JUnit XML.
5. All frozen source and test hashes match.
6. The network guard records zero attempted internet connections.
7. No prohibited branch appears in the selected node IDs.
8. Every external prerequisite not exercised offline is named explicitly.

Failure of any item is preserved. A test failure is a valid matrix verdict and
is not repaired by dropping the test after observing it.

## Prohibited routes

- No 27-arm, target-v4, merge-only/conversion-only, static/dynamic maker or
  overlapping maker experiment is rerun.
- No PnL, Sharpe, win-rate or strategy selection is computed.
- No credentials, signing, real client construction for live mode, real order
  submission, or funded-account operation is permitted.
- No gate may be weakened after execution.

## External prerequisites (not satisfiable offline)

| ID | Required external resource | Effect if absent |
|---|---|---|
| X01 | Funded trading account, scoped credentials, exchange permissions | Real submit/cancel/fill E2E remains `EXTERNAL_BLOCKED` |
| X02 | Live exchange connectivity, clock/RTT and rate-limit observations | Real reconnect and acceptance behavior remains `EXTERNAL_BLOCKED` |
| X03 | Account-attested fills and fees | Funded fee/PnL parity remains `EXTERNAL_BLOCKED` |
| X04 | Maker queue priority and cancel-replace acknowledgement | Queue/fill causality remains `DATA_BLOCKED` |
| X05 | Wallet-attested final positions and funded redeem/merge receipts | Funded inventory/redeem reconciliation remains `EXTERNAL_BLOCKED` |
| X06 | Official settlement outcome and cash receipt | Funded economics remains `PNL_PENDING` or `EXTERNAL_BLOCKED` |

## TDD sequence

1. Freeze this protocol and preregistration.
2. Write `test_matrix_contract.py` before the manifest.
3. Run it once; the missing-manifest failure is preserved as `TDD_RED.txt`.
4. Add the frozen manifest and runner without changing existing production code.
5. Run the contract green as `TDD_GREEN.txt`.
6. Execute the matrix exactly once.
7. Run `audit_matrix.py` independently against JUnit XML and the manifest.

## Resource bounds

- Wall-clock limit: 300 seconds for the matrix child.
- Expected peak RSS: below 1 GiB; no swapping.
- Disk output target: below 5 MiB.
- No collector, watchdog, paper process or launchd job is started.

## Decision

A pass yields `OFFLINE_EXECUTION_SEMANTICS_SUPPORTED_EXTERNAL_E2E_BLOCKED`.
It does not establish exchange acceptance, queue position, funded fees, target
economics, strategy profitability, or live readiness.
