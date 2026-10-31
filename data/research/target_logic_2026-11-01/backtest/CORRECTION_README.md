# Pilot Correction Lineage

This directory now contains three pilot lineages. They must not be conflated.

| file | entry gate | book age | status | net P&L |
|---|---|---:|---|---:|
| `result.json` / `RESULTS.md` | not enforced | 300s | original archived run; invalid for frozen-strategy inference | -$4.52 |
| `result_entry_gate_fix.json` / `RESULTS_ENTRY_GATE_FIX.md` | 24h | 300s | intermediate diagnostic; still used the wrong book age | +$17.37 |
| `result_entry_gate_bookage_fix.json` / `RESULTS_ENTRY_GATE_BOOKAGE_FIX.md` | 24h | 3600s | prereg-consistent corrected run | **+$4.84** |

The prereg-consistent corrected run has:

- 41 eligible events;
- 572 fills;
- 95% CI **[-$40.87, +$52.44]**;
- top-5 event share **641.3%**;
- 0.5c fee stress **-$2.16**;
- 1c fee stress **-$26.92**;
- 50% print-fill stress **-$2.49**.

Additional corrected artifacts:

- `result_entry_gate_fix_edge_split.json` — edge/middle decomposition using the
  frozen 24h gate and 3600s book age.
- `result_full5_stress_pilot_entry_gate.json` — full-5 fee and fill stress on
  the same corrected basis.

The original and intermediate files are preserved for provenance. Use the
prereg-consistent corrected run for any inference about the frozen pilot.
