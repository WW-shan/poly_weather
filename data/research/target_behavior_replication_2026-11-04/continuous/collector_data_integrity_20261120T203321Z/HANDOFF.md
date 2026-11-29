# Handoff — b272 admitted; successor running

- Newest admitted session: `b2723bf0687547efbc31243b1a042751`.
- Natural run: 10,792.938805 seconds; 928/928 registered/ready/seen; 464
  conditions; 10 shards; complete fees; zero transport/integrity anomalies.
- Replay: 21/21 PASS. Trade coverage: 27/27 PASS (realtime 3920/3920;
  canonical taker 1468/1468; zero missing/pending/duplicate/invalid/
  unclassified). Fee/boundary: 11/11 PASS.
- Tape: 4,062,846,426 bytes / 5,146,467 rows; SHA-256
  `f188f10e360b3482c4600c747efcd271a60a36c63785e639ed4d94f59a77803f`.
- Evidence:
  `audits/public_l2_admission_b272_20261129T134500Z/FINAL_ADMISSION_B272.json`.
- Current successor: `9f94a106940343909ae27f9ff5a2a45c`, running clean so far
  at 474/474 tokens, 5 shards, complete fees, zero gaps/reconnects/errors.
  Not admitted until natural stop and gates.
- d40 execution experiment: `DATA_INCOMPLETE_REQUEST_COVERAGE` (39 signals,
  21 inside d40 universe, 18 outside; 18 causal books; 46.15% request coverage;
  6 fills; independent audit PASS). This is a collection-scope gap.
- Next: run the same frozen target-taker protocol on b272; if coverage is still
  insufficient, preregister an expanded target-active universe. Never relax
  gates, infer settlement, read credentials, sign, or submit orders.
- Boundaries: PnL `PNL_PENDING`; private lifecycle/queue/fees `DATA_BLOCKED`;
  production `NO-GO`.
