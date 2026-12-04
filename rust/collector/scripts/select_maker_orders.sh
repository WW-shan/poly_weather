#!/bin/zsh
# Select two non-marketable maker sell orders from a live public journal.
# Reads only the first membership epoch and the first snapshots; it does not
# load the whole journal.
#
# Usage: select_maker_orders.sh <journal> [minimum-end-epoch-ms]
set -euo pipefail

JOURNAL=${1:?journal path}
MIN_END_MS=${2:-0}
[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }

python3 - "$JOURNAL" "$MIN_END_MS" <<'PY'
import gzip
import json
import sys

journal, min_end = sys.argv[1], int(sys.argv[2])
markets = {}
token_to_condition = {}
snapshots = {}
with gzip.open(journal, "rt") as handle:
    for line in handle:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        payload = record.get("payload", {})
        kind = payload.get("type")
        data = payload.get("data", {})
        if kind == "membership" and not markets:
            for market in data.get("markets", []):
                markets[market["condition_id"]] = market
                for leg in market.get("outcomes", []):
                    token_to_condition[leg["token_id"]] = market["condition_id"]
        elif kind == "book_snapshot":
            token = data.get("token_id")
            if token in token_to_condition:
                snapshots[token] = data
        if markets and len(snapshots) >= 200:
            break

def usable(snapshot):
    bids = snapshot.get("bids") or []
    asks = snapshot.get("asks") or []
    if not bids or not asks:
        return None
    best_ask = min((float(level["price"]) for level in asks), default=None)
    best_bid = max((float(level["price"]) for level in bids), default=None)
    if best_ask is None or best_bid is None or best_ask <= 0 or best_ask >= 1:
        return None
    if best_ask <= best_bid:
        return None
    return best_ask

candidates = []
for condition_id, market in markets.items():
    if market.get("end_time_ms") is not None and market["end_time_ms"] < min_end:
        continue
    legs = market.get("outcomes", [])
    if len(legs) < 2:
        continue
    a = usable(snapshots.get(legs[0]["token_id"], {}))
    b = usable(snapshots.get(legs[1]["token_id"], {}))
    if a is not None and b is not None:
        candidates.append((market.get("end_time_ms") or 0, condition_id, legs[0]["token_id"], a, legs[1]["token_id"], b, market.get("slug", "")))

if not candidates:
    # Relax the end-time preference but still require both legs to have books.
    for condition_id, market in markets.items():
        legs = market.get("outcomes", [])
        if len(legs) < 2:
            continue
        a = usable(snapshots.get(legs[0]["token_id"], {}))
        b = usable(snapshots.get(legs[1]["token_id"], {}))
        if a is not None and b is not None:
            candidates.append((market.get("end_time_ms") or 0, condition_id, legs[0]["token_id"], a, legs[1]["token_id"], b, market.get("slug", "")))

if not candidates:
    raise SystemExit("no two-leg market with non-empty books found in the first snapshots")

candidates.sort(key=lambda row: (row[0], row[1]), reverse=True)
end_ms, condition, token_a, ask_a, token_b, ask_b, slug = candidates[0]
print(f"{token_a}:sell:{ask_a:.6f}:5")
print(f"{token_b}:sell:{ask_b:.6f}:5")
print(f"# condition={condition} end_time_ms={end_ms} slug={slug}", file=sys.stderr)
PY
