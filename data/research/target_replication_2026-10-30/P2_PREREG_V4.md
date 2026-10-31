# P2 v4 target-like paper preregistration

- Preregistered: `2026-10-31T14:52:01Z`
- Arm: `shadow_target_like_q8090_low5070_v4`
- Study start: `2026-10-31T15:00:00Z`
- Fixed deadline: `2026-11-30T15:00:00Z`
- Status: `FROZEN`
- Gate SHA-256: `03376d3b8de053aaef68221d991b29734f2103702c00c8438d0aa2ef066a289e`
- State config SHA-256: `e7b6db0997109fe5d2a0242bfb0d45fbe1cba7cca5a9783f2353c9e6415a2479`
- Initial positions: empty (attested in `P2_START_V4.json`)
- Scope: research-only, cash-only, no leverage, no parameter sweep
- Production: unchanged **NO-GO**

v4 supersedes v1/v2/v3. It uses the dual-model-reviewed hardened evaluator with exact-byte binding and cutoff replay reconciliation. The historical mechanism attribution remains descriptive only; forward survival and attribution must be proven over the fixed 30-day window.

Frozen limits: $500 total, $20 city-date event, $100 city, $100 residual peak, 200 conditions, 5-share minimum-size quotes, 2x FIFO, 30-second cycle, no weather value veto. Fresh YES initiation is disabled; held-NO YES completion is allowed only at pair cost <= $1.

Exact argv, code/config hashes, thresholds, start record and gate command are in `P2_PREREG.json`.
