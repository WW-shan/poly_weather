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
  if "$PY" -c 'import polymarket, eth_account' 2>/dev/null; then
    ok "polymarket + eth_account"
  else
    bad "runtime dependencies missing; run .venv/bin/pip install -r requirements.txt"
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

echo "== quote profile =="
if [ -x "$PY" ]; then
  prof="$(cd "$ROOT" && "$PY" scripts/live.py --show-config --highest-only --max-exposure 7500 --size 100 --min-yes-mid 1.0 --min-leg-price 0.80 --max-leg-price 0.95 --max-yes-mid 0.70 --stable-3h 0.03 --max-no-spread 0.02 --fav-size 100 --fav-size-min 0.80 --premium-size 50 --premium-size-min 0.90 --improve 0 --ladder 3 --book-keep 300 2>&1 || true)"
  echo "$prof" | tail -3
  if echo "$prof" | grep -q "highest_only=True" && echo "$prof" | grep -q "off_grid_or_undersized=0" && echo "$prof" | grep -q "min_leg_price.*0.8" && echo "$prof" | grep -q "stable_3h_tol.*0.03"; then
    ok "NO-carry profile generates valid intents (0.80-0.95, stable3h 3c)"
  else
    bad "live quote profile check failed: expected highest_only=True, min_leg_price=0.8, stable_3h=0.03, off_grid_or_undersized=0"
  fi
fi

echo "== live guard =="
if [ -e /etc/poly-weather/ALLOW_LIVE ]; then
  warn "ALLOW_LIVE is present; real orders are enabled"
else
  ok "ALLOW_LIVE absent (live service disabled)"
fi

echo "== account =="
if [ -n "${PRIVATE_KEY:-}" ]; then
  if (cd "$ROOT" && "$PY" scripts/live.py --preflight); then
    ok "live account preflight"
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
