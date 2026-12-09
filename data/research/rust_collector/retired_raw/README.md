# Retired raw collector journals

This directory is the compact, version-controlled evidence left after deleting
the large ignored journals under `data/rust/`.

- `2026-12-09_retired_raw_manifest.json` records every retired journal's root,
  session, exact byte count, SHA-256, collector manifest/status, and compact
  evidence paths.
- `2026-12-09_retired_raw_manifest.json.sha256` binds the manifest itself.
- Each `<root>/` directory mirrors the original session's manifest, status, and
  any compact coverage/profile evidence. `retained_evidence_paths` in the
  manifest are relative to that `<root>/` directory.
- The 2026-12-09 v18, shard50, and liquid-subset reports are the failure
  evidence for ADR-090. They are `DATA_BLOCKED`; none is an MM-ready window.
- Target research and `data/tape` are intentionally not part of this
  retirement bundle.
