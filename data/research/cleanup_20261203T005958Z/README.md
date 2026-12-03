# Cleanup Audit — 2026-12-03

## Result

- Working tree is clean and pushed.
- Old collector/recorder/sweeper/autofinish processes were confirmed dead before cleanup.
- Stale locks and generated caches were removed.
- No credentials were read and no orders were signed or submitted.

## Removed

- 501 top-level obsolete data/attempt paths, approximately 149.35 GiB.
- All non-admitted L2 event tapes, startup temp streams, obsolete preflight raw tapes, old session manifests, old books/top-of-book derivatives, old API cache, old lake state, and failed experiment directories.
- d40 and b272 raw admitted tapes (8,187,018,037 bytes total) after preserving their manifests, admission/replay evidence, and known SHA-256 values:
  - d40: `66c78f7fb1b59bd6b165f5b27ac5d0140a2b7a4dc5c68cdb9a44da4584ca7bea`
  - b272: `f188f10e360b3482c4600c747efcd271a60a36c63785e639ed4d94f59a77803f`
- 138 untracked obsolete strategy entrypoints/tests that were outside the collector and target-research scope.
- 5,703 tracked obsolete research/data paths already absent from the working tree.

## Preserved

- Current collector and target-taker dependency modules.
- Target research, execution, queue, settlement, attribution, and audit scripts/tests.
- Research reports, preregistrations, manifests, summaries, and compact evidence.
- `data/tape/gt*.jsonl`, `trades.jsonl`, and `universe_hist.jsonl`, because the current unchanged target-taker/finalizer and PIT research still read them.

## Verification

- Core collector focused tests: 290 passed.
- Preserved target research tests: 319 passed, 24 skipped.
- Disk after cleanup: about 111 GiB used / 324 GiB free.
- Git commits:
  - `1fa1d49` cleanup: purge obsolete collector data and failed experiments
  - `17bab31` research: preserve target execution and collector evidence

## Final purge

- Removed external Rust WIP and old worktree patch; no cleanup artifacts remain outside the repository.
- Removed approximately 2.0 GiB of superseded raw payloads, orphan session-manifest assets, caches, and runtime state.
- Removed empty generated directories and the last zero-byte temporary file.
- Remaining local-only inputs are retained because current research or the unchanged target-taker protocol still reads them:
  - `data/tape/gt*.jsonl`
  - `data/tape/trades.jsonl`
  - `data/tape/universe_hist.jsonl`
  - `data/tape/asset_index.sqlite*`
  - compact target research results and preregistrations
