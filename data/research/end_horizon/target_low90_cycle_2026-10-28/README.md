# low90 cycle recheck (2026-10-28)

This directory contains the low-sleeve NO 0.80-0.90 cycle rerun.  The full
write-up, including the q-sleeve at-cap control, is in
`../target_qatcap_cycle_2026-10-28/README.md`.

- `raw2x/`, `raw_oos2x/`: 2x FIFO payloads
- `raw4x/`, `raw_oos4x/`: 4x FIFO payloads
- `audit2x.json`, `audit4x.json`: independent replay audits (8/8 OK each)

The original b23 OOS leg was under-settled (coverage 0.789 at 2x, 0.742 at
4x); b22 was fully covered.  The audit verified booked fills/settlements, not
missing outcomes.

> **2026-10-28 correction:** the four missing b23 conditions were later
> resolved NO, before the frozen cutoff, and are now supplied by
> `supplement_resolution_20261028/`.  Corrected b23 is **+$305.19** at 2x and
> **+$202.96** at 4x, coverage **1.0**.  Corrected OOS b22+b23 is
> **+$448.43 / 7.121c** at 2x and **+$396.36 / 8.974c** at 4x, versus the
> low85 baseline **+$381.33 / 8.463c** and **+$303.68 / 10.536c**.  Low90
> still has lower unit edge and worse worst-window maxDD, so it is **not
> promoted**.  See `supplement_resolution_20261028/README.md`.

Decision: **not promoted**; keep low85 at-cap 3c.
