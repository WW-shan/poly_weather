# Live-arm horizon reproduction (2026-10-23)

The old six-window table (`size100 +$916 / 22,524 / 4.07c`) used
`--max-end`, meaning only markets expiring inside that entry window. It is
reproduced exactly by `size100_join_6w_maxend_queue.txt`.

The watchdog arms do not pass `--max-end`; they quote all live expiries.
The equivalent full-horizon six-window results are in
`aggregate_live_configs.json`:

- size20 join: +$556 / 14,239 shares / 3.90c / 5-of-6
- size100 join: +$1,177 / 33,497 shares / 3.51c / 4-of-6
- size300 improve1: +$1,556 / 45,051 shares / 3.45c / 4-of-6

The seventh full-horizon window is not yet scoreable: only 26.6% of
2026-10-22-end markets have definite resolutions. Do not use marks.
