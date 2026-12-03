# Handoff — cleanup complete, Rust refactor pending

- Cleanup status: **COMPLETE**.
- Working tree: clean; cleanup and research checkpoints pushed.
- The old weather-specific collector is no longer considered the final implementation.
- d40 and b272 raw tapes were deleted after preserving manifests, admission/replay evidence, and known SHA-256 values.
- Current target-taker/finalizer inputs (`gt*.jsonl`, `trades.jsonl`, `universe_hist.jsonl`) remain local because the unchanged protocol and PIT research still read them.
- Core collector focused tests: 290 passed.
- Preserved target research tests: 319 passed, 24 skipped.
- Rust WIP was moved outside the repository to `/Users/ww/Project/poly_weather_rust_wip_20261203`; it is not part of this clean tree.
- Next: freeze the generic Rust collector design and implement it without using the insufficient old weather-only tapes as the final dataset.

Boundary: private lifecycle/queue/fees `DATA_BLOCKED`; PnL `PNL_PENDING`; production `NO-GO`. No credentials read; no orders signed or submitted.
