# Low85 at-cap 3c: b25 Post-Study Test

- **Status:** research-only; **REJECTED for b25**
- **Protocol:** `LOW85_B25_PREREG.json`
- **Production decision:** **NO-GO**
- **Sample:** b25, window `2026-10-24T12:00:00Z` through `2026-10-25T12:00:00Z`
- **Inputs:** frozen `tape_20261025T1850Z`, frozen `resolution_times_20261026T2042Z`, and `b25_settled_filtered.json`
- **Why filtered cache:** the frozen resolution cache covers only 385/520 b25 conditions; the current cache covers 520/520 but initially contained two due winners without resolution times. `b25_settled_filtered.json` is the current cache intersected with the frozen resolution-time universe (8,635 condition outcomes), so the final runs are both complete for b25 and fail-closed auditable.

## Result

| metric | 2× queue | 4× queue |
|---|---:|---:|
| fills | 107 | 70 |
| buy cost | $1,804.03 | $1,477.68 |
| buy shares | 2,207.82 | 1,787.97 |
| merge P&L | +$2.55 | +$1.39 |
| residual settlement P&L | -$209.85 | -$180.35 |
| **realized total** | **-$207.30** | **-$178.96** |
| unit edge | **-9.389c** | **-10.009c** |
| settlement coverage | 75.09% | 71.70% |
| unresolved cost | $430.30 | $406.10 |
| unresolved shares | 530.22 | 500.22 |
| **all-unresolved-win total** | **-$107.38** | **-$84.84** |
| **all-unresolved-win unit edge** | **-4.863c** | **-4.745c** |
| all-unresolved-loss total | -$637.60 | -$585.06 |

The all-unresolved-win bound is decisive: even if every unresolved NO position wins,
the candidate remains negative and below the 3.83c production threshold. The
rejection therefore does **not** depend on the unresolved 10/26 Toronto and
Hong Kong positions.

## Worst settled events

2×:

- Seoul 10/25: **-$215.92**
- Panama City 10/25: **-$114.97**
- Kuala Lumpur 10/25: **-$18.61**
- Wuhan 10/25: **-$9.49**

4×:

- Seoul 10/25: **-$188.94**
- Panama City 10/25: **-$90.35**
- Kuala Lumpur 10/25: **-$18.61**
- Wuhan 10/25: **-$4.75**

The loss is not a single unresolved mark. It is present in settled outcomes.

## Replay audit

Both final runs were independently audited with `scripts/audit_replay.py` against
the frozen tape, frozen resolution times, universe files, and
`b25_settled_filtered.json`:

| run | audit status | errors | rebuilt realized |
|---|---|---:|---:|
| 2× | **PASS** | 0 | -$207.30 |
| 4× | **PASS** | 0 | -$178.96 |

The audit independently rebuilt the fill, merge, settlement, inventory, and
equity path and matched the replay totals. The earlier unfiltered runs are
retained as `low85_b25_2x_unfiltered.json` and
`low85_b25_4x_unfiltered.json`; they are superseded because they triggered the
fail-closed resolution-time check. The stale-resolution run is also retained as
invalid evidence.

Final filtered-cache SHA-256:
`fc06bd0641ecffe875973b8e92e44ecb77e4fa53ab1be0ddf2451b3c2332816e`.

## Invalid first run

The first b25 attempt used the frozen resolution cache and had only 27.17%
settlement coverage. It is preserved as
`low85_b25_2x_stale_resolution.json` and is **not valid evidence**. The valid
runs above use the current 520/520 b25 settled cache plus the frozen resolution
times.

## Interpretation

The existing `low85 at-cap 3c` candidate had strong historical clean-six
(+$1,359.66 / 7.063c) and OOS b22+b23 (+$381.33 / 8.463c) results. On b25 it
loses **-$207.30 / -9.389c** at 2× and **-$178.96 / -10.009c** at 4×. Even the
all-win bound is below the production gate.

This is a direct rejection of the candidate on a new date. It also reinforces
that the static NO 0.80–0.85 band is not a durable target-logic strategy. The
historical band result was sample/regime dependent, not a stable edge.

## Decision

- Do **not** promote low85.
- Do **not** treat b22/b23 as sufficient OOS evidence.
- Keep the running v4 arm separate: v4 is a different q8090/low5070 paper
  configuration and is still under its own 30-day gate.
- Production remains **NO-GO**.

## Input hashes

Frozen tape hashes (from the tape manifest):

- books: `41c32cdcb6eafd2c6fa7410d7b0f02ad46470eaf9c34d448edc26359c33a43fc`
- gt: `eda97f7656f8b89ae3b09d690fba432a271375f0d02dc28ad23b6dcf91de7865`
- trades: `17b14b6e3ffe67a8d48000f9f9034c8b9d4db0a88f3161a4f06267f8c1668a6a`
- pyes ledger: `ba5189f03dc0a44e29e70fe7460c805f2a902d7650a4e8d460651b20b85c72e0`
- universe_hist: `ed6c243cc8cfb3045ad9ee59faaf161a51cf0b8eb4c9ffae1c0eb588f503beec`
- resolution_times: `bf065e7da5a38cb6613506e800c2f283fd1e3ad89c1a6c8a3fae146e87420578`
- current settled cache: `29dd2ba40b7b35391123e69ac8a65c9de0f2abde885125e71d81bbc83010e618`

The frozen settled cache hash `45a6ef72c1058eb3ca7f662ea4ac684095c2e7f0d8afc1eca2d2069616cb13ac`
covers only 385/520 b25 conditions and was not used for the valid runs.
