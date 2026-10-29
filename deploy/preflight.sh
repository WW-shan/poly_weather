#!/usr/bin/env bash
# Read-only VPS preflight. Run with sudo so it can inspect the 0600 env file.
set -euo pipefail

ROOT="${1:-/opt/poly_weather}"
ENV_FILE="${POLY_ENV_FILE:-/etc/poly-weather.env}"
PY="$ROOT/.venv/bin/python3"
FAIL=0

ok()   { printf '  [ok]   %s\n' "$*"; }
warn() { printf '  [warn] %s\n' "$*"; }
bad()  { printf '  [FAIL] %s\n' "$*"; FAIL=1; }

tape_check() {
  "$PY" - "$ROOT" <<'PY'
import json
import os
import sys
import time

root = sys.argv[1]
path = os.path.join(root, 'data/tape/books.jsonl')
try:
    max_age = float(os.environ.get('PM_MAX_BOOK_AGE_S') or 600)
except ValueError:
    max_age = 600.0
try:
    size = os.path.getsize(path)
    with open(path, 'rb') as fh:
        fh.seek(max(0, size - 2_000_000))
        rows = fh.read().splitlines()
    latest = None
    for line in rows:
        if not line.strip():
            continue
        try:
            stamp = float(json.loads(line)['ts'])
        except Exception:
            continue
        if latest is None or stamp > latest:
            latest = stamp
    if latest is None:
        raise ValueError('no complete book rows with ts')
except Exception as exc:
    print(f'cannot read {path}: {type(exc).__name__}: {exc}')
    raise SystemExit(1)
age = time.time() - latest
print(f'latest weather book age {age:.0f}s (limit {max_age:.0f}s)')
raise SystemExit(0 if age <= max_age else 1)
PY
}

# Avoid creating root-owned cache/state files. The service runs as
# polyweather, and the env file is owned by that user in the deployment guide.
if [ "$(id -u)" -eq 0 ]; then
  if id polyweather >/dev/null 2>&1 && command -v sudo >/dev/null 2>&1; then
    echo "re-running as polyweather (avoid root-owned cache files)"
    SCRIPT="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
    exec sudo -u polyweather bash "$SCRIPT" "$@"
  fi
  bad "run as polyweather, not root"
  exit 1
fi

echo "== paths =="
[ -d "$ROOT" ] && ok "root $ROOT" || bad "missing root $ROOT"
[ -x "$PY" ] && ok "venv python $PY" || bad "missing venv python $PY"

echo "== python deps =="
if [ -x "$PY" ]; then
  if "$PY" -c 'import sys; from importlib.metadata import version; sys.exit(0 if version("polymarket-client") == "0.14.0" else 1)' 2>/dev/null; then
    ok "polymarket-client==0.14.0"
  else
    bad "polymarket-client must be exactly 0.14.0; run .venv/bin/pip install -r requirements.txt"
  fi
  if "$PY" -c 'from polymarket import AsyncSecureClient, SecureClient; from polymarket.streams import UserSpec; import eth_account, socksio; required=("send_order_heartbeat","create_limit_order","post_orders","place_market_order","merge_multiple_positions","redeem_positions","wait_for_order_fill_settlement"); missing=[m for m in required if not hasattr(SecureClient,m)]; assert not missing, missing; assert hasattr(AsyncSecureClient,"subscribe") and UserSpec' 2>/dev/null; then
    ok "polymarket SDK live contract (orders/merge/redeem/sell/heartbeat/user-stream) + eth_account + SOCKS"
  else
    bad "runtime dependencies missing/stale or SDK contract changed; run .venv/bin/pip install -r requirements.txt (needs polymarket-client==0.14.0 and socksio)"
  fi
  if "$PY" -m py_compile "$ROOT"/scripts/*.py 2>/dev/null; then
    ok "scripts compile"
  else
    bad "scripts failed py_compile"
  fi
fi

echo "== env =="
if [ -f "$ENV_FILE" ]; then
  mode="$(stat -c '%a' "$ENV_FILE" 2>/dev/null || stat -f '%Lp' "$ENV_FILE")"
  [ "$mode" = "600" ] && ok "env permissions 600" || warn "env permissions $mode (expected 600)"
  if [ ! -r "$ENV_FILE" ]; then
    bad "env not readable by $(id -un); chown polyweather $ENV_FILE"
  else
    set -a
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    set +a
    if [ "${PM_PROXY+x}" = x ]; then
      if [ -n "${PM_PROXY}" ]; then
        ok "PM_PROXY set"
      else
        ok "PM_PROXY empty (direct)"
      fi
    else
      warn "PM_PROXY unset; code defaults to local SOCKS5 127.0.0.1:10808"
    fi
  fi
else
  warn "missing $ENV_FILE (research mode only)"
fi

echo "== disk =="
free_gb="$(df -Pk "$ROOT" | awk 'NR==2 {printf "%d", $4/1024/1024}')"
if [ "${free_gb:-0}" -ge 20 ]; then ok "${free_gb}GB free"; else bad "${free_gb}GB free (<20GB)"; fi

echo "== protocol =="
if [ -x "$PY" ] && (cd "$ROOT" && "$PY" scripts/live.py --check); then
  ok "CLOB protocol constants reachable"
else
  bad "live.py --check failed"
fi

echo "== market tape =="
if tape_out="$(tape_check)"; then
  ok "$tape_out"
else
  bad "market tape stale/unavailable: $tape_out"
fi

echo "== quote profile =="
if [ -x "$PY" ]; then
  prof="$(cd "$ROOT" && "$PY" scripts/live_combined.py --show-config --profile cap1000_atcap3c 2>&1 || true)"
  echo "$prof" | tail -8
  if echo "$prof" | grep -q '"profile": "cap1000_atcap3c"' \
      && echo "$prof" | grep -q '"q_base_size": 25' \
      && echo "$prof" | grep -q '"q_premium_size": 10' \
      && echo "$prof" | grep -q '"q_premium_size_min": 0.9' \
      && echo "$prof" | grep -q '"q_tail_size": 5' \
      && echo "$prof" | grep -q '"q_tail_size_min": 0.92' \
      && echo "$prof" | grep -q '"q_min_leg": 0.8' \
      && echo "$prof" | grep -q '"q_max_leg": 0.95' \
      && echo "$prof" | grep -q '"q_min_hours": 3' \
      && echo "$prof" | grep -q '"q_max_hours": 12' \
      && echo "$prof" | grep -q '"low_size": 20' \
      && echo "$prof" | grep -q '"low_min_edge": 0.03' \
      && echo "$prof" | grep -q '"low_min_leg": 0.8' \
      && echo "$prof" | grep -q '"low_max_leg": 0.85' \
      && echo "$prof" | grep -q '"low_min_hours": 24' \
      && echo "$prof" | grep -q '"low_max_hours": 48' \
      && echo "$prof" | grep -q '"exposure": 1000' \
      && echo "$prof" | grep -q '"max_event": 67' \
      && echo "$prof" | grep -q '"max_quotes": 75' \
      && echo "$prof" | grep -q '"sleeve_priority": "low-q"' \
      && echo "$prof" | grep -q '"low_pair_at_cap": true'; then
    ok "combined 1K at-cap profile and cash caps match the paper candidate"
  else
    bad "live quote profile check failed: expected 1K at-cap, $1k cap and $67 event cap"
  fi
fi

echo "== forward gate =="
if [ -x "$PY" ]; then
  if (cd "$ROOT" && "$PY" scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates); then
    ok "1K 120h forward gate plus conclusion readiness"
  else
    bad "1K forward gate or conclusion readiness has not passed"
  fi
fi

echo "== live guard =="
if [ -e /etc/poly-weather/ALLOW_LIVE ]; then
  warn "ALLOW_LIVE is present; real orders are enabled"
else
  ok "ALLOW_LIVE absent (live service disabled)"
fi

echo "== account =="
if [ -n "${PRIVATE_KEY:-}" ] || [ -n "${POLYMARKET_PRIVATE_KEY:-}" ]; then
  if (cd "$ROOT" && "$PY" scripts/live_combined.py --profile cap1000_atcap3c --preflight); then
    ok "live account preflight (1K profile, >=$1000 pUSD)"
  else
    bad "live account preflight failed"
  fi
else
  warn "PRIVATE_KEY unset; account preflight skipped (research mode)"
fi

echo
if [ "$FAIL" -eq 0 ]; then
  echo "PREFLIGHT: OK"
else
  echo "PREFLIGHT: FAILED"
fi
exit "$FAIL"
