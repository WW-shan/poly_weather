# Continuous Research Loop

This is the execution protocol for a durable, goal-backed research mission. It
combines `auto-research`'s hypothesis loop with the target-replication evidence
gates. It is activated only when the user explicitly asks to keep researching
until a stated outcome is reached.

## 1. Mission Contract

Before the first experiment, create a mission record from the user's exact
request. Resolve ambiguity once; do not re-ask after every cycle.

Required fields:

| Field | Meaning |
|---|---|
| `requirement` | user's requirement, preserved verbatim |
| `effect` | observable result that means the work is done |
| `evidence` | commands/artifacts that prove the effect |
| `layer` | behavior / execution / economics / confirmation |
| `scope` | target wallet, markets, dates, data sources |
| `allowed_actions` | read-only analysis, backtests, permitted data fetches, etc. |
| `prohibited_actions` | live orders, credentials, destructive writes, unapproved collectors |
| `primary_metric` | one decision metric; secondary metrics are diagnostics |
| `baselines` | fixed comparisons, including simple/no-signal baselines |
| `trial_budget` | total attempts and per-cycle cap |
| `resource_budget` | wall clock, runtime, disk, network, or token limits if supplied |
| `confirmation` | untouched holdout or forward-evidence rule |
| `stop_rules` | success, scientific terminal, blocker, and user-stop conditions |

If `effect` or `evidence` is not testable, ask one focused question before
starting. Do not invent a soft target such as "research enough."

## 2. Goal Binding

When the user explicitly starts continuous mode:

1. Call `get_goal`.
2. If an active goal already matches the mission, continue it.
3. If no goal exists, call `create_goal` with the measurable objective and
   verification evidence. Do not set a token budget unless the user supplied
   one.
4. If an active goal conflicts, stop and ask whether to finish or replace it.
5. If goal tools are unavailable, use the file ledger and resume on the next
   user turn; state that cross-turn automatic continuation is unavailable.

Never create a goal for status-only, design-only, or ordinary coding work.
Never mark a goal `paused` on your own. Mark it `complete` only when the effect
and evidence checks actually pass. Mark it `blocked` only after the same genuine
external blocker has repeated for at least three consecutive goal turns and no
useful alternative remains.

## 3. Durable Directory

Use a UTC-stamped directory under the canonical research package:

```text
data/research/target_behavior_replication_2026-11-04/
  continuous/<mission-slug>_<UTC>/
    MISSION.md
    STATE.json
    LEDGER.jsonl
    HYPOTHESES.tsv
    TRIALS.tsv
    PARAMETER_EFFECTS.tsv
    FINDINGS.md
    NEXT_ACTION.md
    HANDOFF.md
    artifacts/
```

`STATE.json` must include:

```json
{
  "schema": "target_research_state_v1",
  "mission_id": "slug_20261106T000000Z",
  "goal_id": "",
  "status": "RUNNING",
  "cycle": 0,
  "incumbent": null,
  "current_hypothesis": null,
  "next_action": "",
  "progress_signature": "",
  "no_progress_cycles": 0,
  "same_blocker_cycles": 0,
  "budget_used": {},
  "last_checkpoint_utc": ""
}
```

Append one JSON object to `LEDGER.jsonl` per meaningful event: mission start,
baseline, hypothesis selected, experiment start, result, audit, checkpoint,
replan, completion, and blocker.

## 4. One Cycle

1. **Recover.** Read mission, state, ledger, findings, next action, latest status,
   active goal, and actual process/artifact state.
2. **Check stop conditions.** If the effect passes, complete. If the user
   stopped, stop. If a new action would exceed approved scope, wait for the user.
3. **Select.** Choose the highest information-per-cost hypothesis that
   discriminates a real mechanism. Read relevant `ml4t-*` skills and the latest
   failed traces before changing code or parameters.
4. **Freeze.** Record the exact hypothesis, prediction, falsifier, data slice,
   command, config, and budget before execution.
5. **Execute.** Run the smallest valid experiment. Preserve the incumbent and
   all raw output. Never silently patch a failed run.
6. **Validate.** Recompute metrics from raw artifacts. Use an independent audit
   where the claim is material. Classify partial/blocked/invalid honestly.
7. **Record.** Update `TRIALS.tsv`, `PARAMETER_EFFECTS.tsv`, `FINDINGS.md`,
   `STATE.json`, and `NEXT_ACTION.md` before the next cycle.
8. **Decide.** Continue, change mechanism, complete, or block. Do not ask the
   user whether to continue after every experiment.

## 5. Progress And Replanning

A cycle counts as progress only if it resolves a material uncertainty, adds a
verified artifact, improves a preregistered metric, or eliminates a live
hypothesis with evidence. Infrastructure retries and repeated no-op runs do not
count.

If three cycles produce no progress:

- inspect failure traces and matched baselines;
- search prior work/literature or a materially different data source;
- change the mechanism, not merely the parameter;
- narrow the problem to the next decision;
- record a replan event.

Do not loop over the same parameter family indefinitely. A new direction must
alter the premise, identification strategy, or data source.

## 6. Continuation And Stopping

Continue automatically while all of the following hold:

- the mission is still active;
- the current action remains inside approved scope;
- no hard resource ceiling has been reached;
- there is a concrete next experiment;
- the evidence path is not exhausted.

Stop immediately when:

- the effect and evidence pass;
- the user pauses/stops;
- the user must authorize an out-of-scope or irreversible action;
- the same genuine blocker has persisted for three goal turns;
- the budget is exhausted;
- the only remaining action would fabricate or weaken evidence.

At every stop, leave `HANDOFF.md` containing incumbent, current evidence, exact
next action, blockers, budget used, and the stop reason.

## 7. Start Prompt

The user can start a mission with:

```text
Use $target-behavior-research in continuous mode.

Requirement: <what to achieve>
Effect: <observable success condition>
Allowed: <read-only data, backtests, permitted data fetch, etc.>
Prohibited: <live orders, credentials, destructive actions, etc.>
Budget: <cycles/time/resources, optional>
Continue until the effect is achieved or a defined stop condition is reached.
```

The agent should translate this into `MISSION.md`, create the goal if authorized,
initialize the ledger, and begin with the baseline rather than a broad sweep.
