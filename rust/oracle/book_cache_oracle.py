#!/usr/bin/env python3
"""Small differential oracle around the existing Python BookCache.

The oracle is intentionally limited to deterministic book normalization. It
does not start a collector or touch the network. Run from the repository root:

    python3 rust/oracle/book_cache_oracle.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from clob_book_cache import BookCache  # noqa: E402

INPUT = ROOT / "rust" / "fixtures" / "oracle" / "book_cache_input.json"
OUTPUT = ROOT / "rust" / "fixtures" / "oracle" / "book_cache_expected.json"


def main() -> int:
    source = json.loads(INPUT.read_text())
    token = source["token_id"]
    cache = BookCache()
    cache.register_tokens([token], shard=0, generation=1)
    cache.apply_book(source["book"], shard=0, generation=1, received_ts=1000.0)
    cache.apply_price_change(
        source["delta"], shard=0, generation=1, received_ts=1001.0
    )
    snapshot = cache.snapshot_full_depth(token)
    if snapshot is None:
        raise SystemExit("oracle produced no snapshot")
    normalized = {
        "best_ask": snapshot["best_ask"],
        "best_bid": snapshot["best_bid"],
        "bids": snapshot["bids"],
        "asks": snapshot["asks"],
        "ready": snapshot["ready"],
        "tick_size": snapshot["tick_size"],
        "min_order_size": snapshot["min_order_size"],
        "exchange_sequence": snapshot.get("exchange_sequence"),
    }
    OUTPUT.write_text(json.dumps(normalized, indent=2, sort_keys=True) + "\n")
    print(json.dumps(normalized, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
