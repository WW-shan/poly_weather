# P2 v1 superseded record

P2 v1 (`shadow_target_like_q8090_low5070_v1`) was launched before the P3
evaluator hash was frozen. Its gate script changed afterward, so v1 cannot
support a preregistered 30-day verdict. One paper fill was observed before
retirement.

Nothing was deleted:

- v1 preregistration: `P2_PREREG_V1_SUPERSEDED.json`
- v1 prereg summary: `P2_PREREG_V1_SUPERSEDED.md`
- v1 start record: `P2_START_V1_SUPERSEDED.json`
- v1 dry run: `P2_DRY_RUN_V1_SUPERSEDED.json`
- v1 runtime snapshot: `P2_RUNTIME_STATUS_V1_SUPERSEDED.json`
- v1 gate WAIT report: `P3_GATE_WAIT_V1_SUPERSEDED.json`
- v1 paper state/log are preserved under `_v1_censored_20261030` names.

The v1 fill is excluded from the v2 study. v2 uses a different state directory,
a new preregistration, and a new 30-day clock.
