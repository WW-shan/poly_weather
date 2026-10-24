# INVALID ARTIFACT — DO NOT USE

The first-pass per-window files were produced without
`--min-edge 0.03 --pair-cap 0.98`.
`pair_shadow_replay.py` therefore used its defaults `0.01/0.99`, which admits far
more thin pairs and is not the preregistered low-m3 sleeve.

The corrected run is `../low_m3_s150_8590_correct_2026-10-25/`, summarized in
`../low_m3_s150_8590_summary_2026-10-25.json`. The invalid per-window files were
removed from the current tree; the error and correction are recorded in
FINDINGS §429/§434.
