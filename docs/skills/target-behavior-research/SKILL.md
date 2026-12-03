---
name: target-behavior-research
description: Use when starting, resuming, auditing, or continuously advancing target-wallet behavior replication, copyability, or economics research in poly_weather until a measurable objective is achieved, including requests to keep researching, keep recording, or not stop until the effect is reached. Do not use for one-off code edits, environment cleanup, or live order submission.
metadata:
  short-description: Durable autonomous target-behavior research
  version: "2.0.0"
---

# Target Behavior Research

## Mission

Reconstruct what the target wallet observably does, test whether that action
path is reproducible, and determine whether it survives realistic execution and
economics. MERGE and CONVERSION are inventory operations, not standalone alpha;
never invent a merge-based strategy and call it behavior replication.

The evidence order is non-interchangeable:

1. **Behavior** — action path and selection replicated;
2. **Execution** — fills, depth, queue, latency, and rejects are causal;
3. **Economics** — costs, settlement, concentration, and unresolved inventory;
4. **Confirmation** — untouched preregistered out-of-sample evidence.

## Start Every Turn

1. Locate the repository root containing
   `data/research/target_behavior_replication_2026-11-04/`.
2. Read the newest `RESEARCH_STATUS_*.md`, research README, archive summary,
   prior-experiment audit, cleanup boundary, active `continuous/*/STATE.json`,
   `LEDGER.jsonl`, and `NEXT_ACTION.md`.
3. Reconcile those records with actual processes, files, hashes, and the current
   goal. Conversation memory is not evidence.
4. Pick one mode below. Do not stop at "I read the files and here is a summary"
   when the user has authorized an active continuous mission.

## Modes

| Mode | Use when | Output |
|---|---|---|
| `recover` | status, "where are we", review | evidence, blockers, exact next action |
| `design` | new hypothesis or protocol | preregistration; no execution |
| `continuous` | user asks to keep researching/recording until effect | running goal-backed loop |
| `audit` | reproduce or challenge a claim | independent checks and verdict |
| `tooling` | optimize memory/runtime/tests/replay machinery | engineering metric loop |
| `interpret` | decide what a completed result means | verdict and next valid experiment |

## Continuous Mode

Activate this mode only when the user explicitly asks for ongoing research and
supplies, or can be asked once to supply, a measurable effect. Do not require
the user to say "continue" after each experiment.

At mission start:

1. Read `references/continuous-loop.md`.
2. Preserve the requirement and success evidence in `MISSION.md`.
3. Establish the approved scope: read-only operations, backtests, permitted data
   fetches, no live orders, and any resource budget.
4. Use `get_goal`; create a durable goal only when no matching goal exists and
   the user explicitly requested continuous work. Never set a token budget
   unless the user supplied one.
5. Initialize the durable research directory and ledger under the canonical
   research package.
6. Run the baseline, record it, and start the smallest informative experiment.

Each cycle must:

- recover the mission, goal, ledger, and actual artifacts;
- check success, user-stop, blocker, and budget conditions;
- select one highest-information hypothesis with a falsifiable prediction;
- freeze the data slice, evaluator, command, and trial count;
- execute the smallest valid test and preserve all failures;
- validate raw artifacts and record the evidence boundary;
- update the ledger, parameter-effect map, findings, state, and next action;
- continue automatically when the mission is still active and in scope.

Do not ask "should I continue?" after each cycle. Do not restart a completed or
invalidated branch. If three cycles make no progress, change the mechanism,
inspect literature/prior failures, or narrow the decision; logging another
parameter variation is not progress.

## Goal And Stop Discipline

Use the goal tools exactly as their contracts require:

- `complete` only when the user's effect and evidence checks pass;
- `blocked` only after the same genuine external blocker has repeated for at
  least three consecutive goal turns with no useful alternative;
- `paused` only when the user explicitly asks to pause;
- never create a goal for status-only or design-only work;
- if goal continuation is unavailable, write `HANDOFF.md` and resume from the
  same state on the next user turn.

Stop and ask only when:

- success criteria are genuinely untestable;
- an action falls outside approved scope;
- a credential, live order, destructive write, or irreversible external action
  would be required;
- the user stops or changes the requirement;
- the same blocker remains after three goal turns and alternatives are
  exhausted.

Otherwise, continue until the effect is achieved or a declared stop condition is
met. "No result yet" is not a stop condition.

## Invariants

- **Read-only research.** No live order signing, submission, credentials,
  leverage, or production action. Live trading is outside this skill.
- **Decision-time data only.** Verify availability timestamps and point-in-time
  state, not just filenames.
- **Target denominator first.** Separate the full target population from the
  observer-visible subset; report coverage and missingness selection.
- **Observed behavior is not causal intent.** Side, `k`, and conversion bits may
  be fill outcomes.
- **Preregister before running.** Freeze hypothesis, sample, features, gates,
  trial count, stop rules, and prohibited post-hoc changes.
- **Log every attempt.** Smoke, aborted, invalid, partial, and failed runs stay
  visible.
- **Holdout is one-use.** Confirmation data cannot be used for tuning.
- **Execution is causal.** Respect shared depth, fees, tick/rounding, queue,
  latency, stale cache, partial receipts, and unresolved inventory.
- **Partial is not a verdict.** Missing required outputs means `DATA_INCOMPLETE`.
- **Economics is last.** PnL requires official settlement, all-in cost,
  unresolved bounds, event clustering, and concentration.

Use `references/evidence-gates.md` for the exact gate checklist.

## Evidence States

Use `SUPPORTED`, `DESCRIPTIVE`, `DATA_BLOCKED`, `DATA_INCOMPLETE`,
`PNL_PENDING`, `REJECTED`, `INVALIDATED`, and `NO-GO` with their documented
meanings. Never upgrade a state because a partial result looks favorable.

## Autoresearch

`auto-research` supplies hypothesis-queue and parameter-effect discipline.
Generic autoresearch may optimize engineering metrics such as memory, latency,
test failures, or deterministic replay error. It is forbidden as an autonomous
PnL, Sharpe, win-rate, or "find a profitable strategy" optimizer.

Read `references/autoresearch-policy.md` before allowing any loop to modify code.
Use a clean worktree for tools that commit/revert, one metric, one path
allowlist, a regression guard, bounded iterations, and explicit approval for a
background process.

## Durable Records

Use `references/continuous-loop.md` and `references/research-ledger.md`. Every
mission must keep:

- `MISSION.md` — requirement, effect, evidence, scope, prohibitions, budget;
- `STATE.json` — goal id, status, cycle, incumbent, next action, blockers;
- `LEDGER.jsonl` — append-only event history;
- `HYPOTHESES.tsv` and `TRIALS.tsv` — every planned and attempted experiment;
- `PARAMETER_EFFECTS.tsv` — measured positive, null, and harmful effects;
- `FINDINGS.md` and `NEXT_ACTION.md` — current evidence and next move;
- `HANDOFF.md` — recoverable state at every turn boundary;
- run artifacts under a UTC-stamped directory with hashes and audit.

Use `references/artifact-contract.md` for run-level files. Never create an empty
summary or a happy-path log to make a run look complete.

## Communication

Lead with the effect status: achieved, still running, blocked, or incomplete.
State the evidence layer reached, what changed since the last cycle, the exact
next experiment, and the remaining budget. Report negative and null findings;
they are valid research results.

## References

- `references/continuous-loop.md` — start, cycle, goal, state, stop, and resume;
- `references/evidence-gates.md` — behavior, execution, economics, confirmation;
- `references/research-ledger.md` — contract, hypothesis queue, trial ledger,
  parameter-effect map, handoff;
- `references/artifact-contract.md` — required run files and completion states;
- `references/autoresearch-policy.md` — allowed and forbidden autonomous loops;
- `references/project-map.md` — canonical project documents and scripts.

**REQUIRED BACKGROUND:** use `define-goal` once when starting an ambiguous
mission; use `ml4t-point-in-time`, `ml4t-lookahead-bias`, `ml4t-data-leakage`,
`ml4t-causal-identification`, and the validation/cost skills when relevant.
Record which skill changed a research decision.
