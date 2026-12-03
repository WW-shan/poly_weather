# Autoresearch Policy

Autoresearch is an optimization controller. It does not decide what is
scientifically valid. This policy overrides a generic autoresearch skill when
they conflict.

## Allowed

- test-failure count, compile/type errors, warnings;
- deterministic replay errors and schema validation failures;
- memory, CPU, latency, runtime, and data-pipeline cost;
- reconstruction error on a frozen development sample when the confirmation
  sample is untouched and the behavior metric was preregistered;
- documentation or tooling improvements with an explicit regression guard.

## Forbidden

- direct PnL, Sharpe, win-rate, profit-factor, or "find a winning strategy"
  optimization;
- simultaneous search over signal, filter, size, price, and exit rules;
- modifying evaluator code, holdout data, frozen manifests, or settlement data;
- using smoke or partial runs as optimization evidence;
- starting collectors, live probes, or network experiments without explicit
  authorization;
- committing into a dirty worktree that already contains unrelated research
  deletions or unarchived evidence.

## Safe Engineering Loop

1. Use a separate clean worktree.
2. Declare one metric, one baseline, one target, one command, one timeout, and
   an allowlisted path set.
3. Run the unchanged baseline and save raw output.
4. Add a regression guard that passes at baseline.
5. Test one coherent hypothesis at a time.
6. Keep or revert based on the measured result.
7. Log every attempt, including failures and out-of-scope errors.
8. Stop on target, ceiling, error, or explicit external blocker.
9. Review the final diff and report retained and discarded changes separately.

## Research Loop

For target behavior or economics, use a **designed experiment**, not an
unbounded optimizer:

- recover the evidence state;
- write the hypothesis and falsifying observation;
- freeze one sample and one evaluator;
- run the smallest discriminating trial;
- audit the result;
- record the parameter-effect map and negative result;
- choose the next experiment only after interpretation.

The deliverable is not a leaderboard. It is a map of what was learned, what
failed, and what remains unidentified.
