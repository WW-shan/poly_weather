# Research Ledger

Use a compact, durable ledger instead of chronological chat notes. Keep it in
the existing research package; do not create a second status authority.

## Research Contract

| Field | Required content |
|---|---|
| Decision | what choice this experiment enables |
| Layer | behavior / execution / economics / confirmation |
| Population | target rows, orders, conditions, and denominator hash |
| Visible subset | source, coverage, missingness checks |
| Windows | development and untouched confirmation dates |
| Decision time | exact timestamp rule and available data |
| Signal | deterministic entry rule, including rejects |
| Execution | limit, tick, size, depth, fee, queue, latency |
| Baselines | constant/majority/no-filter and incumbent |
| Primary metric | one named metric or gate |
| Secondary metrics | diagnostics that cannot replace the primary gate |
| Trial budget | maximum variants and total attempts |
| Stop rules | success, failure, blocker, resource ceiling |
| Prohibitions | no live orders, no holdout tuning, no post-hoc filters |
| Artifacts | expected paths and hashes |

## Hypothesis Queue

| ID | Mechanism | Prediction if true | Falsifier | Cheapest test | Status |
|---|---|---|---|---|---|
| H-001 |  |  |  |  | planned |

Retire stale hypotheses explicitly. Revisit a rejected idea only with a changed
premise, new data source, or materially different identification strategy.

## Trial Ledger

| ID | Parent | Hypothesis | Data slice | Command/config | Metric | Guard | Result | Verdict | Evidence |
|---|---|---|---|---|---|---|---|---|---|
| T-001 | baseline |  |  |  |  |  |  |  |  |

Count smoke, aborted, invalid, and partial attempts. Infrastructure failures are
not strategy evidence; they still consume budget and must be recorded.

## Parameter-Effect Map

| Parameter/decision | Tested range | Measured effect | Applicable slice | Interaction/limit | Confidence | Evidence |
|---|---|---|---|---|---|---|

Include null and harmful effects. Separate a measured effect from a suspected
mechanism. A map of what does not work is a successful research deliverable.

## Handoff

At a stopping boundary record:

- goal/mission identity and current cycle;
- incumbent artifact and its hash;
- active or pending run and where its output will land;
- complete trial count and resources consumed;
- strongest supported claim and its evidence boundary;
- unresolved blockers;
- exact next experiment and why it is the highest-information next step.
