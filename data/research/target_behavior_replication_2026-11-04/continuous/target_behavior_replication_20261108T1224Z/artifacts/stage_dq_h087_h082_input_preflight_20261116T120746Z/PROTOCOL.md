# Stage DQ — H-082 Input Preflight Before the One-Use Evaluator

**Status:** metadata-only preflight tool complete; live H-073 artifact correctly
blocked  
**Production:** NO-GO  
**Orders / signatures / credential reads:** 0 / 0 / 0  
**H-073 activity row contents read:** No

## Question

Can a metadata-only preflight detect every structural reason the H-082/T-137
evaluator must not consume its one-use forward sample, without evaluating
behavior, PnL, settlement or outcomes?

## Hypothesis

**H-087**: a preflight that checks coverage receipts, terminal-proof kinds,
window data hashes, Stage CJ prior hash, universe page hashes, book presence and
evaluator code freeze will return `ready=false` on the current pre-close H-073
artifact and `ready=true` on a structurally complete synthetic artifact.

## Scope

- `ACTIVITY_WINDOWS.jsonl` metadata and window file hashes.
- `UNIVERSE_SNAPSHOTS.jsonl` page hashes.
- `BOOK_SNAPSHOTS.jsonl` / `BOOK_SNAPSHOT_ATTEMPTS.jsonl` presence.
- `PREREG.json` Stage CJ hash.
- H-082 code-freeze hashes.
- No activity JSON parsing, no outcome/PnL/settlement read, no evaluator run.

## Gates

1. Synthetic complete artifact returns `ready=true`, 12/12 checks.
2. Synthetic schema-v5 legacy window returns `ready=false`.
3. Missing universe page returns `ready=false`.
4. Current H-073 artifact returns `ready=false` and names the legacy/gap reasons.
5. Focused tests pass; full suite passes.

## Prohibitions

- No H-073 activity row parsing or outcome inspection.
- No evaluator execution.
- No live order, signature or credential read.
- No claim that the current pre-close artifact is evaluator-ready.

## Output

- `PREFLIGHT_ORIGINAL_H073.json` — metadata-only result on the live pre-close
  artifact.
