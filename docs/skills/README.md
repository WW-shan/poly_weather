# Research Skills

## Project-specific skill

`target-behavior-research/` is the canonical, versioned skill for the target
wallet replication study. It is symlinked into the local Codex skill directory
as `$target-behavior-research` so the repository copy remains the source of
truth.

It supports both bounded one-off research and an explicitly started
**continuous mode**: a durable goal plus a file-backed mission ledger that keeps
advancing, recording, and replanning until the declared effect is achieved or a
real stop condition is reached. Continuous mode does not ask for confirmation
after every experiment.

It enforces:

- recover-before-act;
- behavior → execution → economics → confirmation;
- frozen target denominator and decision-time data;
- preregistration, full trial accounting, and one-use holdouts;
- `DATA_INCOMPLETE` and other non-verdict states;
- no live orders and no autonomous PnL optimization;
- bounded autoresearch only for engineering or deterministic metrics;
- goal completion only after the declared evidence passes.

See `target-behavior-research/SKILL.md` and its `references/` directory.

## Installed reference skills

The following external skills are installed under `~/.codex/skills/` for
on-demand review. Their source content is not vendored here.

| Skill | Source |
|---|---|
| `ml4t-research-operator` | [ml4t/skills](https://github.com/ml4t/skills) |
| `ml4t-backtest-overfitting` | ml4t/skills |
| `ml4t-data-leakage` | ml4t/skills |
| `ml4t-lookahead-bias` | ml4t/skills |
| `ml4t-point-in-time` | ml4t/skills |
| `ml4t-causal-identification` | ml4t/skills |
| `ml4t-walk-forward-cv` | ml4t/skills |
| `ml4t-purging-embargo` | ml4t/skills |
| `ml4t-cpcv` | ml4t/skills |
| `ml4t-deflated-sharpe` | ml4t/skills |
| `ml4t-transaction-costs` | ml4t/skills |
| `ml4t-cost-model` | ml4t/skills |
| `auto-research` | [dzhng/skills](https://github.com/dzhng/skills) |
| `define-goal` | [openai/skills](https://github.com/openai/skills) |

`ml4t` is Apache-2.0. `auto-research` is MIT. `define-goal` is part of the
OpenAI curated skill set and ships with its upstream license.

The `codex-autoresearch` controller was deliberately not installed. It creates
and reverts Git commits and is safe only in a clean, isolated worktree with a
deterministic engineering metric, not as a strategy-profit optimizer.
