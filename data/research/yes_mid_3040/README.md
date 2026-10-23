# YES 0.30-0.40 rejection (2026-10-23)

`fav_band_carry.py` at a fixed bid showed an optimistic +5.5c settlement
edge. That assumes every sampled condition fills at the bid. Isolating a
pure YES leg with `--no-pair-completion` and replaying sticky FIFO over seven
same-window expiries gives -$107 / 3,688 shares / -2.90c / 3-of-7 positive
(`size5_join_7w_settled_queue.txt`). The path is rejected; the fixed-snapshot
number is only an upper bound.
