# Tooling cleanup — 2026-11-19T14:42Z

This pass removed only regenerable pytest/Python cache directories after the
H-090 focused and full-suite runs. It did not touch `data/tape`, research raw
files, H-073 incident bytes, H-090 activity/book evidence, ledgers, or any
uncommitted source work. See `SUMMARY.json` and `REMOVED.tsv`.
