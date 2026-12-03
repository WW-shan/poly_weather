# Handoff — collector integrity

- Goal: `01a1fa80-b1f3-71b0-b963-bf14b29b7cd7`
- Mission: `collector_data_integrity_20261120T203321Z`
- Public collector: **RUNNING**, L2 session `b2992f92ed99455fb4157fda24a6f3ea`, 2656/2656 ready.
- d45 public L2 replay: **PASS**; depth tape/research execution gate: **PARTIAL / FAIL-CLOSED**.
- Production: **NO-GO**; data: **DATA_INCOMPLETE**.
- Full suite evidence: 3619 passed, 5 skipped, 705,036,288 bytes max RSS, 0 swaps.
- Latest research gate: `data/research/strategy_lab/runs/strategy_lab_20261122T012746Z/` (0/5 complete; server provenance 0.828929 < 0.95).
- Do not treat the 1,849 depth top mismatches as usable. Do not scan the 49 GB/52 GB historical L2 files unbounded.
- Next: natural session stop, then rollout cooldown code, reconnect/soak, expand eligible depth evidence, and rerun the gate.
