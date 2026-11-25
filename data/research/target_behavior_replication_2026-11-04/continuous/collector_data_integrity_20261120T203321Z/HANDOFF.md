# Handoff — public-data admission complete

- Mission: `collector_data_integrity_20261120T203321Z`
- Status: **PUBLIC_DATA_ADMITTED** for the frozen bounded replay.
- Production: **NO-GO**.
- Admitted session: `ee9dd64dfeaa4d1ebbfafad8cf64bdf2`, 476 conditions / 952 tokens.
- Final evidence: `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/FINAL_ADMISSION.json`.

## Final gate result

- Replay: PASS — complete/clean/verified 1; 952/952; zero gaps/reconnects/errors.
- Trade coverage: PASS — exact cycle 22; 2,851/2,851 realtime; 1,467/1,467 taker.
- Corrected depth: PASS — 17,603/17,603 in-scope nonempty rows; 0 missing/top mismatches.
- Per-fill depth/fee: PASS — 32/32 full-L2; zero depth/fee violations.
- Full suite: PASS — 3,736 passed, 52 skipped, 0 failed; 0 swaps.

## Economics and boundaries

- Realized **+$1.74**, mark **-$10.47**, total **-$8.72**, unresolved cost **$340.27**.
- Strategy economics: **NEGATIVE_AND_UNRESOLVED**; PnL: **PNL_PENDING**.
- Own-order lifecycle, exact queue, partial maker fills, cancel/replace and
  private fee receipts: **DATA_BLOCKED**.
- No live order was signed or submitted.

## Next valid step

Do not repeat the public-data admission. The next research step requires
read-only authenticated own-order lifecycle evidence. Until that evidence is
available, production stays NO-GO.
