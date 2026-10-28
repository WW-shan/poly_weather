# low90 cycle recheck (2026-10-28)

This directory contains the low-sleeve NO 0.80-0.90 cycle rerun.  The full
write-up, including the q-sleeve at-cap control, is in
`../target_qatcap_cycle_2026-10-28/README.md`.

- `raw2x/`, `raw_oos2x/`: 2x FIFO payloads
- `raw4x/`, `raw_oos4x/`: 4x FIFO payloads
- `audit2x.json`, `audit4x.json`: independent replay audits (8/8 OK each)

The b23 OOS leg is under-settled (coverage 0.789 at 2x, 0.742 at 4x); b22 is
fully covered.  The audit verifies booked fills/settlements, not missing
outcomes.

Decision: **not promoted**; keep low85 at-cap 3c.
